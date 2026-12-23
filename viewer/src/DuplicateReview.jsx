import React, {useEffect, useRef, useState} from 'react';
import {apiPath} from './multivolume';
import {CleanVideo,useStereoPreview} from './CleanVideo.jsx';
import {OsmoPlayer} from './OsmoPlayer.jsx';
import {duplicatePreview} from './duplicate-preview.js';
import './duplicates.css';

function size(bytes) {
  if (bytes >= 1e9) return (bytes / 1e9).toFixed(2) + ' GB';
  return (bytes / 1e6).toFixed(2) + ' MB';
}

function CopyPlayer({media}) {
  const mediaRef = useRef(null);
  const [time,setTime] = useState(0);
  const [failed,setFailed] = useState(false);
  const route=useStereoPreview(media?.kind==='video'?media.timecode:null,media?.src);
  if (!media || failed) return <p role="status">This copy can’t play here. Use the path above to find it in Finder.</p>;
  if (media.kind === 'tone') return <p>Timecode only. No microphone track.</p>;
  if (media.kind === 'osmo') return <OsmoPlayer src={media.src} mediaRef={mediaRef}
    onReady={()=>{}} playhead={time} onTime={setTime}/>;
  return <>
    {media.muted && <p>Checking audio. Preview starts muted.</p>}
    <CleanVideo mediaRef={mediaRef} as={media.kind} src={media.src} clean={media.clean} route={route}
      muted={media.muted} controls playsInline preload="metadata" onError={()=>setFailed(true)}/>
  </>;
}

function CopyCell({file}) {
  return <td><span className="duplicate-path">{file.path}</span>
    {file.size != null && <strong>{size(file.size)}</strong>}
  </td>;
}

function ComparePair({catalog,apiBase,copy,original}) {
  const [earlier,setEarlier]=useState(true);
  const file=earlier?original:copy;
  const media=duplicatePreview(catalog,file,apiBase);
  return <tr className="duplicate-comparison"><td colSpan={3}>
    <div className="duplicate-row">
      <button aria-pressed={!earlier} onClick={()=>setEarlier(false)}>Later copy</button>
      <button aria-pressed={earlier} onClick={()=>setEarlier(true)}>Earliest ingest</button>
      <span>{file.path} · {file.size.toLocaleString()} bytes</span>
    </div>
    <CopyPlayer key={file.asset} media={media}/>
  </td></tr>;
}

export function DuplicateReview({apiBase='', catalog, readOnly=false, onChanged}) {
  const [expanded,setExpanded] = useState(null);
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
  const waiting = count > 0 && data?.waiting_for_sync;
  const blocked = (data?.groups || []).flatMap(group =>
    group.copies.filter(c => c.asset !== group.keep && !c.delete && c.premiere && c.available));
  const total = candidates.reduce((sum,row) => sum + row.bytes, 0);
  const endpoint = apiPath(apiBase, '/api/duplicates');
  const fetched = useRef(null);
  async function load(action, signal, silent=false) {
    fetched.current = catalog;
    if (action) setExpanded(null);
    setDeleting(action?.action==='delete');
    if(!silent)setBusy(true);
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
      if (!signal?.aborted) setError(e instanceof TypeError ?
        'Check the ingest drive connection, then choose Refresh to see which files remain.' : e.message);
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
  useEffect(() => {
    if (!waiting || busy || error || readOnly) return;
    const controller=new AbortController();
    const timer=setTimeout(()=>load(null,controller.signal,true),5000);
    return ()=>{clearTimeout(timer);controller.abort();};
  },[data,busy,error,endpoint,readOnly,waiting]);
  if (readOnly) return <p>Choose a connected volume to review duplicates.</p>;
  return <section className="duplicate-review" aria-busy={busy}>
    <div className="duplicate-row"><h2>Duplicates</h2>
      {error && <button disabled={busy} onClick={() => load()}>Refresh</button>}</div>
    {busy && <p role="status">{deleting ? 'Checking copies before removal…' : 'Checking files…'}</p>}
    {error && <p role="alert">{error}</p>}
    {data && <>
      {data.removed != null && <p role="status">Deleted {data.removed} {data.removed === 1 ? 'duplicate' : 'duplicates'}.</p>}
      {count > 0 && <>
        <p>Both files in each pair have the same size and matching content fingerprints. Names alone never qualify.
          Field Lab keeps the earliest ingest and compares every byte before deleting a later copy. There’s no Undo.</p>
        {waiting && <p role="status">{['error','conflict'].includes(waiting)
          ? 'Sync is paused. Choose Premiere at the top of the Library to resume it.'
          : 'Open the paired project and Field Lab panel in Premiere with automatic sync on. You can delete these copies once sync finishes.'}</p>}
        <button disabled={busy || !!error || !!waiting} onClick={() => load({action:'delete', plan:data.plan})}>
          Delete {count} {count === 1 ? 'duplicate' : 'duplicates'} permanently · {size(total)}
        </button>
        <table className="duplicate-plan">
          <thead><tr><th>Delete ({count})</th><th>Keep · earliest ingest</th><th>Compare</th></tr></thead>
          <tbody>{candidates.map(({copy,original}) => {
            const open=expanded===copy.asset;
            return <React.Fragment key={copy.asset}>
              <tr>
                <CopyCell file={copy}/><CopyCell file={original}/>
                <td><button disabled={busy && deleting} aria-expanded={open}
                  aria-label={`${open?'Close':'Compare'} ${copy.path}`}
                  onClick={()=>setExpanded(open?null:copy.asset)}>{open?'Close':'Preview'}</button></td>
              </tr>
              {open && <ComparePair catalog={catalog} apiBase={apiBase} copy={copy} original={original}/>}
            </React.Fragment>;
          })}</tbody>
        </table>
      </>}
      {blocked.length>0 && <details><summary>{blocked.length} {blocked.length===1?'copy needs':'copies need'} the original Premiere project</summary>
        <p>Pair the original project in the Library so Field Lab can check its links.</p>
        {blocked.map(copy=><p key={copy.asset}>{copy.path}</p>)}
      </details>}
      {data.checking > 0 && <p>{data.checking} {data.checking === 1 ? 'file' : 'files'} still to check.</p>}
      {data.unresolved > 0 && <p role="alert">{data.unresolved} interrupted moves. Check each move below.
        If both paths exist or both are missing, preserve all files and review the paths in Finder.</p>}
      {data.history.length > 0 && <details open><summary>Quarantine ({data.history.length})</summary>
        {data.history.map(entry => <div key={entry.id} className="duplicate-row">
          <span>{entry.path}{entry.status !== 'quarantined' && <><br/>_DIT_NOTES/.quarantine/{entry.id}.bin</>}</span>{entry.status === 'quarantined' ?
            <button disabled={busy} onClick={() => load({action:'restore',id:entry.id})}>Restore</button> :
            <button disabled={busy} onClick={() => load({action:'recover'})}>Check interrupted move</button>}
        </div>)}</details>}
      {!count && !blocked.length && !data.checking && <p>No extra copies ready to remove.</p>}
    </>}
  </section>;
}
