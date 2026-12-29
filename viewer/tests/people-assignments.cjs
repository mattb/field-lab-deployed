// Browser regression test for a slow or stalled refresh. Build first and run
// node tests/people-assignments.cjs dist with Playwright and Chrome installed.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const root=path.resolve(process.argv[2]||'dist');
const assets=['A','B'].map(id=>({id,content_id:id,kind:'video',duration:20,name:id+'.MOV',
 relative_path:'day/'+id+'.MOV',media_url:'/media/'+id}));
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1350,height:850}});
  page.setDefaultTimeout(5000);
  const errors=[],writes=[],names=['Alex','Kim','River','Morgan','Taylor'];
  const people=names.slice(0,4).map(name=>({id:'p'+name,name,contents:['B']}));
  let summaries=0,reads=0,bReads=0,browseReads=0,release;
  const slow=new Promise(resolve=>{release=resolve;});
  page.on('pageerror',e=>errors.push(String(e)));
  await page.route('**/*',async route=>{
   const req=route.request(),url=new URL(req.url()),p=url.pathname;
   if(p==='/api/catalog')return route.fulfill({json:{project:{id:'test'},assets}});
   if(p==='/api/shoot')return route.fulfill({status:404});
   if(p==='/api/browse'){
    if(++browseReads>1)await slow;
    return route.fulfill({json:{revision:1,people,tags:[]}});
   }
   if(p==='/api/people/review'){
    if(url.searchParams.has('summary'))summaries++;
    if(url.searchParams.get('content_id')==='B'&&++bReads>1)await slow;
    if(url.searchParams.get('content_id')==='A'&&++reads>1)await slow;
    return route.fulfill({json:{summary:true,edit_revision:1,history:[],people:[]}});
   }
   if(p==='/api/people/assign'){
    const body=req.postDataJSON();
    writes.push(body);
    return route.fulfill({json:{saved:true,content_id:body.content_id,
     person_id:body.person_id||'p'+body.name,revision:writes.length+1}});
   }
   if(p.startsWith('/api/'))return route.fulfill({json:{}});
   if(p==='/')return route.fulfill({path:path.join(root,'index.html')});
   if(p.startsWith('/assets/'))return route.fulfill({path:path.join(root,p)});
   return route.abort();
  });
  await page.goto('http://127.0.0.1:9999/',{waitUntil:'domcontentloaded'});
  await page.locator('.nav-entry').filter({hasText:'Alex'}).waitFor();
  const tab=page.getByRole('tab',{name:'People'});
  const input=page.getByRole('combobox',{name:'Add person to clip'});
  await tab.click();
  for(let i=0;i<5;i++){
   await input.fill(names[i]);
   await input.press('Enter');
   await page.locator('.face-card').filter({hasText:names[i]}).waitFor();
   assert.equal(await input.inputValue(),'');
   assert.equal(await input.isEnabled(),true);
   assert.equal(await page.getByText('Looking up existing names…').count(),0);
  }
  await page.locator('.asset-card').filter({hasText:'B.MOV'}).click();
  await page.locator('.detail-title h2').filter({hasText:'B.MOV'}).waitFor();
  await tab.click();
  await input.fill('Tayl');
  await page.getByRole('option').filter({hasText:'Add Taylor'}).click();
  await page.locator('.face-card').filter({hasText:'Taylor'}).waitFor();
  assert.equal(writes.length,6);
  assert.equal(writes[4].name,'Taylor');
  assert.equal(writes[5].person_id,'pTaylor');
  assert.equal(writes[5].content_id,'B');
  assert.equal(summaries,0);
  assert.deepEqual(errors,[]);
  release();
  console.log('PASS: five assignments, new name reused on next clip, zero directory reads');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
