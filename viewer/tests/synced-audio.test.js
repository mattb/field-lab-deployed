import {test} from 'node:test';
import assert from 'node:assert/strict';
import {normalizeCatalog} from '../src/data.js';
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
 assets[0].synced_audio=[{asset_id:'q:tx1',offset_seconds:1,start:1,end:3},{asset_id:'tx1',offset_seconds:null,start:0,end:3}];
 assert.deepEqual(related(assets[0]),[]);
 assert.equal(transcriptMessage({transcript_state:'no_speech'}),'No speech detected');
 assert.equal(transcriptMessage({status:'pending'}),'Waiting for transcription');
});
