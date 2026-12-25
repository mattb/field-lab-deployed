import test from 'node:test';
import assert from 'node:assert/strict';
import {buildDocuments,buildSearchDocuments,matchText,normalizeCatalog} from '../src/data.js';
import {createIndexes,searchText} from '../src/search-index.js';
import {mergeGlobalResults} from '../src/browse.js';

function fixture(count=3) {
  const copies=Array.from({length:count},(_,i)=>({
    id:'A'+i, content_id:'a'.repeat(64), copy_rank:i,
    relative_path:'card'+i+'/'+(i===1?'renamed':'interview')+'.mov',
    transcript:Array.from({length:21},(_,j)=>({start:j*60,text:'I remember the village'})),
  }));
  return normalizeCatalog({assets:[...copies.reverse(),{
    id:'B',content_id:'b'.repeat(64),relative_path:'flood.mov',
    transcript:[{start:30,text:'the village river flooded in winter'}],
  }]});
}

test('repeated passages cannot push another interview out of keyword search or hide a recopy filename',async()=>{
  for(const count of [3,9]){
    const docs=buildSearchDocuments(fixture(count));
    const db=createIndexes(docs).text;
    const hits=mergeGlobalResults(await searchText(db,'village',{}),[]);
    assert.equal(hits.length,22);
    assert.ok(hits.some(hit=>hit.id==='B:speech:0:0'));
    assert.equal(docs.filter(d=>d.kind==='speech'&&d.assetId==='A0').length,21);
    const file=docs.find(d=>d.id==='A0:file');
    assert.equal(matchText(file,'ReNaMeD'),'card1/renamed.mov');
    assert.equal(matchText(file,'interview'),'card0/interview.mov');
    for(const alias of ['interview','renamed','card1']){
      assert.deepEqual((await searchText(db,alias,{})).map(r=>r.id),['A0:file']);
    }
  }
});

test('static projection retains detail notes, unique streams, separate primaries and unverified files',()=>{
  const catalog=fixture(2);
  const [copy,original]=catalog.assets;
  catalog.assets.push({...original,id:'unchecked',provisional:true},{...original,id:'other',primary_id:'annex'});
  const projection = buildDocuments(catalog);
  const sentence=projection.find(d=>d.assetId===copy.id&&d.kind==='speech');
  projection.push({...sentence,id:'other-stream',stream:2});
  for(const asset of [original,copy]){
    projection.push({...sentence,id:asset.id+':operator',assetId:asset.id,kind:'operator',text:'Best take',annotationId:'op'});
  }
  catalog.search_projection={documents:projection};
  const before=structuredClone(projection);
  const docs=buildSearchDocuments(catalog,projection);
  assert.deepEqual(buildDocuments(catalog),before);
  assert.equal(docs.filter(d=>d.kind==='operator').length,1);
  assert.equal(docs.find(d=>d.id==='other-stream').assetId,original.id);
  assert.deepEqual(new Set(docs.map(d=>d.assetId)),new Set(['A0','B','other','unchecked']));
});

test('semantic and image worker sees one candidate per moment before model limits',{timeout:5000},async()=>{
  const catalog=fixture(9);
  for(const asset of catalog.assets){
    const count=asset.id==='B'?1:6;
    asset.highlights=Array.from({length:count},(_,i)=>({seconds:i*10,note:'estuary',image_url:'/notes/'+asset.id+'/'+i+'.jpg'}));
  }
  const docs=buildSearchDocuments(catalog);
  const calls=[];
  const {fetch,self}=globalThis;
  const ready=Promise.withResolvers(),done=Promise.withResolvers();
  globalThis.fetch=async(url,opts)=>{
    if(url==='/api/search-vectors')return {ok:false};
    const body=JSON.parse(opts.body);
    calls.push(body);
    const vector=[1,...Array((body.action==='embed_text'?384:512)-1).fill(0)];
    return {ok:true,json:async()=>body.action==='rerank'
      ? {scores:body.texts.map(()=>2)}
      : {vectors:(body.texts||body.urls).map(()=>vector)}};
  };
  globalThis.self={postMessage:m=>{
    if(m.type==='status'&&m.phase==='ready')ready.resolve();
    if(m.type==='results'&&m.results.some(d=>d.kind==='image'))done.resolve(m.results);
  }};
  try{
    await import('../src/search.worker.js');
    const send=data=>globalThis.self.onmessage({data});
    send({type:'init',documents:docs,readiness:{backend:{type:'mlx',ready:true,revision:{text:'t',clip:'c',reranker:'r'}}}});
    await ready.promise;
    send({type:'query',id:1,mode:'all',query:'living near water'});
    const hits=await done.promise;
    assert.equal(calls.filter(c=>c.action==='embed_images').length,7);
    assert.equal(calls.filter(c=>c.action==='rerank').flatMap(c=>c.texts).filter(t=>t==='I remember the village').length,21);
    for(const kind of ['image','speech'])assert.ok(hits.some(d=>d.kind===kind&&d.assetId==='B'));
  }finally{globalThis.fetch=fetch;globalThis.self=self;}
});
