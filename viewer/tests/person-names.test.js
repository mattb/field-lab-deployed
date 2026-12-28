import test from 'node:test';
import assert from 'node:assert/strict';
import {personChoices,possiblePeople,matchingPeople,combineWith,presenceLabel,confirmedClipEdit} from '../src/person-names.js';

const all=[
 {id:'a',name:'Howard'}, {id:'b',name:'John Howard'},
 {id:'c',name:'Howard'}, {id:'d',name:'Hóward',name_conflict:true},
 {id:'e',name:'Åsa'}, {id:'f',name:null}
];
test('suggestions distinguish namesakes and prefer prefix matches',()=>{
 assert.deepEqual(matchingPeople(all,'  HOW ',['b']).map(p=>p.id),['a','c']);
 assert.deepEqual(matchingPeople(all,'how',['a']).map(p=>p.id),['c','b']);
 assert.deepEqual(matchingPeople(all,'asa',['f']).map(p=>p.id),['e']);
 assert.deepEqual(matchingPeople(all,'  ',['a']),[]);
 assert.deepEqual(matchingPeople(all,'how',Array(200).fill('f')),[]);
});
test('explicit selection keeps the chosen person and excludes their namesake',()=>{
 const selected=['f','e'];
 const target=matchingPeople(all,'Howard',selected).find(p=>p.id==='c');
 assert.deepEqual(combineWith(target,selected),{name:'Howard',person_ids:['c','f','e']});
 assert.deepEqual(combineWith(target,['f']),{name:'Howard',person_ids:['c','f']});
});

test('manual links remain distinct from visible and heard evidence',()=>{
 assert.equal(presenceLabel([{manual:true}]),'Added manually');
 assert.equal(presenceLabel([{manual:true,visible:true},{heard:true}]),'Visible · Heard · Added manually');
 assert.equal(presenceLabel([{visible:true}]),'Visible');
});

test('confirm a lost save reply against the clip, including namesakes and remaining detections',()=>{
 const named={id:'a',name:'Alex Bell',appearances:[{manual:true}]};
 const other={id:'b',name:'Alex Bell',appearances:[{visible:true}]};
 assert.equal(confirmedClipEdit([named],{name:' Alex   BELL ',adding:true}),true);
 assert.equal(confirmedClipEdit([named,other],{name:named.name,adding:true}),false);
 assert.equal(confirmedClipEdit([named,other],{id:'b',adding:true}),false);
 assert.equal(confirmedClipEdit([named,other],{id:'b',adding:false}),true);
 assert.equal(confirmedClipEdit([named,other],{id:'a',adding:false}),false);
 assert.equal(confirmedClipEdit([],{id:'a',adding:false}),true);
});

test('only a unique exact match is reused when adding a person to a clip',()=>{
 const choose=(term,people=all)=>personChoices(people,term,[],null,true);
 const found=choose('  john   HOWARD ');
 assert.equal(found.reuse.id,'b');
 assert.equal(found.namesake,true);
 assert.equal(found.choose,false);
 const ambiguous=choose('Howard');
 assert.equal(ambiguous.reuse,null);
 assert.equal(ambiguous.choose,true);
 assert.equal(ambiguous.namesake,true);
 for(const query of ['Howrad','How','Asa']){
  const result=choose(query);
  assert.equal(result.reuse,null);
  assert.equal(result.choose,true);
  assert.equal(result.namesake,false);
 }
 assert.equal(choose('Riley').choose,false);
});

test('renaming never automatically merges an identity, even with a unique exact match',()=>{
 const result=personChoices(all,'John Howard',['a'],null,false);
 assert.equal(result.reuse,null);
 assert.equal(result.choose,true);
 assert.equal(result.namesake,true);
 assert.equal(personChoices(all,'Howard',['a','b'],null,false).choose,false);
});

test('show likely pairs with the more widely used identity first, respecting prior rejections',()=>{
 const people=[{id:'x',name:'Howrad',count:2},{id:'y',name:'Howard',count:5},
   {id:'z',name:'Howard',name_conflict:true},{id:'q',name:null}];
 assert.deepEqual(possiblePeople(people),[[people[1],people[0]]]);
 assert.deepEqual(possiblePeople(people,[['x','y']]),[]);
});

test('lost create confirmation must identify a new person, even when names match',()=>{
 const original={id:'original',name:'Howard',appearances:[{manual:true}]};
 const next={...original,id:'next'};
 const request={name:'Howard',adding:true,previousIds:new Set(['original'])};
 assert.equal(confirmedClipEdit([original],request),false);
 assert.equal(confirmedClipEdit([original,next],request),true);
 assert.equal(confirmedClipEdit([original,next,{...next,id:'other'}],request),false);
});
