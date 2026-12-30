import test from 'node:test';
import assert from 'node:assert/strict';
import {changeSelection,mergeIndexed,pairs,checkedPairs,deletion,deletionResult} from '../src/duplicate-selection.js';

const group = n=>({digest:'digest-'+n,keep:'original-'+n,size:n*1e6,copies:[
  {asset:'original-'+n,path:'first/'+n+'.MP4'},
  {asset:'second-'+n,path:'second/'+n+'.MP4',delete:true},
  {asset:'third-'+n,path:'third/'+n+'.MP4',delete:true}
]});
const data = {project:'shoot',groups:[group(1),group(2)],plan:'plan'};

test('a refresh preserves only the same reviewed pairs across every checkbox combination',()=>{
  const rows=pairs(data);
  assert.equal(checkedPairs(data).size,4);
  for(let mask=0;mask<16;mask++){
    const selected=rows.filter((row,index)=>mask & (1<<index));
    const keys=new Set(selected.map(row=>row.key));
    const changed={...data,groups:[group(3),group(2),group(1)]};
    assert.deepEqual(checkedPairs(changed,keys),keys);
    assert.deepEqual(checkedPairs({...changed,project:'other'},keys),new Set());
    const request=deletion(data,selected);
    assert.deepEqual(request.selected,selected.map(row=>row.copy.asset));
    assert.deepEqual(request.pairs,selected.map(({copy,original,pair})=>({
      asset:copy.asset,keep:original.asset,keep_path:original.path,digest:pair.digest,path:copy.path,size:pair.size
    })));
  }
});

test('a replaced file or changed original loses its checkmark',()=>{
  for(const edit of [g=>g.copies[0].path='replacement',g=>g.copies[1].path='other',
                    g=>g.size++,g=>g.digest='new',g=>g.copies[1].asset='reused']){
    const current=structuredClone(data);
    edit(current.groups[0]);
    const previous=new Set([pairs(data)[0].key,pairs(data)[2].key]);
    assert.deepEqual(checkedPairs(current,previous),new Set([pairs(data)[2].key]));
  }
});

test('results use the server count and freed space, with a distinct unconfirmed outcome',()=>{
  assert.equal(deletionResult({removed:2,freed_bytes:983790000}),'Deleted 2 duplicates. Freed 983.79 MB.');
  assert.equal(deletionResult({removed:1,freed_bytes:1000000}),'Deleted 1 duplicate. Freed 1.00 MB.');
  assert.equal(deletionResult({removed:0}),'No copies deleted.');
  assert.match(deletionResult(),/couldn’t be confirmed/);
});

const diskGroup=(category,asset,size,parent)=>({
  category,digest:'disk-'+asset,keep:'kept-'+asset,size,copies:[
    {asset:'kept-'+asset,path:'first/'+asset,size:size||320},
    {asset,path:'failed/'+asset,size,delete:true,parent}
  ]
});
const disk={...data,groups:[
  group(1),diskGroup('recording','camera',100),diskGroup('preview','camera.LRF',10,'camera'),
  diskGroup('preview','old.LRF',9),diskGroup('empty','zero',0)
]};

test('disk rows remain selectable individually and retain their reviewed original and size',()=>{
  const rows=pairs(disk);
  const empty=rows.at(-1);
  assert.equal(empty.category,'empty');
  assert.equal(empty.original.size,320);
  assert.equal(empty.pair.size,0);
  assert.equal(deletion(disk,[empty]).disk,true);
  assert.deepEqual(deletion(disk,[empty]).selected,['zero']);
  assert.equal(deletion(disk,[rows[0]]).disk,undefined);
  assert.deepEqual(checkedPairs(disk,checkedPairs(data)),new Set(rows.slice(0,2).map(r=>r.key)));
});

test('recording selection follows only its own preview and respects a subsequent opt out',()=>{
  const rows=pairs(disk);
  const [,,recording,preview,old,empty]=rows;
  const change=(prior,...items)=>changeSelection(rows,prior,items);
  const checked=change(new Set(),recording);
  assert.deepEqual(checked,new Set([recording.key,preview.key]));
  assert.deepEqual(change(checked,preview),new Set([recording.key]));
  assert.deepEqual(change(checked,recording),new Set());
  const all=checkedPairs(disk);
  const remainder=change(all,...rows.filter(r=>r.category==='recording'));
  assert.deepEqual(remainder,new Set([old.key,empty.key]));
  assert.deepEqual(deletion(disk,rows.filter(r=>remainder.has(r.key))).selected,['old.LRF','zero']);
  assert.deepEqual(checkedPairs(disk,new Set()),new Set());
});

test('quick refresh only replaces indexed groups and removes disk rows that became indexed',()=>{
  const current=mergeIndexed(disk,{...data,groups:[group(2)]});
  assert.deepEqual(pairs(current).map(r=>r.copy.asset),['second-2','third-2','camera','camera.LRF','old.LRF','zero']);
  const now=group(1);
  now.copies[1].path='failed/camera';
  const replaced=mergeIndexed(disk,{...data,groups:[now]});
  assert.ok(!pairs(replaced).some(r=>r.copy.asset==='camera'));
});
