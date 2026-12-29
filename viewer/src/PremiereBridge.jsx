import {friendlyMessage} from './premiere-actions.js';
import React,{useEffect,useRef,useState} from 'react';
import {apiPath} from './multivolume.js';
import {panelProgress,updateGuidance,updateFeedback,premiereStatus,searchBinChecks,unchangedClips,unchangedConflict} from './premiere-status.js';

function guidance(message){
 const hint=updateGuidance(message);if(hint)return hint;
 if(/paired project was replaced by a different Premiere project/i.test(message))return 'Open the paired project and the updated Field Lab panel in Premiere. Keep automatic sync on while Field Lab checks your clips.';
 if(/Requires locked access/i.test(message))return 'Open the Field Lab panel in Premiere, then choose Retry sync here.';
 return friendlyMessage(message,'Check the project in Premiere and try again.');
}

function conflictValue(value){
 if(value===null||value===undefined)return 'Missing';
 if(typeof value==='string')return value;
 if(value.comments!==undefined)return value.comments;
 return JSON.stringify(value);
}

function BinDetails({summary}){
 const checks=searchBinChecks(summary);
 const partial=summary?.membership_only||[];
 const issues=summary?.metadata_issues||[];
 if(!checks.length&&!partial.length&&!issues.length)return null;
 return <div className="premiere-unchanged">
  {!!checks.length&&<><strong>Search Bins at last save</strong>
   <p>Each clip counts once per bin it belongs in.</p>
   {checks.map(({label,counts,examples})=><div key={label}>
    <strong>{label}</strong>
    {counts&&<div>{counts}</div>}
    {!!examples.length&&<details><summary>Examples</summary>
     <ul>{examples.map((text,i)=><li key={i}>{text}</li>)}</ul>
    </details>}
   </div>)}
  </>}
  {!!partial.length&&<details><summary>Only updated for search ({partial.length})</summary>
   <ul>{partial.map(row=><li key={row.asset_id}>{row.name||'Clip'}</li>)}</ul>
  </details>}
  {!!issues.length&&<details><summary>Details we couldn’t confirm ({issues.length})</summary>
   <ul>{issues.map((row,i)=><li key={i}>{row.name||'Clip'} · {
    row.step?.startsWith('marker')?'Markers':row.step?.startsWith('transcript')?'Transcript':
    row.step?.startsWith('membership')?'Search fields':'Clip details'}</li>)}</ul>
  </details>}
 </div>;
}

function UnchangedClips({summary,blocked=false,takes=[]}){
 const groups=unchangedClips(summary);
 const bins=summary?.skipped_bins||[];
 if(!groups.length&&!bins.length&&!takes.length)return null;
 return <div className="premiere-unchanged">
  {!!groups.length&&<strong>Clips left unchanged in Premiere</strong>}
  {!!bins.length&&<details><summary>{bins.some(b=>b.kind==='person')?'Search':'Tag'} bins skipped ({bins.length})</summary>
   <ul>{bins.map((bin,i)=><li key={i}>{bin.name}</li>)}</ul>
  </details>}
  {groups.map(([reason,rows])=><details key={reason}>
   <summary>{reason} ({rows.length})</summary>
   <ul>{rows.map(row=><li key={row.asset_id}>{row.name||'Clip'}</li>)}</ul>
  </details>)}
  {takes.length>0&&<details><summary>Synced takes waiting for these clips ({takes.length})</summary>
   <ul>{takes.map(take=><li key={take.id}>{take.name}</li>)}</ul>
  </details>}
  {blocked&&<p>Check the links for these clips, then choose <strong>Retry after review</strong>.</p>}
 </div>;
}

