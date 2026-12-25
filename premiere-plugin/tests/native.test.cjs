const {test}=require('node:test');const assert=require('node:assert/strict');const {nativeAdapter,validate,token}=require('../native.js');
class XMPMeta{constructor(packet){this.data=packet?JSON.parse(packet):{};}getProperty(ns,key){return key in this.data?{value:this.data[key]}:null;}setProperty(ns,key,value){this.data[key]=value;}serialize(){return JSON.stringify(this.data);}}
function fixture(){let current,locked=false;const all=[],transcriptImports=[];class Folder{constructor(name){this.name=name;this.items=[];this.metadata='';all.push(this);}async getItems(){return this.query?all.filter(i=>i instanceof Clip&&Object.values(JSON.parse(i.metadata||'{}')).some(v=>String(v).includes(this.query))):this.items;}createBinAction(name){assert.ok(locked,'Requires locked access');return ()=>this.items.push(new Folder(name));}createSmartBinAction(name,query){assert.ok(locked,'Requires locked access');return ()=>{const f=new Folder(name);f.query=query;this.items.push(f);};}createMoveItemAction(i,target){assert.ok(locked,'Requires locked access');return ()=>{for(const f of all)if(f instanceof Folder&&f.items.includes(i))f.items.splice(f.items.indexOf(i),1);target.items.push(i);};}createRemoveItemAction(i){return ()=>this.items.splice(this.items.indexOf(i),1);}}
 class Clip{constructor(path){this.path=path;this.name=path.split('/').at(-1);this.metadata='';this.markers=[];this.transcript='';all.push(this);}async getMediaFilePath(){return this.path;}async isSequence(){return !!this.sequence;}async getSequence(){return this.sequence;}async getInPoint(){return {seconds:0};}async getOutPoint(){return {seconds:8};}}
 class Marker{constructor(name,start,duration,comments){Object.assign(this,{name,start,duration,comments});}getComments(){return this.comments;}getName(){return this.name;}getStart(){return {seconds:this.start};}getDuration(){return {seconds:this.duration};}}
 const root=new Folder('Root');const project={path:'/test/demo.prproj',guid:'01234567-1234-1234-1234-123456789abc',saved:0,saveOK:true,getRootItem:async()=>root,lockedAccess(fn){locked=true;try{fn();}finally{locked=false;}},executeTransaction(fn){const actions=[];fn({addAction(a){actions.push(a);}});actions.forEach(a=>a());return true;},async importFiles(paths,_,target){paths.forEach(path=>target.items.push(new Clip(path)));return true;},async save(){this.saved++;return this.saveOK;}};current=project;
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
  Item.prototype.getSpeed=async function(){return this.speed??1;};
  Item.prototype.isSpeedReversed=async function(){return !!this.reverse;};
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
   if(sequence.tracks[index]){
    const items=sequence.tracks[index].getTrackItems();
    assert.ok(items.every(old=>old.end<=item.start||old.start>=item.end),'overwrite would hit an existing edit');
    items.push(item);
   }else sequence.tracks[index]=track([item]);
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
 const {status,readback}=await adapter.apply(e);
 assert.equal(status,'saved');
 assert.deepEqual(readback.synced_takes,[]);
 assert.equal(readback.deferred_takes[0].id,e.synced_takes[0].id);
 assert.equal(project.saved,1);
});

test('replay preserves a manually moved mic and refuses to confirm its old timing',async()=>{
 const {adapter,e,project}=syncFixture();
 const first=await adapter.apply(e);
 const [sequence]=await project.getSequences();
 const tx=first.readback.synced_takes[0].mics[0];
 const item=sequence.tracks[tx.track-1].getTrackItems()[0];
 item.start+=.5;
 const saves=project.saved;
 assert.equal((await adapter.apply(e)).readback.deferred_takes[0].reason,'review');
 assert.equal(item.start,.5);
 assert.equal(project.saved,saves+1);
 assert.equal((await project.getSequences()).length,1);
});

test('all ten native camera items survive sync including initially silent channels',async()=>{
 const {adapter,e,project}=syncFixture();
 const {readback:{synced_takes:[take]}}=await adapter.apply(e);
 const [sequence]=await project.getSequences();
 assert.equal(take.camera_tracks,10);
 assert.deepEqual(take.disabled_tracks,[1]);
 assert.deepEqual(take.mics.map(m=>m.track),[11,12,13,14]);
 assert.deepEqual(take.mics.map(m=>m.source_end),[20.16,20.16,20.16,5.5]);
 for(let i=0;i<10;i++){
  const [item]=sequence.tracks[i].getTrackItems();
  assert.equal(item.clip.path,e.assets[0].path);
  assert.equal(await item.isDisabled(),i===0);
 }
});

