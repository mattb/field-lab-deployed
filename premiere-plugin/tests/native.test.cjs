const {test}=require('node:test');const assert=require('node:assert/strict');const {nativeAdapter,validate,token}=require('../native.js');
class XMPMeta{constructor(packet){this.data=packet?JSON.parse(packet):{};}getProperty(ns,key){return key in this.data?{value:this.data[key]}:null;}setProperty(ns,key,value){this.data[key]=value;}serialize(){return JSON.stringify(this.data);}}
function fixture(){let current,locked=false;const all=[],transcriptImports=[];class Folder{constructor(name){this.name=name;this.items=[];this.metadata='';all.push(this);}getId(){return 'folder-'+all.indexOf(this);}async getItems(){return this.query?all.filter(i=>i instanceof Clip&&Object.values(JSON.parse(i.metadata||'{}')).some(v=>String(v).includes(this.query))):this.items;}createBinAction(name){assert.ok(locked,'Requires locked access');return ()=>this.items.push(new Folder(name));}createSmartBinAction(name,query){assert.ok(locked,'Requires locked access');return ()=>{const f=new Folder(name);f.query=query;this.items.push(f);};}createMoveItemAction(i,target){assert.ok(locked,'Requires locked access');return ()=>{for(const f of all)if(f instanceof Folder&&f.items.includes(i))f.items.splice(f.items.indexOf(i),1);target.items.push(i);};}createRemoveItemAction(i){return ()=>this.items.splice(this.items.indexOf(i),1);}}
 class Clip{constructor(path){this.path=path;this.name=path.split('/').at(-1);this.metadata='';this.markers=[];this.transcript='';all.push(this);}async getMediaFilePath(){return this.path;}async isSequence(){return !!this.sequence;}async getSequence(){return this.sequence;}async getInPoint(){return {seconds:0};}async getOutPoint(){return {seconds:8};}}
 class Marker{constructor(name,start,duration,comments){Object.assign(this,{name,start,duration,comments});}getComments(){return this.comments;}getName(){return this.name;}getStart(){return {seconds:this.start};}getDuration(){return {seconds:this.duration};}}
 const root=new Folder('Root');const project={path:'/test/demo.prproj',guid:'01234567-1234-1234-1234-123456789abc',saved:0,saveOK:true,getRootItem:async()=>root,lockedAccess(fn){locked=true;try{fn();}finally{locked=false;}},executeTransaction(fn){const actions=[];fn({addAction(a){actions.push(a);}});actions.forEach(a=>a());return true;},async importFiles(paths,_,target){paths.forEach(path=>target.items.push(new Clip(path)));return true;},async save(){this.saved++;return this.saveOK;}};current=project;
 class TrackItem{constructor(clip,at){this.clip=clip;this.start=at;this.end=at+8;this.input=0;this.output=8;}async getProjectItem(){return this.clip;}async getStartTime(){return {seconds:this.start};}async getEndTime(){return {seconds:this.end};}async getInPoint(){return {seconds:this.input};}async getOutPoint(){return {seconds:this.output};}createSetInPointAction(t){return ()=>{this.start+=t.seconds-this.input;this.input=t.seconds;};}createSetOutPointAction(t){return ()=>{this.end+=t.seconds-this.output;this.output=t.seconds;};}createMoveAction(t){return ()=>{this.start+=t.seconds;this.end+=t.seconds;};}createSetStartAction(t){return ()=>this.start=t.seconds;}createSetEndAction(t){return ()=>this.end=t.seconds;}}
 project.createSequenceFromMedia=async(name,clips,target)=>{const sequenceItem=new Clip('');sequenceItem.name=name;const video=clips.map((c,i)=>new TrackItem(c,i*8)),audio=clips.map((c,i)=>new TrackItem(c,i*8));const sequence={name,guid:'seq-'+all.length,getProjectItem:async()=>sequenceItem,getVideoTrackCount:async()=>1,getAudioTrackCount:async()=>1,getVideoTrack:async()=>({getTrackItems:()=>video}),getAudioTrack:async()=>({getTrackItems:()=>audio}),setPlayerPosition:async time=>{sequence.position=time.seconds;return true;},video,audio};sequenceItem.sequence=sequence;target.items.push(sequenceItem);return sequence;};project.getSequences=async()=>all.filter(c=>c instanceof Clip&&c.sequence).map(c=>c.sequence);project.openSequence=async sequence=>{project.opened=sequence;return true;};
 const ppro={SourceMonitor:{},ProjectItem:{cast:i=>i},Project:{getActiveProject:async()=>current},FolderItem:{cast:i=>i instanceof Folder?i:null},ClipProjectItem:{cast:i=>i instanceof Clip?i:null},Constants:{MediaType:{VIDEO:1,AUDIO:2},MetadataType:{TEXT:1}},Metadata:{addPropertyToProjectMetadataSchema:async()=>true,getProjectMetadata:async i=>i.metadata,createSetProjectMetadataAction:(i,packet)=>()=>i.metadata=packet},TickTime:{createWithSeconds:seconds=>({seconds})},Marker:{MARKER_TYPE_COMMENT:'Comment'},Markers:{getMarkers:async clip=>({getMarkers:()=>clip.markers,createRemoveMarkerAction:m=>()=>clip.markers.splice(clip.markers.indexOf(m),1),createAddMarkerAction:(name,_,start,duration,comments)=>()=>clip.markers.push(new Marker(name,start.seconds,duration.seconds,comments))})},Transcript:{importFromJSON:s=>s,createImportTextSegmentsAction:(data,clip)=>()=>{clip.transcript=data;transcriptImports.push(clip);},exportToJSON:async clip=>clip.transcript}};
 const e={protocol:1,project_id:'p',revision:1,operation_id:'op',desired_hash:'hash',native_project_path:project.path,assets:[{asset_id:'a',path:'/test/media/a.mp4',name:'a.mp4',duration:8,tags:[{id:'ice',name:'Sea ice'},{id:'interview',name:'Interview'}],notes:[{id:'n',text:'Keep this',start:null}],markers:[{id:'m',name:'Ice close-up',start:1,end:3,comments:'Useful insert',source:'operator'}],transcript_json:{language:'en-us',segments:[{start:0,duration:1,speaker:'speaker',words:[{text:'Hello',start:0,duration:1,confidence:1,type:'word',eos:true,tags:[]}]}],speakers:[{id:'speaker',name:'Morgan'}]}}]};return {ppro,adapter:nativeAdapter(ppro,{XMPMeta}),e,project,all,transcriptImports,get clips(){return all.filter(x=>x instanceof Clip);},setCurrent(p){current=p;}};}
test('scope validation rejects invalid ranges and code-like identity',()=>{const f=fixture();assert.equal(validate(f.e),f.e);f.e.assets[0].markers[0].end=99;assert.throws(()=>validate(f.e),/range/);assert.throws(()=>token('a/b'),/identity/);assert.notEqual(token('a:b'),token('a_b'));});
test('one source can appear in multiple exact tag bins with markers and native transcript',async()=>{const f=fixture();const r=await f.adapter.apply(f.e);assert.equal(r.status,'saved');assert.equal(r.readback.bins.length,2);assert.equal(f.clips.length,1);assert.equal(f.clips[0].markers.length,1);assert.equal(f.transcriptImports.length,1);assert.equal(f.project.saved,2);});
test('replay after a saved or lost acknowledgement creates no duplicate clips markers or transcripts',async()=>{const f=fixture();await f.adapter.apply(f.e);await f.adapter.apply(f.e);assert.equal(f.clips.length,1);assert.equal(f.clips[0].markers.length,1);assert.equal(f.transcriptImports.length,1);});
test('native marker edits and deletions block replacement',async()=>{const f=fixture();await f.adapter.apply(f.e);f.clips[0].markers[0].name='Editor correction';f.e.revision++;let r=await f.adapter.apply(f.e);assert.equal(r.status,'unchanged');assert.equal(f.clips[0].markers[0].name,'Editor correction');f.clips[0].markers=[];r=await f.adapter.apply(f.e);assert.equal(r.status,'unchanged');assert.equal(f.clips[0].markers.length,0);});
test('native metadata edits preserve unknown namespaces and surface conflicts',async()=>{const f=fixture();await f.adapter.apply(f.e);let m=JSON.parse(f.clips[0].metadata);m.unrelated='Editor-owned value';m['FieldLabNotes']='Corrected by editor';f.clips[0].metadata=JSON.stringify(m);const r=await f.adapter.apply(f.e);assert.equal(r.status,'unchanged');assert.equal(JSON.parse(f.clips[0].metadata).unrelated,'Editor-owned value');});
test('an interrupted unsaved native state is reconciled before retry',async()=>{const f=fixture();f.project.saveOK=false;assert.equal((await f.adapter.apply(f.e)).status,'applied');f.project.saveOK=true;assert.equal((await f.adapter.apply(f.e)).status,'saved');assert.equal(f.clips.length,1);assert.equal(f.clips[0].markers.length,1);});
test('wrong active project receives no native mutations',async()=>{const f=fixture();f.project.path='/other.prproj';await assert.rejects(f.adapter.apply(f.e),/not paired/);assert.equal(f.all.length,1);});
test('untagging removes exact SmartBin membership and leaves source/other tags intact',async()=>{const f=fixture();await f.adapter.apply(f.e);f.e.assets[0].tags=f.e.assets[0].tags.filter(t=>t.id!=='ice');const r=await f.adapter.apply(f.e);assert.equal(r.status,'saved');assert.equal(f.clips.length,1);const oldBin=f.all.find(i=>i.name==='Sea ice');assert.deepEqual(await oldBin.getItems(),[]);});
test('editor transcript corrections block reimport',async()=>{const f=fixture();await f.adapter.apply(f.e);f.clips[0].transcript='Edited transcript';const r=await f.adapter.apply(f.e);assert.equal(r.status,'unchanged');assert.equal(f.transcriptImports.length,1);});

test('native Media bins retain shoot camera and card hierarchy',async()=>{const f=fixture();f.e.assets[0].relative_path='20261112/A/A001/a.mp4';const r=await f.adapter.apply(f.e);assert.equal(r.status,'saved');const card=f.all.find(i=>i.name==='A001');assert.equal(card.items[0],f.clips[0]);await f.adapter.apply(f.e);assert.equal(f.clips.length,1);});

test('a fresh plugin instance recovers ownership from saved native clip metadata',async()=>{const f=fixture();await f.adapter.apply(f.e);const fresh=nativeAdapter(f.ppro,{XMPMeta});assert.equal((await fresh.apply(f.e)).status,'saved');assert.equal(f.clips.length,1);assert.equal(f.clips[0].markers.length,1);});

test('a removed native source is surfaced as a conflict instead of recreated',async()=>{const f=fixture();const r=await f.adapter.apply(f.e);f.e.base_readback=r.readback;const media=f.all.find(i=>i.name==='Media');media.items=[];const again=await f.adapter.apply(f.e);assert.equal(again.status,'unchanged');assert.equal(f.clips.length,1);});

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
test('missing empty malformed or unreadable native transcripts cannot become a false Saved on refresh',async()=>{for(const failure of ['missing','empty','malformed','throw']){const f=fixture();await f.adapter.apply(f.e);const metadata=f.clips[0].metadata,saves=f.project.saved;f.ppro.Transcript.exportToJSON=async()=>{if(failure==='throw')throw Error('Cannot read native transcript');return failure==='missing'?null:failure==='empty'?'{"segments":[]}':'invalid json';};const r=await f.adapter.apply(f.e);assert.equal(r.status,'unchanged',failure);assert.ok(r.readback.conflicts.some(c=>c.field==='transcript'));assert.equal(f.project.saved,saves);assert.equal(f.clips[0].metadata,metadata);assert.equal(f.transcriptImports.length,1);}});
test('a silently ineffective transcript import remains unverified on its next attempt',async()=>{const f=fixture();f.ppro.Transcript.createImportTextSegmentsAction=(data,clip)=>()=>{const wrong=JSON.parse(data);wrong.segments[0].words[0].text='Wrong';clip.transcript=JSON.stringify(wrong);};assert.equal((await f.adapter.apply(f.e)).status,'unchanged');const saved=f.project.saved;const r=await f.adapter.apply(f.e);assert.equal(r.status,'unchanged');assert.equal(f.project.saved,saved);assert.equal(JSON.parse(JSON.parse(f.clips[0].metadata).FieldLabManifest).transcript_pending,true);});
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
 assert.equal(project.saved,2);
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
  assert.equal(project.saved,2);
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
 assert.doesNotMatch(result.readback.synced_takes[0].name,/Corrected/);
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
  assert.equal(take.name,'a · Synced · Corrected');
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

