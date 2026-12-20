const {test}=require('node:test');const assert=require('node:assert/strict');const {nativeAdapter,validate,token}=require('../native.js');
class XMPMeta{constructor(packet){this.data=packet?JSON.parse(packet):{};}getProperty(ns,key){return key in this.data?{value:this.data[key]}:null;}setProperty(ns,key,value){this.data[key]=value;}serialize(){return JSON.stringify(this.data);}}
function fixture(){let current,locked=false;const all=[],transcriptImports=[];class Folder{constructor(name){this.name=name;this.items=[];this.metadata='';all.push(this);}async getItems(){return this.query?all.filter(i=>i instanceof Clip&&Object.values(JSON.parse(i.metadata||'{}')).some(v=>String(v).includes(this.query))):this.items;}createBinAction(name){assert.ok(locked,'Requires locked access');return ()=>this.items.push(new Folder(name));}createSmartBinAction(name,query){assert.ok(locked,'Requires locked access');return ()=>{const f=new Folder(name);f.query=query;this.items.push(f);};}createMoveItemAction(i,target){assert.ok(locked,'Requires locked access');return ()=>{for(const f of all)if(f instanceof Folder&&f.items.includes(i))f.items.splice(f.items.indexOf(i),1);target.items.push(i);};}createRemoveItemAction(i){return ()=>this.items.splice(this.items.indexOf(i),1);}}
 class Clip{constructor(path){this.path=path;this.name=path.split('/').at(-1);this.metadata='';this.markers=[];this.transcript='';all.push(this);}async getMediaFilePath(){return this.path;}async isSequence(){return !!this.sequence;}async getSequence(){return this.sequence;}async getInPoint(){return {seconds:0};}async getOutPoint(){return {seconds:8};}}
 class Marker{constructor(name,start,duration,comments){Object.assign(this,{name,start,duration,comments});}getComments(){return this.comments;}getName(){return this.name;}getStart(){return {seconds:this.start};}getDuration(){return {seconds:this.duration};}}
 const root=new Folder('Root');const project={path:'/test/demo.prproj',guid:'native-guid',saved:0,saveOK:true,getRootItem:async()=>root,lockedAccess(fn){locked=true;try{fn();}finally{locked=false;}},executeTransaction(fn){const actions=[];fn({addAction(a){actions.push(a);}});actions.forEach(a=>a());return true;},async importFiles(paths,_,target){paths.forEach(path=>target.items.push(new Clip(path)));return true;},async save(){this.saved++;return this.saveOK;}};current=project;
 class TrackItem{constructor(clip,at){this.clip=clip;this.start=at;this.end=at+8;this.input=0;this.output=8;}async getProjectItem(){return this.clip;}async getStartTime(){return {seconds:this.start};}async getEndTime(){return {seconds:this.end};}async getInPoint(){return {seconds:this.input};}async getOutPoint(){return {seconds:this.output};}createSetInPointAction(t){return ()=>{this.start+=t.seconds-this.input;this.input=t.seconds;};}createSetOutPointAction(t){return ()=>{this.end+=t.seconds-this.output;this.output=t.seconds;};}createMoveAction(t){return ()=>{this.start+=t.seconds;this.end+=t.seconds;};}createSetStartAction(t){return ()=>this.start=t.seconds;}createSetEndAction(t){return ()=>this.end=t.seconds;}}
 project.createSequenceFromMedia=async(name,clips,target)=>{const sequenceItem=new Clip('');sequenceItem.name=name;const video=clips.map((c,i)=>new TrackItem(c,i*8)),audio=clips.map((c,i)=>new TrackItem(c,i*8));const sequence={name,guid:'seq-'+all.length,getProjectItem:async()=>sequenceItem,getVideoTrackCount:async()=>1,getAudioTrackCount:async()=>1,getVideoTrack:async()=>({getTrackItems:()=>video}),getAudioTrack:async()=>({getTrackItems:()=>audio}),setPlayerPosition:async time=>{sequence.position=time.seconds;return true;},video,audio};sequenceItem.sequence=sequence;target.items.push(sequenceItem);return sequence;};project.getSequences=async()=>all.filter(c=>c instanceof Clip&&c.sequence).map(c=>c.sequence);project.openSequence=async sequence=>{project.opened=sequence;return true;};
 const ppro={SourceMonitor:{},ProjectItem:{cast:i=>i},Project:{getActiveProject:async()=>current},FolderItem:{cast:i=>i instanceof Folder?i:null},ClipProjectItem:{cast:i=>i instanceof Clip?i:null},Constants:{MediaType:{VIDEO:1,AUDIO:2},MetadataType:{TEXT:1}},Metadata:{addPropertyToProjectMetadataSchema:async()=>true,getProjectMetadata:async i=>i.metadata,createSetProjectMetadataAction:(i,packet)=>()=>i.metadata=packet},TickTime:{createWithSeconds:seconds=>({seconds})},Marker:{MARKER_TYPE_COMMENT:'Comment'},Markers:{getMarkers:async clip=>({getMarkers:()=>clip.markers,createRemoveMarkerAction:m=>()=>clip.markers.splice(clip.markers.indexOf(m),1),createAddMarkerAction:(name,_,start,duration,comments)=>()=>clip.markers.push(new Marker(name,start.seconds,duration.seconds,comments))})},Transcript:{importFromJSON:s=>s,createImportTextSegmentsAction:(data,clip)=>()=>{clip.transcript=data;transcriptImports.push(clip);},exportToJSON:async clip=>clip.transcript}};
 const e={protocol:1,project_id:'p',revision:1,operation_id:'op',desired_hash:'hash',native_project_path:project.path,assets:[{asset_id:'a',path:'/test/media/a.mp4',name:'a.mp4',duration:8,tags:[{id:'ice',name:'Sea ice'},{id:'interview',name:'Interview'}],notes:[{id:'n',text:'Keep this',start:null}],markers:[{id:'m',name:'Ice close-up',start:1,end:3,comments:'Useful insert',source:'operator'}],transcript_json:{language:'en-us',segments:[{start:0,duration:1,speaker:'speaker',words:[{text:'Hello',start:0,duration:1,confidence:1,type:'word',eos:true,tags:[]}]}],speakers:[{id:'speaker',name:'Morgan'}]}}]};return {ppro,adapter:nativeAdapter(ppro,{XMPMeta}),e,project,all,transcriptImports,get clips(){return all.filter(x=>x instanceof Clip);},setCurrent(p){current=p;}};}
