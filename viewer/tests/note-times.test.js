import test from 'node:test';
import assert from 'node:assert/strict';
import {parseTime,playheadTime,folderClips} from '../src/note-times.js';

test('accept common clip-relative times and reject invalid components',()=>{
  assert.equal(parseTime('90.55'),90.55);
  assert.equal(parseTime('1:30'),90);
  assert.equal(parseTime('01:02:03.123'),3723.123);
  assert.equal(playheadTime(3723.123), '01:02:03.123');
  for(const time of ['','-1','01:60','1:1:90','1::2','1e5','1:00:00:00'])assert.throws(()=>parseTime(time));
});

test('copy only within current card folder and sort numeric camera names',()=>{
  const assets=['a/10.mp4','b/2.mp4','a/2.mp4','a/1.mp4'].map(relative_path=>({relative_path,name:relative_path.slice(2)}));
  assert.deepEqual(folderClips(assets,assets[0]).map(x=>x.name),['1.mp4','2.mp4','10.mp4']);
});