test('incomplete channel mapping leaves every camera item enabled',async()=>{
 for(const settings of [{tracks:5},{tracks:1,channels:null,tone:[],listen:[]}]){
  const {adapter,e,project}=syncFixture(settings);
  const {readback:{synced_takes:[take]}}=await adapter.apply(e);
  assert.equal(take.camera_muted,false);
  assert.deepEqual(take.disabled_tracks,[]);
  const [sequence]=await project.getSequences();
  for(let i=0;i<settings.tracks;i++)assert.equal(await sequence.tracks[i].getTrackItems()[0].isDisabled(),false);
 }
});

test('restarting after interrupted mic placement, trim or alignment reuses the unfinished timeline',async()=>{
 for(const phase of ['place microphone','trim microphone to take','align microphone']){
  const {adapter,e,project,ppro}=syncFixture();
  const transact=project.executeTransaction;
  let count=0;
  project.executeTransaction=function(fn,label){
   const success=transact(fn,label);
   if(label.endsWith(phase)&&++count===2)throw Error('simulated interruption');
   return success;
  };
  const interrupted=await adapter.apply(e);
  assert.deepEqual(interrupted.readback.deferred_takes,[{id:e.synced_takes[0].id,reason:'assembly'}]);
  assert.equal(project.saved,1);
  project.executeTransaction=transact;
  const [before]=await project.getSequences();
  const replay=await nativeAdapter(ppro,{XMPMeta}).apply(e);
  assert.equal(replay.status,'saved');
  assert.equal(replay.readback.synced_takes[0].mics.length,4);
  const after=await project.getSequences();
  assert.equal(after.length,1);
  assert.equal(after[0],before);
 }
});

test('replay verifies each existing camera and mic even if tracks were removed or muted',async()=>{
 for(const change of [
  s=>s.tracks[0].getTrackItems().pop(),
  s=>s.tracks[1].muted=true,
  s=>s.tracks[9].getTrackItems()[0].start=.5,
  s=>s.tracks[10].muted=true,
  s=>s.tracks[13].getTrackItems()[0].output-=.5,
  s=>s.tracks.pop()
 ]){
  const {adapter,e,project}=syncFixture();
  await adapter.apply(e);
  const [sequence]=await project.getSequences();
  change(sequence);
  const saves=project.saved;
  assert.equal((await adapter.apply(e)).readback.deferred_takes[0].reason,'review');
  assert.equal(project.saved,saves+1);
 }
});

test('explicit re-request after an editor deletes the generated sequence creates a new take',async()=>{
 const {adapter,e,project,all}=syncFixture();
 await adapter.apply(e);
 const [sequence]=await project.getSequences();
 const bin=all.find(i=>i.name==='Synced Takes');
 bin.items.splice(bin.items.indexOf(await sequence.getProjectItem()),1);
 // Moving a take out of the bin keeps it in the project and must not recreate it.
 const moved=await adapter.apply({...e,operation_id:'moved'});
 assert.equal(moved.readback.synced_takes.length,1);
 assert.equal(bin.items.length,0);
 all.splice(all.indexOf(await sequence.getProjectItem()),1);
 const next=await adapter.apply({...e,operation_id:'rebuild'});
 assert.equal(next.status,'saved');
 assert.equal(bin.items.length,1);
 assert.notEqual(await bin.items[0].getSequence(),sequence);
});

test('one interrupted take leaves the next camera free to finish',async()=>{
 const {adapter,e,project}=syncFixture();
 e.assets.push({...e.assets[0],asset_id:'second',name:'b.mp4',path:'/test/media/b.mp4',transcript_json:null,markers:[],tags:[]});
 e.synced_takes.push({...e.synced_takes[0],camera_id:'second',id:'a'.repeat(20)});
 const create=project.createSequenceFromMedia;
 project.createSequenceFromMedia=async(name,...args)=>{
  if(name.startsWith('a · '))throw Error('First camera unavailable');
  return create(name,...args);
 };
 const {status,readback}=await adapter.apply(e);
 assert.equal(status,'saved');
 assert.deepEqual(readback.deferred_takes,[{id:e.synced_takes[0].id,reason:'assembly'}]);
 assert.deepEqual(readback.synced_takes.map(t=>t.id),[e.synced_takes[1].id]);
 assert.equal(readback.assets.length,6);
});

async function lateMicFixture(){
 const f=syncFixture();
 f.early={...f.e,synced_takes:[{...f.e.synced_takes[0],id:'a'.repeat(20),mics:f.e.synced_takes[0].mics.slice(0,3)}]};
 const early=await f.adapter.apply(f.early);
 assert.equal(early.readback.synced_takes.length,1);
 [f.sequence]=await f.project.getSequences();
 return f;
}

