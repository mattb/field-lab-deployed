import React, {useEffect, useRef, useState} from 'react';
import {apiPath} from './multivolume';
import {CleanVideo,useStereoPreview} from './CleanVideo.jsx';
import {OsmoPlayer} from './OsmoPlayer.jsx';
import {duplicatePreview} from './duplicate-preview.js';
import {checkedPairs,deletion,deletionResult,pairs,size} from './duplicate-selection.js';
import './duplicates.css';

function DeleteProgress({count,total}) {
  const [seconds,setSeconds]=useState(0);
  useEffect(()=>{
    const started=Date.now();
    const timer=setInterval(()=>setSeconds(Math.floor((Date.now()-started)/1000)),1000);
    return ()=>clearInterval(timer);
  },[]);
  return <strong className="duplicate-progress" role="status">
    Checking and deleting {count} {count===1?'copy':'copies'} · {size(total)}
    <span aria-hidden="true"> · {Math.floor(seconds/60)}:{String(seconds%60).padStart(2,'0')}</span>
  </strong>;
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

function CopyCell({file,children}) {
  return <td><div className="duplicate-file">{children}<div><span className="duplicate-path">{file.path}</span>
    {file.size != null && <strong>{size(file.size)}</strong>}
  </div></div></td>;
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
  const [outcome,setOutcome] = useState('');
  const [notice,setNotice] = useState('');
  const [deleting,setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  // A disconnected drive temporarily clears data. Only a new component
  // (a new project view) should select every copy again.
  const [selection,setSelection] = useState(null);
  const candidates = pairs(data);
  const selected = candidates.filter(row => selection?.has(row.key));
  function toggle(key) {
    setSelection(previous => {
      const next = new Set(previous);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }
  const count = candidates.length;
  const total = selected.reduce((sum,row) => sum + row.pair.size, 0);
  const endpoint = apiPath(apiBase, '/api/duplicates');
  const fetched = useRef(null);
  const active = useRef(null);
  async function load(action) {
    if (active.current) return;
    const controller = new AbortController();
    const {signal} = controller;
    active.current = controller;
    fetched.current = catalog;
    const removing=action?.action==='delete_selected';
    if (action) { setExpanded(null); setOutcome(''); setNotice(''); }
    setDeleting(removing);
    setBusy(true);
    setError('');
    function showList(result) {
      setSelection(previous => checkedPairs(result,previous));
      setData(result);
    }
    async function request(options) {
      const response=await fetch(endpoint,options);
      const result=await response.json();
      if (!response.ok) throw Object.assign(new Error(),{result});
      return result;
    }
    try {
      const result=await request(action ? {method:'POST',
        headers:{'Content-Type':'application/json','X-Field-Lab-CSRF':data.token},
        body:JSON.stringify({...action,project:data.project})} : {cache:'no-store',signal});
      if (signal.aborted) return;
      if (removing) setOutcome(deletionResult(result));
      showList(result);
      if (action) onChanged();
    } catch (e) {
      if (signal.aborted) return;
      if (!removing) {
        setError(e.result?.error || 'Check the ingest drive connection and try again.');
        return;
      }
      // A failed response can follow successful deletions. Reconcile once
      // using a read only. Never resend the deletion on the editor's behalf.
      setOutcome(deletionResult(e.result));
      setNotice(e.result?.error || '');
      setDeleting(false);
      try {
        const current=await request({cache:'no-store',signal});
        if (!signal.aborted) showList(current);
      } catch {
        if (!signal.aborted) setError('Reconnect the ingest drive to see which copies remain.');
      }
      if (!signal.aborted) onChanged();
    } finally {
      if (!signal.aborted) {
        active.current=null;
        setBusy(false);
      }
    }
  }
  useEffect(() => {
    setData(null);
    setOutcome('');
    setNotice('');
    if (!readOnly) load();
    return () => {
      active.current?.abort();
      active.current=null;
    };
  }, [endpoint,readOnly]);
  useEffect(() => {
    if (readOnly || busy || error || fetched.current === catalog) return;
    const timer=setTimeout(()=>load(),500);
    return ()=>clearTimeout(timer);
  },[catalog,readOnly,busy,error]);
  if (readOnly) return <p>Choose a connected volume to review duplicates.</p>;
  return <section className="duplicate-review" aria-busy={busy}>
    <h2>Duplicates</h2>
    {busy && !count && <p role="status">Checking files…</p>}
    {(outcome||notice||error) && <div className="duplicate-outcome" role="status">
      {outcome&&<strong>{outcome}</strong>}
      {notice&&<span>{notice}</span>}
      {error&&<><span>{error}</span><button disabled={busy} onClick={()=>load()}>Check files again</button></>}
    </div>}
    {data && <>
      {data.redirects?.length>0 && <details>
        <summary>Where to find originals for relinking ({data.redirects.length})</summary>
        <p>In Premiere, choose <strong>Link Media</strong> and locate the original on this drive.</p>
        <table className="duplicate-plan">
          <thead><tr><th>Deleted copy</th><th>Original to use</th></tr></thead>
          <tbody>{data.redirects.map(({path,keep})=><tr key={path}><td>{path}</td><td>{keep}</td></tr>)}</tbody>
        </table>
      </details>}
      {count > 0 && <>
        <p>Field Lab keeps the earliest copy and checks every byte before deleting a duplicate. Deletion is permanent.</p>
        {data.paired && <p>You can delete copies with Premiere closed. Field Lab reconnects its clips to the originals on the next sync. Until then, they may appear offline.</p>}
        <div className="duplicate-row">
          <button disabled={busy || selected.length===count} onClick={()=>setSelection(new Set(candidates.map(row=>row.key)))}>Select all</button>
          <button disabled={busy || !selected.length} onClick={()=>setSelection(new Set())}>Deselect all</button>
          <span aria-live="polite">{selected.length} of {count} selected</span>
          {busy ? deleting ? <DeleteProgress count={selected.length} total={total}/> : <strong role="status">Checking files…</strong> :
            error ? null :
            selected.length>0 ? <button key="delete" className="duplicate-delete"
              onClick={() => load(deletion(data,selected))}>
              Delete {selected.length} {selected.length === 1 ? 'duplicate' : 'duplicates'} permanently · Free {size(total)}
            </button> : <span role="status">Select a copy below to delete it.</span>}
        </div>
        <table className="duplicate-plan" aria-label="Copies to review">
          <thead><tr><th>Delete ({selected.length})</th><th>Keep · earliest ingest</th><th>Compare</th></tr></thead>
          <tbody>{candidates.map(({copy,original,key}) => {
            const open=expanded===copy.asset;
            return <React.Fragment key={copy.asset}>
              <tr>
                <CopyCell file={copy}>
                  <input type="checkbox" aria-label={`Delete later copy ${copy.path}`}
                    checked={selection?.has(key)} disabled={busy} onChange={()=>toggle(key)}/>
                </CopyCell>
                <CopyCell file={original}/>
                <td><button disabled={busy && deleting} aria-expanded={open}
                  aria-label={`${open?'Close':'Compare'} ${copy.path}`}
                  onClick={()=>setExpanded(open?null:copy.asset)}>{open?'Close':'Preview'}</button></td>
              </tr>
              {open && <ComparePair catalog={catalog} apiBase={apiBase} copy={copy} original={original}/>}
            </React.Fragment>;
          })}</tbody>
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
