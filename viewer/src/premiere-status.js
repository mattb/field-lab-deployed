const clipReasons=new Map([
 ['missing','Moved or removed in Premiere'],['path','Linked to a different file'],
 ['duplicate','More than one clip has the same ID'],['owner','Clip belongs to another project or has no label'],
 ['edited','Edited in Premiere'],['ambiguous','Several clips could match'],
 ['offline','Media is offline'],['metadata','Clip details are unavailable'],
 ['alias','Original clip could not be identified'],['import','Premiere couldn’t import this file']
]);

export function unchangedClips(summary){
 const groups=new Map();
 for(const row of [...(summary?.skipped_assets||[]),...(summary?.skipped_aliases||[])]){
  const reason=clipReasons.get(row.reason)||'Match could not be confirmed';
  if(!groups.has(reason))groups.set(reason,[]);
  groups.get(reason).push(row);
 }
 return [...groups];
}

export function needsClipCheck(summary){
 return [...(summary?.skipped_assets||[]),...(summary?.skipped_aliases||[])]
  .some(row=>['import','metadata'].includes(row.reason));
}

export function unchangedConflict(state){
 const pending=state?.pending?.[0], receipt=state?.last_receipt;
 if(pending?.status!=='conflict'||!pending.operation_id||pending.operation_id!==receipt?.operation_id)return null;
 const report=receipt.readback;
 return report?.skipped_assets?.length&&!report.assets?.length?report:null;
}

// Only pending data changes and actual receipts drive the visible status.
export function premiereStatus(state,error){
 if(error)return {title:'Premiere status unavailable',next:'Connection lost; retrying automatically',attention:true};
 if(!state)return {title:'Premiere',next:''};
 if(!state.paired)return {title:'Premiere not connected',next:''};
 const count=state.pending?.length||0;
 const attention=!!state.journal?.error||['error','conflict'].includes(state.state);
 const summary=state.snapshot_summary;
 const savedAt=Math.max(state.last_saved_at||0,summary?.saved_at||0,summary?.imports_saved_at||0)||null;
 const held=state.state==='unchanged'||summary?.unchanged;
 const unchanged=(summary?.skipped_assets?.length||0)+(summary?.skipped_aliases?.length||0);
 const bins=summary?.skipped_bins?.length||0;
 const added=summary?.imported_assets?.length||0;

 const takes=state.deferred_takes?.filter(t=>t.reason!=='source').length||0;
 if(unchangedConflict(state))return {title:'Premiere · no clips updated',next:'See which clips to check',attention:true,savedAt};
 if(!attention&&!count&&(held||state.state==='saved'||(state.state==='cancelled'&&state.cancel_event?.code==='source_unavailable'))&&(unchanged||takes||bins||held)){
  let title='Premiere';
  if(held){
   if(added)title+=' · '+added+(added===1?' new clip saved':' new clips saved');
   else if(unchanged&&summary.skipped_assets?.length===unchanged&&summary.skipped_assets.every(row=>row.reason==='import'))title+=' · no new clips added';
   else title+=' · edits kept';
  }else if(unchanged)title+=' · '+summary.clips+(summary.clips===1?' clip synced':' clips synced');
  const next=[
   unchanged&&(needsClipCheck(summary)?unchanged+(unchanged===1?' clip to check':' clips to check'):unchanged+' left unchanged'),
   bins&&bins+(summary.skipped_bins.some(b=>b.kind==='person')?' search':' tag')+(bins===1?' bin skipped':' bins skipped'),
   takes&&takes+(takes===1?' synced take to retry':' synced takes to retry')
  ].filter(Boolean).join(' · ');
  return {title,next,attention:!!takes,savedAt};
 }
 const title=attention?'Premiere sync needs attention':state.state==='applied'?'Premiere changes not saved':count?`${count} pending for Premiere`:'Premiere';
 const next=state.state==='error'?'Open for steps to retry':state.state==='conflict'?'Sync paused until reviewed':state.journal?.error?'Sync update failed; retrying automatically':attention?'Sync paused until reviewed':count?'Waiting for Premiere panel':'';
 return {title,next,attention,savedAt};
}

export function updateGuidance(message){
 if(/source time exceeds clip duration|invalid source time|invalid transcript text/i.test(message))return 'Field Lab couldn’t prepare the timing for a clip. You can keep editing. Choose Export diagnostics to share the details.';
 if(/unable to open database|database is locked/i.test(message))return 'Check the ingest drive connection. If this continues, choose Export diagnostics.';
 if(/^(Reconnect the footage drive|Waiting for the first clip duration|View Osmo 360 clips|Clips changed during sync|Premiere is checking links|Pair a Premiere project)/.test(message))return message;
 return '';
}

// Follow a manual update through the save receipt. A previous save or a
// navigation command must never look like confirmation of this update.
export function updateFeedback(state,request,pollError){
 if(request?.preparing)return 'Preparing your Premiere update…';
 if(pollError)return 'Reconnecting to check your Premiere update…';
 const pending=state?.pending?.[0], summary=state?.snapshot_summary;
 if(pending){
  if(pending.operation_kind&&pending.operation_kind!=='snapshot')return pending.status==='queued'?'Open the Field Lab panel in Premiere and leave automatic sync on.':'';
  if(pending.status==='queued')return 'Update queued. Keep the Field Lab panel open in Premiere with automatic sync on.';
  if(pending.status==='applied')return 'Premiere applied your changes. Waiting for it to save…';
  return ''; // The retry controls explain this specific operation.
 }
 if(!request)return '';
 const revision=summary?.revision||0;
 if(request.revision&&revision>request.revision)return '';
 if(revision>request.previous&&summary.saved_at&&!summary.unchanged)return 'Premiere saved the update.';
 if(request.failed)return updateGuidance(request.message)||'Couldn’t confirm the update. Check the last save above. If this continues, choose Export diagnostics.';
 if(summary?.unchanged||state?.state==='unchanged')return summary?.imported_assets?.length?
  'Premiere saved the new clips and kept existing edits.':'Premiere kept the existing clips unchanged.';
 if(request.checked&&request.revision===revision&&revision===request.previous&&summary?.saved_at)return 'No new Library changes to send.';
 return '';
}
