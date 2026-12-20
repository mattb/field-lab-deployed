import React, {useEffect,useRef,useState} from 'react';
import {CleanVideo} from './CleanVideo.jsx';
import {safeLocalUrl,stamp} from './data.js';
import {hasCleanAudio} from './synced-audio.js';

export function MicPlayer({link,mediaRef,standalone=false}){
 const audioRef=useRef(null);
 const [status,setStatus]=useState('');
 const [failed,setFailed]=useState(false),[muted,setMuted]=useState(false);
 const {from,to,shift,target,label}=link;
 const tone=!!target.timecode_audio?.ltc_channels?.length;
 const src=safeLocalUrl(tone?(standalone?target.preview_url:target.media_url):target.preview_url||target.media_url);
 const unavailable=failed||target.audio_check_pending||!src||!hasCleanAudio(target)||target.available===false;
 useEffect(()=>{
  const video=mediaRef.current,audio=audioRef.current;
  if(!video)return;
  const previous=video.muted;
  video.muted=true;
  if(!audio)return ()=>{video.muted=previous;};
  let closed=false,waiting=video.readyState<3,blocked=false;
  const unavailableMessage='Mic playback unavailable. Choose Camera to hear the camera track.';
  function volume(){
   // Keep camera and microphone mutually exclusive.
   audio.volume=video.volume;
   if(!video.muted)video.muted=true;
  }
  volume();
  function sync(event){
   if(closed||blocked)return;
   const type=event?.type,time=video.currentTime;
   if(['waiting','seeking'].includes(type))waiting=true;
   if(['playing','canplay'].includes(type)&&event.target===video)waiting=false;
   if(time<from||time>=to){
    audio.pause();setStatus('Mic available from '+stamp(from)+' to '+stamp(to));return;
   }
   // Wait until seeking is possible so we never play the WAV from its own start.
   if(audio.readyState<1){setStatus('Loading '+label+'…');return;}
   setStatus('');
   const position=time-shift;
   if(type==='seeking'||type==='seeked'||Math.abs(audio.currentTime-position)>0.09)
     audio.currentTime=Math.max(0,position);
   audio.playbackRate=video.playbackRate;
   if(video.paused||video.ended||video.seeking||waiting){audio.pause();return;}
   if(audio.paused)audio.play().catch(e=>{
    if(!closed&&e.name!=='AbortError'){blocked=true;setStatus(unavailableMessage);}
   });
  }
  const events=['play','playing','pause','waiting','canplay','ended','ratechange','seeking','seeked','timeupdate'];
  events.forEach(e=>video.addEventListener(e,sync));
  video.addEventListener('volumechange',volume);
  audio.addEventListener('loadedmetadata',sync);
  sync();
  return ()=>{
   closed=true;
   events.forEach(e=>video.removeEventListener(e,sync));
   video.removeEventListener('volumechange',volume);
   audio.removeEventListener('loadedmetadata',sync);
   audio.pause();video.muted=previous;
  };
 },[mediaRef,src,from,to,shift,unavailable,tone,label]);
 return <div className="mic-playback" role="status">
  {!unavailable&&<CleanVideo as="audio" mediaRef={audioRef} clean={tone&&!standalone} src={src} preload="auto" hidden
   muted={muted} onError={()=>setFailed(true)}/>}
  {unavailable?(target.audio_check_pending?'Checking mic audio…':'Mic unavailable. Choose Camera for on-camera sound.'):<>
    {status||(muted?label+' muted':'Listening to '+label)}
    <button onClick={()=>setMuted(!muted)}>{muted?'Unmute mic':'Mute mic'}</button>
    {status.startsWith('Mic available')&&<button onClick={()=>{mediaRef.current.currentTime=from;}}>Go to mic start</button>}
  </>}
 </div>;
}
