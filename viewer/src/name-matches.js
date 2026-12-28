// Matching is for suggestions only. IDs and spelling always come from the directory.
const fold = value => value.normalize('NFKD').replace(/\p{M}/gu,'').toLowerCase().replace(/ß/g,'ss').trim().replace(/\s+/gu,' ');
const usage = item => item.count ?? item.appearances?.length ?? item.contents?.length ?? 0;
const popular = (a,b) => usage(b)-usage(a) || a.name.localeCompare(b.name) || String(a.id).localeCompare(String(b.id));

// Most labels differ immediately. Skip their common prefix, then try at
// most two corrections. A transposition counts as one correction.
function within(a,b,budget,i=0,j=0){
 if(Math.abs((a.length-i)-(b.length-j))>budget)return false;
 while(i<a.length&&a[i]===b[j]){i++;j++;}
 if(i===a.length||j===b.length)return true;
 if(!budget)return false;
 return (a[i]===b[j+1]&&a[i+1]===b[j]&&within(a,b,budget-1,i+2,j+2))||
   within(a,b,budget-1,i+1,j+1)||within(a,b,budget-1,i+1,j)||within(a,b,budget-1,i,j+1);
}
function near(a,b){
 if(!a||!b)return Infinity;
 if(a===b)return 0;
 const length=Math.max(a.length,b.length);
 if(Math.abs(a.length-b.length)>2)return Infinity;
 // Short names are often genuinely different. Still catch Iec → Ice.
 if(length<4&&(length!==3||a.split('').sort().join('')!==b.split('').sort().join('')))return Infinity;
 const cost=within(a,b,1)?1:length>=10&&within(a,b,2)?2:Infinity;
 if(!Number.isFinite(cost))return Infinity;
 // Preserve field codes, initials and designators such as Cam-A and Cam-B.
 if(a.replace(/\D/g,'')!==b.replace(/\D/g,''))return Infinity;
 const left=a.match(/\p{L}+/gu)||[], right=b.match(/\p{L}+/gu)||[];
 if(left.length===right.length&&left.some((part,i)=>part!==right[i]&&part.length===1&&right[i].length===1))return Infinity;
 return cost;
}
export function isNearName(a,b){return Number.isFinite(near(fold(a),fold(b)));}
export function rankNames(items,query){
 const q=fold(query);
 if(!q)return [];
 return items.filter(item=>item.name).map(item=>{
  const name=fold(item.name), index=name.indexOf(q);
  const same=item.name.trim().toLowerCase()===query.trim().toLowerCase();
  const cost=near(name,q);
  let score=same?-2:name===q?-1:Number.isFinite(cost)?cost:index===0?3:index>0?4:Infinity;
  if(!Number.isFinite(score)&&q.length>=3&&!q.includes(' ')){
   for(const word of name.split(' '))score=Math.min(score,5+near(word,q));
  }
  return {item,score};
 }).filter(r=>Number.isFinite(r.score))
   .sort((a,b)=>a.score-b.score||popular(a.item,b.item)).map(r=>r.item);
}

// One edit changes the parity of at most two letters. Reject distant
// names cheaply before trying spellings, even on lists with shared prefixes.
function letters(key){
 let bits=0;
 for(let i=0;i<key.length;i++)bits^=1<<(key.charCodeAt(i)%32);
 return bits;
}
function tooDifferent(bits){
 for(let i=0;i<4&&bits;i++)bits&=bits-1;
 return bits!==0;
}
export function duplicatePairs(items){
 // Only compare similarly sized names with the same numeric designators.
 const buckets=new Map(),pairs=[];
 for(const item of items.filter(x=>x.name?.trim()).sort(popular)){
  const key=fold(item.name),digits=key.replace(/\D/g,'');
  if(!buckets.has(digits))buckets.set(digits,new Map());
  const lengths=buckets.get(digits),bits=letters(key);
  for(let n=key.length-2;n<=key.length+2;n++){
   for(const prior of lengths.get(n)||[]){
    if(!tooDifferent(bits^prior.bits)&&Number.isFinite(near(prior.key,key)))pairs.push([prior.item,item]);
   }
  }
  if(!lengths.has(key.length))lengths.set(key.length,[]);
  lengths.get(key.length).push({item,key,bits});
 }
 return pairs;
}

const recentKey=scope=>'field-lab.recent.'+scope;
function history(scope){
 try{
  const saved=JSON.parse(localStorage.getItem(recentKey(scope)));
  if(Array.isArray(saved))return saved.filter(r=>typeof r?.name==='string');
 }catch{}
 return [];
}
export function recentNames(scope,items){
 const result=[];
 for(const row of history(scope)){
  const item=items.find(x=>row.id!=null?x.id===row.id:x.name===row.name);
  if(item&&!result.includes(item))result.push(item);
 }
 return result;
}
export function rememberNames(scope,items){
 const records=[];
 for(const {id,name} of [...items,...history(scope)]){
  if(!name||records.some(r=>id!=null&&r.id!=null?r.id===id:r.name===name))continue;
  records.push({id,name});
  if(records.length===8)break;
 }
 try{localStorage.setItem(recentKey(scope),JSON.stringify(records));}catch{}
}
