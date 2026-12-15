import test from 'node:test';
import assert from 'node:assert/strict';
import {matchingPeople,combineWith} from '../src/person-names.js';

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