test('scope validation rejects invalid ranges and code-like identity',()=>{const f=fixture();assert.equal(validate(f.e),f.e);f.e.assets[0].markers[0].end=99;assert.throws(()=>validate(f.e),/range/);assert.throws(()=>token('a/b'),/identity/);assert.notEqual(token('a:b'),token('a_b'));});
test('one source can appear in multiple exact tag bins with markers and native transcript',async()=>{const f=fixture();const r=await f.adapter.apply(f.e);assert.equal(r.status,'saved');assert.equal(r.readback.bins.length,2);assert.equal(f.clips.length,1);assert.equal(f.clips[0].markers.length,1);assert.equal(f.transcriptImports.length,1);assert.equal(f.project.saved,1);});
test('replay after a saved or lost acknowledgement creates no duplicate clips markers or transcripts',async()=>{const f=fixture();await f.adapter.apply(f.e);await f.adapter.apply(f.e);assert.equal(f.clips.length,1);assert.equal(f.clips[0].markers.length,1);assert.equal(f.transcriptImports.length,1);});
test('native marker edits and deletions block replacement',async()=>{const f=fixture();await f.adapter.apply(f.e);f.clips[0].markers[0].name='Editor correction';f.e.revision++;let r=await f.adapter.apply(f.e);assert.equal(r.status,'conflict');assert.equal(f.clips[0].markers[0].name,'Editor correction');f.clips[0].markers=[];r=await f.adapter.apply(f.e);assert.equal(r.status,'conflict');assert.equal(f.clips[0].markers.length,0);});
test('native metadata edits preserve unknown namespaces and surface conflicts',async()=>{const f=fixture();await f.adapter.apply(f.e);let m=JSON.parse(f.clips[0].metadata);m.unrelated='Editor-owned value';m['FieldLabNotes']='Corrected by editor';f.clips[0].metadata=JSON.stringify(m);const r=await f.adapter.apply(f.e);assert.equal(r.status,'conflict');assert.equal(JSON.parse(f.clips[0].metadata).unrelated,'Editor-owned value');});
test('an interrupted unsaved native state is reconciled before retry',async()=>{const f=fixture();f.project.saveOK=false;assert.equal((await f.adapter.apply(f.e)).status,'applied');f.project.saveOK=true;assert.equal((await f.adapter.apply(f.e)).status,'saved');assert.equal(f.clips.length,1);assert.equal(f.clips[0].markers.length,1);});
test('wrong active project receives no native mutations',async()=>{const f=fixture();f.project.path='/other.prproj';await assert.rejects(f.adapter.apply(f.e),/not paired/);assert.equal(f.all.length,1);});
test('untagging removes exact SmartBin membership and leaves source/other tags intact',async()=>{const f=fixture();await f.adapter.apply(f.e);f.e.assets[0].tags=f.e.assets[0].tags.filter(t=>t.id!=='ice');const r=await f.adapter.apply(f.e);assert.equal(r.status,'saved');assert.equal(f.clips.length,1);const oldBin=f.all.find(i=>i.name==='Sea ice');assert.deepEqual(await oldBin.getItems(),[]);});
test('editor transcript corrections block reimport',async()=>{const f=fixture();await f.adapter.apply(f.e);f.clips[0].transcript='Edited transcript';const r=await f.adapter.apply(f.e);assert.equal(r.status,'conflict');assert.equal(f.transcriptImports.length,1);});