test('late mic follows reordered camera cuts and gaps on a new track without changing prior tracks',async()=>{
 const {adapter,e,project,sequence}=await lateMicFixture();
 const first=sequence.video[0],second=new first.constructor(first.clip,4);
 Object.assign(first,{start:0,end:2,input:5,output:7});
 Object.assign(second,{start:4,end:7,input:1,output:4});
 sequence.video.push(second);
 const original=sequence.tracks.slice();
 original[11].muted=true;
 sequence.name='Editor assembly';
 const {readback}=await adapter.apply(e);
 const [take]=readback.synced_takes;
 assert.equal(take.extended,true);
 assert.equal(take.name,'Editor assembly');
 assert.deepEqual(take.added,['TX04']);
 assert.deepEqual(take.mics.map(m=>[m.track,m.start,m.end,m.source_start,m.source_end]),
  [[14,0,2,2.5,4.5],[14,5.5,7,0,1.5]]);
 assert.equal((await project.getSequences()).length,1);
 assert.equal(sequence.tracks[11].muted,true);
 original.forEach((old,i)=>assert.equal(sequence.tracks[i],old));
 const replay=await adapter.apply(e);
 assert.deepEqual(replay.readback.synced_takes,[take]);
 assert.equal(sequence.tracks.length,14);
});

test('retimed camera edits stay intact and get a separate full take',async()=>{
 const {adapter,e,project,sequence}=await lateMicFixture();
 sequence.video[0].speed=2;
 const result=await adapter.apply(e);
 assert.equal(result.readback.synced_takes[0].extended,undefined);
 assert.equal((await project.getSequences()).length,2);
 assert.equal(sequence.tracks.length,13);
 assert.equal(sequence.video[0].speed,2);
});

test('unverified channel order on a pre-existing master stays enabled',async()=>{
 const {adapter,e,project}=syncFixture();
 const {synced_takes,...plain}=e;
 await adapter.apply(plain);
 const [take]=(await adapter.apply(e)).readback.synced_takes;
 assert.equal(take.camera_muted,false);
 assert.equal(take.camera_mode,'combined');
 const [sequence]=await project.getSequences();
 assert.equal(await sequence.tracks[0].getTrackItems()[0].isDisabled(),false);
});

test('replay detects a five millisecond microphone source shift',async()=>{
 const {adapter,e,sequence}=await lateMicFixture();
 await adapter.apply(e);
 sequence.tracks[13].getTrackItems()[0].input+=.005;
 assert.equal((await adapter.apply(e)).readback.deferred_takes[0].reason,'review');
});

test('user-enabled camera LTC stays as edited and triggers a separate take for late mics',async()=>{
 const {adapter,e,project,sequence}=await lateMicFixture();
 const item=sequence.tracks[0].getTrackItems()[0];
 item.disabled=false;
 const [take]=(await adapter.apply(e)).readback.synced_takes;
 assert.equal(take.extended,undefined);
 assert.equal((await project.getSequences()).length,2);
 assert.equal(item.disabled,false);
 assert.equal(sequence.tracks.length,13);
});

test('an interrupted take extension resumes the same new track',async()=>{
 const {adapter,e,project,sequence,ppro}=await lateMicFixture();
 const transact=project.executeTransaction;
 project.executeTransaction=function(fn,label){
  const success=transact(fn,label);
  if(label.endsWith('place microphone'))throw Error('simulated interruption');
  return success;
 };
 const first=await adapter.apply(e);
 assert.equal(first.readback.deferred_takes[0].reason,'assembly');
 project.executeTransaction=transact;
 const retry=await nativeAdapter(ppro,{XMPMeta}).apply(e);
 assert.equal(retry.readback.synced_takes[0].extended,true);
 assert.equal(sequence.tracks.length,14);
 assert.equal((await project.getSequences()).length,1);
});

test('split rolls share only disjoint regions on the same recorder and folder',async()=>{
 const {adapter,e,project}=syncFixture();
 for(const [i,asset] of e.assets.slice(1).entries()){
  const name='TX01_MIC001_20261020_20013'+i+'_orig.wav';
  asset.name=name;
  asset.path=(i===2?'/test/other/':'/test/mics/')+name;
 }
 const mics=e.synced_takes[0].mics;
 Object.assign(mics[0],{start:0,end:3,offset_seconds:-2});
 Object.assign(mics[1],{start:3,end:5,offset_seconds:3});
 Object.assign(mics[2],{start:5,end:8,offset_seconds:5});
 Object.assign(mics[3],{start:2,end:7,offset_seconds:2});
 const [take]=(await adapter.apply(e)).readback.synced_takes;
 assert.deepEqual(take.mics.map(m=>m.track),[11,11,12,13]);
 const [sequence]=await project.getSequences();
 assert.deepEqual(sequence.tracks[10].getTrackItems().map(i=>[i.start,i.end]),[[0,3],[3,5]]);
 assert.deepEqual((await adapter.apply(e)).readback.synced_takes,[take]);
});