function TakeAction({takes,retry,busy,restore=false}) {
 const [id,setId]=useState('');
 if(!takes?.length)return null;
 const take=takes.find(t=>t.id===id)||takes[0];
 const label=restore?'Restore a deleted synced take':'Retry a synced take';
 const controls=<>
  <select aria-label={label} style={{maxWidth:'100%'}} value={take.id} onChange={e=>setId(e.target.value)}>
   {takes.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}
  </select>
  {restore?<p>Choose the camera clip. Field Lab recreates a missing sequence and keeps existing edits.</p>:
   take.reason==='review'?<p>Check this sequence in Synced Takes. Your edits are preserved. Retry when ready.</p>:
   <p>Open the project and the Field Lab panel in Premiere, then retry this take.</p>}
  <button disabled={busy} onClick={()=>retry(take.id)}>{restore?'Restore missing sequence':'Retry take'}</button>
 </>;
 return restore?<details><summary>{label}</summary>{controls}</details>:
  <div>{controls}</div>;
}

export function PremiereBridge({apiBase=''}){
 const [request,setRequest]=useState(null);
 const pollVersion=useRef(0);
 const [pollError,setPollError]=useState('');
 const [state,setState]=useState(null),[open,setOpen]=useState(false),[path,setPath]=useState(''),[pair,setPair]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 async function refresh(signal){
  const version=pollVersion.current;
  const response=await fetch(apiPath(apiBase,'/api/premiere/status'),{cache:'no-store',signal:signal?AbortSignal.any([signal,AbortSignal.timeout(15000)]):AbortSignal.timeout(15000)});
  if(version!==pollVersion.current)return;
  const value=await response.json();if(!response.ok)throw Error(value.error||'Premiere status unavailable');
  if(version===pollVersion.current){
   setState(value);setPollError('');
   if(value.last_receipt||value.saved_revision||panelProgress(value))setPair(null);
  }
 }
 useEffect(()=>{const abort=new AbortController();let timer;
  async function poll(){try{await refresh(abort.signal);}catch(e){if(!abort.signal.aborted)setPollError(e.message);}finally{if(!abort.signal.aborted)timer=setTimeout(poll,2500);}}
  poll();return()=>{abort.abort();clearTimeout(timer);};
 },[apiBase]);
 async function action(name,value={}){
  const previous=state?.snapshot_summary?.revision||0;
  setBusy(true);setError('');setRequest(name==='queue'?{previous,preparing:true}:null);
  try{
  const response=await fetch(apiPath(apiBase,'/api/premiere/'+name),{method:'POST',signal:AbortSignal.timeout(60000),headers:{'Content-Type':'application/json'},body:JSON.stringify(value)});
  const result=await response.json();if(!response.ok)throw Error(result.error||'Premiere request failed');
  if(name==='queue'){
   // POST returns the current status. Don't let an earlier poll replace it.
   pollVersion.current++;
   const revision=result.pending.find(row=>row.operation_id===result.operation_id)?.revision??result.snapshot_summary?.revision;
   setState(result);setPollError('');setRequest({previous,revision,checked:true});
  }else{
   if(name==='prepare')setPair(result);
   await refresh();
  }
 }catch(e){
  if(name==='queue')setRequest({previous,failed:true,message:e.message});
  else setError(e.message);
 }finally{setBusy(false);}}
 const retryTake=id=>action('retry-take',{id,base_revision:state.desired_revision});
 const display=premiereStatus(state,pollError);
 const blocked=unchangedConflict(state);
 const held=state?.state==='unchanged'||state?.snapshot_summary?.unchanged;
 const pending=state?.pending?.[0],receipt=state?.last_receipt;
 const reviewing=pending?.status==='conflict'&&pending.operation_id===receipt?.operation_id&&!blocked;
 const edits=receipt?.readback?.conflicts||[];
 const compareEdits=edits.length>0&&(
    <details open={reviewing}>
     <summary>Compare edits</summary>
     {edits.map((c,i)=><div className="premiere-conflict" key={i}><strong>{c.native?.name||c.requested?.name||c.field||'Premiere edit'}</strong><p>{c.message}</p><p>Premiere: {conflictValue(c.native)}</p><p>Field Lab: {conflictValue(c.requested)}</p></div>)}
    </details>
 );
 const feedback=updateFeedback(state,request,pollError);
 const journal=!pending&&!request?.preparing&&!pollError&&state?.journal?.error;
 const issue=error||(/^Reconnect the footage drive/.test(journal)&&journal);
 const summary=state?.snapshot_summary;
 return <section className="premiere-bridge" aria-label="Premiere synchronization">
  <button className="premiere-status-button" aria-expanded={open} onClick={()=>{if(open&&!busy)setRequest(null);setOpen(v=>!v);}}>
   <strong role="status">{display.title}</strong>
   {display.savedAt&&<span>Last save confirmed {new Date(display.savedAt*1000).toLocaleString(undefined,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'})}</span>}
   {display.next&&<span>{display.next}</span>}
  </button>
  {open&&<div className="premiere-controls">
   {issue?<p role="alert">{guidance(issue)}</p>:feedback&&<p role="status"><strong>{feedback}</strong></p>}
   {state?.paired?<><p>{state.native_project_path?.split('/').pop()}</p>
    {summary?.saved_at>0&&!held&&<p>Last Library update · {summary.clips} {summary.clips===1?'clip':'clips'} synced · {summary.tag_bins} tag {summary.tag_bins===1?'bin':'bins'}
     {summary.person_bins>0&&` · ${summary.person_bins} ${summary.person_bins===1?'person bin':'People bins'}`}</p>}
    {summary?.person_bins>0&&!held&&<p>In Premiere’s Project panel, open <strong>Field Lab → People</strong>.</p>}
    {!pending&&<button disabled={busy} onClick={()=>action('queue')}>{request?.preparing?'Preparing update…':'Update Premiere'}</button>}
    {pending&&['error','conflict'].includes(pending.status)&&<><p>{blocked?'Your edits are preserved.':guidance(pending.message)}</p>{blocked?<UnchangedClips summary={blocked} blocked/>:pending.status==='conflict'&&<p>Review the changes in Premiere, then choose Retry after review.</p>}<button disabled={busy} onClick={()=>action('retry',{operation_id:pending.operation_id})}>{pending.status==='conflict'?'Retry after review':'Retry sync'}</button></>}
    {pending?.operation_kind==='command'&&['queued','error','conflict'].includes(pending.status)&&<><p>Cancelling keeps any partial output already created in Premiere.</p><button disabled={busy} onClick={()=>action('cancel',{operation_id:pending.operation_id,reason:'Operator cancelled the request and kept Premiere changes'})}>Cancel request; keep Premiere changes</button></>}
    {reviewing&&compareEdits}
    <details className="sync-details"><summary>Details</summary>
    {!pending&&!held&&<BinDetails summary={summary}/>}
    {!pending&&<UnchangedClips summary={state.snapshot_summary} takes={state.deferred_takes?.filter(t=>t.reason==='source')}/>}
    {!pending&&<TakeAction takes={state.deferred_takes?.filter(t=>t.reason!=='source')} busy={busy} retry={retryTake}/>}
    {!pending&&!reviewing&&compareEdits}
    {!pending&&<TakeAction takes={state.delivered_takes} busy={busy} retry={retryTake} restore/>}
    {journal&&!issue&&<p>{guidance(journal)}</p>}
    <details><summary>Connection details</summary><p>{state.native_project_path}</p>
     <p>Saved revision {state.saved_revision} · requested revision {state.desired_revision}</p>
     {state.exchange_directory&&<p>{state.exchange_directory}</p>}
    </details>
    </details>
   </>:<><label>Premiere project path<input value={path} onChange={e=>setPath(e.target.value)} placeholder="/…/Shoot.prproj"/></label><button disabled={busy||!path.trim()} onClick={()=>action('prepare',{native_project_path:path.trim()})}>Pair Premiere project</button></>}
   {pair&&<p>In Premiere, open the Field Lab panel and choose this Library’s folder.</p>}
  </div>}
 </section>;
}
