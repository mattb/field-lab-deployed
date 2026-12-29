import test from 'node:test';
import assert from 'node:assert/strict';
import {ingestLocation,recordingTime} from '../src/recording-time.js';
import {normalizeCatalog} from '../src/data.js';

function asset(tags, extra={}) {
  return normalizeCatalog({assets:[{name:'Camera.MOV',metadata:{probe:{format:{tags}}},...extra}]}).assets[0];
}

test('QuickTime local capture date outranks UTC creation time, preserving its own calendar day',()=>{
  const clip=asset({'com.apple.quicktime.creationdate':'2026-12-01T01:25:46+1300',creation_time:'2026-11-30T12:25:46Z'});
  assert.deepEqual(recordingTime(clip),{label:'Recorded', value:'1 Dec 2026, 01:25:46 UTC+13:00',source:'Camera creation date'});
});
test('the mic recorder clock is separate from the ingest date and any timecode',()=>{
  const clip=asset({date:'2026-10-20',creation_time:'20:01:31',time_reference:'25871870'},
      {kind:'audio',relative_path:'20261220/TX1-004/TX01.wav'});
  assert.equal(recordingTime(clip).value,'20 Oct 2026, 20:01:31');
  assert.equal(ingestLocation(clip),'20 Dec 2026 · TX1-004');
});
test('media creation metadata stays UTC and does not claim a camera recording date',()=>{
  const result=recordingTime(asset({creation_time:'2018-12-04T08:47:23.000000Z'}));
  assert.equal(result.label,'File created');
  assert.equal(result.value,'4 Dec 2018, 08:47:23 UTC');
});
test('a valid media stream can supply the time when the container has none',()=>{
  const clip=asset({});
  clip.metadata.probe.streams=[{codec_type:'video',disposition:{attached_pic:1},tags:{creation_time:'2000-01-01'}},
    {codec_type:'video',tags:{creation_time:'2024-02-29 13:00:01-08:00'}}];
  assert.equal(recordingTime(clip).value,'29 Feb 2024, 13:00:01 UTC-08:00');
});
test('pending and cached DJI recordings show filename estimates and source volume ingest path',()=>{
  const clip={name:'DJI_20261124080813_0006_D.MP4',relative_path:'drive-a/20261201/card/file',original_relative_path:'20261201/Pocket4P-B-006/DCIM/100MEDIA/file'};
  assert.equal(recordingTime(clip).value,'24 Nov 2026, 08:08:13');
  assert.equal(recordingTime(clip).label,'From filename');
  assert.equal(ingestLocation(clip),'1 Dec 2026 · Pocket4P-B-006');
  assert.equal(recordingTime({name:'TX01_MIC001_20261020_200131_orig.wav'}).value,'20 Oct 2026, 20:01:31');
});
test('invalid dates, raw timecode and modification times never become recording dates',()=>{
  const clip=asset({date:'2026-02-29',creation_time:'20:01:31'},{name:'DJI_20261331050811_B.MP4',mtime:1780000000,relative_path:'20261201/clip.mov'});
  assert.equal(recordingTime(clip),null);
  assert.equal(ingestLocation(clip),'1 Dec 2026');
  assert.equal(ingestLocation({relative_path:'20261131/clip.mov'}),'');
  assert.equal(ingestLocation({relative_path:'other/clip.mov'}),'');
  assert.equal(recordingTime({timecode_audio:{day:'2026-11-20'}}).label,'Estimated recording day');
});
