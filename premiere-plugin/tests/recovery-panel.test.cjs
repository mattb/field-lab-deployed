const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const code = fs.readFileSync(require.resolve('../main.js'), 'utf8');
const path = '/Ingests/Paired.prproj';
const expected = '00000000-1111-4222-8333-444444444444';
const observed = '11111111-1111-4222-8333-444444444444';
const tick = () => new Promise(resolve => setImmediate(resolve));
const request = (revision=3) => ({
  operation_id:'op_'+revision, revision, project_id:'shoot', project_root:'/Ingests',
  native_project_path:path, desired_hash:'hash_'+revision, base_readback:{native_project_guid:expected}
});
const wrapped = () => ({identity_request:request(), operation_id:'op_3', revision:3, native_project_path:'the updated Field Lab panel'});

function problem(code, extra={}) {
  const waiting = code==='PROJECT_WAIT';
  const identity = {operation_id:'op_3',expected,observed:waiting?null:observed,path_matches:true,
    decision:waiting?'waiting':'mismatch',matched:waiting?0:1,total:4,confirmable:!waiting,...extra};
  return Object.assign(new Error(waiting?'Waiting for Premiere':'Check the open project'),{code,identity});
}

// Drive the real panel's persisted automatic startup and click handlers without
// touching Premiere or creating a real pairing. Advance the clock between polls.
async function panel(initial, apply, {http=false}={}) {
  const files = {'request.json':initial,'status.json':{native_project_path:path,pending:[]},
    'receipt.json':{operation_id:'op_3', status:'error',message:'The paired project was replaced by a different Premiere project'}};
  const elements = {}, calls = [], receipts = [];
  let now = 100000;
  const bridge = {
    getEntry:async name=>{
      if (!(name in files)) throw Error('missing');
      return {read:async()=>JSON.stringify(files[name])};
    },
    createFile:async()=>{
      let data;
      return {write:async body=>{data=JSON.parse(body);},
        moveTo:async(_,{newName})=>{
          files[newName]=data;
          if(newName==='receipt.json') receipts.push(data);
        }};
    }
  };
  const host = {project:{path,guid:observed}};
  const storage = new Map([[http?'fieldlab-token':'fieldlab-folder','token'],['fieldlab-autosync','1']]);
  async function fetch(url,options) {
    assert.equal(options.headers.Authorization,'Bearer token');
    let body;
    if(url.endsWith('/status')) body=files['status.json'];
    else if(url.includes('/request?')) body=files['request.json'];
    else if(url.endsWith('/receipt')) {
      receipts.push(JSON.parse(options.body));
      body={};
    } else throw Error('Unexpected test URL');
    return {ok:true,json:async()=>body};
  }
  const modules = {
    premierepro:{Project:{getActiveProject:async()=>host.project}},
    uxp:{host:{version:'26.3.0'},storage:{localFileSystem:{getEntryForPersistentToken:async()=>bridge,
      getFolder:async()=>host.selection,createPersistentToken:async entry=>entry.name}}},
    './manifest.json':require('../manifest.json'),'./commands.js':{},
    './native.js':{nativeAdapter:()=>({apply:async (op, progress, project, approval)=>{
      calls.push({op,project,approval});
      return apply(op,approval,progress);
    }})}
  };
  const context=vm.createContext({
    Date:class extends Date {static now(){return now;}},
    fetch, AbortController, setTimeout, clearTimeout, setInterval:()=>1,clearInterval(){},
    require:name=>modules[name],
    localStorage:{getItem:key=>storage.get(key),setItem:(k,v)=>storage.set(k,v)},
    document:{getElementById:id=>elements[id]??={style:{},addEventListener(name,callback){this[name]=callback;}}}
  });
  vm.runInContext(code,context);
  await tick();
  return {files,calls,receipts,host,elements,
    poll:async (ms=0)=>{now+=ms;await context.sync(true);},
    click:async id=>{await elements[id].click();await tick();}};
}