test('a retimed three-mic edit does not hide a later correction to the fourth mic',async()=>{
 const {adapter,e,project,sequence}=await lateMicFixture();
 sequence.video[0].speed=2;
 const original=await adapter.apply(e);
 assert.doesNotMatch(original.readback.synced_takes[0].name,/Corrected/);
 e.synced_takes[0].mics[3].offset_seconds=2.4;
 e.synced_takes[0].id='c'.repeat(20);
 const result=await adapter.apply(e);
 assert.equal(result.readback.synced_takes[0].name,'a · Synced · Corrected');
 assert.equal((await project.getSequences()).length,3);
 assert.equal(sequence.video[0].speed,2);
});

test('successive corrections are numbered across restarts and replay keeps the editor’s mix',async()=>{
 const {adapter,e,project,ppro}=syncFixture();
 await adapter.apply(e);
 const [original]=await project.getSequences();
 const originalName=original.name;
 assert.doesNotMatch(originalName,/Corrected/);
 for(const [index,offset] of [-12.081,-12.237].entries()){
  const revision=index+2;
  const request=structuredClone(e);
  request.revision=revision;
  request.operation_id='revision-'+revision;
  request.synced_takes[0].id=String(revision).repeat(20);
  request.synced_takes[0].mics[0].offset_seconds=offset;
  const fresh=()=>nativeAdapter(ppro,{XMPMeta});
  const {readback}=await fresh().apply(request);
  const [take]=readback.synced_takes;
  const name='a · Synced · Corrected'+(index?' 2':'');
  assert.equal(take.name,name);
  assert.equal(take.mics[0].source_start,-offset);
  assert.deepEqual((await fresh().apply(request)).readback.synced_takes,[take]);
  const sequences=await project.getSequences();
  assert.equal(sequences.length,revision);
  assert.equal(sequences.at(-1).name,name);
  if(!index){
   sequences[1].tracks[11].muted=true;
   sequences[1].video[0].input=1;
  }
 }
 const [old,first,second]=await project.getSequences();
 assert.equal(old.name,originalName);
 assert.equal(old.tracks[10].getTrackItems()[0].input,12.16);
 assert.equal(first.name,'a · Synced · Corrected');
 assert.equal(first.tracks[10].getTrackItems()[0].input,12.081);
 assert.equal(first.tracks[11].muted,true);
 assert.equal(first.video[0].input,1);
 assert.equal(second.video[0].input,0);
});