test('native Media bins retain shoot camera and card hierarchy',async()=>{const f=fixture();f.e.assets[0].relative_path='20261112/A/A001/a.mp4';const r=await f.adapter.apply(f.e);assert.equal(r.status,'saved');const card=f.all.find(i=>i.name==='A001');assert.equal(card.items[0],f.clips[0]);await f.adapter.apply(f.e);assert.equal(f.clips.length,1);});

test('a fresh plugin instance recovers ownership from saved native clip metadata',async()=>{const f=fixture();await f.adapter.apply(f.e);const fresh=nativeAdapter(f.ppro,{XMPMeta});assert.equal((await fresh.apply(f.e)).status,'saved');assert.equal(f.clips.length,1);assert.equal(f.clips[0].markers.length,1);});

test('a removed native source is surfaced as a conflict instead of recreated',async()=>{const f=fixture();const r=await f.adapter.apply(f.e);f.e.base_readback=r.readback;const media=f.all.find(i=>i.name==='Media');media.items=[];const again=await f.adapter.apply(f.e);assert.equal(again.status,'conflict');assert.equal(f.clips.length,1);});

test('first pairing may claim an empty Field Lab bin but never an unowned populated one',async()=>{const f=fixture();const root=await f.project.getRootItem();f.project.lockedAccess(()=>f.project.executeTransaction(c=>c.addAction(root.createBinAction('Field Lab'))));assert.equal((await f.adapter.apply(f.e)).status,'saved');const g=fixture();const root2=await g.project.getRootItem();g.project.lockedAccess(()=>g.project.executeTransaction(c=>c.addAction(root2.createBinAction('Field Lab'))));const occupied=(await root2.getItems())[0];g.project.lockedAccess(()=>g.project.executeTransaction(c=>c.addAction(occupied.createBinAction('Editor notes'))));await assert.rejects(g.adapter.apply(g.e),/unclaimed/);});
test('native SDK base ProjectItem boundaries receive explicit casts, not specialized wrappers',async()=>{
 const f=fixture();f.ppro.ProjectItem.cast=i=>new Proxy(i,{get(target,key){return key==='isBaseProjectItem'?true:Reflect.get(target,key);}});
 for(const method of ['getProjectMetadata','createSetProjectMetadataAction']){const original=f.ppro.Metadata[method];f.ppro.Metadata[method]=function(item,...args){assert.equal(item.isBaseProjectItem,true,'Metadata expects a base ProjectItem');return original(item,...args);};}
 const originalImport=f.project.importFiles;f.project.importFiles=function(paths,ui,target,...rest){assert.equal(target.isBaseProjectItem,true,'import target expects a base ProjectItem');return originalImport.call(this,paths,ui,target,...rest);};
 assert.equal((await f.adapter.apply(f.e)).status,'saved');
});
test('marker metadata and transcript actions are constructed under native project lock',async()=>{
 const f=fixture();let locked=false;const access=f.project.lockedAccess;f.project.lockedAccess=fn=>access(()=>{locked=true;try{fn();}finally{locked=false;}});
 const markers=f.ppro.Markers.getMarkers;f.ppro.Markers.getMarkers=async clip=>{const owner=await markers(clip);const create=owner.createAddMarkerAction;owner.createAddMarkerAction=(...args)=>{assert.equal(locked,true);return create(...args);};return owner;};
 for(const [object,method] of [[f.ppro.Metadata,'createSetProjectMetadataAction'],[f.ppro.Transcript,'createImportTextSegmentsAction']]){const original=object[method];object[method]=(...args)=>{assert.equal(locked,true);return original(...args);};}
 assert.equal((await f.adapter.apply(f.e)).status,'saved');
});

