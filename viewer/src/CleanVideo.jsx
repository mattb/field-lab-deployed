import React,{useLayoutEffect,useRef} from 'react';
import {safeLocalUrl} from './data.js';

export function voicePreview(asset,sample){
  if(asset?.projection==='dji-dual-fisheye'){
    const src=safeLocalUrl(asset.media_url);
    return {src:src&&src+'?osmo=proxy',start:sample.start,end:sample.end};
  }
  if(!asset?.timecode_audio?.ltc_channels?.length)
    return {src:safeLocalUrl(asset?.preview_url||asset?.media_url),start:sample.start,end:sample.end};
  const base=safeLocalUrl(asset.media_url);
  const start=Math.max(0,Math.round(sample.start*1000));
  const length=Math.min(60000,Math.round(sample.end*1000)-start);
  return {src:base&&base+'?listen=sample&start='+start+'&length='+length,start:0,end:length/1000};
}

// Never let an unsupported browser fall back to playing raw timecode.
export function CleanVideo({as:Element="video",mediaRef,clean,src,onError,...props}){
  const error=useRef(onError);
  error.current=onError;
  useLayoutEffect(()=>{
    const video=mediaRef.current;
    let closed=false,hls;
    const fail=()=>{
      if(closed)return;
      video.dispatchEvent(new Event('previewerror'));
      error.current?.();
    };
    async function start(){
      if(!src){queueMicrotask(fail);return;}
      if(!clean){video.src=src;return;}
      const url=src+'?listen=playlist';
      const {default:Hls}=await import('hls.js');
      if(closed)return;
      if(!Hls.isSupported()){if(video.canPlayType('application/vnd.apple.mpegurl'))video.src=url;else fail();return;}
      hls=new Hls({maxBufferLength:8,maxMaxBufferLength:12,backBufferLength:8,enableWorker:false});
      hls.on(Hls.Events.ERROR,(_,event)=>{if(event.fatal)fail();});
      hls.loadSource(url);
      hls.attachMedia(video);
    }
    video.addEventListener('error',fail);
    start().catch(fail);
    return ()=>{closed=true;video.removeEventListener('error',fail);hls?.destroy();video.pause();video.removeAttribute('src');video.load();};
  },[mediaRef,clean,src,Element]);
  return <Element key={clean?'clean':'original'} {...props} data-preview={clean?'clean':'native'} ref={mediaRef}/>;
}
