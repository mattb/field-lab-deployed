// Older catalogs can describe the clock channel without identifying every
// stream. The browser cannot select an arbitrary track by FFmpeg index.
export function stereoChannel(info){
  const rows=info?.audio_streams;
  if(!Array.isArray(rows)||rows.length!==1)return null;
  const row=rows[0];
  if(!Number.isInteger(row?.stream)||row.stream<0||row.stream!==info.stream)return null;
  const mic=row.listen_channels?.[0];
  if(mic!==0&&mic!==1)return null;
  for(const track of [row,info]){
    const {channels,listen_channels:listen,ltc_channels:tone}=track;
    if(channels!==2||!Array.isArray(listen)||listen.length!==1||listen[0]!==mic||
       !Array.isArray(tone)||tone.length!==1||tone[0]!==1-mic)return null;
  }
  return mic;
}

// Called *before* giving the element its source. The unused splitter outlet
// never connects to either speaker. Native volume, mute and seeking still work.
export function connectMic(video,channel,fallback){
  if(channel!==0&&channel!==1)throw Error('Unknown microphone channel');
  if(!('webkitAudioDecodedByteCount' in video)&&!video.audioTracks)
    throw Error('Cannot confirm audio decoding');
  const context=new AudioContext({latencyHint:'interactive'});
  let timer,closed=false;
  const stop=()=>{
    closed=true;
    clearTimeout(timer);
    video.removeEventListener('loadedmetadata',checkTracks);
    video.removeEventListener('play',resume);
    video.removeEventListener('playing',checkPlayback);
    video.removeEventListener('pause',suspend);
    context.close().catch(()=>{});
  };
  function checkTracks(){
    // Unsupported audio can leave a playable but silent movie and vice versa.
    if(!video.videoWidth||video.audioTracks&&video.audioTracks.length!==1)fallback();
  }
  function resume(){
    context.resume().catch(()=>{if(!closed&&!video.paused)fallback();});
  }
  function checkPlayback(){
    clearTimeout(timer);
    timer=setTimeout(()=>{
      if(closed||video.paused||video.seeking)return;
      if(context.state!=='running'||video.webkitAudioDecodedByteCount===0)fallback();
    },750);
  }
  function suspend(){
    clearTimeout(timer);
    context.suspend().catch(()=>{});
  }
  try{
    const split=context.createChannelSplitter(2);
    const stereo=context.createChannelMerger(2);
    split.connect(stereo,channel,0);
    split.connect(stereo,channel,1);
    stereo.connect(context.destination);
    context.createMediaElementSource(video).connect(split);
    video.addEventListener('loadedmetadata',checkTracks);
    video.addEventListener('play',resume);
    video.addEventListener('playing',checkPlayback);
    video.addEventListener('pause',suspend);
    suspend();
    return stop;
  }catch(error){
    stop();
    throw error;
  }
}
