"""Portable OffShoot logs explain failed transfers without importing files."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from ditnotes.failed_transfers import failed_folders, transfer_evidence, _relative


class TransferEvidence(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.project = self.home / 'Drive Name' / 'Ingests'
        self.rel = '20261201/Pocket4P-B-019'
        self.card = self.project / self.rel
        self.card.mkdir(parents=True)
        self.logs = self.project.parent / 'Transfer Logs' / '2026-12-01'
        self.logs.mkdir(parents=True)
        home = patch.object(Path, 'home', return_value=self.home)
        home.start()
        self.addCleanup(home.stop)

    def log(self, status='failed', started='20:43:10', name='019', destination=None, logs=None):
        data = dict(
            version='1.1',
            systemInfo='OffShoot 26.3 (2054)',
            status=status,
            reason='sourceConnectionLost' if status == 'failed' else None,
            started=f'2026-12-01T{started}+13:00',
            destination={'path': str(destination or self.card)},
        )
        target = (logs or self.logs) / (name + '.json')
        target.write_text(json.dumps(data))
        return target

    def text(self, destination):
        name = 'OffShoot Log - 2026-12-01 at 20.43.10 - Pocket4P-B - Drive Name.txt'
        text = f"""OffShoot 26.3 (2054) - macOS

Source: /Pocket4P-B
Destination: {destination}

Started: 12/1/26, 8:43:10 PM
Finished: 12/1/26, 8:45:32 PM

Status: Failed
Reason: Source connection lost

-- Transferred files --
#1: DJI.MP4
Status: verified
"""
        (self.logs / name).write_text(text)

    def test_failed_receipt_and_retry(self):
        self.log()
        self.assertEqual(transfer_evidence(self.project), ({self.rel: 'Source connection lost'}, set()))
        self.log('copying', '20:45:00', 'next')
        self.assertEqual(transfer_evidence(self.project), ({}, {self.rel}))
        self.log('success', '21:00:00', 'retry')
        self.assertEqual(transfer_evidence(self.project), ({}, set()))

    def test_text_header_survives_different_asset_status(self):
        self.text(self.card)
        self.assertEqual(failed_folders(self.project), {self.rel: 'Source connection lost'})
        self.log('success', '20:55:10', 'retry')
        self.assertEqual(failed_folders(self.project), {})

    def test_local_log_resolves_conflict_with_portable_log(self):
        self.log()
        app = self.home / 'Library/Application Support/OffShoot/Transfer Logs'
        app.mkdir(parents=True)
        self.log('success', logs=app)
        self.assertEqual(failed_folders(self.project), {})

    def test_later_failed_attempt_with_same_camera_and_new_counter_is_independent(self):
        self.log('success')
        later = self.card.with_name('Pocket4P-B-020')
        later.mkdir()
        self.log('failed', '21:00:00', '020', later)
        self.assertEqual(
            failed_folders(self.project), {'20261201/Pocket4P-B-020': 'Source connection lost'}
        )

    def test_logs_for_other_roots_and_symlinks_ignored(self):
        other = self.home / 'Another Drive' / 'Ingests' / self.rel
        other.mkdir(parents=True)
        self.log(destination=other)
        self.log(name='parent', destination=self.card / '..' / self.card.name)
        self.log(name='nested', destination=self.card / 'DCIM')
        self.log(name='day', destination=self.card.parent)
        target = self.log(name='hidden').rename(self.home / 'other.json')
        (self.logs / 'link.json').symlink_to(target)
        (self.logs / 'bad.json').write_text('{')
        self.assertEqual(failed_folders(self.project), {})
        self.card.rmdir()
        self.card.symlink_to(other, target_is_directory=True)
        self.log(name='symlink')
        self.assertEqual(failed_folders(self.project), {})

    def test_text_drive_spelling_is_scoped_to_exact_volume(self):
        project = Path('/Volumes/Drive Name/Ingests')
        destination = Path('/Drive Name/Ingests') / self.rel
        self.assertEqual(_relative(project, destination, True), Path(self.rel))
        self.assertIsNone(_relative(project, destination, False))
        self.assertIsNone(_relative(project, Path('/Drive Name Annex/Ingests') / self.rel, True))
        self.assertIsNone(_relative(project, Path('/Drive Name/Ingests 2') / self.rel, True))

    def test_never_return_arbitrary_log_messages(self):
        path = self.log()
        data = json.loads(path.read_text())
        data['reason'] = 'private source and folder information'
        path.write_text(json.dumps(data))
        self.assertEqual(failed_folders(self.project), {self.rel: 'Transfer failed'})
