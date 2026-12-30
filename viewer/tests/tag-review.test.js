import test from 'node:test';
import assert from 'node:assert/strict';
import {reviewRows,reviewIndex,checkedGroups,groupOptions} from '../src/tag-review.js';
import {withTagGroups,isUntagged} from '../src/browse.js';

const groups=['Category','Location','Team'].map(name=>({id:name[0],name}));
const tag=(name,g,contents)=>({id:name,name,group_id:g?.id,group_name:g?.name,contents});
const raw={tag_groups:groups,tags:[
 tag('Interview',groups[0],['a','b']),tag('B-roll',groups[0],['a']),
 tag('Lake Bonney',groups[1],['a','b','c']),tag('No Team',groups[2],['a']),
 tag('Selects',null,['b','d'])
]};
const clips=['a','b','c','d','e'].map(id=>({content_id:id,id:'clip-'+id}));
const ids=rows=>rows.map(a=>a.content_id);
test('each incomplete clip counts once, regardless of gaps, extra tags or No Team',()=>{
 const browse=withTagGroups(raw,clips);
 const index=reviewIndex(browse,groups), {rows,counts}=reviewRows(clips,index);
 assert.deepEqual(ids(rows),['b','c','d','e']);
 assert.deepEqual([...counts.values()],[3,2,4]);
 assert.deepEqual(index.values(clips[0],groups[0]),['Interview','B-roll']);
 assert.deepEqual(ids(clips.filter(a=>isUntagged(a,browse))),['e']);
 assert.deepEqual(ids(reviewRows(clips.slice(0,4),index,'L').rows),['d']);
 assert.deepEqual(ids(reviewRows(clips,reviewIndex(browse,groups.slice(0,2))).rows),['c','d','e']);
});
test('saved additions and removals take effect before polling without changing original inventory',()=>{
 const acknowledged=new Map([['b',{tags:[raw.tags[0],raw.tags[2],raw.tags[3],raw.tags[4]],tagged:true}],['a',{tags:[],tagged:false}]]);
 const browse=withTagGroups(raw,clips,'',acknowledged);
 assert.deepEqual(ids(reviewRows(clips,reviewIndex(browse,groups)).rows),['a','c','d','e']);
 assert.deepEqual(raw.tags[3].contents,['a']);
 assert.equal(browse.untaggedCount,2);
});
test('selection survives a rename or a shoot ID change, and a removed filter cannot hide footage',()=>{
 assert.deepEqual(checkedGroups(groups,[{id:'L',name:'Place'}]),[groups[1]]);
 assert.deepEqual(checkedGroups(groups,[{id:'shoot-team',name:'TEAM'}]),[groups[2]]);
 assert.deepEqual(ids(reviewRows(clips,reviewIndex(raw,groups),'removed').rows),['b','c','d','e']);
});
test('the same spelling in another volume’s group never fills a gap',()=>{
 const t=tag('Field',groups[2],['second::a']), other=tag('Field',groups[1],['first::a']);
 const data={tags:[other,t],tag_groups:groups,by_primary:{first:{tags:[other],tag_groups:groups}}};
 const first={content_id:'first::a',primary_id:'first'};
 assert.deepEqual(groupOptions(data,first,groups[2]),[]);
 assert.deepEqual(reviewIndex(data,groups).missing(first),[groups[0],groups[2]]);
});
