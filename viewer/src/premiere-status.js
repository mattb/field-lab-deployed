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
