// Build the viewer first. Run with Playwright and Chrome, node tests/untagged.cjs dist.
// Synthetic network responses keep the test independent of any running production project.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const root=path.resolve(process.argv[2]||'dist');
const assets=['A','B','C'].map((id,i)=>({id,content_id:id,kind:'video',duration:20,name:id+'.MOV',
 relative_path:(i===2?'other/':'day/')+id+'.MOV',media_url:'/media/'+id}));
const tagged=new Set(['A']);
const tag={id:'t',name:'Hut',group_id:'g',group_name:'Location'};
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1350,height:850}});
  page.setDefaultTimeout(6000);
  const errors=[];
  let shoot=false,attempts=0,release;
  const hold=new Promise(resolve=>{release=resolve;});
  let finishFirst;
  const delayFirst=new Promise(resolve=>{finishFirst=resolve;});
  const writes=[];
  const local=()=>({tags:[{...tag,contents:[...tagged]}],tag_groups:[{id:'g',name:'Location'}],tag_revision:1});
  page.on('pageerror',e=>{console.error(e);errors.push(String(e));});
  await page.route('**/*',async route=>{
   const req=route.request(),url=new URL(req.url()),p=url.pathname;
   if(p==='/api/catalog')return route.fulfill({json:{project:{id:'test'},assets}});
   if(p==='/api/shoot')return route.fulfill(shoot?{json:{profiles:[{id:'p',label:'Laptop',available:true},{id:'off',label:'Annex',available:false}]}}:{status:404});
   if(p==='/api/shoot/catalog')return route.fulfill({json:{project:{id:'shoot'},assets:assets.map(a=>({...a,primary_id:'p',metadata_base:'/primaries/p'}))}});
   if(p==='/api/shoot/browse')return route.fulfill({json:{tags:[{...tag,id:'global',contents:['A','B']}],by_primary:{p:local(),off:{tags:[]}}}});
   if(p==='/api/browse'||p==='/data/browse.json')return route.fulfill({json:local()});
   if(p==='/data/catalog.json')return route.fulfill({json:{project:{id:'static'},assets}});
   if(p.startsWith('/data/')||p.startsWith('/primaries/'))return route.fulfill({json:{}});
   if(p==='/static.html')return route.fulfill({path:path.join(root,'static.html')});
   if(p==='/api/people/review')return route.fulfill({json:{summary:true,candidates:[],history:[],people:[
    {id:'pat',name:'Pat',aliases:[],notes:'',members:[],face_samples:[],voice_samples:[],appearances:[
     {content_id:'A',seconds:2,visible:true},{content_id:'C',seconds:3,visible:true}
    ]}
   ]}});
   if(p==='/api/asset-tags'){
    const id=url.searchParams.get('content_id')||req.postDataJSON().content_id;
    if(req.method()==='POST'){
     if(++attempts===1){await hold;return route.abort();}
     if(id==='C'){
      const names=req.postDataJSON().tags;
      writes.push(names);
      if(writes.length===1)await delayFirst;
      return route.fulfill({json:{content_id:id,tags:names.map(name=>({name})),revision:2+writes.length,tag_revision:1}});
     }
     tagged.add(id);
    }
    return route.fulfill({json:{content_id:id,tags:tagged.has(id)?[tag]:[],vocabulary:[tag],revision:tagged.size,tag_revision:1}});
   }
   if(p.startsWith('/api/'))return route.fulfill({json:{}});
   if(p==='/')return route.fulfill({path:path.join(root,'index.html')});
   if(p.startsWith('/assets/'))return route.fulfill({path:path.join(root,p)});
   return route.abort();
  });
  await page.goto('http://127.0.0.1:9999/',{waitUntil:'domcontentloaded'});
  const nav=name=>page.locator('.nav-entry').filter({hasText:name});
  const title=page.locator('.detail-title h2');
  await nav('day').click();
  await page.getByLabel('Untagged only').check();
  await title.filter({hasText:'B.MOV'}).waitFor();
  assert.equal(await page.locator('.asset-card').count(),1);
  assert.equal(await page.locator('.untagged-badge').count(),1);
  const input=page.locator('.detail-panel input[role=combobox]');
  await input.fill('Hut');
  await input.press('Enter');
  await page.getByText('No untagged files').waitFor();
  assert.equal(await title.innerText(),'B.MOV');
  assert.deepEqual([...tagged],['A']);
  assert.match(await nav('Untagged').innerText(),/\(1\)/);
  await page.locator('.asset-tags-status').filter({hasText:'Saving…'}).waitFor();
  release();
  await page.locator('.asset-tags-status').filter({hasText:'Saved'}).waitFor();
  assert.deepEqual([...tagged],['A','B']);
  assert.equal(attempts,2);
  await nav('Untagged').click();
  await title.filter({hasText:'C.MOV'}).waitFor();
  await nav('Location').click();
  await title.filter({hasText:'A.MOV'}).waitFor();
  assert.equal(await page.locator('.asset-card').count(),2);
  await nav('day').click();
  await page.getByRole('tab',{name:'People'}).click();
  await page.locator('.face-card').click();
  await page.locator('.person-appearance').filter({hasText:'A.MOV'}).click();
  assert.equal(await page.locator('.asset-card').count(),2);
  await page.locator('.person-appearance').filter({hasText:'C.MOV'}).click();
  await title.filter({hasText:'C.MOV'}).waitFor();
  await page.locator('.asset-card.selected').filter({hasText:'C.MOV'}).waitFor();
  assert.equal(await page.locator('.asset-card').count(),1);
  // Restore a draft, queue a second chip and keep typing while the
  // first response arrives. The third name must stay a single tag.
  // Seed only while C is unmounted. A late GET before reload can otherwise
  // consume the held request in the previous page.
  await page.reload({waitUntil:'domcontentloaded'});
  await title.filter({hasText:'A.MOV'}).waitFor();
  await page.evaluate(()=>localStorage.setItem('fieldlab:asset-tags-draft:v1:'+JSON.stringify(['test','C']),
    JSON.stringify({revision:2,value:'First'})));
  await page.locator('.asset-card').filter({hasText:'C.MOV'}).click();
  await page.locator('.asset-tags-status').filter({hasText:'Saving…'}).waitFor();
  await input.fill('Second');await input.press('Enter');
  await input.fill('Par');
  const second=page.waitForResponse(r=>r.url().endsWith('/api/asset-tags')&&r.request().postDataJSON().tags.includes('Second'));
  finishFirst();
  await second;
  assert.equal(await input.inputValue(),'Par');
  await input.pressSequentially('tial');await input.press('Enter');
  await page.locator('.asset-tags-status').filter({hasText:'Saved'}).waitFor();
  assert.deepEqual(writes,[['First'],['First','Second'],['First','Second','Partial']]);
  shoot=true;
  await page.reload({waitUntil:'domcontentloaded'});
  const volume=page.getByLabel('Browse volume');
  const add=page.getByLabel('New tag group');
  await volume.waitFor();
  assert.equal(await add.count(),0);
  await volume.selectOption('p');
  await add.waitFor();
  await nav('Location').click();
  assert.equal(await page.locator('.asset-card').count(),2);
  await volume.selectOption('off');
  assert.equal(await add.count(),0);
  if(require('node:fs').existsSync(path.join(root,'static.html'))){
   await page.goto('http://127.0.0.1:9999/static.html');
   await nav('Location').click();
   assert.equal(await page.locator('.static-result').count(),2);
   assert.equal(await add.count(),0);
   await nav('Untagged').click();
   assert.equal(await page.locator('.static-result').count(),1);
   assert.equal(await page.locator('.untagged-badge').count(),1);
   console.log('Read-only static navigation passed.');
  }
  assert.deepEqual(errors,[]);
  console.log('Untagged scope, badge, save, sticky viewer, group counts and navigation passed.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
