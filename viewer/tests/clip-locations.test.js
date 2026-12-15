import test from 'node:test';
import assert from 'node:assert/strict';
import {clipLocations,clipMatches} from '../src/clip-locations.js';

const first={id:'original',content_id:'a'.repeat(64),relative_path:'Card-10/movie.mp4',copy_rank:0};
const second={...first,id:'second',relative_path:'Card-2/movie.mp4',copy_rank:1};
test('ingest order wins over filenames, both paths are accessible',()=>{
 const index=clipLocations([second,first]);
 assert.deepEqual(index.clips,[first]);
 assert.equal(index.resolve(second.id),first.id);
 assert.deepEqual(index.locations.get(second.id),[first,second]);
 assert.deepEqual(clipLocations([first]).clips,[first]);
});
test('preserves provisional clips, other primaries and unrelated namesakes',()=>{
 const other={...second,primary_id:'annex',original_content_id:first.content_id,id:'annex:second'};
 const assets=[first,other,{...second,provisional:true},{...first,id:'different',content_id:'f'.repeat(64)}];
 assert.deepEqual(clipLocations(assets).clips,assets);
});
test('prefer playable footage and preserve distinct speech hits',()=>{
 const index=clipLocations([{...first,available:false},second]);
 const hit={kind:'speech',assetId:first.id,seconds:1,text:'station',stream:0};
 const results=clipMatches([hit,{...hit,assetId:second.id},{...hit,stream:1},{...hit,seconds:2}],index);
 assert.deepEqual(results.map(r=>[r.assetId,r.seconds,r.stream]),[['second',1,0],['second',1,1],['second',2,0]]);
});
