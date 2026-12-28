// Run after building, with Playwright available: node tests/tag-navigation.cjs dist
// Intercept every request. Only the in-memory project can be changed.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const root=path.resolve(process.argv[2]||'dist');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
 try{
  const page=await browser.newPage();
  page.setDefaultTimeout(4500);
  const errors=[],actions=[];
  let acknowledge,browseGate;
  const gate=new Promise(resolve=>{acknowledge=resolve;});
  page.on('pageerror',e=>errors.push(String(e)));
  const assets=['a','b'].map(id=>({id,name:id+'.mp4',content_id:id.repeat(64),kind:'video',media_url:'/media/'+id,relative_path:'day/'+id+'.mp4',duration:5}));
  let state={tags:[{id:'1',name:'Shork',contents:[assets[0].content_id]},{id:'2',name:'Fish',contents:[]}],tag_groups:[],tag_revision:0};
  let before,last,lost=false;
  await page.route('**/*',route=>{
   const request=route.request(),name=new URL(request.url()).pathname;
   if(name==='/api/shoot')return route.fulfill({status:404});
   if(name==='/api/catalog')return route.fulfill({json:{project:{id:'test'},assets,catalog_revision:1}});
   if(name==='/api/browse')return Promise.resolve(browseGate).then(()=>route.fulfill({json:state}));
   if(name==='/api/asset-tags'&&request.method()==='POST'){
    const body=request.postDataJSON();
    assert.deepEqual(body.tags,['Shork']);
    assert.equal(body.base_tag_revision,state.tag_revision);
    return gate.then(()=>route.fulfill({json:{vocabulary:state.tags,tags:[state.tags[0]],tag_revision:state.tag_revision,revision:2}}));
   }
   if(name==='/api/asset-tags')return route.fulfill({json:{vocabulary:state.tags,tags:state.tags.filter(t=>t.contents.includes(new URL(request.url()).searchParams.get('content_id'))),tag_revision:state.tag_revision,revision:1}});
   if(name==='/api/tags/manage'){
    const body=request.postDataJSON();
    if(body.request_id===last?.request_id)return route.fulfill({json:last});
    assert.equal(body.base_revision,state.tag_revision);
    const revision=state.tag_revision+1;
    const tag=state.tags.find(t=>t.id===body.tag_id);
    const group=state.tag_groups.find(g=>g.id===body.group_id);
    actions.push(body.action);
    if(body.action!=='undo')before=structuredClone(state);
    switch(body.action){
     case 'organize':
      assert.deepEqual([...body.tag_ids].sort(),['1','2']);
      state.tag_groups=[{id:'batch',name:body.name}];
      state.tags.forEach(t=>{t.group_id='batch';t.group_name=body.name;});
      break;
     case 'create_group':state.tag_groups=[{id:'group',name:body.name}];break;
     case 'move':tag.group_id=body.group_id;tag.group_name=group?.name;break;
     case 'rename':tag.name=body.name;break;
     case 'rename_group':group.name=body.name;break;
     case 'delete_group':state.tag_groups=[];break;
     case 'merge':state.tags.find(t=>t.id===body.target_id).contents.push(...tag.contents);
     case 'delete':state.tags=state.tags.filter(t=>t!==tag);break;
     case 'undo':assert.equal(body.event_id,last.event_id);state=before;break;
     default:throw Error(body.action);
    }
    state.tag_revision=revision;
    last={saved:true,request_id:body.request_id,tag_revision:revision,event_id:'op'+revision};
    if(body.action==='delete'&&!lost){lost=true;return route.abort();}
    return route.fulfill({json:last});
   }
   if(name.startsWith('/api/'))return route.fulfill({json:{}});
   if(name==='/')return route.fulfill({path:path.join(root,'index.html')});
   if(name.startsWith('/assets/'))return route.fulfill({path:path.join(root,name)});
   return route.abort();
  });
  await page.goto('http://127.0.0.1:9999/',{waitUntil:'domcontentloaded'});
  const button=name=>page.getByRole('button',{name,exact:true});
  const dialog=page.locator('.tag-actions');
  const enter=async text=>{await dialog.locator('input').fill(text);await dialog.locator('input').press('Enter');};
  const manage=async(label,action)=>{await button('Manage '+label).click();await dialog.getByText(action,{exact:false}).click();};
  await button('New tag group').click();
  await enter('Animals');
  await button('Manage group Animals').waitFor();
  const shark=page.locator('.tag-row').filter({hasText:'Shork'});
  await shark.dragTo(button('Manage group Animals'));
  await page.locator('.tag-group').filter({hasText:'Animals'}).locator('.tag-row').waitFor();
  await page.locator('.asset-card').nth(1).click();
  const input=page.locator('.asset-tags input');
  // A transposition needs an explicit choice, even when the editor
  // types several entries quickly and then switches clips.
  await input.fill('Shrok');
  const choices=page.locator('.asset-tags [role=option]');
  assert.match(await choices.first().innerText(),/Shork/);
  assert.match(await choices.last().innerText(),/Create.*Shrok/);
  await input.press('Enter');
  await input.pressSequentially('Fihs,');
  assert.equal(await input.inputValue(),'Shrok, Fihs, ');
  await page.locator('.asset-card').first().click();
  await page.locator('.asset-card').nth(1).click();
  await page.locator('.asset-tags input:enabled').waitFor();
  await page.waitForFunction(()=>document.querySelector('.asset-tags input')?.value==='Shrok, Fihs');
  assert.equal(await input.inputValue(),'Shrok, Fihs');
  await input.fill('Sho');
  await page.locator('.tag-option-group').filter({hasText:'Animals'}).waitFor();
  // Exact matches should show just the existing tag with its group.
  for(const query of ['Shork','shork',' SHORK ']){
   await input.fill(query);
   const options=page.locator('.asset-tags [role=option]');
   assert.equal(await options.count(),1);
   assert.equal(await options.locator('.tag-option-group').innerText(),'Animals');
   assert.doesNotMatch(await options.innerText(),/Add "/);
  }
  await input.press('Enter');
  await page.locator('.asset-tags-status').filter({hasText:'Saving…'}).waitFor();
  assert.equal(await button('Save tags').count(),0);
  acknowledge();
  await page.locator('.asset-tags-status').filter({hasText:'Saved'}).waitFor();
  await manage('tag Shork','Rename');
  await enter('Shark');
  await manage('tag Shark','Move to group…');
  await dialog.locator('select').selectOption('');
  await button('Move').click();
  await page.locator('.tag-group').filter({hasText:'Ungrouped'}).getByText('Shark').waitFor();
  await manage('tag Shark','Merge into…');
  await dialog.locator('select').selectOption('2');
  await button('Merge').click();
  await button('Manage tag Shark').waitFor({state:'hidden'});
  await button('Undo').click();
  await manage('tag Shark','Delete tag');
  await button('Manage tag Shark').waitFor({state:'hidden'});
  await button('Undo').click();
  await button('Manage tag Shark').waitFor();
  await manage('group Animals','Rename');
  await enter('Team');
  await manage('group Team','Delete group');
  await button('Manage group Team').waitFor({state:'hidden'});
  assert.deepEqual(actions,['create_group','move','rename','move','merge','undo','delete','undo','rename_group','delete_group']);
  await button('Organize').click();
  const find=page.getByLabel('Find tags');
  await page.getByLabel('New group name').fill('Animals');
  await find.fill('Sha');
  await page.getByRole('checkbox',{name:'Shark'}).check();
  await find.fill('Fis');
  await find.press('Enter');
  await button('Deselect Shark').waitFor();
  await page.getByRole('checkbox',{name:'Fish'}).check();
  await button('Create group & move 2 tags').click();
  await page.getByText('All tags are grouped.',{exact:false}).waitFor();
  await button('Undo').click();
  await page.getByRole('checkbox',{name:'Shark'}).waitFor();
  await button('Done').click();
  assert.deepEqual(actions.slice(-2),['organize','undo']);
  await manage('tag Fish','Rename');
  await enter('Shork');
  await button('Possible duplicates (1)').click();
  const review=page.getByRole('dialog',{name:'Possible duplicates'});
  await review.getByText('Ungrouped · 1 file',{exact:true}).waitFor();
  await review.getByText('Ungrouped · 0 files',{exact:true}).waitFor();
  await button('Merge Shork into Shark').waitFor();
  await button('Swap Shork and Shark').click();
  assert.equal(actions.at(-1),'rename');
  let releaseBrowse;
  browseGate=new Promise(resolve=>{releaseBrowse=resolve;});
  const merge=button('Merge Shark into Shork');
  await merge.click();
  await button('Undo').waitFor();
  // The write has returned but a stale pair is still on screen.
  assert(await merge.isDisabled());
  assert(await button('Undo').isEnabled());
  releaseBrowse();
  await review.getByText('No more suggested pairs.').waitFor();
  assert.deepEqual(state.tags.map(t=>t.name),['Shork']);
  assert.deepEqual(state.tags[0].contents,[assets[0].content_id]);
  await button('Undo').click();
  await button('Merge Shork into Shark').waitFor();
  await button('Done').click();
  await button('Manage tag Shark').waitFor();
  assert.deepEqual(actions.slice(-2),['merge','undo']);
  state.tags=Array.from({length:120},(_,i)=>({id:String(i),name:(i%2?'Shark':'Shork')+Math.floor(i/2),contents:[]}));
  state.tag_revision++;
  await page.reload();
  await button('Possible duplicates (60)').click();
  assert.equal(await review.locator('.tag-merge').count(),30);
  await button('Show more pairs (30 of 60 shown)').click();
  assert.equal(await review.locator('.tag-merge').count(),60);
  assert.deepEqual(errors,[]);
  console.log('Tag navigation passed',actions);
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