test('retry after interrupted corrected mic placement resumes the same named sequence',async()=>{
 const {adapter,e,project,ppro}=syncFixture();
 await adapter.apply(e);
 e.synced_takes[0].id='d'.repeat(20);
 e.synced_takes[0].mics[0].offset_seconds=-12.237;
 const transact=project.executeTransaction;
 project.executeTransaction=function(fn,label){
  const success=transact(fn,label);
  if(label.endsWith('place microphone'))throw Error('simulated interruption');
  return success;
 };
 const interrupted=await adapter.apply(e);
 assert.equal(interrupted.readback.deferred_takes[0].reason,'assembly');
 project.executeTransaction=transact;
 const [original,partial]=await project.getSequences();
 assert.equal(partial.name,'a · Synced · Corrected');
 const {readback}=await nativeAdapter(ppro,{XMPMeta}).apply(e);
 assert.equal(readback.synced_takes[0].name,partial.name);
 assert.equal(readback.synced_takes[0].mics.length,4);
 assert.equal(readback.synced_takes[0].mics[0].source_start,12.237);
 assert.equal(original.tracks[10].getTrackItems()[0].input,12.16);
 assert.deepEqual(await project.getSequences(),[original,partial]);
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
 assert.equal(result.status,'saved');
 assert.equal(result.readback.assets.length,55);
 assert.deepEqual(result.readback.skipped_assets,[{asset_id:'a_37',reason:'edited'}]);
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
 assert.equal(f.project.saved,4);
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
 assert.equal(f.project.saved,2);
});
test('GUID formatting is equivalent for a snapshot; relinking still requires the exact ID',async()=>{
 const f=await reopen(2);
 f.project.guid='{'+f.e.base_readback.native_project_guid.toUpperCase()+'}';
 assert.equal((await f.adapter.checkIdentity(f.e)).decision,'format');
 await assert.rejects(f.adapter.apply({...f.e,relink:true,projection_version:4}),
  e=>e.code==='PROJECT_CONFIRM'&&!e.identity.confirmable);
 assert.equal(f.project.saved,2);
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
  assert.equal(f.project.saved,2);
 }
});
test('a small ambiguous project needs explicit, single-use, scoped confirmation with a fresh scan',async()=>{
 const f=await reopen(1);
 let ticket;
 await assert.rejects(f.adapter.checkIdentity(f.e),e=>{
  ticket=e.identity;
  return e.code==='PROJECT_CONFIRM'&&ticket.confirmable&&ticket.matched===1;
 });
 assert.equal(f.project.saved,2);
 for(const altered of [{operation_id:'other'},{revision:99},{desired_hash:'other'},{project_id:'other'}]){
  await assert.rejects(f.adapter.apply({...f.e,...altered},undefined,f.project,ticket),{code:'PROJECT_CONFIRM'});
 }
 await assert.rejects(f.adapter.apply(f.e,undefined,f.project,{...ticket}),{code:'PROJECT_CONFIRM'});
 f.project.guid='5dfad2a7-a012-4f32-a00f-edaa46731da1';
 await assert.rejects(f.adapter.apply(f.e,undefined,f.project,ticket),{code:'PROJECT_CONFIRM'});
 f.project.guid=recoveredGuid;
 assert.equal(f.project.saved,2);
 const result=await f.adapter.apply(f.e,undefined,f.project,ticket);
 assert.equal(result.identity.decision,'confirmed');
 assert.equal(result.status,'saved');
 await assert.rejects(f.adapter.apply(f.e,undefined,f.project,ticket),{code:'PROJECT_CONFIRM'});
 assert.equal(f.project.saved,3);
});
test('changing the same project object while checking interrupts before a transaction',async()=>{
 const f=await reopen(2);
 f.ppro.Metadata.addPropertyToProjectMetadataSchema=()=>assert.fail('wrote schema after switch');
 await assert.rejects(f.adapter.apply(f.e,stage=>{
  if(stage==='inventory')f.project.guid='5dfad2a7-a012-4f32-a00f-edaa46731da1';
 }),{code:'PROJECT_CHANGED'});
 assert.equal(f.project.saved,2);
});
test('missing prior source is left alone while its neighbours sync',async()=>{
 const f=await reopen(20);
 f.all.find(i=>i.name==='card').items.pop();
 const result=await f.adapter.apply(f.e);
 assert.equal(result.identity.decision,'continuity');
 assert.equal(result.status,'saved');
 assert.equal(result.readback.assets.length,19);
 assert.deepEqual(result.readback.skipped_assets,[{asset_id:'a_19',reason:'missing'}]);
 assert.equal(f.project.saved,3);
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
test('late or stale Search Bin results never delay saving or trigger metadata rewrites',async()=>{
 for(const mode of [undefined,'unexpected']){
  const {f,refreshes}=laggingSearchBin(mode);
  for(let pass=0;pass<2;pass++){
   const result=await f.adapter.apply(f.e);
   assert.equal(result.status,'saved');
   assert.ok(result.readback.bins.some(b=>b.name==='Sea ice'));
   assert.deepEqual(refreshes,[]);
   assert.equal(f.clips.length,3);
  }
  assert.equal(f.project.saved,3);
 }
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
 assert.equal(f.project.saved,2);
});
test('a refused link is explicitly left for manual relinking',async()=>{
 const {f,keeper,copy,changes}=await redirected();
 copy.canChangeMediaPath=async()=>false;
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.deepEqual(result.readback.skipped_aliases,[{asset_id:keeper.native_aliases[0].asset_id,reason:'alias'}]);
 assert.deepEqual(changes,[]);
 assert.equal(f.project.saved,3);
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

function queueFreshMaster(f,id='new'){
 const asset={...f.e.assets[0],asset_id:id,name:id+'.mp4',path:'/test/card/'+id+'.mp4',relative_path:'card/'+id+'.mp4'};
 f.e.assets.push(asset);
 return asset;
}

test('field recovery counts past item 638, keeps the editor link and saves the queued import',async()=>{
 const f=await reopen(789),clips=f.clips;
 const edited=clips[637];
 edited.path='/edit/graded-shot.mov';
 edited.name='Wide shot • final grade';
 const before=JSON.stringify(edited);
 const extra=queueFreshMaster(f);
 f.e.assets[788].notes=[{id:'late',text:'New note on the last shot'}];
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.equal(result.identity.matched,788);
 assert.equal(result.identity.total,789);
 assert.equal(result.readback.native_project_guid,recoveredGuid);
 assert.deepEqual(result.readback.skipped_assets.map(a=>a.asset_id),['a_637']);
 assert.ok(result.readback.skipped_assets[0].reason);
 assert.equal(result.readback.assets.length,789);
 assert.equal(result.readback.assets.some(a=>a.asset_id==='a_637'),false);
 assert.equal(JSON.stringify(edited),before);
 assert.match(clips[788].metadata,/New note on the last shot/);
 assert.equal(f.clips.filter(c=>c.path===extra.path).length,1);
 assert.equal(f.project.saved,4);
});

test('field recovery saves 637 matching masters plus new footage, preserves 152 exceptions and survives a cold restart',async()=>{
 const f=shoot(789),tag={id:'wildlife',name:'Wildlife'};
 // Search results will still include the old tags on manually relinked masters.
 for(const a of f.e.assets.slice(0,713))a.tags=[tag];
 const saved=await f.adapter.apply({...f.e,revision:2});
 assert.equal(saved.status,'saved');
 const clips=f.clips,card=f.all.find(i=>i.name==='card');
 for(const c of clips.slice(637,713))c.path='/editor/'+c.name;
 card.items.splice(713);
 const unchanged=JSON.stringify(clips.slice(637));
 f.project.guid=recoveredGuid;
 f.e.base_readback=saved.readback;
 for(const a of f.e.assets.slice(637))a.tags=[];
 for(const revision of [3,4]){
  f.adapter=nativeAdapter(f.ppro,{XMPMeta});
  f.e.revision=revision;
  f.e.operation_id='revision-'+revision;
  const extra=queueFreshMaster(f,'new-'+revision);
  const result=await f.adapter.apply(f.e);
  assert.equal(result.status,'saved');
  if(revision===3){
   assert.equal(result.identity.matched,637);
   assert.equal(result.identity.total,789);
   assert.equal(result.identity.decision,'continuity');
  }
  const expected=f.e.assets.slice(637,789).map(a=>a.asset_id);
  assert.deepEqual(result.readback.skipped_assets.map(a=>a.asset_id).sort(),expected.sort());
  assert.ok(result.readback.skipped_assets.every(a=>a.reason));
  assert.equal(result.readback.assets.length,637+revision-2);
  assert.ok(result.readback.assets.every(a=>!expected.includes(a.asset_id)));
  assert.equal(JSON.stringify(clips.slice(637)),unchanged);
  assert.equal(f.clips.filter(c=>c.path===extra.path).length,1);
  assert.equal(f.clips.length,789+revision-2,'removed masters must not be recreated');
  assert.equal(f.project.saved,(revision-1)*2);
  f.e.base_readback=result.readback;
 }
});

test('large project recovery requires both 50 matching sources and 75 percent when below the ordinary threshold',async()=>{
 for(const [count,matched,automatic] of [[100,75,true],[100,74,false],[60,50,true],[60,49,false]]){
  const f=await reopen(count);
  f.all.find(i=>i.name==='card').items.splice(matched);
  if(automatic){
   assert.equal((await f.adapter.checkIdentity(f.e)).decision,'continuity');
  }else{
   await assert.rejects(f.adapter.apply(f.e),err=>err.code==='PROJECT_CONFIRM'&&err.identity.matched===matched);
  }
  assert.equal(f.project.saved,2);
 }
});

test('mixed editorial changes leave marker corrections, duplicated masters and editor bin placement intact',async()=>{
 const f=await reopen(80),card=f.all.find(i=>i.name==='card'),clips=f.clips;
 const editorBin=new card.constructor('Director selects');
 card.items.push(editorBin);
 const moved=card.items.shift();
 editorBin.items.push(moved);
 moved.name='Hero shot';
 clips[7].markers[0].name='Cut here';
 const duplicate=new clips[12].constructor(clips[12].path);
 duplicate.metadata=clips[12].metadata;
 card.items.push(duplicate);
 const protectedClips=[clips[7],clips[12],duplicate];
 const before=JSON.stringify(protectedClips);
 for(const a of f.e.assets)a.notes=[{id:'edit',text:'New Library note'}];
 const extra=queueFreshMaster(f);
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.deepEqual(result.readback.skipped_assets.map(a=>a.asset_id).sort(),['a_12','a_7']);
 assert.equal(JSON.stringify(protectedClips),before);
 assert.equal(moved.name,'Hero shot');
 assert.deepEqual(editorBin.items,[moved]);
 assert.match(clips[79].metadata,/New Library note/);
 assert.equal(f.clips.filter(c=>c.path===extra.path).length,1);
});

test('foreign IDs, missing metadata and offline footage do not get replaced when the rest of the shoot matches',async()=>{
 const f=await reopen(100),clips=f.clips;
 const owner=JSON.parse(clips[13].metadata);
 owner.FieldLabProjectId='other-production';
 clips[13].metadata=JSON.stringify(owner);
 clips[23].metadata='';
 clips[33].isOffline=async()=>true;
 const before=[clips[13],clips[23],clips[33]].map(c=>c.metadata);
 for(const a of f.e.assets)a.notes=[{id:'new',text:'Field notes'}];
 const extra=queueFreshMaster(f);
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.equal(result.identity.matched,97);
 assert.deepEqual(result.readback.skipped_assets.map(a=>a.asset_id).sort(),['a_13','a_23','a_33']);
 assert.deepEqual([clips[13],clips[23],clips[33]].map(c=>c.metadata),before);
 assert.equal(f.clips.length,101);
 assert.equal(f.clips.filter(c=>c.path===extra.path).length,1);
 assert.match(clips[99].metadata,/Field notes/);
});

test('missing or malformed saved manifests cannot authorize overwriting editorial notes',async()=>{
 const f=await reopen(100),clips=f.clips;
 for(const i of [1,2]){
  const meta=JSON.parse(clips[i].metadata);
  if(i===1)delete meta.FieldLabManifest;
  else meta.FieldLabManifest=JSON.stringify({...JSON.parse(meta.FieldLabManifest),markers:{}});
  meta.FieldLabNotes='Editorial correction';
  clips[i].metadata=JSON.stringify(meta);
 }
 const before=clips.slice(1,3).map(c=>c.metadata);
 const extra=queueFreshMaster(f);
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.deepEqual(clips.slice(1,3).map(c=>c.metadata),before);
 assert.deepEqual(result.readback.skipped_assets.map(a=>a.asset_id).sort(),['a_1','a_2']);
 assert.equal(f.clips.filter(c=>c.path===extra.path).length,1);
});

test('host exceptions while checking one source do not interrupt imports in the same bin',async()=>{
 const f=await reopen(100),clips=f.clips;
 clips[11].getMediaFilePath=async()=>{throw Error('Media path unavailable');};
 clips[23].isOffline=async()=>{throw Error('Cannot check link');};
 const extra=queueFreshMaster(f);
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.deepEqual(result.readback.skipped_assets.map(a=>a.asset_id).sort(),['a_11','a_23']);
 assert.equal(f.clips.filter(c=>c.path===extra.path).length,1);
});

test('a master the editor linked to an incoming file cannot be mistaken for its new import',async()=>{
 const f=await reopen(100),edited=f.clips[9];
 const overlap=queueFreshMaster(f,'replacement');
 const extra=queueFreshMaster(f,'unrelated');
 edited.path=overlap.path;
 const before=JSON.stringify(edited);
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.equal(JSON.stringify(edited),before);
 assert.ok(result.readback.skipped_assets.some(a=>a.asset_id==='a_9'));
 assert.ok(result.readback.assets.some(a=>a.asset_id===extra.asset_id));
 assert.equal(f.clips.filter(c=>c.path===extra.path).length,1);
});

test('an editor transcript created before the first Library transcript survives a late delivery',async()=>{
 const f=await reopen(80),card=f.all.find(i=>i.name==='card');
 const pending=queueFreshMaster(f,'pending');
 await f.project.importFiles([pending.path],true,card);
 const sources=[f.clips[6],f.clips.at(-1)];
 const transcript=fixture().e.assets[0].transcript_json;
 const correction=JSON.stringify(transcript).replace('Hello','Editor correction');
 for(const c of sources)c.transcript=correction;
 f.e.assets[6].transcript_json=transcript;
 pending.transcript_json=transcript;
 const fresh=queueFreshMaster(f,'other-shot');
 fresh.transcript_json=transcript;
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 for(const c of sources)assert.equal(c.transcript,correction);
 assert.deepEqual(result.readback.skipped_assets.map(a=>a.asset_id).sort(),['a_6','pending']);
 assert.equal(f.transcriptImports.length,1);
 assert.equal(f.transcriptImports[0].path,fresh.path);
});

test('selects ignore duplicates outside the request and never guess between two requested masters',async()=>{
 const f=shoot(3),saved=await f.adapter.apply(f.e);
 const card=f.all.find(i=>i.name==='card'),clips=f.clips;
 const duplicate=new clips[2].constructor(clips[2].path);
 duplicate.metadata=clips[2].metadata;
 card.items.push(duplicate);
 const command=index=>({...f.e,base_readback:saved.readback,assets:[f.e.assets[index]],
  operation_id:'selection-'+index,revision:index+2,command:{kind:'selects',name:'Best moments',
   ranges:[{asset_id:'a_'+index,start:1,end:3}]}});
 const result=await f.adapter.apply(command(0));
 assert.equal(result.status,'saved');
 assert.equal(f.project.opened.video[0].clip,clips[0]);
 await assert.rejects(f.adapter.apply(command(2)));
 assert.equal((await f.project.getSequences()).length,1);
 assert.equal(f.project.saved,3);
});

test('single-frame marker moves and trims survive a revised Library note and a restart',async()=>{
 for(const fps of [24000/1001,24,30,60,120]){
  const f=shoot(3);
  f.e.base_readback=(await f.adapter.apply(f.e)).readback;
  const [moved,trimmed]=f.clips.map(c=>c.markers[0]);
  moved.start+=1/fps;
  trimmed.duration-=1/fps;
  const before=JSON.stringify([moved,trimmed]);
  for(const a of f.e.assets)a.markers=a.markers.map(m=>({...m,comments:'Changed in the Library'}));
  for(let i=0;i<2;i++){
   const r=await nativeAdapter(f.ppro,{XMPMeta}).apply(f.e);
   assert.equal(r.status,'saved');
   assert.deepEqual(r.readback.skipped_assets.map(a=>a.asset_id).sort(),['a_0','a_1']);
   assert.equal(JSON.stringify([f.clips[0].markers[0],f.clips[1].markers[0]]),before);
   assert.match(f.clips[2].markers[0].comments,/Changed in the Library/);
   f.e.base_readback=r.readback;
  }
 }
});

test('a correction in Premiere survives a gap in Library transcript delivery',async()=>{
 const f=shoot(2),a=f.e.assets[0];
 const words=fixture().e.assets[0].transcript_json;
 a.transcript_json=words;
 f.e.base_readback=(await f.adapter.apply(f.e)).readback;
 const correction=f.clips[0].transcript.replace('Hello','Editor revision');
 f.clips[0].transcript=correction;
 for(const incoming of [null,null,words]){
  a.transcript_json=incoming;
  const r=await nativeAdapter(f.ppro,{XMPMeta}).apply(f.e);
  assert.equal(r.status,'saved');
  assert.deepEqual(r.readback.skipped_assets,[{asset_id:'a_0',reason:'edited'}]);
  assert.equal(f.clips[0].transcript,correction);
  assert.equal(f.transcriptImports.length,1);
  f.e.base_readback=r.readback;
 }
});

test('unchanged transcript resumes after a gap without importing twice',async()=>{
 const f=fixture(),a=f.e.assets[0],words=a.transcript_json;
 for(const incoming of [words,null,words]){
  a.transcript_json=incoming;
  const r=await f.adapter.apply(f.e);
  assert.equal(r.status,'saved');
  assert.equal(f.transcriptImports.length,1);
 }
 const changed=JSON.parse(JSON.stringify(words));
 changed.segments[0].words[0].text='Updated';
 a.transcript_json=changed;
 assert.equal((await f.adapter.apply(f.e)).status,'saved');
 assert.equal(f.transcriptImports.length,2);
 assert.match(f.clips[0].transcript,/Updated/);
});

test('older gap manifests never license replacing the current transcript with different words',async()=>{
 const f=shoot(2),a=f.e.assets[0];
 a.transcript_json=fixture().e.assets[0].transcript_json;
 await f.adapter.apply(f.e);
 const c=f.clips[0],m=JSON.parse(c.metadata),base=JSON.parse(m.FieldLabManifest);
 c.transcript=c.transcript.replace('Hello','Corrected');
 base.transcript_input_hash=null;
 base.transcript_export_hash=require('../native-values.js').transcriptFingerprint(c.transcript);
 m.FieldLabManifest=JSON.stringify(base);
 c.metadata=JSON.stringify(m);
 const r=await f.adapter.apply(f.e);
 assert.deepEqual(r.readback.skipped_assets,[{asset_id:'a_0',reason:'edited'}]);
 assert.equal(f.transcriptImports.length,1);
 assert.match(c.transcript,/Corrected/);
});

test('a pending import with editorial notes remains untouched while the next shot syncs',async()=>{
 const f=await reopen(8),card=f.all.find(i=>i.name==='card');
 const pending=queueFreshMaster(f,'pending');
 await f.project.importFiles([pending.path],true,card);
 const clip=f.clips.at(-1);
 clip.metadata=JSON.stringify({FieldLabNotes:'Director note'});
 const fresh=queueFreshMaster(f,'fresh');
 const r=await f.adapter.apply(f.e);
 assert.equal(r.status,'saved');
 assert.deepEqual(r.readback.skipped_assets,[{asset_id:pending.asset_id,reason:'edited'}]);
 assert.deepEqual(JSON.parse(clip.metadata),{FieldLabNotes:'Director note'});
 assert.ok(r.readback.assets.some(a=>a.asset_id===fresh.asset_id));
});

test('renamed and nested production bins remain in use after recovery, including a moved source for selects',async()=>{
 const f=shoot(18);
 for(const asset of f.e.assets)asset.tags=[{id:'fish',name:'Fish'}];
 const prior=await f.adapter.apply(f.e);
 const root=await f.project.getRootItem(),managed=root.items[0],media=managed.items.find(i=>i.name==='Media');
 const card=media.items.find(i=>i.name==='card'),editor=new card.constructor('Fine cut');
 root.items=[editor];
 managed.name='Expedition';
 managed.items.reverse();
 media.name='Raw';
 const hero=card.items.shift();
 hero.name='Opener';
 editor.items.push(managed,hero);
 f.e.base_readback=prior.readback;
 f.project.guid=recoveredGuid;
 f.e.assets[0].notes=[{id:'late',text:'Use this shot'}];
 const extra=queueFreshMaster(f);
 const result=await f.adapter.apply({...f.e,revision:2,operation_id:'add'});
 assert.equal(result.status,'saved');
 assert.equal(result.identity.matched,18);
 assert.match(hero.metadata,/Use this shot/);
 assert.equal(hero.name,'Opener');
 assert.deepEqual(root.items,[editor]);
 assert.equal(editor.items[1],hero);
 assert.equal(card.items.filter(c=>c.path===extra.path).length,1);
 assert.equal(f.clips.length,19);
 const command={kind:'selects',name:'Best moments',ranges:[{asset_id:'a_0',start:1,end:3}]};
 const selection=await f.adapter.apply({...f.e,operation_id:'select',revision:3,command,base_readback:result.readback});
 assert.equal(selection.status,'saved');
 assert.equal(f.project.opened.video[0].clip,hero);
});

test('a moved card of previously missing masters is recognized without a remaining Media bin',async()=>{
 const f=await reopen(10),root=await f.project.getRootItem(),managed=root.items[0];
 f.project.guid=f.e.base_readback.native_project_guid;
 f.e.base_readback.skipped_assets=f.e.base_readback.assets.map(({asset_id})=>({asset_id,reason:'missing'}));
 f.e.base_readback.assets=[];
 const media=managed.items.find(i=>i.name==='Media');
 managed.items=managed.items.filter(i=>i!==media);
 const archive=new media.constructor('Archive');
 root.items.push(archive);
 archive.items=media.items;
 f.e.assets[7].notes=[{id:'later',text:'Watch this'}];
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.equal(result.readback.assets.length,10);
 assert.equal(f.clips.length,10);
 assert.match(f.clips[7].metadata,/Watch this/);
 assert.equal(root.items[0],managed);
});

test('a renamed production with no tags retains the original card hierarchy',async()=>{
 const f=await reopen(8),root=await f.project.getRootItem(),managed=root.items[0];
 const media=managed.items.find(i=>i.name==='Media'),card=media.items[0];
 managed.name='Shoot';
 media.name='Clips';
 const extra=queueFreshMaster(f);
 const result=await f.adapter.apply(f.e);
 assert.equal(result.identity.matched,8);
 assert.equal(result.status,'saved');
 assert.equal(root.items.length,1);
 assert.ok(card.items.some(c=>c.path===extra.path));
});

test('first save survives interruption and a fresh panel with a recovered project ID',async()=>{
 const f=shoot(12);
 await assert.rejects(f.adapter.apply(f.e,stage=>{
  if(stage==='metadata'){
   assert.equal(f.project.saved,1);
   assert.ok(f.clips.every(c=>JSON.parse(c.metadata).FieldLabAssetId&&!c.markers.length));
   throw Error('interrupted');
  }
 }),/interrupted/);
 f.project.guid='22345678-1234-1234-1234-123456789abc';
 const result=await nativeAdapter(f.ppro,{XMPMeta}).apply(f.e);
 assert.equal(result.status,'saved');
 assert.equal(result.readback.assets.length,12);
 assert.equal(f.clips.length,12);
});

test('a failed metadata pass can be retried without importing the footage twice',async()=>{
 const f=fixture(),register=f.ppro.Metadata.addPropertyToProjectMetadataSchema;
 f.ppro.Metadata.addPropertyToProjectMetadataSchema=()=>{throw Error('not ready');};
 let base;
 for(let pass=0;pass<2;pass++){
  const result=await f.adapter.apply({...f.e,base_readback:base});
  assert.equal(result.status,'unchanged');
  assert.equal(result.readback.skipped_assets[0].reason,'metadata');
  if(!pass){
   assert.deepEqual(result.readback.imported_assets,['a']);
   f.project.guid='22345678-1234-1234-1234-123456789abc';
  }
  base=result.readback;
 }
 f.ppro.Metadata.addPropertyToProjectMetadataSchema=register;
 assert.equal((await f.adapter.apply({...f.e,base_readback:base})).status,'saved');
 assert.equal(f.clips.length,1);
});

test('a temporary transcript read failure at restart leaves corrected words intact',async()=>{
 const f=fixture();
 await assert.rejects(f.adapter.apply(f.e,stage=>{if(stage==='metadata')throw Error('interrupted');}));
 const transcript=structuredClone(f.e.assets[0].transcript_json);
 transcript.segments[0].words[0].text='Corrected';
 const clip=f.clips[0];
 clip.transcript=JSON.stringify(transcript);
 const original=f.ppro.Transcript.exportToJSON;
 f.ppro.Transcript.exportToJSON=c=>{f.ppro.Transcript.exportToJSON=original;throw Error('transient');};
 assert.equal((await f.adapter.apply(f.e)).status,'unchanged');
 assert.equal(clip.transcript,JSON.stringify(transcript));
 assert.equal(f.transcriptImports.length,0);
});

test('a rejected recording in a partial batch leaves the others saved once',async()=>{
 const f=shoot(5),importer=f.project.importFiles;
 let attempts=0;
 f.project.importFiles=async(paths,...args)=>{
  attempts++;
  await importer(paths.filter(p=>!p.endsWith('/2.mp4')),...args);
  throw Error('unsupported format');
 };
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.deepEqual(result.readback.skipped_assets,[{asset_id:'a_2',reason:'import'}]);
 assert.equal(f.clips.length,4);
 assert.equal(attempts,1);
 f.project.importFiles=importer;
 const next=await f.adapter.apply({...f.e,base_readback:result.readback});
 assert.equal(next.readback.assets.length,5);
 assert.equal(f.clips.length,5);
});

test('switching projects before annotations pauses at the import save',async()=>{
 const f=fixture();
 await assert.rejects(f.adapter.apply(f.e,stage=>{
  if(stage==='metadata')f.setCurrent({path:'elsewhere'});
 }),{code:'PROJECT_CHANGED'});
 assert.equal(f.project.saved,1);
 assert.equal(JSON.parse(f.clips[0].metadata).FieldLabAssetId,'a');
 assert.equal(f.clips[0].markers.length,0);
 f.setCurrent(f.project);
 assert.equal((await f.adapter.apply(f.e)).status,'saved');
 assert.equal(f.clips.length,1);
});

test('a moved and renamed master survives interruption after the first import save',async()=>{
 for(const [count,inside] of [[2,false],[1,false],[1,true]]){
  const f=shoot(count),root=await f.project.getRootItem();
  await assert.rejects(f.adapter.apply(f.e,stage=>{
   if(stage==='metadata')throw Error('lost panel');
  }),/lost panel/);
  const card=f.all.find(i=>i.name==='card'),moved=card.items.pop();
  const destination=inside?f.all.find(i=>i.name==='Field Lab'):root;
  destination.items.push(moved);
  moved.name='Editor pick';
  moved.metadata=JSON.stringify({...JSON.parse(moved.metadata),editor:'Private label'});
  const result=await nativeAdapter(f.ppro,{XMPMeta}).apply(f.e);
  assert.equal(result.status,'saved');
  assert.equal(result.readback.assets.length,count);
  assert.equal(f.clips.length,count);
  assert.ok(destination.items.includes(moved));
  assert.equal(moved.name,'Editor pick');
  assert.equal(JSON.parse(moved.metadata).editor,'Private label');
  assert.equal(JSON.parse(moved.metadata).FieldLabAssetId,f.e.assets[count-1].asset_id);
 }
});

test('an editor deletion survives disconnected snapshots and a panel restart',async()=>{
 const f=shoot(2),[a,b]=f.e.assets;
 let base=(await f.adapter.apply(f.e)).readback;
 const card=f.all.find(i=>i.name==='card');
 const removed=card.items.pop();
 async function sync(assets){
  const result=await nativeAdapter(f.ppro,{XMPMeta}).apply({...f.e,assets,base_readback:base,
   operation_id:'pass-'+ ++f.e.revision,offline_assets:assets.includes(b)?[]:[{asset_id:b.asset_id,reason:'offline'}]});
  assert.equal(result.status,'saved');
  base=JSON.parse(JSON.stringify(result.readback));
 }
 await sync([a,b]);
 assert.equal(base.skipped_assets[0].reason,'missing');
 await sync([a]);
 await sync([a]);
 await sync([a,b]);
 assert.equal(card.items.length,1);
 assert.deepEqual(base.skipped_assets,[{asset_id:b.asset_id,reason:'missing'}]);
 card.items.push(removed);
 await sync([a,b]);
 assert.equal(base.assets.length,2);
 assert.equal(card.items.length,2);
 assert.equal(base.skipped_assets,undefined);
});

test('the first successful import is still allowed after a rejected recording went offline',async()=>{
 const f=shoot(2),[a,b]=f.e.assets,importer=f.project.importFiles;
 f.project.importFiles=(paths,...rest)=>importer(paths.filter(path=>path!==b.path),...rest);
 const initial=await f.adapter.apply(f.e);
 assert.deepEqual(initial.readback.skipped_assets,[{asset_id:b.asset_id,reason:'import'}]);
 f.project.importFiles=importer;
 const away=await f.adapter.apply({...f.e,assets:[a],base_readback:initial.readback});
 const result=await nativeAdapter(f.ppro,{XMPMeta}).apply({...f.e,base_readback:away.readback});
 assert.equal(result.readback.assets.length,2);
 assert.equal(f.clips.length,2);
});

test('an independently imported editor master keeps its metadata, markers and transcript',async()=>{
 for(const situation of ['before discovery','after deletion','inside Media after deletion']){
  const f=fixture(),root=await f.project.getRootItem();
  const b={...f.e.assets[0],asset_id:'b',path:'/test/media/b.mp4',name:'b.mp4'};
  const removed=situation!=='before discovery';
  if(removed)f.e.assets.push(b);
  async function sync(){
   const result=await f.adapter.apply(f.e);
   f.e.base_readback=result.readback;
   f.e.operation_id+='n';
   f.e.revision++;
  }
  await sync();
  const media=f.all.find(i=>i.name==='Media');
  if(removed){media.items.pop();await sync();}
  else f.e.assets.push(b);
  const destination=situation.startsWith('inside')?media:root;
  await f.project.importFiles([b.path],false,destination);
  const editor=destination.items.at(-1);
  editor.name='Editor independent cut';
  editor.metadata=JSON.stringify({editor:'my own clip'});
  await sync();
  assert.equal(editor.name,'Editor independent cut');
  assert.deepEqual(JSON.parse(editor.metadata),{editor:'my own clip'});
  assert.equal(editor.markers.length,0);
  assert.equal(editor.transcript,'');
  if(removed)assert.deepEqual(f.e.base_readback.skipped_assets,[{asset_id:'b',reason:'missing'}]);
  else assert.equal(f.e.base_readback.assets.length,2);
 }
});

function tagFixture(){
 const f=fixture(),folder=Object.getPrototypeOf(f.all[0]);
 folder.createSetNameAction=function(name){return ()=>this.name=name;};
 async function sync(){
  const result=await f.adapter.apply(f.e);
  assert.equal(result.status,'saved');
  assert.deepEqual(result.readback.skipped_bins||[],[]);
  f.e.base_readback=JSON.parse(JSON.stringify(result.readback));
  f.e.operation_id='op'+(++f.e.revision);
  for(const clip of f.clips)clip.getParentBin=()=>f.all.find(b=>b.items?.includes(clip));
  return f.e.base_readback;
 }
 return {f,sync,tags:f.e.assets[0].tags,root:()=>f.all.find(b=>b.name==='Tags')};
}

test('legacy Search Bins move under groups, follow renames and return to Tags without re-importing',async()=>{
 const {f,sync,root,tags}=tagFixture();
 const legacy=await sync(),[ice,interview]=root().items;
 delete legacy.tag_layout;
 legacy.bins=legacy.bins.map(({name,tag_id})=>({name,tag_id}));
 Object.assign(tags[0],{group_id:'places',group_name:'Places'});
 await sync();
 const places=root().items.find(b=>b.name==='Places');
 assert.deepEqual(places.items,[ice]);
 assert.ok(root().items.includes(interview));
 Object.assign(tags[0],{group_name:'Location',name:'Glacier'});
 const current=await sync();
 assert.equal(places.name,'Location');
 assert.equal(ice.name,'Glacier');
 assert.equal(current.tag_layout.groups[0].native_id,places.getId());
 assert.equal(ice.query,token('ice'));
 assert.deepEqual(await ice.getItems(),f.clips);
 tags[0]={id:'ice',name:'Glacier'};
 await sync();
 assert.deepEqual(root().items,[interview,ice]);
 assert.equal(f.clips.length,1);
});

test('a retired tag removes only its Search Bin and empty group, absent tags remain',async()=>{
 const {f,sync,root,tags}=tagFixture();
 Object.assign(tags[0],{group_id:'places',group_name:'Places'});
 await sync();
 const [group,interview]=root().items;
 tags.length=0;
 await sync();
 assert.deepEqual(root().items,[group,interview]);
 f.e.removed_tag_ids=['ice'];
 await sync();
 assert.deepEqual(root().items,[interview]);
 assert.equal(f.clips.length,1);
});

test('editor-renamed or moved bins and additional editor items survive regrouping and deletion',async()=>{
 const {f,sync,root,tags}=tagFixture();
 Object.assign(tags[0],{group_id:'places',group_name:'Places'});
 await sync();
 const [group,interview]=root().items,ice=group.items[0];
 group.name='My places';
 ice.name='Favourite places';
 f.project.lockedAccess(()=>root().createMoveItemAction(interview,f.all[0])());
 const edit=new group.constructor('Editorial');
 group.items.push(edit);
 Object.assign(tags[0],{name:'Ice',group_name:'Locations'});
 await sync();
 assert.equal(ice.name,'Favourite places');
 assert.deepEqual(root().items,[group]);
 assert.equal(group.name,'My places');
 tags.length=0;
 f.e.removed_tag_ids=['ice','interview'];
 await sync();
 assert.deepEqual(group.items,[ice,edit]);
 assert.ok(f.all[0].items.includes(interview));
 assert.equal(f.clips.length,1);
});

test('Delete and Undo respect an editor-renamed Search Bin',async()=>{
 const {f,sync,root,tags}=tagFixture();
 await sync();
 const ice=root().items[0],tag=tags.shift();
 ice.name='Polar';
 f.e.removed_tag_ids=['ice'];
 await sync();
 tags.push(tag);
 delete f.e.removed_tag_ids;
 await sync();
 assert.equal(ice.name,'Polar');
 assert.deepEqual(root().items.filter(i=>i.query===token('ice')),[ice]);
});

test('a name-only legacy receipt cannot move a populated editor replacement',async()=>{
 const {f,sync,root,tags}=tagFixture();
 const legacy=await sync(),ice=root().items[0];
 delete legacy.tag_layout;
 legacy.bins=legacy.bins.map(({name,tag_id})=>({name,tag_id}));
 f.project.lockedAccess(()=>root().createMoveItemAction(ice,f.all[0])());
 const editor=new ice.constructor('Sea ice');
 root().items.push(editor);
 editor.items.push(new editor.constructor('Private selects'));
 Object.assign(tags[0],{name:'Glacier',group_id:'places',group_name:'Places'});
 await sync();
 assert.equal(editor.name,'Sea ice');
 assert.ok(root().items.includes(editor));
 assert.ok(f.all[0].items.includes(ice));
});

test('new group and tag collisions leave editor bins untouched even when empty',async()=>{
 const {f,sync,root,tags}=tagFixture();
 await sync();
 const places=new (root().constructor)('Places'),summer=new (root().constructor)('Summer');
 root().items.push(places,summer);
 tags.push({id:'summer',name:'Summer'},{id:'bases',name:'Bases',group_id:'places',group_name:'Places'});
 await sync();
 assert.equal(places.items.length,0);
 assert.ok(root().items.some(b=>b.name==='Summer (tag)'&&b.query===token('summer')));
 assert.ok(root().items.some(b=>b.name==='Places (group)'&&b.items[0].query===token('bases')));
 tags.splice(-2);
 f.e.removed_tag_ids=['summer','bases'];
 await sync();
 assert.deepEqual(root().items.slice(2),[places,summer]);
});

test('a lost receipt following a move, rename and delete can be replayed, then undone',async()=>{
 const {f,sync,root,tags}=tagFixture();
 await sync();
 const [ice]=root().items,tag=tags.pop();
 Object.assign(tags[0],{group_id:'places',group_name:'Places',name:'Glacier'});
 f.e.removed_tag_ids=['interview'];
 await f.adapter.apply(f.e);
 await sync();
 assert.equal(root().items.length,1);
 assert.deepEqual(root().items[0].items,[ice]);
 assert.equal(ice.name,'Glacier');
 tags.push(tag);
 delete f.e.removed_tag_ids;
 await sync();
 assert.equal(root().items.filter(b=>b.query===token('interview')).length,1);
});

test('a move to an occupied name keeps both the editor bin and the original query',async()=>{
 const {f,sync,root,tags}=tagFixture();
 Object.assign(tags[0],{group_id:'places',group_name:'Places'});
 await sync();
 const ice=root().items[0].items[0],editor=new ice.constructor('Sea ice');
 root().items.push(editor);
 tags[0]={id:'ice',name:'Sea ice'};
 await sync();
 assert.ok(root().items.includes(ice));
 assert.equal(ice.name,'Sea ice (tag)');
 assert.equal(editor.name,'Sea ice');
 f.e.removed_tag_ids=['ice'];
 tags.shift();
 await sync();
 assert.ok(root().items.includes(editor));
 assert.ok(!root().items.includes(ice));
});

test('updating clips with 200 existing Search Bins reads their Premiere IDs linearly',async()=>{
 const {f,sync,tags}=tagFixture();
 tags.push(...Array.from({length:198},(_,i)=>({id:'t'+i,name:'Tag '+i})));
 await sync();
 const folder=Object.getPrototypeOf(f.all[0]),read=folder.getId;
 let calls=0;
 folder.getId=function(){calls++;return read.call(this);};
 assert.equal((await sync()).bins.length,200);
 assert.ok(calls<3*tags.length,'Read '+calls+' Premiere item IDs');
});

test('People Search Bins combine visible and speaking clips independently of tags and mentions',async()=>{
 const {f,sync,root}=tagFixture(),a=f.e.assets[0];
 const sam={id:'ice',name:'Sam'},other={id:'ice2',name:'Sam'};
 a.visible_people=[sam];a.people=[sam];
 f.e.assets.push(
  {asset_id:'b',name:'b.mp4',path:'/test/media/b.mp4',duration:8,speakers:[sam],people:[sam]},
  {asset_id:'c',name:'c.mp4',path:'/test/media/c.mp4',duration:8,notes:[{text:'Sam'}],people:[]},
  {asset_id:'d',name:'d.mp4',path:'/test/media/d.mp4',duration:8,visible_people:[other],speakers:[other],people:[other]});
 const first=await sync(),people=f.all.find(b=>b.name==='People');
 assert.equal(first.bins.length,2);
 assert.equal(first.people_layout.people.length,2);
 assert.deepEqual(first.person_bins,first.people_layout.people);
 assert.equal(first.people_layout.root_id,people.getId());
 const [one,two]=people.items;
 assert.equal(one.name,'Sam');assert.equal(two.name,'Sam (person)');
 assert.equal(one.query,'FLPERSON_006900630065_END');
 assert.deepEqual(await one.getItems(),f.clips.slice(0,2));
 assert.deepEqual(await two.getItems(),[f.clips[3]]);
 assert.deepEqual(await root().items[0].getItems(),[f.clips[0]]);
 sam.name='Sam Chen';a.people=[];a.visible_people=[];
 await sync();
 assert.equal(one.name,'Sam Chen');
 assert.deepEqual(people.items,[one,two]);
 assert.deepEqual(await one.getItems(),[f.clips[1]]);
 f.e.assets[1].people=[];f.e.assets[1].speakers=[];
 await sync();
 assert.deepEqual(await one.getItems(),[]);
 f.e.retired_person_ids=['ice'];
 await sync();
 assert.deepEqual(people.items,[two]);
 assert.equal(root().items.length,2);
 assert.equal(f.clips.length,4);
});

test('People Search Bins survive lost receipts and respect moved, renamed or removed bins',async()=>{
 const {f,sync}=tagFixture();
 await sync(); // Older snapshot without people
 const people=f.e.assets[0].people=['Sam','Kim','Pat'].map((name,i)=>({id:'p'+i,name}));
 await f.adapter.apply(f.e); // The reply was lost after Premiere saved.
 await sync();
 const parent=f.all.find(b=>b.name==='People');
 assert.equal(parent.items.length,3);
 const [sam,kim,pat]=parent.items;
 parent.name='Cast';
 sam.name='Lead';
 f.project.lockedAccess(()=>parent.createMoveItemAction(kim,f.all[0])());
 parent.createRemoveItemAction(pat)();
 people[0].name='Samuel';
 await sync();
 assert.deepEqual(f.e.base_readback.person_bins.map(b=>b.name),['Lead']);
 assert.deepEqual(parent.items,[sam]);
 assert.equal(sam.name,'Lead');
 assert.ok(f.all[0].items.includes(kim));
 assert.equal(f.all.filter(b=>b.name==='People').length,0);
 assert.equal(f.clips.length,1);
});

test('a failed person bin leaves tag bins and other people available',async()=>{
 const {f}=tagFixture();
 const folder=Object.getPrototypeOf(f.all[0]),create=folder.createSmartBinAction;
 folder.createSmartBinAction=function(name,query){
  if(name==='Sam')throw Error('Host rejected this bin');
  return create.call(this,name,query);
 };
 f.e.assets[0].people=[{id:'sam',name:'Sam'},{id:'pat',name:'Pat'}];
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.deepEqual(result.readback.skipped_bins,[{name:'Sam',kind:'person'}]);
 assert.equal(result.readback.bins.length,2);
 assert.deepEqual(result.readback.people_layout.people.map(p=>p.name),['Pat']);
});

test('a master moved into People remains visible to sync and audit without scanning known Search Bins',async()=>{
 const {f,sync}=tagFixture();
 f.e.assets[0].people=[{id:'p',name:'Sam'}];
 await sync();
 const parent=f.all.find(b=>b.name==='People'),[search]=parent.items;
 const source=f.clips[0],from=source.getParentBin();
 f.project.lockedAccess(()=>from.createMoveItemAction(source,parent)());
 const original=search.getItems;
 let scans=0;
 search.getItems=async()=>{scans++;return original.call(search);};
 const saved=await sync();
 assert.equal(scans,0);
 assert.equal(saved.assets.length,1);
 assert.equal(source.getParentBin(),parent);
 assert.equal(f.clips.length,1);
 search.getItems=async()=>[];
 assert.equal((await f.adapter.audit()).sources.length,1);
});

test('216 inaccessible clip details recover in People and Tags after upgrade without importing or overwriting edits',async()=>{
 const f=shoot(935),transcript=fixture().e.assets[0].transcript_json;
 const tag={id:'lake',name:'Lake'},person={id:'sam',name:'Sam'};
 const first=await f.adapter.apply(f.e);
 const clips=f.clips;
 const getMarkers=f.ppro.Markers.getMarkers;
 const unreadableMarkers=new Set(clips.slice(108,162));
 f.ppro.Markers.getMarkers=async clip=>{
  if(unreadableMarkers.has(clip))throw Error('Markers temporarily unavailable');
  return getMarkers(clip);
 };
 f.ppro.Transcript.createImportTextSegmentsAction=()=>{throw Error('Transcript import failed');};
 for(const [i,clip] of clips.entries()){
  const asset=f.e.assets[i],meta=JSON.parse(clip.metadata);
  clip.getId=()=>String(i);
  if(i<54)meta.FieldLabManifest='{truncated';
  else if(i<108)delete meta.FieldLabManifest;
  else if(i>=162&&i<216)asset.transcript_json=transcript;
  else if(i>=216&&i<221)meta.FieldLabNotes='Editor note '+i;
  else if(i>=221&&i<264)clip.path='/editor/relinked/'+clip.name;
  if(i<221){
   asset.tags=[tag];asset.people=[person];asset.visible_people=[person];
   meta.EditorComment='Select '+i;
  }
  clip.metadata=JSON.stringify(meta);
 }
 const relinked=clips.slice(221,264).map(c=>c.metadata);
 const markers=clips.slice(0,221).map(c=>JSON.stringify(c.markers));
 const legacy=await f.adapter.apply({...f.e,base_readback:first.readback,operation_id:'legacy',revision:2});
 assert.equal(legacy.readback.assets.length,671);
 assert.equal(legacy.readback.skipped_assets.filter(a=>a.reason==='metadata').length,216);
 assert.equal(legacy.readback.skipped_assets.filter(a=>a.reason==='edited').length,5);
 assert.equal(legacy.readback.skipped_assets.filter(a=>a.reason==='path').length,43);
 let base=legacy.readback,imports=0;
 f.project.importFiles=async()=>{imports++;throw Error('Unexpected import');};
 for(const revision of [3,4,5]){
  // Simulate reopen, repeated sync and removal of assignments in the Library.
  if(revision===5)for(const a of f.e.assets.slice(0,220)){
   a.tags=[];a.people=[];a.visible_people=[];
  }
  const result=await nativeAdapter(f.ppro,{XMPMeta}).apply({
   ...f.e,base_readback:base,projection_version:5,operation_id:'sync-'+revision,revision
  });
  assert.equal(result.status,'saved');
  base=result.readback;
  assert.equal(base.assets.length,892);
  assert.equal(base.skipped_assets.length,43);
  assert.ok(base.skipped_assets.every(a=>a.reason==='path'));
  const rows=new Map(base.assets.map(a=>[a.asset_id,a]));
  for(let i=0;i<221;i++){
   const asset=f.e.assets[i],row=rows.get(asset.asset_id),meta=JSON.parse(clips[i].metadata);
   if(i>=162&&i<216){
    assert.equal(row.transcript_deferred,'import');
    assert.equal(row.transcript_verified,false);
    assert.ok(!row.membership_only);
   }else{
    assert.equal(row.membership_only,true,asset.asset_id);
    assert.equal(row.reason,i<216?'metadata':'edited');
   }
   assert.deepEqual(row.tags,asset.tags);
   assert.deepEqual(row.people,asset.people);
   assert.equal(meta.EditorComment,'Select '+i);
   if(i>=216)assert.equal(meta.FieldLabNotes,'Editor note '+i);
   assert.equal(JSON.stringify(clips[i].markers),markers[i]);
  }
  assert.ok(base.metadata_issues.length>0);
  assert.ok(base.metadata_issues.every(issue=>issue.asset_id&&issue.step&&issue.reason));
  for(const audit of [base.bin_membership.tag,base.bin_membership.person]){
   assert.equal(audit.expected,revision===5?1:221);
   assert.equal(audit.matched,audit.expected);
   assert.equal(audit.unexpected,0);
  }
  for(const query of [token(tag.id),token(person.id,'person')]){
   const bins=f.all.filter(item=>item.query===query);
   assert.equal(bins.length,1);
   const found=await bins[0].getItems();
   assert.deepEqual(found.map(c=>c.path),clips.slice(revision===5?220:0,221).map(c=>c.path));
  }
  assert.equal(imports,0);
  assert.equal(f.clips.length,935);
  assert.deepEqual(clips.slice(221,264).map(c=>c.metadata),relinked);
 }
});

test('post-save bin audit compares native identities, even with matching filenames and counts',async()=>{
 const f=fixture();f.e.projection_version=5;
 f.e.assets[0].people=[{id:'lee',name:'Lee'}];
 f.e.assets.push({...f.e.assets[0],asset_id:'b',path:'/test/other/a.mp4',tags:[],people:[],transcript_json:null});
 const save=f.project.save;
 f.project.save=async function(){
  const ok=await save.call(this);
  for(const [i,c] of f.clips.entries())c.getId=()=>String(i);
  // The bin initially worked, but shows the other card after saving.
  for(const bin of f.all.filter(i=>i.query&&i.name==='Lee'))bin.getItems=async()=>[f.clips[1]];
  return ok;
 };
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 const {tag,person}=result.readback.bin_membership;
 assert.deepEqual(tag,{expected:2,matched:2,missing:0,unexpected:0,unavailable:0,examples:[]});
 assert.deepEqual(person,{expected:1,matched:0,missing:1,unexpected:1,unavailable:0,examples:[
  {id:'lee',asset_id:'a',reason:'missing'},{id:'lee',asset_id:'b',reason:'unexpected'}]});
});

test('unavailable bin contents never invalidate a save or leak the host error into diagnostics',async()=>{
 const f=fixture();f.e.projection_version=5;
 const save=f.project.save;
 f.project.save=async function(){
  const ok=await save.call(this);
  f.clips[0].getId=()=> 'native-id';
  for(const bin of f.all.filter(i=>i.query&&i.name==='Interview'))
   bin.getItems=async()=>{throw Error('PRIVATE /Volumes/Card/Interview.mp4');};
  return ok;
 };
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.deepEqual(result.readback.bin_membership.tag,{expected:2,matched:1,missing:0,unexpected:0,
  unavailable:1,examples:[{id:'interview',asset_id:'a',reason:'unavailable'}]});
});

test('a field-sized bin mismatch reports every missing membership with bounded examples',async()=>{
 const f=fixture();f.e.projection_version=5;
 const first=f.e.assets[0];
 f.e.assets=Array.from({length:216},(_,i)=>({...first,asset_id:'c'+i,path:'/test/'+i+'.mp4',
  people:[{id:'lee',name:'Lee'}],tags:[],markers:[],notes:[],transcript_json:null}));
 const save=f.project.save;
 f.project.save=async function(){
  const ok=await save.call(this);
  for(const [i,c] of f.clips.entries())c.getId=()=>String(i);
  for(const bin of f.all.filter(i=>i.query))bin.getItems=async()=>[];
  return ok;
 };
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 const {person}=result.readback.bin_membership;
 assert.equal(person.expected,216);
 assert.equal(person.missing,216);
 assert.equal(person.examples.length,24);
});

test('reassigning a previously synced clip moves both Search Bin results and preserves editor corrections',async()=>{
 const f=shoot(3),a=f.e.assets[0],old={id:'old',name:'Old'},next={id:'next',name:'Next'};
 for(const asset of [a,f.e.assets[1]]){
  asset.people=[old];asset.tags=[old];
 }
 const first=await f.adapter.apply(f.e);
 const [clip,other]=f.clips;
 clip.markers[0].comments='Editor correction';
 clip.metadata=JSON.stringify({...JSON.parse(clip.metadata),FieldLabNotes:'Preferred take'});
 a.people=[next];a.tags=[next];
 let base=first.readback;
 for(const revision of [2,3]){
  const result=await f.adapter.apply({...f.e,projection_version:5,revision,operation_id:'move'+revision,base_readback:base});
  base=result.readback;
  assert.equal(result.status,'saved');
  assert.equal(base.assets.find(r=>r.asset_id===a.asset_id).membership_only,true);
  assert.equal(clip.markers[0].comments,'Editor correction');
  assert.equal(clip.markers.length,1);
  assert.equal(JSON.parse(clip.metadata).FieldLabNotes,'Preferred take');
  for(const kind of ['person','tag']){
   for(const [id,expected] of [[old.id,other],[next.id,clip]]){
    const bins=f.all.filter(item=>item.query===token(id,kind));
    assert.equal(bins.length,1);
    const found=await bins[0].getItems();
    assert.deepEqual(found.map(c=>c.path),[expected.path]);
   }
  }
 }
});

test('a saved but unmarked import rejoins search bins only at its original, unambiguous path',async()=>{
 const f=shoot(4),saved=await f.adapter.apply(f.e);
 const [recover,moved,ambiguous]=f.clips;
 const packet=JSON.stringify({EditorComment:'Retain this edit'});
 for(const clip of [recover,moved,ambiguous])clip.metadata=packet;
 moved.path='/editor/different-card/'+moved.name;
 await f.project.importFiles([ambiguous.path],true,f.all.find(folder=>folder.items?.includes(ambiguous)),false);
 const expectedClips=f.clips.length;
 const base={
  native_project_guid:saved.readback.native_project_guid,
  assets:saved.readback.assets.slice(3),
  skipped_assets:f.e.assets.slice(0,3).map(({asset_id})=>({asset_id,reason:'metadata'})),
  prior_paths:Object.fromEntries(f.e.assets.map(a=>[a.asset_id,a.path]))
 };
 for(const a of f.e.assets.slice(0,3)){
  a.tags=[{id:'hut',name:'Hut'}];a.people=[{id:'kim',name:'Kim'}];
 }
 const result=await f.adapter.apply({...f.e,projection_version:5,revision:2,operation_id:'recover',base_readback:base});
 assert.equal(result.status,'saved');
 assert.equal(result.readback.assets.find(a=>a.asset_id==='a_0').membership_only,true);
 assert.deepEqual(result.readback.skipped_assets.map(a=>a.asset_id).sort(),['a_1','a_2']);
 const meta=JSON.parse(recover.metadata);
 assert.equal(meta.EditorComment,'Retain this edit');
 assert.equal(meta.FieldLabTagIds,token('hut'));
 assert.equal(meta.FieldLabPersonIds,token('kim','person'));
 assert.equal(meta.FieldLabAssetId,'a_0');
 assert.equal(moved.metadata,packet);
 assert.equal(ambiguous.metadata,packet);
 assert.equal(f.clips.length,expectedClips);
});

test('a prior unmarked import waits for metadata propagation and takes full notes on a subsequent sync',async()=>{
 const f=shoot(1),a=f.e.assets[0];
 a.markers=[];
 const saved=await f.adapter.apply(f.e);
 const clip=f.clips[0];
 clip.metadata='{}';
 a.tags=[{id:'hut',name:'Hut'}];
 const read=f.ppro.Metadata.getProjectMetadata;
 let stale=2;
 f.ppro.Metadata.getProjectMetadata=async item=>{
  if(item===clip&&clip.metadata.includes('FieldLabTagIds')&&stale>0){stale--;return '{}';}
  return read(item);
 };
 const op={...f.e,projection_version:5,revision:2,operation_id:'repair',base_readback:saved.readback};
 const result=await f.adapter.apply(op);
 assert.equal(stale,0);
 assert.equal(result.readback.assets[0].membership_only,true);
 a.notes=[{id:'editor',text:'New field note',start:null}];
 const next=await f.adapter.apply({...op,revision:3,operation_id:'followup',base_readback:result.readback});
 assert.equal(next.readback.assets[0].membership_only,undefined);
 assert.match(JSON.parse(clip.metadata).FieldLabNotes,/New field note/);
});

test('Premiere may finish updating only some Search Bins after save',async()=>{
 const f=fixture();f.e.projection_version=5;
 f.e.assets[0].people=[{id:'lee',name:'Lee'}];
 const reads={},save=f.project.save;
 f.project.save=async function(){
  const ok=await save.call(this);
  f.clips[0].getId=()=> 'native-id';
  for(const bin of f.all.filter(i=>i.query)){
   const original=bin.getItems.bind(bin);
   reads[bin.name]=0;
   bin.getItems=async()=>{
    const n=++reads[bin.name];
    if(bin.name==='Lee'){
     const parent=f.all.find(i=>i.items?.includes(bin));
     const fresh=Object.create(bin);
     fresh.getId=()=>bin.getId();
     fresh.getItems=async()=>{reads.Lee++;return original();};
     parent.items[parent.items.indexOf(bin)]=fresh;
     return [];
    }
    if(n===1&&bin.name==='Interview')return [];
    return original();
   };
  }
  return ok;
 };
 const result=await f.adapter.apply(f.e);
 assert.equal(result.status,'saved');
 assert.equal(reads.Interview,2);
 assert.equal(reads.Lee,2);
 assert.equal(Object.values(reads).filter(n=>n===1).length,1);
 const {tag,person}=result.readback.bin_membership;
 assert.equal(tag.matched,2);
 assert.equal(person.matched,1);
 assert.deepEqual([...tag.examples,...person.examples],[]);
});

test('a metadata skip alone does not establish ownership of a manually imported master',async()=>{
 const f=shoot(2),saved=await f.adapter.apply(f.e);
 const clip=f.clips[0],original=JSON.stringify({EditorComment:'My import'});
 clip.metadata=original;
 f.e.assets[0].tags=[{id:'camp',name:'Camp'}];
 const base={native_project_guid:saved.readback.native_project_guid,assets:saved.readback.assets.slice(1),
  skipped_assets:[{asset_id:'a_0',reason:'metadata'}]};
 const result=await f.adapter.apply({...f.e,projection_version:5,revision:2,operation_id:'retry',base_readback:base});
 assert.equal(clip.metadata,original);
 assert.equal(result.readback.skipped_assets[0].reason,'owner');
 assert.equal(f.clips.length,2);
});

test('People and Tags reach every assigned master before the first transcript read, including delayed analysis and existing edits',async()=>{
 const f=shoot(225);
 const saved=await f.adapter.apply({...f.e,projection_version:5});
 const person={id:'person_'+'e'.repeat(32),name:'Kim'};
 const tag={id:'tag_'+'d'.repeat(32),name:'Field work'};
 const transcript=fixture().e.assets[0].transcript_json;
 const old=f.clips;
 for(const [i,clip] of old.entries()){
  clip.getId=()=>String(i);
  const asset=f.e.assets[i];
  asset.people=i<66?[person]:[];
  asset.tags=[tag];asset.transcript_json=transcript;
 }
 old[10].markers[0].name='Editor selected';
 old[26].transcript='edited words';
 let observed;
 f.ppro.Transcript.exportToJSON=async clip=>{
  observed??=old.filter((c,i)=>{
   const m=JSON.parse(c.metadata);
   return m.FieldLabTagIds===token(tag.id)&&(i>=66||m.FieldLabPersonIds===token(person.id,'person'));
  }).length;
  if(!clip.transcript||clip===old[26])throw Error('Cannot read transcript');
  return clip.transcript;
 };
 const op={...f.e,base_readback:saved.readback,projection_version:5,revision:2,operation_id:'reopen'};
 const result=await f.adapter.apply(op);
 assert.equal(observed,225);
 assert.equal(result.status,'saved');
 assert.equal(result.readback.bin_membership.person.matched,66);
 assert.equal(result.readback.bin_membership.tag.matched,225);
 assert.equal(old[10].markers[0].name,'Editor selected');
 assert.equal(old[26].transcript,'edited words');
 assert.equal(f.transcriptImports.length,0);
 assert.equal(result.readback.assets.length,225);
 // A host without hasTranscript() cannot distinguish a blank clip from
 // an inaccessible transcript. Preserve the words but deliver other fields.
 for(const row of result.readback.assets){
  if(row.asset_id==='a_10')assert.equal(row.membership_only,true);
  else{
   assert.equal(row.transcript_deferred,'unreadable');
   assert.equal(row.transcript_verified,false);
   assert.ok(!row.membership_only);
  }
 }
});

test('interrupted search-first repair resumes without duplicate masters or writes to editor-owned fields',async()=>{
 const f=shoot(26);
 const first=await f.adapter.apply(f.e);
 const clips=f.clips;
 for(const [i,c] of clips.entries()){
  c.getId=()=>String(i);
  c.metadata=JSON.stringify({...JSON.parse(c.metadata),EditorNote:'Keep me'});
  f.e.assets[i].people=[{id:'person_17',name:'Sam'}];
 }
 const op={...f.e,projection_version:5,revision:2,operation_id:'repair',base_readback:first.readback};
 await assert.rejects(f.adapter.apply(op,(stage,count)=>{
  if(stage==='tags'&&count===24)throw Error('interrupted');
 }),/interrupted/);
 assert.equal(clips.filter(c=>JSON.parse(c.metadata).FieldLabPersonIds).length,24);
 const second=await nativeAdapter(f.ppro,{XMPMeta}).apply(op);
 assert.equal(second.status,'saved');
 assert.equal(second.readback.bin_membership.person.matched,26);
 assert.equal(f.clips.length,26);
 assert.ok(clips.every(c=>JSON.parse(c.metadata).EditorNote==='Keep me'));
 assert.equal(f.all.filter(c=>c.query===token('person_17','person')).length,1);
});

test('an unrelated edit and a new card leave rejected media alone until Update Premiere',async()=>{
 const f=shoot(3),[a,b,c]=f.e.assets,importer=f.project.importFiles,calls=[];
 f.project.importFiles=async(paths,...rest)=>{
  calls.push(...paths);
  return importer(paths.filter(p=>p!==b.path),...rest);
 };
 const first=await f.adapter.apply({...f.e,assets:[a,b]});
 assert.deepEqual(first.readback.skipped_assets,[{asset_id:b.asset_id,reason:'import'}]);
 calls.length=0;
 f.project.importFiles=async(paths,...rest)=>{calls.push(...paths);return importer(paths,...rest);};
 let base=first.readback;
 for(let i=0;i<3;i++){
  const result=await f.adapter.apply({...f.e,assets:[{...a,notes:[{id:'take',text:'Take '+i}]},b,c],base_readback:base,deferred_imports:[b.asset_id]});
  base=result.readback;
  assert.deepEqual(base.skipped_assets,first.readback.skipped_assets);
  assert.equal(base.assets.length,2);
 }
 assert.deepEqual(calls,[c.path]);
 const done=await f.adapter.apply({...f.e,base_readback:base});
 assert.deepEqual(calls,[c.path,b.path]);
 assert.equal(done.readback.assets.length,3);
 assert.equal(done.readback.skipped_assets,undefined);
});
test('all deferred imports stay retryable without opening the importer',async()=>{
 const f=shoot(1),a=f.e.assets[0];
 let calls=0;
 f.project.importFiles=()=>{calls++;return false;};
 const first=await f.adapter.apply(f.e);
 const second=await f.adapter.apply({...f.e,base_readback:first.readback,deferred_imports:[a.asset_id]});
 assert.equal(calls,1);
 assert.equal(second.status,'unchanged');
 assert.deepEqual(second.readback.skipped_assets,[{asset_id:a.asset_id,reason:'import'}]);
});

test('reopen 1000 masters with only 118/585 Tags and 0/186 People in the index, then sync twice',async()=>{
 const f=shoot(1000);
 f.e.projection_version=5;
 const tags=Array.from({length:40},(_,i)=>({id:'tag_'+String(i).padStart(32,'0'),name:'Location '+i}));
 const people=Array.from({length:20},(_,i)=>({id:'person_'+String(i).padStart(32,'0'),name:'Person '+i}));
 const assignments=new Map();
 function assign(query,i){
  if(!assignments.has(query))assignments.set(query,[]);
  assignments.get(query).push(i);
 }
 for(const [i,a] of f.e.assets.entries()){
  a.tags=i<385?[tags[i%40]]:[];
  if(i<200)a.tags.push(tags[(i+11)%40]);
  a.people=i>=300&&i<486?[people[i%20]]:[];
  for(const t of a.tags)assign(token(t.id),i);
  for(const p of a.people)assign(token(p.id,'person'),i);
 }
 const initial=await f.adapter.apply(f.e);
 assert.equal(initial.status,'saved');
 const clips=f.clips;
 for(const [i,c] of clips.entries())c.getId=()=>String(i);
 clips[315].markers[0].name='Editor pick';
 clips[315].metadata=JSON.stringify({...JSON.parse(clips[315].metadata),EditorComment:'Keep this cut'});
 const before=clips.map(c=>JSON.parse(c.metadata));
 // Saved project metadata is correct, but native Search Bins only show
 // the first card's tags. Leave them in place until native index recovery.
 const bins=f.all.filter(item=>item.query);
 const indexed=new Map(clips.map((c,i)=>[c,new Set(i<59?['FieldLabTagIds']:[])]));
 for(const bin of bins){
  const rows=bin.getItems.bind(bin);
  const field=bin.query.startsWith('FLPERSON_')?'FieldLabPersonIds':'FieldLabTagIds';
  bin.getItems=async()=>(await rows()).filter(c=>indexed.get(c).has(field));
 }
 const write=f.ppro.Metadata.createSetProjectMetadataAction;
 const touched=new Set();
 f.ppro.Metadata.createSetProjectMetadataAction=(clip,packet,fields)=>()=>{
  write(clip,packet,fields)();
  touched.add(clip);
  for(const field of fields)indexed.get(clip).add(field);
 };
 let base=initial.readback;
 for(const revision of [2,3]){
  const result=await nativeAdapter(f.ppro,{XMPMeta}).apply({...f.e,revision,operation_id:'repair-'+revision,base_readback:base});
  assert.equal(result.status,'saved');
  base=result.readback;
  assert.equal(touched.size,0);
  assert.equal(base.bin_membership.tag.matched,revision===2?118:585);
  assert.equal(base.bin_membership.person.matched,revision===2?0:186);
  if(revision===2){
   assert.equal(base.search_repair.refreshed,0);
   // Model the separate, editor-requested index rebuild before reopening.
   for(const fields of indexed.values())for(const key of ['FieldLabTagIds','FieldLabPersonIds'])fields.add(key);
  }
  assert.deepEqual(f.all.filter(item=>item.query),bins);
  assert.equal(f.clips.length,1000);
  for(const bin of bins)assert.deepEqual((await bin.getItems()).map(c=>Number(c.getId())),assignments.get(bin.query));
  assert.equal(clips[315].markers[0].name,'Editor pick');
  assert.deepEqual(clips.map(c=>JSON.parse(c.metadata)),before);
 }
});

test('one lagging bin does not keep retrying or rewrite offline, unreadable and healthy neighbours',async()=>{
 const f=shoot(4);
 f.e.projection_version=5;
 for(const [i,a] of f.e.assets.entries())a.tags=[{id:'t'+i,name:'Label '+i}];
 const initial=await f.adapter.apply(f.e);
 const clips=f.clips;
 for(const [i,c] of clips.entries())c.getId=()=>String(i);
 const [stuck,offline]=clips;
 const bin=i=>f.all.find(b=>b.query===token('t'+i));
 bin(0).getItems=bin(1).getItems=async()=>[];
 offline.isOffline=async()=>true;
 bin(2).getItems=async()=>{throw Error('Search unavailable');};
 const writes=[];
 const write=f.ppro.Metadata.createSetProjectMetadataAction;
 f.ppro.Metadata.createSetProjectMetadataAction=(clip,packet,fields)=>()=>{
  writes.push(clip);
  write(clip,packet,fields)();
 };
 const result=await nativeAdapter(f.ppro,{XMPMeta}).apply({...f.e,revision:2,operation_id:'retry',base_readback:initial.readback});
 assert.equal(result.status,'saved');
 const {tag}=result.readback.bin_membership;
 assert.equal(tag.matched,1);
 assert.equal(tag.expected,4);
 assert.equal(tag.missing+tag.unavailable,3);
 assert.ok(tag.examples.some(e=>e.asset_id==='a_2'&&e.reason==='unavailable'));
 assert.ok(writes.length>0&&writes.length<=2);
 assert.ok(writes.every(c=>c===stuck));
 assert.equal(result.readback.search_repair.refreshed,1);
 writes.length=0;
 const again=await f.adapter.apply({...f.e,revision:3,operation_id:'later',base_readback:result.readback});
 assert.equal(again.status,'saved');
 assert.equal(again.readback.search_repair.attempted,0);
 assert.equal(writes.length,0);
 const manual=await f.adapter.apply({...f.e,revision:4,operation_id:'manual',retry_imports:true,base_readback:again.readback});
 assert.equal(manual.readback.search_repair.refreshed,1);
 assert.deepEqual(writes,[stuck]);
});

test('a failed save after index repair can be retried without importing clips or markers twice',async()=>{
 const f=shoot(1);
 f.e.projection_version=5;
 f.e.assets[0].people=[{id:'lee',name:'Lee'}];
 const initial=await f.adapter.apply(f.e);
 const clip=f.clips[0],bin=f.all.find(i=>i.query);
 clip.getId=()=> 'native-1';
 const read=bin.getItems.bind(bin);
 let notified=false;
 bin.getItems=async()=>notified?read():[];
 const write=f.ppro.Metadata.createSetProjectMetadataAction;
 f.ppro.Metadata.createSetProjectMetadataAction=(item,packet,fields)=>()=>{
  write(item,packet,fields)();
  if(fields.includes('FieldLabPersonIds'))notified=true;
 };
 const save=f.project.save;
 f.project.save=async()=>notified?false:save.call(f.project);
 const retry={...f.e,revision:2,operation_id:'update',base_readback:initial.readback};
 const partial=await nativeAdapter(f.ppro,{XMPMeta}).apply(retry);
 assert.equal(partial.status,'applied');
 f.project.save=save;
 const resumed=await nativeAdapter(f.ppro,{XMPMeta}).apply(retry);
 assert.equal(resumed.status,'saved');
 assert.equal(resumed.readback.bin_membership.person.matched,1);
 assert.equal(f.clips.length,1);
 assert.equal(clip.markers.length,1);
 assert.deepEqual(f.all.filter(i=>i.query),[bin]);
});

test('Premiere refusing empty XMP strings still clears last Tag and Person, reopens and restores them independently',async()=>{
 const f=shoot(4),tag={id:'hut',name:'Hut'},person={id:'lee',name:'Lee'};
 f.e.projection_version=5;
 for(const a of f.e.assets){
  a.tags=[tag];
  a.people=a.visible_people=[person];
 }
 const initial=await f.adapter.apply(f.e);
 assert.equal(initial.status,'saved');
 const clips=f.clips;
 for(const [i,c] of clips.entries())c.getId=()=>String(i);
 const write=f.ppro.Metadata.createSetProjectMetadataAction;
 let writes=0;
 f.ppro.Metadata.createSetProjectMetadataAction=(clip,packet,fields)=>{
  const old=JSON.parse(clip.metadata),next=JSON.parse(packet);
  if(fields.some(key=>old[key]&&next[key]===''))throw Error('Cannot clear populated text');
  writes++;
  return write(clip,packet,fields);
 };
 let base=initial.readback;
 for(const revision of [2,3,4]){
  writes=0;
  const restore=revision===4;
  for(const [i,a] of f.e.assets.entries()){
   a.tags=restore||i>=2?[tag]:[];
   a.people=a.visible_people=restore||i%2?[person]:[];
  }
  const result=await nativeAdapter(f.ppro,{XMPMeta}).apply({...f.e,revision,operation_id:'clear-'+revision,base_readback:base});
  assert.equal(result.status,'saved');
  base=result.readback;
  assert.equal(base.assets.length,4);
  assert.ok(!base.metadata_issues?.length);
  if(revision===3)assert.equal(writes,0);
  for(const [kind,entry,indices] of [['tag',tag,[2,3]],['person',person,[1,3]]]){
   const expected=restore?[0,1,2,3]:indices;
   const bins=f.all.filter(b=>b.query===token(entry.id,kind));
   assert.equal(bins.length,1);
   assert.deepEqual((await bins[0].getItems()).map(c=>Number(c.getId())),expected);
   assert.equal(base.bin_membership[kind].matched,expected.length);
   assert.equal(base.bin_membership[kind].unexpected,0);
   const [ids,label]=kind==='tag'?['FieldLabTagIds','FieldLabTags']:['FieldLabPersonIds','FieldLabVisiblePeople'];
   for(const [i,clip] of clips.entries()){
    const meta=JSON.parse(clip.metadata),fields=JSON.parse(meta.FieldLabManifest).fields;
    assert.equal(meta[ids],expected.includes(i)?token(entry.id,kind):'\u200B');
    assert.equal(meta[label],expected.includes(i)?entry.name:'\u200B');
    assert.equal(fields[ids],expected.includes(i)?token(entry.id,kind):'');
    assert.equal(fields[label],expected.includes(i)?entry.name:'');
   }
  }
 }
});

function transcriptFor(i){
 const words=fixture().e.assets[0].transcript_json;
 words.segments[0].words[0].text='Interview '+i;
 return words;
}

test('156 transcripts arriving after 1000 clips reach the right masters once, including after reopen',async()=>{
 const f=shoot(1000);
 f.e.projection_version=5;
 // Simulate Premiere 27. A blank master has no transcript to export.
 const api=f.ppro.Transcript;
 api.hasTranscript=clip=>!!clip.transcript;
 api.exportToJSON=async clip=>{
  if(!clip.transcript)throw Error('Nothing to export');
  return clip.transcript;
 };
 for(const [i,a] of f.e.assets.entries()){
  if(i%4===0)a.transcript_json=transcriptFor(i);
  if(i%4===1&&i<124)a.tags=[{id:'interview',name:'Interview'}];
 }
 const initial=await f.adapter.apply(f.e);
 assert.equal(initial.status,'saved');
 assert.equal(f.transcriptImports.length,250);
 const clips=f.clips;
 for(const [i,c] of clips.entries()){
  c.getId=()=>String(i);
  if(i%4===1&&i<624)f.e.assets[i].transcript_json=transcriptFor(i);
 }
 const expected=f.e.assets.filter(a=>a.transcript_json);
 assert.equal(expected.length,406);
 let base=initial.readback;
 for(const revision of [2,3]){
  const result=await nativeAdapter(f.ppro,{XMPMeta}).apply({...f.e,revision,operation_id:'late-'+revision,base_readback:base});
  assert.equal(result.status,'saved');
  base=result.readback;
  assert.equal(base.assets.length,1000);
  assert.equal(base.bin_membership.tag.matched,31);
  assert.equal(base.assets.filter(a=>a.transcript_verified).length,406);
  assert.equal(base.transcript_repair,true);
  assert.equal(base.transcript_counts.verified,406);
  assert.equal(base.transcript_counts.imported,revision===2?156:0);
  assert.equal(base.transcript_counts.unreadable,0);
  assert.equal(f.transcriptImports.length,406);
  assert.equal(new Set(f.transcriptImports).size,406);
  const byId=new Map(base.assets.map(a=>[a.asset_id,a]));
  for(const asset of expected){
   const row=byId.get(asset.asset_id);
   assert.equal(row.transcript_verified,true);
   assert.equal(row.transcript_summary.first_text,asset.transcript_json.segments[0].words[0].text);
  }
 }
});

test('late words never replace corrections or deletions and do not block independent notes or markers',async()=>{
 const f=shoot(5);
 f.e.projection_version=5;
 const api=f.ppro.Transcript;
 api.hasTranscript=clip=>!!clip.transcript;
 f.e.assets[0].transcript_json=transcriptFor(0);
 f.e.assets[1].transcript_json=transcriptFor(1);
 const initial=await f.adapter.apply(f.e);
 const clips=f.clips;
 clips[0].transcript=JSON.stringify(transcriptFor('editor replacement'));
 clips[1].transcript='';
 clips[2].transcript=JSON.stringify(transcriptFor('existing editor words'));
 clips[3].transcript=JSON.stringify(transcriptFor('inaccessible editor words'));
 const before=clips.map(c=>c.transcript);
 api.exportToJSON=async clip=>{
  if(clip===clips[3]||!clip.transcript)throw Error('Unavailable');
  return clip.transcript;
 };
 let base=initial.readback;
 for(const revision of [2,3]){
  for(const [i,a] of f.e.assets.entries()){
   a.notes=[{text:'Note '+revision,start:null}];
   a.markers=[{...a.markers[0],name:'Select '+revision}];
   a.transcript_json=transcriptFor('new '+i);
  }
  const result=await nativeAdapter(f.ppro,{XMPMeta}).apply({...f.e,revision,operation_id:'mixed-'+revision,base_readback:base});
  assert.equal(result.status,'saved');
  base=result.readback;
  assert.equal(base.assets.length,5);
  const rows=new Map(base.assets.map(a=>[a.asset_id,a]));
  for(const [i,reason] of ['edited','missing','edited','unreadable'].entries()){
   const row=rows.get('a_'+i);
   assert.equal(row.transcript_deferred,reason);
   assert.equal(row.transcript_verified,false);
   assert.equal(clips[i].transcript,before[i]);
   assert.equal(JSON.parse(clips[i].metadata).FieldLabNotes,'Note '+revision);
   assert.deepEqual(clips[i].markers.map(m=>m.name),['Select '+revision]);
  }
  assert.equal(rows.get('a_4').transcript_verified,true);
  assert.deepEqual(f.transcriptImports.map(c=>c.path),[clips[0].path,clips[1].path,clips[4].path]);
 }
});

test('a rejected camera transcript leaves its timed note and synced take with four mics available',async()=>{
 const f=syncFixture();
 f.e.projection_version=5;
 const {transcript_json}=f.e.assets[0];
 f.e.assets[0].transcript_json=null;
 const {synced_takes,...first}=f.e;
 const saved=await f.adapter.apply(first);
 const camera=f.clips.find(c=>c.path===f.e.assets[0].path);
 f.e.assets[0].transcript_json=transcript_json;
 f.e.assets[0].markers[0].name='New select';
 f.ppro.Transcript.hasTranscript=clip=>!!clip.transcript;
 const original=f.ppro.Transcript.createImportTextSegmentsAction;
 f.ppro.Transcript.createImportTextSegmentsAction=()=>{throw Error('Import refused');};
 const result=await f.adapter.apply({...f.e,base_readback:saved.readback,revision:2,operation_id:'late-take'});
 assert.equal(result.status,'saved');
 const row=result.readback.assets.find(a=>a.asset_id==='a');
 assert.equal(row.transcript_deferred,'import');
 assert.equal(row.transcript_verified,false);
 assert.deepEqual(camera.markers.map(m=>m.name),['New select']);
 assert.equal(result.readback.synced_takes[0].id,synced_takes[0].id);
 assert.equal(result.readback.synced_takes[0].mics.length,4);
 f.ppro.Transcript.createImportTextSegmentsAction=original;
 const retry=await nativeAdapter(f.ppro,{XMPMeta}).apply({...f.e,base_readback:result.readback,revision:3,operation_id:'retry-take'});
 assert.equal(retry.status,'saved');
 assert.equal(retry.readback.assets.find(a=>a.asset_id==='a').transcript_verified,true);
 assert.equal(f.transcriptImports.length,1);
 assert.equal((await f.project.getSequences()).length,1);
 assert.deepEqual(camera.markers.map(m=>m.name),['New select']);
});

test('an interrupted transcript confirmation reconciles after reopen without a second import or loss of corrections',async()=>{
 const f=shoot(2);
 f.e.projection_version=5;
 f.ppro.Transcript.hasTranscript=clip=>!!clip.transcript;
 const initial=await f.adapter.apply(f.e);
 const clips=f.clips;
 const write=f.ppro.Metadata.createSetProjectMetadataAction;
 f.ppro.Metadata.createSetProjectMetadataAction=(clip,packet,fields)=>{
  const manifest=JSON.parse(JSON.parse(packet).FieldLabManifest);
  if(manifest.transcript_imported&&!manifest.transcript_pending)throw Error('Confirmation unavailable');
  return write(clip,packet,fields);
 };
 for(const [i,a] of f.e.assets.entries()){
  a.transcript_json=transcriptFor(i);
  a.notes=[{text:'Keep after interruption',start:null}];
 }
 const partial=await f.adapter.apply({...f.e,revision:2,operation_id:'partial',base_readback:initial.readback});
 assert.equal(partial.status,'saved');
 assert.equal(partial.readback.transcript_counts.verify,2);
 for(const row of partial.readback.assets){
  assert.equal(row.transcript_verified,false);
  assert.equal(row.transcript_deferred,'verify');
 }
 f.ppro.Metadata.createSetProjectMetadataAction=write;
 const corrected=JSON.stringify(transcriptFor('human edit'));
 clips[1].transcript=corrected;
 const retry=await nativeAdapter(f.ppro,{XMPMeta}).apply({...f.e,revision:3,operation_id:'resume',base_readback:partial.readback});
 assert.equal(retry.status,'saved');
 const rows=new Map(retry.readback.assets.map(a=>[a.asset_id,a]));
 assert.equal(rows.get('a_0').transcript_verified,true);
 assert.equal(rows.get('a_1').transcript_verified,false);
 assert.equal(rows.get('a_1').transcript_deferred,'verify');
 assert.equal(clips[1].transcript,corrected);
 assert.equal(f.transcriptImports.length,2);
 for(const clip of clips)assert.equal(JSON.parse(clip.metadata).FieldLabNotes,'Keep after interruption');
});

test('deleting a Premiere-authored transcript before or after late Library delivery leaves it empty',async()=>{
 const f=shoot(2);
 f.e.projection_version=5;
 f.ppro.Transcript.hasTranscript=clip=>!!clip.transcript;
 const initial=await f.adapter.apply(f.e);
 const clips=f.clips;
 const human=JSON.stringify(transcriptFor('editor original'));
 for(const clip of clips)clip.transcript=human;
 // Only the first clip has new Library words on this pass. The other
 // already has an editor transcript when Field Lab saves a new note.
 f.e.assets[0].transcript_json=transcriptFor(0);
 f.e.assets[1].notes=[{text:'Editor pick',start:null}];
 const seen=await f.adapter.apply({...f.e,revision:2,operation_id:'seen',base_readback:initial.readback});
 assert.equal(seen.status,'saved');
 assert.ok(clips.every(c=>c.transcript===human));
 for(const clip of clips)clip.transcript='';
 let base=seen.readback;
 for(const revision of [3,4]){
  for(const [i,a] of f.e.assets.entries()){
   a.transcript_json=transcriptFor(i);
   a.notes=[{text:'Later note '+revision,start:null}];
  }
  const result=await nativeAdapter(f.ppro,{XMPMeta}).apply({...f.e,revision,operation_id:'later-'+revision,base_readback:base});
  assert.equal(result.status,'saved');
  base=result.readback;
  assert.equal(base.assets.length,2);
  assert.equal(f.transcriptImports.length,0);
  for(const clip of clips){
   assert.equal(clip.transcript,'');
   assert.equal(JSON.parse(clip.metadata).FieldLabNotes,'Later note '+revision);
  }
 }
});

test('a reassignment persists the observed member rather than the previous same-size result',async()=>{
 const f=shoot(2),tag={id:'snow',name:'Snow'};
 f.e.projection_version=5;
 const [a,b]=f.e.assets;
 a.tags=[tag];b.tags=[];
 const initial=await f.adapter.apply(f.e);
 const [one,two]=f.clips;
 one.getId=()=> 'one';two.getId=()=> 'two';
 const bin=f.all.find(i=>i.query===token(tag.id));
 let indexed=one,persisted=one;
 bin.getItems=async()=>{indexed=two;return [indexed];};
 f.project.save=async()=>{persisted=indexed;return true;};
 a.tags=[];b.tags=[tag];
 const updated=await f.adapter.apply({...f.e,operation_id:'switch',revision:2,base_readback:initial.readback});
 assert.equal(updated.readback.bin_membership.tag.matched,1);
 assert.equal(persisted.getId(),'two');
});

test('a separate unreadable bin cannot prevent saving a reassignment that settles during save',async()=>{
 const f=shoot(3),snow={id:'snow',name:'Snow'},other={id:'other',name:'Other'};
 f.e.projection_version=5;
 const [a,b,c]=f.e.assets;
 a.tags=[snow];c.tags=[other];
 const initial=await f.adapter.apply(f.e);
 const [one,two,three]=f.clips;
 one.getId=()=> 'one';two.getId=()=> 'two';three.getId=()=> 'three';
 let indexed=one,persisted=one;
 f.all.find(i=>i.query===token(snow.id)).getItems=async()=>[indexed];
 f.all.find(i=>i.query===token(other.id)).getItems=async()=>{throw Error('unavailable');};
 // Save serializes the old result before Premiere makes the new one visible.
 f.project.save=async()=>{persisted=indexed;indexed=two;return true;};
 a.tags=[];b.tags=[snow];
 const updated=await f.adapter.apply({...f.e,operation_id:'late-switch',revision:2,base_readback:initial.readback});
 assert.equal(updated.status,'saved');
 assert.equal(updated.readback.bin_membership.tag.matched,1);
 assert.equal(updated.readback.bin_membership.tag.unavailable,1);
 assert.equal(persisted.getId(),'two');
});
