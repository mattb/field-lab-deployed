import test from 'node:test';
import assert from 'node:assert/strict';
import {updateFeedback,premiereStatus,searchBinChecks,unchangedClips,unchangedConflict} from '../src/premiere-status.js';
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
 assert.deepEqual(premiereStatus(s,''),{title:'Premiere',next:'',attention:false,savedAt:100});
 assert.equal(premiereStatus({...s,state:'queued',pending:[{}]},'').title,'1 pending for Premiere');
});
test('old rendering progress does not appear in Premiere status',()=>{
 const state={paired:true,state:'saved',pending:[],last_saved_at:10,journal:{osmo:{pending:1}}};
 assert.equal(premiereStatus(state,'').next,'');
});

test('a partial save distinguishes actual saves from clips and old links left alone',()=>{
 const summary={clips:637,saved_at:18,imported_assets:["new"],skipped_assets:Array.from({length:151},(_,i)=>({asset_id:'a'+i,reason:'path',name:'Card/'+i+'.mov'})),
  skipped_aliases:[{asset_id:'old',reason:'edited',name:'Other/0.mov'}]};
 const s={paired:true,state:'saved',snapshot_summary:summary,pending:[]};
 assert.deepEqual(premiereStatus(s,''),{title:'Premiere · 637 clips synced',next:'',attention:false,savedAt:18});
 const groups=unchangedClips(summary);
 assert.deepEqual(groups.map(([title,clips])=>[title,clips.length]),[['Linked to a different file',151],['Edited in Premiere',1]]);
 assert.equal(groups[0][1][0].name,'Card/0.mov');
 assert.equal(groups[1][1][0].name,'Other/0.mov');
 assert.equal(premiereStatus({...s,state:'queued',pending:[{}]},'').title,'1 pending for Premiere');
 assert.equal(premiereStatus({...s,journal:{error:'error'}},'').title,'Premiere');
 assert.equal(premiereStatus({...s,deferred_takes:[{}]},'').next,'');
 assert.equal(premiereStatus({...s,deferred_takes:[{reason:'source'}]},'').next,'');
 assert.equal(premiereStatus({...s,snapshot_summary:{clips:789}},'').next,'');
 assert.deepEqual(unchangedClips(null),[]);
});

test('an all-skipped conflict gives the editor a path forward without claiming a new save',()=>{
 const report={assets:[],skipped_assets:[{asset_id:'b',reason:'offline',name:'A.mov'}]};
 const s={paired:true,state:'conflict',last_saved_at:1,pending:[{operation_id:'op',status:'conflict'}],
  last_receipt:{operation_id:'op',status:'conflict',readback:report}};
 assert.equal(unchangedConflict(s),report);
 assert.deepEqual(premiereStatus(s,''),{title:'Premiere · no clips updated',next:'Open to review and retry',attention:true,savedAt:1});
 assert.equal(unchangedConflict({...s,pending:[{operation_id:'another',status:'conflict'}]}),null);
 assert.equal(unchangedConflict({...s,pending:[]}),null);
 assert.equal(unchangedConflict({...s,last_receipt:null}),null);
});

test('unchanged edits leave sync available without inventing a save',()=>{
 const summary={clips:789,skipped_assets:[{asset_id:'a',reason:'edited'}],saved_at:12};
 const s={paired:true,state:'unchanged',snapshot_summary:summary};
 assert.deepEqual(premiereStatus(s,''),{title:'Premiere · edits kept',next:'',attention:false,savedAt:12});
 const first={clips:0,skipped_assets:[{asset_id:'x',reason:'import'}],saved_at:null};
 assert.equal(premiereStatus({...s,snapshot_summary:first},'').savedAt,null);
 assert.match(unchangedClips(first)[0][0],/couldn’t import/);
 assert.equal(premiereStatus({...s,snapshot_summary:first},'').title,'Premiere · 1 clip not imported');
 const imported={...first,skipped_assets:[{asset_id:'x',reason:'metadata'}],imported_assets:['x']};
 assert.deepEqual(premiereStatus({...s,snapshot_summary:imported,last_saved_at:22},''),{
  title:'Premiere · 1 new clip saved',next:'',attention:false,savedAt:22});
 const afterCancel={...s,state:'cancelled',cancel_event:{code:'source_unavailable'},last_saved_at:12,
   snapshot_summary:{...imported,clips:789,unchanged:true,imports_saved_at:22}};
 assert.deepEqual(premiereStatus(afterCancel,''),premiereStatus({...s,snapshot_summary:imported,last_saved_at:22},''));
});