test('selects preserve source metadata and master clips and replay one native sequence',async()=>{const f=fixture();await f.adapter.apply(f.e);const source=f.clips[0],before=source.metadata;f.e.command={kind:'selects',name:'Useful explanation',ranges:[{asset_id:'a',start:1,end:3},{asset_id:'a',start:4,end:7}]};f.e.operation_id='select-op';f.e.revision=2;const r=await f.adapter.apply(f.e);assert.equal(r.status,'saved');assert.equal(source.metadata,before);assert.equal(f.project.opened.video.length,2);assert.equal(r.readback.sequence_layout.length,4);await f.adapter.apply(f.e);assert.equal(f.clips.filter(c=>c.sequence).length,1);f.project.opened.video[0].end=2.5;assert.equal((await f.adapter.apply(f.e)).status,'conflict');});
test('older host reveal opens a full-context preview at the exact requested source time',async()=>{const f=fixture();await f.adapter.apply(f.e);const before=f.clips[0].metadata;f.e.command={kind:'reveal',name:'View explanation',ranges:[{asset_id:'a',start:4,end:5}]};f.e.operation_id='preview-op';f.e.revision=2;const r=await f.adapter.apply(f.e);assert.equal(r.status,'saved');assert.equal(r.readback.navigation.mode,'preview_sequence');assert.equal(f.project.opened.position,4);assert.equal(f.project.opened.video[0].input,0);assert.equal(f.project.opened.video[0].output,8);assert.equal(f.clips[0].metadata,before);});
test('modern host reveal uses the native source monitor without creating a sequence',async()=>{const f=fixture();await f.adapter.apply(f.e);let seconds=0,opened;f.ppro.SourceMonitor={openProjectItem:async item=>{opened=item;return true;},setPosition:async t=>{seconds=t.seconds;return true;},getPosition:async()=>({seconds})};f.e.command={kind:'reveal',ranges:[{asset_id:'a',start:4,end:5}]};const r=await f.adapter.apply(f.e);assert.equal(r.status,'saved');assert.equal(r.readback.navigation.mode,'source');assert.equal(opened,f.clips[0]);assert.equal(f.clips.length,1);});
test('native provenance and people fields keep AI human face and voice meanings distinct',async()=>{const f=fixture();f.e.assets[0].visible_people=[{id:'face',name:'Morgan'}];f.e.assets[0].speakers=[{id:'voice',name:'Casey'}];f.e.assets[0].markers.push({id:'ai',name:'Ice breaking',start:4,end:6,comments:'Blue ice',source:'ai_visual'});const r=await f.adapter.apply(f.e);assert.equal(r.status,'saved');const data=JSON.parse(f.clips[0].metadata);assert.equal(data.FieldLabVisiblePeople,'Morgan');assert.equal(data.FieldLabSpeakers,'Casey');assert.equal(r.readback.assets[0].markers[1].name,'AI: Ice breaking');assert.match(r.readback.assets[0].markers[0].comments,/^Human note/);assert.match(r.readback.assets[0].markers[1].comments,/^AI visual note/);assert.equal(f.e.assets[0].markers[1].name,'Ice breaking');});
test('column setup appends readable Field Lab fields while preserving the existing native layout',async()=>{const f=fixture();let packet='<md.paths version="1.0"><metadata_path><entry_name>Column.Intrinsic.Name</entry_name></metadata_path></md.paths>';f.ppro.Metadata.getProjectPanelMetadata=async()=>packet;f.ppro.Metadata.setProjectPanelMetadata=async value=>{packet=value;return true;};const before=packet;await f.adapter.showColumns();assert.ok(packet.includes(before.slice(0,-11)));assert.match(packet,/<description>Visible people<\/description>/);assert.match(packet,/<description>Speakers<\/description>/);assert.equal((packet.match(/<entry_name>FieldLabTags<\/entry_name>/g)||[]).length,1);await f.adapter.showColumns();assert.equal((packet.match(/<entry_name>FieldLabTags<\/entry_name>/g)||[]).length,1);});
test('long transcript manifests retain fingerprints instead of duplicate word arrays',async()=>{const f=fixture();f.e.assets[0].duration=1200;f.e.assets[0].transcript_json={language:'en-us',segments:[{words:Array.from({length:6000},(_,i)=>({text:'word'+i,start:i*.19,duration:.16,type:'word'}))}],speakers:[]};const r=await f.adapter.apply(f.e);assert.equal(r.status,'saved');const manifest=JSON.parse(JSON.parse(f.clips[0].metadata).FieldLabManifest);assert.equal(manifest.transcript_input_hash.length,64);assert.equal(manifest.transcript_export_hash.length,64);assert.equal(manifest.transcript_input,undefined);assert.equal(manifest.transcript_export,undefined);assert.ok(JSON.stringify(manifest).length<3000);assert.equal((await f.adapter.apply(f.e)).status,'saved');assert.equal(f.transcriptImports.length,1);});
test('bundled SHA256 works in pure UXP browser mode without Node crypto and canonicalizes JSON',()=>{const vm=require('node:vm'),fs=require('node:fs');const context={window:{JS_SHA256_NO_NODE_JS:true},process:{versions:{node:'shim'}},module:{exports:{}},require(){throw Error('Node modules unavailable');}};vm.runInNewContext(fs.readFileSync(require.resolve('../vendor/sha256.js'),'utf8'),context);assert.equal(context.module.exports('abc'),'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');const {fingerprint,transcriptFingerprint}=require('../native-values.js');assert.equal(transcriptFingerprint('{"b":2,"a":1}'),fingerprint({a:1,b:2}));});

