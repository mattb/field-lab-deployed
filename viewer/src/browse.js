import {confirmedContents} from './tag-review.js';
export function compareEntries(mode){return (a,b)=>
 (mode==='newest'?(b.created_at||0)-(a.created_at||0):mode==='count'?(b.count||0)-(a.count||0):0)||a.name.localeCompare(b.name,undefined,{numeric:true})||a.id.localeCompare(b.id);}
export function folderTree(assets,times={}){
 const root={id:'',name:'Files',children:new Map(),contents:new Set(),created_at:0};
 for(const asset of assets){const pieces=asset.relative_path.split('/');pieces.pop();let node=root;const time=times[asset.id]||0;
  for(const part of ['',...pieces]){if(part){const id=node.id?node.id+'/'+part:part;if(!node.children.has(part))node.children.set(part,{id,name:part,children:new Map(),contents:new Set(),created_at:0});node=node.children.get(part);}node.contents.add(asset.id);node.created_at=Math.max(node.created_at,time);}
 }
 function finish(node){return {...node,count:node.contents.size,contents:[...node.contents],children:[...node.children.values()].map(finish)};}
 return finish(root);
}
// Count visible clips once even if several tags in one group describe the same clip.
// In a shoot, the per-volume view uses the IDs the selected volume can edit.
export function withTagGroups(raw,assets,volumeId='',tagEdits=[]){
 const data={tags:[],asset_times:{},...raw,...raw?.by_primary?.[volumeId]};
 data.tags=confirmedContents(data.tags,tagEdits);
 const counts=new Map(),tagged=new Set();
 for(const a of assets){const id=a.content_id||a.id;counts.set(id,(counts.get(id)||0)+1);}
 const groups=new Map();
 function add(group){
  groups.set(group.id,{...group,contents:new Set(),created_at:group.created_at||0,count:0});
 }
 add({id:'',name:'Ungrouped'});
 for(const group of data.tag_groups||[])add(group);
 for(const tag of data.tags){
  const group=groups.get(tag.group_id)||groups.get('');
  group.created_at=Math.max(group.created_at,tag.created_at||0);
  for(const id of tag.contents){
   tagged.add(id);
   if(group.contents.has(id))continue;
   group.contents.add(id);
   group.count+=counts.get(id)||0;
  }
 }
 for(const group of groups.values())group.contents=[...group.contents];
 for(const [id,edit] of tagEdits){
  if(edit.tagged)tagged.add(id);
  else tagged.delete(id);
 }
 const untaggedCount=raw?assets.filter(a=>!tagged.has(a.content_id||a.id)).length:0;
 return {...data,tagged,untaggedCount,tagsReady:!!raw,ungrouped:groups.get(''),
  tag_groups:[...groups.values()].filter(group=>group.id)};
}
export function isUntagged(asset,data){
 return data.tagsReady&&!data.tagged.has(asset.content_id||asset.id);
}
export function matchesBrowse(asset,selection,data,untaggedOnly=false){
 if(selection?.type==='untagged')return isUntagged(asset,data);
 if(untaggedOnly&&!isUntagged(asset,data))return false;
 if(selection?.type==='tags'&&!selection.id)return data.tagged.has(asset.content_id||asset.id);
 if(selection?.type==='tag-groups'){
  const group=selection.id?data.tag_groups.find(g=>g.id===selection.id):data.ungrouped;
  return !!group?.contents.includes(asset.content_id||asset.id);
 }
 if(!selection||selection.type==='files')return !selection?.id||asset.relative_path.startsWith(selection.id+'/');
 const entries=selection.type==='tags'?data.tags:selection.type==='people'?data.people:data.faces;
 return !!entries?.find(entry=>entry.id===selection.id)?.contents.includes(asset.content_id||asset.id);
}
// Keep scores in their native ranking spaces; interleave already-gated modalities.
export function mergeGlobalResults(text,images,limit=60){const seen=new Set(),out=[];for(let i=0;i<Math.max(text.length,images.length)&&out.length<limit;i++)for(const item of [text[i],images[i]]){if(!item)continue;const key=item.id+'|'+(item.kind==='image'?'image':'text');if(!seen.has(key)){seen.add(key);out.push(item);}if(out.length===limit)break;}return out;}