test('a revised waveform offset creates a corrected take and preserves the edited original, even with a late card',async()=>{
 for(const late of [false,true]){
  const {adapter,e,project}=syncFixture();
  const first={...e,synced_takes:[{...e.synced_takes[0],id:'a'.repeat(20),
    mics:e.synced_takes[0].mics.slice(0,late?3:4)}]};
  await adapter.apply(first);
  const [original]=await project.getSequences();
  original.name='Editor mix';
  original.tracks[11].muted=true;
  const oldItem=original.tracks[10].getTrackItems()[0];
  oldItem.start+=.2;
  e.synced_takes[0].mics[0].offset_seconds=-12.081;
  const updated=await adapter.apply({...e,operation_id:'waveform',revision:2});
  const [take]=updated.readback.synced_takes;
  assert.equal(take.id,e.synced_takes[0].id);
  assert.equal(take.extended,undefined);
  assert.equal(take.mics[0].source_start,12.081);
  assert.equal((await project.getSequences()).length,2);
  assert.equal(original.name,'Editor mix');
  assert.equal(original.tracks[11].muted,true);
  assert.equal(original.tracks.length,late?13:14);
  assert.equal(oldItem.input,12.16);
  assert.equal(oldItem.start,.2);
  assert.deepEqual((await adapter.apply(e)).readback.synced_takes,[take]);
  assert.equal((await project.getSequences()).length,2);
 }
});

test('Premiere can floor the raw WAV to a frame before trimming, while final offsets stay sample-close',async()=>{
 for(const floor of [.040,.060]){
  const {adapter,e,project}=syncFixture();
  const create=project.createSequenceFromMedia;
  project.createSequenceFromMedia=async(...args)=>{
   const seq=await create(...args),overwrite=seq.overwrite;
   seq.overwrite=(source,time,index)=>{
    overwrite(source,time,index);
    const raw=seq.tracks[index].getTrackItems()[0];
    raw.end-=floor;
    raw.output-=floor;
   };
   return seq;
  };
  const {readback}=await adapter.apply(e);
  if(floor>.045){
   assert.equal(readback.deferred_takes.length,1);
   assert.equal(readback.synced_takes.length,0);
   continue;
  }
  const [take]=readback.synced_takes;
  assert.deepEqual(take.mics.map(m=>m.source_start),[12.16,12.16,12.16,0]);
  assert.deepEqual(take.mics.map(m=>m.source_end),[20.16,20.16,20.16,5.5]);
  const [sequence]=await project.getSequences();
  sequence.tracks[10].getTrackItems()[0].input+=.003;
  assert.equal((await adapter.apply(e)).readback.deferred_takes[0].reason,'review');
 }
});

function shoot(count){
 const f=fixture(),asset=f.e.assets[0];
 f.e.assets=Array.from({length:count},(_,i)=>({
  ...asset,asset_id:'a_'+i,name:i+'.mp4',path:'/test/card/'+i+'.mp4',
  relative_path:'card/'+i+'.mp4',tags:[],transcript_json:null
 }));
 return f;
}

test('959 clips in one bin use bounded batches, linear native reads and no unchanged XMP writes',async()=>{
 const f=shoot(959),imports=[],stages=[];
 const importer=f.project.importFiles;
 f.project.importFiles=async(paths,...rest)=>{
  imports.push(paths.length);
  return importer(paths,...rest);
 };
 const result=await f.adapter.apply(f.e,async stage=>stages.push(stage));
 assert.equal(result.status,'saved');
 assert.equal(result.readback.assets.length,959);
 assert.ok(imports.length>1&&Math.max(...imports)<=24);
 assert.deepEqual([...new Set(stages)],['identity','inventory','imports','metadata','tags','save']);
 let reads=0,writes=0;
 for(const clip of f.clips)clip.getMediaFilePath=async()=>{reads++;return clip.path;};
 const transaction=f.project.executeTransaction;
 f.project.executeTransaction=(...args)=>{writes++;return transaction(...args);};
 const replay=await f.adapter.apply({...f.e,revision:2,operation_id:'replay'});
 assert.equal(replay.status,'saved');
 assert.equal(f.clips.length,959);
 assert.ok(reads<=4*959,'media path lookups '+reads);
 assert.equal(writes,0);
 f.e.assets[75].notes=[{start:null,text:'Change'}];
 assert.equal((await f.adapter.apply({...f.e,revision:3,operation_id:'changed'})).status,'saved');
 assert.equal(writes,1);
});
test('partial import retry adopts each preexisting source once',async()=>{
 const f=shoot(80),importer=f.project.importFiles;
 let calls=0;
 f.project.importFiles=async(paths,...rest)=>{
  if(++calls===2){
   await importer(paths.slice(0,7),...rest);
   return false;
  }
  return importer(paths,...rest);
 };
 await assert.rejects(f.adapter.apply(f.e),/Import interrupted/);
 assert.equal(f.clips.length,31);
 assert.equal((await f.adapter.apply(f.e)).status,'saved');
 assert.equal(f.clips.length,80);
 assert.equal(new Set(f.clips.map(c=>c.path)).size,80);
});
test('edits between inventory and write are preserved',async()=>{
 const f=shoot(56);
 await f.adapter.apply(f.e);
 let changed=false;
 const result=await f.adapter.apply({...f.e,revision:2,operation_id:'next'},async(stage,completed)=>{
  if(stage==='metadata'&&completed===24){
   f.clips[37].markers[0].name='Editor notes';
   changed=true;
  }
 });
 assert.equal(changed,true);
 assert.equal(result.status,'conflict');
 assert.equal(f.clips[37].markers[0].name,'Editor notes');
});
test('switching projects interrupts before the next import batch',async()=>{
 const f=shoot(65);
 await assert.rejects(f.adapter.apply(f.e,async(stage,count)=>{
  if(stage==='imports'&&count===24)f.setCurrent(null);
 }),/paired project/);
 assert.equal(f.clips.length,24);
 assert.equal(f.project.saved,0);
});

