import {useTagReview,TagChecklist,ReviewBar,ReviewStatus,ReviewShortcuts} from './TagReview.jsx';
import {RecordingTime} from './RecordingTime.jsx';
import React, {useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react';
import {DiagnosticsLink} from './DiagnosticsLink.jsx';
import {observePreview} from './preview.js';
import {LibraryTitle} from './LibraryTitle.jsx';
import {createRoot} from 'react-dom/client';
import {normalizeCatalog,buildSearchDocuments,stamp,folderOf,safeLocalUrl} from './data.js';
import './style.css';
import {SyncEditor} from './synced-editor.jsx';
import {CleanVideo,useStereoPreview} from './CleanVideo.jsx';
import {SyncedFiles,TranscriptSources} from './synced-audio.jsx';
import {MicPlayer} from './synced-player.jsx';
import {relatedAudio,possibleAudio,sourceRows,emptyTranscript,hasCleanAudio} from './synced-audio.js';
import {OsmoPlayer} from './OsmoPlayer.jsx';
import {clipLocations,clipMatches} from './clip-locations.js';
import {DuplicateReview} from './DuplicateReview.jsx';
import {IngestProgress,fetchRevision,fetchLocalCatalog} from './LibraryProgress.jsx';
import {ChatPanel} from './ChatPanel.jsx';
import {showAssignment} from './people-reads.js';
import {PeopleReview} from './PeopleReview.jsx';
import {MetadataPanel} from './MetadataPanel.jsx';
import {AssetTags} from './AssetTags.jsx';
import {PremiereBridge} from './PremiereBridge.jsx';
import {PremiereActions} from './PremiereActions.jsx';
import {BackupSets} from './BackupSets.jsx';
import {GlobalNav} from './GlobalNav.jsx';
import {UntaggedBadge,UntaggedFilter} from './Untagged.jsx';
import {matchesBrowse,compareEntries,withTagGroups,isUntagged} from './browse.js';
import {apiPath,assetScope,assetForApi,assetOnVolume,navAsset,scopedCatalog,scopedChatResult,scopedSelects,volumeLabel} from './multivolume.js';
import {timedSelects} from './premiere-actions.js';
import {watchWorker,workerErrorMessage} from './worker-lifecycle.js';

function Icon({name,size=18,...props}){const paths={search:<><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/></>,play:<path d="m9 5 10 7-10 7Z"/>,folder:<path d="M3 7V5h6l2 2h10v13H3Z"/>,film:<><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M7 3v18M17 3v18M3 8h4M3 16h4M17 8h4M17 16h4"/></>,sound:<><path d="M4 9v6h4l5 4V5L8 9Z"/><path d="M17 8a6 6 0 0 1 0 8M20 5a10 10 0 0 1 0 14"/></>,close:<path d="m6 6 12 12M6 18 18 6"/>,arrow:<path d="M5 12h14m-6-6 6 6-6 6"/>,refresh:<><path d="M20 7a9 9 0 1 0 1 8M20 3v5h-5"/></>,spark:<path d="m12 3 2.6 6.4L21 12l-6.4 2.6L12 21l-2.6-6.4L3 12l6.4-2.6Z"/>,check:<path d="m5 12 4 4L19 6"/>,chevron:<path d="m9 6 6 6-6 6"/>};return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>{paths[name]||paths.film}</svg>;}
function HighlightText({text,query}){const terms=(query||'').trim().split(/\s+/).filter(x=>x.length>1).map(x=>x.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'));if(!terms.length)return text;const re=new RegExp(`(${terms.join('|')})`,'ig');return String(text).split(re).map((p,i)=>i%2?<mark key={i}>{p}</mark>:p);}
function Placeholder({audio=false}){return <div className={`placeholder ${audio?'audio-placeholder':''}`}><Icon name={audio?'sound':'film'} size={32}/>{audio&&<div className="waveform">{[14,28,40,22,50,34,20,44,56,24,38,18,48,30,16,40,28,54,24,42,18,32].map((h,i)=><i key={i} style={{height:h}}/>)}</div>}</div>;}
const emptyProfiles=[];
function Thumbnail({url,audio=false,alt='',className=''}){const [failed,setFailed]=useState(false);useEffect(()=>setFailed(false),[url]);const src=safeLocalUrl(url);return <div className={`thumbnail ${className}`}>{src&&!failed?<img src={src} alt={alt} loading="lazy" onError={()=>setFailed(true)}/>:<Placeholder audio={audio}/>}</div>;}
function App(){
 const [catalog,setCatalog]=useState(null),[readiness,setReadiness]=useState({}),[loadError,setLoadError]=useState(''),[loading,setLoading]=useState(true),[revision,setRevision]=useState(0),[workerRevision,setWorkerRevision]=useState(0);
 const [rawBrowse,setBrowse]=useState(null),[selection,setSelection]=useState({type:'files',id:'',name:'Files'}),[sort,setSort]=useState('alpha'),[navCollapsed,setNavCollapsed]=useState(()=>window.innerWidth<700);
 const [ingestStatus,setIngestStatus]=useState(null),[shoot,setShoot]=useState(null),[volumeId,setVolumeId]=useState('');
 const [searchMode,setSearchMode]=useState('all'),[capabilities,setCapabilities]=useState({});
 const [query,setQuery]=useState(''),[kind,setKind]=useState('all'),[folder,setFolder]=useState(''),[selectedId,setSelectedId]=useState(''),[tab,setTab]=useState('transcript');
 const [rawResults,setResults]=useState([]),[searchState,setSearchState]=useState({stage:'text',busy:false}),[indexState,setIndexState]=useState({phase:'starting',label:'Loading…'}),[warning,setWarning]=useState('');
 const [playhead,setPlayhead]=useState(0),[jump,setJump]=useState(null),[mediaError,setMediaError]=useState(''),[readyRevision,setReadyRevision]=useState(0);
 const [retry,setRetry]=useState(0),[delayed,setDelayed]=useState(false);
 // Keep the editor, Untagged filter and count together while a write
 // finishes. Only a browse request started after acknowledgement may retire it.
 const [tagEdits,setTagEdits]=useState(new Map());
 const tagGeneration=useRef(0);
 const personGeneration=useRef(0);
 function showPersonEdit(edit,primary){
  personGeneration.current++;
  setBrowse(old=>showAssignment(old,edit,primary));
 }
 function showTagEdit(asset,tagged,finished=false,tags){
  const id=asset.content_id||asset.id;
  const generation=finished?++tagGeneration.current:Infinity;
  setTagEdits(old=>{
   const next=new Map(old);
   if(tagged===null)next.delete(id);
   else next.set(id,{tagged,generation,tags:tags??old.get(id)?.tags});
   return next;
  });
  if(finished)setRevision(x=>x+1);
 }
 const revisions=useRef(new Map());
 const [visibleCount,setVisibleCount]=useState(100);
 useEffect(()=>setVisibleCount(100),[selection.type,selection.id,selection.only,!!selection.review,kind,volumeId,sort]);
 const workerRef=useRef(null),queryId=useRef(0),searchRef=useRef(null),mediaRef=useRef(null),activeTranscriptRef=useRef(null);
 useEffect(()=>{
  const abort=new AbortController();let timer;
  async function poll(){
   try{
    const signal=AbortSignal.any([abort.signal,AbortSignal.timeout(30000)]);
    const shootResponse=await fetch('/api/shoot',{signal,cache:'no-store'});
    if(!shootResponse.ok&&shootResponse.status!==404)throw Error('Shoot library unavailable');
    const shootInfo=shootResponse.ok?await shootResponse.json():null;
    const raw=shootInfo ? await fetchRevision('/api/shoot/catalog',revisions.current,abort.signal)
      : await fetchLocalCatalog(revisions.current,abort.signal,live=>{
        setCatalog(normalizeCatalog(live));setLoadError('');setLoading(false);
      });
    if(abort.signal.aborted)return;
    if(raw)setCatalog(normalizeCatalog(raw));
    setShoot(old=>JSON.stringify(old)===JSON.stringify(shootInfo)?old:shootInfo);
    setLoadError('');setLoading(false);
   }catch(error){if(!abort.signal.aborted){if(!revisions.current.get('/api/catalog')&&!revisions.current.get('/api/shoot/catalog')){setLoadError('Connection delayed. Retrying automatically.');setLoading(false);}else setIngestStatus({phase:'error',last_error:error.message});}}
   finally{if(!abort.signal.aborted)timer=setTimeout(poll,3000);}
  }
  poll();return()=>{abort.abort();clearTimeout(timer);};
 },[revision]);
 // Slow model readiness or a stalled progress endpoint must never delay a
 // catalog publication, navigation or edits. Poll each independently.
 useEffect(()=>{
  const abort=new AbortController();
  const timers=new Map();
  async function poll(url,apply,interval){
   try{
    const signal=AbortSignal.any([abort.signal,AbortSignal.timeout(8000)]);
    const response=await fetch(url,{signal,cache:'no-store'});
    const value=response.ok?await response.json():null;
    if(!abort.signal.aborted)apply(value);
   }catch{if(!abort.signal.aborted)apply(null);}
   finally{if(!abort.signal.aborted)timers.set(url,setTimeout(()=>poll(url,apply,interval),interval));}
  }
  poll('/api/status',setIngestStatus,3000);
  poll('/api/readiness',value=>setReadiness(old=>JSON.stringify(old)===JSON.stringify(value||{})?old:value||{}),15000);
  return()=>{abort.abort();timers.forEach(id=>clearTimeout(id));};
 },[]);
 useEffect(()=>{
  const abort=new AbortController();
  let timer;
  async function poll(){
   try{
    const generation=tagGeneration.current,peopleAtStart=personGeneration.current;
    const data=await fetchRevision(shoot?'/api/shoot/browse':'/api/browse',revisions.current,abort.signal);
    if(data&&!abort.signal.aborted){
     if(peopleAtStart!==personGeneration.current){
      // The response predates an acknowledged assignment. Request fresh
      // navigation data on the next poll without losing the new name.
      revisions.current.delete(shoot?'/api/shoot/browse':'/api/browse');
      return;
     }
     setBrowse(data);
     setTagEdits(old=>old.size?new Map([...old].filter(([,edit])=>edit.generation>generation)):old);
    }
   }catch(error){if(!abort.signal.aborted)setWarning(error.message);}
   finally{if(!abort.signal.aborted)timer=setTimeout(poll,3000);}
  }
  if(catalog)poll();
  return()=>{abort.abort();clearTimeout(timer);};
 },[!!catalog,!!shoot,revision]);
 useEffect(()=>{if(!catalog)return;setSelectedId(old=>old==='none'?'none':catalog.assets.some(a=>a.id===old)?old:catalog.assets[0]?.id||'');},[catalog]);
 // Keep search running through bursts of new clip publications. The latest
 // catalog is applied at the trailing edge even if arrivals never stop.
 const [searchCatalog,setSearchCatalog]=useState(null), lastSearchBuild=useRef(0);
 useEffect(()=>{
  if(!catalog)return;
  const refresh=()=>{lastSearchBuild.current=Date.now();setSearchCatalog(catalog);};
  const wait=lastSearchBuild.current+15000-Date.now();
  if(wait<=0||!searchCatalog||catalog.project.id!==searchCatalog.project.id){refresh();return;}
  const timer=setTimeout(refresh,wait);
  return()=>clearTimeout(timer);
 },[catalog]);
 useEffect(()=>{const catalog=searchCatalog;if(!catalog)return;const worker=new Worker(new URL('./search.worker.js',import.meta.url),{type:'module'});workerRef.current=worker;setWarning('');setIndexState({phase:'starting',label:'Preparing search…'});const dispose=watchWorker(worker,workerRef,{message:({data:m})=>{if(m.type==='status'){setIndexState(m);if(m.phase==='ready')setReadyRevision(x=>x+1);}if(m.type==='warning')setWarning(m.message);if(m.type==='capabilities')setCapabilities(m);if(m.type==='lexical-ready'){setIndexState(s=>({...s,lexicalReady:true}));setReadyRevision(x=>x+1);}if(m.type==='results'&&m.id===queryId.current){setResults(m.results);setSearchState({stage:m.stage,busy:false,elapsed:m.elapsed,partial:m.partial});}},error:e=>{setWarning(workerErrorMessage(e));setIndexState({phase:'error',label:'Search unavailable · browsing is ready'});}});worker.postMessage({type:'init',documents:buildSearchDocuments(catalog),projectId:catalog.project.id||catalog.project.uuid||catalog.project.name,readiness,catalogRevision:catalog.catalog_revision,vectorsUrl:shoot?'/api/shoot/vectors':undefined});return dispose;},[searchCatalog,readiness,workerRevision,!!shoot]);
 useLayoutEffect(()=>{const id=++queryId.current;setResults([]);if(['chat','people'].includes(searchMode)||!query.trim()){setResults([]);setSearchState({stage:'text',busy:false});workerRef.current?.postMessage({type:'cancel',id});return;}setSearchState(s=>({...s,busy:true}));const t=setTimeout(()=>workerRef.current?.postMessage({type:'query',id,query:query.trim(),mode:searchMode,filters:{kind,folder:searchMode==='all'?'':folder}}),170);return()=>clearTimeout(t);},[query,kind,folder,searchMode,readyRevision]);
 useEffect(()=>{const fn=e=>{if((e.metaKey||e.ctrlKey)&&e.key==='k'){e.preventDefault();searchRef.current?.focus();}if(e.key==='Escape'&&document.activeElement===searchRef.current)setQuery('');};window.addEventListener('keydown',fn);return()=>window.removeEventListener('keydown',fn);},[]);
 const locations=useMemo(()=>clipLocations(catalog?.assets||[]),[catalog]);
 const assets=locations.clips;
 const results=useMemo(()=>clipMatches(rawResults,locations),[rawResults,locations]);
 const selected=catalog?.assets.find(a=>a.id===locations.resolve(selectedId));
 const copies=locations.locations.get(selectedId);
 const checklist=selection.review==="table"&&searchMode==="all"&&!query.trim();
 const selectedType=checklist||!selected||loadError||['people','duplicates'].includes(searchMode)?'none':
  selected.available===false?'offline':selected.projection==='dji-dual-fisheye'?'osmo':selected.kind==='audio'?'audio':'video';
 const clean=!!selected?.timecode_audio?.ltc_channels?.length;
 const previewSrc=safeLocalUrl(clean||selectedType==='osmo'?selected?.media_url:selected?.preview_url||selected?.media_url);
 const poster=safeLocalUrl(selected?.poster_url||selected?.highlights?.[0]?.image_url);
 const route=useStereoPreview(selectedType==='video'?selected?.timecode_audio:null,previewSrc);
 const playerKey=JSON.stringify([catalog?.project.id,selected?.id,selectedType,clean,previewSrc,retry,route.channel]);
 const playable=selectedType!=='audio'||hasCleanAudio(selected);
 useLayoutEffect(()=>{
  setMediaError('');
  setDelayed(false);
  return observePreview(selectedType,mediaRef.current,setDelayed);
 },[playerKey,playable]);
 function retryPreview(){
  setJump({time:mediaRef.current?.currentTime||playhead,nonce:Date.now()});
  setRetry(n=>n+1);
 }
 const folders=useMemo(()=>[...new Set(assets.map(a=>folderOf(a.relative_path)).filter(Boolean))].sort(),[catalog]);
 const profiles=shoot?.profiles||emptyProfiles,volume=profiles.find(p=>p.id===volumeId),selectedScope=selected?assetScope(selected):null;
 const navAssets=useMemo(()=>assets.filter(a=>assetOnVolume(a,volumeId)).map(navAsset),[catalog,volumeId]);
 const browse=useMemo(()=>withTagGroups(rawBrowse,navAssets,volumeId,tagEdits),[rawBrowse,navAssets,volumeId,tagEdits]);
 const tagRows=selection.type==='tag-groups'?browse.tag_groups:selection.type==='tags'?browse.tags:null;
 const selectionName=tagRows?.find(row=>row.id===selection.id)?.name||selection.name;
 const [untaggedFolder,setUntaggedFolder]=useState(null);
 const untaggedOnly=selection===untaggedFolder||selection.type==='untagged';
 const selectedApi=selected?assetForApi(selected):null;
 const matchSelects=useMemo(()=>scopedSelects(timedSelects(results,assets),assets),[results,catalog]);
 const browseCatalog=useMemo(()=>({...catalog,assets}),[catalog,assets]);
 const duplicateCatalog=useMemo(()=>catalog&&volumeId?scopedCatalog(catalog,volumeId):catalog,[catalog,volumeId]);
 const profileCatalog=useMemo(()=>volumeId?scopedCatalog(browseCatalog,volumeId):browseCatalog,[browseCatalog,volumeId]);
 const reviewingDuplicates=searchMode==='duplicates';
 const bridgeAsset=reviewingDuplicates?null:selected;
 const bridgeScope=(bridgeAsset&&selectedScope?.apiBase)||(volumeId?'/primaries/'+volumeId:'');
 const showBridge=catalog?.assets?.length>0&&(!shoot||
  (bridgeAsset||volume)?.available!==false&&!!bridgeScope);
 const scopedFiles=useMemo(()=>assets.filter(a=>assetOnVolume(a,volumeId)&&(kind==='all'||a.kind===kind)&&(selection.type==='asset'?a.id===locations.resolve(selection.id):matchesBrowse(selection.type==='files'?navAsset(a):a,selection,browse,untaggedOnly))).sort((a,b)=>compareEntries(sort)({id:a.id,name:a.name,created_at:browse.asset_times?.[a.id],count:0},{id:b.id,name:b.name,created_at:browse.asset_times?.[b.id],count:0})),[catalog,volumeId,selection,browse,kind,sort,untaggedOnly]);
 const review=useTagReview({projectId:catalog?.project.id,data:browse,assets:navAssets,scope:scopedFiles,volumeId,
  selection,setSelection,kind,onSaved:(asset,tags)=>showTagEdit(asset,!!tags.length,true,tags)});
 const reviewing=!!selection.review&&searchMode==='all'&&!query.trim();
 const filtered=reviewing?review.rows:scopedFiles;
 const holdOpen=untaggedOnly||(reviewing&&!checklist);
 function openChecklist(folder){
  setQuery('');setSearchMode('all');setFolder(folder.id);
  setSelection({type:'files',id:folder.id,name:folder.name,review:'table'});
 }
 function previewClip(id){
  if(checklist)setSelection({...selection,review:'preview'});
  selectAsset(id);
 }
 const checklistPosition=useRef(0);
 useLayoutEffect(()=>{checklistPosition.current=0;},[selection.type,selection.id,selection.only,!!selection.review,kind,volumeId,sort]);
 useLayoutEffect(()=>{
  if(!reviewing||checklist||!selected)return;
  const strip=document.querySelector('.library-scroll');
  const card=strip?.querySelector('.asset-card.selected');
  if(card)strip.scrollTop+=card.getBoundingClientRect().top-strip.getBoundingClientRect().top;
 },[selected?.id,reviewing,checklist]);
 const navData=useMemo(()=>review.groups.length?{...browse,missingCount:review.count}:browse,[browse,review.groups,review.count]);
 // Let an editor finish adding tags to the open clip after it leaves Untagged.
 // A new filter or folder still selects the first matching clip.
 const lastMatch=useRef(null);
 useEffect(()=>{
  if(query.trim()||searchMode!=='all'){lastMatch.current=null;return;}
  const last=lastMatch.current;
  if(selected&&filtered.some(a=>a.id===selected.id)){
   lastMatch.current=holdOpen?{id:selected.id,selection,kind,volumeId}:null;
   return;
  }
  if(holdOpen&&selected&&last?.id===selected.id&&last.selection===selection&&last.kind===kind&&
    last.volumeId===volumeId&&(reviewing||!isUntagged(selected,browse)))return;
  lastMatch.current=null;
  setSelectedId(filtered[0]?.id||'none');setJump(null);
 },[filtered,selected,selection,kind,volumeId,query,searchMode,holdOpen,reviewing,browse]);
 const byId=useMemo(()=>new Map(assets.map(a=>[a.id,a])),[catalog]);
 const totalDuration=assets.reduce((n,a)=>n+a.duration,0),totalHighlights=assets.reduce((n,a)=>n+a.highlights.length,0);
 const searching=!['chat','people'].includes(searchMode)&&!!query.trim();
 function navigate(value){if(value.type==="missing")return openChecklist({id:"",name:"Files"});setQuery('');setSearchMode('all');setSelection(value);setFolder(value.type==='files'?value.id:'');if(value.type==='asset')selectAsset(value.id);}
 function selectAsset(id,time=0){setSelectedId(locations.resolve(id));setJump({time,nonce:Date.now()});setPlayhead(time);}
 useEffect(()=>{setPlayhead(jump?.time||0);},[selectedId]);
 useEffect(()=>{if(jump&&mediaRef.current?.readyState>=1)mediaRef.current.currentTime=jump.time;},[jump,selectedId]);
 function mediaReady(){if(jump&&mediaRef.current)mediaRef.current.currentTime=jump.time;}
 function seek(time){selectAsset(selectedId,time);}
 const multiStream=useMemo(()=>selected&&new Set(selected.transcript.map(s=>s.stream).filter(s=>s!=null)).size>1,[selected]);
 const synced=useMemo(()=>relatedAudio(selected,catalog?.assets||[],locations),[selected,catalog,locations]);
 const suggestions=useMemo(()=>possibleAudio(selected,catalog?.assets||[],locations,synced),[selected,catalog,locations,synced]);
 const hasMics=selected?.kind==='video'&&synced.length>0;
 const [sourceId,setSourceId]=useState('');
 useEffect(()=>setSourceId(''),[selectedId]);
 const source=hasMics&&(sourceId===selected.id?selected:synced.find(link=>link.target.id===sourceId)?.target);
 const transcript=useMemo(()=>sourceRows(selected,synced,source),[selected,synced,source]);
 const mic=hasMics&&synced.find(l=>l.target.id===sourceId);
 function saveSync(update){
  setSourceId('');
  setCatalog(old=>({...old,assets:old.assets.map(a=>a.id===selected.id?{...a,
   audio_candidates:update.audio_candidates||[],audio_match_reason:update.audio_match_reason,
   synced_audio:update.synced_audio||[],combined_transcript:update.combined_transcript,
   synced_transcript:update.synced_transcript}:a)}));
  revisions.current.clear();setRevision(r=>r+1);
 }
 const activeSentence=transcript.findLastIndex((s,i)=>playhead>=s.start&&playhead<(s.end>s.start?s.end:(transcript[i+1]?.start||s.start+5)));
 function openAppearance(id,time){
  const target=locations.resolve(id);
  // Preserve the current folder for an in-place seek. A different folder's
  // appearance must be in view before the list selects its first match.
  if(searchMode==='people'||(!searching&&selected?.id!==target&&!filtered.some(a=>a.id===target))){
   setKind('all');
   navigate({type:'asset',id:target,name:byId.get(target)?.name||'File'});
  }
  selectAsset(target,time);
 }
 function openSynced(target,time){
  setKind('all');setTab('transcript');if(volumeId&&target.primary_id)setVolumeId(target.primary_id);
  if(!query.trim()&&searchMode==='all'){
   setSelection({type:'asset',id:target.id,name:target.name});setFolder('');
  }
  selectAsset(target.id,time);
 }
 function openReview(mode){
  const connected=profiles.filter(p=>p.available===true);
  if(!volumeId&&connected.length===1)setVolumeId(connected[0].id);
  setQuery('');setSearchMode(mode);
  if(mode==='people')setSelection({type:'people',id:'',name:'People'});
 }
 const navigation=useMemo(()=><GlobalNav assets={navAssets} profiles={profiles} data={navData}
  apiBase={volumeId?'/primaries/'+volumeId:''} volumeId={volumeId}
  onTagsChanged={(!shoot||volume?.available===true)?()=>setRevision(x=>x+1):undefined}
   selection={reviewingDuplicates?{type:'duplicates',id:''}:selection} onSelect={navigate} onFaces={()=>openReview('people')} onDuplicates={()=>openReview('duplicates')} onChat={()=>{setQuery('');setSearchMode('chat');}} sort={sort} setSort={setSort} collapsed={navCollapsed} setCollapsed={setNavCollapsed}/>,[navAssets,profiles,navData,selection,reviewingDuplicates,sort,navCollapsed,volumeId,!!shoot]);
 const statusReady=indexState.phase==='ready',statusLoading=['loading','indexing','starting'].includes(indexState.phase);
 const resultLabel={all:'Matches',text:'Text',hybrid:'Text',reranked:'Text',images:'Images', 'images-pending':'Loading images', 'images-unavailable':'Image search unavailable'}[searchState.stage]||'Text matches';
 return <div className="app-shell">
  <header className="topbar"><LibraryTitle catalog={catalog}/><div className="topbar-actions">{showBridge&&<PremiereBridge key={catalog.project.id+bridgeScope} apiBase={bridgeScope}/>}<DiagnosticsLink shoot={shoot} volumeId={volumeId} folder={selection.type==='files'?selection.id:''}/><button className="icon-button refresh" onClick={()=>setRevision(x=>x+1)} title="Refresh" aria-label="Refresh library"><Icon name="refresh"/></button></div></header>
  <div className="global-layout">{navigation}<main>
   <IngestProgress status={ingestStatus} assets={catalog?.assets||[]}/>
   {shoot&&<div className="volume-bar"><label>Browse volume<select aria-label="Browse volume" value={volumeId} onChange={e=>{setVolumeId(e.target.value);setSelection({type:'files',id:'',name:'Files'});setQuery('');setSearchMode('all');}}><option value="">All volumes</option>{profiles.map(profile=><option key={profile.id} value={profile.id}>{volumeLabel(profile)}</option>)}</select></label><span>Ingest: {profiles.find(p=>p.id===shoot.active_primary)?.label||'Not selected'}</span>{shoot.pending_cutover&&<span role="status">Primary cutover pending</span>}{volume&&<BackupSets key={volume.id} shoot={shoot} primary={volume}/>}{profiles.filter(p=>p.metadata_error&&(!volumeId||p.id===volumeId)).map(p=><span role="alert" key={p.id}>{p.label}: showing the last saved Library. Check the drive connection and export diagnostics if this continues.</span>)}</div>}
   <section className="search-section">
    <div className="search-box"><Icon name="search" size={23}/><input ref={searchRef} value={query} onChange={e=>{setQuery(e.target.value);setSearchMode('all');setFolder('');setSelection({type:'files',id:'',name:'Files'});}} placeholder="Search all files, transcripts, notes, images and people" aria-label="Search project" autoComplete="off" spellCheck="false"/>{query?<button className="icon-button" onClick={()=>setQuery('')} aria-label="Clear search"><Icon name="close" size={14}/></button>:<kbd>⌘ K</kbd>}</div>
    {!statusReady&&query.trim()&&<div className="search-foot"><div className="search-status" role="status"><span className={`status-dot ${statusReady?'ready':statusLoading?'loading':''}`}/><span>{indexState.phase==='ready'?'Search ready':indexState.label}{indexState.phase==='indexing'&&` ${indexState.done}/${indexState.total}`}</span></div></div>}
    {warning&&<div className="notice"><span>{warning}</span>{indexState.phase==='error'&&<button className="text-button" onClick={()=>setWorkerRevision(x=>x+1)}>Retry search</button>}<button className="icon-button" onClick={()=>setWarning('')} aria-label="Dismiss notice"><Icon name="close" size={14}/></button></div>}
    {indexState.reason&&query.trim()&&<details className="technical-detail"><summary>Search setup details</summary><p>{indexState.reason==='missing-models'?'Semantic model assets are not ready. Keyword search and browsing remain available. Prepare the offline search models, then refresh the library.':indexState.reason}</p></details>}
   </section>
   {searchMode!=='people'&&<div className="collection-bar"><div className="type-tabs" role="group" aria-label="Filter media type">{[['all','All'],['video','Video'],['audio','Audio']].map(([value,label])=><button key={value} className={kind===value?'active':''} onClick={()=>setKind(value)}>{label}</button>)}</div>
    {selection.type==='files'&&searchMode==='all'&&!searching&&browse.tagsReady&&!reviewing&&<><UntaggedFilter checked={untaggedOnly} onChange={checked=>setUntaggedFolder(checked?selection:null)}/>
     {!!review.groups.length&&!untaggedOnly&&<button className="review-toggle" onClick={()=>openChecklist(selection)}>Missing tags{selection.id?' in this folder':''} ({review.total})</button>}</>}
    <span className="browse-location">{searching?'All project':selectionName} ({searching?results.length:scopedFiles.length})</span></div>}

   {reviewing&&!loadError&&<ReviewBar review={review} selection={selection} setSelection={setSelection} scope={scopedFiles} selected={selected} onOpen={previewClip}/>}
   {(reviewing||review.action.busy||review.action.failed)&&<ReviewStatus action={review.action}/>}
   {loadError?<div className="empty-state"><Icon name="folder" size={40}/><h2>Library unavailable</h2><p>{loadError} Open Field Lab AI Progress on the Desktop to check the connection.</p><button className="primary-button" onClick={()=>setRevision(x=>x+1)}>Try again</button></div>:loading&&!catalog?<div className="loading-state"><span className="spinner"/> Loading…</div>:searchMode==='duplicates'?<DuplicateReview key={volumeId} apiBase={volumeId?'/primaries/'+volumeId:''} catalog={duplicateCatalog} readOnly={!!shoot&&(!volumeId||volume?.available===false)} onChanged={()=>setRevision(x=>x+1)}/>:!assets.length?<div className="empty-state"><Icon name="film" size={42}/><h2>Waiting for an ingest</h2><button className="primary-button" onClick={()=>setRevision(x=>x+1)}>Refresh library</button></div>:searchMode==='people'?<PeopleReview key={'people:'+volumeId} apiBase={volumeId?'/primaries/'+volumeId:''} reviewPath={shoot&&!volumeId?'/api/shoot/people':'/api/people/review'} readOnly={!!shoot&&(!volumeId||volume?.available===false)} revision={browse.revision} onChanged={()=>setRevision(x=>x+1)} sortMode={sort} catalog={profileCatalog} onOpen={openAppearance}/>:checklist?<TagChecklist position={checklistPosition} review={review} Thumbnail={Thumbnail} onOpen={previewClip} limit={visibleCount} showMore={()=>setVisibleCount(n=>n+100)}/>:<div className={reviewing?"workspace reviewing-tags":"workspace"}>
    <aside className="library-panel"><div className="panel-title"><h2>{searchMode==='chat'?'Chat':searching?'Results':selectionName}</h2></div>{searching&&<div className="result-status" data-search-stage={searchState.stage}>{searchState.busy?<><span className="tiny-spinner"/> Searching…</>:<>{resultLabel}</>}{searchState.partial&&<span title="The remaining documents are still being indexed">Indexing…</span>}</div>}
     <div className="library-scroll">{searchMode==='chat'?shoot&&(!volumeId||volume?.available===false)?<p>{volumeId?'Connect '+volume?.label+' to use chat.':'Choose a volume to chat about its footage.'}</p>:<ChatPanel key={'chat:'+volumeId} projectId={catalog.project.id+volumeId} apiBase={volumeId?'/primaries/'+volumeId:''} mapResult={r=>shoot?scopedChatResult(r,catalog,volumeId):r} onSelect={r=>{const result=shoot?scopedChatResult(r,catalog,volumeId):r;if(result)selectAsset(result.assetId,result.seconds);}} onClear={()=>selectAsset('none')}/>:searching?results.length?results.slice(0,40).map(r=>{const a=byId.get(r.assetId);if(!a)return null;return <button className={`result-card ${locations.resolve(selectedId)===a.id?'selected':''}`} key={r.id} onClick={()=>selectAsset(a.id,r.seconds)}>{r.kind==='image'&&<Thumbnail url={r.image} className="result-image" alt="Matching sampled frame"/>}<div className="result-topline"><span className={`kind-badge ${r.kind}`}>{r.kind==='image'?'Image':r.kind==='visual'?'Note':r.kind==='speech'?'Transcript':r.kind==='operator'?'Operator note':(r.kind==='face'||r.kind==='person')?'Person':r.kind==='tag'?'Tags':'File'}</span><time>{stamp(r.seconds)}</time></div><p className="result-snippet">{r.kind==='image'?<>{r.text}</>:<HighlightText text={r.text} query={query}/>}</p><div className="result-bottom"><span><Icon name={a.kind==='audio'?'sound':'film'} size={12}/>{a.name}</span><Icon name="arrow" size={15}/></div>{a.primary_label&&<small>{a.primary_label}{a.available===false?' · Offline':''}</small>}{new Set(a.transcript.map(s=>s.stream).filter(s=>s!=null)).size>1&&r.stream!=null&&<small className="stream-label">Audio stream {r.stream}</small>}</button>}):<div className="no-results"><Icon name="search" size={30}/><h3>{searchState.busy?'Searching…':'No results'}</h3></div>:filtered.length?<>{filtered.slice(0,visibleCount).map((a,i)=><button className={`asset-card ${locations.resolve(selectedId)===a.id?'selected':''}`} key={a.id} onClick={()=>selectAsset(a.id)}><div className="asset-image"><Thumbnail url={a.poster_url||a.highlights[0]?.image_url} audio={a.kind==='audio'} alt=""/>{!reviewing&&<UntaggedBadge asset={a} data={browse}/>}<span className="duration-tag">{a.projection==='dji-dual-fisheye'?'360° · ':''}{a.duration?stamp(a.duration):a.status==='library_only'?'LRF missing':'Reading duration'}</span></div><div className="asset-card-body"><h3>{a.name}</h3>{reviewing&&<div className="review-gap">Missing {review.missing(a).map(g=>g.name).join(", ")}</div>}<RecordingTime asset={a} compact/><p>{folderOf(a.relative_path)||'Project root'}</p>{a.primary_label&&<p>{a.primary_label}{a.available===false?' · Offline':''}</p>}{a.status==='error'&&<p className="asset-error">Notes incomplete · {a.error||'processing error'}</p>}</div></button>)}{visibleCount<filtered.length&&<button onClick={()=>setVisibleCount(n=>n+100)}>Show more files</button>}</>:<div className="no-results"><h3>{reviewing?'All caught up in this view':untaggedOnly?'No untagged files':'No files'}</h3><button className="text-button" onClick={()=>{navigate({type:'files',id:'',name:'Files'});setKind('all');}}>Clear filters</button></div>}</div>
    </aside>
    {selected&&<section key={JSON.stringify([catalog.project.id,selected.id])} className="detail-panel" aria-label="Selected footage"><div className="detail-title"><div><h2>{selected.name}</h2><RecordingTime asset={selected}/>{selected.status==='pending'&&<small>Available for review · AI pending</small>}<p className="source-path" title={selected.relative_path}>{selected.primary_label&&selected.primary_label+' / '}{selected.original_relative_path||selected.relative_path}</p></div></div>
     {copies && <details className="clip-locations">
      <summary>{copies.length} locations</summary>
      {copies.map(copy=><div key={copy.id}>
       {copy.primary_label && copy.primary_label+' / '}{copy.original_relative_path||copy.relative_path}
       {copy.id===selected.id && <strong> · Viewing</strong>}
      </div>)}
     </details>}
     {selected.projection==='dji-dual-fisheye'?<p className="osmo-hint">360° clips stay in the Library. Open the original in DJI Studio for a final stitch.</p>:<PremiereActions key={'premiere:'+catalog.project.id+':'+selected.id} projectId={selectedScope.projectId||catalog.project.id} asset={selectedApi} apiBase={selectedScope.apiBase} readOnly={selectedScope.readOnly} seconds={playhead}/>}
     {searching&&matchSelects&&<PremiereActions key={'selects:'+matchSelects.apiBase} projectId={matchSelects.projectId||catalog.project.id} apiBase={matchSelects.apiBase} ranges={matchSelects.ranges}/>}
     {searching&&shoot&&!matchSelects&&timedSelects(results,assets).length>0&&<p className="metadata-provenance">Premiere selects require timed matches from one connected volume.</p>}
     <AssetTags browseTags={browse.by_primary?.[selected.primary_id]?.tags??browse.tags} refreshKey={browse.by_primary?.[selected.primary_id]?.tag_revision??browse.tag_revision} aliases={selected.recording_ids||selected.retired_ids} assetId={selectedScope.assetId} key={catalog.project.id+':'+(selected.content_id||selected.id)+':'+(selected.recording_ids||selected.retired_ids||[]).join(',')} projectId={selectedScope.projectId||catalog.project.id} contentId={selectedScope.contentId} apiBase={selectedScope.apiBase} readOnly={selectedScope.readOnly} onPending={tagged=>showTagEdit(selected,tagged)} onChanged={(tagged,tags)=>{review.action.forget(selected);showTagEdit(selected,tagged,true,tags);}}>
      {reviewing&&<ReviewShortcuts asset={selected} review={review}/>}
     </AssetTags>
     {selected.available===false?
      <div className="offline-volume" role="status"><p>Connect {selected.primary_label||'the original volume'} to play or edit this footage.</p><Thumbnail url={poster} alt="Cached still"/></div>:
      selectedType==='osmo'?
       <OsmoPlayer key={playerKey} src={previewSrc} poster={poster} onRetry={retryPreview} mediaRef={mediaRef} onReady={mediaReady} playhead={playhead} onTime={setPlayhead}/>:
       <div className={`player-wrap ${selectedType==='audio'?'audio-player':''}`}>
        {selectedType==='audio'?<Placeholder audio/>:selected.audio_check_pending&&<small role="status">Checking audio. Preview starts muted.</small>}
        {!playable?<p>Timecode only. No microphone track.</p>:
         <CleanVideo key={playerKey} as={selectedType==='audio'?'audio':'video'} mediaRef={mediaRef}
          clean={clean} route={route} muted={!!selected.audio_check_pending} src={previewSrc} poster={selectedType==='video'?poster||undefined:undefined}
          controls preload="metadata" playsInline onLoadedMetadata={mediaReady} onTimeUpdate={e=>setPlayhead(e.currentTarget.currentTime)}
          onError={()=>setMediaError('Preview unavailable. Check that the drive is connected.')}/>}
       </div>}
     {(mediaError||delayed)&&selected.available!==false&&<p className="media-error" role="status">
      {mediaError||'This preview is taking longer than usual.'} <button onClick={retryPreview}>Retry preview</button>
     </p>}
     {selected.available!==false&&<div className="player-caption">{!!selected.timecode_audio?.ltc_channels?.length&&<span>Timecode muted in preview · </span>}<a href={safeLocalUrl(selected.original_url||selected.media_url)} target="_blank" rel="noreferrer">Original file <Icon name="arrow" size={12}/></a></div>}
     {hasMics&&<TranscriptSources asset={selected} links={synced} source={source?.id} onChange={id=>{setSourceId(id);setTab('transcript');}}/>}
     {mic&&selected.available!==false&&<MicPlayer key={'mic:'+playerKey+':'+mic.key} link={mic} mediaRef={mediaRef}/>}
     <SyncedFiles links={synced} asset={selected} mediaRef={mediaRef} onOpen={openSynced}/>
     <SyncEditor key={selected.id} suggestions={suggestions} onOpen={openSynced} mediaRef={mediaRef} asset={selected} links={synced} assets={assets} onChanged={saveSync}/>
     {selected.highlights.length>0&&<div className="filmstrip" aria-label="Sampled visual highlights">{selected.highlights.map((h,i)=><button key={i} className={Math.abs(playhead-h.seconds)<1?'current':''} onClick={()=>seek(h.seconds)} title={`${stamp(h.seconds)} · ${h.note}`} aria-label={`Seek to ${stamp(h.seconds)}: ${h.note}`}><Thumbnail url={h.image_url} alt=""/><span>{stamp(h.seconds)}</span></button>)}</div>}
     <div className="detail-tabs" role="tablist" aria-label="Clip information">{[['transcript','Transcript',null],['visual','Stills',null],['people','People',null],['notes','Notes',null],['info','Details',null]].map(([id,label,count])=><button key={id} role="tab" aria-selected={tab===id} className={tab===id?'active':''} onClick={()=>setTab(id)}>{label}{count!=null&&<span>{count}</span>}</button>)}</div>
     <div className="detail-content" role="tabpanel">
      {tab==='transcript'&&<>

       {transcript.length?<div className="transcript-list">{transcript.map((s,i)=><button key={s.id} ref={i===activeSentence?activeTranscriptRef:null} className={`transcript-line ${i===activeSentence?'is-playing':''}`} onClick={()=>seek(s.start)}><time>{stamp(s.start)}</time><span>{s.source&&<small className="synced-source">{s.source}</small>}<HighlightText text={s.text.trim()} query={query}/>{multiStream&&s.stream!=null&&<small>Stream {s.stream}</small>}</span><Icon name="play" size={13}/></button>)}</div>:<div className="section-empty"><Icon name="sound" size={25}/><p>{emptyTranscript(selected,source,hasMics)}</p></div>}</>}
      {tab==='visual'&&<>{selected.highlights.length?<div className="visual-grid">{selected.highlights.map((h,i)=><button className="visual-card" key={i} onClick={()=>seek(h.seconds)}><Thumbnail url={h.image_url} alt=""/><div><time>{stamp(h.seconds)}</time><p><HighlightText text={h.note} query={query}/></p></div></button>)}</div>:<div className="section-empty"><Icon name="film" size={25}/><p>{selected.kind==='audio'?'Audio only':'No stills'}</p></div>}</>}
      {tab==='people'&&<PeopleReview key={'clip-people:'+selected.id} directoryRows={rawBrowse?.people} primary={selected.primary_id}
       onAssigned={edit=>showPersonEdit(edit,selected.primary_id)} apiBase={selectedScope.apiBase} readOnly={selectedScope.readOnly} catalog={selected.primary_id?scopedCatalog(catalog,selected.primary_id):catalog} contentId={selectedScope.contentId} revision={browse.revision} onOpen={openAppearance} onChanged={()=>setRevision(x=>x+1)}/>}
      {tab==='notes'&&<MetadataPanel key={selected.id+tab} asset={selectedApi} apiBase={selectedScope.apiBase} readOnly={selectedScope.readOnly} playhead={playhead} projectId={selectedScope.projectId||catalog.project.id} catalog={selected.primary_id?scopedCatalog(browseCatalog,selected.primary_id):browseCatalog} mode={tab} onSeek={seek} onChanged={()=>setRevision(x=>x+1)}/>}
      {tab==='info'&&<><dl className="metadata-grid"><div><dt>Original path</dt><dd>{selected.relative_path}</dd></div><div><dt>Duration</dt><dd>{stamp(selected.duration)}</dd></div><div><dt>Media</dt><dd>{selected.kind}{selected.width?` · ${selected.width} × ${selected.height}`:''}</dd></div><div><dt>Processing</dt><dd>{selected.status||'ready'}</dd></div><div><dt>Content ID</dt><dd className="mono">{selected.content_id||selected.id}</dd></div></dl><details className="raw-metadata"><summary>Technical metadata</summary><pre>{JSON.stringify(selected.metadata||{},null,2)}</pre></details></>}
     </div>
    </section>}
   </div>}
  </main></div>
 </div>;
}
class Boundary extends React.Component{state={error:null};static getDerivedStateFromError(error){return {error};}render(){return this.state.error?<div className="empty-state"><h1>Viewer unavailable</h1><p>{this.state.error.message}</p><button onClick={()=>location.reload()}>Reload</button></div>:this.props.children;}}
createRoot(document.getElementById('root')).render(<Boundary><App/></Boundary>);
