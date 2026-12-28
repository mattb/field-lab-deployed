import http.client,importlib,sys,tempfile,json,threading,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from ditnotes.project_store import ProjectStore
from ditnotes.search_projection import project_documents
from ditnotes.server import create_server
class Backend:
 def __init__(self,*args,**kw):pass
 def close(self):pass
 def readiness(self):return {'ready':False}
class API(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.project=Path(self.temp.name);notes=self.project/'_DIT_NOTES';notes.mkdir()
  cat={'project':{'id':'fixture','name':'Fixture'},'assets':[{'id':'clip','content_id':'sha','name':'clip.mp4','duration':10,'relative_path':'clip.mp4','highlights':[{'seconds':1,'note':'Forest portrait','image_url':'/notes/f.jpg'}],'transcript':[{'start':0,'end':3,'text':'Hello'}]}]};(notes/'catalog.json').write_text(json.dumps(cat))
  with ProjectStore(notes/'project.sqlite3',project_id='fixture') as s:
   self.person=s.provisional_speaker('sha','speaker0',0,3)['person_id'];self.face=s.assign_face('sha',1,None,'testface',.5,bbox=[.1,.1,.5,.5],frame_ref='/notes/f.jpg')['face_id']
  with patch('ditnotes.server.SearchBackend',Backend),patch('ditnotes.metadata_api.MetadataAPI._loop',return_value=None):self.server=create_server(self.project,0,ROOT)
  self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
 def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join();self.temp.cleanup()
 def request(self,path,value=None,origin=None):
  c=http.client.HTTPConnection('127.0.0.1',self.server.server_port);h={}
  if value is not None:h['Content-Type']='application/json'
  if origin:h['Origin']=origin
  c.request('POST' if value is not None else 'GET',path,json.dumps(value) if value is not None else None,h);r=c.getresponse();body=r.read();status=r.status;c.close();return status,body
 def test_distinct_namesakes_are_explicit_and_survive_a_retried_save(self):
  def post(payload):
   status,body=self.request('/api/people/assign',dict(content_id='sha',**payload))
   self.assertEqual(status,200,body)
   return json.loads(body)['person_id']
  original=post(dict(name='Sam Bell'))
  self.assertEqual(original,post(dict(name='sam  bell')))
  create=dict(name='Sam Bell',create_new=True,request_id='second-sam')
  second=post(create)
  self.assertNotEqual(original,second)
  self.assertEqual(second,post(create))
  self.assertEqual(self.request('/api/people/assign',dict(content_id='sha',name='Sam Bell'))[0],400)
  review=json.loads(self.request('/api/people/review?summary=1')[1])
  self.assertEqual({p['id'] for p in review['people'] if p['name']=='Sam Bell'},{original,second})
  status,body=self.request('/api/people/reject',dict(person_a=original,person_b=second,base_revision=review['edit_revision']))
  self.assertEqual(status,200,body)
  self.assertIn(sorted([original,second]),json.loads(self.request('/api/people/review?summary=1')[1])['rejected_pairs'])
 def test_unrelated_clip_edits_do_not_block_manual_person_addition(self):
  catalog=self.project/'_DIT_NOTES/catalog.json'
  data=json.loads(catalog.read_text())
  data['assets'].append(dict(id='other',content_id='other',name='other.mp4',relative_path='other.mp4'))
  catalog.write_text(json.dumps(data))
  revision=json.loads(self.request('/api/people/review?content_id=sha')[1])['edit_revision']
  def assign(clip,**target):
   status,body=self.request('/api/people/assign',dict(content_id=clip,base_revision=revision,**target))
   self.assertEqual(status,200,body)
   return json.loads(body)['person_id']
  other=assign('other',name='Other')
  sam=assign('sha',name='Sam')
  self.assertEqual(assign('sha',person_id=other),other)
  people=json.loads(self.request('/api/people/review?content_id=sha')[1])['people']
  self.assertEqual({p['id'] for p in people if p['manual_contents']},{sam,other})
 def test_manual_person_added_renamed_and_removed_by_http(self):
  def read(path,body=None,status=200):
   actual,data=self.request('/api/'+path,body)
   self.assertEqual(actual,status,data)
   return json.loads(data)
  edit=dict(content_id='sha',name='Sam',request_id='add-sam')
  read('people/assign',dict(edit,content_id='missing'),400)
  result=read('people/assign',edit)
  self.assertEqual(read('people/assign',edit),result)
  pid=result['person_id']
  def lookup(path):
   return next(p for p in read(path)['people'] if p['id']==pid)
  person=lookup('browse')
  self.assertEqual(person['contents'],['sha'])
  self.assertEqual(person['manual_contents'],['sha'])
  self.assertFalse(person['heard_contents'] or person['visible_contents'])
  person=lookup('people/review?content_id=sha')
  self.assertEqual(person['appearances'],[dict(content_id='sha',visible=False,heard=False,manual=True,seconds=0)])
  read('people/name',dict(person_id=pid,name='Sam Jones',base_revision=result['revision'],baseline=dict(name='Sam',name_conflict=False)))
  self.assertEqual(lookup('people/review?summary=1')['name'],'Sam Jones')
  remove=dict(content_id='sha',person_id=pid)
  read('people/unassign',remove)
  self.assertFalse(lookup('browse')['contents'])
  self.assertFalse(any(p['id']==pid for p in read('people/review?content_id=sha')['people']))
  read('people/assign',remove)
  self.assertEqual(read('annotations-state')['manual_person_assignments'],[remove])
  other=read('people/assign',dict(content_id='sha',name='Sam J'))
  merge=read('people/combine-many',dict(person_ids=[pid,other['person_id']],name='Sam Jones',base_revision=other['revision']))
  read('people/assign',dict(content_id='sha',person_id=other['person_id'],base_revision=other['revision']),400)
  read('people/unassign',dict(remove,base_revision=other['revision']),409)
  read('people/undo',dict(event_id=merge['event_id'],base_revision=read('people/review?summary=1')['edit_revision']))
  self.assertEqual(len(read('annotations-state')['manual_person_assignments']),2)
 def test_unified_names_notes_projection_and_explicit_link(self):
  for path,value in [('/api/name',{'person_id':self.person,'name':'Xi'}),('/api/face/name',{'face_id':self.face,'name':'Portrait'}),('/api/annotation',{'content_id':'sha','text':'Evening pickup','metadata':{'tags':['north field']},'start':1,'end':2})]:self.assertEqual(self.request(path,value)[0],200)
  state=json.loads(self.request('/api/annotations-state')[1]);self.assertIsNone(state['faces'][0]['voice_link']);self.assertNotIn('embedding',state['observations'][0]);self.assertNotIn('embedding',state['face_observations'][0]);catalog=json.loads(self.request('/api/catalog')[1]);self.assertNotIn('search_projection',catalog);self.assertIn('north field',state['annotations'][0]['metadata']['tags'])
  self.assertEqual(self.request('/api/face/link',{'face_id':self.face,'person_id':self.person})[0],200)
  with ProjectStore(self.project/'_DIT_NOTES/project.sqlite3',project_id='fixture') as store:catalog['search_projection']=project_documents(catalog,store)
  (self.project/'_DIT_NOTES/catalog.json').write_text(json.dumps(catalog))
  catalog=json.loads(self.request('/api/catalog')[1]);self.assertEqual(next(d for d in catalog['search_projection']['documents'] if d['kind']=='visual')['personNames'],['Xi']);self.assertEqual(self.request('/api/face/unlink',{'face_id':self.face})[0],200)
 def test_named_identity_merge_cross_clip_projection(self):
  with ProjectStore(self.project/'_DIT_NOTES/project.sqlite3',project_id='fixture') as s:
   other=s.provisional_speaker('otherclip','speaker0',0,3)['person_id'];s.name_person(other,'Ariel')
   face2=s.assign_face('otherclip',2,None,'testface',.5,bbox=[.1,.1,.5,.5])['face_id'];s.name_face(face2,'Ariel portrait')
  self.assertEqual(self.request('/api/people/merge',{'source_id':self.person,'target_id':other})[0],200)
  self.assertEqual(self.request('/api/face/merge',{'source_id':self.face,'target_id':face2})[0],200)
  with ProjectStore(self.project/'_DIT_NOTES/project.sqlite3',project_id='fixture') as s:
   cat=json.loads((self.project/'_DIT_NOTES/catalog.json').read_text());docs=project_documents(cat,s)['documents'];self.assertEqual(next(d for d in docs if d['kind']=='speech')['personNames'],['Ariel']);self.assertEqual(next(d for d in docs if d['kind']=='visual')['faceNames'],['Ariel portrait'])
 def test_suggestion_requires_accept_and_preserves_source(self):
  with ProjectStore(self.project/'_DIT_NOTES/project.sqlite3',project_id='fixture') as store:
   source=store.add_annotation('oldsha','Operator location note',metadata={'tags':['north field']})
   links=store.suggest_links('sha',[1,0],{'oldsha':{'vector':[1,0],'model_revision':'clip-test'}},'clip-test')
   link=links[0]['id']
  before=json.loads(self.request('/api/annotations-state')[1]);self.assertFalse(any(a['content_id']=='sha' for a in before['annotations']));self.assertEqual(self.request('/api/link/accept',{'link_id':link})[0],200)
  after=json.loads(self.request('/api/annotations-state')[1]);self.assertTrue(any(a['id']==source and a['source']=='operator' for a in after['annotations']));accepted=next(a for a in after['annotations'] if a['content_id']=='sha');self.assertNotEqual(accepted['source'],'operator');self.assertTrue(accepted['source_id'])
 def test_tag_removal_when_verification_merges_with_an_earlier_copy(self):
  catalog=self.project/'_DIT_NOTES/catalog.json'
  data=json.loads(catalog.read_text())
  data['assets'].append({'id':'early','content_id':'early','name':'2.mp4','relative_path':'2.mp4'})
  catalog.write_text(json.dumps(data))
  post=lambda **edit:self.request('/api/asset-tags',dict(content_id='early',**edit))
  self.assertEqual(post(tags=['Mistake'],base_revision=0)[0],200)
  with ProjectStore(self.project/'_DIT_NOTES/project.sqlite3','fixture') as store:
   store.set_asset_tags('sha',['Keep me'],0)
   store.bind_content('early','sha')
  self.assertEqual(post(tags=[],base_revision=1)[0],409)
  status,body=post(tags=[],base_revision=1,base_content_id='early',base_tags=['Mistake'])
  self.assertEqual(status,200,body)
  self.assertEqual([t['name'] for t in json.loads(body)['tags']],['Keep me'])
  self.assertEqual(post(tags=[],base_revision=1,base_content_id='sha',base_tags=['Keep me'])[0],409)
 def test_clip_scoped_read_copy_undo_and_retry(self):
  catalog=self.project/'_DIT_NOTES/catalog.json'
  data=json.loads(catalog.read_text())
  data['assets'].append({'id':'second','content_id':'pending','name':'2.mp4','relative_path':'2.mp4'})
  catalog.write_text(json.dumps(data))
  for key,end in [('sha',12),('pending',1)]:
   status,body=self.request('/api/annotation',{'content_id':key,'text':'Invalid','start':0,'end':end})
   self.assertEqual(status,400,body)
  post={'request_id':'field-test','content_id':'sha','text':'Observed fish'}
  status,body=self.request('/api/annotation',post)
  self.assertEqual(status,200,body)
  self.assertEqual(self.request('/api/annotation',post)[1],body)
  self.assertEqual(self.request('/api/annotation',dict(post,text='Different'))[0],400)
  status,body=self.request('/api/metadata/copy',{'request_id':'copy','source':'sha','targets':['pending']})
  self.assertEqual(status,200,body)
  event=json.loads(body)['event_id']
  status,body=self.request('/api/annotations-state?content_id=pending')
  self.assertEqual(status,200,body)
  result=json.loads(body)
  self.assertNotIn('observations',result)
  self.assertEqual([n['text'] for n in result['annotations']],['Observed fish'])
  self.assertEqual(self.request('/api/metadata/undo-copy',{'event_id':event})[0],200)
  self.assertFalse(json.loads(self.request('/api/annotations-state?content_id=pending')[1])['annotations'])
  self.assertEqual(len(json.loads(self.request('/api/annotations-state?content_id=sha')[1])['annotations']),1)
 def test_last_copy_on_destination_survives_navigation_noop_and_binding(self):
  p=self.project/'_DIT_NOTES/catalog.json'
  catalog=json.loads(p.read_text())
  catalog['assets']=[{'id':c,'content_id':c,'name':c+'.mp4','relative_path':c+'.mp4'} for c in 'ABCD']
  p.write_text(json.dumps(catalog))
  def post(path,data):
   status,body=self.request('/api/'+path,data)
   self.assertEqual(status,200,body)
   return json.loads(body)
  def last(key):
   status,body=self.request('/api/annotations-state?content_id='+key)
   self.assertEqual(status,200,body)
   return json.loads(body)['last_copy']
  for source in 'AB':
   post('annotation',dict(content_id=source,text='From '+source))
   post('asset-tags',dict(content_id=source,tags=[source],base_revision=0))
  outgoing=post('metadata/copy',dict(source='B',targets=['C','D']))
  incoming=post('metadata/copy',dict(source='A',targets=['B']))
  self.assertFalse(post('metadata/copy',dict(source='A',targets=['B']))['changed'])
  self.assertEqual(last('B')['id'],incoming['event_id'])
  self.assertEqual(last('B')['target'],'B')
  self.assertIsNone(last('C'))  # one target must not offer undo of a whole batch
  db=self.project/'_DIT_NOTES/project.sqlite3'
  with ProjectStore(db,'fixture') as s:s.bind_content('B','bound-B')
  catalog['assets'][1]['content_id']='bound-B'
  p.write_text(json.dumps(catalog))
  event=last('bound-B')
  self.assertEqual(event['target'],'bound-B')
  self.assertEqual(post('metadata/undo-copy',dict(event_id=event['id']))['changed'],1)
  self.assertEqual(last('bound-B')['id'],outgoing['event_id'])
  with ProjectStore(db,'fixture') as s:
   for key in ['bound-B','C','D']:
    self.assertEqual([n['text'] for n in s.annotations(key)],['From B'])
    self.assertEqual([t['name'] for t in s.asset_tags(key)['tags']],['B'])
 def test_same_origin_and_unknown_clip(self):
  self.assertEqual(self.request('/api/name',{'person_id':self.person,'name':'Other'},origin='https://example.com')[0],403);self.assertEqual(self.request('/api/annotation',{'content_id':'other','text':'No'})[0],400)
if __name__=='__main__':unittest.main()
