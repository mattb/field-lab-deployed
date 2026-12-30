import test from 'node:test';
import assert from 'node:assert/strict';
import {groupOptions} from '../src/tag-review.js';
import {saveReviewTag} from '../src/useReviewSave.js';
import {trackTagSave,tagDraftKey,writeTagDraft,waitForTagSaves} from '../src/asset-tags.js';

const asset={content_id:'clip one',id:'file',name:'BONNEY_201.MP4'};
const location={id:'place',name:'Lake Bonney',group_id:'where',group_name:'Location'};
const category={id:'category',name:'B-roll',group_id:'what',group_name:'Category'};
const team={id:'none',name:'No Team',group_id:'who',group_name:'Team'};

function server(){
 const clip={content_id:asset.content_id,tags:[location],vocabulary:[category,location,team],revision:4,tag_revision:10};
 const calls=[];
 const request=async(url,opts)=>{
  const body=opts.body&&JSON.parse(opts.body);
  calls.push({url,body});
  if(!body)return Response.json(clip);
  if(body.base_revision!==clip.revision)return Response.json({current:clip},{status:409});
  clip.tags=body.tags.map(name=>clip.vocabulary.find(tag=>tag.name===name));
  clip.revision++;
  return Response.json(clip);
 };
 return {clip,calls,request};
}

test('adds a single existing grouped tag, then undo keeps later edits',async()=>{
 const {clip,request,calls}=server();
 const result=await saveReviewTag(asset,team,{request});
 assert.deepEqual(calls[1].body,{content_id:'clip one',base_content_id:'clip one',base_revision:4,
  base_tag_revision:10,base_tags:['Lake Bonney'],tags:['Lake Bonney','No Team']});
 assert.deepEqual(result.tags,[location,team]);
 clip.tags.push(category);clip.revision++;
 const undone=await saveReviewTag(asset,result.tag,{request,remove:true});
 assert.deepEqual(undone.tags,[location,category]);
 const noop=await saveReviewTag(asset,location,{request});
 assert.equal(noop.changed,false);
 assert.equal(calls.length,5);
});

test('shoot-wide combined IDs resolve on the right drive, never invent a local tag',async()=>{
 const local={tags:[team],tag_groups:[{id:'who',name:'Team'}]};
 const combined={tags:[{...team,id:'shoot-tag-none',group_id:'shoot-group-who'}],by_primary:{annex:local}};
 const drive={...asset,primary_id:'annex',id:'annex::file',content_id:'annex::clip one',original_content_id:'clip one',
  original_asset_id:'file',metadata_base:'/primaries/annex'};
 const [choice]=groupOptions(combined,drive,{id:'shoot-group-who',name:'Team'});
 assert.equal(choice.id,team.id);
 const {request,calls}=server();
 await assert.rejects(saveReviewTag({...drive,available:false},choice,{request}),/Connect/);
 assert.equal(calls.length,0);
 await assert.rejects(saveReviewTag(drive,{...choice,group_id:'other'},{request}),/group has changed/);
 assert.equal(calls.length,1);
 const result=await saveReviewTag(drive,choice,{request});
 assert.equal(calls[1].url,'/primaries/annex/api/asset-tags?content_id=clip%20one');
 assert.equal(calls[2].body.content_id,asset.content_id);
 assert.deepEqual(result.tags,[location,team]);
});

test('a changed clip during a save cannot lose a newer tag',async()=>{
 const {clip,request}=server();
 await assert.rejects(saveReviewTag(asset,team,{request:(url,options)=>{
  if(options.body){clip.tags.push(category);clip.revision++;}
  return request(url,options);
 }}),{conflict:true});
 assert.deepEqual(clip.tags,[location,category]);
});

test('waits for an older edit, shares in-flight state and skips unsaved drafts',async()=>{
 const {calls,request,clip}=server();
 const projectId='test',key=tagDraftKey(projectId,asset.content_id);
 writeTagDraft(key,{value:'B-roll',revision:3});
 await assert.rejects(saveReviewTag(asset,team,{projectId,request}),/Finish the tag edit/);
 assert.equal(calls.length,0);
 writeTagDraft(key,null);
 const earlier=Promise.withResolvers(),later=Promise.withResolvers(),arrived=Promise.withResolvers();
 trackTagSave(key,earlier.promise);
 const pending=saveReviewTag(asset,team,{projectId,request:async(url,opts)=>{
  if(opts.body){arrived.resolve();await later.promise;}
  return request(url,opts);
 }});
 await new Promise(resolve=>setTimeout(resolve,0));
 assert.equal(calls.length,0);
 clip.tags.push(category);clip.revision++;
 earlier.resolve();
 await arrived.promise;
 const reopen=waitForTagSaves(projectId,[asset.content_id]);
 later.resolve();
 assert.equal(await reopen,true);
 assert.deepEqual((await pending).tags,[location,category,team]);
});

test('a lost reply preserves the saved tag exactly once and Undo removes just that tag',async()=>{
 const {request,clip,calls}=server();
 let drop=true;
 const saved=await saveReviewTag(asset,team,{request:async(url,opts)=>{
  const response=await request(url,opts);
  if(opts.body&&drop){drop=false;throw new TypeError('dropped reply');}
  return response;
 }});
 assert.deepEqual(calls[1].body,calls[2].body);
 assert.deepEqual(saved.tags,[location,team]);
 assert.equal(clip.revision,5);
 const undo=await saveReviewTag(asset,saved.tag,{request,remove:true});
 assert.deepEqual(undo.tags,[location]);
});
