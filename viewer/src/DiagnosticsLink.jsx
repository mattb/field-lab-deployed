import {readCheck} from './read-check.js';
import React,{useEffect,useRef,useState} from 'react';
import {previewDiagnostics} from './preview.js';
import {apiPath,volumeLabel} from './multivolume.js';
import {size} from './duplicate-selection.js';
import './diagnostics.css';

async function downloadReport(investigation){
  const link=document.createElement('a');
  link.href='/api/diagnostics';
  link.download='Field-Lab-diagnostics.json';
  let url;
  try{
    const response=await fetch(link.href,{cache:'no-store',signal:AbortSignal.timeout(10000)});
    if(!response.ok)throw Error();
    const report={...await response.json(),playback:previewDiagnostics(),duplicate_investigation:investigation};
    url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));
    link.href=url;
  }catch{
    // A plain server download is fine for a quick export, but would silently omit a check.
    if(investigation)throw Error();
  }
  link.click();
  if(url)setTimeout(()=>URL.revokeObjectURL(url),30000);
}

function Results({result}){
  const [include,setInclude]=useState(false),[saving,setSaving]=useState(false),[message,setMessage]=useState('');
  async function save(){
    setSaving(true);
    setMessage('');
    try{
      const findings=result.findings.map(({examples,...row})=>include?{...row,examples}:row);
      await downloadReport({...result,findings});
      setMessage('Download started.');
    }catch{
      setMessage('Couldn’t download the report. Try saving again.');
    }finally{setSaving(false);}
  }
  return <>
    <p role="status"><strong>{result.files.toLocaleString()} {result.files===1?'file':'files'} found · {result.skipped.toLocaleString()} skipped</strong><br/>
      {result.exact_copies===1?'1 identical copy':result.exact_copies.toLocaleString()+' identical copies'}
      {result.exact_copies>0&&' · '+size(result.extra_bytes)+' total file size'}</p>
    {result.stream_matches>0&&<p>Matching video and sound can have different timecode or camera information. Keep both files.</p>}
    {result.findings.map(({reason,count,examples},i)=>
      !examples.length?<p key={i}>{reason}</p>:<details key={i}><summary>{reason} ({count})</summary>
        <ul>{examples.map((example,j)=><li key={j}>{example}</li>)}</ul>
      </details>)}
    {result.findings.some(row=>row.examples.length>0)&&
      <label className="report-examples"><input type="checkbox" checked={include} onChange={e=>{setInclude(e.target.checked);setMessage('');}}/> Include example file paths in the report</label>}
    <p className="report-note">The standard diagnostics may already include clip names. Review before sharing.</p>
    <button className="primary-button" disabled={saving} onClick={save}>{saving?'Preparing report…':'Save diagnostics with results'}</button>
    <span role="status">{message}</span>
  </>;
}

