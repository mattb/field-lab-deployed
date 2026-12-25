import React from 'react';

export async function fetchRevision(url, revisions, signal) {
  const etag = revisions.get(url);
  const response = await fetch(url, {
    cache: 'no-store',
    signal: AbortSignal.any([signal, AbortSignal.timeout(30000)]),
    headers: etag ? {'If-None-Match': etag} : {},
  });
  if (response.status === 304) return null;
  if (!response.ok) throw Error('Library update delayed. Retrying automatically.');
  const value = await response.json();
  if (!signal.aborted) revisions.set(url, response.headers.get('ETag'));
  return value;
}

// A large sealed search publication can be slow to validate on cold start.
// Race it with a lightweight inventory only when the usual endpoint is slow.
export async function fetchLocalCatalog(revisions, signal, onInventory) {
  const fallback = new AbortController();
  let loading;
  function inventory() {
    return loading ||= fetchRevision('/api/inventory',revisions,
      AbortSignal.any([signal,fallback.signal])).then(value=>{
      if(value && !signal.aborted && !fallback.signal.aborted) {
        revisions.delete('/api/catalog');
        onInventory(value);
      }
    }).catch(()=>{});
  }
  const timer=setTimeout(inventory,800);
  try {
    return await fetchRevision('/api/catalog',revisions,signal);
  } catch(error) {
    if(!signal.aborted)await inventory();
    if(!revisions.get('/api/inventory'))throw error;
    return null;
  } finally {
    clearTimeout(timer);
    fallback.abort();
  }
}

export function IngestProgress({status, assets}) {
  if (!status) return null;
  const {stage, phase, bytes_read, bytes_total, bytes_per_second, eta_seconds, current} = status;
  if (phase === 'waiting_for_database' || status.queue_unavailable) return <div role="status">
    {status.database_action || 'Waiting for Library access. Field Lab will retry automatically. If this continues, choose Export diagnostics.'}
  </div>;
  if (phase === 'waiting_for_drive' || phase === 'error') {
    return <div role="status" className="ingest-status">{phase === 'error' ?
      'Open Field Lab AI Progress to review the next step.' : 'Connect the ingest drive. Field Lab will resume automatically.'}</div>;
  }
  if (phase==='waiting_for_project') return <div role="status">Finishing another Library update. Indexing will resume automatically.</div>;
  const cards = status.needs_verification || [];
  const checkCards = cards.length > 1 ? <details>
    <summary>Check {cards.length} transfers in OffShoot</summary>
    {cards.map(card=><div key={card}>{card}</div>)}
  </details> : cards.length === 1 && <span>Check {cards[0]} in OffShoot.</span>;
  if (!status.pending && !status.active && ['idle','complete','failed',undefined].includes(stage)) {
    if(checkCards) return <div className="ingest-status" role="status">{checkCards}</div>;
    if(status.errors || status.library_failed) return <div role="status">
      Open Field Lab AI Progress to review unfinished work.
    </div>;
    return null;
  }
  const ready = status.library_ready ?? assets.filter(a=>a.status==='ready').length;
  const total = status.library_total ?? assets.length;
  const label = {reconciling:'Checking ingests', discovery:'Finding folders', scanning:'Finding clips',hashing:'Checking for duplicates',
    inventory:'Preparing clips',warming:'Loading models',processing:'Analysing footage',indexing:'Updating search',file_complete:'Finished a clip'}[stage] || 'Indexing';
  return <div className="ingest-status" role="status">
    {label}{current && ' · '+current.split('/').pop()}
    {stage==='discovery' && status.total>0 && <> · {status.completed} of {status.total} folders</>}
    {total>0 && <> · {ready} of {total} analysed</>}
    {bytes_total>0 && stage==='hashing' && <> · {(bytes_read/1e9).toFixed(2)} of {(bytes_total/1e9).toFixed(2)} GB
      {bytes_per_second>0 && <> · {Math.round(bytes_per_second/1e6)} MB/s</>}
      {eta_seconds>0 && <> · about {Math.ceil(eta_seconds/60)} min left in this check</>}</>}
    {status.pending>0 && <> · {status.pending} unfinished ingests</>}
    {status.library_failed>0 && <> · {status.library_failed} need review</>}
    {checkCards && <>{cards.length===1 && " · "}{checkCards}</>}
  </div>;
}
