'use strict';
const BUILD_ID='commands-cf2b90eaad91';
// Bounded native navigation/selects. This path never refreshes source metadata.
const {stable}=require('./native-values.js');
function commandAdapter(ppro,helpers){
 const {metadata,metaAction,transact,ensureBin,castClip,castFolder,projectItem}=helpers;
 const tick=seconds=>ppro.TickTime.createWithSeconds(seconds);
 const close=(a,b)=>Math.abs(a-b)<0.05;
 async function walk(folder){const found=[];for(const item of await folder.getItems()){found.push(item);const child=castFolder(item);if(child)found.push(...await walk(child));}return found;}
 async function layout(sequence){const rows=[];for(const [kind,count,get]of [['video','getVideoTrackCount','getVideoTrack'],['audio','getAudioTrackCount','getAudioTrack']]){for(let track=0;track<await sequence[count]();track++){const nativeTrack=await sequence[get](track);for(const item of nativeTrack.getTrackItems(1,false)){const source=castClip(await item.getProjectItem());if(!source)continue;rows.push({kind,track,path:await source.getMediaFilePath(),start:(await item.getStartTime()).seconds,end:(await item.getEndTime()).seconds,source_start:(await item.getInPoint()).seconds,source_end:(await item.getOutPoint()).seconds,item});}}}return rows;}
 function plain(rows){return rows.map(({item,...row})=>row).sort((a,b)=>a.kind.localeCompare(b.kind)||a.track-b.track||a.start-b.start);}
 function sameLayout(actual,expected){const a=plain(actual),b=plain(expected);return a.length===b.length&&a.every((r,i)=>r.kind===b[i].kind&&r.track===b[i].track&&r.path===b[i].path&&['start','end','source_start','source_end'].every(k=>close(r[k],b[i][k])));}
 async function execute(project,e){const command=e.command;if(!command||!['reveal','selects'].includes(command.kind)||!Array.isArray(command.ranges)||!command.ranges.length||command.ranges.length>200||(command.kind==='reveal'&&command.ranges.length!==1))throw Error('Invalid native command');const assets=new Map(e.assets.map(a=>[a.asset_id,a]));for(const r of command.ranges){const a=assets.get(r.asset_id);if(!a||!Number.isFinite(r.start)||!Number.isFinite(r.end)||r.start<0||r.end<=r.start||r.end>a.duration+0.001)throw Error('Invalid native source range');}
 const root=await project.getRootItem();const managedItem=(await root.getItems()).find(i=>i.name==='Field Lab'),managed=managedItem&&castFolder(managedItem);if(!managed)throw Error('Sync this project before opening results');const mediaItem=(await managed.getItems()).find(i=>i.name==='Media'),media=mediaItem&&castFolder(mediaItem);if(!media)throw Error('The native source library is missing');const nativeAssets=new Map();for(const item of await walk(media)){const clip=castClip(item);if(!clip)continue;const m=await metadata(clip);if(m.read('FieldLabProjectId')!==e.project_id)continue;const id=m.read('FieldLabAssetId');if(nativeAssets.has(id))throw Error('Ambiguous native asset identity');nativeAssets.set(id,clip);}for(const range of command.ranges){const clip=nativeAssets.get(range.asset_id);if(!clip||await clip.getMediaFilePath()!==assets.get(range.asset_id).path)throw Error('The native source item is missing or changed');}
 const report={assets:e.assets.map(a=>({asset_id:a.asset_id,path:a.path})),native_project_guid:String(project.guid),command};
 if(command.kind==='reveal'&&helpers.sourceSeek!==false&&typeof ppro.SourceMonitor.setPosition==='function'){const range=command.ranges[0];if(!await ppro.SourceMonitor.openProjectItem(projectItem(nativeAssets.get(range.asset_id))))throw Error('Could not open source clip');if(!await ppro.SourceMonitor.setPosition(tick(range.start)))throw Error('Could not seek source clip');if(!close((await ppro.SourceMonitor.getPosition()).seconds,range.start))throw Error('Source seek readback failed');report.navigation={mode:'source',asset_id:range.asset_id,seconds:range.start};if(!await project.save())return {status:'applied',message:'Opened source; project save did not complete',readback:report};return {status:'saved',readback:report};}
 // Older hosts cannot seek the Source Monitor. A full-context preview sequence
 // keeps source offsets intact and places the sequence playhead at the result.
 async function saveOwnership(sequence,value){const sequenceItem=await sequence.getProjectItem(),meta=await metadata(sequenceItem);transact(project,[metaAction(sequenceItem,meta.doc,{FieldLabProjectId:e.project_id,FieldLabManifest:JSON.stringify(value)})],'Field Lab: own generated sequence');let persisted=false;for(let attempt=0;attempt<61;attempt++){const read=await metadata(sequenceItem);if(read.read('FieldLabProjectId')===e.project_id&&read.read('FieldLabManifest')===JSON.stringify(value)){persisted=true;break;}if(attempt<60)await new Promise(resolve=>setTimeout(resolve,50));}if(!persisted)throw Error('Generated sequence ownership readback failed');}
 const output=await ensureBin(project,managed,command.kind==='reveal'?'Previews':'Selects');const name=(command.name|| (command.kind==='reveal'?'Preview':'Selects'))+' · '+e.revision;let sequence=null,manifest=null;for(const item of await output.getItems()){const clip=castClip(item);if(!clip||!await clip.isSequence())continue;const m=await metadata(clip);if(m.read('FieldLabProjectId')!==e.project_id)continue;let saved;try{saved=JSON.parse(m.read('FieldLabManifest'));}catch{continue;}if(saved.operation_id===e.operation_id){if(sequence)throw Error('Duplicate native command output');sequence=await clip.getSequence();manifest=saved;}}
 let desired=command.ranges;let previewPosition=0;if(command.kind==='reveal'){const r=command.ranges[0];previewPosition=r.start;desired=[{asset_id:r.asset_id,start:0,end:assets.get(r.asset_id).duration}];}
 if(!sequence||manifest?.state==='building'){if(sequence&&!sameLayout(await layout(sequence),manifest.checkpoint_layout||manifest.initial_layout)&&!sameLayout(await layout(sequence),e.previous_attempt_readback?.actual||[]))return {status:'conflict',message:'Interrupted output changed in Premiere; review it before retrying',readback:report};if(!sequence){if((await output.getItems()).some(i=>i.name===name))return {status:'conflict',message:'An existing output with this name needs review',readback:report};sequence=await project.createSequenceFromMedia(name,desired.map(r=>nativeAssets.get(r.asset_id)),projectItem(output));if(!sequence)throw Error('Could not create native sequence');}const before=await layout(sequence),byPath=new Map();let position=0;for(const range of desired){const asset=assets.get(range.asset_id);const queue=byPath.get(asset.path)||[];queue.push({...range,path:asset.path,start_on_timeline:position,end_on_timeline:position+range.end-range.start});byPath.set(asset.path,queue);position+=range.end-range.start;}
 const history=[{phase:'before',layout:plain(before)}];manifest={operation_id:e.operation_id,command,state:'building',initial_layout:manifest?.initial_layout||plain(before),checkpoint_layout:plain(before)};await saveOwnership(sequence,manifest);const occurrence=new Map(),expected=[],trims=[],targets=[];for(const row of before.sort((a,b)=>a.start-b.start)){const key=row.kind+':'+row.track+':'+row.path,at=occurrence.get(key)||0;const range=byPath.get(row.path)?.[at];if(!range)throw Error('Native sequence layout differs from selected sources');occurrence.set(key,at+1);expected.push({kind:row.kind,track:row.track,path:row.path,start:range.start_on_timeline,end:range.end_on_timeline,source_start:range.start,source_end:range.end});const action=(label,make)=>({make:()=>{try{return make();}catch(error){throw Error(label+' '+row.kind+' '+row.track+' '+row.path+': '+String(error.message||error));}}});trims.push(action('Source In '+range.start,()=>row.item.createSetInPointAction(tick(range.start))),action('Source Out '+range.end,()=>row.item.createSetOutPointAction(tick(range.end))));targets.push({item:row.item,start:range.start_on_timeline,kind:row.kind,track:row.track,path:row.path});}
 if(!expected.length)throw Error('Native sequence contains no editable source items');transact(project,trims,'Field Lab: trim selected sources');const trimmed=await layout(sequence);history.push({phase:'source_trim',layout:plain(trimmed)});manifest.checkpoint_layout=plain(trimmed);await saveOwnership(sequence,manifest);const moves=[];for(const target of targets){const delta=target.start-(await target.item.getStartTime()).seconds;if(Math.abs(delta)>0.00001)moves.push({make:()=>{try{return target.item.createMoveAction(tick(delta));}catch(error){throw Error('Move '+target.kind+' '+target.track+' '+target.path+' by '+delta+': '+String(error.message||error));}}});}transact(project,moves,'Field Lab: move selected sources');const after=await layout(sequence);history.push({phase:'move',layout:plain(after)});manifest.checkpoint_layout=plain(after);await saveOwnership(sequence,manifest);if(!sameLayout(after,expected))return {status:'conflict',message:'Native selected range readback needs review',readback:{...report,expected,actual:plain(after),phase_history:history}};manifest={operation_id:e.operation_id,command,state:'complete',layout:plain(after)};await saveOwnership(sequence,manifest);
 }else if(stable(manifest.command)!==stable(command)||!sameLayout(await layout(sequence),manifest.layout))return {status:'conflict',message:'The generated sequence was edited in Premiere; it has been preserved',readback:report};
 if(!await project.openSequence(sequence))throw Error('Could not open generated sequence');if(!await sequence.setPlayerPosition(tick(previewPosition)))throw Error('Could not seek generated sequence');report.navigation={mode:command.kind==='reveal'?'preview_sequence':'selects_sequence',name:sequence.name,sequence_guid:String(sequence.guid),seconds:previewPosition,ranges:command.ranges};report.sequence_layout=manifest.layout;if(!await project.save())return {status:'applied',message:'Created sequence; project save did not complete',readback:report};return {status:'saved',readback:report};
 }
 // Only assemble a new take. Never trim a source master or rebuild an editor's timeline.
 async function syncTakes(project,managed,e,clips){
  const output=await ensureBin(project,managed,'Synced Takes');
  const assets=new Map(e.assets.map(a=>[a.asset_id,a]));
  const existing=new Map(),names=new Set(),results=[];
  for(const item of await output.getItems()){
   names.add(item.name);
   const clip=castClip(item);
   if(!clip||!await clip.isSequence())continue;
   const meta=await metadata(clip);
   if(meta.read('FieldLabProjectId')!==e.project_id)continue;
   const manifest=JSON.parse(meta.read('FieldLabManifest')||'{}');
   if(manifest.command?.kind==='sync'&&manifest.state==='complete'){
    if(existing.has(manifest.operation_id))throw Error('Two copies of a synced take need review in Premiere.');
    existing.set(manifest.operation_id,{clip,discrete:manifest.discrete,combined:manifest.combined});
   }
  }
  for(const take of e.synced_takes){
   const camera=assets.get(take.camera_id),operation='sync-'+take.id;
   const prior=existing.get(operation);
   const title=camera.name.replace(/\.[^.]+$/,'')+' · '+take.mics.length+' mics · '+take.id.slice(0,6);
   let sequence,discrete=prior?.discrete===true,combined=prior?.combined===true;
   async function mark(state){
    const item=await sequence.getProjectItem(),meta=await metadata(item);
    const manifest={operation_id:operation,state,discrete,combined,command:{kind:'sync',ranges:[{asset_id:take.camera_id,start:0,end:camera.duration}]}};
    transact(project,[metaAction(item,meta.doc,{FieldLabProjectId:e.project_id,FieldLabManifest:JSON.stringify(manifest)})],'Field Lab: identify synced take');
   }
   if(prior)sequence=await prior.clip.getSequence();
   else{
    let name=title;
    for(let i=2;names.has(name);i++)name=title+' ('+i+')';
    names.add(name);
    sequence=await project.createSequenceFromMedia(name,[clips.get(take.camera_id)],projectItem(output));
    if(!sequence)throw Error('Could not make a synced take for '+camera.name);
    await mark('building');
    const initial=await layout(sequence);
    const embedded=initial.filter(r=>r.kind==='audio');
    discrete=embedded.length===take.channels&&take.tone.length>0;
    // A packed stereo item cannot be muted without also losing the shotgun.
    combined=embedded.length===1&&take.channels>1&&take.tone.length>0&&take.listen.length>0;
    const listen=combined?[0]:discrete?take.listen:[];
    const muted=embedded.filter(r=>!listen.includes(r.track));
    transact(project,muted.map(r=>({make:()=>r.item.createSetDisabledAction(true)})),'Field Lab: mute camera timecode');
    const editor=ppro.SequenceEditor.getEditor(sequence);
    let track=discrete?Math.max(...take.tone,...listen)+1:embedded.length;
    for(const mic of take.mics){
     const source=projectItem(clips.get(mic.asset_id));
     const index=track++;
     transact(project,[{make:()=>editor.createOverwriteItemAction(source,tick(0),0,index)}],'Field Lab: place microphone');
     const row=(await layout(sequence)).find(r=>r.kind==='audio'&&r.track===index&&r.path===assets.get(mic.asset_id).path);
     if(!row)throw Error('Check microphone track '+(index+1)+' in '+name);
     const start=mic.start-mic.offset_seconds,end=mic.end-mic.offset_seconds;
     transact(project,[{make:()=>row.item.createSetInPointAction(tick(start))},
                       {make:()=>row.item.createSetOutPointAction(tick(end))}],'Field Lab: trim microphone to take');
     const delta=mic.start-(await row.item.getStartTime()).seconds;
     if(Math.abs(delta)>0.000001)transact(project,[{make:()=>row.item.createMoveAction(tick(delta))}],'Field Lab: align microphone');
    }
   }
   const rows=await layout(sequence);
   const video=rows.filter(r=>r.kind==='video');
   const conflict=()=>{throw Error('Check '+sequence.name+' in Synced Takes. Existing edits have been kept.');};
   if(video.length!==1||video[0].path!==camera.path||await video[0].item.isDisabled()||
      !close(video[0].start,0)||!close(video[0].source_start,0)||!close(video[0].end,camera.duration))conflict();
   const audio=rows.filter(r=>r.kind==='audio'),embedded=audio.filter(r=>r.path===camera.path);
   if(combined&&embedded.length!==1)conflict();
   for(const r of embedded){
    const audible=combined||(discrete&&take.listen.includes(r.track));
    if(await r.item.isDisabled()===audible)conflict();
    if(audible&&await (await sequence.getAudioTrack(r.track)).isMuted())conflict();
   }
   const mics=[];
   for(const mic of take.mics){
    const matches=audio.filter(r=>r.path===assets.get(mic.asset_id).path);
    const r=matches[0];
    if(matches.length!==1||await r.item.isDisabled()||await (await sequence.getAudioTrack(r.track)).isMuted()||
       !close(r.start,mic.start)||!close(r.end,mic.end)||!close(r.source_start,mic.start-mic.offset_seconds)||
       !close(r.source_end,mic.end-mic.offset_seconds)||mics.some(m=>m.track===r.track+1))conflict();
    mics.push({asset_id:mic.asset_id,track:r.track+1,start:r.start,end:r.end,source_start:r.source_start});
   }
   if(!prior)await mark('complete');
   results.push({id:take.id,name:sequence.name,camera_muted:!combined,camera_mode:combined?"combined":"isolated",mics});
  }
  return results;
 }
 return {execute,layout,sameLayout,syncTakes};
}
module.exports={BUILD_ID,commandAdapter};
