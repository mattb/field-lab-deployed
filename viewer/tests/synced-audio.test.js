import {test} from 'node:test';
import assert from 'node:assert/strict';
import {normalizeCatalog,buildDocuments} from '../src/data.js';
import {clipLocations} from '../src/clip-locations.js';
import {relatedAudio,transcriptRows,correspondingTime,transcriptMessage} from '../src/synced-audio.js';

function fixture(){
 const mics=[1,2,3,4].map(i=>({id:'p:tx'+i,name:'TX0'+i+'.WAV',original_asset_id:'tx'+i,primary_id:'p',
  transcript:[{start:0,end:1,text:'earlier'},{start:11,end:13,text:'hello'},{start:40,end:42,text:'bye'},{start:41,end:44,text:'later'}]}));
 const camera={id:'p:cam',primary_id:'p',name:'CAM.MOV',duration:29,transcript:[{start:5,end:8,text:'shotgun'}],
   synced_audio:mics.map((m,i)=>({asset_id:i===0?m.original_asset_id:m.id,start:0,end:29,offset_seconds:-12,channel_label:'TX0'+(i+1)}))};
 const other={...mics[0],id:'q:tx1',primary_id:'q'};
 const take={...camera,id:'p:cam2',name:'second.MP4',synced_audio:[{asset_id:'tx1',start:3,end:29,offset_seconds:3}]};
 const {assets}=normalizeCatalog({assets:[camera,...mics,other,take]});
 return {assets,related:asset=>relatedAudio(asset,assets,clipLocations(assets))};
}
test('camera combines all four mic timelines with shotgun and trims overlap',()=>{
 const {assets,related}=fixture();
 const links=related(assets[0]);
 assert.deepEqual(links.map(l=>l.target.id),['p:tx1','p:tx2','p:tx3','p:tx4']);
 assert.equal(correspondingTime(links[0],6),18);
 const rows=transcriptRows(assets[0],links);
 assert.deepEqual(rows.map(s=>s.source),['TX01','TX02','TX03','TX04','Camera','TX01','TX02','TX03','TX04']);
 assert.deepEqual(rows.map(s=>s.start),[0,0,0,0,5,28,28,28,28]);
 assert.equal(rows.at(-1).end,29);
 assert.equal(assets[1].transcript[1].start,11);
});
test('WAV keeps its own transcript and links back to all same-volume takes',()=>{
 const {assets,related}=fixture();
 const links=related(assets[1]);
 assert.deepEqual(links.map(l=>l.target.name),['second.MP4','CAM.MOV']);
 assert.equal(correspondingTime(links[0],0),3);
 assert.equal(correspondingTime(links[1],16),4);
 assert.equal(correspondingTime(links[1],2),0);
 assert.equal(transcriptRows(assets[1],links),assets[1].transcript);
 assert.deepEqual(related(assets[5]),[]);
});
test('incomplete or invalid references never create broken links',()=>{
 const {assets,related}=fixture();
 assets[0].synced_audio=[{asset_id:'missing:tx1',offset_seconds:1,start:1,end:3},{asset_id:'tx1',offset_seconds:null,start:0,end:3}];
 assert.deepEqual(related(assets[0]),[]);
 assert.equal(transcriptMessage({transcript_state:'no_speech'}),'No speech detected');
 assert.equal(transcriptMessage({status:'pending'}),'Waiting for transcription');
});
import {sourceRows,hasCleanAudio,matchMessage,emptyTranscript,alignmentLabel,suggestedOffset} from '../src/synced-audio.js';
test('only explicitly scoped references connect recordings across primaries',()=>{
 const {assets,related}=fixture();
 assets[0].synced_audio=[{asset_id:'q:tx1',offset_seconds:1,start:1,end:3,manual:true}];
 assert.equal(related(assets[0])[0].target.id,'q:tx1');
 assert.equal(related(assets[5])[0].target.id,'p:cam');
 assert.equal(related(assets[5])[0].manual,true);
});
test('combined transcript preserves a single utterance, isolated tracks keep overlapping voices',()=>{
 const {assets,related}=fixture(),camera=assets[0],links=related(camera);
 camera.combined_transcript=[{id:0,start:1,end:2,text:'hello',source:'TX01',sourceId:'p:tx1'}];
 camera.synced_transcript=[...camera.combined_transcript,{id:1,start:1,end:2,text:'hello',source:'TX02',sourceId:'p:tx2'}];
 assert.equal(sourceRows(camera,links,null).length,1);
 assert.equal(sourceRows(camera,links,assets[2])[0].source,'TX02');
});
test('LTC-only WAV has no playable channel',()=>{
 assert.equal(hasCleanAudio({timecode_audio:{ltc_channels:[0],listen_channels:[]}}),false);
 assert.equal(hasCleanAudio({timecode_audio:{ltc_channels:[0],listen_channels:[1]}}),true);
 assert.equal(hasCleanAudio({timecode_audio:{ltc_channels:[1],has_clean_audio:true}}),true);
 assert.equal(hasCleanAudio({timecode_audio:{ltc_channels:[1],has_clean_audio:false}}),false);
 assert.equal(hasCleanAudio({}),true);
});