// The saved snapshot can be compacted before it reaches Premiere. Recreate
// a new process with no local ownership claims and only the shipped fields.
const recoveredGuid='bb309a07-a012-4f32-a00f-edaa46731da1';
async function reopen(count){
 const f=shoot(count), saved=await f.adapter.apply({...f.e,revision:2});
 f.e={...f.e,revision:3,operation_id:'queued-before-upgrade',
  base_readback:{native_project_guid:saved.readback.native_project_guid,
   assets:saved.readback.assets.map(({asset_id,path})=>({asset_id,path}))}};
 f.project.guid=recoveredGuid;
 f.adapter=nativeAdapter(f.ppro,{XMPMeta});
 return f;
}
test('789 recovered sources confirm a queued snapshot without duplicating previous imports',async()=>{
 const f=await reopen(789),stages=[];
 const extra={...f.e.assets[0],asset_id:'new',path:'/test/card/next.mp4',relative_path:'card/next.mp4',name:'next.mp4'};
 f.e.assets.push(extra);
 const result=await f.adapter.apply(f.e,(name,_n,_total,evidence)=>{if(name==='identity')stages.push(evidence);});
 assert.deepEqual(stages,[result.identity]);
 assert.equal(result.status,'saved');
 assert.equal(result.identity.decision,'continuity');
 assert.equal(result.identity.matched,789);
 assert.equal(result.identity.total,789);
 assert.equal(result.readback.native_project_guid,recoveredGuid);
 assert.equal(f.clips.length,790);
 assert.equal(f.project.saved,2);
 const next=await f.adapter.checkIdentity({...f.e,base_readback:result.readback});
 assert.equal(next.decision,'match');
});
test('no writes while GUID is missing, malformed, empty or unavailable',async()=>{
 const f=await reopen(2);
 f.ppro.Metadata.addPropertyToProjectMetadataSchema=()=>assert.fail('wrote schema before identification');
 for(const guid of [null,undefined,'',{},'00000000-0000-0000-0000-000000000000',{toString(){throw Error('busy')}}]){
  f.project.guid=guid;
  await assert.rejects(f.adapter.apply(f.e),e=>e.code==='PROJECT_WAIT'&&e.identity.path_matches);
 }
 assert.equal(f.project.saved,1);
});
test('GUID formatting is equivalent for a snapshot; relinking still requires the exact ID',async()=>{
 const f=await reopen(2);
 f.project.guid='{'+f.e.base_readback.native_project_guid.toUpperCase()+'}';
 assert.equal((await f.adapter.checkIdentity(f.e)).decision,'format');
 await assert.rejects(f.adapter.apply({...f.e,relink:true,projection_version:4}),
  e=>e.code==='PROJECT_CONFIRM'&&!e.identity.confirmable);
 assert.equal(f.project.saved,1);
});
test('wrong ownership, foreign sources, duplicated IDs, duplicate bins and empty replacements receive no writes',async()=>{
 for(const fault of ['owner','path','id','bins','empty']){
  const f=await reopen(3),root=await f.project.getRootItem(),clip=f.clips[0];
  const values=JSON.parse(clip.metadata);
  if(fault==='owner')values.FieldLabProjectId='foreign';
  if(fault==='path')clip.path='/other.mp4';
  if(fault==='id')values.FieldLabAssetId='a_1';
  if(fault==='bins')root.items.push(root.items[0]);
  if(fault==='empty')root.items=[];
  clip.metadata=JSON.stringify(values);
  f.ppro.Metadata.addPropertyToProjectMetadataSchema=()=>assert.fail('wrote schema on wrong project');
  await assert.rejects(f.adapter.apply(f.e),error=>error.code==='PROJECT_CONFIRM'&&!error.identity.confirmable);
  assert.equal(f.project.saved,1);
 }
});
test('a small ambiguous project needs explicit, single-use, scoped confirmation with a fresh scan',async()=>{
 const f=await reopen(1);
 let ticket;
 await assert.rejects(f.adapter.checkIdentity(f.e),e=>{
  ticket=e.identity;
  return e.code==='PROJECT_CONFIRM'&&ticket.confirmable&&ticket.matched===1;
 });
 assert.equal(f.project.saved,1);
 for(const altered of [{operation_id:'other'},{revision:99},{desired_hash:'other'},{project_id:'other'}]){
  await assert.rejects(f.adapter.apply({...f.e,...altered},undefined,f.project,ticket),{code:'PROJECT_CONFIRM'});
 }
 await assert.rejects(f.adapter.apply(f.e,undefined,f.project,{...ticket}),{code:'PROJECT_CONFIRM'});
 f.project.guid='5dfad2a7-a012-4f32-a00f-edaa46731da1';
 await assert.rejects(f.adapter.apply(f.e,undefined,f.project,ticket),{code:'PROJECT_CONFIRM'});
 f.project.guid=recoveredGuid;
 assert.equal(f.project.saved,1);
 const result=await f.adapter.apply(f.e,undefined,f.project,ticket);
 assert.equal(result.identity.decision,'confirmed');
 assert.equal(result.status,'saved');
 await assert.rejects(f.adapter.apply(f.e,undefined,f.project,ticket),{code:'PROJECT_CONFIRM'});
 assert.equal(f.project.saved,2);
});
test('changing the same project object while checking interrupts before a transaction',async()=>{
 const f=await reopen(2);
 f.ppro.Metadata.addPropertyToProjectMetadataSchema=()=>assert.fail('wrote schema after switch');
 await assert.rejects(f.adapter.apply(f.e,stage=>{
  if(stage==='inventory')f.project.guid='5dfad2a7-a012-4f32-a00f-edaa46731da1';
 }),{code:'PROJECT_CHANGED'});
 assert.equal(f.project.saved,1);
});
test('missing prior source still blocks sync when most content matches',async()=>{
 const f=await reopen(20);
 f.all.find(i=>i.name==='card').items.pop();
 const result=await f.adapter.apply(f.e);
 assert.equal(result.identity.decision,'continuity');
 assert.equal(result.status,'conflict');
 assert.equal(f.project.saved,1);
});
test('unmarked imports from an interruption never count as matched sources and are adopted only once',async()=>{
 const f=await reopen(3),imported=f.e.base_readback.assets.pop();
 const clip=f.clips.find(c=>c.path===imported.path);
 clip.metadata='';
 const r=await f.adapter.apply(f.e);
 assert.equal(r.status,'saved');
 assert.equal(r.identity.matched,2);
 assert.equal(f.clips.length,3);
 assert.equal(JSON.parse(clip.metadata).FieldLabAssetId,imported.asset_id);
});
test('a previously relinked master is preserved without counting it twice as recovery evidence',async()=>{
 const f=await reopen(3),alias=f.e.assets.pop();
 f.e.assets[0].native_aliases=[{asset_id:alias.asset_id,relative_path:alias.relative_path}];
 f.clips[2].path=f.clips[0].path;
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.equal(result.identity.matched,2);
 assert.equal(result.identity.total,2);
 assert.equal(result.readback.assets.length,2);
 assert.equal(f.clips.length,3);
});

