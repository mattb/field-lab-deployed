import test from 'node:test';
import assert from 'node:assert/strict';
import {rankNames,duplicatePairs,isNearName,recentNames,rememberNames} from '../src/name-matches.js';

test('exact spelling beats accents and popularity, then typos and substrings',()=>{
 const items=['José','Jose','Joseph','Joe Smith'].map((name,id)=>({name,id,count:20-id}));
 assert.equal(rankNames(items,'Jose')[0].name,'Jose');
 assert.equal(rankNames(items,'smiht')[0].name,'Joe Smith');
 assert.equal(rankNames(items,'josé')[0].name,'José');
 const forest=['Forest floor','Forest canopy','Forest edge','Forest','Forest fire'].map((name,id)=>({name,id}));
 assert.equal(rankNames(forest,'fores')[0].name,'Forest');
});

test('near names include mistakes but protect field codes and initials',()=>{
 for(const [a,b] of [['Ice','Iec'],['Sam Bell','Sam Bell'],['Ariel Waldman','Ariel Waldmann'],['Weißmann','Weissmann'],['Canada Glacier','Canada Galcier'],['Kāi','Kai'],['Long Island','Lng Isalnd']]){
  assert.ok(isNearName(a,b),a);
  assert.deepEqual(duplicatePairs([{id:1,name:a,count:1},{id:2,name:b,count:3}]).map(pair=>pair.map(t=>t.id)),[[2,1]]);
 }
 for(const [a,b] of [['Cam-A','Cam-B'],['Unit A1','Unit B1'],['A001','B001'],['A-roll','B-roll'],['Sam J.','Sam K.'],['C17','C18'],['Dive 12','Dive 21'],['Sam','Sal']]){
  assert.equal(isNearName(a,b),false,a);
 }
});

test('recent selections follow IDs on rename, isolate projects and ignore removed entries',()=>{
 const old=globalThis.localStorage,store=new Map();
 try{
  globalThis.localStorage={getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)};
  const a={id:'one',name:'A'},b={id:'two',name:'B'};
  rememberNames('tags:shoot',[a,b]);rememberNames('tags:shoot',[b]);
  const current=[{id:'one',name:'New name'},b];
  assert.deepEqual(recentNames('tags:shoot',current),[b,current[0]]);
  assert.deepEqual(recentNames('tags:other',current),[]);
  assert.deepEqual(recentNames('tags:shoot',[{id:'new',name:'A'}]),[]);
 }finally{if(old===undefined)delete globalThis.localStorage;else globalThis.localStorage=old;}
});
