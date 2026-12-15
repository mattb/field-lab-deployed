import {parseTime, playheadTime} from './note-times.js';

// An editor may remount while a request is still in flight. Reuse its writer
// so there is exactly one order for create, acknowledgement and subsequent edits.
const pending = new Map();
export function hasDraft(key) {
  if (pending.has(key)) return true;
  try { return !!localStorage.getItem(key); } catch { return false; }
}
export function recordingKeys(project,api,asset) {
  const ids=new Set([asset.content_id||asset.id,asset.id,...(asset.recording_ids||asset.retired_ids||[])]);
  return [...ids].map(id=>JSON.stringify(['field-lab-note',project,api,id]));
}
export async function flushClipNotes(draftKey) {
  const writers=[...pending].filter(([key])=>key.startsWith(draftKey+':'));
  return (await Promise.all(writers.map(([,editor])=>editor.flush()))).every(Boolean);
}

const baseline = n => n && ({text:n.text, metadata:n.metadata, start:n.start??null, end:n.end??null});
function initial(note) {
  return {id:note?.id, text:note?.text || '', tags:(note?.metadata?.tags || []).join(', '),
    start:note?.start == null ? '' : playheadTime(note.start),
    end:note?.end == null ? '' : playheadTime(note.end), baseline:baseline(note)};
}

// A reload can return an already committed create before its HTTP reply.
// Only hide the echo until the idempotent replay resolves the actual ID.
export function isComposing(draft,note) {
  if (draft.id) return draft.id===note.id;
  const request=draft.request;
  return !!request && note.source==='operator' && note.text===request.text &&
    note.start===request.start && note.end===request.end &&
    JSON.stringify(note.metadata)===JSON.stringify(request.metadata);
}

export function editorFor(key, note) {
  if (pending.has(key)) return pending.get(key);
  let stored;
  try { stored = JSON.parse(localStorage.getItem(key)); } catch {}
  let draft = initial(note);
  if (stored) {
    draft = {...draft, ...stored, dirty:true};
    // Pre-autosave drafts did not store bounds on existing notes.
    if (stored.timed === false) Object.assign(draft, initialTimes(note));
    if (note && stored.baseline && !('start' in stored.baseline)) {
      draft.baseline = {...baseline(note), ...stored.baseline};
    }
  }
  const listeners = new Set();
  let timer, running, attempts=0, awaitingEcho=false;
  function initialTimes(n) {
    const {start,end} = initial(n);
    return {start,end};
  }
  function publish(changes) {
    draft = {...draft,...changes};
    if (draft.dirty) pending.set(key,editor);
    else pending.delete(key);
    try {
      if (draft.dirty) localStorage.setItem(key,JSON.stringify(draft));
      else localStorage.removeItem(key);
      draft.storageError = false;
    } catch { draft.storageError = true; }
    for (const listener of listeners) listener();
  }
  function schedule(ms) {
    clearTimeout(timer);
    timer=setTimeout(()=>editor.flush(),ms);
  }
  function build() {
    const text=draft.text.trim();
    if (!text) throw Error('Enter note text to save your changes.');
    const timed=draft.start.trim() || draft.end.trim();
    if (timed && !(draft.start.trim() && draft.end.trim())) throw Error('Enter both From and To, or leave both blank.');
    const start=timed ? parseTime(draft.start) : null;
    const end=timed ? parseTime(draft.end) : null;
    if (end < start) throw Error('To must be at or after From.');
    const tags=draft.tags.split(',').map(t=>t.trim()).filter(Boolean);
    return {request_id:crypto.randomUUID(),text,start,end,metadata:{...draft.baseline?.metadata,tags},
      ...(draft.id ? {annotation_id:draft.id,baseline:draft.baseline} : {content_id:editor.contentId})};
  }
  async function drain() {
    while (draft.dirty) {
      let request;
      try {
        request = draft.request || build();
      } catch (error) {
        publish({error:error.message,status:''});
        return false;
      }
      publish({request,waitingForDuration:false,status:'Saving…',error:'',conflict:false});
      let result;
      try {
        result=await editor.send(request.annotation_id ? '/api/annotation/update' : '/api/annotation',request);
      } catch (error) {
        const retry = error.retryable !== false;
        const conflict = error.message.includes('changed elsewhere');
        if (error.message.startsWith('Duration is still loading')) {
          publish({waitingForDuration:true,status:'Will save when the duration is ready.',error:'',request:null});
          return false;
        }
        if (retry && attempts++ < 3) {
          publish({status:'Reconnecting…'});
          schedule(350 * 2 ** (attempts-1));
        } else {
          publish({status:'',error:error.message,conflict,request:retry ? request : null});
          if (conflict) editor.reload();
        }
        return false;
      }
      attempts=0;
      const id = request.annotation_id || result.annotation_id;
      const saved = baseline({...draft.baseline,...request});
      const dirty = !!draft.editedDuringSave;
      awaitingEcho=true;
      publish({id,baseline:saved,request:null,dirty,editedDuringSave:false,
        status:dirty?'Saving…':'Saved',error:''});
      editor.reload();
    }
    return true;
  }
  const editor = {
    subscribe(listener) { listeners.add(listener); return ()=>listeners.delete(listener); },
    snapshot:()=>draft,
    edit(change) {
      attempts=0;
      const next={...draft,...change};
      if (!draft.id && !draft.request && ![next.text,next.tags,next.start,next.end].some(s=>s.trim())) {
        publish({...initial(),waitingForDuration:false,dirty:false,error:'',status:''});
        return;
      }
      publish({...change,waitingForDuration:false,dirty:true,error:'',status:'',editedDuringSave:!!draft.request});
      schedule(800);
    },
    flush() {
      clearTimeout(timer);
      if (running) return running;
      if (!draft.dirty || draft.conflict) return Promise.resolve(!draft.dirty);
      running=drain().finally(()=>{running=null;});
      return running;
    },
    refresh(note, fresh=false) {
      if (draft.dirty || note.id!==draft.id) return;
      const unchanged=JSON.stringify(baseline(note))===JSON.stringify(draft.baseline);
      if (!unchanged && (fresh || !awaitingEcho)) editor.accept(note);
      if (unchanged) awaitingEcho=false;
    },
    accept(note) {
      awaitingEcho=false;
      publish({...initial(note),request:null,dirty:false,conflict:false,editedDuringSave:false,status:'',error:''});
    },
    overwrite(note) {
      if (!note || note.id!==draft.id) return Promise.resolve(false);
      publish({baseline:baseline(note),conflict:false,editedDuringSave:false});
      return editor.flush();
    }
  };
  return editor;
}