function laggingSearchBin(mode){
 const f=fixture(),root=f.all[0],folder=Object.getPrototypeOf(root);
 const original=folder.getItems,write=f.ppro.Metadata.createSetProjectMetadataAction;
 const refreshes=[];
 f.e.assets.push({asset_id:'b',name:'b.mp4',path:'/test/B/b.mp4',duration:8,tags:[{id:'ice',name:'Sea ice'}]},
  {asset_id:'c',name:'c.mp4',path:'/test/C/c.mp4',duration:8,tags:[{id:'cream',name:'Sea ice cream'}]});
 f.ppro.Metadata.createSetProjectMetadataAction=(clip,packet,fields)=>{
  if(fields.length===1&&fields[0].endsWith('FieldLabTagIds'))refreshes.push(clip.name);
  return write(clip,packet,fields);
 };
 folder.getItems=async function(){
  const items=await original.call(this);
  if(this.query!==token('ice')||refreshes.length)return items;
  if(mode==='unexpected')return [items[0],f.clips.find(c=>c.name==='c.mp4')];
  return items.filter(i=>i.name!=='b.mp4');
 };
 return {f,refreshes};
}
test('first import refreshes only the missed member and replay leaves metadata alone',async()=>{
 const {f,refreshes}=laggingSearchBin();
 for(let pass=0;pass<2;pass++){
  const result=await f.adapter.apply(f.e);
  assert.equal(result.status,'saved');
  assert.deepEqual(result.readback.bins.find(b=>b.name==='Sea ice').paths.sort(),['/test/B/b.mp4','/test/media/a.mp4']);
  assert.deepEqual(refreshes,['b.mp4']);
  assert.equal(f.clips.length,3);
 }
});
test('unexpected Search Bin member prevents refresh and save even when counts match',async()=>{
 const {f,refreshes}=laggingSearchBin('unexpected');
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'conflict');
 assert.equal(result.readback.tag_bin.name,'Sea ice');
 assert.deepEqual(refreshes,[]);
 assert.equal(f.project.saved,0);
});

