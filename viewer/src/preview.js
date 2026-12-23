// Only track the selected player. Never include paths, media URLs or clip IDs.
let active;
export function previewDiagnostics(){
  if(!active)return {selected:'none',player:'none',state:'idle',pending:false,elapsed_ms:0};
  const {selected,player,state,since}=active;
  return {selected,player,state,pending:['loading','waiting','stalled'].includes(state),elapsed_ms:Math.max(0,Date.now()-since)};
}

export function observePreview(selected,media,onDelay,timeout=10000){
  const player=['lrf','clean','native','stereo'].includes(media?.dataset.preview)?media.dataset.preview:'none';
  const current={selected,player,state:'idle',since:Date.now()};
  active=current;
  let timer;
  function change(state){
    if(active!==current||current.state===state)return;
    clearTimeout(timer);
    const previous=current.state;
    current.state=state;
    current.since=Date.now();
    if(previous==='stalled'||state==='stalled')onDelay(state==='stalled');
    if(state==='loading'||state==='waiting')timer=setTimeout(()=>change('stalled'),timeout);
  }
  function update(e){
    if(current.state==='failed')return;
    switch(e.type){
      case 'previewerror':
      case 'error': change('failed');break;
      case 'seeking':
      case 'waiting': if(current.state!=='stalled')change('waiting');break;
      case 'playing': change('playing');break;
      case 'loadedmetadata':
        // A native preview with preload=metadata can stop loading here by design.
        if(media.preload!=='metadata'||media.seeking||!media.paused)return;
        change('ready');break;
      default:
        if(!media.seeking&&media.readyState>=2)change(media.paused?'ready':'playing');
    }
  }
  const events=['loadedmetadata','loadeddata','playing','waiting','seeking','seeked','pause','canplay','ended','error','previewerror'];
  if(media){
    events.forEach(event=>media.addEventListener(event,update));
    change(media.error?'failed':media.readyState>=2?'ready':'loading');
  }
  return ()=>{
    clearTimeout(timer);
    if(active===current)active=null;
    events.forEach(event=>media?.removeEventListener(event,update));
  };
}
