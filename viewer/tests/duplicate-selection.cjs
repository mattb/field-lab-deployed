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
    let revision=1,groups=Array.from({length:110},(_,i)=>pair(i));
    await page.route('**/*',route=>{
      const request=route.request(), name=new URL(request.url()).pathname;
      if(name==='/api/catalog') {
        const etag='"revision-'+revision+'"';
        if(request.headers()['if-none-match']===etag)return route.fulfill({status:304});
        const assets=groups.flatMap(group=>group.copies.map(c=>({
          id:c.asset,name:path.basename(c.path),relative_path:c.path,media_url:'/media/'+c.path,kind:'video',duration:5
        })));
        return route.fulfill({headers:{ETag:etag},json:{project:{id:'test'},catalog_revision:revision,assets}});
      }
      if(name==='/api/duplicates') {
        let removed;
        if(request.method()==='POST') {
          const body=request.postDataJSON();
          posts.push(body);
          const ids=new Set(body.selected);
          groups=groups.filter(group=>!ids.has(group.copies[1].asset));
          removed=ids.size;
          revision++;
        }
        return route.fulfill({json:{project:'test',token:'token',plan:'plan-'+revision,
          groups,history:[],checking:0,unresolved:0,removed}});
      }
      if(name==='/api/shoot')return route.fulfill({status:404});
      if(name.startsWith('/api/'))return route.fulfill({json:{}});
      if(name==='/')return route.fulfill({path:path.join(root,'index.html')});
      if(name.startsWith('/assets/'))return route.fulfill({path:path.join(root,name)});
      return route.abort();
    });
    await page.goto('http://127.0.0.1:9999/',{waitUntil:'domcontentloaded'});
    await page.getByText('Duplicates',{exact:true}).first().click();
    const panel=page.locator('.duplicate-review');
    const boxes=panel.locator('tbody input[type=checkbox]');
    const row=i=>panel.locator('tbody tr').filter({hasText:'day-two/'+i+'.MP4'}).getByRole('checkbox');
    const selected=()=>panel.locator('tbody input[type=checkbox]:checked').count();
    const remove=panel.getByRole('button',{name:/^Delete\b/});
    const button=name=>panel.getByRole('button',{name,exact:true});
    await boxes.nth(109).waitFor();
    assert.equal(await selected(),110);
    await button('Deselect all').click();
    assert.equal(await selected(),0);
    assert(await remove.isDisabled());
    await button('Select all').click();
    for(const i of [0,57,109])await row(i).uncheck();
    assert.equal(await selected(),107);
    assert.match(await remove.innerText(),/107.*5\.94 GB/);
    await button('Deselect all').click();
    for(const i of [1,55,108])await row(i).check();
    assert.match(await remove.innerText(),/3 duplicates.*167\.00 MB/);
    // Reorder every pair and introduce a newly available copy while reviewing.
    groups=[pair(110),...groups.reverse()];
    revision++;
    await page.locator('.topbar .refresh').click();
    await row(110).waitFor();
    assert.equal(await selected(),3);
    for(const i of [1,55,108])assert(await row(i).isChecked());
    assert.deepEqual(posts,[]);
    await remove.click();
    await row(1).waitFor({state:'detached'});
    assert.equal(posts.length,1);
    assert.equal(posts[0].action,'delete_selected');
    assert.equal(posts[0].plan,'plan-2');
    assert.equal(posts[0].project,'test');
    assert.deepEqual([...posts[0].selected].sort(),['later-1','later-108','later-55']);
    assert.equal(await boxes.count(),108);
    assert.equal(await selected(),0);
    assert(await remove.isDisabled());
    assert.deepEqual(errors,[]);
    console.log('Passed 110 pairs, bulk toggles, exclusions, live totals, reordered refresh and exact selected IDs.');
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
