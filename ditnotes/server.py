"""Loopback media browser and durable project annotation API."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from email.utils import formatdate, parsedate_to_datetime
import errno
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import threading
import os
from pathlib import Path
import re
import secrets
import hashlib
from .diagnostics import Diagnostics
import hmac
import stat
from urllib.parse import unquote, urlsplit

from .search_backend import SearchBackend, serve_model_request
from .metadata_api import MetadataAPI, handle_post

ROOT = Path(__file__).resolve().parents[1]


def _parts(relative: str) -> tuple[str, ...]:
    if not isinstance(relative, str) or not relative or relative.startswith('/') or '\x00' in relative:
        raise PermissionError('Invalid relative path')
    parts = tuple(relative.split('/'))
    if any(p in ('', '.', '..') for p in parts):
        raise PermissionError('Path traversal is not allowed')
    return parts


@contextmanager
def _open_file(root: Path, relative: str):
    """Walk directory descriptors without following symlinks, including races."""
    parts = _parts(relative)
    directory = None
    descriptor = None
    try:
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
        descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise PermissionError('Only regular files can be served')
        stream = os.fdopen(descriptor, 'rb')
        descriptor = None
        with stream:
            yield stream
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if directory is not None:
            os.close(directory)


class _JSONFile:
    def __init__(self, root: Path, relative: str, missing: dict):
        self.root, self.relative, self.missing = root, relative, missing
        self.signature = None
        self.value = missing
        self.lock = threading.RLock()

    def read(self):
        with self.lock:
            try:
                with _open_file(self.root, self.relative) as stream:
                    info = os.fstat(stream.fileno())
                    signature = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
                    if signature != self.signature:
                        value = json.load(stream)
                        if not isinstance(value, dict):
                            raise ValueError('Expected a JSON object')
                        self.value, self.signature = value, signature
            except FileNotFoundError:
                self.signature, self.value = None, self.missing
            return self.value


def _decode_path(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme or parsed.netloc or not parsed.path.startswith('/'):
        raise PermissionError('Only local origin-form URLs are accepted')
    try:
        return unquote(parsed.path, encoding='utf-8', errors='strict')
    except UnicodeDecodeError as error:
        raise PermissionError('Invalid URL encoding') from error


def _media_map(catalog: dict) -> dict[str, str]:
    allowed = {}
    assets = catalog.get('assets', [])
    if not isinstance(assets, list):
        return allowed
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        relative = asset.get('relative_path')
        try:
            _parts(relative)
        except (PermissionError, TypeError):
            continue
        # Only a currently declared source URL authorizes access. Historical aliases
        # and arbitrary files elsewhere in the project never become public routes.
        for field in ('media_url', 'original_url', 'source_url'):
            value = asset.get(field)
            if not isinstance(value, str):
                continue
            try:
                path = _decode_path(value)
            except (PermissionError, ValueError):
                continue
            if path.startswith('/media/') and path[len('/media/'):] == relative:
                allowed[path] = relative
    return allowed


def _byte_range(value: str | None, size: int):
    if value is None:
        return None
    match = re.fullmatch(r'bytes=(\d*)-(\d*)', value.strip(), re.IGNORECASE)
    if not match or size == 0 or not any(match.groups()):
        raise ValueError('Unsupported or unsatisfiable range')
    left, right = match.groups()
    if not left:
        suffix = int(right)
        if suffix <= 0:
            raise ValueError('Invalid suffix range')
        return max(0, size - suffix), size - 1
    start = int(left)
    end = min(int(right), size - 1) if right else size - 1
    if start >= size or end < start:
        raise ValueError('Unsatisfiable range')
    return start, end


def _backup_attempt_summaries(library):
    """Read only registered pair receipts; never create directories or start CCC."""
    result=[]
    for primary,profile in library.registry()['profiles'].items():
        for label,entry in profile.get('backup',{}).get('sets',{}).items():
            summary={'primary_id':primary,'set_label':label,'task_uuid':entry.get('task_uuid'),
                     'state':'unreadable','needs_history_review':True,'backup_verified':False}
            try:
                # _open_file rejects symlinked ancestors and final files alike.
                relative='runtime/backup-shortcut/attempts/'+primary+'-'+label+'.json'
                with _open_file(library.shared,relative) as stream:
                    if os.fstat(stream.fileno()).st_size>2*1024*1024:raise ValueError('Oversized backup attempt')
                    value=json.load(stream)
                if not isinstance(value,dict) or value.get('primary_id')!=primary or value.get('set_label')!=label or value.get('task_uuid')!=entry.get('task_uuid'):
                    raise ValueError('Backup attempt does not match the registered pair')
                state=value.get('state')
                if state not in ('launching','running','unknown','ccc_finished','reconciled'):raise ValueError('Unknown backup attempt state')
                summary.update(state=state,needs_history_review=state in ('launching','running','unknown'))
                for key in ('attempt_id','created_at','updated_at','ccc_exit_code'):
                    if isinstance(value.get(key),(str,int,float)) and not isinstance(value.get(key),bool):summary[key]=value[key]
            except FileNotFoundError:
                continue
            except (OSError,ValueError,TypeError):
                summary['message']='Backup attempt cannot be read safely; review CCC history before starting again.'
            if summary['needs_history_review']:
                summary.setdefault('message','Prior CCC outcome is unknown. Review CCC task history and reconcile this backup set before starting again.')
            elif summary['state']=='ccc_finished':
                summary['message']='CCC request finished. Review its result and verification in CCC.'
            else:
                summary['message']='Prior attempt reconciled from CCC task history.'
            result.append(summary)
    return result


class _ProjectServer(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = False
    allow_reuse_address = True

    def __init__(self, project: Path, port: int, tool_root: Path, shoot_library=None, check_project=None):
        from .multivolume import MultiVolumeLibrary
        self.diagnostics = Diagnostics()
        self.duplicate_scan_lock = threading.Lock()
        self.duplicate_scan_shutdown = threading.Event()
        self.media_routes = {}
        self.osmo_states = {}
        self.shoot_library=shoot_library or MultiVolumeLibrary.discover(tool_root)
        offline_bootstrap=False
        self.primary_id=None
        if self.shoot_library:
            matching=[pid for pid,p in self.shoot_library.registry()['profiles'].items() if Path(p['project_root'])==project.absolute()]
            self.primary_id=matching[0] if matching else None
            if not matching or not self.shoot_library.available(matching[0]):
                project=self.shoot_library.bootstrap_project();offline_bootstrap=True
        self.check_project = None if self.shoot_library else check_project
        self.project = project.absolute() if self.check_project else project.resolve(strict=True)
        self.tool_root = tool_root.resolve(strict=True)
        if (not self.check_project and not self.project.is_dir()) or not self.tool_root.is_dir():
            raise ValueError('Project and tool roots must be directories')
        from .catalog_index import Snapshots
        self.catalog = Snapshots(self.project)
        self.search_vectors = self.catalog.vectors
        missing = {'ready': False, 'models': {k: {'ready': False} for k in ('embeddings', 'reranker', 'clip')},
                   'runtime': {'ready': False}, 'reason': 'Search assets have not been prepared'}
        self.model_asset_root = (self.tool_root / 'models').resolve()
        self.readiness = _JSONFile(self.model_asset_root, '.runtime/search-readiness.json', missing)
        self.search_backend=SearchBackend(self.tool_root,self.resolve_image,warm_start=True)
        super().__init__(('127.0.0.1', port), _Handler)
        from .premiere_bridge import PremiereJournalWorker
        if self.shoot_library:
            from .multivolume import PremiereCleanup
            library,primary=self.shoot_library,self.primary_id
            cleanup = PremiereCleanup(library, None if offline_bootstrap else primary)
            class VerifiedPremiereWorker(PremiereJournalWorker):
                def tick(worker):
                    cleanup.tick()
                    if not offline_bootstrap:
                        library.require_profile(primary)
                        return super().tick()
        if self.shoot_library and not offline_bootstrap:
            # Root compatibility APIs share the same identity-guarded metadata
            # context as scoped requests, including its background publisher.
            from .multivolume import primary_context
            self.metadata=primary_context(self.shoot_library,self.primary_id,self).metadata
            from .premiere_audio import inventory_provider
            provider = inventory_provider(self.catalog.inventory, library, primary)
            self.premiere_worker=VerifiedPremiereWorker(self.project, provider).start(search_runtime=self.tool_root/'runtime')
        else:
            self.metadata=MetadataAPI(self)
            if self.check_project:
                check=self.check_project
                class MountedPremiereWorker(PremiereJournalWorker):
                    def tick(worker):
                        try:check()
                        except RuntimeError:return
                        return super().tick()
                self.premiere_worker=MountedPremiereWorker(self.project,self.catalog.inventory,allow_unmounted=True).start(search_runtime=self.tool_root/'runtime')
            elif not offline_bootstrap:self.premiere_worker=PremiereJournalWorker(self.project,self.catalog.inventory).start(search_runtime=self.tool_root/'runtime')
        if self.shoot_library:
            self.shoot_library.refresh()
            if offline_bootstrap:
                self.cleanup_worker = VerifiedPremiereWorker(self.project).start()
        self.chat_init_lock=threading.Lock()
        self.backup_action_lock=threading.Lock();self.backup_status_lock=threading.Lock()
        self.backup_csrf=secrets.token_urlsafe(32)
        self.diagnostics.start_history(self.tool_root/'runtime')
        self.backup_status={'running':False,'status':'idle','message':'','error':None,'primary_id':None,'set_label':None}

    def resolve_image(self,url):
        if self.shoot_library and url.startswith('/primaries/'):
            return self.shoot_library.resolve_image(url)
        allowed={h.get('image_url') for a in self.catalog.read().get('assets',[]) for h in a.get('highlights',[])}
        if url not in allowed or not url.startswith('/notes/'):raise ValueError('Still is not in the current catalog')
        rel='_DIT_NOTES/'+_decode_path(url)[len('/notes/'):]
        with _open_file(self.project,rel):pass
        return self.project/rel

    def server_close(self):
        # Drain request handlers before closing the executors they can submit to.
        # The daemon stop command bounds the whole shutdown and can terminate its
        # process group; service.lock remains held until all writers are done.
        self.duplicate_scan_shutdown.set()
        super().server_close()
        if hasattr(self,'premiere_worker'):self.premiere_worker.close()
        if hasattr(self,'cleanup_worker'):self.cleanup_worker.close()
        if self.shoot_library:self.shoot_library.close()
        if hasattr(self,'chat'):self.chat.close()
        if hasattr(self,'metadata'):self.metadata.close()
        if hasattr(self,'search_backend'):self.search_backend.close()
        self.diagnostics.close()


class _Handler(BaseHTTPRequestHandler):
    server: _ProjectServer
    server_version = 'FieldnotesLocal/1'

    def log_message(self, *_args):
        pass

    def _check_project(self, head=False):
        check=getattr(self.server,'check_project',None)
        if check is not None and urlsplit(self.path).path != '/api/status':
            try:check()
            except RuntimeError as error:
                self._json({'error':str(error)},head,503)
                return False
        return True

    def send_response(self, code, message=None):
        self.response_code = code
        super().send_response(code, message)

    def _measure(self, operation):
        metrics = self.server.diagnostics
        self.response_code = 0
        self.support_issue = None
        metrics.begin(self)
        try:
            operation()
        except (BrokenPipeError, ConnectionResetError, TimeoutError) as error:
            self.support_issue = 'timeout' if isinstance(error,TimeoutError) else 'connection_dropped'
        except Exception as error:
            metrics.failure('http', error)
            raise
        finally:
            metrics.end(self)

    def do_POST(self):
        self._measure(self._post)

    def _duplicate_post(self):
        if urlsplit(self.path).path == '/api/diagnostics/duplicates':
            from .duplicate_diagnostics import handle
            handle(self)
            return True
        if urlsplit(self.path).path != '/api/duplicates':
            return False
        from .duplicates import handle
        return handle(self, False, post=True)

    def _chat_post(self):
        if urlsplit(self.path).path != '/api/chat':
            return False
        from .chat import handle_chat_post
        return handle_chat_post(self)

    def _post(self):
        if not self._check_project():return
        if getattr(self.server,'shoot_library',None) and urlsplit(self.path).path=='/api/shoot/backup':
            self._backup_request();return
        if urlsplit(self.path).path=='/api/synced-audio':
            handle_post(self);return
        if self._primary_request(False,post=True):return
        if getattr(self.server,'shoot_library',None) and urlsplit(self.path).path!='/api/search-models':
            self._json({'error':'Choose a primary volume before changing project metadata'},False,409);return
        from .premiere_http import handle as handle_premiere
        if self._duplicate_post():return
        if not handle_premiere(self) and not self._chat_post() and not handle_post(self):serve_model_request(self,self.server.search_backend)

    def do_GET(self):
        self._measure(self._get)

    def _get(self):
        if urlsplit(self.path).path == '/api/diagnostics':
            self._serve(False)
        elif self._check_project():
            self._serve(False)

    def do_HEAD(self):
        if self._check_project(True):self._serve(True)

    def _media_relative(self, catalog, path, primary=None):
        # Range requests for a single video can arrive dozens of times a
        # second. Build the allowlist once per immutable publication.
        revision = (catalog.get('catalog_revision'), catalog.get('inventory_revision'))
        if not any(revision):
            return _media_map(catalog).get(path)
        previous, routes = self.server.media_routes.get(primary, (None, None))
        if previous != revision:
            routes = _media_map(catalog)
            self.server.media_routes[primary] = (revision, routes)
        return routes.get(path)

    def _unchanged(self, path):
        library = getattr(self.server, 'shoot_library', None)
        if library and path.startswith('/api/shoot/'):
            library.schedule_refresh()
            registry = library.registry()
            signature = [registry.get('revision'), library.cross_audio_revision]
            for pid in registry['profiles']:
                pointer = library._root(pid) / 'current.json'
                signature.append((pid, library.available(pid), pointer.stat().st_mtime_ns if pointer.exists() else None))
                if path == '/api/shoot/browse' and pid in library.contexts:
                    metadata = library.contexts[pid].metadata
                    signature.append((metadata.tag_change, metadata.people_change))
        elif library:
            return False  # the compatibility route may switch to an offline cache
        else:
            signature = []
            files = ['catalog.json'] if path == '/api/inventory' else ['current.json','catalog.json']
            if path.endswith('/browse'):
                files.extend(['project.sqlite3', 'project.sqlite3-wal'])
            for name in files:
                try:
                    stat = (self.server.project / '_DIT_NOTES' / name).stat()
                    signature.append((stat.st_ino, stat.st_mtime_ns, stat.st_size))
                except FileNotFoundError:
                    signature.append(None)
        self.api_etag = '"' + hashlib.sha256(repr((path, signature)).encode()).hexdigest() + '"'
        if self.headers.get('If-None-Match') != self.api_etag:
            return False
        self.send_response(304)
        self.send_header('ETag', self.api_etag)
        self.end_headers()
        return True

    def _json(self, value, head, code=200):
        owner = getattr(self.server,'parent',self.server)
        if hasattr(owner,'diagnostics') and (code >= 400 or self.server is owner or
                                             getattr(self.server,'primary',None) == getattr(owner,'primary_id',None)):
            owner.diagnostics.response(self, value, code)
        body = json.dumps(value, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        if getattr(self,'download_report',False):
            self.send_header('Content-Disposition','attachment; filename="Field-Lab-diagnostics.json"')
        if code == 200 and getattr(self,'api_etag',None):
            self.send_header('ETag', self.api_etag)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _serve(self, head):
        try:
            host = self.headers.get('Host', '').split(':', 1)[0].lower()
            if host not in ('127.0.0.1', 'localhost'):
                self.send_error(403, 'Loopback host required')
                return
            path = _decode_path(self.path)
            if path == '/api/diagnostics' and hasattr(self.server, 'diagnostics'):
                self.download_report = True
                self._json(self.server.diagnostics.export(self.server), head)
                return
            if any(part.casefold() == '.quarantine' for part in path.split('/')):
                raise PermissionError('Private storage')
            if path in ('/api/inventory','/api/catalog','/api/browse','/api/shoot/catalog','/api/shoot/browse'):
                if self._unchanged(path):
                    return
            if getattr(self.server,'shoot_library',None):
                if path.startswith('/api/shoot'):
                    self._shoot_request(path,head);return
                if self._primary_request(head):return
                if path.startswith('/api/') and path not in ('/api/status','/api/readiness'):
                    primary=self.server.primary_id
                    if not primary:
                        self._json({'error':'Choose a primary volume'},head,409);return
                    if not self.server.shoot_library.available(primary):
                        from urllib.parse import parse_qs
                        self._json(self.server.shoot_library.cached_api(primary,path,parse_qs(urlsplit(self.path).query)),head);return
                    self.server.shoot_library.require_profile(primary)
            if path.startswith('/api/duplicates'):
                from .duplicates import handle as handle_duplicates
                if handle_duplicates(self,head):return
            if path.startswith('/api/premiere/'):
                from .premiere_http import handle as handle_premiere
                handle_premiere(self, head)
                return
            if path == '/api/chat':
                from .chat import get_chat
                from urllib.parse import parse_qs
                self._json(get_chat(self.server).state(parse_qs(urlsplit(self.path).query).get('session_id',[None])[0]),head);return
            if path == '/api/inventory' and not getattr(self.server, 'shoot_library', None):
                self._json(self.server.catalog.inventory(), head)
                return
            if path == '/api/catalog':
                self._json(self.server.metadata.catalog(), head)
                return
            if path == '/api/people/review':
                from urllib.parse import parse_qs
                from .people_api import review_query
                query = parse_qs(urlsplit(self.path).query,keep_blank_values=True)
                self._json(self.server.metadata.people_review(**review_query(query)),head)
                return
            if path == '/api/browse':
                self._json(self.server.metadata.browse(),head);return
            if path in ('/api/annotations-state','/api/metadata'):
                from urllib.parse import parse_qs
                query = parse_qs(urlsplit(self.path).query)
                if path == '/api/annotations-state' and 'content_id' in query:
                    self._json(self.server.metadata.clip_notes(query['content_id'][0]),head)
                else:
                    self._json(self.server.metadata.state(),head)
                return
            if path=='/api/asset-tags':
                from urllib.parse import parse_qs
                query=parse_qs(urlsplit(self.path).query)
                try:
                    if set(query)!={'content_id'} or len(query['content_id'])!=1:raise ValueError('One content_id is required')
                    self._json(self.server.metadata.asset_tags(query['content_id'][0]),head)
                except ValueError as error:self._json({'error':str(error)},head,400)
                return
            if path=='/api/face/review':
                self._json(self.server.metadata.face_review(),head);return
            if path == '/api/status':
                status = self.server.get_status() if hasattr(self.server,'get_status') else {'phase':'ready','pending':0,'active':None,'last_error':None}
                if hasattr(self.server, 'diagnostics'):
                    self.server.diagnostics.observe(status)
                self._json(status, head)
                return
            if path == '/api/search-vectors':
                self._json(self.server.search_vectors() if hasattr(self.server,'search_vectors') else {'revision':{},'vectors':[]},head);return
            if path == '/api/readiness':
                # Cached JSON/stat checks only: no per-request model hashing or downloads.
                self._json({**self.server.readiness.read(),'backend':self.server.search_backend.readiness()}, head)
                return
            if path.startswith('/api/'):
                self.send_error(404)
                return
            if path.startswith(('/media/','/notes/')) and getattr(self.server,'shoot_library',None):
                if not self.server.primary_id:raise PermissionError('Choose a primary volume')
                self.server.shoot_library.require_profile(self.server.primary_id)
            if path.startswith('/media/'):
                catalog = self.server.catalog.inventory()
                relative = self._media_relative(catalog, path)
                if relative is None:
                    self.send_error(404, 'Source is not in the current catalog')
                    return
                self._media(self.server.project, relative, head, catalog)
                return
            for prefix, base, folder in (
                ('/notes/', self.server.project, '_DIT_NOTES'),
                ('/models/', self.server.model_asset_root, '.runtime/search-models'),
                ('/runtime/', self.server.model_asset_root, '.runtime/browser'),
            ):
                if path.startswith(prefix):
                    relative = path[len(prefix):]
                    if relative.endswith('/'):
                        relative += 'index.html'
                    self._file(base, folder + '/' + relative, head)
                    return
            relative = path.lstrip('/') or 'index.html'
            try:
                self._file(self.server.tool_root, 'viewer/dist/' + relative, head)
            except FileNotFoundError:
                if Path(relative).suffix or relative.startswith('assets/'):
                    raise
                self._file(self.server.tool_root, 'viewer/dist/index.html', head)
        except (PermissionError, UnicodeError, ValueError) as error:
            self.send_error(403 if isinstance(error, PermissionError) else 503,
                            'Path not permitted' if isinstance(error, PermissionError) else 'Local metadata is unavailable')
        except (FileNotFoundError, NotADirectoryError):
            self.send_error(404)
        except OSError as error:
            if error.errno in (errno.ELOOP, errno.EACCES, errno.EPERM):
                self.send_error(403, 'Path not permitted')
            elif error.errno in (errno.ENOENT, errno.ENOTDIR):
                self.send_error(404)
            else:
                self.send_error(500, 'Local file could not be read')

    def _shoot_request(self,path,head):
        library=self.server.shoot_library
        library.schedule_refresh()
        if path=='/api/shoot/backup':
            with self.server.backup_status_lock:status=dict(self.server.backup_status)
            status['attempts']=_backup_attempt_summaries(library)
            if status['status']=='idle':
                uncertain=next((a for a in status['attempts'] if a['needs_history_review']),None)
                if uncertain:status.update(status='needs_history_review',message=uncertain['message'],primary_id=uncertain['primary_id'],set_label=uncertain['set_label'])
            self._json(status,head)
            return
        if path=='/api/shoot':
            self._json({**library.status(),'csrf_token':self.server.backup_csrf},head);return
        if path=='/api/shoot/people':
            from urllib.parse import parse_qs
            self._json(library.people(parse_qs(urlsplit(self.path).query,keep_blank_values=True)),head)
            return
        functions={'/api/shoot':library.status,'/api/shoot/catalog':library.catalog,
                   '/api/shoot/browse':library.browse,
                   '/api/shoot/vectors':library.vectors}
        if path not in functions:self._json({'error':'Unknown shoot operation'},head,404);return
        self._json(functions[path](),head)

    def _backup_request(self):
        server=self.server;library=server.shoot_library
        host=self.headers.get('Host','')
        if host not in (f'127.0.0.1:{server.server_port}',f'localhost:{server.server_port}') or self.headers.get('Origin')!='http://'+host or not hmac.compare_digest(self.headers.get('X-Field-Lab-CSRF',''),server.backup_csrf):
            self._json({'error':'Same-origin authenticated action required'},False,403);return
        try:
            if self.headers.get('Transfer-Encoding') is not None:raise ValueError('Unsupported transfer encoding')
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=4096 or self.headers.get('Content-Type','').split(';')[0]!='application/json':raise ValueError('Small JSON request required')
            self.connection.settimeout(3);value=json.loads(self.rfile.read(length))
            if not isinstance(value,dict) or set(value)!={'primary_id','set_label'}:raise ValueError('Expected primary_id and set_label')
            primary,label=value['primary_id'],value['set_label']
            if not isinstance(primary,str) or not isinstance(label,str):raise ValueError('Invalid primary or backup set')
            registry=library.registry()
            if registry.get('pending_cutover'):raise ValueError('Finish or reconcile the pending cutover before backups')
            profile=library.profile(primary);library.require_profile(primary)
            if label not in profile.get('backup',{}).get('sets',{}):raise ValueError('Unknown backup set for this primary')
        except (ValueError,TypeError,KeyError,OSError) as error:
            self._json({'error':str(error)},False,409);return
        if not server.backup_action_lock.acquire(blocking=False):self._json({'error':'A backup request is already running'},False,409);return
        with server.backup_status_lock:server.backup_status={'running':True,'status':'running','message':'CCC backup request running','error':None,'primary_id':primary,'set_label':label}
        def run():
            try:
                from deploy.backup_shortcut import run_primary_task
                result=run_primary_task(library.shared.parent,primary,label)
                with server.backup_status_lock:server.backup_status.update(status='finished',message='CCC request finished; review verification in CCC',result=result)
            except Exception as error:
                with server.backup_status_lock:server.backup_status.update(status='error',message='Backup request needs review',error=str(error))
            finally:
                with server.backup_status_lock:server.backup_status['running']=False
                server.backup_action_lock.release()
        try:threading.Thread(target=run,name='primary-backup-request',daemon=True).start()
        except Exception:
            server.backup_action_lock.release()
            with server.backup_status_lock:server.backup_status.update(running=False,status='error',error='Could not launch request')
            self._json({'error':'Could not launch backup request'},False,503);return
        self._json({'started':True,'primary_id':primary,'set_label':label,'verification_certified':False},False,202)

    def _primary_request(self,head,post=False):
        library=getattr(self.server,'shoot_library',None)
        if not library:return False
        parsed=urlsplit(self.path)
        if not parsed.path.startswith('/primaries/'):return False
        match=re.fullmatch(r'/primaries/([A-Za-z0-9_-]{1,128})(/.*)',_decode_path(self.path))
        if not match:self._json({'error':'Invalid primary route'},head,403);return True
        primary,path=match.groups()
        try:
            profile=library.profile(primary)
            if not post and path.startswith('/notes/'):
                relative=unquote(path[len('/notes/'):]);image=library.resolve_image('/primaries/'+primary+'/notes/'+relative)
                self._file(image.parent,image.name,head);return True
            if not post and path.startswith('/media/'):
                project=library.require_profile(primary);cached=library.cached(primary)
                if not cached:raise FileNotFoundError('No catalogue')
                relative=self._media_relative(cached['catalog'], path, primary)
                if relative is None:raise FileNotFoundError('Source is not in the primary catalogue')
                self._media(project,relative,head,cached['catalog']);return True
            if not library.available(primary):
                if post:self._json({'error':'Connect '+profile.get('label',primary)+' to save changes','available':False},head,409);return True
                from urllib.parse import parse_qs
                self._json(library.cached_api(primary,path,parse_qs(parsed.query)),head);return True
            from .multivolume import primary_context
            context=primary_context(library,primary,self.server)
            original_server,original_path=self.server,self.path
            try:
                self.server=context;self.path=path+('?' + parsed.query if parsed.query else '')
                if post and path=='/api/diagnostics/duplicates':
                    return self._duplicate_post()
                if post:
                    from .premiere_http import handle as handle_premiere
                    if not self._duplicate_post() and not handle_premiere(self) and not self._chat_post() and not handle_post(self):self._json({'error':'Unknown primary operation'},False,404)
                    library.schedule_refresh()
                else:self._serve(head)
            finally:self.server,self.path=original_server,original_path
            return True
        except (OSError,ValueError,PermissionError,KeyError) as error:
            self._json({'error':str(error),'available':False},head,409 if post else 404);return True

    def _media(self, root, relative, head, catalog):
        query = urlsplit(self.path).query
        if query.startswith('listen='):
            from .clean_playback import serve
            return serve(self, root, relative, catalog, query, head)
        if Path(relative).suffix.lower() == '.osv' and query.startswith('osmo='):
            from .osmo import serve_preview
            states = self.server.osmo_states
            if root not in states:
                states[root] = _JSONFile(root, '_DIT_NOTES/state.json', {})
            return serve_preview(self, root, relative, query, head, states[root])
        return self._file(root, relative, head)

    def _file(self, root: Path, relative: str, head: bool):
        with _open_file(root, relative) as stream:
            info = os.fstat(stream.fileno())
            size = info.st_size
            etag = f'"{info.st_ino:x}-{info.st_size:x}-{info.st_mtime_ns:x}"'
            range_header = self.headers.get('Range')
            if_range = self.headers.get('If-Range')
            if if_range and range_header:
                matches = if_range.strip() == etag
                if not matches:
                    try:
                        matches = int(info.st_mtime) <= parsedate_to_datetime(if_range).timestamp()
                    except (ValueError, TypeError, OverflowError):
                        matches = False
                if not matches:
                    range_header = None
            try:
                requested = _byte_range(range_header, size)
            except ValueError:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.send_header('Content-Length', '0')
                self.send_header('Accept-Ranges', 'bytes')
                self.end_headers()
                return
            start, end = requested if requested else (0, size - 1)
            length = max(0, end - start + 1)
            media_type = {'.lrf': 'video/mp4', '.wasm': 'application/wasm', '.mjs': 'application/javascript',
                          '.wav': 'audio/wav', '.vtt': 'text/vtt', '.srt': 'text/plain'}.get(Path(relative).suffix.lower())
            media_type = media_type or mimetypes.guess_type(relative)[0] or 'application/octet-stream'
            self.send_response(206 if requested else 200)
            self.send_header('Content-Type', media_type)
            self.send_header('Content-Length', str(length))
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('ETag', etag)
            self.send_header('Last-Modified', formatdate(info.st_mtime, usegmt=True))
            self.send_header('X-Content-Type-Options', 'nosniff')
            if requested:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.end_headers()
            if head or length == 0:
                return
            self.connection.settimeout(30)
            stream.seek(start)
            try:
                while length:
                    chunk = stream.read(min(1024 * 1024, length))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    length -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass


def create_server(project: Path, port: int = 8766, tool_root: Path = ROOT, *, shoot_library=None, check_project=None):
    """Construct a server without starting it, useful to embed or test."""
    return _ProjectServer(Path(project), int(port), Path(tool_root),shoot_library=shoot_library,check_project=check_project)


def serve(project: Path, port: int = 8766, tool_root: Path = ROOT):
    server = create_server(project, port, tool_root)
    print(f'Fieldnotes: http://127.0.0.1:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--tool-root', type=Path, default=ROOT)
    args = parser.parse_args()
    serve(args.project, args.port, args.tool_root)
