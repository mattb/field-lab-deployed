// Run after npm run build with node tests/premiere-repair.cjs dist.
// All requests are intercepted, including writes and the dropped response.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const root=path.resolve(process.argv[2]||'dist');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1350,height:850}});
  page.setDefaultTimeout(8000);
  let state='stale';
  const posts=[],errors=[];
  page.on('pageerror',e=>{console.error(e);errors.push(String(e));});
  await page.route('**/*',async route=>{
   const req=route.request(),p=new URL(req.url()).pathname;
   if(p==='/api/catalog')return route.fulfill({json:{project:{id:'field',name:'Ingests'},assets:[
    {id:'a',content_id:'a',kind:'video',duration:20,name:'A.MOV',relative_path:'20261231/Card/A.MOV',media_url:'/media/a'}
   ]}});
   if(p==='/api/shoot')return route.fulfill({status:404});
   if(p==='/api/premiere/status')return route.fulfill({json:{
    paired:true,state:'saved',native_project_path:'/test/Field Lab Ingest.prproj',
    snapshot_summary:{revision:36,saved_at:1798663812,person_bins:16,tag_bins:76,clips:917,
     bin_membership:{person:{matched:0,expected:186,missing:186}}},pending:[],search:{state}
   }});
   if(p==='/api/premiere/repair-search'){
    posts.push(req.postDataJSON());
    state=posts.at(-1).cancel?'stale':'waiting_for_quit';
    if(posts.length===3)return route.abort();
    return route.fulfill({json:{state}});
   }
   if(p.startsWith('/api/'))return route.fulfill({json:{}});
   if(p==='/')return route.fulfill({path:path.join(root,'index.html')});
   if(p.startsWith('/assets/'))return route.fulfill({path:path.join(root,p)});
   return route.abort();
  });
  await page.goto('http://127.0.0.1:9999/',{waitUntil:'domcontentloaded'});
  const header=page.locator('.premiere-status-button');
  const guidance=page.locator('.search-repair');
  const repair=page.getByRole('button',{name:'Repair Premiere search'});
  const cancel=page.getByRole('button',{name:'Cancel repair'});
  await header.filter({hasText:'out of date'}).click();
  await repair.click();
  await cancel.click();
  await repair.click();
  await cancel.waitFor();
  await page.reload({waitUntil:'domcontentloaded'});
  await header.filter({hasText:'Save your work'}).click();
  await cancel.waitFor();
  for(const [next,message] of [
   ['preparing','Keep Premiere closed'],['reopen','Reopen this project'],
   ['rebuilding','Keep the project open'],['save','File → Save'],
   ['verifying','checking the saved'],['repaired','match the clip details']
  ]){
   state=next;
   await guidance.filter({hasText:message}).waitFor();
   if(next!=='repaired')assert.equal(await page.getByRole('button',{name:'Update Premiere'}).count(),0);
  }
  state='current';
  await guidance.waitFor({state:'hidden'});
  await page.locator('.sync-details > summary').click();
  await page.getByText('Search Bins checked in the saved project').waitFor();
  assert.doesNotMatch(await page.locator('.sync-details').innerText(),/186/);
  state='incomplete';
  await guidance.filter({hasText:'Export diagnostics'}).waitFor();
  assert.equal(await repair.count(),0);
  assert.deepEqual(posts,[{},{cancel:true},{}]);
  assert.deepEqual(errors,[]);
  console.log('Premiere search repair, cancel, dropped response, reload, verification and diagnostics passed.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