test('matching status distinguishes reasons without warnings on ordinary clips',()=>{
 assert.equal(matchMessage({audio_match_reason:'no_clock'}),'');
 assert.match(matchMessage({audio_match_reason:'no_overlap'}),/overlap/);
 assert.match(matchMessage({audio_match_reason:'rate_mismatch'}),/rates/);
 assert.match(matchMessage({audio_match_reason:'excluded'}),/unlinked/);
});

test('empty transcript is readable with no microphones or after unlinking the last WAV',()=>{
 const camera={transcript_state:'no_speech',kind:'video',transcript:[]};
 assert.equal(emptyTranscript(camera,false,false),'No speech detected');
 assert.equal(emptyTranscript(camera,undefined,true),'No transcript for this take yet');
 assert.equal(emptyTranscript(camera,{transcript:[{}]},true),'No speech in this part of the recording');
});

test('automatic waveform corrections use published timing once in both directions',()=>{
 const {assets,related}=fixture(),camera=assets[0];
 const alignment={status:'offset',correction_seconds:0.07,applied:true};
 camera.synced_audio=[{asset_id:assets[1].id,offset_seconds:-9.93,clock_offset_seconds:-10,start:0,end:24,alignment}];
 const [link]=related(camera);
 assert.equal(correspondingTime(link,1),10.93);
 assert.equal(correspondingTime(related(assets[1]).find(r=>r.target===camera),10.93),1);
 assert.equal(suggestedOffset(link),null);
 assert.match(alignmentLabel(link.alignment),/Aligned automatically/);
 assert.equal(suggestedOffset({shift:-10,alignment:{...alignment,applied:false}}),-9.93);
});
test('fallback search indexes the combined transcript on the corrected video timeline',()=>{
 const {assets}=fixture(),camera=assets[0];
 camera.combined_transcript=[{text:'mic and camera',start:1.07,end:2.07}];
 const rows=buildDocuments({assets}).filter(row=>row.kind==='speech'&&row.assetId===camera.id);
 assert.deepEqual(rows.map(r=>[r.text,r.seconds]),[['mic and camera',1.07]]);
});

test('Osmo recordings without a camera preview explain how to start transcription',()=>{
  assert.match(emptyTranscript({status:'library_only',transcript_state:'pending'},null,false),/matching .LRF.*restart Field Lab/);
});

import {possibleAudio} from '../src/synced-audio.js';
test('possible matches preview at the suggested time and never enter playback or transcripts',()=>{
 const {assets,related}=fixture(),camera=assets[0];
 const [first,second,third]=camera.synced_audio;
 camera.synced_audio=[{...third,manual:true}];
 camera.audio_candidates=[{...first,alignment:{status:'inconclusive'}},second,{...third,alignment:{status:'offset'}}];
 const choices=possibleAudio(camera,assets,clipLocations(assets),related(camera));
 assert.deepEqual(choices.map(l=>l.target.id),['p:tx1']);
 assert.equal(correspondingTime(choices[0],2),14);
 assert.deepEqual(related(camera).map(l=>l.target.id),['p:tx3']);
 assert.equal(transcriptRows(camera,related(camera)).some(row=>row.sourceId==='p:tx1'),false);
 assert.equal(related(assets[1]).some(l=>l.target.id===camera.id),false);
 assert.equal(matchMessage({audio_match_reason:'checking_audio'}),'Checking mic recordings…');
 assert.equal(matchMessage({audio_match_reason:'possible_match',timecode_audio:{}}),'');
});
