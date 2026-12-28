import {rankNames,recentNames,duplicatePairs} from './name-matches.js';

function named(p){return p.name&&!p.name_conflict;}
function key(name){return name?.trim().replace(/\s+/g,' ').toLowerCase();}

export function matchingPeople(people,query,selected,scope){
  if(selected.length>=200)return [];
  const excluded=new Set(selected);
  const eligible=people.filter(p=>named(p)&&!excluded.has(p.id));
  if(!query.trim())return scope?recentNames(scope,eligible):[];
  return rankNames(eligible,query.trim());
}

// A clip link can safely reuse one exact name. Combining identities requires
// explicitly picking a person, even if their names have identical spelling.
export function personChoices(people,term,selected,scope,assign){
  const matches=matchingPeople(people,term,selected,scope);
  const exact=matches.filter(p=>key(p.name)===key(term));
  const reuse=assign&&exact.length===1?exact[0]:null;
  const ids=new Set(selected);
  const unchanged=ids.size>0&&people.some(p=>ids.has(p.id)&&key(p.name)===key(term));
  return {matches,reuse,choose:!!term&&!!matches.length&&!reuse&&!unchanged,
    namesake:!!exact.length};
}

export function possiblePeople(people,rejected=[]){
  const key=(a,b)=>JSON.stringify([a,b].sort());
  const excluded=new Set(rejected.map(([a,b])=>key(a,b)));
  return duplicatePairs(people.filter(named)).filter(([a,b])=>!excluded.has(key(a.id,b.id)));
}

export function combineWith(target, selected) {
  return {person_ids:[target.id,...selected], name:target.name};
}

export function presenceLabel(appearances) {
  return [appearances.some(a=>a.visible)&&'Visible', appearances.some(a=>a.heard)&&'Heard',
    appearances.some(a=>a.manual)&&'Added manually'].filter(Boolean).join(' · ');
}

// Read back only the requested clip link. The person can still be present
// through face or voice evidence after the manual link is removed.
export function confirmedClipEdit(people, {id, name, adding, previousIds}) {
  const candidates = people.filter(p=>id ? p.id===id : !previousIds?.has(p.id)&&name&&!p.name_conflict&&key(p.name)===key(name));
  if (!adding) return !!id&&!candidates.some(p=>p.appearances.some(a=>a.manual));
  return candidates.length===1&&candidates[0].appearances.some(a=>a.manual);
}
