import test from 'node:test';
import assert from 'node:assert/strict';
import {editorFor} from '../src/note-autosave.js';

function create(key,note) {
  const editor=editorFor(key,note);
  editor.reload=()=>{};
  editor.contentId='asset-id';
  return editor;
}

test('edit while creating saves a single note, followed by an update including optional bounds',async()=>{
  const editor=create('busy');
  const calls=[];
  let respond;
  editor.send=async (path,request)=>{
    calls.push({path,request});
    if(calls.length===1)return new Promise(resolve=>{respond=resolve;});
    return {saved:true};
  };
  editor.edit({text:'Fish'});
  const saving=editor.flush();
  const reopened=create('busy');
  assert.equal(editor,reopened);
  reopened.edit({text:'Fish in window',start:'0:02',end:'6.5'});
  respond({annotation_id:'created'});
  assert.equal(await saving,true);
  assert.equal(calls.length,2);
  assert.equal(calls[1].path,'/api/annotation/update');
  assert.equal(calls[1].request.baseline.text,'Fish');
  assert.equal(calls[1].request.annotation_id,'created');
  assert.equal(calls[1].request.end,6.5);
  assert.equal(calls[1].request.start,2);
  assert.equal(editor.snapshot().dirty,false);
});

test('lost response and new typing retries original create before posting newer text',async()=>{
  const editor=create('lost');
  const calls=[];
  editor.send=async (path,request)=>{
    calls.push(request);
    if(calls.length===1)throw Error('Connection interrupted');
    return {annotation_id:'saved'};
  };
  editor.edit({text:'a'});
  await editor.flush();
  editor.edit({text:'b'});
  await editor.flush();
  assert.equal(calls.length,3);
  assert.deepEqual(calls[0],calls[1]);
  assert.equal(calls[2].text,'b');
  assert.equal(calls[2].annotation_id,'saved');
});

test('incomplete time and remote conflict never overwrite an existing note',async()=>{
  const note={id:'existing',text:'a',metadata:{tags:['x']},start:0,end:1};
  const editor=create('conflict',note);
  let calls=0;
  editor.send=async()=>{
    calls++;
    throw Object.assign(Error('This note changed elsewhere.'),{retryable:false});
  };
  editor.edit({text:'b',end:''});
  assert.equal(await editor.flush(),false);
  assert.equal(calls,0);
  editor.edit({end:'2'});
  assert.equal(await editor.flush(),false);
  assert.equal(editor.snapshot().conflict,true);
  assert.equal(editor.snapshot().text,'b');
  assert.equal(await editor.flush(),false);
  assert.equal(calls,1);
  editor.accept({...note,text:'remote'});
  assert.equal(editor.snapshot().text,'remote');
});

test('a just-created editor hides its echo, ignores stale reads and keeps a conflict through navigation',async()=>{
  const {isComposing}=await import('../src/note-autosave.js');
  const editor=create('immediate');
  let resolve;
  editor.send=async()=>new Promise(done=>{resolve=done;});
  editor.edit({text:'fish'});
  const pending=editor.flush();
  const note={id:'fish',source:'operator',text:'fish',metadata:{tags:[]},start:null,end:null};
  assert.equal(isComposing(create('immediate').snapshot(),note),true);
  resolve({annotation_id:note.id});
  await pending;
  assert.equal(isComposing(editor.snapshot(),note),true);
  assert.equal(isComposing(editor.snapshot(),{...note,id:'different'}),false);
  editor.refresh({...note,text:'stale'});
  assert.equal(editor.snapshot().text,'fish');
  editor.refresh(note);
  editor.send=async()=>{throw Object.assign(Error('This note changed elsewhere.'),{retryable:false});};
  editor.edit({text:'fish and crab'});
  const ack=editor.flush();
  const back=create('immediate');
  assert.equal(await ack,false);
  assert.equal(await back.flush(),false);
  assert.equal(await back.overwrite(undefined),false);
  assert.equal(back.snapshot().conflict,true);
  assert.equal(back.snapshot().text,'fish and crab');
  back.accept({...note,text:'remote'});
  assert.equal(back.snapshot().text,'remote');
  back.accept();
  assert.equal(back.snapshot().id,undefined);
  assert.equal(isComposing(back.snapshot(),note),false);
});

test('copy waits for the right source clip alone',async()=>{
  const {flushClipNotes}=await import('../src/note-autosave.js');
  const a=create('shot:new'),b=create('shot2:new');
  a.send=async()=>({annotation_id:'a'});
  b.send=async()=>({annotation_id:'b'});
  a.edit({text:'Copy this'});
  b.edit({text:'Another note',start:'1'});
  assert.equal(await flushClipNotes('shot'),true);
  assert.equal(a.snapshot().dirty,false);
  assert.equal(b.snapshot().dirty,true);
  assert.equal(await flushClipNotes('shot2'),false);
  b.accept();
});

test('a timed draft waits for the probe and then saves the original range',async()=>{
  const editor=create('waiting');
  editor.send=async()=>{throw Object.assign(Error('Duration is still loading.'),{retryable:false});};
  editor.edit({text:'Penguins',start:'00:03',end:'00:06'});
  assert.equal(await editor.flush(),false);
  assert.equal(editor.snapshot().waitingForDuration,true);
  editor.send=async(path,value)=>{
    assert.deepEqual([value.start,value.end],[3,6]);
    return {annotation_id:'birds'};
  };
  assert.equal(await editor.flush(),true);
  assert.equal(editor.snapshot().waitingForDuration,false);
  assert.equal(editor.snapshot().id,'birds');
});

test('a fresh reload can include a newer edit even if the original echo never arrived',async()=>{
 const editor=create('external');
 editor.send=async()=>({annotation_id:'id'});
 editor.edit({text:'My edit'});
 await editor.flush();
 editor.refresh({id:'id',text:'Later edit',metadata:{tags:[]}},true);
 assert.equal(editor.snapshot().text,'Later edit');
});
