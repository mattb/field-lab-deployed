"""Add only microphones linked to this project's cameras from other shoot drives."""
from contextlib import closing
from pathlib import Path

from .multivolume import _ns


def _redirects(microphones, roots, projects):
    """Carry only verified retirements for microphones used in this timeline."""
    from .duplicates import _database, _notes
    # The catalog carries retired IDs but only the source project's cleanup
    # ledger knows their former paths. Read each relevant drive once per cache
    # generation. A local asset with the same ID must remain independent.
    result = []
    for pid in sorted({w['primary_id'] for _, w in microphones.values() if w.get('retired_ids')}):
        notes = _notes(roots[pid])
        if not (notes/'project.sqlite3').is_file():
            continue
        with closing(_database(notes, projects[pid])) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='premiere_redirects'").fetchone():
                continue
            for old, digest, relative, keeper in db.execute(
                    'SELECT asset,content,relative_path,keeper FROM premiere_redirects ORDER BY asset'):
                target = _ns(pid, keeper)
                if target not in microphones:
                    continue
                wave = microphones[target][1]
                alias = _ns(pid, old)
                if digest == wave['original_content_id'] and alias in wave.get('retired_ids', ()):
                    result.append((alias, digest, relative, target))
    return result


class ShootInventory(dict):
    # Only a live library can supply these roots. Never trust a path from catalog.json.
    def __init__(self, local, shoot, primary, roots, revision):
        super().__init__(local, catalog_revision=revision, inventory_revision=revision)
        self.microphones = {}
        self.premiere_redirects = []
        cameras = {a['original_asset_id']:a for a in shoot['assets'] if a['primary_id']==primary}
        waves = {a['id']:a for a in shoot['assets'] if a['primary_id'] in roots and
                 a.get('kind')=='audio' and Path(a['relative_path']).suffix.lower() in ('.wav','.wave')}
        assets = []
        for item in local['assets']:
            cam = cameras.get(item['id'])
            links = [link for link in (cam or {}).get('synced_audio',[]) if link['asset_id'] in waves]
            if links:
                item = dict(item, synced_audio=[*item.get('synced_audio',[]), *links])
                for link in links:
                    key = link['asset_id']
                    if key in self.microphones:
                        continue
                    wave = waves[key]
                    if wave.get('retired_ids'):
                        wave = dict(wave, retired_ids=[_ns(wave['primary_id'], old) for old in wave['retired_ids']])
                    root = roots[wave['primary_id']]
                    self.microphones[key] = (root, wave)
            assets.append(item)
        self['assets'] = assets + [wave for _,wave in self.microphones.values()]


def inventory_provider(local, library, primary):
    from .premiere_bridge import digest
    cached = None

    def inventory():
        nonlocal cached
        current = local()
        registry = library.registry()
        if len(registry['profiles']) < 2:
            cached = None
            return current
        roots, projects = {}, {}
        generations = []
        for pid in registry['profiles']:
            snapshot = library._snapshot(pid)
            if snapshot:
                generations.append((pid,str(snapshot['root'])))
                if pid != primary and library.available(pid):
                    roots[pid] = library.require_profile(pid).resolve()
                    projects[pid] = snapshot['catalog']['project']['id']
        if not roots:
            cached = None
            return current
        revision = digest([current.get('inventory_revision'),current.get('catalog_revision'),
                           registry.get('revision'),generations,sorted(roots),library.cross_audio_revision])
        if cached is None or cached['catalog_revision'] != revision:
            updated = ShootInventory(current,library.catalog(),primary,roots,revision)
            updated.premiere_redirects = _redirects(updated.microphones, roots, projects)
            cached = updated
        return cached
    return inventory
