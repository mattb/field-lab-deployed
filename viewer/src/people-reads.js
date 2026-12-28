import {apiPath} from './multivolume.js';

// Project and read-only shoot endpoints use the same query contract.
export function reviewUrl(base, path, {clip, person, matches}={}) {
  const url=apiPath(base,path);
  const params=person ? {person_id:person,...(matches?{matches:'1'}:{})}
    : clip ? {content_id:clip} : {summary:'1'};
  return url+'?'+new URLSearchParams(params);
}

// The caller owns cancellation. A timeout is retryable; a navigation is not.
export async function readPeople(url, signal, timeout=10000) {
  const request=AbortSignal.any([signal,AbortSignal.timeout(timeout)]);
  const response=await fetch(url,{signal:request,cache:'no-store'});
  if (!response.ok) throw Error('People read failed');
  const data=await response.json();
  request.throwIfAborted();
  if(!Array.isArray(data?.people))throw Error('People list unavailable');
  return data;
}

// Only keep recent, lightweight clip summaries in memory. Each revisit still
// reads through to the service so edits in another window are reflected.
const summaries=new Map();
export function recentSummary(key) {
  return summaries.get(key);
}
export function rememberSummary(key, data) {
  if(!key || !data.summary)return;
  summaries.delete(key);
  summaries.set(key,data);
  if(summaries.size>24)summaries.delete(summaries.keys().next().value);
}
export function clearSummaries(){summaries.clear();}

export function retryDelay(failures){
  return Math.min(8000, 1000 * 2**(failures-1));
}
