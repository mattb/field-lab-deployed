import React,{useMemo} from 'react';
import {footageTotal} from './clip-locations.js';
import {stamp} from './data.js';

export function LibraryTitle({catalog}) {
  const total=useMemo(()=>footageTotal(catalog?.assets||[]),[catalog?.assets]);
  return <div style={{display:'flex',alignItems:'baseline',flexWrap:'wrap',columnGap:14}}>
    <h1>{catalog?.project.name||'Media library'}</h1>
    {!!total.count&&<span style={{fontSize:13,color:'#606060',fontVariantNumeric:'tabular-nums'}}
      title={`Whole library · ${total.count} unique video files · ${stamp(total.seconds)}${total.pending?' · '+total.pending+' durations pending':''}`}>
      {total.label}
    </span>}
  </div>;
}
