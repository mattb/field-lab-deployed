// After building, run node tests/duplicate-selection.cjs dist from viewer/.
// All network calls are intercepted, including the simulated delete.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const root=path.resolve(process.argv[2]||'dist');
function pair(i) {
  const size=(i+1)*1e6;
  return {digest:'content-'+i,keep:'original-'+i,size,copies:[
    {asset:'original-'+i,path:'day-one/'+i+'.MP4',size,available:true,delete:false},
    {asset:'later-'+i,path:'day-two/'+i+'.MP4',size,available:true,delete:true},
  ]};
}
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
  try {
    const page=await browser.newPage({viewport:{width:1440,height:900}});
    page.setDefaultTimeout(7000);
    const errors=[],posts=[];
    page.on('pageerror',error=>errors.push(String(error)));
    const redirects=[];
    let finishScan;
    const firstScan=new Promise(resolve=>finishScan=resolve);
    let scans=0;
    let shoot=null,failure=null,waiting="error",revision=1,groups=Array.from({length:110},(_,i)=>pair(i));
    const originals=groups.map(g=>g.copies[0]);
    await page.route('**/*',route=>{
      const request=route.request(), name=new URL(request.url()).pathname;
      if(name==='/api/premiere/status')return route.fulfill({json:{
        paired:true,state:waiting||'saved',native_project_path:'/test/Example.prproj',
        pending:waiting?[{status:waiting,operation_id:'op',message:'Check the project.'}]:[]
      }});
      if(name==='/api/catalog'||name==='/api/shoot/catalog') {
        const etag='"revision-'+revision+'"';
        if(request.headers()['if-none-match']===etag)return route.fulfill({status:304});
        const assets=[...originals,...groups.map(g=>g.copies[1])].map(c=>({
          content_id:path.basename(c.path,'.MP4').padStart(64,'0'),
          id:c.asset,name:path.basename(c.path),relative_path:c.path,media_url:'/media/'+c.path,kind:'video',duration:5
        }));
        return route.fulfill({headers:{ETag:etag},json:{project:{id:'test'},catalog_revision:revision,assets}});
      }
      if(name.endsWith('/api/duplicates')) {
        let removed,freed_bytes;
        if(request.method()==='POST') {
          const body=request.postDataJSON();
          posts.push(body);
          const ids=new Set(body.selected);
          if(failure==='busy'){
            failure=null;
            return route.fulfill({status:409,json:{error:'Finishing an ingest. Please try again.',removed:0,freed_bytes:0}});
          }
          if(failure==='partial'){
            failure=null;
            groups=groups.filter(group=>group.copies[1].asset!=='later-2');
            revision++;
            return route.fulfill({status:409,json:{error:'One clip changed.',removed:1,freed_bytes:3e6}});
          }
          if(failure==='lost'){
            failure=null;
            return route.abort();
          }
          freed_bytes=groups.reduce((sum,g)=>sum+(ids.has(g.copies[1].asset)?g.size:0),0);
          for(const {copies} of groups)if(ids.has(copies[1].asset))redirects.push({path:copies[1].path,keep:copies[0].path});
          groups=groups.filter(group=>!ids.has(group.copies[1].asset));
          removed=ids.size;
          revision++;
        }
        const result={project:'test',token:'token',plan:'plan-'+revision,
          groups,paired:true,redirects,waiting_for_sync:waiting,history:[],checking:0,unresolved:0,removed,freed_bytes};
        if(new URL(request.url()).searchParams.has('disk')){
          const respond=()=>route.fulfill({contentType:'application/x-ndjson',body:JSON.stringify({result})+'\n'});
          if(++scans===1){
            result.groups=[...groups,{...pair(998),category:'preview'}];
            return firstScan.then(respond);
          }
          return respond();
        }
        return route.fulfill({json:result});
      }
      if(name==='/api/shoot')return shoot ? route.fulfill({json:shoot}) : route.fulfill({status:404});
      if(name.startsWith('/api/'))return route.fulfill({json:{}});
      if(name==='/')return route.fulfill({path:path.join(root,'index.html')});
      if(name.startsWith('/assets/'))return route.fulfill({path:path.join(root,name)});
      return route.abort();
    });
    await page.goto('http://127.0.0.1:9999/',{waitUntil:'domcontentloaded'});
    await page.getByText('Duplicates',{exact:true}).first().click();
    const panel=page.locator('.duplicate-review');
    const boxes=panel.locator('table[aria-label="Copies to review"] tbody input[type=checkbox]');
    const row=i=>panel.locator('table[aria-label="Copies to review"] tbody tr').filter({hasText:'day-two/'+i+'.MP4'}).getByRole('checkbox');
    const selected=()=>panel.locator('table[aria-label="Copies to review"] tbody input[type=checkbox]:checked').count();
    const remove=panel.getByRole('button',{name:/^Delete\b/});
    const button=name=>panel.getByRole('button',{name,exact:true});
    await boxes.nth(109).waitFor();
    const totals=page.getByRole('group',{name:'Library video time'});
    await totals.getByText('Unique video 9m 10s',{exact:true}).waitFor();
    await totals.getByText('Including duplicates 18m 20s',{exact:true}).waitFor();
    assert.equal(await selected(),110);
    await button('Deselect all').click();
    assert.equal(await selected(),0);
    assert.equal(await remove.count(),0);
    for(const i of [0,1])await row(i).check();
    // Extra results arriving after an explicit choice must stay unchecked.
    finishScan();
    await row(998).waitFor();
    assert.equal(await selected(),2);
    assert.equal(await row(998).isChecked(),false);
    assert.match(await panel.innerText(),/Premiere closed/);
    assert(await remove.isEnabled());
    await remove.click();
    await row(0).waitFor({state:'detached'});
    assert.deepEqual(posts[0].selected,['later-0','later-1']);
    assert.deepEqual(posts[0].pairs,[0,1].map(i=>({asset:'later-'+i,keep:'original-'+i,keep_path:'day-one/'+i+'.MP4',
      digest:'content-'+i,path:'day-two/'+i+'.MP4',size:(i+1)*1e6})));
    assert.match(await panel.innerText(),/Deleted 2 duplicates. Freed 3.00 MB/);
    await totals.getByText('Including duplicates 18m 10s',{exact:true}).waitFor();
    await totals.getByText('Unique video 9m 10s',{exact:true}).waitFor();
    assert.equal(await boxes.count(),108);
    await panel.locator('summary').first().click();
    assert.match(await panel.locator('details').innerText(),/day-one\/0.MP4/);
    assert.equal(await selected(),0);
    waiting='queued';
    assert.match(await panel.innerText(),/Select a copy below/);
    await button('Select all').click();
    for(const i of [2,57,109])await row(i).uncheck();
    assert.equal(await selected(),105);
    assert.match(await remove.innerText(),/105.*5\.93 GB/);
    await button('Deselect all').click();
    for(const i of [3,55,108])await row(i).check();
    assert.match(await remove.innerText(),/3 duplicates.*169\.00 MB/);
    // Reorder every pair and introduce a newly available copy while reviewing.
    groups=[pair(110),...groups.reverse()];
    revision++;
    await page.locator('.topbar .refresh').click();
    await row(110).waitFor();
    assert.match(await panel.innerText(),/Deleted 2 duplicates/);
    assert.equal(await selected(),3);
    for(const i of [3,55,108])assert(await row(i).isChecked());
    assert.equal(posts.length,1);
    assert.equal(scans,2,'catalog updates should not initiate another drive scan');
    await remove.click();
    await row(3).waitFor({state:'detached'});
    assert.equal(posts.length,2);
    assert.equal(posts[1].action,'delete_selected');
    assert.equal(posts[1].plan,'plan-3');
    assert.equal(posts[1].project,'test');
    assert.deepEqual([...posts[1].selected].sort(),['later-108','later-3','later-55']);
    assert.equal(await boxes.count(),106);
    assert.equal(await selected(),0);
    assert.equal(await remove.count(),0);
    for(const i of [2,4])await row(i).check();
    failure='busy';
    await remove.click();
    await panel.getByText('No copies deleted.').waitFor();
    await remove.waitFor();
    assert.equal(await selected(),2);
    assert.match(await panel.innerText(),/Finishing an ingest/);
    assert.equal(posts.length,3);
    failure='partial';
    await remove.click();
    await row(2).waitFor({state:'detached'});
    assert.equal(await selected(),1);
    assert(await row(4).isChecked());
    assert.match(await panel.innerText(),/Deleted 1 duplicate. Freed 3.00 MB/);
    assert.match(await panel.innerText(),/One clip changed/);
    assert.equal(posts.length,4);
    failure='lost';
    await remove.click();
    await panel.getByText(/couldn’t be confirmed/).waitFor();
    await remove.waitFor();
    assert.equal(await selected(),1);
    assert.equal(posts.length,5);
    await remove.click();
    await row(4).waitFor({state:'detached'});
    assert.deepEqual(posts[5].selected,['later-4']);
    assert.equal(posts.length,6);
    // Temporarily disconnect a drive, then reconnect with a newly added pair.
    shoot={profiles:[{id:'primary',label:'Primary',available:true}]};
    await page.reload({waitUntil:'domcontentloaded'});
    await page.getByText('Duplicates',{exact:true}).first().click();
    await button('Deselect all').click();
    await row(6).check();
    shoot.profiles[0].available=false;
    await page.locator('.topbar .refresh').click();
    await page.getByText(/Choose a connected volume/).waitFor();
    groups=[pair(111),...groups];
    revision++;
    shoot.profiles[0].available=true;
    await page.locator('.topbar .refresh').click();
    await row(111).waitFor();
    assert.equal(await selected(),1);
    assert(await row(6).isChecked());
    assert.equal(posts.length,6);
    assert.deepEqual(errors,[]);
    console.log('Passed 110 pairs, bulk toggles, exclusions, live totals, reordered refresh and exact selected IDs.');
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