test('reopening the panel resumes revision 3 after Premiere becomes ready, without acknowledgement storms',async()=>{
  let ready=false;
  const p=await panel(wrapped(),async()=>{
    if(!ready)throw problem('PROJECT_WAIT');
    return {status:'saved',readback:{native_project_guid:observed},
      identity:{expected,observed,decision:'continuity',matched:789,total:789,path_matches:true}};
  });
  assert.equal(p.calls.length,1);
  assert.deepEqual(JSON.parse(JSON.stringify(p.calls[0].op)),request());
  for(let i=0;i<200;i++)await p.poll();
  assert.equal(p.calls.length,1);
  assert.equal(p.receipts.length,0);
  assert.equal(p.files['activity.json'].identity.decision,'waiting');
  assert.equal(p.files['activity.json'].identity.expected,expected);
  assert.equal(p.files['activity.json'].identity.observed,null);
  assert.equal(p.files['activity.json'].identity.host_version,'26.3.0');
  assert.ok(!JSON.stringify(p.files['activity.json']).includes(path));
  ready=true;
  await p.poll(60000);
  for(let i=0;i<200;i++)await p.poll(2000);
  assert.equal(p.calls.length,2);
  assert.equal(p.receipts[0].identity.observed,observed);
  assert.equal(p.receipts[0].identity.retries,1);
  assert.deepEqual(p.receipts.map(r=>[r.status,r.operation_id,r.desired_hash]),[['saved','op_3','hash_3']]);
});

test('manual sync after switching back to the paired project bypasses the automatic cooldown',async()=>{
  const p=await panel(null,async()=>({status:'saved'}));
  p.files['request.json']=wrapped();
  p.host.project={path:'/Other.prproj',guid:observed};
  await p.poll();
  assert.equal(p.calls.length,0);
  assert.equal(p.receipts.length,0);
  p.host.project={path,guid:expected};
  await p.click('sync');
  assert.equal(p.receipts[0].operation_id,'op_3');
  assert.equal(p.receipts[0].status,'saved');
});

test('an ambiguous match requires an explicit click and the original evidence object',async()=>{
  const issue=problem('PROJECT_CONFIRM');
  const p=await panel(request(),async(op,approval)=>{
    if(approval!==issue.identity)throw issue;
    return {status:'saved'};
  });
  assert.equal(p.receipts.length,0);
  assert.notEqual(p.elements['confirm-project'].style.display,'none');
  await p.poll(2000);
  assert.ok(p.calls.every(c=>!c.approval));
  await p.click('confirm-project');
  assert.equal(p.calls.at(-1).approval,issue.identity);
  assert.equal(p.receipts.length,1);
  assert.equal(p.receipts[0].status,'saved');
});

test('a changed operation cannot inherit confirmation from the previous prompt',async()=>{
  const p=await panel(request(),async op=>{throw problem('PROJECT_CONFIRM',{operation_id:op.operation_id});});
  p.files['request.json']=request(4);
  await p.click('confirm-project');
  await p.poll(60000);
  assert.ok(p.calls.some(c=>c.op.operation_id==='op_4'));
  assert.ok(p.calls.every(c=>!c.approval));
  assert.equal(p.receipts.length,0);
});

test('unrelated failures are reported to the bridge without automatic identity approval',async()=>{
  const p=await panel(wrapped(),async()=>{throw new Error('Could not import a clip');});
  assert.equal(p.receipts.length,1);
  assert.equal(p.receipts[0].status,'error');
  assert.match(p.receipts[0].message,/Could not import a clip/);
});

test('a delayed response cannot produce a second apply on overlapping polls',async()=>{
  let release;
  const gate=new Promise(resolve=>{release=resolve;});
  const p=await panel(wrapped(),async()=>{await gate;return {status:'saved'};});
  assert.equal(p.calls.length,1);
  await Promise.all(Array.from({length:100},()=>p.poll(2000)));
  assert.equal(p.calls.length,1);
  assert.equal(p.receipts.length,0);
  release();
  await tick();
  assert.equal(p.receipts.length,1);
});

