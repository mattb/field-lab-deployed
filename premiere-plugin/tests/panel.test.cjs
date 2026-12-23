const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const code=fs.readFileSync(require.resolve('../main.js'),'utf8');

async function panel(){
 const events=[],el={},files={'request.json':null,'status.json':{native_project_path:'/paired.prproj',pending:[]}};
 const folder={
  getEntry:async name=>{if(!(name in files))throw Error('missing');return {read:async()=>JSON.stringify(files[name])};},
  createFile:async()=>{let data;return {
   write:async body=>{data=JSON.parse(body);},
   moveTo:async(_,{newName})=>{events.push(newName==='activity.json'?data.stage:'ack');files[newName]=data;}
  };}
 };
 const host={project:null};
 const modules={
  premierepro:{Project:{async getActiveProject(){events.push('project check');return host.project;}}},
  uxp:{storage:{localFileSystem:{getEntryForPersistentToken:async()=>folder}}},
  './manifest.json':require('../manifest.json'),'./commands.js':{},
  './native.js':{nativeAdapter:()=>({apply:async(_,progress)=>{
   events.push('apply');
   await progress('metadata',0,1000);
   await progress('metadata',24,1000);
   return {status:'saved'};
  }})}
 };
 const context=vm.createContext({
  require:name=>modules[name],localStorage:{getItem:k=>k==='fieldlab-folder'?'token':null},
  document:{getElementById:id=>el[id]??={addEventListener(){}}}
 });
 vm.runInContext(code,context);
 await new Promise(resolve=>setImmediate(resolve));
 vm.runInContext('timer=1',context);
 return {files,events,host,poll:()=>context.sync(true),manual:()=>context.sync()};
}

test('idle polling reads the outbox without calling Premiere or writing logs',async()=>{
 const p=await panel();
 for(let i=0;i<200;i++)await p.poll();
 assert.deepEqual(p.events,[]);
});

test('wrong projects wait quietly, new work and manual retries still run',async()=>{
 const p=await panel();
 p.files['request.json']={operation_id:'op_1',revision:1,native_project_path:'/paired.prproj'};
 for(let i=0;i<10;i++)await p.poll();
 assert.deepEqual(p.events,['project','project check']);
 p.host.project={path:'/paired.prproj'};
 await p.manual();
 assert.deepEqual(p.events.slice(2),['project check','apply','metadata','receipt','ack','finished']);
 assert.equal(p.files['receipt.json'].status,'saved');
 assert.ok(!JSON.stringify(p.files['activity.json']).includes('.prproj'));
 for(let i=0;i<10;i++)await p.poll();
 assert.equal(p.events.length,8);
 p.files['request.json'].operation_id='op_2';
 await p.poll();
 assert.equal(p.files['receipt.json'].operation_id,'op_2');
 assert.equal(p.events.filter(e=>e==='apply').length,2);
 delete p.files['receipt.json'];
 await p.poll();
 assert.equal(p.events.filter(e=>e==='apply').length,3);
 assert.equal(p.files['receipt.json'].operation_id,'op_2');
});
