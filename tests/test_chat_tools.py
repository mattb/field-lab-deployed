import unittest
from types import SimpleNamespace
from ditnotes.chat_tools import FootageTools

class Tools(unittest.TestCase):
 def test_together_is_an_identity_constraint_not_a_clip_embedding_query(self):
  t=FootageTools.__new__(FootageTools);t.notify=lambda *a:None;t.pool={};calls=[]
  t.person=lambda name:{'faces':[{'id':name.lower(),'name':name}]}
  row={'id':'both','assetId':'clip','contentId':'content','path':'clip.mp4','title':'clip.mp4','seconds':12,'kind':'visual','text':'Two people','faceIds':['vince','howard']}
  def call(**kw):calls.append(kw);return {'rows':[row]}
  t.call=call;t.frames=lambda ids:SimpleNamespace(content=[])
  result=t.search_shots(['Vince','Howard'],'together in the same frame')
  self.assertEqual(calls,[{'action':'identity','filters':{'faceGroups':[['vince'],['howard']]}}])
  self.assertEqual(result.return_value['candidate_count'],1);self.assertEqual(t.combined_search['scene'],'')
 def test_person_lookup_filters_face_ids_without_embedding_the_name(self):
  t=FootageTools.__new__(FootageTools);t.notify=lambda *a:None;t.pool={};calls=[]
  t.person=lambda name:{'faces':[{'id':'face_vince','name':name}],'voices':[]}
  row={'id':'shot','assetId':'clip','contentId':'content','path':'clip.mp4','title':'clip.mp4','seconds':12,'kind':'visual','text':'Red suspenders','faceIds':['face_vince'],'faceNames':['Vince']}
  def call(**kw):calls.append(kw);return {'rows':[row]}
  t.call=call
  t.frames=lambda ids:SimpleNamespace(return_value={'frames':[]},content=[])
  def present(ids):raise AssertionError('Research must not publish candidates')
  t.present=present
  r=t.search_person('Vince')
  self.assertEqual(calls,[{'action':'identity','filters':{'faceId':'face_vince'}}])
  self.assertEqual(r.return_value['matching_sampled_frames'],1);self.assertIn('shot',t.pool)
  self.assertTrue(r.return_value['candidate_only']);self.assertNotIn('opened_shots',r.return_value)
 def test_failed_final_answer_discards_staged_person_examples(self):
  from ditnotes.chat_answer import ChatAnswer
  t=FootageTools.__new__(FootageTools);t.shown=[{'id':'naboo-only'}]
  t.commit_answer(ChatAnswer(outcome='not_verified',answer="I couldn't verify a matching shot.",result_ids=[]))
  self.assertEqual(t.shown,[])
 def test_partial_person_match_cannot_be_published_as_conjunction(self):
  from ditnotes.chat_answer import ChatAnswer,VisualEvidence
  t=FootageTools.__new__(FootageTools);t.required_face_groups=[['vince'],['naboo']];t.combined_search={'scene':'shop'};t.inspected={'shot'}
  t.pool={'shot':{'kind':'visual','faceIds':['naboo','bollo']}}
  a=ChatAnswer(outcome='matched',answer='A match',result_ids=['shot'],visual_evidence=[VisualEvidence(result_id='shot',visible_support='Interior')])
  with self.assertRaisesRegex(ValueError,'all requested'):t.validate_answer(a)
 def test_named_face_provenance_is_distinct_from_caption_and_voice(self):
  t=FootageTools.__new__(FootageTools)
  t.identity_state={'faces':[{'id':'face_1','name':'Vince','voice_link':None}]}
  row={'id':'shot','assetId':'clip','title':'Clip.mp4','kind':'visual','seconds':194,'text':'Person in red suspenders','source':'ai_visual','faceIds':['face_1'],'faceNames':[],'personNames':[],'identityBasis':'visual_face'}
  r=t.compact(row)
  self.assertEqual(r['visible_names'],['Vince'])
  self.assertEqual(r['text_source'],'ai_visual')
  self.assertEqual(r['face_identity_evidence'][0]['name_source'],'operator_face_group_label')
  self.assertIsNone(r['face_identity_evidence'][0]['voice_link'])
 def test_explanation_joins_current_label_to_the_exact_visual_observation(self):
  t=FootageTools.__new__(FootageTools);t.notify=lambda *a:None
  t.pool={'shot':{'id':'shot','assetId':'clip','title':'Clip.mp4','kind':'visual','seconds':194,'text':'Red suspenders','faceIds':['face_1'],'faceNames':['Old label']}}
  t.assets={'clip':{'content_id':'content'}}
  state={'faces':[{'id':'face_1','name':'Vince'}],'face_observations':[{'content_id':'content','face_id':'face_1','seconds':194,'bbox':[.1,.1,.3,.4]},{'content_id':'content','face_id':'other','seconds':20}]}
  t.server=SimpleNamespace(metadata=SimpleNamespace(state=lambda:state))
  r=t.explain_identity('shot')
  self.assertEqual(r['visible_names'],['Vince'])
  self.assertEqual(len(r['face_observations']),1)
  self.assertEqual(r['face_observations'][0]['bbox'],[.1,.1,.3,.4])
 def test_face_identity_uses_face_filter_in_shared_index(self):
  t=FootageTools.__new__(FootageTools);t.notify=lambda *_:None;t.pool={};calls=[]
  t.infer=lambda *a:{'vectors':[[1]]}
  def call(**kw):calls.append(kw);return {'rows':[]}
  t.call=call
  t.search('Ariel',person_id='face_123')
  self.assertEqual(calls[0]['filters'],{'faceId':'face_123'})
  t.search('Ariel',person_id='person_123')
  self.assertEqual(calls[1]['filters'],{'personId':'person_123'})
 def test_duplicate_evidence_becomes_one_grounded_shot(self):
  t=FootageTools.__new__(FootageTools);t.notify=lambda *_:None;t.pool={}
  for key,kind,time in [('spoken','speech',14.48),('visual','visual',14.014)]:
   t.pool[key]={'id':key,'kind':kind,'seconds':time,'contentId':'sha','assetId':'clip','title':'Trailer.mp4','text':'Bison','image':'/notes/frame.jpg'}
  result=t.present(['spoken','visual']);self.assertEqual(len(t.shown),1);self.assertEqual(t.shown[0]['seconds'],14.014);self.assertEqual({r['id'] for r in t.shown[0]['evidence']},{'spoken','visual'});self.assertIn('#shot=visual',result['shots'][0]['citation_url'])
 def test_transcript_poster_cannot_masquerade_as_a_timed_visual_frame(self):
  t=FootageTools.__new__(FootageTools);t.pool={'speech':{'kind':'speech','image':'/notes/poster.jpg'}}
  with self.assertRaisesRegex(ValueError,'thumbnails are not timed frames'):t.frames(['speech'])
 def test_unknown_retrieval_id_cannot_open_a_file(self):
  t=FootageTools.__new__(FootageTools);t.pool={}
  with self.assertRaisesRegex(ValueError,'retrieved'):t.present(['../../private'])