test('explicit audit reads every sequence and master source offsets without saving or editing',async()=>{const f=fixture();await f.adapter.apply(f.e);f.e.command={kind:'selects',ranges:[{asset_id:'a',start:1,end:4}],name:'Audit example'};f.e.operation_id='audit-seq';f.e.revision=2;await f.adapter.apply(f.e);const before=f.clips[0].metadata,saves=f.project.saved;const report=await f.adapter.audit();assert.equal(report.sequences.length,1);assert.equal(report.sequences[0].layout.length,2);assert.equal(report.sources.length,1);assert.deepEqual(report.sources[0].master_in_out,{video:{in:0,out:8},audio:{in:0,out:8}});assert.equal(f.clips[0].metadata,before);assert.equal(f.project.saved,saves);});
test('runtime source build stamps match every loaded module and entry script syntax is valid',()=>{const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),vm=require('node:vm');for(const name of ['main','native','commands']){const source=fs.readFileSync(path.join(__dirname,'..',name+'.js'),'utf8');const stamp=source.match(/^const BUILD_ID=['"]([^'"]+)['"];$/m)?.[1];const unhashed=source.replace(/^const BUILD_ID=.*?;\n/m,'');assert.equal(stamp,name+'-'+crypto.createHash('sha256').update(unhashed).digest('hex').slice(0,12));new vm.Script(source,{filename:name+'.js'});}});
test('missing empty malformed or unreadable native transcripts cannot become a false Saved on refresh',async()=>{for(const failure of ['missing','empty','malformed','throw']){const f=fixture();await f.adapter.apply(f.e);const metadata=f.clips[0].metadata,saves=f.project.saved;f.ppro.Transcript.exportToJSON=async()=>{if(failure==='throw')throw Error('Cannot read native transcript');return failure==='missing'?null:failure==='empty'?'{"segments":[]}':'invalid json';};const r=await f.adapter.apply(f.e);assert.equal(r.status,'conflict',failure);assert.ok(r.readback.conflicts.some(c=>c.field==='transcript'));assert.equal(f.project.saved,saves);assert.equal(f.clips[0].metadata,metadata);assert.equal(f.transcriptImports.length,1);}});
test('a silently ineffective transcript import remains unverified on its next attempt',async()=>{const f=fixture();f.ppro.Transcript.createImportTextSegmentsAction=(data,clip)=>()=>{const wrong=JSON.parse(data);wrong.segments[0].words[0].text='Wrong';clip.transcript=JSON.stringify(wrong);};await assert.rejects(f.adapter.apply(f.e),/transcript readback failed/);const saved=f.project.saved;const r=await f.adapter.apply(f.e);assert.equal(r.status,'conflict');assert.equal(f.project.saved,saved);assert.equal(JSON.parse(JSON.parse(f.clips[0].metadata).FieldLabManifest).transcript_pending,true);});
test('audit distinguishes current Source Monitor identity and transcript from owned source summaries',async()=>{const f=fixture();await f.adapter.apply(f.e);f.ppro.SourceMonitor.getProjectItem=async()=>f.clips[0];const r=await f.adapter.audit();assert.equal(r.source_monitor.path,f.e.assets[0].path);assert.equal(r.source_monitor.asset_id,'a');assert.equal(r.source_monitor.transcript_summary.word_count,1);assert.equal(r.sources[0].transcript_summary.verified,true);assert.equal(JSON.parse(r.source_monitor.transcript_export).segments[0].words[0].text,'Hello');});

