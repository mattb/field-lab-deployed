"""Offline, scaled-down DJI card replay. No production media or metadata required."""
from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

from ditnotes import duplicates
from ditnotes.atomic import atomic_json
from ditnotes.library import _catalog, _sha, _stat
from ditnotes.project_store import ProjectStore

DAY = '20261201'


def card(number):
    return f'{DAY}/Pocket4P-B-{number:03}'


def relative(number, clip, extension):
    return f'{card(number)}/DCIM/DJI_001/DJI_20261201120000_{clip:04}_D.{extension}'


def make_pocket(project):
    """Create the post-cleanup state. Return the intended removal set, independent of the review."""
    project = Path(project).resolve()
    project.mkdir(parents=True)
    notes = project / '_DIT_NOTES'
    notes.mkdir()
    expected = set()
    records = {}
    redirects = []
    shots = [i for i in range(1, 52) if i != 18]

    def put(number, clip, ext, *, empty=False, remove=False):
        rel = relative(number, clip, ext)
        path = project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = f'synthetic-{clip:04}-{ext}'.encode() * (clip + (10 if ext == 'LRF' else 100))
        path.write_bytes(b'' if empty else payload)
        if remove:
            expected.add(rel)
        elif ext == 'MP4':
            records[rel] = dict(
                asset_id=f'original-{clip}',
                sha256=_sha(path),
                stat=_stat(path),
                duration=12,
                status='pending',
                profile_id='fixture',
                aliases=[],
            )

    for i in shots:
        put(6, i, 'MP4')
        put(6, i, 'LRF')
        if i <= 25:
            put(19, i, 'MP4', remove=True)
        if i <= 26:
            put(19, i, 'LRF', remove=True)
        if 27 <= i <= 33:
            put(19, i, 'MP4', empty=True, remove=True)
        if 27 <= i <= 34:
            put(19, i, 'LRF', empty=True, remove=True)
        # A prior cleanup retired the MP4 and preserved its companion.
        put(20, i, 'LRF', remove=True)
        survivor = records[relative(6, i, 'MP4')]
        survivor['retired_ids'] = [f'retired-{i}']
        redirects.append((f'retired-{i}', survivor['sha256'], relative(20, i, 'MP4'), survivor['asset_id']))
    for i in (52, 53):
        put(20, i, 'MP4')
        put(20, i, 'LRF')
    for number in (6, 19, 20):
        base = project / card(number)
        (base / 'ascmhl').mkdir()
        for name in ('.DS_Store', 'ascmhl/ascmhl_chain.xml', 'ascmhl/0001.mhl'):
            (base / name).write_bytes(f'{number:03}:{name}'.encode())
    logs = project.parent / 'Transfer Logs' / '2026-12-01'
    logs.mkdir(parents=True, exist_ok=True)
    log = logs / 'OffShoot Log - 2026-12-01 at 20.43.10 - Pocket4P-B - ThunderBlade.json'
    atomic_json(
        log,
        dict(
            version='1.1',
            systemInfo='OffShoot 26.3',
            status='failed',
            reason='Source connection lost',
            started='2026-12-01T20:43:10+13:00',
            destination={'path': str(project / card(19))},
        ),
    )
    identity = dict(
        id='synthetic-pocket',
        name='Pocket cards',
        schema_version=1,
        ingest_paths=[card(6), card(20)],
        transfer_times={card(6): '20261201105707', card(20): '20261201211117'},
    )
    atomic_json(notes / 'project.json', identity)
    atomic_json(notes / 'state.json', dict(schema_version=1, paths=records))
    _catalog(notes, identity, records)
    with ProjectStore(notes / 'project.sqlite3', identity['id']) as store:
        store.db.execute(
            'CREATE TABLE premiere_redirects(asset TEXT PRIMARY KEY, content TEXT NOT NULL, '
            'relative_path TEXT NOT NULL, keeper TEXT NOT NULL)'
        )
        store.db.executemany('INSERT INTO premiere_redirects VALUES(?,?,?,?)', redirects)
        store.db.commit()
        digest = records[relative(6, 1, 'MP4')]['sha256']
        store.add_annotation(digest, 'First shot')
        store.set_asset_tags(digest, ['Camera test'], 0)
    return expected


def inventory(project):
    return {str(p.relative_to(project)): p.read_bytes() for p in (project / DAY).rglob('*') if p.is_file()}


def choices(snapshot):
    return {c['path']: (group, c) for group in snapshot['groups'] for c in group['copies'] if c['delete']}


def request(snapshot, selected):
    """Mirror the explicit row selection from DuplicateReview."""
    rows = choices(snapshot)
    pairs = []
    for path in sorted(selected):
        group, copy = rows[path]
        keeper = next(c for c in group['copies'] if c['asset'] == group['keep'])
        pairs.append(
            dict(
                asset=copy['asset'],
                keep=group['keep'],
                digest=group['digest'],
                keep_path=keeper['path'],
                path=path,
                size=group['size'],
            )
        )
    return dict(
        action='delete_selected',
        disk=True,
        project=snapshot['project'],
        plan=snapshot['plan'],
        selected=[p['asset'] for p in pairs],
        pairs=pairs,
    )


