import test from 'node:test';
import assert from 'node:assert/strict';
import {activeTag,completeTag,formatTags,parseTags,sameTags,savedDraft,tagSuggestions,tagDraftKey,writeTagDraft,readTagDraft,restoreTagDraft,hasActiveTagText} from '../src/asset-tags.js';

test('comma tags trim, normalize whitespace and deduplicate without changing display spelling',()=>{
 assert.deepEqual(parseTags(' Interview,  sea   ice, interview, , ＩＮＴＥＲＶＩＥＷ, B-roll, '),['Interview','sea ice','B-roll']);
 assert.equal(formatTags([{id:'one',name:'Interview'},{id:'two',name:'Sea ice'}]),'Interview, Sea ice');
 assert.equal(sameTags(['interview','Sea ice'],[{name:'Sea ice'},{name:'Interview'}]),true);
 assert.equal(sameTags(['Interview'],[{name:'Interview'},{name:'Sea ice'}]),false);
});
test('autocomplete follows cursor token rather than blindly using the last tag',()=>{
 assert.deepEqual(activeTag('Ariel, for, night',9),{start:6,end:10,text:'for'});
 assert.deepEqual(activeTag(', forest',0),{start:0,end:0,text:''});
 const vocabulary=[{name:'Forest'},{name:'Ariel'},{name:'night'},{name:'forest'},{name:'Forest canopy'},{name:'Interview'}];
 assert.deepEqual(tagSuggestions('Ariel, for, night',9,vocabulary),['Forest','Forest canopy']);
 assert.deepEqual(tagSuggestions('Ariel, ',7,vocabulary),['Forest','Forest canopy','Interview','night']);
 assert.deepEqual(tagSuggestions('FOREST',6,vocabulary),['Forest canopy']);
});
test('completion replaces just the active token and keeps neighboring tags',()=>{
 assert.deepEqual(completeTag('Ariel, for, night',9,'Forest'),{value:'Ariel, Forest, night',cursor:15});
 assert.deepEqual(completeTag('for',3,'Forest'),{value:'Forest, ',cursor:8});
 assert.deepEqual(completeTag('Ariel, ',7,'Forest'),{value:'Ariel, Forest, ',cursor:15});
});
test('a save response cannot wipe tags entered while that request was in flight',()=>{
 assert.equal(savedDraft('Forest, interview','Forest',[{name:'Forest'}]),'Forest, interview');
 assert.equal(savedDraft('forest','forest',[{name:'Forest'}]),'Forest');
 assert.equal(savedDraft('','Mistake',[{name:'Earlier'}, {name:'Mistake'}]),'Earlier');
 assert.equal(savedDraft('Forest, dusk','Forest, Mistake',[{name:'Earlier'}, {name:'Mistake'}]),'Earlier, dusk');
});
test('unsaved drafts survive switching assets and failed storage without crossing projects',()=>{
 const key=tagDraftKey('project-one','same-asset'),other=tagDraftKey('project-two','same-asset');
 const failing={getItem(){throw Error('blocked');},setItem(){throw Error('blocked');},removeItem(){throw Error('blocked');}};
 writeTagDraft(key,{value:'Interview, forest',revision:3},failing);
 assert.deepEqual(readTagDraft(key,failing),{value:'Interview, forest',revision:3});
 assert.equal(readTagDraft(other,failing),null);
 assert.deepEqual(restoreTagDraft(readTagDraft(key,failing),[{name:'Interview'}],3),{value:'Interview, forest',conflict:false,keep:true});
 assert.equal(restoreTagDraft(readTagDraft(key,failing),[{name:'Other editor tag'}],4).conflict,true);
 writeTagDraft(key,null,failing);assert.equal(readTagDraft(key,failing),null);
});
test('a lost save acknowledgement resolves from server values without resurrecting deleted tags',()=>{
 assert.deepEqual(restoreTagDraft({value:'Forest',revision:1},[{name:'Forest'}],2),{value:'Forest',conflict:false,keep:false});
 assert.deepEqual(restoreTagDraft({value:'',revision:1},[],2),{value:'',conflict:false,keep:false});
 assert.deepEqual(restoreTagDraft({value:'',revision:1},[{name:'Interview'}],1),{value:'',conflict:false,keep:true});
});

test('empty and comma-completed tokens do not implicitly accept a suggestion on Tab or clearing Enter',()=>{
 assert.equal(hasActiveTagText('',0),false);
 assert.equal(hasActiveTagText('Forest, ',8),false);
 assert.equal(hasActiveTagText('   ',3),false);
 assert.equal(hasActiveTagText('Forest, int',11),true);
});

test('unknown project identity never shares a cross-project draft slot',()=>{
 writeTagDraft(null,{value:'private draft',revision:0});
 assert.equal(readTagDraft(null),null);
});

