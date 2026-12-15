import assert from 'node:assert/strict';
import * as orama from '@orama/orama';
import {createProjectIndexes,searchText,addTextVector,addImageVector,searchImages} from './orama_projection.mjs';
const common={assetId:'asset',contentId:'source-sha',title:'clip.mp4',path:'Day/clip.mp4',assetKind:'video',personIds:['person-a'],personNames:['Ariel']};
const docs=[{...common,id:'asset:file',kind:'file',text:'clip.mp4 Day/clip.mp4',source:'file'},{...common,id:'asset:speech:0:0',kind:'speech',text:'The prairie ecosystem',source:'ai_transcript'},{...common,id:'asset:annotation:note:0',kind:'operator',text:'Magic hour pickup in north field',source:'operator'},{...common,id:'asset:visual:0',kind:'visual',text:'Prairie grass',source:'ai_visual'}];
const indexes=createProjectIndexes(orama,{documents:docs});
let r=await searchText(orama,indexes.text,'Ariel');assert.equal(r.count,4);
r=await searchText(orama,indexes.text,'pickup',{personId:'person-a',source:'operator'});assert.deepEqual(r.hits.map(x=>x.id),['asset:annotation:note:0']);
r=await searchText(orama,indexes.text,'pickup',{personId:'unknown'});assert.equal(r.count,0);
const text=new Array(384).fill(0);text[0]=1;addTextVector(orama,indexes.text,docs[2],text);
r=await searchText(orama,indexes.text,'pickup',{},text);assert.ok(r.hits.some(x=>x.id==='asset:annotation:note:0'));
const clip=new Array(512).fill(0);clip[0]=1;addImageVector(orama,indexes.images,docs[3],clip);
r=await searchImages(orama,indexes.images,clip,{personId:'person-a'});assert.equal(r.hits[0].id,'asset:visual:0');
assert.throws(()=>addTextVector(orama,indexes.text,docs[2],new Array(192).fill(0)));
assert.throws(()=>addImageVector(orama,indexes.images,docs[3],new Array(192).fill(0)));
console.log(JSON.stringify({tests:7,passed:true,indexes:['existing Orama text384','existing Orama CLIP512'],speakerVectorsInSearchIndexes:false}));
const {clipCandidates}=await import('./orama_projection.mjs');
const revision='clip:model:mean-sampled-v1';
const fingerprints={new:{vector:clip,model_revision:revision},prior:{vector:clip,model_revision:revision},wrong:{vector:clip,model_revision:'different'},unannotated:{vector:clip,model_revision:revision}};
let candidates=await clipCandidates(orama,indexes,'new',fingerprints,['new','prior','wrong']);assert.deepEqual(candidates.map(c=>c.content_id),['prior']);
assert.ok(candidates[0].cosine>.99);
r=await searchImages(orama,indexes.images,clip);assert.equal(r.hits.length,1);assert.equal(r.hits[0].id,'asset:visual:0');
candidates=await clipCandidates(orama,indexes,'new',fingerprints,[]);assert.equal(candidates.length,0);
console.log(JSON.stringify({clipCandidateTests:4,passed:true,neighborEngine:'same native Orama CLIP512 index',internalSummariesExcludedFromImageResults:true}));
const faceDoc={id:'face-observation:1',kind:'face',contentId:'face-clip',assetId:'face-clip',title:'clip',path:'clip.mp4',text:'Portrait',assetKind:'video',faceIds:['face-1'],faceNames:['Beatrice'],speakerIds:[],personIds:[],personNames:[],source:'face_observation'};
const faceIndexes=createProjectIndexes(orama,{documents:[faceDoc]});
assert.equal((await searchText(orama,faceIndexes.text,'Beatrice')).hits.length,1);
assert.equal((await searchText(orama,faceIndexes.text,'',{faceId:'face-1'})).hits.length,1);
assert.equal((await searchText(orama,faceIndexes.text,'',{speakerId:'face-1'})).hits.length,0);
console.log(JSON.stringify({faceTests:3,passed:true,engine:'same native Orama',faceVectorsInCLIP:false}));

const {batchClipCandidates}=await import('./orama_projection.mjs');
fingerprints.close={vector:[.98,Math.sqrt(1-.98**2),...Array(510).fill(0)],model_revision:revision};
const eligible = Object.keys(fingerprints);
const compare=(a,b)=>b.cosine-a.cosine||a.content_id.localeCompare(b.content_id);
const batch = await batchClipCandidates(orama,fingerprints,eligible);
for(const id of eligible){
 const old = await clipCandidates(orama,indexes,id,fingerprints,eligible);
 assert.deepEqual(batch[id].sort(compare),old.map(({content_id,cosine})=>({content_id,cosine})).sort(compare));
}

const onlyPrior=await batchClipCandidates(orama,fingerprints,['prior']);
assert.deepEqual(onlyPrior.new.map(c=>c.content_id),['prior']);
assert.deepEqual(onlyPrior.prior,[]);
assert.equal(onlyPrior.wrong,undefined);
