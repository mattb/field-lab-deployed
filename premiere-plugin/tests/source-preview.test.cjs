const test=require('node:test');
const assert=require('node:assert/strict');
const {commandAdapter}=require('../commands.js');

function previewFixture({seconds=0,start=0,requested=4,behavior}={}){
 const clip={getId:()=> 'camera',getMediaFilePath:()=>'/camera.mov',getMedia:()=>({getStart:()=>({seconds:start})})};
 const state={seconds,calls:[],active:clip,saves:0};
 const monitor={
  openProjectItem:item=>item===clip,
  getProjectItem:()=>state.active,
  getPosition:()=>({seconds:state.seconds}),
  setPosition:time=>{
   state.calls.push(time.seconds);
   if(behavior)return behavior(state,time.seconds);
   state.seconds=time.seconds;
   return true;
  }
 };
 const ppro={SourceMonitor:monitor,TickTime:{createWithSeconds:seconds=>({seconds})}};
 const project={guid:'session',getRootItem:()=>({}),save:()=>++state.saves};
 const request={assets:[{asset_id:'a',path:'/camera.mov',duration:30}],command:{kind:'reveal',ranges:[{asset_id:'a',start:requested,end:30}]}};
 const adapter=commandAdapter(ppro,{projectItem:i=>i,resolveTree:()=>({managed:{},external:[{clip,id:'a'}]})});
 return {state,monitor,clip,run:()=>adapter.execute(project,request)};
}

test('already at zero needs no seek, even when the camera has nonzero source timecode',async()=>{
 const f=previewFixture({start:550,requested:0,behavior:()=>false});
 assert.equal((await f.run()).status,'saved');
 assert.equal(f.state.saves,0);
 assert.deepEqual(f.state.calls,[]);
});
test('clip-relative position stays relative when source TC is nonzero',async()=>{
 const f=previewFixture({start:550,requested:12});
 assert.equal((await f.run()).readback.navigation.seconds,12);
 assert.deepEqual(f.state.calls,[12]);
});
test('a source-time readback outside the duration seeks in source coordinates',async()=>{
 const f=previewFixture({seconds:550,start:550,requested:12});
 assert.equal((await f.run()).readback.navigation.seconds,12);
 assert.deepEqual(f.state.calls,[562]);
});
test('wait for a pending source switch and a rejected first seek, verify despite false return',async()=>{
 let reads=0,staleReads=0;
 const f=previewFixture({behavior:(s,t)=>{if(s.calls.length===2)s.seconds=t;return false;}});
 f.monitor.getProjectItem=()=>++reads===1?{getId:()=> 'old'}:f.clip;
 f.monitor.getPosition=()=>{if(reads===1)staleReads++;return {seconds:f.state.seconds};};
 assert.equal((await f.run()).status,'saved');
 assert.equal(staleReads,0);
 assert.deepEqual(f.state.calls,[4,4]);
});
test('delayed playhead after setPosition resolves without repeating the seek',async()=>{
 const f=previewFixture({behavior:(s,t)=>{setTimeout(()=>{s.seconds=t;},5);return true;}});
 assert.equal((await f.run()).status,'saved');
 assert.deepEqual(f.state.calls,[4]);
});
test('stop retrying when the editor opens another source',async()=>{
 const f=previewFixture({behavior:(s,t)=>{s.active={getId:()=> 'new'};s.seconds=t;return true;}});
 await assert.rejects(f.run(),/preview again/);
 assert.deepEqual(f.state.calls,[4]);
 assert.equal(f.state.saves,0);
});
test('bounded deadline for a stuck monitor includes safe diagnostics, no save or generated sequence',async()=>{
 const f=previewFixture({behavior:()=>true});
 await assert.rejects(f.run(),e=>e.preview.attempts===6&&e.preview.observed===0&&e.preview.requested===4&&e.preview.accepted===true);
 assert.equal(f.state.saves,0);
});
