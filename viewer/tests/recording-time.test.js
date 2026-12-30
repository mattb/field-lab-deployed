import test from 'node:test';
import assert from 'node:assert/strict';
// Set the laptop zone before loading the shared display formatter in this test process.
process.env.TZ = 'Pacific/Auckland';
const {ingestLocation,recordingTime} = await import('../src/recording-time.js');
import {normalizeCatalog} from '../src/data.js';

function asset(tags, extra={}) {
  return normalizeCatalog({assets:[{name:'Camera.MOV',metadata:{probe:{format:{tags}}},...extra}]}).assets[0];
}

test('QuickTime local capture date outranks UTC creation time, preserving its own calendar day',()=>{
  const clip=asset({'com.apple.quicktime.creationdate':'2026-12-01T01:25:46+1300',creation_time:'2026-11-30T12:25:46Z'});
  assert.deepEqual(recordingTime(clip),{label:'Recorded', value:'1 Dec 2026, 01:25:46 NZDT',source:'Camera creation date'});
});
test('the mic recorder clock is separate from the ingest date and any timecode',()=>{
  const clip=asset({date:'2026-10-20',creation_time:'20:01:31',time_reference:'25871870'},
      {kind:'audio',relative_path:'20261220/TX1-004/TX01.wav'});
  assert.equal(recordingTime(clip).value,'20 Oct 2026, 20:01:31');
  assert.equal(ingestLocation(clip),'20 Dec 2026 · TX1-004');
});
test('media creation metadata uses the laptop clock and does not claim a camera recording date',()=>{
  const result=recordingTime(asset({creation_time:'2018-12-04T08:47:23.000000Z'}));
  assert.equal(result.label,'File created');
  assert.equal(result.value,'4 Dec 2018, 21:47:23 NZDT');
});
test('a valid media stream can supply the time when the container has none',()=>{
  const clip=asset({});
  clip.metadata.probe.streams=[{codec_type:'video',disposition:{attached_pic:1},tags:{creation_time:'2000-01-01'}},
    {codec_type:'video',tags:{creation_time:'2024-02-29 13:00:01-08:00'}}];
  assert.equal(recordingTime(clip).value,'1 Mar 2024, 10:00:01 NZDT');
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

test('midnight rollover changes the recording day without changing the ingest folder',()=>{
  const clip=asset({creation_time:'2026-12-31T11:00:00Z'},{relative_path:'20270102/Card/clip.mov'});
  assert.equal(recordingTime(clip).value,'1 Jan 2027, 00:00:00 NZDT');
  assert.equal(ingestLocation(clip),'2 Jan 2027 · Card');
});
test('the offset follows daylight saving on the recording date',()=>{
  assert.equal(recordingTime(asset({creation_time:'2026-04-04T13:59:59Z'})).value,'5 Apr 2026, 02:59:59 NZDT');
  assert.equal(recordingTime(asset({creation_time:'2026-04-04T14:00:00+00:00'})).value,'5 Apr 2026, 02:00:00 NZST');
  assert.equal(recordingTime(asset({creation_time:'2026-06-30 22:15:00'})).value,'30 Jun 2026, 22:15:00');
});
test('a laptop outside New Zealand uses its own clock',async()=>{
  process.env.TZ='America/Los_Angeles';
  try {
    const local=await import('../src/recording-time.js?california');
    assert.match(local.recordingTime(asset({creation_time:'2026-12-01T01:25:46+1300'})).value,/^30 Nov 2026, 04:25:46 /);
  } finally { process.env.TZ='Pacific/Auckland'; }
});
