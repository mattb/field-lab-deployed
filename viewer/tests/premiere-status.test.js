import test from 'node:test';
import assert from 'node:assert/strict';
import {premiereStatus} from '../src/premiere-status.js';
test('pending requests wait for the panel rather than claiming an imminent native save',()=>{
 const d=premiereStatus({paired:true,state:'queued',pending:[{}],saved_revision:1,last_saved_at:20,journal:{running:true,next_check_at:101}},'',100000);
 assert.equal(d.title,'1 pending for Premiere');assert.equal(d.next,'Waiting for Premiere panel');assert.equal(d.savedAt,20);
});
test('idle polling has no visible activity or countdown',()=>{
 const s={paired:true,state:'saved',saved_revision:1,pending:[],last_saved_at:20,journal:{running:true,next_check_at:102}};
 assert.deepEqual(premiereStatus(s,''),{title:'Premiere',next:'',attention:false,savedAt:20});
});
test('connection failure never shows stale up-to-date status',()=>{
 assert.equal(premiereStatus({paired:true,state:'saved',saved_revision:8},'offline').title,'Premiere status unavailable');
 assert.equal(premiereStatus({paired:true,state:'conflict'},'').next,'Sync paused until reviewed');
});
test('a blocked first import takes priority over background retry',()=>{
 const d=premiereStatus({paired:true,state:'error',pending:[{status:'error'}],journal:{error:'unable to open database file'}},'');
 assert.equal(d.next,'Open for steps to retry');
});

test('an isolated take failure leaves other Premiere saves visible',()=>{
 const s={paired:true,state:'saved',last_saved_at:100,deferred_takes:[{id:'a'}]};
 assert.deepEqual(premiereStatus(s,''),{title:'Premiere',next:'1 synced take to retry',attention:true,savedAt:100});
 assert.equal(premiereStatus({...s,state:'queued',pending:[{}]},'').title,'1 pending for Premiere');
});
test('pending Osmo copies stay visible after a save, with one count including retries',()=>{
 const s={paired:true,state:'saved',pending:[],last_saved_at:10};
 const status=osmo=>premiereStatus({...s,journal:{osmo}},'');
 assert.equal(status({pending:0}).next,'');
 assert.equal(status({pending:1,rendering:true}).next,'1 Osmo editing copy left');
 assert.equal(status({pending:3,failed:1}).next,'Retrying Osmo previews');
 assert.equal(status({pending:3,failed:1,low_space:true}).next,'Osmo needs more space');
 assert.equal(premiereStatus({...s,state:'error',journal:{osmo:{pending:1}}},'').next,'Open for steps to retry');
});