function FolderCheck({base,initial}){
  const [folders,setFolders]=useState(null),[folder,setFolder]=useState('');
  const [attempt,setAttempt]=useState(0),[progress,setProgress]=useState(null);
  const [result,setResult]=useState(null),[notice,setNotice]=useState('');
  const active=useRef(null);
  const endpoint=apiPath(base,'/api/diagnostics/duplicates');
  function post(body,signal){
    return fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal});
  }
  useEffect(()=>{
    const controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),15000);
    let current=true;
    setNotice('');
    (async()=>{
      try{
        const response=await post({action:'folders'},controller.signal);
        if(!response.ok)throw Error();
        const {folders}=await response.json();
        if(!current)return;
        setFolder(folders.includes(initial)?initial:folders.length===1?folders[0]:'');
        setFolders(folders);
      }catch{
        if(current)setNotice('Couldn’t list folders. Check the drive connection and try again.');
      }finally{clearTimeout(timeout);}
    })();
    return ()=>{current=false;clearTimeout(timeout);controller.abort();active.current?.abort();};
  },[endpoint,attempt]);
  async function check(){
    const controller=new AbortController();
    const {signal}=controller;
    active.current=controller;
    setProgress({stage:'Reading folder…'});
    setNotice('');
    try{
      const response=await post({action:'check',folder},signal);
      if(response.status===409){
        const info=await response.json();
        if(!signal.aborted)setNotice(info.available===false?'Connect the drive to check this folder.':'Another folder check is running. Try again when it finishes.');
        return;
      }
      if(!response.ok)throw Error();
      const {error,result}=await readCheck(response,row=>{if(!signal.aborted)setProgress(row);});
      if(!signal.aborted){
        if(error)setNotice(error);
        else setResult(result);
      }
    }catch{
      if(!signal.aborted)setNotice('The check stopped. Check the drive connection and try again.');
    }finally{
      if(active.current===controller){active.current=null;setProgress(null);}
    }
  }
  function stop(){
    active.current?.abort();
    active.current=null;
    setProgress(null);
    setNotice('Check stopped. No files changed.');
  }
  if(!folders)return notice?<p role="status">{notice} <button className="text-button" onClick={()=>setAttempt(n=>n+1)}>Try again</button></p>:<p role="status">Reading folders…</p>;
  if(!folders.length)return <p>No folders found on this drive.</p>;
  return <>
    <label>Day or folder<select disabled={!!progress} value={folder} onChange={e=>{setFolder(e.target.value);setResult(null);setNotice('');}}>
      <option value="">Choose a folder</option>{folders.map(name=><option key={name}>{name}</option>)}
    </select></label>
    {notice&&<p role="status">{notice}</p>}
    {progress?<div role="status">
      <p>{progress.stage}{progress.total>0&&' · '+progress.done.toLocaleString()+' of '+progress.total.toLocaleString()}</p>
      <progress max={progress.total||1} value={progress.total?progress.done:undefined}/>
      <button className="text-button" onClick={stop}>Stop check</button>
    </div>:result?<Results result={result}/>:<button className="primary-button" onClick={check} disabled={!folder}>Check folder</button>}
  </>;
}

function DiskCheck({shoot,volumeId,folder,close}){
  const dialog=useRef(null);
  useEffect(()=>{dialog.current.showModal();},[]);
  const profiles=shoot?.profiles||[];
  const drives=profiles.filter(p=>p.available===true);
  const parts=(folder||'').split('/');
  // A selected offline day still belongs to its drive, even with just one other disk connected.
  const [drive,setDrive]=useState(()=>volumeId||(shoot&&parts[0])||(drives.length===1?drives[0].id:''));
  const label=profiles.find(p=>p.id===drive)?.label||'the ingest drive';
  const connected=drives.some(p=>p.id===drive);
  return <dialog ref={dialog} className="disk-check" aria-labelledby="disk-check-title" onClose={close}>
    <div className="disk-heading">
      <h2 id="disk-check-title">Check duplicates on disk</h2>
      <button className="text-button" onClick={()=>dialog.current.close()}>Close</button>
    </div>
    <p>Compare files across all cards inside one folder, including files the Library doesn’t show. This runs offline and leaves everything in place.</p>
    {shoot&&<label>Drive<select value={connected?drive:''} onChange={e=>setDrive(e.target.value)}>
      <option value="">Choose a drive</option>{drives.map(p=><option key={p.id} value={p.id}>{volumeLabel(p)}</option>)}
    </select></label>}
    {shoot&&!connected?<p>{!drives.length||drive?'Connect '+label+' to check its files.':'Choose the drive to check.'}</p>:
      <FolderCheck key={drive} base={drive?'/primaries/'+drive:''} initial={shoot?(parts[0]===drive?parts[1]:''):parts[0]}/>}
  </dialog>;
}

export function DiagnosticsLink(props){
  const [busy,setBusy]=useState(false),[open,setOpen]=useState(false);
  async function download(event){
    if(event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
    event.preventDefault();
    if(busy)return;
    setBusy(true);
    try{await downloadReport();}finally{setBusy(false);}
  }
  return <div className="diagnostic-actions">
    <a className="diagnostics-link" title="Reports can include clip filenames and timing corrections. Review before sharing." href="/api/diagnostics" download onClick={download}>
      {busy?'Preparing diagnostics…':'Export diagnostics'}
    </a>
    <button className="text-button" aria-haspopup="dialog" onClick={()=>setOpen(true)}>Check duplicates on disk</button>
    {open&&<DiskCheck {...props} close={()=>setOpen(false)}/>}
  </div>;
}