class DocumentaryQuestions(unittest.TestCase):
    def setUp(self):
        from ditnotes.chat_answer import ChatAnswer
        self.answer=lambda key:ChatAnswer(outcome='matched',answer='Found a match.',result_ids=[key])
        self.state={
            'faces':[{'id':'face_s','name':'Sam'},{'id':'face_j','name':'Jordan'}],
            'people':[{'id':'voice_s','name':'Sam'},{'id':'voice_j','name':'Jordan'}],
        }
        t=self.tools=FootageTools.__new__(FootageTools)
        t.server=SimpleNamespace(metadata=SimpleNamespace(state=lambda:self.state))
        t.notify=lambda *args:None
        t.shown=[]
        t.inspected={'sam','both','crop'}
        def row(key,kind,text,**extra):
            return dict(id=key,kind=kind,text=text,assetId='camera',contentId='sha',
                        path='first.mov',title='first.mov',seconds=0,**extra)
        t.pool={
            'both':row('both','visual','Two at the lake',faceIds=['face_s','face_j']),
            'sam':row('sam','visual','One at the lake',faceIds=['face_s']),
            'crop':row('crop','face','Sam',faceIds=['face_s']),
            'quote':row('quote','speech','We need to reshoot!',speakerIds=['voice_s']),
            'mention':row('mention','speech','Sam crossed the sea ice.',speakerIds=['voice_j']),
            'near':row('near','speech','A sample of sea ice.',speakerIds=['voice_j']),
            'note':row('note','operator','Sam crossed the sea ice.',personIds=['voice_s']),
        }

    def test_face_label_never_requires_speaker_on_screen(self):
        t=self.tools
        for faces in [[],self.state['faces']]:
            self.state['faces']=faces
            t.configure_request('Find where Sam says “We need to reshoot”.')
            t.commit_answer(self.answer('quote'))
            self.assertEqual(t.shown[0]['selection'],'verified_match')
            for key in ('sam','mention','note'):
                with self.assertRaises(ValueError):t.validate_answer(self.answer(key))
        t.pool['quote']['speakerIds']=['voice_j']
        with self.assertRaises(ValueError):t.validate_answer(self.answer('quote'))

    def test_mention_requires_spoken_words_not_metadata_or_part_of_another_word(self):
        t=self.tools
        for query in ['Find someone mentioning Sam','Where is Sam mentioned?', 'Find Jordan talking about Sam','What did Jordan say about Sam?']:
            t.configure_request(query)
            t.commit_answer(self.answer('mention'))
            self.assertEqual(t.shown[0]['id'],'mention')
            for key in ('sam','quote','note','near'):
                with self.assertRaises(ValueError):t.validate_answer(self.answer(key))

    def test_without_filters_before_sampling_and_rejects_crop(self):
        t=self.tools
        t.configure_request('Show me Sam without Jordan')
        t.person=lambda name:{'faces':[{'id':'face_s','name':name}]}
        t.frames=lambda ids:SimpleNamespace(content=[])
        t.call=lambda **kw:{'rows':[t.pool['both']]*4+[t.pool['sam']]}
        result=t.search_shots(['Sam','Jordan'])
        self.assertEqual([c['id'] for c in result.return_value['candidates']],['sam'])
        t.commit_answer(self.answer('sam'))
        for key in ('both','crop','quote'):
            with self.assertRaises(ValueError):t.validate_answer(self.answer(key))

    def test_quoted_labels_do_not_cancel_visual_conditions(self):
        t=self.tools
        t.configure_request('Show me "Sam" without "Jordan"')
        t.pool['other']=dict(t.pool['sam'],id='other',faceIds=[])
        t.inspected.add('other')
        t.commit_answer(self.answer('sam'))
        for key in ('both','other','quote'):
            with self.assertRaises(ValueError):t.validate_answer(self.answer(key))
        t.configure_request('Where does Jordan say “Sam”?')
        t.commit_answer(self.answer('mention'))

    def test_visible_speakers_require_both_kinds_of_evidence_at_the_same_time(self):
        t=self.tools
        t.documents=[dict(t.pool['quote'],end=3)]
        t.person=lambda name:{'faces':[f for f in self.state['faces'] if f['name']==name]}
        t.frames=lambda ids:SimpleNamespace(content=[])
        t.call=lambda **kw:{'rows':[dict(t.pool['both'],seconds=3)]*3+[t.pool['sam'],t.pool['both']]}
        for prompt,people,key in [
            ('Show Sam talking on camera',['Sam'],'sam'),
            ('Show Sam talking to Jordan',['Sam','Jordan'],'both'),
            ('Show Sam and Jordan talking',['Sam','Jordan'],'both'),
        ]:
            with self.subTest(prompt=prompt):
                t.configure_request(prompt)
                result=t.search_shots(people)
                candidates=getattr(result,'return_value',result)['candidates']
                if 'and' in prompt:
                    self.assertFalse(candidates)
                    t.documents[0]['speakerIds'].append('voice_j')
                    candidates=t.search_shots(people).return_value['candidates']
                self.assertEqual(candidates[0]['id'],key)
                self.assertEqual(candidates[0]['dialogue']['text'],t.pool['quote']['text'])
                t.commit_answer(self.answer(key))
                with self.assertRaises(ValueError):t.validate_answer(self.answer('quote'))
                if len(people)>1:
                    with self.assertRaises(ValueError):t.validate_answer(self.answer('sam'))
                t.pool[key]['seconds']=3
                with self.assertRaises(ValueError):t.validate_answer(self.answer(key))
                t.pool[key]['seconds']=0

    def test_appearance_needs_inspection_and_a_setting_needs_visible_support(self):
        from ditnotes.chat_answer import VisualEvidence
        t=self.tools
        t.configure_request('Find Sam standing beside the lake')
        a=self.answer('sam')
        with self.assertRaisesRegex(ValueError,'visible support'):t.validate_answer(a)
        a.visual_evidence=[VisualEvidence(result_id='sam',visible_support='Standing at the waterline.')]
        t.inspected.clear()
        with self.assertRaisesRegex(ValueError,'Inspect'):t.validate_answer(a)
        t.inspected.add('sam')
        t.commit_answer(a)

    def test_together_still_requires_both(self):
        t=self.tools
        t.configure_request('Show Sam and Jordan together')
        t.combined_search={'scene':''}
        with self.assertRaisesRegex(ValueError,'all requested'):t.validate_answer(self.answer('sam'))
        t.commit_answer(self.answer('both'))

    def test_speaker_and_quotation_in_a_real_multi_speaker_passage(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from ditnotes.project_store import ProjectStore
        from ditnotes.search_projection import project_documents
        asset=dict(id='camera',name='Lake.mov',content_id='sha',transcript=[
            dict(start=0,end=3,text='Sam, what lives in the lake?'),
            dict(start=3,end=7,text='We found microscopic life.'),
            dict(start=7,end=8,text='With what?'),
            dict(start=8,end=10,text='A microscope.'),
        ])
        with TemporaryDirectory() as d, ProjectStore(Path(d)/'project.sqlite3','show') as store:
            for name,start,end in [('Jordan',0,3),('Sam',3,7),('Jordan',7,8),('Sam',8,10)]:
                speaker=store.provisional_speaker('sha',name,start,end)['person_id']
                store.name_person(speaker,name)
            self.state.update(people=store.people(),observations=store.observations())
            docs=project_documents({'assets':[asset]},store)['documents']
        t=self.tools
        t.assets={'camera':asset}
        passage,=[r for r in docs if r['kind']=='speech']
        self.assertEqual(len(passage['speakerIds']),2)
        t.documents=docs
        t.configure_request('Show Sam and Jordan talking')
        t.pool['both']['seconds']=4
        t.commit_answer(self.answer('both'))
        t.configure_request('Show Sam talking to Jordan')
        t.pool['both']['seconds']=1
        with self.assertRaises(ValueError):t.validate_answer(self.answer('both'))
        t.pool['both']['seconds']=4
        t.commit_answer(self.answer('both'))
        t.pool[passage['id']]=passage
        t.configure_request('Find Sam saying “what lives in the lake”')
        with self.assertRaises(ValueError):t.validate_answer(self.answer(passage['id']))
        t.configure_request('Find Sam talking about life')
        t.commit_answer(self.answer(passage['id']))
        self.assertEqual(t.shown[0]['seconds'],3)
        self.assertEqual(t.shown[0]['text'],'We found microscopic life.')
        self.assertEqual(t.shown[0]['person_names'],['Sam'])
        def call(action,**kw):
            if action=='search':
                self.assertEqual(kw['filters'],{'personId':speaker})
                return {'rows':[passage],'lexical':[passage]}
            self.assertEqual(action,'gate')
            self.assertEqual(kw['lexical'],[])
            return {'rows':kw['rows']}
        def infer(action,values,*a):
            if action=='embed_text':return {'vectors':[[1]]}
            self.assertEqual(values,['We found microscopic life.','A microscope.'])
            return {'scores':[0,4]}
        t.call=call
        t.infer=infer
        t.configure_request('Find Sam discussing the microscope')
        row,=t.search('microscope',person_id='face_s')
        t.commit_answer(self.answer(row['id']))
        self.assertEqual(t.shown[0]['seconds'],8)
        self.assertEqual(t.shown[0]['text'],'A microscope.')

if __name__=='__main__':unittest.main()
