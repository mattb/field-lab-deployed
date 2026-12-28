import test from 'node:test';
import assert from 'node:assert/strict';
import {reviewUrl,readPeople,rememberSummary,recentSummary,clearSummaries,retryDelay} from '../src/people-reads.js';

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