test('a mismatch with no ownership evidence never offers an override',async()=>{
  const issue=problem('PROJECT_CONFIRM',{confirmable:false,matched:0});
  const p=await panel(request(),async()=>{throw issue;});
  for(let i=0;i<20;i++)await p.poll(2000);
  const button=p.elements['confirm-project'];
  assert.ok(button.hidden||button.disabled||button.style.display==='none');
  assert.ok(p.calls.every(c=>!c.approval));
  assert.ok(p.receipts.every(r=>r.status!=='saved'));
});


test('a persisted local service connection also resumes a legacy failure automatically',async()=>{
  const p=await panel(wrapped(),async()=>({status:'saved'}),{http:true});
  assert.equal(p.calls.length,1);
  assert.equal(p.calls[0].op.native_project_path,path);
  assert.equal(p.receipts.length,1);
  assert.equal(p.receipts[0].operation_id,'op_3');
  assert.equal(p.receipts[0].status,'saved');
});

test('host readiness failures keep the request pending until a path becomes available',async()=>{
  const p=await panel(null,async()=>({status:'saved'}));
  p.files['request.json']=wrapped();
  for (const inactive of [null, {}, {get path(){throw Error('Still opening');}}]) {
    p.host.project=inactive;
    await p.poll(60000);
    assert.equal(p.calls.length,0);
    assert.equal(p.receipts.length,0);
  }
  p.host.project={path,guid:expected};
  await p.poll(60000);
  assert.equal(p.receipts.length,1);
  assert.equal(p.receipts[0].operation_id,'op_3');
  assert.equal(p.receipts[0].status,'saved');
});

test('three readiness failures show practical guidance while background retry continues',async()=>{
  let ready=false;
  const p=await panel(request(),async()=>{
    if(!ready)throw problem('PROJECT_WAIT');
    return {status:'saved'};
  });
  await p.poll(60000);
  assert.match(p.elements.status.textContent,/Waiting for Premiere/);
  await p.poll(60000);
  assert.match(p.elements.status.textContent,/drive.*Paired.prproj.*Check again.*keep trying/);
  assert.notEqual(p.elements.recheck.style.display,'none');
  assert.equal(p.receipts.length,0);
  ready=true;
  await p.poll(60000);
  assert.equal(p.receipts[0].status,'saved');
});

for(const operation of [{command:{kind:'reveal'}},{command:{kind:'selects'}},{relink:true,projection_version:4}]){
  test((operation.command?.kind||'relink')+' reports an identity mismatch immediately after transient startup',async()=>{
    let opening=true;
    const p=await panel({...request(),...operation},async()=>{
      if(opening)throw problem('PROJECT_WAIT');
      throw problem('PROJECT_CONFIRM',{confirmable:false});
    });
    assert.equal(p.receipts.length,0);
    opening=false;
    await p.poll(60000);
    assert.equal(p.receipts.length,1);
    const receipt=p.receipts[0];
    assert.equal(receipt.status,'error');
    assert.equal(receipt.identity.observed,observed);
    assert.equal(receipt.identity.decision,'mismatch');
    assert.equal(receipt.identity.path_matches,true);
    assert.equal(receipt.readback,undefined);
    assert.match(receipt.message,/check the project.*Try again after sync/);
    assert.equal(p.elements['confirm-project'].style.display,'none');
  });
}

for(const http of [true,false])test('deliver a deferred relink through '+(http?'HTTP':'the project folder'),async()=>{
 const op=request();
 op.assets=[{asset_id:'keep',native_aliases:[{asset_id:'later',redirect:true,relative_path:'card/shot.mp4'}]}];
 const p=await panel({...wrapped(),identity_request:undefined,redirect_request:op},async()=>({status:'saved'}),{http});
 assert.equal(p.calls.length,1);
 assert.equal(p.calls[0].op.assets[0].native_aliases[0].asset_id,'later');
 assert.equal(p.receipts[0].status,'saved');
});

