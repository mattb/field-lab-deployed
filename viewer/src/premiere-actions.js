export function revealRange(asset,seconds=0){
 const duration=Number(asset?.duration);
 if(!asset?.id||asset.projection==='dji-dual-fisheye'||!Number.isFinite(duration)||duration<=0)return null;
 const start=Math.max(0,Math.min(Number.isFinite(seconds)?seconds:0,duration-Math.min(duration,1/24)));
 return {asset_id:asset.id,start,end:duration};
}
export function timedSelects(results,assets){
 const byId=new Map(assets.map(a=>[a.id,a])),seen=new Set(),ranges=[];
 for(const r of results){const asset=byId.get(r.assetId),start=Number(r.seconds),end=Number(r.end);
  if(!asset||asset.projection==='dji-dual-fisheye'||r.end==null||!Number.isFinite(start)||!Number.isFinite(end)||start<0||end<=start||end>asset.duration)continue;
  const key=JSON.stringify([asset.id,start,end]);if(seen.has(key))continue;seen.add(key);ranges.push({asset_id:asset.id,start,end});
 }
 return ranges.slice(0,200);
}

// The full host error is available in diagnostics.
export function friendlyMessage(message,fallback){
 return !message||/[\r\n]|\b\w*Error:|\/Users\/|\.js:\d+|Could not seek source clip|Failed to fetch|Load failed|signal timed out|timeout signal|not valid JSON/i.test(message)?fallback:message;
}

// Success is an explicit per-operation acknowledgement, never an inference from
// a request disappearing from the global pending list.
export function nativeCommandState(operation,selects=false){
 const message=friendlyMessage(operation?.message,selects?'Check the sequence in Premiere and try again.':'Check the clip in Premiere and try the preview again.');
 switch(operation?.status){
  case 'saved':return {terminal:true,message:selects?'Selects saved in Premiere — switch to Premiere to view them':'Preview opened in Premiere'};
  case 'cancelled':return {terminal:true,message:operation.message?message:'Request cancelled. Your edits are safe.'};
  case 'applied':return {terminal:false,message:'Applied in Premiere; not saved'};
  case 'queued':return {terminal:false,message:'Waiting for Premiere…'};
  case 'conflict':return {terminal:false,message:operation.message?message:'Premiere changes need review'};
  case 'error':return {terminal:false,message:operation.message?message:'Premiere request needs attention'};
  default:return {terminal:false,message:'Awaiting Premiere confirmation'};
 }
}

export function commandAttemptKey(projectId,kind,payload){
 // Unknown project IDs never share a persistent browser slot.
 return projectId?'fieldlab-premiere-request:'+projectId+':'+kind+':'+JSON.stringify(payload):null;
}
export function loadCommandAttempt(key,storage,createId){
 let id;if(key)try{id=storage?.getItem(key);}catch{}
 id=id||createId();if(key)try{storage?.setItem(key,id);}catch{}
 return {key,id};
}
export function clearCommandAttempt(attempt,storage){
 if(!attempt?.key)return;
 try{if(storage?.getItem(attempt.key)===attempt.id)storage.removeItem(attempt.key);}catch{}
}
