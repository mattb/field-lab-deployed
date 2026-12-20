"""Add only microphones linked to this project's cameras from other shoot drives."""
from pathlib import Path


class ShootInventory(dict):
    # Only a live library can supply these roots. Never trust a path from catalog.json.
    def __init__(self, local, shoot, primary, roots, revision):
        super().__init__(local, catalog_revision=revision, inventory_revision=revision)
        self.microphones = {}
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
                    wave = waves[key]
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
            return current
        roots = {}
        generations = []
        for pid in registry['profiles']:
            snapshot = library._snapshot(pid)
            if snapshot:
                generations.append((pid,str(snapshot['root'])))
                if pid != primary and library.available(pid):
                    roots[pid] = library.require_profile(pid).resolve()
        if not roots:
            return current
        revision = digest([current.get('inventory_revision'),current.get('catalog_revision'),
                           registry.get('revision'),generations,sorted(roots),library.cross_audio_revision])
        if cached is None or cached['catalog_revision'] != revision:
            cached = ShootInventory(current,library.catalog(),primary,roots,revision)
        return cached
    return inventory