class PocketCleanup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name).resolve() / 'Ingests'
        self.expected = make_pocket(self.project)
        self.before = inventory(self.project)
        self.log = next((self.project.parent / 'Transfer Logs').rglob('*.json'))
        self.log_data = self.log.read_bytes()
        self.notes = self.project / '_DIT_NOTES'
        self.records = json.loads((self.notes / 'state.json').read_bytes())['paths']
        self.assertEqual(len(self.before), 227)
        self.assertEqual(len(self.records), 52)
        self.assertEqual(
            Counter(Path(p).suffix for p in self.expected if self.before[p]),
            Counter({'.LRF': 75, '.MP4': 24}),
        )
        self.assertEqual(
            Counter(Path(p).suffix for p in self.expected if not self.before[p]),
            Counter({'.LRF': 8, '.MP4': 7}),
        )
        self.assertEqual(sum(p.endswith(('.xml', '.mhl', '.DS_Store')) for p in self.before), 9)

    def assert_intact(self, removed):
        self.assertEqual(self.log.read_bytes(), self.log_data)
        after = inventory(self.project)
        self.assertEqual(set(after), set(self.before) - removed)
        for path, data in after.items():
            self.assertEqual(data, self.before[path], path)
        self.assertEqual(json.loads((self.notes / 'state.json').read_bytes())['paths'], self.records)
        catalog = json.loads((self.notes / 'catalog.json').read_bytes())
        self.assertEqual({a['relative_path'] for a in catalog['assets']}, set(self.records))
        with ProjectStore(self.notes / 'project.sqlite3', 'synthetic-pocket') as store:
            digest = self.records[relative(6, 1, 'MP4')]['sha256']
            self.assertEqual(store.annotations(digest)[0]['text'], 'First shot')
            self.assertEqual(store.asset_tags(digest)['tags'][0]['name'], 'Camera test')
            links = store.db.execute(
                'SELECT relative_path,content,keeper FROM premiere_redirects'
            ).fetchall()
            self.assertEqual(len(links), 50)
            for path, digest, keeper in links:
                original = self.records[path.replace(card(20), card(6))]
                self.assertEqual((digest, keeper), (original['sha256'], original['asset_id']))

    def test_offline_report(self):
        import threading
        from ditnotes.duplicate_diagnostics import investigate
        report = investigate(self.project, DAY, threading.Event(), lambda *a: None)
        counts = {r['reason']: r['count'] for r in report['findings']}
        self.assertEqual(counts['Empty files'], 15)
        self.assertEqual(counts['Files from failed transfers · Source connection lost'], 64)
        self.assertEqual(report['exact_copies'], 99)
        self.assert_intact(set())

    def test_all_and_restart(self):
        snapshot = duplicates.review(self.project, disk=True)
        self.assert_intact(set())
        rows = choices(snapshot)
        self.assertEqual(set(rows), self.expected)
        self.assertEqual(
            Counter(g['category'] for g, c in rows.values()), Counter(recording=24, preview=75, empty=15)
        )
        for path, (g, c) in rows.items():
            if not self.before[path]:
                continue
            keeper = next(row['path'] for row in g['copies'] if row['asset'] == g['keep'])
            self.assertEqual(keeper, card(6) + path[len(card(6)) :])
            self.assertEqual(self.before[keeper], self.before[path])
        outcome = {}
        self.assertEqual(
            duplicates.change(self.project, request(snapshot, self.expected), outcome=outcome), 114
        )
        self.assertEqual(outcome['freed_bytes'], sum(len(self.before[p]) for p in self.expected))
        self.assert_intact(self.expected)
        # A new Python process must not revive deleted extras or queue the unique shots.
        import subprocess
        import sys

        code = (
            'from pathlib import Path; import sys; from ditnotes.duplicates import review; '
            'assert not review(Path(sys.argv[1]),disk=True)["groups"]'
        )
        subprocess.run(
            [sys.executable, '-c', code, str(self.project)],
            cwd=Path(__file__).resolve().parents[1],
            check=True,
            timeout=20,
        )
        self.assert_intact(self.expected)

    def test_partial_across_three_categories(self):
        snapshot = duplicates.review(self.project, disk=True)
        selected = {relative(19, 1, 'MP4'), relative(20, 1, 'LRF'), relative(19, 27, 'LRF')}
        self.assertEqual(duplicates.change(self.project, request(snapshot, selected)), 3)
        self.assert_intact(selected)
        self.assertEqual(set(choices(duplicates.review(self.project, disk=True))), self.expected - selected)
