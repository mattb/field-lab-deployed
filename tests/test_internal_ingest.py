import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from deploy import field
from ditnotes import ingest_events as events

class InternalIngest(unittest.TestCase):
    def test_data_not_arbitrary_internal_folder(self):
        with tempfile.TemporaryDirectory() as base:
            mount=Path(base).resolve()
            root=mount/'Users'/'editor'/'Field Lab 2027'/'Ingests'
            root.mkdir(parents=True)
            config=dict(volume_mount=str(mount),ingest_root=str(root))
            with patch.object(events,'DATA_VOLUME',mount):
                self.assertEqual(events.check_ingest_folder(config),root.stat().st_dev)
                with self.assertRaises(events.IngestDriveUnavailable):
                    events.mounted_ingest_drive(root)
                with patch.object(Path,'samefile',return_value=True):
                    self.assertEqual(events.ingest_destination('/Users/editor/Field Lab 2027/Ingests/day',config),root/'day')
                    self.assertEqual(events.ingest_destination('/Users/editor',{'volume_mount':'/Volumes/A'}),Path('/Users/editor'))
                root.rmdir()
                with self.assertRaises(events.IngestDriveUnavailable):
                    events.check_ingest_folder(config)

    def test_health_requires_accessible_destination(self):
        with tempfile.TemporaryDirectory() as base:
            home=Path(base)
            (home/'shared').mkdir()
            with patch.object(field.manager,'status',return_value={'current':base}), patch.object(field.manager,'validate_shared'), patch.object(field.manager,'verify_bootstrap'), patch.object(field.manager,'offline_check',return_value={'ready':True}) as offline, patch.object(field.subprocess,'run') as probe:
                result=field.doctor(home)
                self.assertTrue(result['software_ready'])
                self.assertFalse(result['ready'])
                offline.assert_called_once()
                probe.assert_not_called()
                (home/'shared/config.json').write_text('{}')
                probe.return_value.returncode=1
                self.assertFalse(field.doctor(home)['ready'])
                probe.return_value.returncode=0
                self.assertTrue(field.doctor(home)['ready'])