test('skipped bins stay out of the summary',()=>{
 const s={paired:true,state:'saved',snapshot_summary:{clips:3,saved_at:15,skipped_bins:[{name:'Work'}]}};
 assert.deepEqual(premiereStatus(s,''),{title:'Premiere · 3 clips synced',next:'',attention:false,savedAt:15});
 s.snapshot_summary.skipped_bins[0].kind='person';
 assert.equal(premiereStatus(s,'').next,'');
 assert.equal(premiereStatus({...s,pending:[{}],state:'queued'},'').next,'Waiting for Premiere panel');
});

test('Update Premiere distinguishes the previous save, preparation, delivery and a fresh save',()=>{
 const old={snapshot_summary:{revision:3,saved_at:10},pending:[]};
 const request={previous:3,revision:3,checked:true};
 assert.equal(updateFeedback(old,null),'');
 assert.match(updateFeedback(old,{previous:3,preparing:true}),/Preparing/);
 assert.match(updateFeedback(old,request),/No new Library/);
 assert.match(updateFeedback({...old,pending:[{status:'queued'}]},request),/queued/);
 assert.match(updateFeedback({...old,pending:[{status:'applied'}]},request),/Waiting/);
 assert.equal(updateFeedback({...old,pending:[{status:'error'}]},request),'');
 assert.match(updateFeedback({...old,saved_revision:4},request),/No new Library/);
 assert.match(updateFeedback({...old,state:'unchanged'},request),/unchanged/);
 const saved={snapshot_summary:{revision:4,saved_at:17,person_bins:12}};
 assert.equal(updateFeedback(saved,request),'');
 assert.match(updateFeedback(saved,{...request,revision:4}),/saved the update/);
 assert.match(updateFeedback(old,{previous:3,failed:true,message:'Source time exceeds clip duration'}),/Export diagnostics/);
 assert.match(updateFeedback(saved,request,'offline'),/Reconnecting/);
 assert.match(updateFeedback(old,{previous:3,failed:true,message:'Reconnect the footage drive.'}),/Reconnect/);
 assert.doesNotMatch(updateFeedback({...old,pending:[{status:'queued',operation_kind:'command'}]},null),/Update queued/);
 assert.match(updateFeedback(old,{previous:3,failed:true}),/Couldn’t confirm/);
 assert.match(updateFeedback(saved,{previous:3,failed:true}),/saved the update/);
});

test('routine exceptions stay in Details, but a drive needing reconnection stays visible',()=>{
 const skipped_assets=Array.from({length:264},(_,i)=>({reason:i<216?'metadata':i<259?'path':'edited'}));
 const state={paired:true,state:'saved',snapshot_summary:{clips:671,saved_at:10,skipped_assets},
  deferred_takes:[{reason:'review'},...Array(12).fill({reason:'source'})]};
 assert.deepEqual(premiereStatus(state),{title:'Premiere · 671 clips synced',next:'',attention:false,savedAt:10});
 assert.deepEqual(unchangedClips(state.snapshot_summary).map(([,rows])=>rows.length),[216,43,5]);
 assert.equal(premiereStatus({...state,journal:{error:'Clips changed during sync'}}).attention,false);
 assert.equal(premiereStatus({...state,journal:{error:'Reconnect the footage drive.'}}).attention,true);
});

test('partial metadata saves stay quiet and count Search Bin results separately from clip updates',()=>{
 const rows=Array.from({length:216},(_,i)=>({asset_id:'id'+i,name:i+'.mov'}));
 const summary={clips:887,saved_at:18,membership_only:rows,metadata_issues:rows,bin_membership:{
  person:{expected:216,matched:216},
  tag:{expected:500,matched:497,missing:1,unavailable:2,unexpected:4,examples:[
   {name:'42.mov',reason:'missing',bin_name:'Ice'},{reason:'unexpected',id:'private-id'}]}
 }};
 const state={paired:true,state:'saved',snapshot_summary:summary,pending:[]};
 assert.deepEqual(premiereStatus(state,''),{title:'Premiere · update saved',next:'',attention:false,savedAt:18});
 assert.equal(premiereStatus({...state,snapshot_summary:{clips:887,bin_membership:summary.bin_membership}},'').title,'Premiere · update saved');
 assert.deepEqual(searchBinChecks(summary),[
  {label:'People · 216 of 216 confirmed',counts:'',examples:[]},
  {label:'Tags · 497 of 500 confirmed',counts:'1 missing · 2 couldn’t be checked · 4 extra',examples:['Ice · 42.mov · missing']}
 ]);
 assert.equal(premiereStatus({...state,pending:[{}]},'').title,'1 pending for Premiere');
 assert.deepEqual(searchBinChecks({bin_membership:{tag:{expected:0,matched:0}}}),[]);
 assert.deepEqual(searchBinChecks(null),[]);
});

