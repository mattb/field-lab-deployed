'use strict';
const BUILD_ID='native-852b33709a96';
// Deterministic native adapter. Source descriptions and transcripts are data.
const NS='http://ns.adobe.com/premierePrivateProjectMetaData/1.0/';
// Custom schema fields use their exact registered name; Column.* is for built-ins.
const PREFIX='';
const FIELDS=['FieldLabProjectId','FieldLabAssetId','FieldLabTags','FieldLabTagIds','FieldLabPersonIds','FieldLabNotes','FieldLabVisiblePeople','FieldLabSpeakers','FieldLabManifest'];
const LABELS={FieldLabTags:'Tags',FieldLabNotes:'Notes',FieldLabVisiblePeople:'Visible people',FieldLabSpeakers:'Speakers'};
const {stable,fingerprint,transcriptFingerprint}=require('./native-values.js');
const {commandAdapter}=require('./commands.js');
function same(a,b){return stable(a)===stable(b);}
function token(id,kind='tag'){if(typeof id!=='string'||!/^[-a-zA-Z0-9_:.]+$/.test(id))throw Error('Invalid '+kind+' identity');return (kind==='person'?'FLPERSON_':'FLTAG_')+Array.from(id).map(c=>c.charCodeAt(0).toString(16).padStart(4,'0')).join('')+'_END';}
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
function validate(e){if(e?.projection_version!=null&&![1,2,3,5].includes(e.projection_version)&&!(e.projection_version===4&&e.relink===true&&!e.command))throw Error('Unsupported native projection version');if(!e||e.protocol!==1||typeof e.project_id!=='string'||!e.project_id||!Number.isInteger(e.revision)||e.revision<1||!e.operation_id||!e.desired_hash||!Array.isArray(e.assets)||e.assets.length>10000||typeof e.native_project_path!=='string'||!e.native_project_path.startsWith('/')||!e.native_project_path.endsWith('.prproj'))throw Error('Invalid bridge request');const seen=new Set();for(const a of e.assets){if(!a.asset_id||seen.has(a.asset_id)||typeof a.path!=='string'||!a.path.startsWith('/')||(e.projection_version!==4&&(!Number.isFinite(a.duration)||a.duration<=0)))throw Error('Invalid asset');seen.add(a.asset_id);if(e.project_root&&(a.path!==e.project_root&&!a.path.startsWith(e.project_root+'/'))&&!linkedMicrophone(a))throw Error('Source lies outside paired Field Lab project');for(const m of a.markers||[])if(!m.id||typeof m.name!=='string'||!Number.isFinite(m.start)||!Number.isFinite(m.end)||m.start<0||m.end<m.start||m.end>a.duration+0.05)throw Error('Invalid marker range');for(const t of a.tags||[])token(t.id);
 if(a.people!==undefined&&!Array.isArray(a.people))throw Error('Invalid people');
 for(const person of a.people||[]){
  token(person.id,'person');
  if(typeof person.name!=='string'||!person.name.trim())throw Error('Invalid person name');
 }
 }validateTakes(e);redirectsFor(e);return e;}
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
 async function metadata(item){let packet;try{packet=await ppro.Metadata.getProjectMetadata(projectItem(item));}catch(error){throw Error('Read project metadata for '+item.name+': '+String(error.message||error));}const doc=new xmp.XMPMeta(packet||undefined);const read=k=>{
   const p=doc.getProperty(NS,PREFIX+k),v=p==null?'':String(p.value??p);
   return v===EMPTY_FIELD?'':v;
  };return {doc,read};}
 // Premiere 27 rejects clearing a populated text field with an empty
 // XMP string. Keep its project column visually blank and remove every
 // searchable token. Never change how an absent property is initialized.
 const EMPTY_FIELD='\u200B';
 function metaAction(item,doc,values){
  const fields=[];
  for(const [key,value] of Object.entries(values)){
   const name=PREFIX+key;
   const clear=value===''&&doc.getProperty(NS,name)?.value;
   doc.setProperty(NS,name,clear?EMPTY_FIELD:String(value));
   fields.push(name);
  }
  return {make:()=>ppro.Metadata.createSetProjectMetadataAction(projectItem(item),doc.serialize(),fields)};
 }
 async function ensureSchema(){for(const key of FIELDS){try{await ppro.Metadata.addPropertyToProjectMetadataSchema(key,LABELS[key]||key.replace('FieldLab','Field Lab '),ppro.Constants.MetadataType.TEXT);}catch(error){throw Error('Register metadata field '+key+': '+String(error.message||error));}}}
 async function ensureBin(project,parent,name,smartQuery){const items=await parent.getItems();const old=items.filter(i=>i.name===name);if(old.length>1)throw Error('Ambiguous bin: '+name);if(old[0]){const folder=castFolder(old[0]);if(!folder)throw Error('Name is already used by a clip: '+name);return folder;}transact(project,[{make:()=>smartQuery?parent.createSmartBinAction(name,smartQuery):parent.createBinAction(name,false)}],'Field Lab: '+name);const made=(await parent.getItems()).find(i=>i.name===name);if(!made)throw Error('Created bin was not readable: '+name);return castFolder(made);}
 // Tags may have groups. People use the same recovery and editor-override
 // rules, with an independent root, receipt and query namespace.
 async function syncSearchBins(project,managed,e,report,checkpoint,kind){
  const people=kind==='person',key=people?'people':'tags',idKey=kind+'_id';
  const rootName=people?'People':'Tags',layoutKey=people?'people_layout':'tag_layout';
  // Check the Library's full request, including clips whose annotations failed.
  // Only create bins from the masters this operation actually supplied.
  const check={kind,expected:new Map(),bins:new Map(),aliases:new Map()};
  for(const asset of e.assets)for(const alias of asset.native_aliases||[])
   check.aliases.set(alias.asset_id,asset.asset_id);
  for(const asset of e.assets)for(const entry of asset[key]||[]){
   if(!check.expected.has(entry.id))check.expected.set(entry.id,new Set());
   check.expected.get(entry.id).add(asset.asset_id);
  }
  const desired=new Map();
  for(const asset of report.assets)for(const entry of asset[key]||[])desired.set(entry.id,entry);
  const base=e.base_readback||{},layout=base[layoutKey]||{};
  const binKey=people?'person_bins':'bins';
  const active=report[binKey];
  const entries=new Map((layout[key]||base[binKey]||[]).map(b=>[b[idKey],b]));
  const groups=new Map((layout.groups||[]).map(g=>[g.id,g]));
  if(!desired.size&&!entries.size&&!groups.size)return check;
  const skipped=name=>(report.skipped_bins ||= []).push(people?{name,kind}:{name});
  function nativeId(folder){
   try{return projectItem(folder).getId?.()||undefined;}catch{return undefined;}
  }
  // One host lookup per sibling on steady-state saves. Mutations below
  // invalidate only the affected parent folders for this snapshot.
  const ids=new Map();
  async function find(parent,prior){
   if(!parent)return null;
   if(prior.native_id){
    if(!ids.has(parent))ids.set(parent,new Map((await parent.getItems()).map(i=>[nativeId(i),i])));
    const item=ids.get(parent).get(prior.native_id);
    return item?castFolder(item):null;
   }
   const found=(await parent.getItems()).filter(i=>i.name===prior.name);
   if(found.length>1)throw Error('Ambiguous Search Bin');
   return found.length===1?castFolder(found[0]):null;
  }
  // When a new label collides, keep the editor's item and create our own.
  async function freeName(parent,label,suffix,other){
   const names=new Set((await parent.getItems()).map(i=>i.name));
   if(other)for(const sibling of await other.getItems())names.add(sibling.name);
   if(!names.has(label))return label;
   let name=label+' ('+suffix+')',n=2;
   while(names.has(name))name=label+' ('+suffix+' '+(n++)+')';
   return name;
  }
  async function rename(parent,item,name){
   if(item.name===name)return;
   if((await parent.getItems()).some(i=>i.name===name))throw Error('Bin name in use');
   transact(project,[{make:()=>projectItem(item).createSetNameAction(name)}],'Field Lab: rename '+name);
   if(item.name!==name)throw Error('Bin name did not update');
  }
  async function skip(name){
   await checkpoint(true);
   skipped(name);
  }
  let root;
  try{
   root=layout.root_id?await find(managed,{native_id:layout.root_id}):
    await ensureBin(project,managed,rootName);
  }catch{await checkpoint(true);}
  report[layoutKey]={root_id:root?nativeId(root):layout.root_id,[key]:[...entries.values()]};
  if(!people)report[layoutKey].groups=[...groups.values()];
  // A moved or removed Search Bin root is an editorial choice.
  if(!root){
   if(!layout.root_id)for(const entry of desired.values())skipped(entry.name);
   return check;
  }
  // Premiere can save just before a receipt is lost. On that operation's
  // retry use only the IDs actually found in the saved destination. If a
  // save failed, the last confirmed layout still describes the open file.
  const replayKey=e.native_project_path+'|'+e.project_id+'|'+key;
  let replay;
  try{
   const last=JSON.parse(claims.get(replayKey)||'null');
   if(last?.operation_id===e.operation_id&&last.root_id===nativeId(root))replay=last;
  }catch{}
  const folders=new Map();
  for(const g of replay?.groups||[]){
   const found=g.native_id&&await find(root,g);
   if(found&&found.name===g.name)groups.set(g.id,g);
  }
  async function group(id,name){
   if(!id)return root;
   if(!name&&folders.has(id))return folders.get(id);
   const old=groups.get(id);
   if(!old&&!name)return null;
   let folder;
   if(old){
    folder=folders.get(id)||await find(root,old);
    if(!folder)return null;
    // An editor-renamed group remains the parent of future matches.
    if(name&&folder.name===old.name&&name!==(old.label||old.name)){
     if(name!==folder.name)await rename(root,folder,await freeName(root,name,'group'));
     groups.set(id,{...old,name:folder.name,label:name});
    }
   }else{
    folder=await ensureBin(project,root,await freeName(root,name,'group'));
    ids.delete(root);
    groups.set(id,{id,name:folder.name,label:name,native_id:nativeId(folder)});
   }
   folders.set(id,folder);
   return folder;
  }
  for(const t of replay?.[key]||[]){
   const found=t.native_id&&await find(await group(t.group_id),t);
   if(found&&found.name===t.name)entries.set(t[idKey],t);
  }
  for(const id of (people?e.retired_person_ids:e.removed_tag_ids)||[]){
   const old=entries.get(id);
   if(!old||desired.has(id))continue;
   await checkpoint();
   try{
    const parent=await group(old.group_id),item=await find(parent,old);
    // Keep editor exceptions across Delete and Undo.
    if(!item){
     if(replay&&!replay[key].some(t=>t[idKey]===id))entries.delete(id);
     continue;
    }
    if(item.name!==old.name||(await item.getItems()).some(i=>directChild(i,item)))continue;
    transact(project,[{make:()=>parent.createRemoveItemAction(projectItem(item))}],'Field Lab: remove Search Bin');
    ids.delete(parent);
    if(await find(parent,old))throw Error('Search Bin remains');
    entries.delete(id);
   }catch{await skip(old.name);}
  }
  for(const entry of desired.values()){
   await checkpoint();
   try{
    const old=entries.get(entry.id);
    const source=old&&await group(old.group_id);
    let item=old&&await find(source,old);
    // Legacy receipts record a name only. A populated physical bin at
    // the old location belongs to the editor, even if its name matches.
    if(item&&!old.native_id&&(await item.getItems()).some(i=>directChild(i,item)))continue;
    if(old&&(!item||item.name!==old.name)){
     // Renamed, moved or removed in Premiere. Never create a second copy.
     if(item){active.push({...old,name:item.name});check.bins.set(entry.id,item);}
     continue;
    }
    const target=await group(entry.group_id,entry.group_name);
    if(!target)continue;
    if(item){
     if(source!==target){
      const actions=[],moving={name:item.name,native_id:nativeId(item)};
      if((await target.getItems()).some(i=>i.name===item.name)){
       moving.name=await freeName(target,entry.name,kind,source);
       actions.push({make:()=>projectItem(item).createSetNameAction(moving.name)});
      }
      actions.push({make:()=>source.createMoveItemAction(projectItem(item),target)});
      transact(project,actions,'Field Lab: move tag bin');
      ids.delete(source);
      ids.delete(target);
      item=await find(target,moving);
      if(!item)throw Error('Tag bin did not move');
     }
     if(entry.name!==item.name&&entry.name!==(old.label||old.name))
      await rename(target,item,await freeName(target,entry.name,kind));
    }else{
     item=await ensureBin(project,target,await freeName(target,entry.name,kind),token(entry.id,kind));
     check.created=true;
     ids.delete(target);
    }
    const row={[idKey]:entry.id,name:item.name,native_id:nativeId(item)};
    if(item.name!==entry.name)row.label=entry.name;
    if(entry.group_id)Object.assign(row,{group_id:entry.group_id,group_name:entry.group_name});
    entries.set(entry.id,row);
    active.push(row);
    check.bins.set(entry.id,item);
   }catch{await skip(entry.name);}
  }
  const inUse=new Set([...entries.values()].map(t=>t.group_id));
  for(const [id,g] of groups){
   if(inUse.has(id))continue;
   await checkpoint();
   try{
    const folder=await find(root,g);
    if(folder&&folder.name===g.name&&!(await folder.getItems()).length)
     transact(project,[{make:()=>root.createRemoveItemAction(projectItem(folder))}],'Field Lab: remove empty group');
    groups.delete(id);
   }catch{await skip(g.name);}
  }
  report[layoutKey][key]=[...entries.values()];
  if(!people)report[layoutKey].groups=[...groups.values()];
  try{claims.set(replayKey,JSON.stringify({...report[layoutKey],operation_id:e.operation_id}));}catch{}
  // A bin whose last assignment was removed can still contain stale matches.
  for(const [id,old] of entries){
   if(desired.has(id)||!old.native_id)continue;
   try{
    const item=await find(await group(old.group_id),old);
    if(item)check.bins.set(id,item);
   }catch{} // The editor can move a bin outside the managed folder.
  }
  // Query the parent again on retry. The original handle can refer to
  // a snapshot from before the last clip's metadata change.
  check.refresh=async id=>{
   const old=entries.get(id);
   if(!old?.native_id)return check.bins.get(id);
   const parent=await group(old.group_id);
   ids.delete(parent);
   return find(parent,old);
  };
  return check;
 }

 // Search results reference the same native project item as the Media bin.
 // Compare those identities, not filenames, search strings or saved XMP.
 async function checkSearchBins(report,mapped,...checks){
  const nativeIds=new Map(),missing=new Map();
  function identity(item){
   try{return projectItem(item).getId?.()||null;}catch{return null;}
  }
  for(const [assetId,{clip}] of mapped){
   const id=identity(clip);
   if(id)nativeIds.set(id,assetId);
  }
  function stale(source,kind){
   if(!missing.has(source))missing.set(source,new Set());
   missing.get(source).add(kind);
  }
  const known=new Set(nativeIds.values()),pending=[];
  report.bin_membership={};
  let n=0;
  for(const {kind,expected,bins,aliases,refresh} of checks){
   const counts={expected:0,matched:0,missing:0,unexpected:0,unavailable:0,examples:[]};
   report.bin_membership[kind]=counts;
   async function observe(id,retry){
    if(++n%BATCH===0)await yieldPanel();
    const wanted=expected.get(id)||new Set(),bin=bins.get(id),found=new Set();
    let readable=false,unknown=0;
    if(bin)try{
     const current=retry?await refresh(id):bin;
     const rows=await current.getItems();
     readable=true;
     for(const row of rows){
      const native=identity(row);
      if(!native){readable=false;continue;}
      const source=nativeIds.get(native);
      if(!source){unknown++;continue;}
      found.add(source);
     }
    }catch{readable=false;}
    // A retained Premiere duplicate can intentionally share the same tags.
    // Its presence does not prove that the keeper itself is in the bin.
    const extra=[...found].filter(source=>!wanted.has(source)&&!wanted.has(aliases.get(source)));
    if(bin&&!retry&&(unknown||extra.length||[...wanted].some(source=>known.has(source)&&!found.has(source)))){
     pending.push(()=>observe(id,true));
     return;
    }
    function issue(asset_id,reason,total=1){
     counts[reason]+=total;
     if(counts.examples.length<24)counts.examples.push({id,asset_id,reason});
    }
    counts.expected+=wanted.size;
    for(const source of wanted){
     if(found.has(source))counts.matched++;
     else if(readable&&known.has(source)){
      issue(source,'missing');
      stale(source,kind);
     }else issue(source,'unavailable');
    }
    if(unknown)issue(undefined,'unexpected',unknown);
    for(const source of extra){issue(source,'unexpected');if(readable)stale(source,kind);}
   }
   for(const id of new Set([...expected.keys(),...bins.keys()]))await observe(id,false);
  }
  // Premiere may still be updating results for the last changed master
  // after save. Wait once across both roots and only reread affected bins.
  if(pending.length){
   await new Promise(resolve=>setTimeout(resolve,1500));
   for(const read of pending)await read();
  }
  return missing;
 }

 async function readMarkers(clip,projectId){const owner=await ppro.Markers.getMarkers(clip);const list=owner.getMarkers();const owned={};for(const m of list){const comments=m.getComments();const suffix='[Field Lab '+projectId+':';const start=comments.lastIndexOf(suffix);if(start>=0&&comments.endsWith(']')){const id=comments.slice(start+suffix.length,-1);if(owned[id])throw Error('Duplicate owned marker: '+id);owned[id]={object:m,name:m.getName(),start:m.getStart().seconds,end:m.getStart().seconds+m.getDuration().seconds,comments:comments.slice(0,start).trimEnd()};}}return {owner,owned};}
 function cleanMarker(m){const ai=(m.source||'').startsWith('ai_');const human=m.source==='operator';return {id:m.id,name:(ai?'AI: ':'')+m.name,start:m.start,end:m.end,comments:(ai?'AI visual note\n':human?'Human note\n':'')+(m.comments||''),source:m.source||''};}
 function readMarker(id,m,source=''){return {id,name:m.name,start:m.start,end:m.end,comments:m.comments,source};}
 // Compare the editor's timing at sub-frame precision. Premiere exposes
 // seconds as floating point, so allow only a small conversion rounding error.
 function markerEqual(a,b){
  return a&&b&&a.name===b.name&&a.comments===b.comments&&
   Math.abs(a.start-b.start)<1e-6&&Math.abs(a.end-b.end)<1e-6;
 }
 async function snapshotAsset(clip,projectId,stage){
  stage('metadata_read');
  const m=await metadata(clip);
  stage('manifest','FieldLabManifest');
  const raw=m.read('FieldLabManifest'),baseline=raw?JSON.parse(raw):null;
  stage('marker_read','marker');
  const markerData=await readMarkers(clip,projectId);
  return {clip,meta:m,markerData,baseline,transcript:null};
 }
 // Premiere can throw when asked to export a transcript that doesn't exist.
 // Older hosts lack hasTranscript. Never infer an empty editor clip from an
 // export exception on an existing master.
 async function readTranscript(state,asset,fresh){
  const base=state.baseline;
  if(base?.transcript_editor_owned){
   if(asset.transcript_json)state.deferred='edited';
   return;
  }
  const api=ppro.Transcript;
  let present;
  if(typeof api?.hasTranscript==='function'){
   try{present=await api.hasTranscript(state.clip);}catch{}
  }
  if(!asset.transcript_json&&!base?.transcript_imported){
   state.editorWords=present===true;
   return;
  }
  if(present===false&&base?.transcript_pending&&asset.transcript_json&&!base.transcript_export_hash){
   state.absent=true;
   state.retryPending=true;
   return;
  }
  if(present===false&&!base?.transcript_imported){
   state.absent=true;
   return;
  }
  for(let attempt=0;attempt<2;attempt++){
   try{
    state.transcript=await api.exportToJSON(state.clip);
    if(transcriptInfo(state.transcript)){
     if(!base?.transcript_imported)state.deferred='edited';
     return;
    }
    if(!state.transcript&&present!==true&&!base?.transcript_imported){
     state.absent=true;
     return;
    }
   }catch{
    if(fresh&&present!==true&&!base?.transcript_imported){state.absent=true;return;}
   }
  }
  state.deferred=present===false?'missing':'unreadable';
 }
 function fieldsFor(asset,state){
  const fields={
   FieldLabTags:(asset.tags||[]).map(t=>t.name).join(', '),
   FieldLabTagIds:(asset.tags||[]).map(t=>token(t.id)).join(' '),
   FieldLabNotes:(asset.notes||[]).filter(n=>n.start==null).map(n=>n.text).join('\n'),
   FieldLabVisiblePeople:(asset.visible_people||[]).map(p=>p.name).filter(Boolean).join(', '),
   FieldLabSpeakers:(asset.speakers||[]).map(p=>p.name).filter(Boolean).join(', ')
  };
  // Don't rewrite every untouched master during upgrade. An explicit empty
  // list clears old membership, while a pre-upgrade packet leaves it alone.
  const before=state.baseline?.fields?.FieldLabPersonIds;
  if(asset.people===undefined){
   if(before!==undefined)fields.FieldLabPersonIds=before;
  }else if(asset.people.length||before!==undefined||state.meta.read('FieldLabPersonIds')){
   fields.FieldLabPersonIds=[...new Set(asset.people.map(p=>token(p.id,'person')))].join(' ');
  }
  return fields;
 }
 function transcriptInput(base){
  return base?.transcript_input_hash||(base?.transcript_input?transcriptFingerprint(base.transcript_input):null);
 }
 function checkConflicts(state,asset){
  const conflicts=[],base=state.baseline,desired=fieldsFor(asset,state);
  for(const key of Object.keys(desired)){
   const actual=state.meta.read(key),before=base?.fields?.[key]??'';
   if(actual!==before&&actual!==desired[key])
    conflicts.push({asset_id:asset.asset_id,field:key,base:before,native:actual,requested:desired[key]});
  }
  if(!base)return conflicts;
  const wanted=new Map((asset.markers||[]).map(m=>[m.id,cleanMarker(m)]));
  for(const old of base.markers||[]){
   const now=state.markerData.owned[old.id],next=wanted.get(old.id);
   if(!now){
    if(next)conflicts.push({asset_id:asset.asset_id,marker_id:old.id,message:'Marker was deleted in Premiere'});
   }else if(!markerEqual(now,old)&&!markerEqual(now,next)){
    conflicts.push({asset_id:asset.asset_id,marker_id:old.id,message:'Marker was edited in Premiere',
     native:readMarker(old.id,now,old.source),requested:next||null});
   }
  }
  const transcriptConflict=message=>conflicts.push({asset_id:asset.asset_id,field:'transcript',message});
  // A snapshot can arrive between analysis passes. Never let that gap
  // turn an editor's correction into a new Field Lab baseline.
  if(base.transcript_pending){
   if(!state.retryPending&&!transcriptMatches(state.transcript,asset.transcript_json))
    transcriptConflict('An earlier transcript import was not verified. Review before restoring it.');
  }else if(base.transcript_imported){
   const exported=base.transcript_export_hash||(base.transcript_export?transcriptFingerprint(base.transcript_export):null);
   if(!transcriptInfo(state.transcript))
    transcriptConflict('Native transcript is missing or unreadable. Review before restoring it.');
   else if(exported&&transcriptFingerprint(state.transcript)!==exported)
    transcriptConflict('Transcript was edited in Premiere');
   else if(asset.transcript_json&&(!transcriptInput(base)||!exported)&&!transcriptMatches(state.transcript,asset.transcript_json))
    transcriptConflict('Kept the existing Premiere transcript.');
  }
  return conflicts;
 }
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
 function searchRoot(item){return item.name==='Tags'||item.name==='People';}
 // First pairing has no saved baseline. Never adopt an unrelated hierarchy.
 async function rootOwnership(folder,projectId,checkpoint,queued,depth=0,inMedia=false){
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
    }else if(!owner&&!id&&inMedia&&!m.read('FieldLabManifest')){
     // The first import may have saved before any annotations were written.
     if(!queued.has(await clip.getMediaFilePath()))return false;
    }else if(owner!==projectId||!id)return false;
    owned++;
   }else{
    if(depth===0&&item.name==='Tags')continue;
    const child=castFolder(item);
    if(!child)return false;
    const media=depth===0&&item.name==='Media';
    if(media&&++mediaBins>1)return false;
    const count=await rootOwnership(child,projectId,checkpoint,queued,depth+1,inMedia||media);
    if(count===false)return false;
    owned+=count;
   }
  }
  return owned;
 }
 // Search bins show other bins' clips. Only visit physical children.
 function directChild(item,folder){
  try{
   const parent=projectItem(item).getParentBin?.();
   const id=parent&&projectItem(parent).getId?.(),here=projectItem(folder).getId?.();
   return !id||!here||String(id)===String(here);
  }catch{return true;}
 }
 // Keep editor organization intact. The same lookup serves recovery,
 // inventory and commands, including masters moved outside the managed bin.
 async function resolveTree(root,e,checkpoint,all=false){
  const bins=[],sources=[],visited=new Set();
  // The People folder may also hold physical clips or editorial subfolders.
  // Only known Search Bins can be skipped safely, even after a move.
  const personBins=new Set((e.base_readback?.people_layout?.people||[]).map(b=>b.native_id).filter(Boolean));
  const paths=new Map(e.assets.map(a=>[a.asset_id,a.relative_path]));
  // If both bins were renamed and there are no Search Bins, the card's
  // original folder chain still identifies its parent.
  function markLayout(bin,id){
   const parts=paths.get(id)?.split('/');
   if(!parts||parts.length<2)return;
   for(let i=parts.length-2;i>=0;i--){
    if(bin?.name!==parts[i])return;
    bin=bin.parent;
   }
   if(bin?.parent)bin.layout=true;
  }
  async function visit(folder,parent,name){
   const bin={folder,parent,name,children:[],owned:0};
   if(parent){parent.children.push(bin);bins.push(bin);}
   // The inventory pass reads the standard Media subtree itself.
   if(!all&&name==='Media'&&parent?.name==='Field Lab'&&!parent.parent?.parent)return bin;
   // During reopen a Search Bin may include null placeholders.
   const items=(await folder.getItems()).filter(Boolean);
   bin.searchRoots=items.some(i=>searchRoot(i)&&castFolder(i));
   const managedShape=name==='Field Lab'||items.some(i=>i.name==='Media'&&castFolder(i));
   // A renamed root can list its search bins before its physical sources.
   // Visit the sources first, even if Premiere lists Search Bins first.
   const ordered=bin.searchRoots?[...items.filter(i=>!searchRoot(i)),...items.filter(i=>searchRoot(i))]:items;
   for(const item of ordered){
    if(!directChild(item,folder))continue;
    await checkpoint();
    const clip=castClip(item);
    if(!clip){
     if(item.name==='Tags'&&(managedShape||bin.children.some(c=>c.layout)))continue;
     if(personBins.size){
      try{if(personBins.has(projectItem(item).getId?.()))continue;}catch{}
     }
     const child=castFolder(item);
     if(child)await visit(child,bin,item.name);
     continue;
    }
    let key=item;
    try{key=projectItem(item).getId?.()||item;}catch{}
    if(visited.has(key))continue;
    visited.add(key);
    const source={clip,bin};
    try{
     if(await clip.isSequence())continue;
     const m=await metadata(clip);
     source.id=m.read('FieldLabAssetId');
     source.owner=m.read('FieldLabProjectId');
     if(source.id&&source.owner===e.project_id){
      source.owned=true;
      markLayout(bin,source.id);
      for(let b=bin;b;b=b.parent)b.owned++;
     }
    }catch{source.reason='metadata';}
    sources.push(source);
   }
   return bin;
  }
  const top=await visit(root,null,'');
  const named=bins.filter(b=>b.name==='Field Lab'&&(b.parent===top||b.owned));
  const shaped=bins.filter(b=>b.owned&&(b.searchRoots||b.children.some(c=>c.name==='Media')));
  const candidates=named.length?named:shaped.length?shaped:bins.filter(b=>b.children.some(c=>c.layout));
  const managed=candidates.length===1?candidates[0]:null;
  const children=managed?.children||[];
  const media=children.filter(b=>b.name==='Media');
  const layout=children.filter(b=>b.layout);
  const options=media.length?media:layout.length?layout:children.filter(b=>b.owned&&!searchRoot(b));
  const folder=options.length===1?options[0]:null;
  const external=[],evidence=[];
  for(const source of sources){
   let b=source.bin;
   while(b&&b!==folder)b=b.parent;
   if(source.owned&&(all||!b))external.push(source);
   if(all&&(source.owned||b))evidence.push(source);
  }
  return {managed:managed?.folder,media:folder?.folder,external,evidence,ambiguous:candidates.length>1||media.length>1};
 }
 // Identity evidence comes from previously saved masters. An editor can
 // move them between bins, and one unexpected item must never end the scan.
 async function scanEvidence(tree,e,identity){
  const aliases=new Set(e.assets.flatMap(a=>(a.native_aliases||[]).map(b=>b.asset_id)));
  const queued=new Map(e.assets.map(a=>[a.asset_id,a.path]));
  const prior=new Map(),byPath=new Map(),seen=new Map(),matched=[],paths=new Set();
  for(const {asset_id:id,path} of e.base_readback.assets){
   if(aliases.has(id))continue;
   prior.set(id,path);
   byPath.set(path,byPath.has(path)?null:id);
  }
  identity.total=prior.size;
  function issue(asset_id,reason){
   identity.issues.push({asset_id,reason});
   identity.counts[reason]=(identity.counts[reason]||0)+1;
  }
  const pending=new Set(e.assets.filter(a=>!prior.has(a.asset_id)).map(a=>a.path));
  let steps=0;
  for(const source of tree.evidence){
    if(++steps%BATCH===0)await yieldPanel();
    const {clip,id,owner}=source;
    let {reason}=source,path;
    if(aliases.has(id))continue;
    try{
     path=await clip.getMediaFilePath();
     if(!path||await clip.isOffline?.())reason=reason||'offline';
    }catch{reason=reason||'offline';}
    // A path alone can explain a missing ID, but can never prove identity.
    const key=prior.has(id)?id:byPath.get(path);
    if(!key){
     if(reason)issue(null,reason);
     else if(owner&&owner!==e.project_id)issue(null,'owner');
     else if(!id&&!pending.has(path))issue(null,'ambiguous');
     continue;
    }
    if(seen.has(key))reason='duplicate';
    else if(!reason){
     if(!owner||!id)reason='metadata';
     else if(owner!==e.project_id)reason='owner';
     else if(id!==key)reason='ambiguous';
     else if(prior.get(id)!==path||(queued.has(id)&&queued.get(id)!==path))reason='path';
    }
    seen.set(key,reason);
  }
  for(const [id,path] of prior){
   if(!seen.has(id))issue(id,'missing');
   else if(seen.get(id))issue(id,seen.get(id));
   else{matched.push(id);paths.add(path);}
  }
  identity.matched=matched.length;
  return {matched,paths};
 }
 const confirmations=new WeakMap();
 async function checkIdentity(e,active,confirmation){
  validate(e);
  const project=active===undefined?await ppro.Project.getActiveProject():active;
  const expected=e.base_readback?.native_project_guid??null,observed=guidOf(project);
  const identity={expected,observed,path_matches:project?.path===e.native_project_path,
   matched:0,total:e.base_readback?.assets?.length||0,issues:[],counts:{},operation_id:e.operation_id,confirmable:false,decision:'waiting'};
  const ambiguous=()=>{
   identity.issues.push({asset_id:null,reason:'ambiguous'});
   identity.counts.ambiguous=1;
   return reject();
  };
  const wait=()=>identityError('PROJECT_WAIT',identity,'Waiting for Premiere to finish opening your project.');
  const reject=()=>{
   identity.decision='mismatch';
   throw identityError('PROJECT_CONFIRM',identity,identity.confirmable?
    'Check the open project before continuing sync.':'Open the paired Premiere project, then check again.');
  };
  if(!project||!project.path)throw wait();
  if(!identity.path_matches)throw identityError('PROJECT_WAIT',identity,'This project is not paired. Open the paired project to sync.');
  if(!canonicalGuid(observed))throw wait();
  if(!e.base_readback?.assets?.length&&(!expected||(!e.command&&!e.relink&&e.base_readback.imported_assets?.length))){identity.decision='first';return identity;}
  if(observed===expected){identity.decision='match';return identity;}
  // Destructive cleanup also requires an exact GUID in the backend receipt.
  if(e.relink)return reject();
  if(canonicalGuid(observed)===canonicalGuid(expected)){identity.decision='format';return identity;}
  if(e.command||!identity.total)return reject();
  let evidence;
  try{
   const root=await project.getRootItem();
   let steps=0;
   const tree=await resolveTree(root,e,async()=>{if(++steps%BATCH===0)await yieldPanel();},true);
   if(tree.ambiguous||!tree.managed)return ambiguous();
   evidence=await scanEvidence(tree,e,identity);
   const current=await ppro.Project.getActiveProject();
   if(current?.path!==e.native_project_path||guidOf(current)!==observed)throw wait();
  }catch(error){
   if(error.identity)throw error;
   throw wait();
  }
  if(!evidence)return ambiguous();
  if(!evidence.matched.length)return reject();
  const {matched,paths}=evidence;
  // In a small project a conflicting owner, ID or path may indicate a
  // different project. A large project has many independent witnesses.
  if(paths.size<5&&identity.issues.some(i=>i.reason!=='missing'))return reject();
  if((paths.size>=2&&matched.length===identity.total)||
     (paths.size>=5&&matched.length>=.95*identity.total)||
     (paths.size>=50&&paths.size>=.75*identity.total)){
   identity.decision='continuity';
   return identity;
  }
  // Confirmation is local, single-use and scoped to the precise reviewed evidence.
  const scope=stable([e.project_id,e.native_project_path,e.operation_id,e.revision,e.desired_hash,expected,observed,identity.total,matched.sort(),identity.issues]);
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
 // Reconnect retired masters in place, including those moved into editorial bins.
 async function reconnect(e,mapped,redirects,checkpoint,expanded,hold){
  const manual=new Map();
  for(const [id,{keeper,alias,oldPaths}] of redirects){
   const clip=mapped.get(id)?.clip;
   if(!clip)continue;
   await checkpoint();
   const asset={...keeper,asset_id:id,relative_path:alias.relative_path,alias:true};
   try{
    const meta=await metadata(clip);
    if(meta.read('FieldLabProjectId')!==e.project_id||meta.read('FieldLabAssetId')!==id||await clip.isSequence()){
     hold(asset,'owner');continue;
    }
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
     }catch{hold(asset,'alias');continue;}
    }
   }catch(error){
    if(error.code==='PROJECT_CHANGED')throw error;
    hold(asset,'alias');continue;
   }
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
  const helpers={resolveTree,metadata,metaAction,transact,ensureBin,castClip,castFolder,projectItem,checkpoint,progress};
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
  const tree=await resolveTree(root,e,checkpoint);
  // A fresh pairing must prove ownership. For an established pairing the
  // path and GUID (or full recovery scan) already identify the project.
  if(oldManaged&&!claim&&identity.decision==='first'){
   const folder=castFolder(oldManaged);
   const recovered=folder&&await rootOwnership(folder,e.project_id,checkpoint,new Set(tree.media?e.assets.map(a=>a.path):[]));
   if(!folder||recovered===false||(!recovered&&!tree.external.length&&(await folder.getItems()).length))
    throw Error('Existing Field Lab bin is unclaimed. Review it before pairing');
  }
  await checkpoint(true);
  claims.set(claimKey,e.project_id);
 const managed=tree.managed||await ensureBin(project,root,'Field Lab');
 const media=tree.media||await ensureBin(project,managed,'Media');
 const mapped=new Map(),unmarked=new Map(),blocked=new Map(),held=new Map();
 const prior=new Set((e.base_readback?.assets||[]).map(a=>a.asset_id));
 const skipped=new Map((e.base_readback?.skipped_assets||[]).filter(a=>a.reason!=='import').map(a=>[a.asset_id,a.reason]));
 // Carry editor choices across snapshots that omit temporarily unavailable
 // media. A failed first import must still get its first chance to succeed.
 for(const id of e.base_readback?.absent_assets||[])skipped.set(id,'missing');
 const independent=e.projection_version===5;
 const issues=[];
 let step,field;
 function stage(next,key){step=next;field=key;}
 function issue(asset,reason){
  if(independent)issues.push({asset_id:asset.asset_id,step,field,reason});
 }
 const conflicts=[],newMasters=new Set(),folders=new Map(),imports=new Map();
 function hold(asset,reason,edits=[]){
  if(reason==='metadata')issue(asset,step==='manifest'?'invalid':'failed');
  if(reason==='edited'){
   stage('conflict',edits[0]?.field||'marker');
   issue(asset,'edited');
  }
  held.set(asset.asset_id,{asset_id:asset.asset_id,reason});

  conflicts.push(...edits);
 }
 async function sourcePath(clip){
  try{return await clip.getMediaFilePath();}catch{return null;}
 }
 async function readSource(asset,clip,existing){
  const path=await sourcePath(clip);
  if(!path)return hold(asset,'offline');
  if(path!==asset.path){return hold(asset,'path');}
  try{if(await clip.isOffline?.())return hold(asset,'offline');}
  catch{return hold(asset,'offline');}
  try{
   const state=await snapshotAsset(clip,e.project_id,stage);
   stage('manifest','FieldLabManifest');
   const owner=state.meta.read('FieldLabProjectId'),id=state.meta.read('FieldLabAssetId');
   if(owner||id){
    if(owner!==e.project_id||id!==asset.asset_id)return hold(asset,'owner');
    if(!state.baseline?.fields||typeof state.baseline.fields!=='object'||
       !Array.isArray(state.baseline.markers))return hold(asset,'metadata');
   }else if(existing||prior.has(asset.asset_id)||asset.alias||state.baseline)return hold(asset,'metadata');
   stage('transcript_read','transcript');
   await readTranscript(state,asset,newMasters.has(asset.asset_id));
   stage('conflict');
   const edits=checkConflicts(state,asset);
   if(state.deferred&&!edits.some(edit=>edit.field==='transcript'))
    edits.push({asset_id:asset.asset_id,field:'transcript'});
   if(independent&&edits.some(edit=>edit.field==='transcript')){
    state.deferred ||= state.baseline?.transcript_pending?'verify':'edited';
    const unrelated=edits.filter(edit=>edit.field!=='transcript');
    if(unrelated.length)return hold(asset,'edited',unrelated);
   }else if(edits.length)return hold(asset,'edited',edits);
   return state;
  }catch{return hold(asset,'metadata');}
 }
 const existingIds=new Set();
 async function inventory(folder){
  for(const item of await folder.getItems()){
   if(!directChild(item,folder))continue;
   await checkpoint();
   const clip=castClip(item);
   if(!clip){
    const child=castFolder(item);
    if(child)await inventory(child);
    continue;
   }
   let m;
   try{
    if(await clip.isSequence())continue;
    m=await metadata(clip);
   }catch{
    const path=await sourcePath(clip);
    unmarked.set(path,null);
    continue;
   }
   const id=m.read('FieldLabAssetId'),owner=m.read('FieldLabProjectId');
   if(id&&owner===e.project_id&&!mapped.has(id)&&!blocked.has(id)){
    mapped.set(id,{clip});
    existingIds.add(id);
   }else{
    const path=await sourcePath(clip);
    if(id||owner||m.read('FieldLabManifest')){
     if(id)blocked.set(id,mapped.has(id)?'duplicate':'owner');

     unmarked.set(path,null);
    }else unmarked.set(path,unmarked.has(path)?null:{clip});
   }
  }
 }
 await inventory(media);
 for(const {clip,id} of tree.external){
  if(mapped.has(id)||blocked.has(id))blocked.set(id,'duplicate');
  else{mapped.set(id,{clip});existingIds.add(id);}
 }
 const redirects=redirectsFor(e);
 const expanded=[];
 for(const asset of e.assets){
  expanded.push(asset);
  for(const alias of asset.native_aliases||[]){
   if(!alias.redirect)expanded.push({...asset,asset_id:alias.asset_id,relative_path:alias.relative_path,alias:true});
  }
 }
 const claimed=new Set(),recoverable=new Set();
 const deferredImports=new Set(e.deferred_imports||[]);
 // A failed annotation pass can leave a previously saved import with no
 // ownership fields. Require a unique master inside Media and prior evidence.
 const priorPaths=new Map((e.base_readback?.assets||[]).map(a=>[a.asset_id,a.path]));
 for(const [id,path] of Object.entries(e.base_readback?.prior_paths||{}))priorPaths.set(id,path);
 await progress('imports',0,expanded.length);
 for(const asset of expanded){
  await checkpoint();
  const id=asset.asset_id;
  if(blocked.has(id)){hold(asset,blocked.get(id));continue;}
  const owned=mapped.get(id);
  if(owned){
   // Existing names and bin locations are the editor's choices.
   continue;
  }
  if(independent&&!asset.alias&&priorPaths.get(id)===asset.path&&unmarked.get(asset.path)&&!claimed.has(asset.path)){
   mapped.set(id,unmarked.get(asset.path));
   claimed.add(asset.path);
   recoverable.add(id);
   stage('ownership','FieldLabAssetId');
   hold(asset,'metadata');
   continue;
  }
  if(independent&&skipped.get(id)==='metadata'&&unmarked.get(asset.path)){
   hold(asset,'owner');
   continue;
  }
  if(prior.has(id)||asset.alias||skipped.get(id)==='missing'||(skipped.has(id)&&!unmarked.has(asset.path))){hold(asset,'missing');continue;}
  if(claimed.has(asset.path)||unmarked.get(asset.path)===null){hold(asset,'ambiguous');continue;}
  claimed.add(asset.path);
  const pending=unmarked.get(asset.path);
  if(pending){
   mapped.set(id,pending);
   continue;
  }
  // Reuse a master that appeared in the meantime. Only defer a fresh import,
  // which can open a modal dialog even when Premiere is in the background.
  if(deferredImports.has(id)){hold(asset,'import');continue;}
  const parts=(asset.relative_path||asset.name).split('/');
  if(parts.some(p=>!p||p==='.'||p==='..'))throw Error('Invalid ingest hierarchy');
  let destination=media,parent='';
  try{
   for(const segment of parts.slice(0,-1)){
    parent+=segment+'/';
    if(!folders.has(parent))folders.set(parent,await ensureBin(project,destination,segment));
    destination=folders.get(parent);
   }
  }catch{await checkpoint(true);hold(asset,'import');continue;}
  if(!imports.has(destination))imports.set(destination,[]);
  imports.get(destination).push(asset);
 }
 // Save new media once before annotations or sequences can interrupt delivery.
 // A partial batch can already have imported some files. Retry only absent paths.
 let schemaReady=true;
 try{await ensureSchema();}catch{schemaReady=false;}
 let completed=expanded.length;
 for(const group of imports.values())completed-=group.length;
 for(const [destination,assets] of imports){
  const pending=new Set(assets.map(a=>a.path)),found=new Map();
  async function collect(){
   found.clear();
   for(const entry of await destination.getItems()){
    const clip=castClip(entry);
    if(!clip)continue;
    await checkpoint();
    const path=await sourcePath(clip);
    if(!pending.has(path))continue;
    let meta;
    try{meta=await metadata(clip);}catch{found.set(path,null);continue;}
    if(meta.read('FieldLabProjectId')||meta.read('FieldLabAssetId')||meta.read('FieldLabManifest'))continue;
    found.set(path,found.has(path)?null:{clip,doc:meta.doc});
   }
  }
  async function bringIn(paths){
   await checkpoint(true);
   try{return await project.importFiles(paths,true,projectItem(destination),false);}
   catch{await checkpoint(true);return false;}
  }
  const retry=[];
  for(let i=0;i<assets.length;i+=BATCH){
   const paths=assets.slice(i,i+BATCH).map(a=>a.path);
   await progress('imports',completed,expanded.length);
   if(!await bringIn(paths)&&paths.length>1)retry.push(paths);
   completed+=paths.length;
  }
  await collect();
  if(retry.length){
   for(const batch of retry){
    const missing=batch.filter(path=>!found.has(path));
    // A lone rejected file already had its turn. Retry interrupted batches.
    if(missing.length>1)for(const path of missing)await bringIn([path]);
   }
   await collect();
  }
  // Record ownership with the first save. This lets an editor move the
  // imported master before annotations arrive. A path in another bin
  // could equally refer to an editor's independent import.
  const manifest=JSON.stringify({fields:{},markers:[],operation_id:e.operation_id});
  for(let i=0;i<assets.length;i+=BATCH){
   await checkpoint(true);
   const owners=[];
   for(const asset of assets.slice(i,i+BATCH)){
    const imported=found.get(asset.path);
    if(!imported){hold(asset,found.has(asset.path)?'ambiguous':'import');continue;}
    const {clip,doc}=imported;
    mapped.set(asset.asset_id,{clip});
    newMasters.add(asset.asset_id);
    if(schemaReady)owners.push(metaAction(clip,doc,{FieldLabProjectId:e.project_id,
     FieldLabAssetId:asset.asset_id,FieldLabManifest:manifest}));
   }
   // If the host refuses metadata, still save the media. The annotation
   // pass retries the fields for each imported clip independently.
   try{transact(project,owners,'Field Lab: identify imports');}catch{await checkpoint(true);}
  }
 }
 let importsSaved=false;
 if(newMasters.size){
  await checkpoint(true);
  importsSaved=await project.save();
 }
 await checkpoint(true);
 // Import keepers before changing links, so a redirected master cannot be
 // mistaken for a just-imported keeper in the same folder.
 for(const [id,{keeper}] of redirects){
  if(blocked.has(id)||held.has(keeper.asset_id)){
   hold({...keeper,asset_id:id},blocked.get(id)||'alias');
   redirects.delete(id);
  }
 }

 const manual=await reconnect(e,mapped,redirects,checkpoint,expanded,hold);
 const report={assets:[],bins:[],person_bins:[],capabilities:{native_transcript:!!ppro.Transcript?.importFromJSON,smart_bins:typeof managed.createSmartBinAction==='function'},native_project_guid:identity.observed};
 if(importsSaved)report.imported_assets=[...newMasters];
 const counts={absent:0,imported:0,verified:0,edited:0,unreadable:0,import:0,verify:0,missing:0};
 if(independent){
  report.transcript_repair=true;
  report.transcript_counts=counts;
 }
 const absent=new Set([...prior,...skipped.keys()]);
 for(const asset of e.assets)absent.delete(asset.asset_id);
 if(absent.size)report.absent_assets=[...absent];
 if(manual.size)report.manual_links=[...manual].map(([asset_id,keeper_id])=>({asset_id,keeper_id}));
 // Premiere can reject transcript reads on already imported masters. Commit
 // the independent Search Bin fields for the entire shoot before the first
 // transcript API call. Keep a partial receipt only if annotations later fail.
 const searchable=new Map(),changedSearch=new Set();
 if(independent){
  for(const [index,asset] of expanded.entries()){
   if(index%BATCH===0){
    await progress('tags',index,expanded.length);
    await checkpoint(true);
   }
   const id=asset.asset_id;
   if(held.has(id)&&!recoverable.has(id))continue;
   const clip=mapped.get(id)?.clip;
   if(!clip)continue;
   await checkpoint();
   stage('membership_read');
   try{
    if(await sourcePath(clip)!==asset.path||await clip.isOffline?.())continue;
    const m=await metadata(clip),owner=m.read('FieldLabProjectId'),key=m.read('FieldLabAssetId');
    const recover=!owner&&!key&&!m.read('FieldLabManifest')&&(recoverable.has(id)||newMasters.has(id));
    if(!recover&&(owner!==e.project_id||key!==id))continue;
    const tags=asset.tags||[],people=asset.people||[];
    const fields={
     FieldLabTagIds:tags.map(t=>token(t.id)).join(' '),
     FieldLabPersonIds:[...new Set(people.map(person=>token(person.id,'person')))].join(' ')
    };
    if(asset.people===undefined)delete fields.FieldLabPersonIds;
    let base;
    try{base=JSON.parse(m.read('FieldLabManifest'));}catch{}
    if(!tags.length&&!people.length&&!Object.keys(fields).some(key=>m.read(key)||base?.fields?.[key]))continue;
    const changes={};
    if(recover)Object.assign(changes,{FieldLabProjectId:e.project_id,FieldLabAssetId:id});
    for(const [name,value] of Object.entries(fields))if(m.read(name)!==value)changes[name]=value;
    // Search also sees the previous IDs inside the private manifest. Change
    // only those keys, never adopt an edited marker, note or transcript.
    if(recover){
     // Seed the same baseline as a fresh import only when there are no
     // existing Field Lab markers whose edits we could lose on a later pass.
     try{
      const markers=await readMarkers(clip,e.project_id);
      if(!Object.keys(markers.owned).length)
       changes.FieldLabManifest=JSON.stringify({fields,markers:[],operation_id:e.operation_id});
     }catch{} // A failed marker read must not block search.
    }
    if(base?.fields&&typeof base.fields==='object'&&!Array.isArray(base.fields)){
     if(Object.entries(fields).some(([k,v])=>(base.fields[k]??'')!==v)){
      Object.assign(base.fields,fields);
      changes.FieldLabManifest=JSON.stringify(base);
     }
    }
    const wanted={...fields,...changes,FieldLabProjectId:e.project_id,FieldLabAssetId:id};
    let after=m;
    if(Object.keys(changes).length){
     stage('membership_write');
     transact(project,[metaAction(clip,m.doc,changes)],'Field Lab: update search bins');
     stage('membership_verify');
     for(let attempt=0;attempt<61;attempt++){
      after=await metadata(clip);
      if(Object.entries(wanted).every(([key,value])=>after.read(key)===value))break;
      if(attempt<60)await new Promise(resolve=>setTimeout(resolve,50));
     }
    }
    const mismatch=Object.entries(wanted)
     .find(([name,value])=>after.read(name)!==value);
    if(mismatch){stage('membership_verify',mismatch[0]);issue(asset,'mismatch');continue;}
    if(Object.keys(changes).length)changedSearch.add(id);
    if(!asset.alias)searchable.set(id,{asset_id:id,path:asset.path,tags,people});
   }catch(error){
    if(error.code==='PROJECT_CHANGED')throw error;
    issue(asset,'failed');
   }
  }
 }
 for(const [index,asset] of expanded.entries()){
  if(index%BATCH===0){
   await progress('metadata',index,expanded.length);
   await checkpoint(true);
  }
  if(held.has(asset.asset_id))continue;
  if(!schemaReady){stage('schema');hold(asset,'metadata');continue;}
  try{
  const {clip}=mapped.get(asset.asset_id);
  const state=await readSource(asset,clip,existingIds.has(asset.asset_id));
  if(!state)continue;
  stage('markers','marker');
  const values=fieldsFor(asset,state),desiredMarkers=(asset.markers||[]).map(cleanMarker),actions=[];for(const old of state.baseline?.markers||[]){if(!desiredMarkers.some(m=>m.id===old.id)&&state.markerData.owned[old.id])actions.push({make:()=>state.markerData.owner.createRemoveMarkerAction(state.markerData.owned[old.id].object)});}
 for(const m of desiredMarkers){const now=state.markerData.owned[m.id];if(now&&markerEqual(now,m))continue;if(now)actions.push({make:()=>state.markerData.owner.createRemoveMarkerAction(now.object)});actions.push({make:()=>{try{return state.markerData.owner.createAddMarkerAction(m.name,'Comment',ppro.TickTime.createWithSeconds(m.start),ppro.TickTime.createWithSeconds(m.end-m.start),m.comments+ownership(e.project_id,m.id));}catch(error){throw Error('Create marker '+m.name+' at '+m.start+'–'+m.end+': '+String(error.message||error));}}});}
 const previous=state.baseline,previousInput=transcriptInput(previous);
 const nextInput=asset.transcript_json?fingerprint(asset.transcript_json):previousInput;
 if(state.absent)counts.absent++;
 // Preserve the last confirmed baseline when words are unavailable or edited.
 // Write notes and markers independently before attempting any import.
 const baseline={fields:values,markers:desiredMarkers,operation_id:e.operation_id,
  transcript_imported:previous?.transcript_imported||false,
  transcript_pending:previous?.transcript_pending||false,
  transcript_export_hash:previous?.transcript_export_hash||
   (previous?.transcript_export?transcriptFingerprint(previous.transcript_export):null),
  transcript_input_hash:previousInput||null};
 if(state.editorWords||previous?.transcript_editor_owned||(!baseline.transcript_imported&&state.deferred==='edited'))
  baseline.transcript_editor_owned=true;
 const deliver=!state.deferred&&asset.transcript_json&&(state.retryPending||!baseline.transcript_imported||
  (previousInput&&previousInput!==nextInput&&!transcriptMatches(state.transcript,asset.transcript_json)));
 if(!state.deferred&&!deliver&&baseline.transcript_imported&&state.transcript){
  baseline.transcript_pending=false;
  baseline.transcript_export_hash=transcriptFingerprint(state.transcript);
  baseline.transcript_input_hash=nextInput;
 }
 // A new snapshot revision alone does not justify rewriting every clip's XMP.
 const unchanged=!actions.length && state.baseline &&
   same({...state.baseline,operation_id:e.operation_id},baseline) &&
   Object.entries({...values,FieldLabProjectId:e.project_id,FieldLabAssetId:asset.asset_id})
    .every(([key,value])=>state.meta.read(key)===value);
 stage('write');
 if(!unchanged)actions.push(metaAction(state.clip,state.meta.doc,{...values,FieldLabProjectId:e.project_id,FieldLabAssetId:asset.asset_id,FieldLabManifest:JSON.stringify(baseline)}));transact(project,actions,'Field Lab: '+asset.name);
 if(!unchanged){
  stage('metadata_verify');
  const expected={...values,FieldLabProjectId:e.project_id,FieldLabAssetId:asset.asset_id,FieldLabManifest:JSON.stringify(baseline)};
  let after;
  for(let attempt=0;attempt<61;attempt++){
   after=await metadata(state.clip);
   if(Object.entries(expected).every(([key,value])=>after.read(key)===value))break;
   if(attempt<60)await new Promise(resolve=>setTimeout(resolve,50));
  }
  for(const [key,value]of Object.entries(expected))if(after.read(key)!==value){
   stage('metadata_verify',key);
   throw Error('Metadata readback failed');
  }
 }
 stage('marker_verify','marker');
 const markerAfter=unchanged?state.markerData:await readMarkers(state.clip,e.project_id);for(const marker of desiredMarkers)if(!markerEqual(markerAfter.owned[marker.id],marker))throw Error('Marker readback failed: '+marker.name);
 if(deliver){
  stage('transcript','transcript');
  await checkpoint();
  try{
   if(!transcriptInfo(asset.transcript_json))throw Error('No timed words');
   const pending={...baseline,transcript_pending:true,transcript_imported:true,transcript_input_hash:nextInput};
   const latest=await metadata(clip);
   transact(project,[{make:()=>ppro.Transcript.createImportTextSegmentsAction(
    ppro.Transcript.importFromJSON(JSON.stringify(asset.transcript_json)),clip)},
    metaAction(clip,latest.doc,{FieldLabManifest:JSON.stringify(pending)})],'Field Lab: import transcript');
   Object.assign(baseline,pending);
   counts.imported++;
   stage('transcript_verify','transcript');
   for(let attempt=0;attempt<61;attempt++){
    try{state.transcript=await ppro.Transcript.exportToJSON(clip);}catch{}
    if(transcriptMatches(state.transcript,asset.transcript_json))break;
    if(attempt<60)await new Promise(resolve=>setTimeout(resolve,50));
   }
   if(!transcriptMatches(state.transcript,asset.transcript_json))throw Error('Native transcript readback failed');
   await checkpoint();
   const confirmed={...baseline,transcript_pending:false,transcript_export_hash:transcriptFingerprint(state.transcript)};
   const after=await metadata(clip);
   transact(project,[metaAction(clip,after.doc,{FieldLabManifest:JSON.stringify(confirmed)})],'Field Lab: remember transcript');
   Object.assign(baseline,confirmed);
  }catch(error){
   if(!independent||error.code==='PROJECT_CHANGED')throw error;
   state.deferred=step==='transcript_verify'?'verify':'import';
  }
 }
 const verified=!state.deferred&&!!transcriptInfo(state.transcript);
 if(state.deferred)counts[state.deferred]++;
 else if(verified)counts.verified++;
 if(!asset.alias)report.assets.push({
  asset_id:asset.asset_id,path:await state.clip.getMediaFilePath(),tags:asset.tags,people:asset.people,
  notes:asset.notes,markers:desiredMarkers,transcript_imported:baseline.transcript_imported,
  transcript_verified:verified,transcript_summary:transcriptSummary(verified?state.transcript:null),
  ...(state.deferred?{transcript_deferred:state.deferred}:{}),
  transcript_input_hash:baseline.transcript_input_hash,transcript_export_hash:baseline.transcript_export_hash,fields:values});
 }
  catch(error){
   if(error.code==='PROJECT_CHANGED')throw error;
   await checkpoint(true);
   if(step==='write'&&/transcript/i.test(error.message))stage('transcript','transcript');
   else if(step==='write'&&/marker/i.test(error.message))stage('markers','marker');
   hold(asset,'metadata');
  }
 }

 if(independent){
  for(const [id,row] of searchable){
   const reason=held.get(id)?.reason;
   if(reason!=='edited'&&reason!=='metadata')continue;
   report.assets.push({...row,membership_only:true,reason});
   held.delete(id);
  }
  if(issues.length)report.metadata_issues=issues;
 }
 if(held.size){
  const ids=new Set(e.assets.map(a=>a.asset_id));
  report.skipped_assets=[...held.values()].filter(a=>ids.has(a.asset_id));
  report.skipped_aliases=[...held.values()].filter(a=>!ids.has(a.asset_id));
  if(!report.assets.length){
   await checkpoint(true);
   if(newMasters.size&&!importsSaved)throw Error('Save your Premiere project, then retry sync.');
   return {status:'unchanged',message:'Your Premiere edits are unchanged.',readback:{...report,conflicts}};
  }
 }
 await progress('tags');
 const tagCheck=await syncSearchBins(project,managed,e,report,checkpoint,'tag');
 const personCheck=await syncSearchBins(project,managed,e,report,checkpoint,'person');
 if(e.synced_takes?.length){
  await progress('takes',0,e.synced_takes.length);
  const editor=commandAdapter(ppro,helpers);
  const available=new Map(expanded.filter(a=>!held.has(a.asset_id)).map(a=>[a.asset_id,mapped.get(a.asset_id).clip]));
  const ready=[],waiting=[];
  for(const take of e.synced_takes){
   if(!available.has(take.camera_id)||take.mics.some(m=>!available.has(m.asset_id)))waiting.push({id:take.id,reason:'review'});
   else ready.push(take);
  }
  let results=[],deferred=[];
  if(ready.length){
   try{({results,deferred}=await editor.syncTakes(project,managed,{...e,synced_takes:ready},available,newMasters));}
   catch(error){
    if(error.code==='PROJECT_CHANGED')throw error;
    await checkpoint(true);
    deferred=ready.map(t=>({id:t.id,reason:'assembly'}));
   }
  }
  deferred.push(...waiting);
  report.synced_takes=results;
  if(deferred.length)report.deferred_takes=deferred;
 }
 // Imported media already has its own early save. Premiere can index a
 // membership change between save() and the receipt. Observe it before
 // committing, then check the live result again. Never schedule a delayed
 // save outside this operation (it could include later editorial work).
 async function saveSnapshot(){
  await progress('save');
  await checkpoint(true);
  return project.save();
 }
 const observe=async()=>checkSearchBins(report,mapped,tagCheck,personCheck);
 const settled=()=>Object.values(report.bin_membership).every(
   c=>!c.missing&&!c.unexpected&&!c.unavailable);
 async function settleAndSave(changed){
  let late=false;
  if(changed){
   await checkpoint(true);
   await observe();
   late=!settled();
  }
  if(!await saveSnapshot())return null;
  if(!independent)return new Map();
  const missing=await observe();
  // Some builds only publish new results as save completes.
  if(late&&!await saveSnapshot())return null;
  return missing;
 }
 const missing=await settleAndSave(independent&&(changedSearch.size>0||tagCheck.created||personCheck.created));
 if(!missing)return {status:'applied',message:'Applied in Premiere; project save did not complete',readback:report};
 if(independent){
  report.search_refresh=true;
  // Premiere can persist private fields without refreshing its search index.
  // Notify it once per affected master, using only already verified values.
  const repair={attempted:0,refreshed:0,failed:0,tag_before:report.bin_membership.tag.matched,
   person_before:report.bin_membership.person.matched};
  if(missing.size)report.search_repair=repair;
  let visited=0;
  // A large group of stale results calls for index recovery. Rewriting
  // hundreds of already correct fields did not restore the field project.
  if(missing.size<=8)for(const [id,kinds] of missing){
   const row=searchable.get(id);
   if(!row||(!e.retry_imports&&e.base_readback?.search_refresh&&!changedSearch.has(id)&&
    Object.values(e.base_readback.bin_membership||{}).some(c=>c.missing||c.unexpected)))continue;
   if(visited++%BATCH===0)await progress('tags',visited-1,missing.size);
   await checkpoint();
   const {clip}=mapped.get(id);
   try{
    if(await sourcePath(clip)!==row.path||await clip.isOffline?.())continue;
    const m=await metadata(clip);
    if(m.read('FieldLabProjectId')!==e.project_id||m.read('FieldLabAssetId')!==id)continue;
    const fields={};
    for(const kind of kinds){
     const person=kind==='person',key=person?'FieldLabPersonIds':'FieldLabTagIds';
     const value=[...new Set((person?row.people:row.tags).map(t=>token(t.id,kind)))].join(' ');
     if(m.read(key)===value)fields[key]=value;
    }
    if(!Object.keys(fields).length)continue;
    repair.attempted++;
    transact(project,[metaAction(clip,m.doc,fields)],'Field Lab: refresh search');
    repair.refreshed++;
   }catch(error){
    if(error.code==='PROJECT_CHANGED')throw error;
   }
  }
  repair.failed=repair.attempted-repair.refreshed;
  if(repair.refreshed&&!await settleAndSave(true))
   return {status:'applied',message:'Save the project in Premiere to finish updating search.',readback:report};
 }
 return {status:'saved',readback:report};
 }
 async function showColumns(){const current=await ppro.Metadata.getProjectPanelMetadata();if(typeof current!=='string'||!current.includes('</md.paths>'))throw Error('Unsupported native column layout');let updated=current;for(const key of ['FieldLabTags','FieldLabNotes','FieldLabVisiblePeople','FieldLabSpeakers']){if(updated.includes('<entry_name>'+key+'</entry_name>'))continue;const entry='<metadata_path><internal>true</internal><namespace>'+NS+'</namespace><description>'+LABELS[key]+'</description><entry_name>'+key+'</entry_name><parent_id>'+NS+'</parent_id></metadata_path>';updated=updated.replace('</md.paths>',entry+'</md.paths>');}if(updated!==current&&!await ppro.Metadata.setProjectPanelMetadata(updated))throw Error('Premiere did not accept the column layout');return {previous:current,current:await ppro.Metadata.getProjectPanelMetadata()};}
 async function audit(){const project=await ppro.Project.getActiveProject();if(!project)throw Error('Open a Premiere project to audit');const reader=commandAdapter(ppro,{metadata,metaAction,transact,ensureBin,castClip,castFolder,projectItem});const sequences=[];for(const sequence of await project.getSequences()){const rows=await reader.layout(sequence);sequences.push({name:sequence.name,guid:String(sequence.guid),layout:rows.map(({item,...row})=>row)});}const sources=[],visited=new Set();async function visit(folder){const id=projectItem(folder).getId?.();if(id&&visited.has(id))return;if(id)visited.add(id);for(const item of await folder.getItems()){const clip=castClip(item);if(clip){if(await clip.isSequence())continue;const values=await metadata(clip);const master={};for(const [kind,type]of [['video',ppro.Constants.MediaType?.VIDEO],['audio',ppro.Constants.MediaType?.AUDIO]]){try{if(type==null||typeof clip.getInPoint!=='function'||typeof clip.getOutPoint!=='function')throw Error('API unavailable');master[kind]={in:(await clip.getInPoint(type)).seconds,out:(await clip.getOutPoint(type)).seconds};}catch(error){master[kind]={unavailable:String(error.message||error)};}}let exported=null,exportError=null;try{exported=await ppro.Transcript.exportToJSON(clip);}catch(error){exportError=String(error.message||error);}sources.push({name:clip.name,native_item_id:projectItem(clip).getId?.()||null,transcript_summary:transcriptSummary(exported),transcript_error:exportError,asset_id:values.read('FieldLabAssetId')||null,path:await clip.getMediaFilePath(),master_in_out:master});}else{const child=castFolder(item);if(child&&item.name!=='Tags')await visit(child);}}}await visit(await project.getRootItem());const uniqueSources=[...new Map(sources.map(s=>[(s.asset_id||'')+'|'+s.path,s])).values()];let sourceMonitor={available:!!ppro.SourceMonitor?.getProjectItem};if(sourceMonitor.available){try{const item=await ppro.SourceMonitor.getProjectItem();if(!item)sourceMonitor.empty=true;else{const clip=castClip(item);sourceMonitor={available:true,empty:false,name:item.name,native_item_id:item.getId?.()||null,is_clip:!!clip};if(clip){sourceMonitor.path=await clip.getMediaFilePath();sourceMonitor.is_sequence=await clip.isSequence();try{sourceMonitor.transcript_export=await ppro.Transcript.exportToJSON(clip);sourceMonitor.transcript_summary=transcriptSummary(sourceMonitor.transcript_export);}catch(error){sourceMonitor.transcript_error=String(error.message||error);}const meta=await metadata(clip);sourceMonitor.asset_id=meta.read('FieldLabAssetId')||null;}}}catch(error){sourceMonitor.error=String(error.message||error);}}return {protocol:1,source_monitor:sourceMonitor,audited_at:new Date().toISOString(),native_project:{name:project.name,path:project.path,guid:String(project.guid)},sequences,sources:uniqueSources};}
 return {apply,checkIdentity,ensureSchema,metadata,transact,showColumns,audit};
}
module.exports={BUILD_ID,transcriptInfo,transcriptMatches,nativeAdapter,validate,stable,same,token,ownership};
