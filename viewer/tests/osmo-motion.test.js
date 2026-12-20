import test from 'node:test';
import assert from 'node:assert/strict';
import {motion} from '../src/osmo-motion.js';

test('Dual lens stabilization respects opposite vertical motions and rejects blank frames',()=>{
  const a=new Uint8Array(192*96),b=new Uint8Array(a.length);
  assert.deepEqual(motion(a,b),[0,0]);
  let seed=99;
  for(let i=0;i<a.length;i++){
    seed=(Math.imul(seed,1664525)+1013904223)>>>0;
    a[i]=seed>>>24;
    b[i+2+(i%192<96?-192:192)]=a[i];
  }
  const scale=Math.PI*194/180/96;
  assert.deepEqual(motion(a,b),[scale*2,scale]);
});