async function redirected(count=2,{mic=false}={}){
 const f=shoot(count);
 f.e.project_root='/test';
 for(const a of f.e.assets){
  a.content_id='a'.repeat(64);
  if(mic){
   a.asset_id='B::'+a.asset_id;
   a.content_id='B::'+a.content_id;
   a.kind='audio';
   a.name=a.name.replace('.mp4','.wav');
   a.relative_path='card/'+a.name;
   a.microphone_root='/Volumes/Annex/Ingests';
   a.path=a.microphone_root+'/'+a.relative_path;
  }
 }
 f.e.base_readback=(await f.adapter.apply(f.e)).readback;
 const removed=f.e.assets.pop(),keeper=f.e.assets[0];
 keeper.native_aliases=[{asset_id:removed.asset_id,relative_path:removed.relative_path,redirect:true}];
 const copy=f.clips.at(-1),changes=[];
 Object.assign(copy,{isOffline:async()=>copy.path!==keeper.path,canChangeMediaPath:async()=>true,
  changeMediaFilePath:async path=>{changes.push(path);copy.path=path;return true;}});
 return {f,keeper,removed,copy,changes};
}
test('offline duplicate cleanup reconnects only the retired master, once across a failed save and replay',async()=>{
 const {f,keeper,copy,changes}=await redirected();
 f.project.saveOK=false;
 assert.equal((await f.adapter.apply(f.e)).status,'applied');
 f.project.saveOK=true;
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.equal(f.clips[1],copy);
 assert.equal(f.clips.length,2);
 assert.deepEqual(changes,[keeper.path]);
 assert.equal(result.readback.assets.length,1);
});
test('an optional redirect for an unimported duplicate never manufactures another master',async()=>{
 const f=shoot(1),a=f.e.assets[0];
 f.e.project_root='/test';a.content_id='b'.repeat(64);
 a.native_aliases=[{asset_id:'gone',relative_path:'card/other.mp4',redirect:true}];
 assert.equal((await f.adapter.apply(f.e)).status,'saved');
 assert.equal(f.clips.length,1);
});
test('a recovered project confirms identity from remaining assets before relinking an offline clip',async()=>{
 const {f,keeper,changes}=await redirected(3);
 f.project.guid=recoveredGuid;f.adapter=nativeAdapter(f.ppro,{XMPMeta});
 const result=await f.adapter.apply(f.e);
 assert.equal(result.identity.decision,'continuity');
 assert.equal(result.identity.matched,2);
 assert.deepEqual(changes,[keeper.path]);
});
test('changed GUID with one remaining asset waits for approval before relink',async()=>{
 const {f,keeper,changes}=await redirected();
 f.project.guid=recoveredGuid;f.adapter=nativeAdapter(f.ppro,{XMPMeta});
 let evidence;
 await assert.rejects(f.adapter.apply(f.e),e=>{evidence=e.identity;return e.code==='PROJECT_CONFIRM'&&e.identity.confirmable;});
 assert.deepEqual(changes,[]);
 assert.equal((await f.adapter.apply(f.e,undefined,undefined,evidence)).status,'saved');
 assert.deepEqual(changes,[keeper.path]);
});
test('manual links to a different file keep the editor’s metadata and timeline source',async()=>{
 const {f,keeper,copy,changes,removed}=await redirected();
 copy.path='/edit/my-choice.mov';copy.isOffline=async()=>false;
 const before=copy.metadata;
 keeper.notes=[{id:'new',text:'After deletion'}];
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.deepEqual(result.readback.manual_links,[{asset_id:removed.asset_id,keeper_id:keeper.asset_id}]);
 assert.equal(copy.metadata,before);
 assert.deepEqual(changes,[]);
 copy.path=keeper.path;
 assert.equal((await f.adapter.apply(f.e)).status,'saved');
 assert.deepEqual(changes,[]);
 assert.match(copy.metadata,/After deletion/);
});
test('an editor-moved master is relinked without moving it back',async()=>{
 const {f,keeper,copy,changes}=await redirected();
 const card=f.all.find(i=>i.name==='card');
 card.items.splice(card.items.indexOf(copy),1);
 f.all[0].items.push(copy);
 assert.equal((await f.adapter.apply(f.e)).status,'saved');
 assert.ok(f.all[0].items.includes(copy));
 assert.deepEqual(changes,[keeper.path]);
});
test('repeated cleanup follows a prior relink to a keeper that is now retired',async()=>{
 const {f,keeper,copy,changes}=await redirected();
 keeper.native_aliases.push({asset_id:'intermediate',relative_path:'old/intermediate.mp4',redirect:true});
 copy.path='/test/old/intermediate.mp4';
 assert.equal((await f.adapter.apply(f.e)).status,'saved');
 assert.deepEqual(changes,[keeper.path]);
});
test('cross-volume microphone relinks against its own root and accepts an empty offline path',async()=>{
 for(const empty of [false,true]){
  const {f,keeper,copy,changes}=await redirected(2,{mic:true});
  if(empty)copy.path='';
  assert.equal((await f.adapter.apply(f.e)).status,'saved');
  assert.deepEqual(changes,[keeper.path]);
 }
});
test('an out-of-scope redirect cannot change a source or save the project',async()=>{
 const {f,keeper,changes}=await redirected();
 keeper.native_aliases[0].relative_path='../outside.mp4';
 await assert.rejects(f.adapter.apply(f.e),/Refresh the Library/);
 assert.deepEqual(changes,[]);
 assert.equal(f.project.saved,1);
});
test('a refused link gives a manual path without a false saved receipt',async()=>{
 const {f,keeper,copy,changes}=await redirected();
 copy.canChangeMediaPath=async()=>false;
 await assert.rejects(f.adapter.apply(f.e),e=>e.message.includes('Link Media')&&e.message.includes(keeper.path));
 assert.deepEqual(changes,[]);
 assert.equal(f.project.saved,1);
});