test('whole-project receipts remain compact for twenty-eight hour-scale transcripts',async()=>{const f=fixture();const first=f.e.assets[0];const transcript={language:'en-us',segments:[{start:0,duration:3600,speaker:'person',words:Array.from({length:10000},(_,i)=>({text:'word'+i,start:i*.19,duration:.16,type:'word'}))}],speakers:[{id:'person',name:'Interviewee'}]};f.e.projection_version=3;f.e.assets=Array.from({length:28},(_,i)=>({...first,asset_id:'asset-'+i,path:'/test/interview-'+i+'.mp4',name:'Interview '+i,duration:3600,transcript_json:transcript}));const r=await f.adapter.apply(f.e);assert.equal(r.status,'saved');assert.equal(r.readback.assets.length,28);for(const a of r.readback.assets){assert.equal(a.transcript_export,undefined);assert.equal(a.transcript_verified,true);assert.equal(a.transcript_summary.word_count,10000);assert.equal(a.transcript_export_hash.length,64);assert.equal(a.transcript_input_hash.length,64);}assert.ok(Buffer.byteLength(JSON.stringify(r))<100000,'receipt is independent of complete transcript word arrays');assert.equal((await f.adapter.apply(f.e)).status,'saved');assert.equal(f.transcriptImports.length,28);});

test('native transcript verification checks speaker labels but permits host UUID rewriting',()=>{const {transcriptMatches}=require('../native.js'),f=fixture(),expected=f.e.assets[0].transcript_json,actual=JSON.parse(JSON.stringify(expected));actual.speakers[0].id='host-uuid';actual.segments[0].speaker='host-uuid';assert.equal(transcriptMatches(actual,expected),true);actual.speakers[0].name='Wrong person';assert.equal(transcriptMatches(actual,expected),false);actual.segments[0].speaker='unknown-id';assert.equal(transcriptMatches(actual,expected),false);});

test('fresh packaged plugin recovers owned media plus generated previews and selects without localStorage',async()=>{const f=fixture();await f.adapter.apply(f.e);for(const kind of ['reveal','selects']){const command={...f.e,revision:2,operation_id:kind+'-op',command:{kind,ranges:[{asset_id:'a',start:1,end:3}]}};assert.equal((await f.adapter.apply(command)).status,'saved');}const count=f.clips.length,imports=f.transcriptImports.length;const fresh=nativeAdapter(f.ppro,{XMPMeta});assert.equal((await fresh.apply(f.e)).status,'saved');assert.equal(f.clips.length,count);assert.equal(f.transcriptImports.length,imports);});

