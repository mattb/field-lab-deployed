"""Strict adapter for observed OffShoot26.3 transfer-log schema1.1."""
from datetime import datetime
from contextlib import closing
import hashlib,json,sqlite3
from pathlib import Path
from .atomic import atomic_json
from .ingest_events import enqueue,RejectedEvent,ingest_destination

def receipt_event(data, config=None):
    if data.get('version')!='1.1' or not str(data.get('systemInfo','')).startswith('OffShoot '):raise ValueError('Unknown receipt schema')
    if data.get('status')!='success' or data.get('reason') is not None or data.get('verificationMode')!='source_destination':raise ValueError('Receipt does not establish successful full verification')
    assets=list(data.get('files',[]))
    for clip in data.get('clips',[]):assets.extend(clip.get('assets',[]))
    if not assets or any(a.get('status')!='verified' or a.get('reason') is not None for a in assets):raise ValueError('Receipt has unverified files')
    dest=ingest_destination(data['destination']['path'],config or {})
    files=[]
    for a in assets:
        path=ingest_destination(a['destination']['path'],config or {})
        if not path.is_relative_to(dest) or '..' in path.parts:raise ValueError('Receipt asset escapes destination')
        files.append(path.relative_to(dest).as_posix())
    started=datetime.fromisoformat(data['started']).strftime('%Y%m%d%H%M%S')
    return {'receipt_files':files,'FileCopyCompleted_state':'Success','FileCopyCompleted_verification_mode':'Source & Destination','FileCopyCompleted_startedAt':started,'FileCopyCompleted_sourcePaths':data['source']['paths'],'FileCopyCompleted_destinationPath':str(dest),'FileCopyCompleted_id':data['transferGroupId'],'FileCopyCompleted_presetName':data.get('preset',{}).get('name','')}

def recover(config,root,*,backfill=False):
    """Copy verified proof to drive before queue commit; rejected logs never authorize AI."""
    root=Path(root);portable=root/'runtime/receipts';portable.mkdir(parents=True,exist_ok=True)
    origins=[portable,Path.home()/'Library/Application Support/OffShoot/Transfer Logs',Path.home()/'Library/Application Support/Hedge/Transfer Logs']
    queued=0;examined=0;failed={}
    with closing(sqlite3.connect(config['queue_db'],timeout=15)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS receipts_seen(path TEXT PRIMARY KEY,size INTEGER,mtime INTEGER)')
        known={r[0]:(r[1],r[2]) for r in db.execute('SELECT path,size,mtime FROM receipts_seen')}
        # Older versions recorded successful logs as seen without retaining
        # the list of files. Revisit saved logs only for unfinished transfers.
        legacy=set()
        if backfill:
            legacy={row[0] for row in db.execute("""SELECT json_extract(payload,'$.destination') FROM jobs
                       WHERE state!='done' AND json_valid(payload)
                       AND json_extract(payload,'$.event.receipt_files') IS NULL""")}
    for directory in origins:
        if not directory.is_dir() or directory.is_symlink():continue
        for path in directory.rglob('*.json'):
            if path.is_symlink():continue
            st=path.stat()
            seen=known.get(str(path))==(st.st_size,st.st_mtime_ns)
            if st.st_size>64*1024*1024 or (seen and not (legacy and directory==portable)):continue
            examined+=1
            try:
                data=json.loads(path.read_text())
                if not isinstance(data,dict):continue
                if seen and str(ingest_destination(data['destination']['path'],config)) not in legacy:continue
                try:event=receipt_event(data,config)
                except ValueError:
                    # Surface a finished failed transfer even if no files arrived.
                    # A successful retry at the same destination supersedes it.
                    if str(data.get('systemInfo','')).startswith('OffShoot ') and data.get('status') in ('failed','failure','error','cancelled','canceled','aborted','success'):
                        dest=ingest_destination(data['destination']['path'],config)
                        root_path=Path(config['ingest_root'])
                        if dest!=root_path and dest.is_relative_to(root_path) and '..' not in dest.parts:
                            started=datetime.fromisoformat(data['started']).strftime('%Y%m%d%H%M%S')
                            failed[str(dest)]=max(started,failed.get(str(dest),''))
                    continue
                destination=ingest_destination(event['FileCopyCompleted_destinationPath'],config)
                if destination == Path(config['ingest_root']) or not destination.is_relative_to(Path(config['ingest_root'])):continue
                if not destination.exists():
                    failed[str(destination)]=max(event['FileCopyCompleted_startedAt'],failed.get(str(destination),''))
                    continue
                encoded=json.dumps(data,sort_keys=True).encode();digest=hashlib.sha256(encoded).hexdigest()
                if path.parent!=portable:atomic_json(portable/(digest+'.json'),data)
                job,inserted=enqueue(event,config);queued+=int(inserted)
                with closing(sqlite3.connect(config['queue_db'],timeout=15)) as db, db:
                    # The completion hook may have queued the folder first.
                    if not inserted:
                        db.execute("""UPDATE jobs SET payload=json_set(payload,'$.event.receipt_files',json(?))
                                   WHERE job_id=? AND json_extract(payload,'$.event.receipt_files') IS NULL""",
                                   (json.dumps(event['receipt_files']),job['job_id']))
                    legacy.discard(job['destination'])
                    db.execute('INSERT OR REPLACE INTO receipts_seen VALUES(?,?,?)',(str(path),st.st_size,st.st_mtime_ns))
            except (ValueError,KeyError,TypeError,OSError,AttributeError,RejectedEvent):continue
    if failed:
        with closing(sqlite3.connect(config['queue_db'],timeout=15)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone():
                for dest,started in db.execute("SELECT json_extract(payload,'$.destination'),json_extract(payload,'$.started_at') FROM jobs WHERE json_valid(payload)"):
                    if dest in failed and started and started>=failed[dest]:failed.pop(dest)
    return {'queued':queued,'examined':examined,'failed_folders':sorted(failed)}
