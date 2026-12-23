// Run with Playwright and Chrome after building: node tests/preview-switch.cjs dist
// All requests are intercepted. No camera media or running Library required.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const root=path.resolve(process.argv[2]||'dist');
const assets=['A.OSV','B.MP4','C.OSV'].map((name,i)=>({
  id:'clip'+i,name,relative_path:name,media_url:'/media/'+name,
  duration:22,kind:'video',projection:i===1?undefined:'dji-dual-fisheye',
}));
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
 try{
  const page=await browser.newPage({viewport:{width:1400,height:900}});
  const errors=[],media=[];
  page.setDefaultTimeout(5000);
  page.on('pageerror',e=>errors.push(String(e)));
  await page.route('**/*',route=>{
   const url=new URL(route.request().url());
   const pathname=url.pathname;
   if(pathname==='/api/catalog')return route.fulfill({json:{project:{id:'test'},assets}});
   if(pathname==='/api/shoot')return route.fulfill({status:404});
   if(pathname.startsWith('/api/'))return route.fulfill({json:{}});
   if(pathname.startsWith('/media/')){
    media.push(pathname+url.search);
    if(pathname.endsWith('C.OSV'))return route.fulfill({status:404});
    // Keep both previews pending as the operator switches clips.
    return;
   }
   if(pathname==='/')return route.fulfill({path:path.join(root,'index.html')});
   if(pathname.startsWith('/assets/'))return route.fulfill({path:path.join(root,pathname)});
   return route.abort();
  });
  await page.goto('http://127.0.0.1:9999/',{waitUntil:'domcontentloaded'});
  const detail=page.locator('.detail-panel');
  const select=async index=>{
   await page.locator('.asset-card').filter({hasText:assets[index].name}).click();
   await detail.getByRole('heading',{name:assets[index].name}).waitFor();
   const kinds=await detail.locator('video').evaluateAll(videos=>videos.map(video=>video.closest('.osmo')?'360':'native'));
   assert.deepEqual(kinds,[index===1?'native':'360']);
  };
  await detail.locator('.osmo').waitFor();
  for(let i=0;i<24;i++)await select(i%2===0?1:0);
  await select(2);
  await detail.getByText(/No playable LRF/).waitFor();
  await detail.getByRole('button',{name:'Retry preview'}).click();
  await detail.getByText(/No playable LRF/).waitFor();
  await select(1);
  await detail.getByText(/taking longer/).waitFor({timeout:13000});
  await detail.getByRole('button',{name:'Retry preview'}).click();
  await detail.getByText(/taking longer/).waitFor({state:'hidden'});
  assert(media.includes('/media/B.MP4'));
  assert(media.includes('/media/A.OSV?osmo=proxy'));
  assert(!media.some(url=>url.includes('OSV')&&!url.endsWith('?osmo=proxy')));
  assert.deepEqual(errors,[]);
  console.log('Passed 24 clip switches, missing LRF, slow MP4, retry and route checks');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
