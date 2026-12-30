'use strict';
const BUILD_ID='commands-084ec3987278';
// Bounded native navigation/selects. This path never refreshes source metadata.
const {stable}=require('./native-values.js');
function commandAdapter(ppro,helpers){
 const {metadata,metaAction,transact,ensureBin,castClip,castFolder,projectItem,checkpoint=async()=>{},progress=async()=>{}}=helpers;
 const tick=seconds=>ppro.TickTime.createWithSeconds(seconds);
 const close=(a,b)=>Math.abs(a-b)<0.05;
 async function layout(sequence){const rows=[];for(const [kind,count,get]of [['video','getVideoTrackCount','getVideoTrack'],['audio','getAudioTrackCount','getAudioTrack']]){for(let track=0;track<await sequence[count]();track++){const nativeTrack=await sequence[get](track);for(const item of nativeTrack.getTrackItems(1,false)){const source=castClip(await item.getProjectItem());if(!source)continue;rows.push({kind,track,path:await source.getMediaFilePath(),start:(await item.getStartTime()).seconds,end:(await item.getEndTime()).seconds,source_start:(await item.getInPoint()).seconds,source_end:(await item.getOutPoint()).seconds,item});}}}return rows;}
 function plain(rows){return rows.map(({item,...row})=>row).sort((a,b)=>a.kind.localeCompare(b.kind)||a.track-b.track||a.start-b.start);}
 function sameLayout(actual,expected){const a=plain(actual),b=plain(expected);return a.length===b.length&&a.every((r,i)=>r.kind===b[i].kind&&r.track===b[i].track&&r.path===b[i].path&&['start','end','source_start','source_end'].every(k=>close(r[k],b[i][k])));}
 async function openSource(clip,asset,requested){
  const monitor=ppro.SourceMonitor,item=projectItem(clip);
  if(!await monitor.openProjectItem(item))throw Error('Open the clip in Premiere and try the preview again.');
  const preview={initial:null,observed:null,start:0,requested,accepted:null,attempts:0};
  try{
   const media=await clip.getMedia();
   const start=(await (media.getStart?.()??media.start))?.seconds;
   if(Number.isFinite(start))preview.start=start;
  }catch{} // Older hosts only expose clip-relative time.
  async function ready(){
   if(!monitor.getProjectItem)return true;
   try{
    const active=await monitor.getProjectItem();
    if(!active)return false;
    if(active===item)return true;
    if(active.getId&&item.getId)return String(await active.getId())===String(await item.getId());
    return await castClip(active)?.getMediaFilePath()===asset.path;
   }catch{return false;}
  }
  // Opening a clip in 27 can finish before the monitor accepts a seek.
  // Its actual playhead position is authoritative even on a false return.
  let offset=0,loaded=false;
  for(const delay of [0,40,80,160,320,500]){
   if(delay){await new Promise(resolve=>setTimeout(resolve,delay));await checkpoint(true);}
   if(!await ready()){
    if(loaded)break; // The editor switched to a different source.
    continue;
   }
   loaded=true;
   try{
    const before=(await monitor.getPosition())?.seconds;
    if(!Number.isFinite(before))continue;
    if(preview.initial===null){
     preview.initial=before;
     // Only use source timecode when the reading cannot be clip-relative.
     if((before<0||before>asset.duration)&&before>=preview.start&&before<=preview.start+asset.duration)offset=preview.start;
    }
    const target=requested+offset;
    preview.observed=before;
    if(close(before,target))return;
    preview.attempts++;
    preview.accepted=await monitor.setPosition(tick(target));
    preview.observed=(await monitor.getPosition())?.seconds;
    if(close(preview.observed,target)&&await ready())return;
   }catch{} // Premiere may still be loading the source.
  }
  const error=Error('Choose the moment in the Library and try the preview again.');
  error.preview=preview;
  throw error;
 }
 async function execute(project,e){const command=e.command;if(!command||!['reveal','selects'].includes(command.kind)||!Array.isArray(command.ranges)||!command.ranges.length||command.ranges.length>200||(command.kind==='reveal'&&command.ranges.length!==1))throw Error('Invalid native command');const assets=new Map(e.assets.map(a=>[a.asset_id,a]));for(const r of command.ranges){const a=assets.get(r.asset_id);if(!a||!Number.isFinite(r.start)||!Number.isFinite(r.end)||r.start<0||r.end<=r.start||r.end>a.duration+0.001)throw Error('Invalid native source range');}
 const root=await project.getRootItem();
 const {managed,external,ambiguous}=await helpers.resolveTree(root,e,checkpoint,true);
 if(!managed||ambiguous)throw Error('Sync this project before opening results');
 const requested=new Set(command.ranges.map(r=>r.asset_id)),nativeAssets=new Map();
 for(const {clip,id} of external){
  if(!requested.has(id))continue;
  if(nativeAssets.has(id))throw Error('Ambiguous native asset identity');
  nativeAssets.set(id,clip);
 }
 for(const range of command.ranges){const clip=nativeAssets.get(range.asset_id);if(!clip||await clip.getMediaFilePath()!==assets.get(range.asset_id).path)throw Error('The native source item is missing or changed');}
 const report={assets:e.assets.map(a=>({asset_id:a.asset_id,path:a.path})),native_project_guid:String(project.guid),command};
 if(command.kind==='reveal'&&helpers.sourceSeek!==false&&typeof ppro.SourceMonitor.setPosition==='function'){
  const range=command.ranges[0];
  await openSource(nativeAssets.get(range.asset_id),assets.get(range.asset_id),range.start);
  report.navigation={mode:'source',asset_id:range.asset_id,seconds:range.start};
  await checkpoint(true);
  // Source navigation is complete. Leave the editor’s unsaved work alone.
  return {status:'saved',readback:report};
 }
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
 async function syncTakes(project,managed,e,clips,newMasters=new Set()){
  const close=(a,b)=>Math.abs(a-b)<=.022;
  const assets=new Map(e.assets.map(a=>[a.asset_id,a]));
  const existing=new Map(),names=new Set(),results=[],deferred=[];
  // A cleanup can change both the camera and microphone IDs in the hash
  // for a take. Resolve the saved manifest in memory only. Keep the editor's
  // sequence (including its name and edits) and verify its actual tracks below.
  const redirects=new Map(),redirectedTakes=new Map();
  for(const asset of e.assets)for(const alias of asset.native_aliases||[]){
   if(alias.redirect)redirects.set(alias.asset_id,asset.asset_id);
  }
  const canonical=id=>redirects.get(id)||id;
  function resolveTake(manifest){
   const camera=manifest.command.ranges?.[0],ids=manifest.mic_ids;
   if(!camera||!Array.isArray(ids)||(!redirects.has(camera.asset_id)&&!ids.some(id=>redirects.has(id))))return false;
   camera.asset_id=canonical(camera.asset_id);
   manifest.mic_ids=ids.map(canonical);
   const timings=manifest.mic_timing;
   manifest.mic_timing=Object.fromEntries(ids.map(id=>[canonical(id),timings?.[id]]));
   if(manifest.extension?.added)manifest.extension.added=manifest.extension.added.map(canonical);
   return true;
  }
  const history=new Map();
  let output;
  try{
   output=await ensureBin(project,managed,'Synced Takes');
   for(const item of await output.getItems())names.add(item.name);
   // Look outside the generated bin too. Editors may move or rename a sequence.
   for(const sequence of await project.getSequences()){
    const clip=await sequence.getProjectItem();
    const meta=await metadata(clip);
    if(meta.read('FieldLabProjectId')!==e.project_id)continue;
    const manifest=JSON.parse(meta.read('FieldLabManifest')||'{}');
    if(manifest.command?.kind!=='sync')continue;
    if(resolveTake(manifest)){
     const camera=manifest.command.ranges[0].asset_id;
     if(!redirectedTakes.has(camera))redirectedTakes.set(camera,[]);
     redirectedTakes.get(camera).push({sequence,manifest});
    }
    if(manifest.state==='complete'){
     const camera=manifest.command.ranges?.[0]?.asset_id;
     if(!history.has(camera))history.set(camera,[]);
     history.get(camera).push(manifest);
    }
    const key=manifest.operation_id;
    existing.set(key,existing.has(key)?null:{sequence,manifest});
   }
  }catch{
   // Inventory failed. Keep the other clip updates and try the takes separately.
   return {results,deferred:e.synced_takes.map(({id})=>({id,reason:'assembly'}))};
  }
  // Split DJI rolls can share a new track only within one recorder folder.
  // Never infer transmitter identity from TX alone across different cards.
  function freshPlacements(mics,count){
   const tracks=[];
   for(const mic of mics){
    const path=assets.get(mic.asset_id).path;
    const dji=/^(.*\/)(TX\d+_MIC\d+)_\d{8}_\d{6}_(orig|edit)\.wave?$/i.exec(path);
    const key=dji&&dji[1]+dji[2]+'_'+dji[3];
    let group=key&&tracks.find(t=>t.key===key&&t.pieces.every(p=>p.end<=mic.start||mic.end<=p.start));
    if(!group){group={key,pieces:[]};tracks.push(group);}
    group.pieces.push(mic);
   }
   return tracks.flatMap(({pieces},i)=>pieces.sort((a,b)=>a.start-b.start).map((mic,j)=>({
    ...mic,index:count+i,at:j?pieces[j-1].end+1:0
   })));
  }
  // Only extend an owned timeline. Never insert into a track an editor already
  // used. Limit automatic assembly to straight, full-speed camera cuts.
  const timing=mic=>[mic.start,mic.end,mic.offset_seconds];
  // Compare the shared recordings, ignoring new mics and changes in clip length.
  // Remember the number on the sequence so a rename or bin move leaves it intact.
  function nextCorrection(take){
   const previous=history.get(take.camera_id)||[];
   let latest=0,coverage=0,changed=false;
   for(const manifest of previous){
    latest=Math.max(latest,manifest.correction||0);
    const shared=take.mics.filter(m=>Number.isFinite(manifest.mic_timing?.[m.asset_id]?.[2]));
    // A prior three-mic take cannot tell us whether mic four moved.
    if(!shared.length||shared.length<coverage)continue;
    const different=shared.some(m=>manifest.mic_timing[m.asset_id][2]!==m.offset_seconds);
    changed=shared.length>coverage?different:changed&&different;
    coverage=shared.length;
   }
   return changed?latest+1:0;
  }
  async function extensionFor(take,prior){
   const candidates=prior?[prior]:[...existing.values()].filter(p=>p&&
    p.manifest.state==='complete'&&p.manifest.command.ranges?.[0]?.asset_id===take.camera_id&&
    Array.isArray(p.manifest.mic_ids)&&p.manifest.mic_ids.length<take.mics.length&&
    // A waveform refinement can arrive with another card. Extending the
    // previous edit would incorrectly keep the original timecode offsets.
    p.manifest.mic_ids.every(id=>take.mics.some(m=>m.asset_id===id&&
      stable(p.manifest.mic_timing?.[id])===stable(timing(m)))));
   if(candidates.length!==1)return null;
   const {sequence,manifest}=candidates[0];
   const camera=assets.get(take.camera_id);
   const rows=await layout(sequence);
   if(!Array.isArray(manifest.disabled_tracks))return null;
   if(manifest.disabled_tracks.length){
    if(manifest.camera_tracks!==take.channels||
       stable(manifest.disabled_tracks)!==stable(take.tone.map(c=>c+1)))return null;
    for(const track of manifest.disabled_tracks){
     const tone=rows.filter(r=>r.kind==='audio'&&r.track===track-1&&r.path===camera.path);
     if(!tone.length)return null;
     for(const r of tone)if(!await r.item.isDisabled())return null;
    }
   }
   const video=rows.filter(r=>r.kind==='video').sort((a,b)=>a.start-b.start);
   if(!video.length||video.length>500)return null;
   const cuts=[];
   for(const row of video){
    if(row.path!==camera.path||row.track!==0||row.start<(cuts[cuts.length-1]?.end||0)||
       row.source_start<0||row.source_end>camera.duration+.022||row.end<=row.start||
       Math.abs(row.end-row.start-row.source_end+row.source_start)>.001||
       await row.item.isDisabled()||await row.item.isSpeedReversed()||
       Math.abs(await row.item.getSpeed()-1)>.00001)return null;
    cuts.push({start:row.start,end:row.end,source_start:row.source_start,source_end:row.source_end});
   }
   const added=prior?manifest.extension.added:take.mics.filter(m=>!manifest.mic_ids.includes(m.asset_id)).map(m=>m.asset_id);
   const base=prior?manifest.extension.base:await sequence.getAudioTrackCount();
   if(!Number.isInteger(base)||base<manifest.camera_tracks||!added.length||
      added.length>=take.mics.length||new Set(added).size!==added.length)return null;
   const old=take.mics.filter(m=>!added.includes(m.asset_id));
   if(old.some(m=>!rows.some(r=>r.kind==='audio'&&r.track<base&&r.path===assets.get(m.asset_id).path)))return null;
   if(prior&&stable(cuts)!==stable(manifest.extension.cuts))return null;
   const placements=[];
   for(const [i,id] of added.entries()){
    const mic=take.mics.find(m=>m.asset_id===id);
    if(!mic||rows.some(r=>r.track<base&&r.path===assets.get(id).path))return null;
    const pieces=[];
    for(const cut of cuts){
     const lo=Math.max(cut.source_start,mic.start),hi=Math.min(cut.source_end,mic.end);
     if(hi<=lo)continue;
     if(hi-lo<.045)return null;
     const delta=cut.start-cut.source_start;
     pieces.push({asset_id:id,start:lo+delta,end:hi+delta,offset_seconds:mic.offset_seconds+delta,
      index:base+i,at:pieces.length?pieces[pieces.length-1].end+1:0});
    }
    if(!pieces.length)return null;
    placements.push(...pieces);
   }
   return {sequence,manifest,placements,extension:{cuts,added,base}};
  }
  for(const [index,requested] of e.synced_takes.entries()){
   let take=requested;
   await progress('takes',index,e.synced_takes.length);
   await checkpoint(true);
   let reason='assembly';
   try{
    const camera=assets.get(take.camera_id),operation='sync-'+take.id;
    let prior=existing.get(operation);
    if(!prior&&prior!==null&&redirectedTakes.has(take.camera_id)){
     const byId=new Map(take.mics.map(m=>[m.asset_id,m]));
     const matches=redirectedTakes.get(take.camera_id).filter(({manifest})=>
      manifest.mic_ids.length===byId.size&&new Set(manifest.mic_ids).size===byId.size&&
      manifest.mic_ids.every(id=>byId.has(id)&&
       (!manifest.mic_timing[id]||stable(manifest.mic_timing[id])===stable(timing(byId.get(id))))));
     if(matches.length>1)prior=null;
     else if(matches.length){
      prior=matches[0];
      if(prior.manifest.mic_ids.some(id=>!prior.manifest.mic_timing[id])){
       reason='review';throw Error('Review the original synced take.');
      }
      // Keeper filenames may sort differently. Preserve the original track order.
      take={...take,mics:prior.manifest.mic_ids.map(id=>byId.get(id))};
     }
    }
    if(prior===null){reason='review';throw Error('Two copies of this take');}
    const prefix=camera.name.replace(/\.[^.]+$/,'')+' · Synced · ';
    const conflict=()=>{reason='review';throw Error('Existing edits have been kept.');};
    let expanded=null;
    if(!prior||prior.manifest.extension){
     try{expanded=await extensionFor(take,prior);}catch{if(prior)conflict();}
     if(prior&&!expanded)conflict();
    }
    const extension=expanded?.extension;
    let correction=(expanded||prior)?.manifest.correction;
    let sequence;
    if(expanded)sequence=expanded.sequence;
    else if(prior)sequence=prior.sequence;
    else{
     correction=nextCorrection(take);
     let name=prefix+take.id.slice(0,6);
     if(correction){
      const corrected=()=>prefix+'Corrected'+(correction>1?' '+correction:'');
      while(names.has(corrected()))correction++;
      name=corrected();
     }
     if(names.has(name))conflict();
     names.add(name);
     sequence=await project.createSequenceFromMedia(name,[clips.get(take.camera_id)],projectItem(output));
     if(!sequence)throw Error('Could not make a synced take for '+camera.name);
    }
    const initial=await layout(sequence);
    const saved=(expanded||prior)?.manifest;
    const count=saved?saved.camera_tracks:initial.filter(r=>r.kind==='audio').length;
    if(!Number.isInteger(count)||count<1)conflict();
    // Preserve every camera item. If Premiere packs several channels into one
    // item, disabling that item would also disable the recorded dialogue.
    const discrete=count===take.channels&&take.tone.length>0&&
      (saved?saved.disabled_tracks?.length>0:newMasters.has(take.camera_id));
    const disabled=discrete?take.tone.map(i=>i+1):[];
    const building=!prior||prior.manifest.state==='building';
    async function mark(state){
     const item=await sequence.getProjectItem(),meta=await metadata(item);
     const manifest={operation_id:operation,state,correction,camera_tracks:count,disabled_tracks:disabled,
      mic_ids:take.mics.map(m=>m.asset_id),extension,
      mic_timing:Object.fromEntries(take.mics.map(m=>[m.asset_id,timing(m)])),
      command:{kind:'sync',ranges:[{asset_id:take.camera_id,start:0,end:camera.duration}]}};
     transact(project,[metaAction(item,meta.doc,{FieldLabProjectId:e.project_id,FieldLabManifest:JSON.stringify(manifest)})],'Field Lab: identify synced take');
    }
    if(!prior)await mark('building');
    else if(!['building','complete'].includes(prior.manifest.state)||stable(prior.manifest.disabled_tracks)!==stable(disabled))conflict();
    async function inspect(rows,partial){
     const video=rows.filter(r=>r.kind==='video');
     const audio=rows.filter(r=>r.kind==='audio').sort((a,b)=>a.track-b.track);
     const full=r=>r.path===camera.path&&close(r.start,0)&&close(r.source_start,0)&&close(r.end,camera.duration)&&close(r.source_end,camera.duration);
     if(video.length!==1||!full(video[0])||await video[0].item.isDisabled()||
        audio.length<count||audio.length>count+take.mics.length||
        audio.slice(0,count).some((r,i)=>r.track!==i)||audio.slice(count).some(r=>r.track<count))conflict();
     for(let i=0;i<count;i++){
      const r=audio[i],mute=disabled.includes(i+1);
      if(!full(r)||(!(partial&&mute)&&await r.item.isDisabled()!==mute)||
         (!mute&&await (await sequence.getAudioTrack(i)).isMuted()))conflict();
     }
     return audio;
    }
    const before=extension?initial:await inspect(initial,building);
    if(building&&!extension){
     const mute=[];
     for(const track of disabled){
      const item=before[track-1].item;
      if(!await item.isDisabled())mute.push({make:()=>item.createSetDisabledAction(true)});
     }
     transact(project,mute,'Field Lab: mute camera timecode');
    }
    const editor=ppro.SequenceEditor.getEditor(sequence);
    const placements=extension?expanded.placements:freshPlacements(take.mics,count);
    const startTrack=extension?extension.base:count;
    const placed=rows=>rows.filter(r=>r.kind==='audio'&&r.track>=startTrack).sort((a,b)=>a.track-b.track||a.start-b.start);
    const aligned=(r,m)=>close(r.start,m.start)&&close(r.end,m.end)&&
      Math.abs(r.start-r.source_start-m.offset_seconds)<=.001&&
      Math.abs(r.end-r.source_end-m.offset_seconds)<=.001;
    const originals=placed(before);
    if(originals.length>placements.length)conflict();
    for(const [i,mic] of placements.entries()){
     const {index,at}=mic,asset=assets.get(mic.asset_id);
     let row=originals[i];
     // Place later pieces beyond the preceding cut to keep overwrite edits
     // clear of the already trimmed items on this new microphone track.
     if(!row){
      if(!building||placed(await layout(sequence)).length!==i)conflict();
      const source=projectItem(clips.get(mic.asset_id));
      transact(project,[{make:()=>editor.createOverwriteItemAction(source,tick(at),0,index)}],'Field Lab: place microphone');
      row=placed(await layout(sequence))[i];
     }
     if(!row||row.track!==index||row.path!==asset.path)conflict();
     if(aligned(row,mic))continue;
     if(!building)conflict();
     const start=mic.start-mic.offset_seconds,end=mic.end-mic.offset_seconds;
     // Premiere floors a newly inserted full WAV to the last sequence frame.
     // Only recognize that untrimmed state here. Final sync still requires 1 ms.
     const whole=t=>t>=asset.duration-.045&&t<=asset.duration+.001;
     if(close(row.start,at)&&close(row.source_start,0)&&whole(row.end-at)&&whole(row.source_end)){
      transact(project,[{make:()=>row.item.createSetInPointAction(tick(start))},
                        {make:()=>row.item.createSetOutPointAction(tick(end))}],'Field Lab: trim microphone to take');
     }else if(!close(row.start,at+start)||!close(row.source_start,start)||!close(row.end,at+end)||!close(row.source_end,end))conflict();
     const delta=mic.start-(await row.item.getStartTime()).seconds;
     if(Math.abs(delta)>0.000001)transact(project,[{make:()=>row.item.createMoveAction(tick(delta))}],'Field Lab: align microphone');
    }
    const finalRows=await layout(sequence);
    if(extension){
     const retained=r=>r.kind==='video'||r.track<startTrack;
     if(stable(plain(initial.filter(retained)))!==stable(plain(finalRows.filter(retained))))conflict();
    }else await inspect(finalRows,false);
    const audio=placed(finalRows),mics=[];
    if(audio.length!==placements.length)conflict();
    for(const [i,mic] of placements.entries()){
     const r=audio[i];
     if(!r||r.track!==mic.index||r.path!==assets.get(mic.asset_id).path||!aligned(r,mic)||await r.item.isDisabled()||
        await (await sequence.getAudioTrack(r.track)).isMuted())conflict();
     mics.push({asset_id:mic.asset_id,track:r.track+1,start:r.start,end:r.end,source_start:r.source_start,source_end:r.source_end});
    }
    if(building)await mark('complete');
    results.push({id:take.id,name:sequence.name,camera_muted:discrete,camera_mode:discrete?'isolated':'combined',
     camera_tracks:count,disabled_tracks:disabled,mics,...(extension?{extended:true,...extension}:{})});
   }catch{
    deferred.push({id:take.id,reason});
   }
  }
  return {results,deferred};
 }
 return {execute,layout,sameLayout,syncTakes};
}
module.exports={BUILD_ID,commandAdapter};