for(const http of [false,true])test('the 637/789 recovery keeps skipped clips visible after idle '+(http?'HTTP':'folder')+' polls',async()=>{
 const op=wrapped();
 const rows=Array.from({length:152},(_,i)=>({asset_id:i.toString(16).padStart(32,'0'),reason:i?'missing':'path'}));
 const names=rows.map((row,i)=>({...row,name:'DAY01/CARD 1/Interview '+i+'.MOV'}));
 op.identity_request.assets=names;
 const p=await panel(op,async(_,approval,progress)=>{
  assert.equal(approval,null);
  const identity={expected,observed,decision:'continuity',matched:637,total:789,path_matches:true,
   issues:names,counts:{path:1,missing:151,PRIVATE:1}};
  await progress('identity',0,0,identity);
  return {status:'saved',identity,readback:{assets:Array(637).fill({}),imported_assets:["new"],skipped_assets:rows}};
 },{http});
 const verify=()=>{
  assert.match(p.elements.status.textContent,/^Saved to Premiere · 637 clips synced\.$/);
  assert.match(p.elements.details.textContent,/Interview 0.MOV — Linked to a different file/);
  assert.match(p.elements.details.textContent,/Interview 151.MOV — Moved or removed in Premiere/);
 };
 verify();
 assert.equal(p.receipts[0].readback.skipped_assets.length,152);
 assert.equal(p.receipts[0].identity.issues.length,24);
 assert.deepEqual(p.receipts[0].identity.counts,{path:1,missing:151});
 if(!http){
  const body=JSON.stringify(p.files['activity.json']);
  assert.ok(Buffer.byteLength(body)<4096);
  assert.doesNotMatch(body,/PRIVATE|CARD 1|Interview|Ingests/);
 }
 p.files['request.json']=null;
 p.files['status.json']={native_project_path:path,state:'saved',saved_revision:3,
  snapshot_summary:{clips:637,skipped_assets:names}};
 for(let i=0;i<10;i++)await p.poll(2000);
 verify();
 p.files['status.json'].state='cancelled';
 p.files['status.json'].cancel_event={code:'source_unavailable',reason:'Open the clip in Premiere and check its link.'};
 await p.poll(2000);
 verify();
 p.files['status.json'].state='saved';
 p.files['status.json'].snapshot_summary={clips:789};
 await p.poll(2000);
 assert.doesNotMatch(p.elements.status.textContent,/unchanged/);
 assert.doesNotMatch(p.elements.details.textContent,/Interview/);
});

test('manual exception details identify an alias without exposing technical codes',async()=>{
 const op=request();
 op.assets=[{asset_id:'one',name:'Original.wav',native_aliases:[{asset_id:'two',relative_path:'Day2/Copy.wav'}]}];
 const p=await panel(op,async()=>({status:'saved',readback:{assets:[{}],skipped_aliases:[{asset_id:'two',reason:'edited'}]}}));
 assert.match(p.elements.status.textContent,/^Saved to Premiere · 1 clip synced\.$/);
 assert.equal(p.elements.details.textContent,'Clips left unchanged in Premiere\n\nDay2/Copy.wav — Edited in Premiere');
});

test('if every clip needs review the panel explains why without claiming a save',async()=>{
 const op=request();
 op.assets=[{asset_id:'one',relative_path:'Day1/Interview.mov'}];
 const p=await panel(op,async()=>({status:'conflict',readback:{assets:[],skipped_assets:[{asset_id:'one',reason:'offline'}]}}));
 assert.equal(p.receipts[0].readback.skipped_assets[0].name,'Day1/Interview.mov');
 p.files['request.json']=null;
 p.files['status.json']={native_project_path:path,state:'conflict',saved_revision:2,last_receipt:p.receipts[0]};
 await p.poll(2000);
 assert.match(p.elements.status.textContent,/edits are unchanged/);
 assert.doesNotMatch(p.elements.status.textContent,/Saved/);
 assert.match(p.elements.details.textContent,/Day1\/Interview.mov — Media is offline/);
});

