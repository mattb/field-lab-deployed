import test from 'node:test';import assert from 'node:assert/strict';
import {revealRange,timedSelects} from '../src/premiere-actions.js';
test('raw Osmo clips stay out of Premiere commands without hiding other selects',()=>{
 const asset={id:'raw',projection:'dji-dual-fisheye',duration:10};
 assert.equal(revealRange(asset,2),null);
 const matches=['raw','mp4'].map(assetId=>({assetId,seconds:2,end:4}));
 assert.deepEqual(timedSelects(matches,[asset,{id:'mp4',duration:10}]),[{asset_id:'mp4',start:2,end:4}]);
});
test('native reveal clamps a source position without fabricating an out of bounds range',()=>{
 assert.deepEqual(revealRange({id:'a',duration:8},2),{asset_id:'a',start:2,end:8});assert.ok(revealRange({id:'a',duration:8},99).start<8);assert.equal(revealRange({id:'a',duration:0}),null);
});
test('selects preserve only actual bounded timed evidence and deduplicate ranges',()=>{
 const rows=[{assetId:'a',seconds:1,end:4},{assetId:'a',seconds:1,end:4},{assetId:'a',seconds:5},{assetId:'a',seconds:7,end:9},{assetId:'missing',seconds:0,end:1}];
 assert.deepEqual(timedSelects(rows,[{id:'a',duration:8}]),[{asset_id:'a',start:1,end:4}]);
});

import {nativeCommandState,commandAttemptKey,loadCommandAttempt,clearCommandAttempt} from '../src/premiere-actions.js';
test('only explicit saved or cancelled state is terminal; missing or applied state cannot claim success',()=>{
 assert.deepEqual(nativeCommandState(null),{terminal:false,message:'Awaiting Premiere confirmation'});
 assert.deepEqual(nativeCommandState({status:'applied'}),{terminal:false,message:'Applied in Premiere; not saved'});
 assert.deepEqual(nativeCommandState({status:'saved'},true),{terminal:true,message:'Selects saved in Premiere — switch to Premiere to view them'});
 assert.deepEqual(nativeCommandState({status:'cancelled'},true),{terminal:true,message:'Request cancelled. Your edits are safe.'});
 assert.deepEqual(nativeCommandState({status:'cancelled',message:'Check the clip link and try again.'}),{terminal:true,message:'Check the clip link and try again.'});
 assert.equal(nativeCommandState({status:'error',message:'Keep edited sequence'}).message,'Keep edited sequence');
 assert.equal(nativeCommandState({status:'conflict'}).terminal,false);
});
test('lost HTTP acknowledgement keeps the same command intent across retries, scoped by project and kind',()=>{
 const values=new Map(),storage={getItem:key=>values.get(key),setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)};
 const payload={ranges:[{asset_id:'a',start:1,end:2}],name:'Selects'},key=commandAttemptKey('project-a','selects',payload);
 const first=loadCommandAttempt(key,storage,()=> 'request-1');
 const retry=loadCommandAttempt(key,storage,()=> 'request-2');
 assert.deepEqual(retry,first);
 assert.notEqual(key,commandAttemptKey('project-b','selects',payload));
 assert.notEqual(key,commandAttemptKey('project-a','reveal',payload));
 clearCommandAttempt(first,storage);
 assert.equal(loadCommandAttempt(key,storage,()=> 'intent-after-success').id,'intent-after-success');
 // A stale response cannot clear a newer intent's recovery key.
 clearCommandAttempt(first,storage);
 assert.equal(storage.getItem(key),'intent-after-success');
 assert.equal(commandAttemptKey(null,'selects',payload),null);
});

test('a failed preview releases the button without exposing host errors or implying a save',()=>{
 const message='Error: Could not seek source clip\n at Object.execute (/Users/test/commands.js:24:340)';
 for(const status of ['error','cancelled']){
  const result=nativeCommandState({status,message});
  assert.equal(result.terminal,status==='cancelled');
  assert.match(result.message,/try the preview again/);
  assert.doesNotMatch(result.message,/Users|Error|saved/);
 }
 const reason='Premiere couldn’t show this preview. Try Open preview in Premiere again.';
 assert.deepEqual(nativeCommandState({status:'cancelled',message:reason}),{terminal:true,message:reason});
 assert.equal(nativeCommandState({status:'saved'}).message,'Preview opened in Premiere');
});
