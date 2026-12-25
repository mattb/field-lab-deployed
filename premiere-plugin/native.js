'use strict';
const BUILD_ID='native-f7e435a293c0';
// Deterministic native adapter. Source descriptions and transcripts are data.
const NS='http://ns.adobe.com/premierePrivateProjectMetaData/1.0/';
// Custom schema fields use their exact registered name; Column.* is for built-ins.
const PREFIX='';
const FIELDS=['FieldLabProjectId','FieldLabAssetId','FieldLabTags','FieldLabTagIds','FieldLabNotes','FieldLabVisiblePeople','FieldLabSpeakers','FieldLabManifest'];
const LABELS={FieldLabTags:'Tags',FieldLabNotes:'Notes',FieldLabVisiblePeople:'Visible people',FieldLabSpeakers:'Speakers'};
const {stable,fingerprint,transcriptFingerprint}=require('./native-values.js');
const {commandAdapter}=require('./commands.js');
function same(a,b){return stable(a)===stable(b);}
function token(id){if(typeof id!=='string'||!/^[-a-zA-Z0-9_:.]+$/.test(id))throw Error('Invalid tag identity');return 'FLTAG_'+Array.from(id).map(c=>c.charCodeAt(0).toString(16).padStart(4,'0')).join('')+'_END';}
function validateTakes(e){
 if(e.synced_takes===undefined)return;
 const assets=new Map(e.assets.map(a=>[a.asset_id,a])),seen=new Set();
 if(!Array.isArray(e.synced_takes)||e.synced_takes.length>assets.size||e.command||e.relink)throw Error('Invalid synced takes');
 for(const t of e.synced_takes){
  const camera=assets.get(t.camera_id);
  if(!camera||camera.kind!=='video'||!/^([a-f0-9]{20})$/.test(t.id)||seen.has(t.camera_id)||
     !Array.isArray(t.mics)||!t.mics.length||t.mics.length>assets.size||
     !Array.isArray(t.tone)||!Array.isArray(t.listen))throw Error('Invalid synced camera');
  seen.add(t.camera_id);
  const channels=[...t.tone,...t.listen];
  if((t.channels!=null&&(!Number.isInteger(t.channels)||t.channels<1||t.channels>64))||
     new Set(channels).size!==channels.length||channels.some(c=>!Number.isInteger(c)||c<0||c>=(t.channels??64)))throw Error('Invalid timecode channels');
  const used=new Set();
  for(const m of t.mics){
   const mic=assets.get(m.asset_id);
   if(!mic||mic.kind!=='audio'||!/[.]wave?$/i.test(mic.path)||used.has(m.asset_id)||
      ![m.start,m.end,m.offset_seconds].every(Number.isFinite)||m.start<0||m.start<m.offset_seconds||
      m.end<=m.start||m.end>camera.duration||m.end-m.offset_seconds>mic.duration+.001)throw Error('Invalid microphone range');
   used.add(m.asset_id);
  }
 }
}
function linkedMicrophone(a){
 const root=a.microphone_root;
 return typeof root==='string'&&root.startsWith('/')&&root.length>1&&a.kind==='audio'&&
  /^[A-Za-z0-9_-]+::.+/.test(a.asset_id)&&/[.]wave?$/i.test(a.path)&&
  a.path===root+'/'+a.relative_path&&!a.path.slice(1).split('/').some(p=>!p||p==='.'||p==='..');
}
// Each retired master may already point to an earlier keeper if several
// rounds of cleanup took place between project saves.
function redirectsFor(e){
 const redirects=new Map(),live=new Set(e.assets.map(a=>a.asset_id));
 for(const keeper of e.assets){
  const oldPaths=new Set();
  for(const alias of keeper.native_aliases||[]){
   if(!alias.redirect)continue;
   const linked=linkedMicrophone(keeper), root=linked?keeper.microphone_root:e.project_root;
   const scope=linked?keeper.asset_id.split('::')[0]+'::':'';
   const content=String(keeper.content_id||'');
   const old=root+'/'+alias.relative_path;
   if(alias.redirect!==true||typeof alias.asset_id!=='string'||!alias.asset_id||!alias.asset_id.startsWith(scope)||live.has(alias.asset_id)||redirects.has(alias.asset_id)||
      !/^[a-f0-9]{64}$/.test(content.startsWith(scope)?content.slice(scope.length):content)||typeof root!=='string'||!root.startsWith('/')||
      typeof alias.relative_path!=='string'||keeper.path!==root+'/'+keeper.relative_path||
      old===keeper.path||[old,keeper.path].some(p=>p.slice(1).split('/').some(v=>!v||v==='.'||v==='..')))
    throw Error('Refresh the Library before reconnecting the original clips.');
   oldPaths.add(old);
   redirects.set(alias.asset_id,{keeper,alias,oldPaths});
  }
 }
 return redirects;
}
function validate(e){if(e?.projection_version!=null&&![1,2,3].includes(e.projection_version)&&!(e.projection_version===4&&e.relink===true&&!e.command))throw Error('Unsupported native projection version');if(!e||e.protocol!==1||typeof e.project_id!=='string'||!e.project_id||!Number.isInteger(e.revision)||e.revision<1||!e.operation_id||!e.desired_hash||!Array.isArray(e.assets)||e.assets.length>10000||typeof e.native_project_path!=='string'||!e.native_project_path.startsWith('/')||!e.native_project_path.endsWith('.prproj'))throw Error('Invalid bridge request');const seen=new Set();for(const a of e.assets){if(!a.asset_id||seen.has(a.asset_id)||typeof a.path!=='string'||!a.path.startsWith('/')||(e.projection_version!==4&&(!Number.isFinite(a.duration)||a.duration<=0)))throw Error('Invalid asset');seen.add(a.asset_id);if(e.project_root&&(a.path!==e.project_root&&!a.path.startsWith(e.project_root+'/'))&&!linkedMicrophone(a))throw Error('Source lies outside paired Field Lab project');for(const m of a.markers||[])if(!m.id||typeof m.name!=='string'||!Number.isFinite(m.start)||!Number.isFinite(m.end)||m.start<0||m.end<m.start||m.end>a.duration+0.05)throw Error('Invalid marker range');for(const t of a.tags||[])token(t.id);}validateTakes(e);redirectsFor(e);return e;}
function ownership(project,id){return '\n\n[Field Lab '+project+':'+id+']';}
function transcriptInfo(value){try{const doc=typeof value==='string'?JSON.parse(value):value;if(!doc||!Array.isArray(doc.segments))return null;const words=doc.segments.flatMap(segment=>Array.isArray(segment.words)?segment.words:[]).filter(word=>word.type==='word'&&typeof word.text==='string'&&word.text.trim());if(!words.length||words.some(word=>!Number.isFinite(word.start)||!Number.isFinite(word.duration)||word.start<0||word.duration<0))return null;const speakerNames=new Map((doc.speakers||[]).map(s=>[s.id,String(s.name||'')]));const wordSpeakers=doc.segments.flatMap(segment=>(Array.isArray(segment.words)?segment.words:[]).filter(word=>word.type==='word'&&typeof word.text==='string'&&word.text.trim()).map(()=>segment.speaker==null?'':speakerNames.has(segment.speaker)?speakerNames.get(segment.speaker):null));if(wordSpeakers.some(name=>name===null))return null;return {language:doc.language||null,word_count:words.length,speakers:(doc.speakers||[]).map(s=>({id:s.id,name:s.name})),words,wordSpeakers};}catch{return null;}}
function transcriptSummary(value){const info=transcriptInfo(value);if(!info)return {verified:false,word_count:0};return {verified:true,language:info.language,word_count:info.word_count,speakers:info.speakers,first_text:info.words[0].text,last_text:info.words[info.words.length-1].text,first_start:info.words[0].start,last_end:info.words[info.words.length-1].start+info.words[info.words.length-1].duration};}
function transcriptMatches(actual,expected){const a=transcriptInfo(actual),b=transcriptInfo(expected);return !!a&&!!b&&a.word_count===b.word_count&&a.words.every((word,i)=>word.text.trim()===b.words[i].text.trim()&&Math.abs(word.start-b.words[i].start)<0.05&&Math.abs(word.duration-b.words[i].duration)<0.05&&a.wordSpeakers[i]===b.wordSpeakers[i]);}