for(const http of [false,true]){
 const mode=http?'HTTP':'folder';
 test(mode+' resumes a mid-sync project switch on the next poll of the paired project',async()=>{
  let changed=true;
  const p=await panel(wrapped(),async()=>{
   if(changed)throw problem('PROJECT_CHANGED',{decision:'changed',path_matches:false});
   return {status:'saved'};
  },{http});
  assert.equal(p.receipts.length,0);
  assert.match(p.elements.status.textContent,/resume.*Paired.prproj/);
  p.host.project={path:'/Other.prproj'};
  for(let i=0;i<12;i++)await p.poll(2000);
  assert.equal(p.calls.length,1);
  assert.equal(p.receipts.length,0);
  assert.equal(p.elements['confirm-project'].style.display,'none');
  if(!http)assert.equal(p.files['activity.json'].identity.decision,'changed');
  changed=false;
  p.host.project={path,guid:expected};
  await p.poll(2000);
  assert.equal(p.calls.length,2);
  assert.equal(p.calls[1].approval,null);
  assert.deepEqual(p.receipts.map(r=>[r.status,r.operation_id]),[['saved','op_3']]);
 });

 for(const added of [false,true])test(mode+' distinguishes held edits from saved imports, added='+added,async()=>{
  const op=request();
  op.assets=[{asset_id:'a',relative_path:'Day2/Camera.mov'}];
  const readback={assets:[],skipped_assets:[{asset_id:'a',reason:added?'metadata':'import'}],imported_assets:added?['a']:[]};
  const p=await panel(op,async()=>({status:'unchanged',readback}),{http});
  const verify=()=>{
   assert.doesNotMatch(p.elements.status.textContent,/to check|See Details/);
   if(added)assert.match(p.elements.status.textContent,/Saved to Premiere · 1 new clip/);
   else {
    assert.doesNotMatch(p.elements.status.textContent,/saved|paused/i);
    assert.match(p.elements.details.textContent,/couldn’t import/);
   }
   assert.match(p.elements.details.textContent,/Day2\/Camera.mov/);
  };
  verify();
  if(!http){
   for(let i=0;i<20;i++)await p.poll(2000);
   assert.equal(p.calls.length,1);
  }
  p.files['request.json']=null;
  p.files['status.json']={native_project_path:path,state:'unchanged',snapshot_summary:{
   ...readback,clips:789,skipped_assets:[{...readback.skipped_assets[0],name:'Day2/Camera.mov'}]}};
  await p.poll(2000);
  verify();
  assert.doesNotMatch(p.elements.status.textContent,/789/);
  const state=p.files['status.json'];
  state.state='cancelled';
  state.cancel_event={code:'source_unavailable'};
  Object.assign(state.snapshot_summary,{unchanged:true,saved_at:10,imports_saved_at:added?20:null});
  await p.poll(2000);
  verify();
  assert.doesNotMatch(p.elements.summary.textContent,/789/);
  assert.equal(p.elements.summary.textContent.includes('saved'),added);
  assert.equal(p.receipts.length,1);
 });

 test(mode+' skipped People bins show the retry action and saved count',async()=>{
  const readback={assets:[{}],skipped_bins:[{name:'Sam',kind:'person'}]};
  const p=await panel(request(),async()=>({status:'saved',readback}),{http});
  p.files['request.json']=null;
  p.files['status.json']={native_project_path:path,state:'saved',snapshot_summary:{clips:1,person_bin_count:2,skipped_bins:readback.skipped_bins}};
  await p.poll(2000);
  assert.match(p.elements.status.textContent,/^Saved to Premiere · 1 clip synced\.$/);
  assert.match(p.elements.details.textContent,/Update Premiere.*\n\nSam/);
  assert.match(p.elements.summary.textContent,/2 people bins/);
 });

 test(mode+' skipped tag bins remain visible after save and idle polls',async()=>{
  const readback={assets:[{}],skipped_bins:[{name:'Interview'}]};
  const p=await panel(request(),async()=>({status:'saved',readback}),{http});
  const verify=()=>{
   assert.match(p.elements.status.textContent,/^Saved to Premiere · 1 clip synced\.$/);
   assert.match(p.elements.details.textContent,/Update Premiere.*\n\nInterview/);
  };
  verify();
  p.files['request.json']=null;
  p.files['status.json']={native_project_path:path,state:'saved',snapshot_summary:{clips:1,skipped_bins:readback.skipped_bins}};
  await p.poll(2000);
  verify();
 });
}

