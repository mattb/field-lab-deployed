'use strict';
const BUILD_ID='main-47dec53e9411';
const ppro=require('premierepro');
const {storage,xmp,host}=require('uxp');
const version=String(host?.version||'0').split('.').map(Number);
const sourceSeek=version[0]>26||(version[0]===26&&version[1]>=3);
const {nativeAdapter}=require('./native.js');
const manifest=require('./manifest.json');
const buildInfo=()=>({plugin_id:manifest.id,plugin_version:manifest.version,main:BUILD_ID,native:require('./native.js').BUILD_ID||'Unreported; full reload required',commands:require('./commands.js').BUILD_ID||'Unreported; full reload required'});
const adapter=nativeAdapter(ppro,xmp,{sourceSeek,get:key=>localStorage.getItem('fieldlab-owner:'+key),set:(key,value)=>localStorage.setItem('fieldlab-owner:'+key,value)});
const fs=storage.localFileSystem;
const el=id=>document.getElementById(id);
let folder=null,busy=false,timer=null;
function show(value){
 const text=typeof value==='string'?value:JSON.stringify(value,null,2);
 if(el('details').textContent!==text)el('details').textContent=text;
}
function status(value){el('status').textContent=String(value).split('\n')[0].split(' {')[0].slice(0,220);}
function error(error){status(error?.message||error);show(String(error?.stack||error));}
function projectLabel(request){if(request?.project_root){el('project-label').textContent=request.project_root.split('/').filter(Boolean).pop();el('folder').textContent='Change project';}}
const reasonLabels=new Map([
 ['missing','Moved or removed in Premiere'],['path','Linked to a different file'],
 ['duplicate','More than one clip has this ID'],['owner','Belongs to a different project or has no label'],
 ['edited','Edited in Premiere'],['ambiguous','Several clips could match'],
 ['offline','Media is offline'],['metadata','Clip details are unavailable'],
 ['alias','Could not identify the original clip'],['import','Premiere couldn’t import this file']
]);
function pairedLabel(path){
 el('native-label').textContent=path?'Paired with '+path.split('/').pop():'';
}
function resetDestination(projectName,path){
 lastSaved=waitingForProject=previousActivity=null;
 offerConfirmation();
 el('project-label').textContent=projectName;
 el('folder').textContent='Change project';
 pairedLabel(path);
 el('summary').textContent='';
 show('');
}
function previewMiss(){
 const message='Premiere couldn’t preview this moment. You can watch it in the Library.';
 status(message);
 show(message);
}
function summary(state){
 const saved=state.snapshot_summary||state.last_saved_snapshot_summary;
 const queued=(state.pending||[]).filter(op=>op.status==='queued'||op.status==='applied').length;
 const text=[];
 const unchanged=state.state==='unchanged'||saved?.unchanged;
 if(saved&&!unchanged){
  const tags=saved.tag_bin_count??saved.tag_bins??0;
  if(state.state!=='saved')text.push((saved.asset_count??saved.clips??0)+' clips');
  text.push(tags+(tags===1?' tag bin':' tag bins'));
 }
 const people=saved?.person_bin_count??saved?.person_bins;
 if(!unchanged&&people)text.push(people+(people===1?' person bin':' people bins'));
 const savedAt=unchanged?saved?.imports_saved_at:saved?.saved_at;
 if(savedAt){const date=new Date(savedAt*1000);text.push('saved '+String(date.getHours()).padStart(2,'0')+':'+String(date.getMinutes()).padStart(2,'0'));}
 if(queued)text.push(queued+' queued');
 el('summary').textContent=text.join(' · ');
}
function clipLabels(request){
 const labels=new Map();
 for(const a of request?.assets||[]){
  labels.set(a.asset_id,a.relative_path||a.name);
  for(const alias of a.native_aliases||[])labels.set(alias.asset_id,alias.relative_path||a.name);
 }
 return labels;
}
function explainClips(rows,request){
 const labels=clipLabels(request);
 return rows.map(({asset_id,name,reason})=>{
  const label=String(name||labels.get(asset_id)||'Clip').replace(/[\r\n]/g,' ');
  return label+' — '+(reasonLabels.get(reason)||'Could not confirm the match');
 }).join('\n');
}
function showHeld(receipt,request){
 if(receipt?.status!=='conflict')return false;
 const report=receipt.readback;
 const rows=[...(report?.skipped_assets||[]),...(report?.skipped_aliases||[])];
 if(!rows.length||report.assets?.length)return false;
 if(request){
  // Conflict receipts have no saved summary. Keep labels local to this project.
  const labels=clipLabels(request);
  for(const row of rows)row.name=labels.get(row.asset_id);
 }
 status('Your Premiere edits are unchanged. Open Details here, then choose Retry after review in the Library.');
 show('Clips left unchanged in Premiere\n\n'+explainClips(rows));
 return true;
}
function showOutcome(report,request,unchanged){
 const rows=[...(report?.skipped_assets||[]),...(report?.skipped_aliases||[])];
 const bins=report?.skipped_bins||[];
 if(!unchanged&&!rows.length&&!bins.length&&report?.clips==null&&report?.asset_count==null&&!Array.isArray(report?.assets))return false;
 const synced=report?.clips??report?.asset_count??report?.assets?.length??0;
 const added=report?.imported_assets?.length||0;
 const message=[],details=[];
 const partial=report?.membership_only?.length||report?.assets?.filter(a=>a.membership_only).length||0;
 const checks=report?.bin_membership;
 const words=report?.transcript_counts;
 if(words){
  const pending=(words.unreadable||0)+(words.import||0)+(words.verify||0);
  if(words.verified)details.push('Transcripts confirmed · '+words.verified);
  if(pending)details.push('Transcripts waiting · '+pending+'. Choose Update Premiere in the Library to retry.');
 }
 if(partial)details.push('People and Tags only · '+partial+' '+(partial===1?'clip':'clips')+'. Other clip details were left as they were.');
 for(const [key,name] of [['person','People'],['tag','Tags']]){
  const count=checks?.[key];
  if(count)details.push(name+' · '+count.matched+' of '+count.expected+' matches confirmed'+
   (count.unexpected?' · '+count.unexpected+' additional results':''));
 }
 const missed=rows.filter(row=>row.reason==='import');
 if(missed.length){
  if(!unchanged&&synced&&!partial)message.push(synced+(synced===1?' clip synced':' clips synced'));
  message.push('Premiere couldn’t import '+missed.length+(missed.length===1?' clip':' clips')+'. Open Details for filenames. Choose Update Premiere in the Library to retry');
 }else if(!unchanged&&partial)message.push('Saved to Premiere');
 else if(!unchanged)message.push('Saved to Premiere',synced+' '+(synced===1?'clip':'clips')+' synced');
 else if(added)message.push('Saved to Premiere',added+' new '+(added===1?'clip':'clips'));
 else message.push('Your Premiere edits are unchanged');
 if(rows.length)details.push('Clips left unchanged in Premiere\n\n'+explainClips(rows,request));
 if(bins.length)details.push('Search bins left unchanged. Choose Update Premiere in the Library to retry.\n\n'+bins.map(b=>b.name).join('\n'));
 status(message.join(' · ')+'.');
 show(details.join('\n\n')||'No clips or bins were skipped.');
 return true;
}
async function probe(){const project=await ppro.Project.getActiveProject();const report={plugin_build:buildInfo(),host:host?.version||ppro.app?.version||'Premiere',project:project?{name:project.name,path:project.path,guid:String(project.guid)}:null,marker_comment_constant:ppro.Marker?.MARKER_TYPE_COMMENT,capabilities:{bins:!!ppro.FolderItem,markers:!!ppro.Markers,metadata:!!ppro.Metadata,transcript:!!ppro.Transcript?.importFromJSON}};show(report);return report;}
function service(){const base=el('endpoint').value.trim();if(!/^http:\/\/127\.0\.0\.1:\d+$/.test(base))throw Error('Use a loopback local service');return base;}
async function requestJSON(path,body){const headers={Authorization:'Bearer '+el('token').value.trim()};if(body)headers['Content-Type']='application/json';const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),8000);try{const response=await fetch(service()+path,{method:body?'POST':'GET',headers,body:body?JSON.stringify(body):undefined,signal:controller.signal});const value=await response.json();if(!response.ok)throw Error(value?.error||'Local service request failed');return value;}finally{clearTimeout(timeout);}}
async function connect(){const body=await requestJSON('/api/premiere/status');localStorage.setItem('fieldlab-endpoint',service());localStorage.setItem('fieldlab-token',el('token').value.trim());folder=null;localStorage.removeItem('fieldlab-folder');localStorage.removeItem('fieldlab-project-folder');resetDestination('Field Lab Library',body.native_project_path);status('Service connected');}
// The outbox writes request.json before status.json. A new project can
// already have work ready while the status file is still being populated.
async function pairedPath(local){
 try{return JSON.parse(await (await local.getEntry('status.json')).read()).native_project_path;}
 catch{return null;}
}
async function choose(){
 const project=await fs.getFolder();
 if(!project)return;
 const bridge=await project.getEntry('_DIT_NOTES/editorial/bridge');
 if(!bridge.isFolder)throw Error('Choose the folder that contains your Field Lab ingests.');
 const projectToken=await fs.createPersistentToken(project);
 const bridgeToken=await fs.createPersistentToken(bridge);
 const path=await pairedPath(bridge);
 if(timer)pause();
 folder=bridge;
 localStorage.setItem('fieldlab-project-folder',projectToken);
 localStorage.setItem('fieldlab-folder',bridgeToken);
 resetDestination(project.name,path);
 status('Choose Start sync.');
}
async function bridgeFolder(){if(folder)return folder;const projectToken=localStorage.getItem('fieldlab-project-folder');if(projectToken){const project=await fs.getEntryForPersistentToken(projectToken);el('project-label').textContent=project.name;el('folder').textContent='Change project';folder=await project.getEntry('_DIT_NOTES/editorial/bridge');return folder;}const saved=localStorage.getItem('fieldlab-folder');if(saved)folder=await fs.getEntryForPersistentToken(saved);return folder;}
async function readQueue(local){
 if(local){
  const request=JSON.parse(await (await local.getEntry('request.json')).read());
  return request?{request}:{state:JSON.parse(await (await local.getEntry('status.json')).read())};
 }
 // The request endpoint also queues work for standalone services.
 const state=await requestJSON('/api/premiere/status');
 if(!state.native_project_path)return {state};
 const request=await requestJSON('/api/premiere/request?native_project_path='+encodeURIComponent(state.native_project_path));
 return {request,state};
}