async function takeAfterCleanup({late=false}={}){
 const f=syncFixture();
 f.e.project_root='/test';
 const take=f.e.synced_takes[0];
 const first={...take,mics:late?take.mics.slice(0,3):take.mics};
 const result=await f.adapter.apply({...f.e,synced_takes:[first]});
 assert.equal(result.readback.synced_takes.length,1);
 const [sequence]=await f.project.getSequences();
 sequence.name='Editor keeps this';
 const before=sequence.tracks.slice();
 for(const i of [0,1]){
  const asset=f.e.assets[i],clip=f.clips.find(c=>c.path===asset.path);
  const id='kept-'+asset.asset_id;
  asset.native_aliases=[{asset_id:asset.asset_id,relative_path:asset.path.slice('/test/'.length),redirect:true}];
  asset.asset_id=id;
  asset.content_id='f'.repeat(64);
  asset.relative_path='first/'+asset.name;
  asset.path='/test/'+asset.relative_path;
  Object.assign(clip,{isOffline:async()=>clip.path!==asset.path,canChangeMediaPath:async()=>true,
   changeMediaFilePath:async path=>{clip.path=path;return true;}});
  if(i===0)take.camera_id=id;
  else take.mics[0].asset_id=id;
 }
 take.id='c'.repeat(20);
 f.e.base_readback=result.readback;
 return {...f,sequence,before,take};
}
test('relinked camera and microphone reuse the existing sequence even if the new files sort differently',async()=>{
 const {adapter,e,project,sequence,before,take}=await takeAfterCleanup();
 take.mics.reverse();
 for(let pass=0;pass<2;pass++){
  const result=await adapter.apply(e);
  assert.equal(result.readback.synced_takes[0].name,'Editor keeps this');
  assert.equal(result.readback.synced_takes[0].mics[0].asset_id,'kept-TX01');
  assert.equal((await project.getSequences()).length,1);
  before.forEach((track,i)=>assert.equal(sequence.tracks[i],track));
 }
});
test('cleanup leaves edited takes alone without creating a replacement or falsely confirming old timing',async()=>{
 const {adapter,e,project,sequence}=await takeAfterCleanup();
 const edited=sequence.tracks[10].getTrackItems()[0];
 edited.start+=.5;
 const result=await adapter.apply(e);
 assert.equal(result.readback.deferred_takes[0].reason,'review');
 assert.equal(edited.start,.5);
 assert.equal((await project.getSequences()).length,1);
});
test('a late microphone extends a take after its camera and first mic were relinked',async()=>{
 const {adapter,e,project,sequence,before}=await takeAfterCleanup({late:true});
 const result=await adapter.apply(e);
 assert.equal(result.readback.synced_takes[0].extended,true);
 assert.deepEqual(result.readback.synced_takes[0].added,['TX04']);
 assert.equal((await project.getSequences()).length,1);
 before.forEach((track,i)=>assert.equal(sequence.tracks[i],track));
});
