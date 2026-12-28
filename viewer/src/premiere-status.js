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

const binReasons={missing:'missing',unavailable:'couldn’t be checked',unexpected:'extra'};
export function searchBinChecks(summary){
 const checks=[];
 for(const [key,title] of [['person','People'],['tag','Tags']]){
  const row=summary?.bin_membership?.[key];
  if(!row||(!row.expected&&!row.unexpected))continue;
  const counts=Object.entries(binReasons).filter(([reason])=>row[reason]>0)
   .map(([reason,label])=>row[reason]+' '+label);
  const examples=(row.examples||[]).filter(e=>e.name||e.bin_name)
   .map(e=>[e.bin_name,e.name,binReasons[e.reason]].filter(Boolean).join(' · '));
  checks.push({label:title+' · '+row.matched+' of '+row.expected+' confirmed',counts:counts.join(' · '),examples});
 }
 return checks;
}

export function unchangedConflict(state){
 const pending=state?.pending?.[0], receipt=state?.last_receipt;
 if(pending?.status!=='conflict'||!pending.operation_id||pending.operation_id!==receipt?.operation_id)return null;
 const report=receipt.readback;
 return report?.skipped_assets?.length&&!report.assets?.length?report:null;
}

// Only pending data changes and actual receipts drive the visible status.
export function premiereStatus(state,error){
 const summary=state?.snapshot_summary;
 const savedAt=Math.max(state?.last_saved_at||0,summary?.saved_at||0,summary?.imports_saved_at||0)||null;
 if(error)return {title:'Premiere status unavailable',next:'Reconnecting…',attention:false,savedAt};
 if(!state)return {title:'Premiere',next:''};
 if(!state.paired)return {title:'Premiere not connected',next:''};
 const count=state.pending?.length||0;
 const normal=(title,next='')=>({title,next,attention:false,savedAt});
 if(unchangedConflict(state))return {title:'Premiere · no clips updated',next:'Open to review and retry',attention:true,savedAt};
 if(['error','conflict'].includes(state.state))return {title:'Premiere sync paused',
  next:state.state==='error'?'Open for steps to retry':'Sync paused until reviewed',attention:true,savedAt};
 if(state.state==='applied')return normal('Premiere · waiting for save');
 if(count)return normal(count+' pending for Premiere','Waiting for Premiere panel');
 if(state.journal?.error){
  if(/^Reconnect the footage drive/.test(state.journal.error))
   return {title:'Premiere sync paused',next:'Reconnect the footage drive',attention:true,savedAt};
  return normal('Premiere','Retrying automatically');
 }
 if(state.state==='unchanged'||summary?.unchanged){
  const added=summary?.imported_assets?.length||0;
  if(added)return normal('Premiere · '+added+(added===1?' new clip saved':' new clips saved'));
  const rows=summary?.skipped_assets;
  return normal(rows?.length&&rows.every(row=>row.reason==='import')?'Premiere · no new clips added':'Premiere · edits kept');
 }
 if(state.state==='saved'&&(summary?.membership_only?.length||summary?.metadata_issues?.length||
   Object.values(summary?.bin_membership||{}).some(row=>row?.missing||row?.unavailable||row?.unexpected)))
  return normal('Premiere · update saved');
 if(state.state==='saved'&&summary?.clips)return normal('Premiere · '+summary.clips+(summary.clips===1?' clip synced':' clips synced'));
 return normal('Premiere');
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
