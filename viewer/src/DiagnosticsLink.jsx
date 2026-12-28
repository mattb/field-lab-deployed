import React,{useState} from 'react';
import {previewDiagnostics} from './preview.js';

export function DiagnosticsLink(){
  const [busy,setBusy]=useState(false);
  async function download(event){
    if(event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
    event.preventDefault();
    if(busy)return;
    setBusy(true);
    const link=document.createElement('a');
    link.href=event.currentTarget.href;
    link.download='Field-Lab-diagnostics.json';
    let url;
    try{
      const playback=previewDiagnostics();
      const response=await fetch(link.href,{cache:'no-store',signal:AbortSignal.timeout(10000)});
      if(response.ok){
        const report=await response.json();
        url=URL.createObjectURL(new Blob([JSON.stringify({...report,playback},null,2)],{type:'application/json'}));
        link.href=url;
      }
    }catch{
      // Older browsers can still download the server's original report.
    }finally{
      setBusy(false);
    }
    link.click();
    if(url)setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  return <a className="diagnostics-link" title="Reports can include clip filenames and timing corrections. Review before sharing." href="/api/diagnostics" download onClick={download}>
    {busy?'Preparing diagnostics…':'Export diagnostics'}
  </a>;
}