test('active import replaces panel prompts only while the panel is working on this request',()=>{
 const activity={revision:7,stage:'imports',completed:0,total:8,at_ms:Date.now()};
 const state={paired:true,state:'queued',pending:[{status:'queued',revision:7}],activity};
 assert.equal(premiereStatus(state).next,'Importing clips…');
 assert.equal(updateFeedback(state,null),'');
 const quiet={...state,activity:{...activity,at_ms:Date.now()-91000}};
 assert.equal(premiereStatus(quiet).next,'Check the project and Field Lab panel in Premiere');
 assert.equal(updateFeedback(quiet,null),'');
 for(const patch of [{revision:6},{stage:'toString'},{at_ms:null}]){
  const stale={...state,activity:{...activity,...patch}};
  assert.equal(premiereStatus(stale).next,'Waiting for Premiere panel');
  assert.match(updateFeedback(stale,null),/panel/);
 }
 assert.equal(premiereStatus({...state,state:'saved',pending:[]}).next,'');
});

test('missed imports remain visible across commands until retry succeeds',()=>{
 const skipped_assets=[{name:'Card/A.MOV',reason:'import'},{name:'B.MOV',reason:'edited'}];
 const snapshot_summary={revision:5,clips:4,saved_at:22,skipped_assets,metadata_issues:[{}]};
 const request={previous:4,revision:5};
 for(const mode of ['saved','cancelled','unchanged']){
  const state={state:mode,paired:true,snapshot_summary};
  assert.deepEqual(premiereStatus(state),{title:'Premiere · 1 clip not imported',next:'Open to retry',attention:true,savedAt:22});
  for(const attempt of [request,null])assert.match(updateFeedback(state,attempt),/A.MOV.*Update Premiere/);
  assert.match(updateFeedback(state,{failed:true,message:'Reconnect the footage drive.'}),/Reconnect/);
 }
 skipped_assets.push({name:'C.MOV',reason:'import'});
 const s={paired:true,state:'saved',snapshot_summary};
 assert.match(premiereStatus(s).title,/2 clips not imported/);
 assert.match(updateFeedback(s,request),/A.MOV and 1 more/);
 const saved={...s,snapshot_summary:{revision:6,saved_at:24,clips:6}};
 assert.equal(premiereStatus(saved).attention,false);
 assert.match(updateFeedback(saved,{revision:6,previous:5}),/saved the update/);
});

test('search repair stays quiet unless needed, guides the editor and never infers success from a receipt',()=>{
 const base={paired:true,state:'saved',snapshot_summary:{clips:900,saved_at:18,bin_membership:{
  person:{matched:0,expected:186,missing:186}
 }}};
 const check=(state,extra={},error='')=>premiereStatus({...base,search:{state},...extra},error);
 for(const state of ['idle','checking','current','unknown'])
  assert.deepEqual(check(state),premiereStatus(base));
 assert.match(check('stale').title,/search/i);
 assert.match(check('stale').next,/repair/i);
 assert.equal(check('stale').savedAt,18);
 assert.match(check('waiting_for_quit').next,/quit/i);
 assert.match(check('preparing').title,/preparing/i);
 assert.match(check('reopen').next,/open/i);
 assert.match(check('rebuilding').next,/keep the project open/i);
 assert.match(check('save').next,/save/i);
 assert.match(check('verifying').title,/checking saved/i);
 assert.match(check('repaired').title,/up to date/i);
 for(const state of ['failed','incomplete'])assert.match(check(state).next,/diagnostics/i);
 assert.match(check('repaired',{},'offline').next,/Reconnecting/);
 assert.match(check('stale',{pending:[{}]}).title,/pending/);
 assert.match(check('repaired',{state:'conflict'}).title,/paused/);
 assert.match(check('waiting_for_quit',{pending:[{}]}).next,/quit/i);
 assert.match(check('reopen',{journal:{error:'Reconnect the footage drive.'}}).next,/Reconnect/);
});