test('reopening or copying from a departed clip waits for that clip only',async()=>{
 const {trackTagSave,waitForTagSaves,flushTags}=await import('../src/asset-tags.js');
 const key=tagDraftKey('shoot','early');
 let finish;
 const write=new Promise(resolve=>{finish=resolve;});
 trackTagSave(key,write);
 let reopened=false,copied=false;
 const reopen=waitForTagSaves('shoot',['verified','early']).then(()=>{reopened=true;});
 const copy=flushTags('shoot',{id:'early',content_id:'verified'}).then(ok=>{copied=ok;});
 await waitForTagSaves('other',['early']);
 await waitForTagSaves('shoot',['unrelated']);
 assert.equal(reopened,false);
 assert.equal(copied,false);
 finish();
 await Promise.all([reopen,copy]);
 assert.equal(reopened,true);
 assert.equal(copied,true);
});

test('a reversal after a lost reply resumes only against the exact submitted edit',()=>{
 const draft={revision:3,submitted:['Momentary'],value:''};
 assert.deepEqual(restoreTagDraft(draft,[],3),{value:'',conflict:false,keep:true,replay:['Momentary']});
 assert.deepEqual(restoreTagDraft(draft,['Momentary'],4),{value:'',conflict:false,keep:true});
 assert.equal(restoreTagDraft(draft,['Another editor'],4).conflict,true);
 assert.equal(restoreTagDraft(draft,['Momentary'],5).conflict,true);
});

test('interrupted saves retry the original revision and accept a matching saved snapshot',async()=>{
 const {postTags}=await import('../src/asset-tags.js');
 const body={tags:['Ice'],base_revision:2},current={revision:3,tags:[{name:'Ice'}]};
 const requests=[],delays=[];
 const result=await postTags('/api/asset-tags',body,async(url,options)=>{
  requests.push(JSON.parse(options.body));
  if(requests.length===1)throw TypeError('Connection interrupted');
  if(requests.length===2)return new Response('busy',{status:503});
  return Response.json({current},{status:409});
 },delay=>delays.push(delay));
 assert.deepEqual(result,current);
 assert.deepEqual(requests,[body,body,body]);
 assert.deepEqual(delays,[350,1200]);
});

test('validation and real conflicts stop immediately, outages stop after three tries',async()=>{
 const {postTags}=await import('../src/asset-tags.js');
 for(const status of [400,409,503]){
  let calls=0;
  await assert.rejects(postTags('/api/asset-tags',{tags:['Ice']},async()=>{
   calls++;
   return Response.json({current:{revision:3,tags:['Snow']}},{status});
  },()=>{}),err=>!!err.conflict===(status===409)&&!!err.interrupted===(status===503));
  assert.equal(calls,status===503?3:1);
 }
});

test('typos stay separate from confirmed tags, including within a paste',async()=>{
 const {resolveTagInput,tagChoices}=await import('../src/asset-tags.js');
 const vocabulary=[{id:'1',name:'Interview',count:18,group_name:'Story'},{id:'2',name:'Café'}];
 assert.deepEqual(resolveTagInput('Interview, Interveiw, Forest',[],[]),{value:'Interview, Forest',query:'Interveiw'});
 assert.deepEqual(resolveTagInput('Interveiw, forest, INTERVIEW, cafe',vocabulary,[]),{value:'forest, Interview',query:'Interveiw, cafe'});
 assert.deepEqual(resolveTagInput('Interveiw, cafe',vocabulary,[],'Interview'),{value:'Interview',query:'cafe'});
 assert.deepEqual(resolveTagInput('Interveiw',vocabulary,['Interview'],'Interveiw'),{value:'Interview, Interveiw',query:''});
 const suggestions=tagChoices('Interveiw',vocabulary,[],'test');
 assert.equal(suggestions[0].count,18);
 assert.equal(suggestions[0].group_name,'Story');
 assert.equal(suggestions.at(-1).create,true);
 assert.deepEqual(tagChoices(' INTERVIEW ',vocabulary,[],'test').map(t=>t.name),['Interview']);
 assert.deepEqual(tagChoices('Interview',vocabulary,['Interview'],'test'),[]);
});

test('an unconfirmed query can follow a rename while pending chip edits still conflict',()=>{
 const draft={query:'Shaak',value:'Shork',base:['Shork'],revision:1};
 assert.deepEqual(restoreTagDraft(draft,['Shark'],2),{value:'Shark',conflict:false,keep:false});
 assert.equal(restoreTagDraft({...draft,value:'Shork, Sea'},['Shark'],2).conflict,true);
});

test('a merge removing a close match must not make a held typo safe to autosave',async()=>{
 const {resolveTagInput}=await import('../src/asset-tags.js');
 assert.deepEqual(resolveTagInput('Shorc, Sunset',[{name:'Shark'}],['Shark'],undefined,['Shorc']),{value:'Shark, Sunset',query:'Shorc'});
 assert.deepEqual(resolveTagInput('Shorc',[{name:'Shark'}],['Shark'],'Shorc',['Shorc']),{value:'Shark, Shorc',query:''});
});