test('a saved field project keeps 264 routine exceptions behind Details',async()=>{
 const skipped_assets=Array.from({length:264},(_,i)=>({name:'Clip '+i,reason:i<216?'metadata':i<259?'path':'edited'}));
 const p=await panel(request(),async()=>({status:'saved',readback:{assets:Array(671).fill({}),skipped_assets}}));
 const display=()=>assert.equal(p.elements.status.textContent,'Saved to Premiere · 671 clips synced.');
 display();
 await p.click('toggle-details');
 assert.equal(p.elements.advanced.style.display,'block');
 assert.match(p.elements.details.textContent,/Clip 263 — Edited in Premiere/);
 await p.click('toggle-details');
 p.files['request.json']=null;
 p.files['status.json']={state:'saved',snapshot_summary:{clips:671,skipped_assets,tag_bins:25}};
 await p.poll(2000);
 display();
 assert.equal(p.elements.advanced.style.display,'none');
 assert.equal(p.elements.summary.textContent,'25 tag bins');
});

test('partial repairs show actual matches behind Details without claiming full sync',async()=>{
 const bin_membership={person:{expected:3,matched:2},tag:{expected:1,matched:1}};
 const p=await panel(request(),async()=>({status:'saved',readback:{assets:[{membership_only:true}],bin_membership}}));
 function check(){
  assert.equal(p.elements.status.textContent,'Saved to Premiere.');
  assert.match(p.elements.details.textContent,/People and Tags only · 1 clip/);
  assert.match(p.elements.details.textContent,/People · 2 of 3 matches confirmed/);
 }
 check();
 p.files['request.json']=null;
 p.files['status.json']={state:'saved',snapshot_summary:{clips:1,membership_only:[{}],bin_membership}};
 await p.poll(2000);
 check();
});

for(const http of [true,false])test('updated panel resumes a pending metadata repair via '+(http?'HTTP':'folder'),async()=>{
 const op={...request(),projection_version:5};
 const p=await panel({...wrapped(),identity_request:undefined,membership_request:op},async()=>({status:'saved'}),{http});
 assert.equal(p.calls.length,1);
 assert.equal(p.calls[0].op.projection_version,5);
 assert.equal(p.receipts[0].status,'saved');
});

for(const field of ['search_first_request','search_refresh_request','transcript_request'])
for(const http of [true,false])test('updated panel resumes '+field+' via '+(http?'HTTP':'folder'),async()=>{
 const op={...request(),projection_version:5,search_first:true};
 const p=await panel({...wrapped(),identity_request:undefined,[field]:op},async()=>({status:'saved'}),{http});
 assert.equal(p.calls.length,1);
 assert.equal(p.calls[0].op.search_first,true);
 assert.equal(p.receipts[0].status,'saved');
});