test('ownership recovery refuses unowned or malformed generated sequences',async()=>{for(const failure of ['unowned','corrupt']){const f=fixture();await f.adapter.apply(f.e);const command={...f.e,revision:2,operation_id:'selects-op',command:{kind:'selects',ranges:[{asset_id:'a',start:1,end:3}]}};await f.adapter.apply(command);const sequence=f.clips.find(c=>c.sequence),meta=JSON.parse(sequence.metadata);if(failure==='unowned')delete meta.FieldLabProjectId;else meta.FieldLabManifest='{}';sequence.metadata=JSON.stringify(meta);const before=f.project.saved;await assert.rejects(nativeAdapter(f.ppro,{XMPMeta}).apply(f.e),/unclaimed/);assert.equal(f.project.saved,before);}});

test('relink checks unmanaged and proxy use, survives replay, and syncs metadata to both masters',async()=>{
 const f=fixture(), original=f.e.assets[0];
 const copy={...original,asset_id:'b',path:'/test/other/b.mp4',name:'b.mp4'};
 await f.adapter.apply({...f.e,assets:[original,copy]});
 const [a,b]=f.clips;
 for(const clip of [a,b])Object.assign(clip,{hasProxy:async()=>false,isOffline:async()=>false,
  canChangeMediaPath:async()=>true,changeMediaFilePath:async function(path){this.path=path;return true;}});
 const request={...f.e,projection_version:4,project_root:'/test',relink:true,
  assets:[{asset_id:'b',old_path:copy.path,path:original.path,keeper_id:'a',sha256:'a'.repeat(64),imported:true}]};
 a.hasProxy=async()=>true;a.getProxyPath=async()=>copy.path;
 await assert.rejects(f.adapter.apply(request),/proxy/);
 a.hasProxy=async()=>false;
 const packet=b.metadata;b.metadata='';
 await assert.rejects(f.adapter.apply(request),/Another clip/);
 assert.equal(b.path,copy.path);
 b.metadata=packet;
 for(let i=0;i<2;i++){
  const result=await f.adapter.apply(request);
  assert.equal(result.status,'saved');
  assert.deepEqual(result.readback.aliases,[{asset_id:'b',path:original.path}]);
 }
 original.native_aliases=[{asset_id:'b',relative_path:'b.mp4'}];
 original.notes=[{id:'new',text:'Later update',source:'operator'}];
 const next=await f.adapter.apply(f.e);
 assert.equal(next.status,'saved');
 assert.equal(next.readback.assets.length,1);
 for(const clip of f.clips)assert.match(clip.metadata,/Later update/);
});
test('accepts a full library above the old 2000 item boundary',()=>{
 const {e}=fixture();
 e.assets=Array.from({length:10000},(_,i)=>({...e.assets[0],asset_id:String(i)}));
 assert.equal(validate(e),e);
});

function syncFixture({channels=10,tracks=channels,tone=[0],listen=[1]}={}) {
 const f=fixture();
 const {project,ppro,e}=f;
 const original=project.createSequenceFromMedia;
 project.createSequenceFromMedia=async(...args)=>{
  const sequence=await original(...args);
  const Item=sequence.audio[0].constructor;
  Item.prototype.createSetDisabledAction=function(value){return ()=>{this.disabled=value;};};
  Item.prototype.isDisabled=async function(){return !!this.disabled;};
  const track=items=>({getTrackItems:()=>items,async isMuted(){return !!this.muted;}});
  const camera=sequence.audio[0].clip;
  sequence.tracks=Array.from({length:tracks},()=>track([new Item(camera,0)]));
  sequence.getAudioTrackCount=async()=>sequence.tracks.length;
  sequence.getAudioTrack=async i=>sequence.tracks[i];
  sequence.overwrite=(source,time,index)=>{
   const item=new Item(source,time.seconds);
   item.output=30;
   item.end=item.start+item.output;
   sequence.tracks[index]=track([item]);
  };
  return sequence;
 };
 ppro.SequenceEditor={getEditor:sequence=>({
  createOverwriteItemAction:(source,time,videoIndex,audioIndex)=>()=>sequence.overwrite(source,time,audioIndex)
 })};
 e.projection_version=3;
 e.assets[0].kind='video';
 const mics=[];
 for(let i=1;i<=4;i++){
  const asset_id='TX0'+i,name=asset_id+'.wav';
  e.assets.push({asset_id,name,path:'/test/mics/'+name,kind:'audio',duration:30,tags:[],notes:[],markers:[]});
  // Three continuous mics, one transmitter started after the camera.
  mics.push({asset_id,start:i===4?2.5:0,end:8,offset_seconds:i===4?2.5:-12.16});
 }
 e.synced_takes=[{id:'b'.repeat(20),camera_id:'a',channels,tone,listen,mics}];
 return f;
}

