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
    uxp:{host:{version:'26.3.0'},storage:{localFileSystem:{getEntryForPersistentToken:async()=>bridge}}},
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
