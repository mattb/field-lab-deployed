"""Autosaved operator notes can become timed after the first write."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ditnotes.metadata_api import MetadataAPI


class AutosaveTest(unittest.TestCase):
    def setUp(self):
        fixture=TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        root=Path(fixture.name)
        (root/'_DIT_NOTES').mkdir()
        catalog={'project':{'id':'autosave'},'assets':[{'id':'clip','duration':12}]}
        server=SimpleNamespace(project=root,catalog=SimpleNamespace(read=lambda:catalog))
        with patch.object(MetadataAPI,'_loop',return_value=None):
            self.api=MetadataAPI(server)
            self.addCleanup(self.api.close)
        self.base={'text':'Fish','metadata':{'tags':[]},'start':None,'end':None}
        result=self.api.mutate('/api/annotation',dict(self.base,content_id='clip',request_id='create'))
        self.update=dict(self.base,annotation_id=result['annotation_id'],request_id='update',baseline=self.base,start=1,end=2)

    def test_recovery_and_conflicting_range(self):
        send=lambda v:self.api.mutate('/api/annotation/update',v)
        self.assertEqual(send(self.update),send(self.update))
        with self.assertRaisesRegex(ValueError,'changed elsewhere'):
            send(dict(self.update,request_id='different',end=4))
        notes=self.api.clip_notes('clip')['annotations']
        self.assertEqual(len(notes),1)
        self.assertEqual((notes[0]['start'],notes[0]['end']),(1,2))
        send(dict(self.update,baseline=dict(self.base,start=1,end=2),start=None,end=None,request_id='clear'))
        self.assertIsNone(self.api.clip_notes('clip')['annotations'][0]['start'])

    def test_invalid_bounds_and_legacy_preservation(self):
        for start,end in [(0,13),(None,1),(-1,1),(3,2)]:
            with self.assertRaises(ValueError):
                self.api.mutate('/api/annotation/update',dict(self.update,start=start,end=end))
        self.api.mutate('/api/annotation/update',self.update)
        self.api.mutate('/api/annotation/update',dict(annotation_id=self.update['annotation_id'],
            baseline={'text':'Fish','metadata':{'tags':[]}},text='Fish at dusk'))
        saved=self.api.clip_notes('clip')['annotations'][0]
        self.assertEqual((saved['text'],saved['start'],saved['end']),('Fish at dusk',1,2))
