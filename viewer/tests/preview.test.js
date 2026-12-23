import {test} from 'node:test';
import assert from 'node:assert/strict';
import {observePreview,previewDiagnostics} from '../src/preview.js';

function media(preview){
 return Object.assign(new EventTarget(),{dataset:{preview},readyState:0,paused:true,src:'/private/media.mp4'});
}

test('replacing a loading LRF cancels its timer and ignores late events',async()=>{
 const old=media('lrf'),next=media('native'),changes=[];
 const close=observePreview('osmo',old,v=>changes.push(v),1);
 assert.equal(previewDiagnostics().pending,true);
 close();
 const done=observePreview('video',next,v=>changes.push(v));
 old.dispatchEvent(new Event('error'));
 next.preload='metadata';
 next.dispatchEvent(new Event('loadedmetadata'));
 await new Promise(resolve=>setTimeout(resolve,10));
 assert.deepEqual(changes,[]);
 const result=previewDiagnostics();
 assert.equal(result.selected,'video');
 assert.equal(result.player,'native');
 assert.equal(result.state,'ready');
 assert.equal(result.pending,false);
 assert(!JSON.stringify(result).includes('private'));
 done();
 assert.equal(previewDiagnostics().state,'idle');
});

test('stalls allow retry and automatically clear when playback recovers',async()=>{
 const current=media('clean'),changes=[];
 const done=observePreview('video',current,v=>changes.push(v),1);
 await new Promise(resolve=>setTimeout(resolve,10));
 assert.equal(previewDiagnostics().state,'stalled');
 current.dispatchEvent(new Event('playing'));
 assert.deepEqual(changes,[true,false]);
 current.dispatchEvent(new Event('previewerror'));
 assert.equal(previewDiagnostics().state,'failed');
 done();
});
