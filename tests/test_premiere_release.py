import json
from pathlib import Path
import shutil
import tempfile
import unittest
import zipfile

from deploy import check_premiere_release as gate


class PremiereReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for rel in ('docs/PREMIERE-UPDATE.md', 'FIELD-LAB-RELEASE.json', 'deploy/premiere-release.json'):
            (self.root / rel).parent.mkdir(exist_ok=True)
            shutil.copyfile(gate.ROOT / rel, self.root / rel)
        self.source = self.root / 'premiere-plugin'
        self.source.mkdir()
        version = json.loads((gate.ROOT / 'premiere-plugin/manifest.json').read_text())['version']
        self.ccx = self.root / f'Field-Lab-Premiere-{version}.ccx'
        with zipfile.ZipFile(self.ccx, 'w') as archive:
            for rel in gate.premiere.FILES:
                path = self.source / rel
                path.parent.mkdir(exist_ok=True)
                shutil.copyfile(gate.ROOT / 'premiere-plugin' / rel, path)
                archive.write(path, rel)
        # Exercise generation in isolation. CI separately checks the actual release receipt.
        _, self.digest = gate.check(self.root, self.ccx, record=True)
        self.guide = self.root / 'docs/PREMIERE-UPDATE.md'

    def test_stale_instructions(self):
        original = self.guide.read_text()
        tag = json.loads((self.root / 'FIELD-LAB-RELEASE.json').read_text())['tag']
        for old, stale in [(self.digest, '0' * 64), (tag, 'wrong-tag'),
                           (self.ccx.name, 'wrong.ccx'), (gate.STAGE, gate.STAGE + '9')]:
            with self.subTest(old=old):
                self.guide.write_text(original.replace(old, stale))
                with self.assertRaisesRegex(ValueError, 'stale'):
                    gate.check(self.root)

    def test_record_and_check_exact_archive(self):
        gate.check(self.root, self.ccx, record=True)
        gate.check(self.root, self.ccx)
        with zipfile.ZipFile(self.ccx, 'a') as archive:
            archive.comment = b'repackaged'
        with self.assertRaisesRegex(ValueError, 'checksum'):
            gate.check(self.root, self.ccx)

    def test_changed_panel_rejects_old_package_before_writing(self):
        before = self.guide.read_bytes()
        with (self.source / 'index.html').open('a') as stream:
            stream.write('\n<!-- changed panel -->')
        with self.assertRaisesRegex(ValueError, 'Panel changed'):
            gate.check(self.root)
        with self.assertRaisesRegex(ValueError, 'differs'):
            gate.check(self.root, self.ccx, record=True)
        self.assertEqual(before, self.guide.read_bytes())

    def test_wrong_tag_and_version(self):
        with self.assertRaisesRegex(ValueError, 'tag differs'):
            gate.check(self.root, tag='wrong')
        manifest = self.source / 'manifest.json'
        data = json.loads(manifest.read_text())
        data['version'] = '999.0.0'
        manifest.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, 'migration'):
            gate.check(self.root)
