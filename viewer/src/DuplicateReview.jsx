import React, {useEffect, useRef, useState} from 'react';
import {apiPath} from './multivolume';
import './duplicates.css';

function size(bytes) {
  if (bytes >= 1e9) return (bytes / 1e9).toFixed(2) + ' GB';
  return (bytes / 1e6).toFixed(2) + ' MB';
}

export function DuplicateReview({apiBase='', catalog, readOnly=false, onChanged}) {
  const [data, setData] = useState(null);
  const [deleting,setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [page, setPage] = useState(0);
  const candidates = data?.groups.flatMap(g => g.copies.filter(c => c.delete).map(() => g.size)) || [];
  const count = candidates.length;
  const endpoint = apiPath(apiBase, '/api/duplicates');
  const fetched = useRef(null);
  async function load(action, signal) {
    fetched.current = catalog;
    setDeleting(action?.action==='delete');
    setBusy(true);
    setError('');
    try {
      const options = action ? {method:'POST', headers:{'Content-Type':'application/json','X-Field-Lab-CSRF':data.token},
        body:JSON.stringify({...action,project:data.project})} : {cache:'no-store',signal};
      const response = await fetch(endpoint, options);
      const result = await response.json();
      if (!response.ok) throw Error(result.error || 'Refresh Duplicates.');
      setData(result);
      setPage(old => Math.max(0, Math.min(old, Math.ceil(result.groups.length / 30) - 1)));
      if (action) onChanged();
    } catch (e) {
      if (!signal?.aborted) setError(e.message);
    } finally {
      if (!signal?.aborted) setBusy(false);
    }
  }
  useEffect(() => {
    const controller = new AbortController();
    setData(null);
    if (!readOnly) load(null, controller.signal);
    return () => controller.abort();
  }, [endpoint,readOnly]);
  useEffect(() => {
    if (readOnly || busy || error || fetched.current === catalog) return;
    const timer=setTimeout(()=>load(),500);
    return ()=>clearTimeout(timer);
  },[catalog,readOnly,busy,error]);
  if (readOnly) return <p>Choose a connected volume to review duplicates.</p>;
  return <section className="duplicate-review" aria-busy={busy}>
    <div className="duplicate-row"><h2>Duplicates</h2>
      {error && <button disabled={busy} onClick={() => load()}>Refresh</button>}</div>
    {busy && <p role="status">{deleting ? 'Checking files and Premiere links before removal…' : 'Checking files…'}</p>}
    {error && <p role="alert">{error}</p>}
    {data && <>
      {data.removed != null && <p role="status">Deleted {data.removed} {data.removed === 1 ? 'duplicate' : 'duplicates'}.</p>}
      {count > 0 && <>
        <p>Field Lab keeps the earliest ingest and checks every byte against it. Deletion cannot be undone.</p>
        <button disabled={busy || !!error} onClick={() => load({action:'delete', plan:data.plan})}>
          Delete {count} {count === 1 ? 'duplicate' : 'duplicates'} permanently · {size(candidates.reduce((a,b)=>a+b,0))}
        </button>
      </>}
      {data.checking > 0 && <p>{data.checking} files awaiting checks. This list updates automatically.</p>}
      {data.paired && count > 0 &&
        <p>Keep the paired Premiere project open with Field Lab sync on. Field Lab relinks clips to the earliest ingest and saves the project before deleting copies.</p>}
      {data.unresolved > 0 && <p role="alert">{data.unresolved} interrupted moves. Check each move below.
        If both paths exist or both are missing, preserve all files and review the paths in Finder.</p>}
      {data.history.length > 0 && <details open><summary>Quarantine ({data.history.length})</summary>
        {data.history.map(entry => <div key={entry.id} className="duplicate-row">
          <span>{entry.path}{entry.status !== 'quarantined' && <><br/>_DIT_NOTES/.quarantine/{entry.id}.bin</>}</span>{entry.status === 'quarantined' ?
            <button disabled={busy} onClick={() => load({action:'restore',id:entry.id})}>Restore</button> :
            <button disabled={busy} onClick={() => load({action:'recover'})}>Check interrupted move</button>}
        </div>)}</details>}
      {data.groups.length === 0 && <p>No matching copies found so far.</p>}
      {data.groups.length > 30 && <div className="duplicate-row">
        <button disabled={busy || !page} onClick={() => setPage(page - 1)}>Previous</button>
        <span>{page+1} / {Math.ceil(data.groups.length / 30)}</span>
        <button disabled={busy || (page+1)*30 >= data.groups.length} onClick={() => setPage(page+1)}>Next</button>
      </div>}
      {data.groups.slice(page*30,page*30+30).map(group =>
        <details key={group.digest}><summary>{group.copies[0].path} · {size(group.size)}</summary>
          {group.copies.map(copy => <p key={copy.asset}>{copy.delete ? 'Delete' : 'Keep'} · {copy.path}</p>)}
        </details>)}
    </>}
  </section>;
}