// Keep one small, anonymous breadcrumb. There is no per-clip log or idle write.
let previousActivity;
function progressFor(request,local){
 let identity;
 return async (stage,completed=0,total=0,info)=>{
  if(info)identity=diagnostic(info);
  const labels={imports:'Adding clips',tags:'Updating People and Tags',metadata:'Updating clip details',takes:'Syncing takes'};
  if(total)status(labels[stage]+' · '+completed+' of '+total);
  const now=Date.now();
  if(previousActivity?.operation_id===request.operation_id&&previousActivity.stage===stage&&
     (stage==='project'||now-previousActivity.at_ms<5000))return;
  previousActivity={operation_id:request.operation_id,revision:request.revision,stage,completed,total,identity,at_ms:now,build:BUILD_ID};
  try{
   const body=JSON.stringify(previousActivity);
   if(!local){localStorage.setItem('fieldlab-activity',body);return;}
   const temp=await local.createFile('activity.pending.json',{overwrite:true});
   await temp.write(body);
   await temp.moveTo(local,{newName:'activity.json',overwrite:true});
  }catch{} // Optional diagnostics must never block a sync.
 };
}
async function sendReceipt(receipt){const local=await bridgeFolder();if(local){const temp=await local.createFile('receipt.pending.json',{overwrite:true});await temp.write(JSON.stringify(receipt));await temp.moveTo(local,{newName:'receipt.json',overwrite:true});return;}return requestJSON('/api/premiere/receipt',receipt);}
function syncIssue(message){
 if(/source time exceeds clip duration|invalid source time/i.test(message||''))return 'Open Field Lab Library and choose Update Premiere.';
 if(/paired project was replaced/i.test(message||''))return 'Open Field Lab Library and the paired project. Leave automatic sync on while Field Lab checks your clips.';
 return /Requires locked access/i.test(message||'')?'Sync paused. In the Library, open Premiere and choose Retry sync.':message;}
