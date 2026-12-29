import test from 'node:test';
import assert from 'node:assert/strict';
import {reviewUrl,readPeople,rememberSummary,recentSummary,clearSummaries,retryDelay,clipDirectory,showAssignment,showClipAssignment} from '../src/people-reads.js';

const review='/api/people/review';

test('clip People requests only that clip on its own volume, with samples and matches opt-in',()=>{
  assert.equal(reviewUrl('/primaries/annex',review,{clip:'one & two'}),
    '/primaries/annex/api/people/review?content_id=one+%26+two');
  assert.equal(reviewUrl('',review),review+'?summary=1');
  assert.equal(reviewUrl('',review,{person:'p01'}),review+'?person_id=p01');
  assert.equal(reviewUrl('',review,{person:'p01',matches:true}),review+'?person_id=p01&matches=1');
  assert.equal(reviewUrl('','/api/shoot/people'),'/api/shoot/people?summary=1');
  assert.equal(reviewUrl('','/api/shoot/people',{person:'annex:person',matches:true}),
    '/api/shoot/people?person_id=annex%3Aperson&matches=1');
});

test('switching clips while JSON is pending discards the late response',async t=>{
  const controller=new AbortController();
  t.mock.method(globalThis,'fetch',async()=>({ok:true,json:async()=>{
    controller.abort();
    return {people:[]};
  }}));
  await assert.rejects(readPeople(review,controller.signal),{name:'AbortError'});
});

test('outage and timeout are distinct from a valid empty list, retries back off and can succeed',async t=>{
  const controller=new AbortController();
  const mock=t.mock.method(globalThis,'fetch',async()=>Response.json({people:[]}));
  mock.mock.mockImplementationOnce(async()=>Response.json({},{status:503}));
  await assert.rejects(readPeople(review,controller.signal));
  mock.mock.mockImplementationOnce(async()=>Response.json({}));
  await assert.rejects(readPeople(review,controller.signal));
  mock.mock.mockImplementationOnce(async()=>{
    await new Promise(resolve=>setTimeout(resolve,10));
    return Response.json({people:[]});
  });
  await assert.rejects(readPeople(review,controller.signal,1),{name:'TimeoutError'});
  assert.equal(controller.signal.aborted,false);
  assert.deepEqual([1,2,3,4,5].map(retryDelay),[1000,2000,4000,8000,8000]);
  assert.deepEqual(await readPeople(review,controller.signal),{people:[]});
});

test('only recent clip summaries persist between visits, edits invalidate them',()=>{
  const data={summary:true,people:[]};
  rememberSummary(null,data);
  rememberSummary('legacy',{people:[]});
  assert.equal(recentSummary(null),undefined);
  assert.equal(recentSummary('legacy'),undefined);
  for(let i=0;i<100;i++)rememberSummary('clip'+i,data);
  assert.equal(recentSummary('clip0'),undefined);
  assert.equal(recentSummary('clip99'),data);
  clearSummaries();
  assert.equal(recentSummary('clip99'),undefined);
});

test('navigation supplies local suggestions and separates matching IDs on two drives',()=>{
  const rows=['one','two'].map(primary_id=>({primary_id,id:primary_id+'::a',name:'Kim '+primary_id,
    sample:{crop_ref:'/primaries/'+primary_id+'/notes/a'},contents:[primary_id+'::clip'],heard_contents:[primary_id+'::clip']}));
  const [person]=clipDirectory(rows,'one');
  assert.equal(person.name,'Kim one');
  assert.equal(person.id,'a');
  assert.deepEqual(person.appearances,[{content_id:'clip',heard:true,visible:false}]);
  assert.equal(person.face_samples[0].crop_ref,'/primaries/one/notes/a');
  assert.deepEqual(clipDirectory(rows),[]);
  assert.equal(clipDirectory(undefined),null);
  const ack={person_id:'b',content_id:'video',name:'Casey'};
  const browse=showAssignment({people:rows},ack,'one');
  assert.deepEqual(showAssignment(browse,ack,'one'),browse);
  assert.deepEqual(clipDirectory(browse.people,'one').map(p=>p.name),['Kim one','Casey']);
  assert.deepEqual(clipDirectory(browse.people,'two').map(p=>p.name),['Kim two']);
  assert.deepEqual(browse.people[2].contents,['one::video']);
});

test('five acknowledged additions update the current clip without waiting for a read',()=>{
  const person={id:'0',name:'Existing',notes:'Keep this note',appearances:[{content_id:'x',visible:true,seconds:3}]};
  let data={edit_revision:0,people:[person]},browse={people:[{...person,contents:['x']}]};
  for(let i=0;i<5;i++){
    const ack={person_id:String(i),content_id:'x',name:i?'New '+i:'Existing',revision:i+1};
    data=showClipAssignment(data,ack);
    browse=showAssignment(browse,ack);
    assert.equal(data.people.length,i+1);
    assert.equal(data.edit_revision,i+1);
    assert.equal(clipDirectory(browse.people)[i].name,ack.name);
  }
  assert.equal(data.people[0].notes,person.notes);
  assert.deepEqual(data.people[0].appearances,[{content_id:'x',visible:true,seconds:3,manual:true}]);
  assert.ok(!person.appearances[0].manual);
});
