import React,{useLayoutEffect,useRef,useState} from 'react';
import {connectMic,stereoChannel} from './stereo-preview.js';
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

// Keep the fallback at the owner's level so the synced microphone and
// diagnostic listeners follow the replacement element as well.
export function useStereoPreview(info,src){
  const mic=stereoChannel(info);
  const [failure,setFailure]=useState(null);
  const failed=failure&&failure.src===src&&failure.mic===mic;
  if(failure&&!failed)setFailure(null);
  return {channel:failed?null:mic,onFallback(video,muted){
    setFailure({src,mic,time:video.currentTime,playing:!video.paused,muted,volume:video.volume});
  },recover:failed?failure:null};
}

// Never let an unsupported browser fall back to playing raw timecode.
export function CleanVideo({as:Element="video",mediaRef,clean,src,onError,route,...props}){
  const channel=clean&&Element==='video'?route?.channel:null;
  const direct=channel===0||channel===1;
  const mode=direct?'stereo':clean?'clean':'native';
  const error=useRef(onError);
  error.current=onError;
  useLayoutEffect(()=>{
    const video=mediaRef.current;
    let closed=false,switching=false,hls,disconnect;
    const recover=route?.recover;
    function restore(){
      if(closed)return;
      video.volume=recover.volume;
      if(recover.muted)video.muted=true;
      if(recover.time)video.currentTime=recover.time;
      if(recover.playing)video.play().catch(()=>{});
    }
    const fail=()=>{
      if(closed||switching)return;
      if(direct){
        switching=true;
        route.onFallback(video,disconnect?video.muted:!!props.muted);
        video.muted=true;
        video.pause();
        return;
      }
      video.dispatchEvent(new Event('previewerror'));
      error.current?.();
    };
    async function start(){
      if(!src){queueMicrotask(fail);return;}
      if(!clean){video.src=src;return;}
      if(direct){
        disconnect=connectMic(video,channel,fail);
        video.muted=!!props.muted;
        video.src=src;
        return;
      }
      if(recover)video.addEventListener('loadedmetadata',restore,{once:true});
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
    return ()=>{
      closed=true;
      video.removeEventListener('error',fail);
      video.removeEventListener('loadedmetadata',restore);
      if(direct)video.muted=true;
      hls?.destroy();
      video.pause();
      video.removeAttribute('src');
      video.load();
      disconnect?.();
    };
  },[mediaRef,clean,src,Element,channel]);
  return <Element key={mode+':'+channel+':'+src} {...props} data-preview={mode} ref={mediaRef}
    muted={direct||!!props.muted} disableRemotePlayback={direct} controlsList={direct?'nodownload noremoteplayback':undefined}/>;
}