test('synced take disables LTC, keeps discrete shotgun audio and lines up four independent transmitters',async()=>{
 const {adapter,e,project,ppro}=syncFixture();
 const result=await adapter.apply(e);
 assert.equal(result.status,'saved');
 const [sequence]=await project.getSequences();
 const item=index=>sequence.tracks[index].getTrackItems()[0];
 assert.equal(await item(0).isDisabled(),true);
 assert.equal(await item(1).isDisabled(),false);
 assert.equal(item(1).clip.path,e.assets[0].path);
 const [take]=result.readback.synced_takes;
 assert.equal(take.id,e.synced_takes[0].id);
 assert.equal(take.camera_muted,true);
 assert.equal(take.name,sequence.name);
 assert.equal(take.mics.length,4);
 assert.equal(new Set(take.mics.map(m=>m.track)).size,4);
 for(const [index,mic] of take.mics.entries()){
  const instance=item(mic.track-1);
  assert.equal(instance.clip.path,e.assets[index+1].path);
  assert.equal(await instance.isDisabled(),false);
  assert.equal(mic.asset_id,'TX0'+(index+1));
  assert.equal(instance.start,index===3?2.5:0);
  assert.ok(Math.abs(instance.end-8)<1e-6);
  assert.equal(instance.input,index===3?0:12.16);
  assert.equal(instance.output,index===3?5.5:20.16);
 }
 const fresh=nativeAdapter(ppro,{XMPMeta});
 const replay=await fresh.apply({...e,revision:2,operation_id:'metadata-update'});
 assert.equal(replay.status,'saved');
 assert.deepEqual(replay.readback.synced_takes,result.readback.synced_takes);
 assert.equal((await project.getSequences()).length,1);
});

test('a packed stereo camera keeps both channels enabled alongside all four mics',async()=>{
 const {adapter,e,project}=syncFixture({channels:2,tracks:1,tone:[1],listen:[0]});
 const result=await adapter.apply(e);
 assert.equal(result.status,'saved');
 const [sequence]=await project.getSequences();
 const [take]=result.readback.synced_takes;
 assert.equal(take.camera_muted,false);
 assert.equal(take.camera_mode,'combined');
 assert.deepEqual(take.mics.map(m=>m.track),[2,3,4,5]);
 assert.equal(await sequence.tracks[0].getTrackItems()[0].isDisabled(),false);
 assert.equal((await adapter.apply(e)).status,'saved');
});

test('native host ignoring a timecode mute prevents synced-take acknowledgement',async()=>{
 const {adapter,e,project}=syncFixture();
 const create=project.createSequenceFromMedia;
 project.createSequenceFromMedia=async(...args)=>{
  const sequence=await create(...args);
  sequence.tracks[0].getTrackItems()[0].createSetDisabledAction=()=>()=>{};
  return sequence;
 };
 await assert.rejects(adapter.apply(e),/Synced Takes|timecode/i);
 assert.equal(project.saved,0);
});

test('replay preserves a manually moved mic and refuses to confirm its old timing',async()=>{
 const {adapter,e,project}=syncFixture();
 const first=await adapter.apply(e);
 const [sequence]=await project.getSequences();
 const tx=first.readback.synced_takes[0].mics[0];
 const item=sequence.tracks[tx.track-1].getTrackItems()[0];
 item.start+=.5;
 const saves=project.saved;
 await assert.rejects(adapter.apply(e),/Synced Takes|edits/i);
 assert.equal(item.start,.5);
 assert.equal(project.saved,saves);
 assert.equal((await project.getSequences()).length,1);
});