test('project picker clears the previous pairing and counts even when both folders are named Ingests',async()=>{
 const p=await panel(null,async()=>{throw Error('unexpected write');});
 p.files['status.json']={native_project_path:path,state:'saved',snapshot_summary:{clips:789,person_bins:27,saved_at:1}};
 await p.poll();
 assert.match(p.elements.summary.textContent,/27 people bins/);
 await p.click('folder'); // cancelled
 assert.equal(p.elements['sync-mode'].textContent,'Automatic sync on');
 assert.match(p.elements.summary.textContent,/27 people bins/);
 const next={native_project_path:'/Annex/Ingests/Late arrival.prproj',state:'ready'};
 p.host.selection={name:'Ingests',getEntry:async()=>({name:'bridge',isFolder:true,
   getEntry:async name=>({read:async()=>JSON.stringify(name==='status.json'?next:null)})})};
 await p.click('folder');
 assert.equal(p.elements['sync-mode'].textContent,'Paused');
 assert.equal(p.elements['native-label'].textContent,'Paired with Late arrival.prproj');
 assert.equal(p.elements.summary.textContent,'');
 assert.equal(p.elements.details.textContent,'');
 assert.equal(p.elements['confirm-project'].style.display,'none');
 assert.match(p.elements.status.textContent,/Start sync/);
 await p.click('start');
 assert.equal(p.elements['native-label'].textContent,'Paired with Late arrival.prproj');
 assert.equal(p.elements.summary.textContent,'');
 assert.equal(p.calls.length,0);
});

test('unpaired panel does not assert Premiere has no open project',()=>{
 assert.doesNotMatch(fs.readFileSync(require.resolve('../index.html'),'utf8'),/no project open/i);
});

for(const http of [false,true]){
 test('partial import stays actionable across idle polls and clears on recovery, HTTP='+http,async()=>{
  const op=request();
  op.assets=[{asset_id:'a',relative_path:'Day2/Camera.mov'}];
  const missed={asset_id:'a',reason:'import'};
  const readback={assets:[{},{}],skipped_assets:[missed,{reason:'edited',asset_id:'b'}]};
  const p=await panel(op,async()=>({status:'saved',readback}),{http});
  const verify=()=>{
   assert.match(p.elements.status.textContent,/2 clips synced.*couldn’t import 1 clip.*Update Premiere/);
   assert.match(p.elements.details.textContent,/Day2\/Camera.mov/);
  };
  verify();
  p.files['request.json']=null;
  const state=p.files['status.json']={native_project_path:path,state:'saved',
   snapshot_summary:{clips:2,skipped_assets:[{...missed,name:'Day2/Camera.mov'}]}};
  for(let i=0;i<100;i++)await p.poll(2000);
  verify();
  state.snapshot_summary={clips:3};
  await p.poll(2000);
  assert.equal(p.elements.status.textContent,'Saved to Premiere · 3 clips synced.');
  assert.doesNotMatch(p.elements.details.textContent,/Camera.mov/);
 });
 test('preview failure records diagnostic values, stays calm and allows the next sync, HTTP='+http,async()=>{
  const preview={initial:0,observed:0,start:12,requested:12,accepted:false,attempts:3};
  const p=await panel({...request(),command:{kind:'reveal'}},async op=>{
   if(op.command)throw Object.assign(Error('Could not seek source clip'),{preview});
   return {status:'saved',readback:{assets:[{}]}};
  },{http});
  const verify=()=>{
   assert.match(p.elements.status.textContent,/watch it in the Library/);
   assert.doesNotMatch(p.elements.details.textContent,/Error|stack|Could not seek|\.js:/);
   assert.equal(p.elements['sync-mode'].textContent,'Automatic sync on');
  };
  verify();
  assert.deepEqual(p.receipts[0].preview,preview);
  assert.match(p.receipts[0].message,/Could not seek/);
  if(!http)for(let i=0;i<10;i++)await p.poll(2000);
  assert.equal(p.receipts.length,1);
  p.files['request.json']=null;
  p.files['status.json']={state:'cancelled',native_project_path:path,last_receipt:p.receipts[0],cancel_event:{code:'preview_failed'}};
  await p.poll(2000);
  verify();
  p.files['request.json']=request(4);
  await p.poll(2000);
  assert.equal(p.receipts[1].status,'saved');
  assert.equal(p.elements.status.textContent,'Saved to Premiere · 1 clip synced.');
 });
}
