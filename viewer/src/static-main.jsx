import {RecordingTime} from './RecordingTime.jsx';
import React,{useEffect,useMemo,useRef,useState} from 'react';
import {LibraryTitle} from './LibraryTitle.jsx';
import {createRoot} from 'react-dom/client';
import {GlobalNav} from './GlobalNav.jsx';
import {normalizeCatalog,buildDocuments,buildSearchDocuments,safeLocalUrl,stamp} from './data.js';
import {UntaggedBadge,UntaggedFilter} from './Untagged.jsx';
import {compareEntries,matchesBrowse,withTagGroups} from './browse.js';
import {watchWorker,workerErrorMessage} from './worker-lifecycle.js';
import './static-style.css';
import {SyncedFiles,TranscriptSources} from './synced-audio.jsx';
import {MicPlayer} from './synced-player.jsx';
import {relatedAudio,sourceRows,emptyTranscript,hasCleanAudio} from './synced-audio.js';

function playbackUrl(asset){
 if(!hasCleanAudio(asset)&&asset?.kind==='audio')return '';
 return safeLocalUrl(asset?.timecode_audio?.ltc_channels?.length?asset.preview_url:asset?.preview_url||asset?.media_url);
}

const label=p=>p?.name||`Person ${String(p?.id||'').replace(/^human_/,'').slice(0,8)}`;
const kindLabel=kind=>({speech:'Transcript',visual:'Visual note',image:'Image',operator:'Note',face:'Person',person:'Person',file:'File',tag:'Tags'}[kind]||'Match');
function Thumbnail({url,alt=''}){
 const [failed,setFailed]=useState(false),src=safeLocalUrl(url);
 useEffect(()=>setFailed(false),[url]);
 return src&&!failed?<img src={src} alt={alt} loading="lazy" onError={()=>setFailed(true)}/>:<span className="static-placeholder" aria-label="No image">—</span>;
}
function AudioSample({sample,asset}){
 const ref=useRef(null),[playing,setPlaying]=useState(false),[error,setError]=useState('');
 const start=Number(sample.start)||0,end=Math.min(Number(sample.end)||start+8,start+8);
 useEffect(()=>{const audio=ref.current;return()=>audio?.pause();},[]);
 return <div className="static-audio-sample"><button disabled={!asset} onClick={async()=>{const audio=ref.current;if(!audio)return;if(!audio.paused){audio.pause();setPlaying(false);return;}try{audio.currentTime=start;await audio.play();setPlaying(true);setError('');}catch{setError('Audio unavailable');}}}>{playing?'Stop':'Play audio'} · {stamp(start)}</button><span>{asset?.name}</span><audio ref={ref} preload="none" src={playbackUrl(asset)} onPause={()=>setPlaying(false)} onTimeUpdate={()=>{if(ref.current&&ref.current.currentTime>=end)ref.current.pause();}} onEnded={()=>setPlaying(false)} onError={()=>setError('Audio unavailable')}/>{error&&<span role="alert">{error}</span>}</div>;
}
function ReadOnlyPeople({people,selectedId,onSelect,assets,onOpen,sort}){
 const person=people.find(p=>p.id===selectedId),byContent=new Map(assets.map(a=>[a.content_id||a.id,a]));
 const sorted=[...people].map(p=>({...p,count:p.appearances?.length||0})).sort((a,b)=>compareEntries(sort)({...a,name:label(a)},{...b,name:label(b)}));
 return <section className="static-people"><h2>People ({people.length})</h2><div className="static-people-layout"><div className="static-people-grid">{sorted.map(p=><button className={'static-person-card '+(p.id===selectedId?'selected':'')} key={p.id} onClick={()=>onSelect(p.id)}><Thumbnail url={p.face_samples?.[0]?.crop_ref||p.face_samples?.[0]?.frame_ref} alt={label(p)}/><strong>{label(p)}</strong><small>({p.count})</small></button>)}</div><div className="static-person-detail">{person?<><h3>{label(person)}</h3>{person.notes&&<p className="static-prose">{person.notes}</p>}<div className="static-face-samples">{(person.face_samples||[]).map((sample,i)=><button key={sample.observation_id||i} title={`Open at ${stamp(sample.seconds)}`} onClick={()=>{const asset=byContent.get(sample.content_id);if(asset)onOpen(asset.id,sample.seconds);}}><Thumbnail url={sample.crop_ref||sample.frame_ref}/><small>{stamp(sample.seconds)}</small></button>)}</div>{(person.voice_samples||[]).map((sample,i)=><AudioSample key={sample.observation_id||i} sample={sample} asset={byContent.get(sample.content_id)}/>)}<h3>Appearances</h3>{(person.appearances||[]).map((appearance,i)=>{const asset=byContent.get(appearance.content_id);return <button className="static-appearance" disabled={!asset} key={appearance.content_id||i} onClick={()=>asset&&onOpen(asset.id,appearance.seconds)}>{asset?.relative_path||'Unavailable file'}<small>{[appearance.visible&&'Visible',appearance.heard&&'Heard',appearance.manual&&'Added manually'].filter(Boolean).join(' · ')}</small></button>;})}</>:<p>Select a person to view appearances and play audio samples.</p>}</div></div></section>;
}
function AssetDetail({asset,assets,documents,browse,jump,onSeek,onOpen}){
 const media=useRef(null),[tab,setTab]=useState('transcript'),[error,setError]=useState('');
 const [sourceId,setSourceId]=useState('');
 const links=useMemo(()=>relatedAudio(asset,assets,{resolve:id=>id}),[asset,assets]);
 const hasMics=asset?.kind==='video'&&links.length>0;
 const source=hasMics&&(sourceId===asset.id?asset:links.find(link=>link.target.id===sourceId)?.target);
 const mic=hasMics&&links.find(l=>l.target.id===sourceId);
 const rows=useMemo(()=>sourceRows(asset,links,source),[asset,links,source]);
 useEffect(()=>{setError('');setSourceId('');},[asset?.id]);
 useEffect(()=>{const element=media.current;return()=>element?.pause();},[asset?.id]);
 useEffect(()=>{if(media.current?.readyState>=1)media.current.currentTime=Math.min(jump?.seconds||0,asset?.duration||Infinity);},[jump,asset?.id]);
 if(!asset)return <p className="static-empty">Select a file.</p>;
 const notes=documents.filter(d=>d.assetId===asset.id&&d.kind==='operator'),tags=(browse.tags||[]).filter(t=>(t.contents||[]).includes(asset.content_id||asset.id));
 const url=playbackUrl(asset),Media=asset.kind==='audio'?'audio':'video';
 return <article className="static-detail"><h2>{asset.name}</h2><RecordingTime asset={asset}/><p className="static-path">{asset.relative_path}</p>{tags.length>0&&<div className="static-tags" aria-label="Tags">{tags.map(t=><span key={t.id}>{t.name}</span>)}</div>}
 {url?<Media key={asset.id} ref={media} src={url} controls preload="metadata" onLoadedMetadata={()=>{if(media.current)media.current.currentTime=Math.min(jump?.seconds||0,asset.duration||Infinity);}} onError={()=>setError('This media cannot be played in this browser.')}/>:<p>{!hasCleanAudio(asset)?'Timecode only. No microphone track.':'Media unavailable.'}</p>}{error&&<p role="alert">{error}</p>}
 {hasMics&&<TranscriptSources asset={asset} links={links} source={source?.id} onChange={id=>{setSourceId(id);setTab('transcript');}}/>}
 {url&&mic&&<MicPlayer key={asset.id+':'+mic.key} link={mic} mediaRef={media} standalone/>}
 <SyncedFiles links={links} asset={asset} mediaRef={media} onOpen={(target,time)=>{setTab('transcript');onOpen(target,time);}}/>
 <div className="static-stills">{asset.highlights.map(h=><button key={h.id} onClick={()=>onSeek(h.seconds)} title={`${stamp(h.seconds)} · ${h.note}`}><Thumbnail url={h.image_url}/><small>{stamp(h.seconds)}</small></button>)}</div>
 <div className="static-tabs" role="tablist" aria-label="File information">{['transcript','notes','stills'].map(name=><button key={name} role="tab" aria-selected={tab===name} onClick={()=>setTab(name)}>{name[0].toUpperCase()+name.slice(1)}{name==='notes'?` (${notes.length})`:''}</button>)}</div>
 {tab==='transcript'&&<>

 <div className="static-transcript">{rows.length?rows.map(sentence=><button key={sentence.id} onClick={()=>onSeek(sentence.start)}><time>{stamp(sentence.start)}</time><span>{sentence.source&&<strong>{sentence.source} · </strong>}{sentence.text}</span></button>):<p>{emptyTranscript(asset,source,hasMics)}</p>}</div></>}
 {tab==='notes'&&<div className="static-notes">{notes.length?notes.map(note=><article key={note.id}>{Number(note.seconds)>0&&<button onClick={()=>onSeek(note.seconds)}>{stamp(note.seconds)}</button>}<p className="static-prose">{note.text}</p></article>):<p>No notes.</p>}</div>}
 {tab==='stills'&&<div className="static-still-grid">{asset.highlights.map(h=><button key={h.id} onClick={()=>onSeek(h.seconds)}><Thumbnail url={h.image_url}/><small>{stamp(h.seconds)}</small><p>{h.note}</p></button>)}</div>}
 </article>;
}
function App(){
 const [bundle,setBundle]=useState(null),[error,setError]=useState(''),[selection,setSelection]=useState({type:'files',id:'',name:'Files'}),[sort,setSort]=useState('alpha'),[collapsed,setCollapsed]=useState(()=>window.innerWidth<700),[view,setView]=useState('files'),[person,setPerson]=useState('');
 const [selected,setSelected]=useState(''),[jump,setJump]=useState(null),[query,setQuery]=useState(''),[results,setResults]=useState([]),[busy,setBusy]=useState(false),[status,setStatus]=useState('Loading search…'),[warning,setWarning]=useState(''),[readyVersion,setReadyVersion]=useState(0),[kind,setKind]=useState('all');
 const workerRef=useRef(null),queryRef=useRef(0),searchRef=useRef(null);
 useEffect(()=>{const abort=new AbortController();async function load(){try{const names=['catalog','browse','people','readiness'];const values=await Promise.all(names.map(async name=>{const response=await fetch(`/data/${name}.json`,{signal:abort.signal});if(!response.ok)throw Error(`Could not load ${name} (${response.status})`);return response.json();}));if(!abort.signal.aborted){setBundle({catalog:normalizeCatalog(values[0]),browse:values[1],people:values[2].people||[],readiness:values[3]});setSelected(String(values[0].assets?.[0]?.id||''));}}catch(e){if(!abort.signal.aborted)setError(e.message);}}load();return()=>abort.abort();},[]);
 const catalog=bundle?.catalog,assets=catalog?.assets||[],browse=useMemo(()=>withTagGroups(bundle?.browse,assets),[bundle]),documents=useMemo(()=>catalog?buildDocuments(catalog):[],[catalog]);
 useEffect(()=>{if(!bundle)return;const worker=new Worker(new URL('./search.worker.js',import.meta.url),{type:'module'});workerRef.current=worker;const dispose=watchWorker(worker,workerRef,{message:({data:m})=>{if(m.type==='status'){setStatus(m.label||m.phase);if(m.phase==='ready'||m.phase==='lexical-only')setReadyVersion(v=>v+1);}if(m.type==='lexical-ready')setReadyVersion(v=>v+1);if(m.type==='warning')setWarning(m.message);if(m.type==='results'&&m.id===queryRef.current){setResults(m.results||[]);setBusy(!!m.partial);}},error:e=>{setWarning(workerErrorMessage(e));setBusy(false);}});worker.postMessage({type:'init',projectId:catalog.project.id||catalog.project.name,documents:buildSearchDocuments(catalog,documents),readiness:bundle.readiness,catalogRevision:catalog.catalog_revision,staticVectorsUrl:'/data/vectors.json'});return dispose;},[bundle,documents]);
 useEffect(()=>{const id=++queryRef.current;if(!query.trim()){workerRef.current?.postMessage({type:'cancel',id});setResults([]);setBusy(false);return;}setBusy(true);const timer=setTimeout(()=>workerRef.current?.postMessage({type:'query',id,query:query.trim(),mode:'all',filters:kind==='all'?{}:{kind}}),180);return()=>clearTimeout(timer);},[query,kind,readyVersion]);
 useEffect(()=>{const fn=e=>{if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();searchRef.current?.focus();}};window.addEventListener('keydown',fn);return()=>window.removeEventListener('keydown',fn);},[]);
 const [untaggedFolder,setUntaggedFolder]=useState(null);
 const untaggedOnly=selection===untaggedFolder||selection.type==='untagged';
 const sorted=assets.filter(a=>(kind==='all'||a.kind===kind)&&(selection.type==='asset'?a.id===selection.id:matchesBrowse(a,selection,browse,untaggedOnly))).sort((a,b)=>compareEntries(sort)({id:a.id,name:a.name,created_at:browse.asset_times?.[a.id]},{id:b.id,name:b.name,created_at:browse.asset_times?.[b.id]}));
 const active=assets.find(a=>a.id===selected&&(query.trim()||sorted.some(item=>item.id===a.id)))||sorted[0];
 function open(id,seconds=0){setSelected(id);setJump({seconds:Number(seconds)||0,nonce:Date.now()});setView('files');if(view==='people')setSelection({type:'files',id:'',name:'Files'});}
 function navigate(value){setQuery('');setKind('all');setSelection(value);if(value.type==='people'){setPerson(value.id);setView('people');}else{setView('files');if(value.type==='asset')open(value.id);else{const first=assets.find(a=>matchesBrowse(a,value,browse));if(first)open(first.id);}}}
 if(error)return <main className="static-loading"><h1>Media library</h1><p role="alert">{error}</p><button onClick={()=>window.location.reload()}>Retry</button></main>;
 if(!bundle)return <main className="static-loading" role="status">Loading library…</main>;
 return <><header><LibraryTitle catalog={catalog}/></header><div className="global-layout"><GlobalNav assets={assets} data={browse} selection={selection} onSelect={navigate} onFaces={()=>{setQuery('');setView('people');setPerson('');}} onChat={null} sort={sort} setSort={setSort} collapsed={collapsed} setCollapsed={setCollapsed}/><main><div className="static-search"><input ref={searchRef} type="search" aria-label="Search project" placeholder="Search files, transcripts, notes, images and people" value={query} onChange={e=>{setQuery(e.target.value);setView('files');setSelection({type:'files',id:'',name:'Files'});}}/><div className="static-search-status" role="status">{busy?'Searching…':status}</div>{warning&&<p role="alert">{warning}</p>}</div>
 {view==='people'&&!query.trim()?<ReadOnlyPeople people={bundle.people} selectedId={person} onSelect={setPerson} assets={assets} onOpen={open} sort={sort}/>:<><div className="static-filters" aria-label="Media type">{['all','video','audio'].map(v=><button key={v} aria-pressed={kind===v} onClick={()=>setKind(v)}>{v[0].toUpperCase()+v.slice(1)}</button>)}{selection.type==='files'&&!query.trim()&&<UntaggedFilter checked={untaggedOnly} onChange={checked=>setUntaggedFolder(checked?selection:null)}/>}</div><div className="static-workspace"><aside className="static-result-list"><h2>{query.trim()?'Results':selection.name||'Files'} ({query.trim()?results.length:sorted.length})</h2>{query.trim()?results.map(result=><button className="static-result" key={`${result.id}:${result.kind}`} onClick={()=>open(result.assetId,result.seconds)}>{result.image&&<Thumbnail url={result.image}/>}<small>{kindLabel(result.kind)} · {stamp(result.seconds)}</small><p>{result.text}</p><small>{result.path||result.title}</small></button>):sorted.map(asset=><button className={'static-result '+(active?.id===asset.id?'selected':'')} key={asset.id} onClick={()=>open(asset.id)}><Thumbnail url={asset.poster_url||asset.highlights[0]?.image_url}/><UntaggedBadge asset={asset} data={browse}/><strong>{asset.name}</strong><small>{asset.relative_path}</small><small>{stamp(asset.duration)}</small></button>)}{query.trim()&&!busy&&!results.length&&<p>No matches.</p>}</aside><AssetDetail assets={assets} onOpen={(target,time)=>{setKind('all');setSelection({type:'asset',id:target.id,name:target.name});open(target.id,time);}} asset={active} documents={documents} browse={browse} jump={jump} onSeek={seconds=>open(active.id,seconds)}/></div></>}
 </main></div></>;
}

createRoot(document.getElementById('root')).render(<App/>);