// Yield only between completed native operations, never inside lockedAccess.
const BATCH=24;
const yieldPanel=()=>new Promise(resolve=>setTimeout(resolve,0));
function nativeAdapter(ppro,xmp,ownershipStore){
 const memory=new Map();const claims=ownershipStore||{get:k=>memory.get(k),set:(k,v)=>memory.set(k,v)};
 if(xmp.XMPMeta.registerNamespace)xmp.XMPMeta.registerNamespace(NS,'premierePrivateProjectMetaData');
 const projectItem=i=>ppro.ProjectItem.cast(i);
 const castClip=i=>{try{return ppro.ClipProjectItem.cast(i);}catch{return null;}};
 const castFolder=i=>{try{return ppro.FolderItem.cast(i);}catch{return null;}};
 function transact(project,actions,label){if(!actions.length)return;let ok;try{project.lockedAccess(()=>{ok=project.executeTransaction(compound=>actions.forEach(a=>compound.addAction(a.make?a.make():a)),label);});if(ok===false)throw Error('Premiere rejected '+label);}catch(error){throw Error(label+': '+String(error.message||error));}}
 async function metadata(item){let packet;try{packet=await ppro.Metadata.getProjectMetadata(projectItem(item));}catch(error){throw Error('Read project metadata for '+item.name+': '+String(error.message||error));}const doc=new xmp.XMPMeta(packet||undefined);const read=k=>{const p=doc.getProperty(NS,PREFIX+k);return p==null?'':String(p.value??p);};return {doc,read};}
 function metaAction(item,doc,values){const fields=[];for(const [key,value]of Object.entries(values)){doc.setProperty(NS,PREFIX+key,String(value));fields.push(PREFIX+key);}return {make:()=>ppro.Metadata.createSetProjectMetadataAction(projectItem(item),doc.serialize(),fields)};}
 async function ensureSchema(){for(const key of FIELDS){try{await ppro.Metadata.addPropertyToProjectMetadataSchema(key,LABELS[key]||key.replace('FieldLab','Field Lab '),ppro.Constants.MetadataType.TEXT);}catch(error){throw Error('Register metadata field '+key+': '+String(error.message||error));}}}
 async function ensureBin(project,parent,name,smartQuery){const items=await parent.getItems();const old=items.filter(i=>i.name===name);if(old.length>1)throw Error('Ambiguous bin: '+name);if(old[0]){const folder=castFolder(old[0]);if(!folder)throw Error('Name is already used by a clip: '+name);return folder;}transact(project,[{make:()=>smartQuery?parent.createSmartBinAction(name,smartQuery):parent.createBinAction(name,false)}],'Field Lab: '+name);const made=(await parent.getItems()).find(i=>i.name===name);if(!made)throw Error('Created bin was not readable: '+name);return castFolder(made);}
 async function readMarkers(clip,projectId){const owner=await ppro.Markers.getMarkers(clip);const list=owner.getMarkers();const owned={};for(const m of list){const comments=m.getComments();const suffix='[Field Lab '+projectId+':';const start=comments.lastIndexOf(suffix);if(start>=0&&comments.endsWith(']')){const id=comments.slice(start+suffix.length,-1);if(owned[id])throw Error('Duplicate owned marker: '+id);owned[id]={object:m,name:m.getName(),start:m.getStart().seconds,end:m.getStart().seconds+m.getDuration().seconds,comments:comments.slice(0,start).trimEnd()};}}return {owner,owned};}
 function cleanMarker(m){const ai=(m.source||'').startsWith('ai_');const human=m.source==='operator';return {id:m.id,name:(ai?'AI: ':'')+m.name,start:m.start,end:m.end,comments:(ai?'AI visual note\n':human?'Human note\n':'')+(m.comments||''),source:m.source||''};}
 function readMarker(id,m,source=''){return {id,name:m.name,start:m.start,end:m.end,comments:m.comments,source};}
 function markerEqual(a,b){return a&&b&&a.name===b.name&&a.comments===b.comments&&Math.abs(a.start-b.start)<0.05&&Math.abs(a.end-b.end)<0.05;}
 async function snapshotAsset(clip,asset,projectId){const m=await metadata(clip);const markerData=await readMarkers(clip,projectId);let baseline=null;const raw=m.read('FieldLabManifest');if(raw){try{baseline=JSON.parse(raw);}catch{throw Error('Unreadable saved Field Lab ownership data');}}let transcript=null,transcriptError=null;try{transcript=await ppro.Transcript.exportToJSON(clip);}catch(error){transcriptError=String(error.message||error);}return {clip,meta:m,markerData,baseline,transcript,transcriptError};}
 function fieldsFor(asset){return {FieldLabTags:(asset.tags||[]).map(t=>t.name).join(', '),FieldLabTagIds:(asset.tags||[]).map(t=>token(t.id)).join(' '),FieldLabNotes:(asset.notes||[]).filter(n=>n.start==null).map(n=>n.text).join('\n'),FieldLabVisiblePeople:(asset.visible_people||[]).map(p=>p.name).filter(Boolean).join(', '),FieldLabSpeakers:(asset.speakers||[]).map(p=>p.name).filter(Boolean).join(', ')};}
 function checkConflicts(state,asset){const conflicts=[],base=state.baseline;if(!base)return conflicts;if(base.transcript_pending&&!transcriptMatches(state.transcript,asset.transcript_json))conflicts.push({asset_id:asset.asset_id,field:'transcript',message:'An earlier transcript import was not verified. Review before restoring it.'});if(base.transcript_imported&&!transcriptInfo(state.transcript))conflicts.push({asset_id:asset.asset_id,field:'transcript',message:'Native transcript is missing or unreadable. Review before restoring it.',native:state.transcriptError||state.transcript||null});const desired=fieldsFor(asset);for(const key of Object.keys(desired)){const actual=state.meta.read(key),before=base.fields?.[key]??'';if(actual!==before&&actual!==desired[key])conflicts.push({asset_id:asset.asset_id,field:key,base:before,native:actual,requested:desired[key]});}const wanted=new Map((asset.markers||[]).map(m=>[m.id,cleanMarker(m)]));for(const old of base.markers||[]){const now=state.markerData.owned[old.id],next=wanted.get(old.id);if(!now){if(next)conflicts.push({asset_id:asset.asset_id,marker_id:old.id,message:'Marker was deleted in Premiere'});}else if(!markerEqual(now,old)&&!markerEqual(now,next))conflicts.push({asset_id:asset.asset_id,marker_id:old.id,message:'Marker was edited in Premiere',native:readMarker(old.id,now,old.source),requested:next||null});}const exportHash=base.transcript_export_hash||(base.transcript_export?transcriptFingerprint(base.transcript_export):null);if(!base.transcript_pending&&exportHash&&state.transcript&&transcriptFingerprint(state.transcript)!==exportHash&&asset.transcript_json)conflicts.push({asset_id:asset.asset_id,field:'transcript',message:'Transcript was edited in Premiere'});return conflicts;}
 // GUIDs are UXP values. An empty bridge value is not evidence of replacement.
 function guidOf(project){
  try{const guid=project?.guid;return guid==null?null:String(guid);}catch{return null;}
 }
 function canonicalGuid(value){
  if(typeof value!=='string')return null;
  let id=value.trim().toLowerCase();
  if(id.startsWith('{')&&id.endsWith('}'))id=id.slice(1,-1);
  return /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(id)&&!/^0{8}-(?:0{4}-){3}0{12}$/.test(id)?id:null;
 }
 function identityError(code,identity,message){
  return Object.assign(Error(message),{code,identity});
 }
 // Inspect only the managed hierarchy. Tags are dynamic views of the same
 // masters. Never treat a result from a Search Bin as another source.
 async function rootOwnership(folder,projectId,checkpoint,inspect,depth=0,inMedia=false){
  let owned=0,mediaBins=0;
  for(const item of await folder.getItems()){
   await checkpoint();
   const clip=castClip(item);
   if(clip){
    const m=await metadata(clip),owner=m.read('FieldLabProjectId'),id=m.read('FieldLabAssetId');
    if(await clip.isSequence()){
     if(inMedia||owner!==projectId)return false;
     let manifest;
     try{manifest=JSON.parse(m.read('FieldLabManifest'));}catch{return false;}
     if(!manifest||typeof manifest.operation_id!=='string'||!manifest.operation_id||
        !['building','complete'].includes(manifest.state)||!['reveal','selects','sync'].includes(manifest.command?.kind)||
        !Array.isArray(manifest.command.ranges)||!manifest.command.ranges.length)return false;
    }else{
     if(inspect&&inMedia){
      if(!await inspect(clip,owner,id,m))return false;
      if(!owner)continue; // A pending import never counts as identity evidence.
     }
     if(owner!==projectId||!id)return false;
    }
    owned++;
   }else{
    if(depth===0&&item.name==='Tags')continue;
    const child=castFolder(item);
    if(!child)return false;
    const media=depth===0&&item.name==='Media';
    if(media&&++mediaBins>1)return false;
    const count=await rootOwnership(child,projectId,checkpoint,inspect,depth+1,inMedia||media);
    if(count===false)return false;
    owned+=count;
   }
  }
  return owned;
 }
 // Imported clips can survive a crash before metadata is applied. Accept those
 // only when the current request uniquely names that exact new path.
 function evidence(e,identity={}){
  const prior=new Map((e.base_readback?.assets||[]).map(a=>[a.asset_id,a.path]));
  const redirects=redirectsFor(e);
  const queued=new Map(),seen=new Set(),paths=new Set(),matched=[],aliases=new Set();
  const pending=new Set(),oldPaths=new Set(prior.values());
  for(const a of e.assets){
   queued.set(a.asset_id,a.path);
   if(!prior.has(a.asset_id)&&!oldPaths.has(a.path))pending.add(a.path);
   for(const alias of a.native_aliases||[]){
    if(!alias.redirect)queued.set(alias.asset_id,a.path);
    else pending.add((linkedMicrophone(a)?a.microphone_root:e.project_root)+'/'+alias.relative_path);
    aliases.add(alias.asset_id);
   }
  }
  async function inspect(clip,owner,id,m){
   const path=await clip.getMediaFilePath();
   if(!owner&&!id&&!m.read('FieldLabManifest'))return pending.delete(path);
   if(owner!==e.project_id||!id||seen.has(id)||(!path&&!redirects.has(id)))return false;
   seen.add(id);
   if(queued.has(id)&&queued.get(id)!==path)return false;
   // A redirect may be offline, already repaired, or manually relinked.
   // It must belong to this project but never counts as proof of identity.
   // An authorized relink can move an old master to its keeper between
   // snapshots. It has no independent evidence at its former location.
   if(prior.has(id)&&!aliases.has(id)){
    if(prior.get(id)!==path)return false;
    matched.push(id);
    paths.add(path);
    identity.matched=matched.length;
   }
   return true;
  }
  identity.total=[...prior.keys()].filter(id=>!aliases.has(id)).length;
  return {inspect,matched,paths};
 }
 const confirmations=new WeakMap();
 async function checkIdentity(e,active,confirmation){
  validate(e);
  const project=active===undefined?await ppro.Project.getActiveProject():active;
  const expected=e.base_readback?.native_project_guid??null,observed=guidOf(project);
  const identity={expected,observed,path_matches:project?.path===e.native_project_path,
   matched:0,total:e.base_readback?.assets?.length||0,operation_id:e.operation_id,confirmable:false,decision:'waiting'};
  const wait=()=>identityError('PROJECT_WAIT',identity,'Waiting for Premiere to finish opening your project.');
  const reject=()=>{
   identity.decision='mismatch';
   throw identityError('PROJECT_CONFIRM',identity,identity.confirmable?
    'Check the open project before continuing sync.':'Open the paired Premiere project, then check again.');
  };
  if(!project||!project.path)throw wait();
  if(!identity.path_matches)throw identityError('PROJECT_WAIT',identity,'This project is not paired. Open the paired project to sync.');
  if(!canonicalGuid(observed))throw wait();
  if(!expected&&!e.base_readback?.assets?.length){identity.decision='first';return identity;}
  if(observed===expected){identity.decision='match';return identity;}
  // Destructive cleanup also requires an exact GUID in the backend receipt.
  if(e.relink)return reject();
  if(canonicalGuid(observed)===canonicalGuid(expected)){identity.decision='format';return identity;}
  if(e.command||!identity.total)return reject();
  const {inspect,paths,matched}=evidence(e,identity);
  let owned,steps=0;
  try{
   const root=await project.getRootItem();
   const candidates=(await root.getItems()).filter(i=>i.name==='Field Lab');
   if(candidates.length!==1)return reject();
   const folder=castFolder(candidates[0]);
   if(!folder)return reject();
   owned=await rootOwnership(folder,e.project_id,async()=>{
    if(++steps%BATCH===0)await yieldPanel();
   },inspect);
   const current=await ppro.Project.getActiveProject();
   if(current?.path!==e.native_project_path||guidOf(current)!==observed)throw wait();
  }catch(error){
   if(error.identity)throw error;
   throw wait();
  }
  if(owned===false||!matched.length)return reject();
  if((paths.size>=2&&matched.length===identity.total)||
     (paths.size>=5&&matched.length>=.95*identity.total)){
   identity.decision='continuity';
   return identity;
  }
  // Confirmation is local, single-use and scoped to the precise reviewed evidence.
  const scope=stable([e.project_id,e.native_project_path,e.operation_id,e.revision,e.desired_hash,expected,observed,identity.total,matched.sort()]);
  if(confirmation&&confirmations.get(confirmation)===scope){
   confirmations.delete(confirmation);
   identity.decision='confirmed';
   return identity;
  }
  identity.confirmable=true;
  confirmations.set(identity,scope);
  return reject();
 }
 async function relink(project,e,checkpoint){
  const root=e.project_root, byPath=new Map(), guid=String(project.guid);
  if(!root||!e.assets.length||!project.guid)throw Error('Check the paired project before cleanup');
  for(const a of e.assets){
   if(!a.keeper_id||a.keeper_id===a.asset_id||! /^[a-f0-9]{64}$/.test(a.sha256)||
      ![a.path,a.old_path].every(p=>typeof p==='string'&&p.startsWith(root+'/')&&!p.split('/').some(v=>v==='..'||v==='.'))||
      a.path===a.old_path||byPath.has(a.old_path))throw Error('Invalid duplicate request');
   byPath.set(a.old_path,a);
  }
  const normal=p=>String(p||'').normalize('NFC').toLowerCase();
  const protectedPaths=new Set([...byPath.keys()].map(normal));
  const verified=new Map(), targets=new Map(e.assets.map(a=>[a.asset_id,a.path]));
  const destinations=new Set(targets.values());
  async function scan(after){
   const changes=[], visited=new Set();
   async function visit(folder){
    const id=projectItem(folder).getId?.();
    if(id&&visited.has(id))return;
    if(id)visited.add(id);
    for(const item of await folder.getItems()){
     await checkpoint();
     const clip=castClip(item);
     if(!clip){const child=castFolder(item);if(child)await visit(child);continue;}
     if(await clip.isSequence())continue;
     const path=await clip.getMediaFilePath();
     if(typeof clip.hasProxy!=='function')throw Error('Update Premiere to check proxy links before cleanup.');
     if(await clip.hasProxy()&&protectedPaths.has(normal(await clip.getProxyPath())))throw Error('A copy is in use as a proxy. Both files are still on disk.');
     if(after&&destinations.has(path)){
      const m=await metadata(clip), asset=m.read('FieldLabAssetId');
      if(m.read('FieldLabProjectId')===e.project_id&&targets.get(asset)===path&&!await clip.isOffline())
       verified.set(asset,{asset_id:asset,path});
     }
     if(!protectedPaths.has(normal(path)))continue;
     const a=byPath.get(path), m=await metadata(clip);
     if(after||!a||m.read('FieldLabProjectId')!==e.project_id||m.read('FieldLabAssetId')!==a.asset_id||!await clip.canChangeMediaPath())
      throw Error('Another clip still uses this copy. Both files are still on disk.');
     changes.push({clip,a});
    }
   }
   await visit(await project.getRootItem());
   return changes;
  }
  const changes=await scan(false);
  await checkpoint(true);
  for(const {clip,a} of changes){
   if(await clip.getMediaFilePath()===a.old_path&&!await clip.changeMediaFilePath(a.path,false))
    throw Error('Premiere could not reconnect the clip. Both files are still on disk.');
  }
  await checkpoint(true);
  if(!await project.save())throw Error('Save the paired Premiere project and try again.');
  await scan(true);
  for(const {clip,a} of changes)if(await clip.getMediaFilePath()!==a.path||await clip.isOffline())
   throw Error('Check the linked original in Premiere. Both files are still on disk.');
  if(e.assets.some(a=>a.imported&&!verified.has(a.asset_id)))throw Error('Check the original clips in the paired project. Both files are still on disk.');
  return {status:'saved',readback:{assets:e.assets.map(({asset_id,path})=>({asset_id,path})),aliases:[...verified.values()],project_guid:guid,remaining_paths:[],relinked:true}};
 }
 // Look outside Media only for retired masters missing from that bin. An
 // editor may have moved them. Never import a missing alias or move one back.
 async function findMoved(root,mapped,redirects,e,checkpoint){
  const missing=new Set([...redirects.keys()].filter(id=>!mapped.has(id)));
  if(!missing.size)return;
  const possible=new Set();
  for(const id of missing){
   const {keeper,oldPaths}=redirects.get(id);
   if(possible.has(keeper.path))continue;
   possible.add(keeper.path);
   for(const path of oldPaths)possible.add(path);
  }
  const visited=new Set();
  async function visit(folder,managed=false){
   const key=projectItem(folder).getId?.();
   if(key&&visited.has(key))return;
   if(key)visited.add(key);
   for(const item of await folder.getItems()){
    if(!missing.size)return;
    await checkpoint();
    const clip=castClip(item);
    if(!clip){
     if(managed&&['Media','Tags'].includes(item.name))continue;
     const child=castFolder(item);
     if(child)await visit(child,folder===root&&item.name==='Field Lab');
     continue;
    }
    if(await clip.isSequence())continue;
    // Avoid parsing metadata for unrelated media in an editor's own bins.
    const path=await clip.getMediaFilePath();
    if(path&&!possible.has(path))continue;
    const meta=await metadata(clip),id=meta.read('FieldLabAssetId');
    if(!missing.has(id)||meta.read('FieldLabProjectId')!==e.project_id)continue;
    mapped.set(id,{clip});
    missing.delete(id);
   }
  }
  await visit(root);
 }
 async function reconnect(e,mapped,redirects,checkpoint,expanded,conflicts){
  const manual=new Map();
  for(const [id,{keeper,alias,oldPaths}] of redirects){
   const clip=mapped.get(id)?.clip;
   if(!clip)continue;
   await checkpoint();
   const meta=await metadata(clip);
   if(meta.read('FieldLabProjectId')!==e.project_id||meta.read('FieldLabAssetId')!==id||await clip.isSequence())
    throw Error('Check the original clip in the paired Premiere project.');
   const current=await clip.getMediaFilePath();
   if(current!==keeper.path&&!oldPaths.has(current)&&(current||!await clip.isOffline())){
    // Respect a link the editor chose. Its metadata belongs to that edit.
    manual.set(id,keeper.asset_id);
    continue;
   }
   if(current!==keeper.path||await clip.isOffline()){
    const message='In Premiere, use Link Media to reconnect '+clip.name+' to '+keeper.path+', then retry sync.';
    await checkpoint(true);
    try{
     if(!await clip.canChangeMediaPath()||await clip.getMediaFilePath()!==current||
        !await clip.changeMediaFilePath(keeper.path,false)||
        await clip.getMediaFilePath()!==keeper.path||await clip.isOffline())throw Error(message);
    }catch{throw Error(message);}
   }
   const asset={...keeper,asset_id:id,relative_path:alias.relative_path,alias:true};
   conflicts.push(...checkConflicts(await snapshotAsset(clip,asset,e.project_id),asset));
   expanded.push(asset);
  }
  return manual;
 }
 async function apply(e,progress=async()=>{},active,confirmation){
  const project=active||await ppro.Project.getActiveProject();
  const identity=await checkIdentity(e,project,confirmation);
  await progress('identity',0,0,identity);
  const result=await applyChecked(e,progress,project,identity);
  return {...result,identity};
 }
 async function applyChecked(e,progress,project,identity){
  let work=0;
  async function checkpoint(force=false){
   if(!force&&++work%BATCH)return;
   await yieldPanel();
   const current=await ppro.Project.getActiveProject();
   const observed=guidOf(current),path_matches=current?.path===e.native_project_path;
   if(!path_matches||observed!==identity.observed||project.path!==e.native_project_path||guidOf(project)!==identity.observed)
    throw identityError('PROJECT_CHANGED',{...identity,observed,path_matches,decision:'changed'},'Return to the paired project and retry sync.');
  }
  const helpers={metadata,metaAction,transact,ensureBin,castClip,castFolder,projectItem,checkpoint,progress};
  if(e.projection_version===4){await progress('relink');await checkpoint(true);return relink(project,e,checkpoint);}
  if(e.command){
   await progress(e.command.kind==='reveal'?'reveal':'selects');
   await checkpoint(true);
   return commandAdapter(ppro,{...helpers,sourceSeek:claims.sourceSeek!==false}).execute(project,e);
  }
  await progress('inventory');
  await checkpoint(true);
  const root=await project.getRootItem(),claimKey=e.native_project_path+'|'+identity.observed,claim=claims.get(claimKey);
  if(claim&&claim!==e.project_id)throw Error('This native project is paired to a different Field Lab project');
  const oldManaged=(await root.getItems()).find(i=>i.name==='Field Lab');
  if(oldManaged&&!claim&&!['continuity','confirmed'].includes(identity.decision)){
   const folder=castFolder(oldManaged);
   const inspect=identity.decision==='first'?undefined:evidence(e).inspect;
   const recovered=folder&&await rootOwnership(folder,e.project_id,checkpoint,inspect);
   if(!folder||recovered===false||(!recovered&&((await folder.getItems()).length||e.base_readback)))
    throw Error('Existing Field Lab bin is unclaimed. Review it before pairing');
  }
  await checkpoint(true);
  await ensureSchema();
  claims.set(claimKey,e.project_id);
  const managed=await ensureBin(project,root,'Field Lab');
 const media=await ensureBin(project,managed,'Media');const tagsBin=await ensureBin(project,managed,'Tags');
 // Inventory by asset and path once. A fresh UXP cast can yield a different
 // object for the same bin, so compare hierarchy by path, never object identity.
 const mapped=new Map(),unmarked=new Map();
 async function inventory(folder,parent){
  for(const item of await folder.getItems()){
   await checkpoint();
   const clip=castClip(item);
   if(!clip){
    const child=castFolder(item);
    if(child)await inventory(child,parent+item.name+'/');
    continue;
   }
   const m=await metadata(clip),id=m.read('FieldLabAssetId');
   if(id){
    if(mapped.has(id))throw Error('Duplicate owned source item');
    mapped.set(id,{clip,parent});
   }else{
    const path=await clip.getMediaFilePath();
    unmarked.set(path,unmarked.has(path)?null:{clip,parent});
   }
  }
 }
 await inventory(media,'');
 // Keep each existing master (and every cut using it) in the metadata pass.
 // An alias must already exist. Never manufacture a replacement for a missing edit.
 const redirects=redirectsFor(e);
 const expanded=[];
 for(const asset of e.assets){
  expanded.push(asset);
  for(const alias of asset.native_aliases||[]){
   if(alias.redirect)continue;
   if(!mapped.has(alias.asset_id))throw Error('Check the linked clip in the Field Lab media bin before syncing.');
   expanded.push({...asset,asset_id:alias.asset_id,relative_path:alias.relative_path,alias:true});
  }
 }
 const conflicts=[],newMasters=new Set(),folders=new Map(),imports=new Map();
 const prior=new Set((e.base_readback?.assets||[]).map(a=>a.asset_id));
 const claimed=new Set();
 await progress('imports',0,expanded.length);
 for(const asset of expanded){
  await checkpoint();
  const parts=(asset.relative_path||asset.name).split('/');
  if(parts.some(p=>!p||p==='.'||p==='..'))throw Error('Invalid ingest hierarchy');
  let destination=media,parent='';
  for(const segment of parts.slice(0,-1)){
   parent+=segment+'/';
   if(!folders.has(parent))folders.set(parent,await ensureBin(project,destination,segment));
   destination=folders.get(parent);
  }
  let owned=mapped.get(asset.asset_id);
  if(!owned&&prior.has(asset.asset_id)){
   conflicts.push({asset_id:asset.asset_id,message:'Owned source was moved or removed in Premiere'});
   continue;
  }
  if(!owned){
   // Only adopt an unambiguous exact-path import left in our Media bin by an interruption.
   if(claimed.has(asset.path)||unmarked.get(asset.path)===null)throw Error('Ambiguous source import: '+asset.name);
   claimed.add(asset.path);
   owned=unmarked.get(asset.path);
   if(!owned){
    if(!imports.has(destination))imports.set(destination,[]);
    imports.get(destination).push(asset);
    continue;
   }
   mapped.set(asset.asset_id,owned);
  }
  const {clip}=owned;
  if(await clip.getMediaFilePath()!==asset.path)throw Error('Owned asset points to a different source file');
  if(owned.parent!==parent)transact(project,[{make:()=>media.createMoveItemAction(projectItem(clip),destination)}],'Field Lab: preserve ingest hierarchy');
  // Keep conflict detection project-wide, release native marker and XMP
  // objects immediately, then read fresh state before each metadata write.
  conflicts.push(...checkConflicts(await snapshotAsset(clip,asset,e.project_id),asset));
 }
 if(conflicts.length)return {status:'conflict',message:'Premiere edits need review',readback:{conflicts}};
 let completed=expanded.length;
 for(const group of imports.values())completed-=group.length;
 for(const [destination,assets] of imports){
  // Read the resulting folder once, even when a single card has hundreds of clips.
  const pending=new Set(assets.map(a=>a.path)),found=new Map();
  for(let i=0;i<assets.length;i+=BATCH){
   const batch=assets.slice(i,i+BATCH);
   await progress('imports',completed,expanded.length);
   await checkpoint(true);
   if(!await project.importFiles(batch.map(a=>a.path),true,projectItem(destination),false))
    throw Error('Import interrupted. Retry sync to pick up the remaining clips.');
   completed+=batch.length;
  }
  for(const entry of await destination.getItems()){
   const clip=castClip(entry);
   if(!clip)continue;
   await checkpoint();
   const path=await clip.getMediaFilePath();
   if(!pending.has(path))continue;
   if(found.has(path))throw Error('Two Premiere clips point to the same imported file.');
   found.set(path,clip);
  }
  for(const asset of assets){
   const clip=found.get(asset.path);
   if(!clip)throw Error('Import could not be read back: '+asset.name);
   mapped.set(asset.asset_id,{clip});
   newMasters.add(asset.asset_id);
  }
 }
 // Import keepers before changing links, so a redirected master cannot be
 // mistaken for a just-imported keeper in the same folder.
 await findMoved(root,mapped,redirects,e,checkpoint);
 const manual=await reconnect(e,mapped,redirects,checkpoint,expanded,conflicts);
 if(conflicts.length)return {status:'conflict',message:'Premiere edits need review',readback:{conflicts}};
 const report={assets:[],bins:[],capabilities:{native_transcript:!!ppro.Transcript?.importFromJSON,smart_bins:typeof tagsBin.createSmartBinAction==='function'},native_project_guid:identity.observed};
 if(manual.size)report.manual_links=[...manual].map(([asset_id,keeper_id])=>({asset_id,keeper_id}));
 for(const [index,asset] of expanded.entries()){
  if(index%BATCH===0)await progress('metadata',index,expanded.length);
  await checkpoint();
  const {clip}=mapped.get(asset.asset_id);
  if(await clip.getMediaFilePath()!==asset.path)throw Error('Owned asset points to a different source file');
  const state=await snapshotAsset(clip,asset,e.project_id);
  const edits=checkConflicts(state,asset);
  if(edits.length)return {status:'conflict',message:'Premiere edits need review',readback:{conflicts:edits}};
  const values=fieldsFor(asset),desiredMarkers=(asset.markers||[]).map(cleanMarker),actions=[];for(const old of state.baseline?.markers||[]){if(!desiredMarkers.some(m=>m.id===old.id)&&state.markerData.owned[old.id])actions.push({make:()=>state.markerData.owner.createRemoveMarkerAction(state.markerData.owned[old.id].object)});}
 for(const m of desiredMarkers){const now=state.markerData.owned[m.id];if(now&&markerEqual(now,m))continue;if(now)actions.push({make:()=>state.markerData.owner.createRemoveMarkerAction(now.object)});actions.push({make:()=>{try{return state.markerData.owner.createAddMarkerAction(m.name,'Comment',ppro.TickTime.createWithSeconds(m.start),ppro.TickTime.createWithSeconds(m.end-m.start),m.comments+ownership(e.project_id,m.id));}catch(error){throw Error('Create marker '+m.name+' at '+m.start+'–'+m.end+': '+String(error.message||error));}}});}
 let transcriptImported=false;if(asset.transcript_json&&!transcriptInfo(asset.transcript_json))throw Error('No valid timed transcript words for '+asset.name);if(asset.transcript_json&&(!state.baseline?.transcript_imported||(state.baseline.transcript_input_hash||(state.baseline.transcript_input?transcriptFingerprint(state.baseline.transcript_input):null))!==fingerprint(asset.transcript_json))){actions.push({make:()=>{try{return ppro.Transcript.createImportTextSegmentsAction(ppro.Transcript.importFromJSON(JSON.stringify(asset.transcript_json)),state.clip);}catch(error){throw Error('Import transcript '+asset.name+': '+String(error.message||error));}}});transcriptImported=true;}
 const baseline={fields:values,markers:desiredMarkers,transcript_imported:transcriptImported||state.baseline?.transcript_imported||false,transcript_pending:transcriptImported,transcript_export_hash:state.transcript?transcriptFingerprint(state.transcript):null,transcript_input_hash:asset.transcript_json?fingerprint(asset.transcript_json):null,operation_id:e.operation_id};
 // A new snapshot revision alone does not justify rewriting every clip's XMP.
 const unchanged=!actions.length && state.baseline &&
   same({...state.baseline,operation_id:e.operation_id},baseline) &&
   Object.entries({...values,FieldLabProjectId:e.project_id,FieldLabAssetId:asset.asset_id})
    .every(([key,value])=>state.meta.read(key)===value);
 if(!unchanged)actions.push(metaAction(state.clip,state.meta.doc,{...values,FieldLabProjectId:e.project_id,FieldLabAssetId:asset.asset_id,FieldLabManifest:JSON.stringify(baseline)}));transact(project,actions,'Field Lab: '+asset.name);
 if(transcriptImported){let verified=false;for(let attempt=0;attempt<61;attempt++){try{state.transcript=await ppro.Transcript.exportToJSON(state.clip);verified=transcriptMatches(state.transcript,asset.transcript_json);}catch{}if(verified)break;if(attempt<60)await new Promise(resolve=>setTimeout(resolve,50));}if(!verified)throw Error('Native transcript readback failed for '+asset.name);baseline.transcript_pending=false;baseline.transcript_export_hash=transcriptFingerprint(state.transcript);const latest=await metadata(state.clip);transact(project,[metaAction(state.clip,latest.doc,{FieldLabManifest:JSON.stringify(baseline)})],'Field Lab: remember transcript');}
 if(!unchanged){
  const expected={...values,FieldLabProjectId:e.project_id,FieldLabAssetId:asset.asset_id,FieldLabManifest:JSON.stringify(baseline)};
  let after;
  for(let attempt=0;attempt<61;attempt++){
   after=await metadata(state.clip);
   if(Object.entries(expected).every(([key,value])=>after.read(key)===value))break;
   if(attempt<60)await new Promise(resolve=>setTimeout(resolve,50));
  }
  for(const [key,value]of Object.entries(expected))if(after.read(key)!==value)throw Error('Metadata readback failed for '+asset.name+': '+key+' '+JSON.stringify({expected:value,actual:after.read(key),packet:after.doc.serialize()}));
 }
 const markerAfter=unchanged?state.markerData:await readMarkers(state.clip,e.project_id);for(const marker of desiredMarkers)if(!markerEqual(markerAfter.owned[marker.id],marker))throw Error('Marker readback failed: '+marker.name);if(!asset.alias)report.assets.push({asset_id:asset.asset_id,path:await state.clip.getMediaFilePath(),tags:asset.tags,notes:asset.notes,markers:desiredMarkers,transcript_imported:baseline.transcript_imported,transcript_verified:!!transcriptInfo(state.transcript),transcript_summary:transcriptSummary(state.transcript),transcript_input_hash:baseline.transcript_input_hash,transcript_export_hash:baseline.transcript_export_hash,fields:values});}
 await progress('tags');
 const tags=new Map();
 for(const asset of e.assets)for(const tag of asset.tags||[]){
  if(!tags.has(tag.id))tags.set(tag.id,{tag,members:[]});
  tags.get(tag.id).members.push(asset);
 }
 const refreshed=new Set();
 for(const {tag,members} of tags.values()){
  await checkpoint();
  let bin;
  try{bin=await ensureBin(project,tagsBin,tag.name,token(tag.id));}
  catch(error){throw Error('Tag bin '+tag.name+': '+String(error.message||error));}
  const expected=new Set(members.map(a=>a.path));
  let paths=[],complete=false;
  for(let attempt=0;attempt<=30;attempt++){
   paths=[];
   for(const item of await bin.getItems()){
    await checkpoint();
    const clip=castClip(item);
    if(!clip)continue;
    const path=await clip.getMediaFilePath();
    if(manual.size&&!expected.has(path)){
     const meta=await metadata(clip);
     if(meta.read('FieldLabProjectId')===e.project_id&&manual.has(meta.read('FieldLabAssetId')))continue;
    }
    paths.push(path);
   }
   const actual=new Set(paths);
   const extra=paths.some(path=>!expected.has(path));
   if(!extra&&actual.size===expected.size){complete=true;break;}
   // Premiere can miss an initial tag write in its search index even when
   // the clip reads back correctly. Re-notify only that field, once per clip.
   if(attempt===5&&!extra){
    for(const asset of members){
     if(actual.has(asset.path)||refreshed.has(asset.asset_id))continue;
     const {clip}=mapped.get(asset.asset_id);
     await checkpoint(true);
     if(await clip.getMediaFilePath()!==asset.path)continue;
     const meta=await metadata(clip),ids=fieldsFor(asset).FieldLabTagIds;
     if(meta.read('FieldLabProjectId')!==e.project_id||meta.read('FieldLabAssetId')!==asset.asset_id||
        meta.read('FieldLabTagIds')!==ids)continue;
     transact(project,[metaAction(clip,meta.doc,{FieldLabTagIds:ids})],'Field Lab: refresh tag search');
     refreshed.add(asset.asset_id);
    }
   }
   if(attempt<30)await new Promise(resolve=>setTimeout(resolve,100));
  }
  if(!complete)return {status:'conflict',message:'Native Search Bin membership needs validation: '+tag.name,
   readback:{...report,tag_bin:{name:tag.name,expected:[...expected].sort(),actual:paths}}};
  report.bins.push({tag_id:tag.id,name:tag.name,paths});
 }
 if(e.synced_takes?.length){
  await progress('takes',0,e.synced_takes.length);
  const editor=commandAdapter(ppro,helpers);
  const {results,deferred}=await editor.syncTakes(project,managed,e,new Map(expanded.map(a=>[a.asset_id,mapped.get(a.asset_id).clip])),newMasters);
  report.synced_takes=results;
  if(deferred.length)report.deferred_takes=deferred;
 }
 await progress('save');
 await checkpoint(true);
 if(!await project.save())return {status:'applied',message:'Applied in Premiere; project save did not complete',readback:report};return {status:'saved',readback:report};
 }
 async function showColumns(){const current=await ppro.Metadata.getProjectPanelMetadata();if(typeof current!=='string'||!current.includes('</md.paths>'))throw Error('Unsupported native column layout');let updated=current;for(const key of ['FieldLabTags','FieldLabNotes','FieldLabVisiblePeople','FieldLabSpeakers']){if(updated.includes('<entry_name>'+key+'</entry_name>'))continue;const entry='<metadata_path><internal>true</internal><namespace>'+NS+'</namespace><description>'+LABELS[key]+'</description><entry_name>'+key+'</entry_name><parent_id>'+NS+'</parent_id></metadata_path>';updated=updated.replace('</md.paths>',entry+'</md.paths>');}if(updated!==current&&!await ppro.Metadata.setProjectPanelMetadata(updated))throw Error('Premiere did not accept the column layout');return {previous:current,current:await ppro.Metadata.getProjectPanelMetadata()};}
 async function audit(){const project=await ppro.Project.getActiveProject();if(!project)throw Error('Open a Premiere project to audit');const reader=commandAdapter(ppro,{metadata,metaAction,transact,ensureBin,castClip,castFolder,projectItem});const sequences=[];for(const sequence of await project.getSequences()){const rows=await reader.layout(sequence);sequences.push({name:sequence.name,guid:String(sequence.guid),layout:rows.map(({item,...row})=>row)});}const sources=[],visited=new Set();async function visit(folder){const id=projectItem(folder).getId?.();if(id&&visited.has(id))return;if(id)visited.add(id);for(const item of await folder.getItems()){const clip=castClip(item);if(clip){if(await clip.isSequence())continue;const values=await metadata(clip);const master={};for(const [kind,type]of [['video',ppro.Constants.MediaType?.VIDEO],['audio',ppro.Constants.MediaType?.AUDIO]]){try{if(type==null||typeof clip.getInPoint!=='function'||typeof clip.getOutPoint!=='function')throw Error('API unavailable');master[kind]={in:(await clip.getInPoint(type)).seconds,out:(await clip.getOutPoint(type)).seconds};}catch(error){master[kind]={unavailable:String(error.message||error)};}}let exported=null,exportError=null;try{exported=await ppro.Transcript.exportToJSON(clip);}catch(error){exportError=String(error.message||error);}sources.push({name:clip.name,native_item_id:projectItem(clip).getId?.()||null,transcript_summary:transcriptSummary(exported),transcript_error:exportError,asset_id:values.read('FieldLabAssetId')||null,path:await clip.getMediaFilePath(),master_in_out:master});}else{const child=castFolder(item);if(child&&item.name!=='Tags')await visit(child);}}}await visit(await project.getRootItem());const uniqueSources=[...new Map(sources.map(s=>[(s.asset_id||'')+'|'+s.path,s])).values()];let sourceMonitor={available:!!ppro.SourceMonitor?.getProjectItem};if(sourceMonitor.available){try{const item=await ppro.SourceMonitor.getProjectItem();if(!item)sourceMonitor.empty=true;else{const clip=castClip(item);sourceMonitor={available:true,empty:false,name:item.name,native_item_id:item.getId?.()||null,is_clip:!!clip};if(clip){sourceMonitor.path=await clip.getMediaFilePath();sourceMonitor.is_sequence=await clip.isSequence();try{sourceMonitor.transcript_export=await ppro.Transcript.exportToJSON(clip);sourceMonitor.transcript_summary=transcriptSummary(sourceMonitor.transcript_export);}catch(error){sourceMonitor.transcript_error=String(error.message||error);}const meta=await metadata(clip);sourceMonitor.asset_id=meta.read('FieldLabAssetId')||null;}}}catch(error){sourceMonitor.error=String(error.message||error);}}return {protocol:1,source_monitor:sourceMonitor,audited_at:new Date().toISOString(),native_project:{name:project.name,path:project.path,guid:String(project.guid)},sequences,sources:uniqueSources};}
 return {apply,checkIdentity,ensureSchema,metadata,transact,showColumns,audit};
}
module.exports={BUILD_ID,transcriptInfo,transcriptMatches,nativeAdapter,validate,stable,same,token,ownership};
