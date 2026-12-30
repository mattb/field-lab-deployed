import {tagKey} from './asset-tags.js';

export const clipKey=a=>a.content_id||a.id;
// Shoot-wide group IDs are based on names. The editor needs the original
// vocabulary of the drive the clip belongs to, even in All volumes.
export function groupOptions(data,asset,group){
 const local=data.by_primary?.[asset.primary_id];
 const match=local?local.tag_groups.find(g=>tagKey(g.name)===tagKey(group.name)):group;
 return match?(local||data).tags.filter(t=>t.group_id===match.id)
  .map(t=>({...t,group_name:match.name})).sort((a,b)=>a.name.localeCompare(b.name)):[];
}

export function checkedGroups(groups,choices){
 if(!choices)return groups;
 const enabled=groups.filter(g=>choices.some(c=>c.id===g.id||tagKey(c.name)===tagKey(g.name)));
 return enabled.length?enabled:groups;
}

export function reviewIndex(data,groups){
 const byClip=new Map(),names=new Map(groups.map(g=>[g.id,g.name]));
 for(const tag of data.tags){
  if(!names.has(tag.group_id))continue;
  for(const id of tag.contents){
   if(!byClip.has(id))byClip.set(id,new Map());
   const row=byClip.get(id);
   if(!row.has(tag.group_id))row.set(tag.group_id,[]);
   row.get(tag.group_id).push(tag.name);
  }
 }
 const values=(a,g)=>byClip.get(clipKey(a))?.get(g.id)||[];
 const missing=a=>groups.filter(g=>!values(a,g).length);
 return {groups,values,missing};
}

export function reviewRows(assets,index,only){
 const counts=new Map(index.groups.map(g=>[g.id,0])),rows=[];
 let total=0;
 for(const asset of assets){
  const gaps=index.missing(asset);
  if(!gaps.length)continue;
  total++;
  for(const g of gaps)counts.set(g.id,counts.get(g.id)+1);
  if(!counts.has(only)||gaps.some(g=>g.id===only))rows.push(asset);
 }
 return {rows,counts,total};
}

// Keep a confirmed edit visible until the next browse response. Never assign
// a same-named tag from another drive to this group.
export function confirmedContents(tags,edits){
 const changes=[...edits].filter(([,edit])=>edit.tags).map(([id,edit])=>[id,new Set(
  edit.tags.map(t=>JSON.stringify([tagKey(t.name),tagKey(t.group_name||'')]))
 )]);
 if(!changes.length)return tags;
 return tags.map(tag=>{
  const key=JSON.stringify([tagKey(tag.name),tagKey(tag.group_name||'')]);
  const contents=new Set(tag.contents);
  for(const [id,wanted] of changes)if(wanted.has(key))contents.add(id);else contents.delete(id);
  return {...tag,contents:[...contents]};
 });
}
