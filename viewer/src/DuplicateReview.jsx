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
  // Each row corresponds to one physical copy, even in groups of three or more.
  const candidates = [];
  for (const group of data?.groups || []) {
    const original = group.copies.find(copy => copy.asset === group.keep);
    for (const copy of group.copies) {
      if (copy.delete) candidates.push({copy, original, bytes:group.size});
    }
  }
  const count = candidates.length;
  const total = candidates.reduce((sum,row) => sum + row.bytes, 0);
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
    {busy && <p role="status">{deleting ? 'Checking copies before removal…' : 'Checking files…'}</p>}
    {error && <p role="alert">{error}</p>}
    {data && <>
      {data.removed != null && <p role="status">Deleted {data.removed} {data.removed === 1 ? 'duplicate' : 'duplicates'}.</p>}
      {count > 0 && <>
        <p>Field Lab keeps the earliest copy and checks that the files are identical. There’s no Undo.</p>
        <button disabled={busy || !!error} onClick={() => load({action:'delete', plan:data.plan})}>
          Delete {count} {count === 1 ? 'duplicate' : 'duplicates'} permanently · {size(total)}
        </button>
        <table className="duplicate-plan">
          <thead><tr><th>Delete ({count})</th><th>Keep · earliest ingest</th><th>Size</th></tr></thead>
          <tbody>{candidates.map(({copy,original,bytes}) =>
            <tr key={copy.asset}><td>{copy.path}</td><td>{original.path}</td><td>{size(bytes)}</td></tr>)}</tbody>
        </table>
      </>}
      {data.checking > 0 && <p>{data.checking} {data.checking === 1 ? 'file' : 'files'} still to check.</p>}
      {data.unresolved > 0 && <p role="alert">{data.unresolved} interrupted moves. Check each move below.
        If both paths exist or both are missing, preserve all files and review the paths in Finder.</p>}
      {data.history.length > 0 && <details open><summary>Quarantine ({data.history.length})</summary>
        {data.history.map(entry => <div key={entry.id} className="duplicate-row">
          <span>{entry.path}{entry.status !== 'quarantined' && <><br/>_DIT_NOTES/.quarantine/{entry.id}.bin</>}</span>{entry.status === 'quarantined' ?
            <button disabled={busy} onClick={() => load({action:'restore',id:entry.id})}>Restore</button> :
            <button disabled={busy} onClick={() => load({action:'recover'})}>Check interrupted move</button>}
        </div>)}</details>}
      {!count && !data.checking && <p>No extra copies ready to remove.</p>}
    </>}
  </section>;
}
