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

import {footageTotal} from '../src/clip-locations.js';
test('library footage counts verified copies once across volumes and includes known offline durations',()=>{
 const video={...first,kind:'video',duration:0};
 const annex={...video,primary_id:'annex',original_content_id:video.content_id,id:'annex::second',duration:7200,available:false};
 const extra={kind:'video',id:'extra',duration:3901,available:false};
 const speech={kind:'audio',id:'speech',duration:8000};
 assert.deepEqual(footageTotal([video,annex,extra,speech]),{count:2,seconds:11101,pending:0,withDuplicates:18301,files:3,checking:0,unavailable:0});
});
test('provisional clips remain distinct and incomplete lengths are clearly identified',()=>{
 const clip={...first,kind:'video',provisional:true,duration:NaN};
 assert.equal(footageTotal([clip]).pending,1);
 assert.deepEqual(footageTotal([clip,{...clip,id:'next',duration:29.9}]),{count:2,seconds:29.9,pending:1,withDuplicates:29.9,files:2,checking:2,unavailable:0});
 assert.equal(footageTotal([{kind:'audio',duration:3600}]).count,0);
});

test('absent LRF does not leave a duration perpetually pending',()=>{
 const unavailable={...first,kind:'video',duration:0,status:'library_only'};
 assert.equal(footageTotal([unavailable]).unavailable,1);
 const total=footageTotal([unavailable,{...unavailable,id:'next',duration:42}]);
 assert.equal(total.unavailable,0);
 assert.equal(total.seconds,42);
 assert.equal(total.withDuplicates,84);
});

test('cleanup decreases only the inclusive total until both totals agree',()=>{
 const a={...first,kind:'video',duration:193200.25};
 const b={...second,kind:'video',duration:4.75,content_id:'b'.repeat(64)};
 const copies=[{...b,id:'copy1'},{...b,id:'copy2'}];
 for(const remaining of [2,1,0]){
   const total=footageTotal([a,b,...copies.slice(0,remaining)]);
   assert.equal(total.seconds,193205);
   assert.equal(total.withDuplicates,193205+remaining*4.75);
   assert.equal(total.files-total.count,remaining);
 }
});
test('same filenames with different contents count separately in both totals',()=>{
 const a={...first,kind:'video',duration:50};
 const total=footageTotal([a,{...a,id:'other',content_id:'c'.repeat(64),duration:60}]);
 assert.equal(total.seconds,110);
 assert.equal(total.withDuplicates,110);
});
