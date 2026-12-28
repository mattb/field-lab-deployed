import test from 'node:test';
import assert from 'node:assert/strict';
import {withTagGroups,isUntagged,matchesBrowse} from '../src/browse.js';

const clips=[
 {id:'c1',content_id:'ice',relative_path:'day/camera/1.mp4'},
 {id:'c2',content_id:'hut',relative_path:'day/camera/2.mp4'},
 {id:'c3',relative_path:'day/audio/3.wav'},
 {id:'c4',relative_path:'day/camera/4.mp4'},
];
const raw={tag_groups:[{id:'g',name:'Place'},{id:'e',name:'Empty'}],tags:[
 {id:'a',name:'Ice',group_id:'g',contents:['ice','ice','missing'],created_at:3},
 {id:'b',name:'Hut',group_id:'g',contents:['ice','hut'],created_at:5},
 {id:'d',name:'Dawn',contents:['hut']},
],people:[{id:'p',contents:['c4']}]};
const data=withTagGroups(raw,clips);
const matching=(type,id='',only=false)=>clips.filter(a=>matchesBrowse(a,{type,id},data,only)).map(a=>a.id);

test('groups count visible clips once, including when two labels in a group match',()=>{
 assert.deepEqual(data.tag_groups.map(g=>[g.count,g.created_at]),[[2,5],[0,0]]);
 assert.equal(data.ungrouped.count,1);
 assert.deepEqual(matching('tag-groups','g'),['c1','c2']);
 assert.deepEqual(matching('tag-groups','e'),[]);
 assert.deepEqual(matching('tag-groups'),['c2']);
 assert.deepEqual(matching('tags'),['c1','c2']);
 assert.deepEqual(matching('tags','a'),['c1']);
});
test('Untagged uses only operator tags and can narrow a folder',()=>{
 assert.equal(data.untaggedCount,2);
 assert.deepEqual(matching('untagged'),['c3','c4']);
 assert.deepEqual(matching('files','day/camera',true),['c4']);
 assert.equal(isUntagged(clips[3],withTagGroups(null,clips)),false);
 assert.equal(isUntagged(clips[3],withTagGroups({tags:[]},clips)),true);
});
test('choosing a primary uses its local tag IDs and revision without changing the combined view',()=>{
 const combined={tags:[{id:'global',name:'Hut',contents:['hut']}],by_primary:{first:{...raw,tag_revision:7}}};
 const first=withTagGroups(combined,clips,'first');
 assert.equal(first.tag_revision,7);
 assert.equal(first.tags[0].id,'a');
 assert.equal(first.untaggedCount,2);
 assert.equal(withTagGroups(combined,clips).untaggedCount,3);
});
test('a large overlapping corpus does not inflate group totals',()=>{
 const assets=Array.from({length:5000},(_,i)=>({id:String(i)}));
 const tags=Array.from({length:80},(_,i)=>({group_id:'group',contents:assets.slice(i,4000).map(a=>a.id)}));
 const view=withTagGroups({tags,tag_groups:[{id:'group'}]},assets);
 assert.equal(view.untaggedCount,1000);
 assert.equal(view.tag_groups[0].count,4000);
});
