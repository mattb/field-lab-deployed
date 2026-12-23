import test from 'node:test';
import assert from 'node:assert/strict';
import {duplicatePreview} from '../src/duplicate-preview.js';
import {connectMic,stereoChannel} from '../src/stereo-preview.js';

const recording=(mic=0)=>{
  const row={stream:1,channels:2,ltc_channels:[1-mic],listen_channels:[mic]};
  return {...row,audio_streams:[{...row}]};
};
test('direct playback requires one known stereo pair and matching clock and microphone evidence',()=>{
  for(const side of [0,1])assert.equal(stereoChannel(recording(side)),side);
  const info=recording();
  const row=info.audio_streams[0];
  for(const invalid of [
    {},{...row}, {...info,stream:2},{...info,ltc_channels:[0]}, {...info,channels:10},
    {...info,listen_channels:[]},{...info,listen_channels:[1]}, {...info,audio_streams:[row,row]},
    {...info,audio_streams:[null]}, {...info,audio_streams:[{...row,channels:1}]},
    {...info,audio_streams:[{...row,listen_channels:[1]}]},
    {...info,audio_streams:[{...row,ltc_channels:[0,1]}]},
  ])assert.equal(stereoChannel(invalid),null);
});

test('only the chosen mic reaches both outputs and cleanup is silent',async t=>{
  const links=[];
  const node=name=>({name,connect(target,...terms){links.push([name,target.name,...terms]);}});
  let closed=0,started=0;
  const previous=globalThis.AudioContext;
  t.after(()=>{if(previous)globalThis.AudioContext=previous;else delete globalThis.AudioContext;});
  globalThis.AudioContext=class {
    destination=node('speakers');
    createChannelSplitter(){return node('split');}
    createChannelMerger(){return node('merge');}
    createMediaElementSource(){return node('source');}
    async close(){closed++;}
    async suspend(){}
    async resume(){started++;}
  };
  const media=Object.assign(new EventTarget(),{videoWidth:1920,webkitAudioDecodedByteCount:100});
  assert.throws(()=>connectMic(media,2,()=>{}),/Unknown microphone/);
  assert.throws(()=>connectMic(new EventTarget(),0,()=>{}),/confirm audio/);
  for(const channel of [0,1]){
    const disconnect=connectMic(media,channel,()=>assert.fail('unexpected fallback'));
    assert.deepEqual(links.splice(0),[
      ['split','merge',channel,0],['split','merge',channel,1],
      ['merge','speakers'],['source','split']
    ]);
    media.dispatchEvent(new Event('play'));
    disconnect();
    media.dispatchEvent(new Event('play'));
  }
  assert.equal(started,2);
  assert.equal(closed,2);
  globalThis.AudioContext.prototype.createMediaElementSource=()=>{throw Error('unavailable');};
  assert.throws(()=>connectMic(media,1,()=>{}),/unavailable/);
  assert.equal(closed,3);
});

test('duplicate preview takes the mic channel from the actual selected camera file',()=>{
  const assets=[0,1].map(mic=>({id:String(mic),kind:'video',relative_path:mic+'.mp4',
    media_url:'/media/'+mic+'.mp4',timecode_audio:recording(mic)}));
  for(const asset of assets){
    const media=duplicatePreview({assets},{asset:asset.id,path:asset.relative_path},'');
    assert.equal(stereoChannel(media.timecode),Number(asset.id));
  }
});
