import React,{useMemo} from 'react';
import {footageTotal} from './clip-locations.js';

function elapsed(seconds) {
  if (seconds < 1) return seconds ? '<1s' : '0s';
  const h = Math.floor(seconds / 3600), m = Math.floor(seconds % 3600 / 60);
  return (h ? h+'h ' : '') + (h || m ? m+'m ' : '') + Math.floor(seconds % 60)+'s';
}

export function LibraryTitle({catalog}) {
  const total=useMemo(()=>footageTotal(catalog?.assets||[]),[catalog?.assets]);
  const duplicates=total.files-total.count;
  return <div style={{display:'flex',alignItems:'baseline',flexWrap:'wrap',columnGap:14}}>
    <h1>{catalog?.project.name||'Media library'}</h1>
    {!!total.count&&<div role="group" aria-label="Library video time"
      style={{display:'flex',flexWrap:'wrap',columnGap:14,rowGap:3,fontSize:13,color:'#606060',fontVariantNumeric:'tabular-nums'}}>
      {total.seconds>0&&<>
        <span>Unique video <strong>{elapsed(total.seconds)}</strong></span>
        <span>Including duplicates <strong>{elapsed(total.withDuplicates)}</strong></span>
      </>}
      {total.checking>0 ? <span>Checking for duplicates…</span> :
        <span>{duplicates} duplicate {duplicates===1?'video':'videos'} in Library</span>}
      {total.pending>0&&<span>{total.seconds?total.pending+(total.pending===1?' duration pending':' durations pending'):'Counting video time…'}</span>}
      {total.unavailable>0&&<span>{total.unavailable} missing LRF</span>}
    </div>}
  </div>;
}