function statusMessage(state){if(state.state==='cancelled'||state.last_receipt?.status==='cancelled')return 'Cancelled; Premiere changes kept';if(state.native_project_path&&el('project-label').textContent==='Choose a project to sync')projectLabel({project_root:state.native_project_path.split('/').slice(0,-1).join('/')});if(state.state==='saved')return 'Saved to Premiere';if(state.state==='unpaired')return 'Prepare this project in Field Lab';if(['attention','error','conflict'].includes(state.state))return syncIssue(state.pending?.find(op=>op.status==='error'||op.status==='conflict')?.message)||'Sync needs attention';if(state.state==='queued')return 'Waiting for queued changes';if(state.state==='applied')return 'Waiting for Premiere to save…';return 'No queued changes';}
// A disconnected journal may keep the last saved request in the exchange.
// Leave its receipt in place. Manual Sync now and new requests always run.
let lastSaved=null,waitingForProject=null;
let confirmation=null;
function offerConfirmation(info=null,recheck=false){
 confirmation=info;
 for(const [id,visible] of [['confirm-project',!!info],['recheck',recheck]]){
  const button=el(id);
  if(button?.style)button.style.display=visible?'inline-block':'none';
 }
}
function diagnostic(info){
 const {expected,observed,path_matches,matched,total,decision,confirmable}=info;
 // Keep activity.json within the reader's 4 KiB limit, even on large shoots.
 const counts={},issues=[];
 for(const code of reasonLabels.keys()){
  const n=info.counts?.[code];
  if(Number.isSafeInteger(n)&&n>0)counts[code]=n;
 }
 for(const row of info.issues||[]){
  if(issues.length===24)break;
  if(!reasonLabels.has(row.reason))continue;
  const id=String(row.asset_id||'').split('::').pop();
  issues.push({reason:row.reason,...(/^[0-9a-f]{32}$/.test(id)?{asset_id:id.slice(0,12)}:{})});
 }
 return {expected,observed,path_matches,matched,total,decision,confirmable,counts,issues,
  retries:waitingForProject?.attempts||0,host_version:String(host?.version||ppro.app?.version||'')};
}
function defer(request){
 const attempts=(waitingForProject?.attempts||0)+1;
 waitingForProject={id:request.operation_id,attempts,until:Date.now()+Math.min(30000,2000*2**Math.min(attempts,4))};
}
async function sync(automatic=false,approval=null){
 if(busy)return;
 busy=true;
 try{
  const local=await bridgeFolder();
  const {request:packet,state}=await readQueue(local);
  const request=packet?.transcript_request||packet?.search_refresh_request||packet?.search_first_request||packet?.membership_request||packet?.redirect_request||packet?.identity_request||packet;
  if(waitingForProject?.id!==request?.operation_id){
   waitingForProject=null;
   offerConfirmation();
  }
  if(approval&&approval.operation_id!==request?.operation_id)return;
  if(automatic&&!timer)return;
  if(!request){
   lastSaved=waitingForProject=null;
   pairedLabel(state.native_project_path);
   summary(state);
   if(state.state==='cancelled'&&state.cancel_event?.code==='preview_failed'){
    if(!state.snapshot_summary?.skipped_assets?.some(row=>row.reason==='import'))return previewMiss();
    return showOutcome(state.snapshot_summary,null,state.snapshot_summary.unchanged);
   }
   if(state.state==='conflict'&&showHeld(state.last_receipt))return;
   if(['saved','unchanged'].includes(state.state)||(state.state==='cancelled'&&state.cancel_event?.code==='source_unavailable')){
    const report=state.snapshot_summary||state.last_saved_snapshot_summary||state.last_receipt?.readback;
    if(showOutcome(report,null,state.state==='unchanged'||report?.unchanged))return;
   }
   show(state.last_receipt?.preview?statusMessage(state):state);status(statusMessage(state));
   return;
  }
  projectLabel(request);
  if(automatic&&local&&lastSaved===request.operation_id){
   try{await local.getEntry('receipt.json');return;}
   catch{lastSaved=null;} // Recover a lost receipt through the normal idempotent replay.
  }
  if(automatic&&waitingForProject&&Date.now()<waitingForProject.until)return;
  offerConfirmation();
  const progress=progressFor(request,local);
  // Keep the last diagnostic while the editor is working in another project.
  if(waitingForProject?.switched!==true)await progress('project');
  let active,path;
  try{active=await ppro.Project.getActiveProject();path=active?.path;}catch{}
  if(automatic&&!timer)return;
  const name=request.native_project_path.split('/').pop();
  pairedLabel(request.native_project_path);
  function waitForProject(switched=false){
   waitingForProject={id:request.operation_id,attempts:0,until:Date.now()+1500,switched:switched||waitingForProject?.switched};
   status(timer?'Sync will resume when you return to '+name+'.':'Open '+name+' and choose Start sync.');
   show('Your changes are queued for '+request.native_project_path);
  }
  if(!path||path!==request.native_project_path){
   waitForProject();
   return;
  }
  status('Updating Premiere…');
  let result;
  try{result=await adapter.apply(request,progress,active,approval);}
  catch(reason){
   if(reason.code==='PROJECT_CHANGED'){
    // Keep the operation queued. The next poll checks the active path before replay.
    await progress('identity',0,0,reason.identity);
    waitForProject(true);
    return;
   }
   if(reason.code==='PROJECT_CONFIRM'&&(request.command||request.relink)){
    // Only a full sync has the evidence needed to confirm a recovered project.
    await progress('identity',0,0,reason.identity);
    const message='Field Lab will check the project. Try again after sync finishes.';
    result={status:'error',message,identity:reason.identity};
   }else if(reason.code==='PROJECT_WAIT'||reason.code==='PROJECT_CONFIRM'){
    const info=reason.identity;
    defer(request);
    await progress('identity',0,0,info);
    show(info.issues?.length?'Clips to check in Premiere\n\n'+explainClips(info.issues,request):diagnostic(info));
    offerConfirmation(info.confirmable?info:null,true);
    if(info.confirmable)status('Check '+name+'. '+info.matched+' of '+info.total+' clips match. If this is your project, choose Use this project.');
    else if(waitingForProject.attempts<3)status('Waiting for Premiere to finish opening your project. Sync will resume automatically.');
    else if(reason.code==='PROJECT_WAIT')status('Check the drive connection and open '+name+', then choose Check again. Field Lab will keep trying.');
    else status('Open the original '+name+', then choose Check again. Your changes are queued.');
    return;
   }else{
    result={status:'error',message:String(reason?.stack||reason),identity:reason.identity};
    if(request.command?.kind==='reveal'&&reason.preview)result.preview=reason.preview;
   }
  }
  if(result.identity)result.identity=diagnostic(result.identity);
  waitingForProject=null;
  const receipt={plugin_build:buildInfo(),receipt_id:'receipt_'+Date.now().toString(36)+'_'+Math.random().toString(36).slice(2),protocol:1,project_id:request.project_id,operation_id:request.operation_id,desired_hash:request.desired_hash,native_project_path:request.native_project_path,...result};
  const held=showHeld(receipt,request);
  await progress('receipt');
  await sendReceipt(receipt);
  const complete=result.status==='saved'||result.status==='unchanged';
  const failedPreview=request.command?.kind==='reveal'&&result.status==='error';
  lastSaved=complete||failedPreview?request.operation_id:null;
  await progress('finished');
  if(failedPreview)return previewMiss();
  if(held)return;
  if(complete&&!request.command&&!request.relink){
   // The previous save's counts and time no longer describe this receipt.
   // The next poll supplies the confirmed summary.
   el('summary').textContent='';
   if(showOutcome(result.readback,request,result.status==='unchanged'))return;
  }
  show(receipt);
  status(result.status==='saved'?'Saved to Premiere':syncIssue(result.message)||result.status);
 }finally{busy=false;}
}
function pause(){if(timer)clearInterval(timer);timer=null;localStorage.setItem('fieldlab-autosync','0');el('start').textContent='Start sync';el('sync-mode').textContent='Paused';}
function start(){if(timer)return;if(!folder&&!localStorage.getItem('fieldlab-folder')&&!localStorage.getItem('fieldlab-project-folder')&&!localStorage.getItem('fieldlab-token')){status('Choose a Field Lab project first');return;}localStorage.setItem('fieldlab-autosync','1');el('start').textContent='Pause';el('sync-mode').textContent='Automatic sync on';timer=setInterval(()=>sync(true).catch(error),2000);sync(true).catch(error);}
function bind(id,fn){
 el(id).addEventListener('click',async()=>{
  try{
   if(['start','sync','confirm-project','recheck'].includes(id)){await fn();return;}
   // Never change destinations or start another native operation during a sync.
   if(busy){status('Finishing this sync. Try again in a moment.');return;}
   busy=true;
   try{await fn();}finally{busy=false;}
  }catch(reason){error(reason);}
 });
}
el('toggle-details').addEventListener('click',()=>{
 const open=el('advanced').style.display!=='block';
 el('advanced').style.display=open?'block':'none';
 el('toggle-details').textContent=open?'Hide details':'Details';
});
bind('confirm-project',()=>confirmation&&sync(false,confirmation));
bind('recheck',()=>sync(false));
bind('audit',async()=>{const local=await bridgeFolder();if(!local)throw Error('Choose a Field Lab project first');const paired=JSON.parse(await (await local.getEntry('status.json')).read()),active=await ppro.Project.getActiveProject();if(!active||active.path!==paired.native_project_path)throw Error('Open the paired Premiere project to audit');const report={...await adapter.audit(),plugin_build:buildInfo()};const temp=await local.createFile('audit.pending.json',{overwrite:true});await temp.write(JSON.stringify(report,null,2));await temp.moveTo(local,{newName:'audit.json',overwrite:true});show(report);status('Premiere audit saved');});bind('columns',async()=>{const result=await adapter.showColumns();localStorage.setItem('fieldlab-previous-columns',localStorage.getItem('fieldlab-previous-columns')||result.previous);show(result);status('Field Lab metadata columns added');});bind('probe',probe);bind('folder',choose);bind('connect',connect);bind('sync',sync);bind('start',()=>timer?pause():start());
el('endpoint').value=localStorage.getItem('fieldlab-endpoint')||'http://127.0.0.1:8766';el('token').value=localStorage.getItem('fieldlab-token')||'';
bridgeFolder().then(async local=>{
 if(local){
  const path=await pairedPath(local);
  if(folder!==local||timer)return;
  pairedLabel(path);
  if(path&&el('project-label').textContent==='Choose a project to sync')
   projectLabel({project_root:path.split('/').slice(0,-1).join('/')});
  status('Choose Start sync.');
 }
 if((local||localStorage.getItem('fieldlab-token'))&&localStorage.getItem('fieldlab-autosync')==='1')start();
}).catch(error);
