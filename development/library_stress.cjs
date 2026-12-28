const { chromium } = require("playwright");
const assert = require("assert/strict");
(async () => {
  assert.match(process.argv[2], /^http:\/\/127\.0\.0\.1:\d+$/);
  const browser = await chromium.launch({
    channel: "chrome",
    headless: true,
    args: ["--disk-cache-size=1", "--disable-background-networking"],
  });
  const page = await browser.newPage({
    viewport: { width: 1600, height: 1100 },
  });
  const txt = (text) => page.getByText(text, { exact: true }),
    click = async (text) => txt(text).click();
  page.setDefaultTimeout(4000);
  page.on("console",m=>{if(m.type()==="error" && /TypeError/.test(m.text()))console.log(m.text().slice(0,1100));});
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.stack));
  page.on("response", (r) => {
    // Single-project servers answer the optional multi-volume probe with 404.
    if (r.status() === 404 && new URL(r.url()).pathname === "/api/shoot") return;
    if (r.status() >= 400) errors.push([r.url(), r.status()]);
  });
  try {
    let lost = true,
      requests = [];
    await page.route("**/api/annotation", async (r) => {
      requests.push(r.request().postDataJSON());
      if (lost) {
        lost = false;
        let posted = await r.fetch();
        assert.equal(posted.status(), 200);
        return r.abort();
      }
      return r.continue();
    });
    // A wedged model or progress reporter must not prevent browsing or notes.
    let probes=0;
    for (const name of ['readiness','status','catalog']) {
      await page.route('**/api/'+name, async route => {
        probes++;
        await new Promise(resolve=>setTimeout(resolve,6000));
        await route.abort().catch(()=>{});
      });
    }
    let t = Date.now();
    await page.goto(process.argv[2], { waitUntil: "domcontentloaded" });
    const cards = page.locator(".asset-card");
    await cards.first().waitFor();
    console.log("cards ready", Date.now() - t, await cards.count());
    await page.locator('.nav-root').filter({hasText:'Files (1939)'}).waitFor();
    assert.ok(probes>=3);
    let times = [];
    for (let i = 0; i < Number(process.env.SWITCHES || 64); i++) {
      t = Date.now();
      let old = await page
        .locator("video")
        .evaluate((v) => v.getAttribute("src"));
      await cards.nth(1 + (i % 60)).click();
      await page.waitForFunction((old) => {
        let v = document.querySelector("video");
        return v && v.readyState >= 2 && v.getAttribute("src") !== old;
      }, old);
      await page.locator("video").evaluate(async (v) => {
        v.muted = true;
        await v.play();
        v.currentTime = 4;
        await new Promise((r) =>
          v.addEventListener("seeked", r, { once: true })
        );
        v.pause();
        if (v.currentTime < 3) throw Error("Seek failed");
      });
      times.push(Date.now() - t);
    }
    console.log(
      "Switches",
      times.length,
      "median + max",
      times.sort((a, b) => a - b)[times.length >> 1],
      Math.max(...times)
    );
    await cards.first().click();
    await click("Notes");
    await page.locator("textarea").first().fill("Fish under ice");
    // Leave immediately. Drop the first successful response and ensure
    // autosave replays the same idempotent request without operator input.
    await cards.nth(1).click();
    await page.waitForResponse(r => new URL(r.url()).pathname === '/api/annotation' && r.ok());
    assert.deepEqual(requests[0], requests[1]);
    assert.equal(requests.length, 2);
    await cards.first().click();
    const saved = page.locator('.metadata-panel article textarea');
    await saved.waitFor();
    assert.equal(await saved.inputValue(), 'Fish under ice');
    const updated = page.waitForResponse(r=>new URL(r.url()).pathname === '/api/annotation/update' && r.ok());
    await saved.fill('Fish under ice at dusk');
    await updated;
    await txt("Saved").waitFor();
    console.log("automatic save, navigation, lost acknowledgement and edit passed");
    await click("Apply tags and notes to following clips");
    await page.locator(".clip-picker input").first().click();
    await page
      .locator(".clip-picker input")
      .nth(8)
      .click({ modifiers: ["Shift"] });
    // The blur save may finish after Apply. The batch must include the new tag.
    let committed=false, copiedAfterSave=false;
    await page.route("**/api/asset-tags", async route=>{
      if(route.request().method()!=='POST')return route.continue();
      await new Promise(resolve=>setTimeout(resolve,350));
      const response=await route.fetch();
      committed=response.ok();
      return route.fulfill({response});
    });
    await page.route("**/api/metadata/copy",route=>{
      copiedAfterSave=committed;
      return route.continue();
    });
    await page.getByPlaceholder('Add tags').fill("New underwater tag");
    await click("Apply to 9 selected clips");
    await txt("Updated 9 clips").waitFor();
    assert.ok(copiedAfterSave,'Apply raced the tag commit');
    await click("Undo copy to 9 clips");
    await txt("Copy undone").waitFor();
    console.log("copy undo passed");
    const inputTags=page.getByPlaceholder('Add tags');
    const chip=name=>page.locator('.react-tags__tag').filter({hasText:name});
    await cards.nth(1).click();
    await inputTags.fill("Station");
    await inputTags.press("Enter");
    await page.locator('.asset-tags-status').getByText('Saved').waitFor();
    await click("Apply tags and notes to following clips");
    for(const i of [0,1])await page.locator(".clip-picker input").nth(i).check();
    await click("Apply to 2 selected clips");
    await txt("Updated 2 clips").waitFor();
    await page.getByRole('button',{name:/Copy tags and notes from/}).click();
    await txt("Updated 1 clip").waitFor();
    await click("Transcript");
    await click("Notes");
    await click("Undo copy to this clip");
    await txt("Copy undone").waitFor();
    await chip("Station").waitFor();
    await chip("New underwater tag").waitFor({state:"detached"});
    await saved.waitFor({state:'detached'});
    for(const i of [2,3]){
      await cards.nth(i).click();
      await chip('Station').waitFor();
    }
    console.log("Undo after tab change preserved the previous batch");
    // Hold a tag response after the server has saved it. Reverse the edit,
    // leave the clip, and return before the first response is acknowledged.
    await cards.nth(4).click();
    let releaseTag,committedTag;
    const held=new Promise(resolve=>{releaseTag=resolve;});
    const persisted=new Promise(resolve=>{committedTag=resolve;});
    const edits=[];
    await page.route("**/api/asset-tags",async route=>{
      const body=route.request().postDataJSON();
      edits.push(body.tags);
      const response=await route.fetch();
      if(edits.length===1){committedTag();await held;}
      return route.fulfill({response});
    });
    await inputTags.fill('Mistake');
    await inputTags.press('Enter');
    await persisted;
    await chip('Mistake').click();
    await cards.nth(5).click();
    await cards.nth(4).click();
    const removal=page.waitForResponse(r=>r.url().endsWith('/api/asset-tags') && r.request().method()==='POST' && !r.request().postDataJSON().tags.length && r.ok());
    releaseTag();
    await removal;
    await inputTags.waitFor();
    assert.deepEqual(edits,[['Mistake'],[]]);
    await chip('Other ingest').waitFor();
    assert.equal(await chip('Mistake').count(),0);
    assert.equal(await page.locator('.asset-tags-error').count(),0);
    await page.unroute("**/api/asset-tags");
    console.log("Rapid tag reversal persisted while navigating away and back");
    await cards.first().click();
    await saved.waitFor();
    assert.equal(await saved.inputValue(), "Fish under ice at dusk");
    await page.reload();
    await click("Notes");
    await saved.waitFor();
    assert.equal(await saved.inputValue(), "Fish under ice at dusk");
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      click("Export diagnostics"),
    ]);
    const report = require("node:fs").readFileSync(
      await download.path(),
      "utf8"
    );
    assert.ok(JSON.parse(report).recent_requests.length);
    assert.doesNotMatch(
      report,
      /Fish under ice|Fish test caption|Card-000|DCIM|\.MP4/
    );
    const person={id:'human_demo',name:'',notes:'',aliases:[],members:[],face_samples:[],voice_samples:[],appearances:[]};
    let acknowledge, dropped=false, readsFail=false, writes=0;
    const gate=new Promise(resolve=>{acknowledge=resolve;});
    const reviewPattern=/\/api\/people\/review(?:\?|$)/;
    await page.route(reviewPattern,r=>{
      const params=new URL(r.request().url()).searchParams;
      assert.ok(params.has('person_id')||params.get('summary')==='1');
      return readsFail?r.abort():r.fulfill({json:{summary:!params.has('person_id'),people:[person],candidates:[],history:[],edit_revision:1}});
    });
    await page.route('**/api/people/name',async r=>{
      await gate;
      writes++;
      assert.deepEqual(r.request().postDataJSON().baseline,{name:person.name,name_conflict:false});
      if(writes===3)return r.abort();
      person.name=r.request().postDataJSON().name;
      if(dropped)return r.abort();
      await r.fulfill({json:{person_id:person.id}});
    });
    await page.locator('.nav-root').filter({hasText:'People'}).click();
    await page.locator('.people-review .face-card').first().click();
    const input=page.getByRole('combobox',{name:'Person name'});
    await input.fill('Example');
    await click('Save name');
    await txt('Saving…').waitFor();
    await txt('Still saving… Keep this page open.').waitFor({timeout:6500});
    readsFail=true;
    acknowledge();
    await txt('Name saved.').waitFor();
    readsFail=false;
    await txt('Reload People').waitFor({state:'hidden',timeout:8000});
    await input.fill('Updated');
    assert.equal(await txt('Name saved.').count(),0);
    dropped=true;
    await click('Save name');
    await txt('Name saved.').waitFor();
    await page.locator('.face-card').filter({hasText:'Updated'}).waitFor();
    assert.equal(writes,2);
    await input.fill('Draft');
    await click('Save name');
    await txt('Your entry is still here. Check it before saving again.').waitFor();
    assert.equal(await input.inputValue(),'Draft');
    assert.equal(writes,3);
    await click('Save name');
    await txt('Name saved.').waitFor();
    assert.equal(writes,4);
    await page.unroute('**/api/people/name');
    await page.unroute(reviewPattern);
    await page.locator('.nav-root').filter({hasText:'Files'}).click();
    console.log('slow name save, failed list refresh and lost acknowledgement passed');
    await page.getByRole('button',{name:'Expand 20261212'}).click();
    await page.getByRole('button',{name:'Expand Card-095'}).click();
    await page.getByRole('button',{name:'Expand DCIM'}).click();
    await page.locator('.nav-file').filter({hasText:'F095-019.MP4'}).click();
    await click('2 locations');
    const locations=await page.locator('.clip-locations').innerText();
    assert.match(locations,/F095-019.MP4/);
    assert.match(locations,/F096-019.MP4/);
    console.log('stalled probes, single clip and both physical locations passed');
    // Simulate browser drafts from the second path before hashing finished.
    await page.evaluate(([project,alias])=>{
      localStorage.setItem(JSON.stringify(['field-lab-note',project,'',alias])+':new',
        JSON.stringify({text:'Stranded draft',tags:'',start:'1',end:'',dirty:true}));
      localStorage.setItem('fieldlab:asset-tags-draft:v1:'+JSON.stringify([project,alias]),
        JSON.stringify({value:'Recovered tag',revision:0}));
    },process.argv.slice(3,5));
    // Seven eligible copies spread across what previously took three pages.
    const groups = Array.from({length:67}, (_,i) => ({
      digest:String(i), keep:'a'+i, size:7173000000,
      copies:[{asset:'a'+i,path:'first/'+i,size:7173000000,available:true,delete:false},
              {asset:'b'+i,path:'repeat/'+i,size:7173000000,delete:i%10===0,premiere:true,available:i%10===0}]
    }));
    const fixture = r=>r.fulfill({json:{groups,paired:true,waiting_for_sync:'queued',checking:56,history:[],unresolved:0}});
    await page.route('**/api/duplicates',fixture);
    await click("Duplicates");
    await txt("Delete 7 duplicates permanently · Free 50.21 GB").waitFor();
    const deleteButton=page.getByRole('button',{name:/Delete 7 duplicates/});
    await page.getByText(/You can delete copies with Premiere closed/).waitFor();
    assert.equal(await deleteButton.isEnabled(),true);
    assert.deepEqual(await page.locator('.duplicate-plan tbody td:first-child .duplicate-path').allTextContents(),
      [0,10,20,30,40,50,60].map(i=>'repeat/'+i));
    assert.deepEqual(await page.locator('.duplicate-plan tbody td:nth-child(2) .duplicate-path').allTextContents(),
      [0,10,20,30,40,50,60].map(i=>'first/'+i));
    assert.doesNotMatch(await page.locator('.duplicate-review').innerText(), /repeat\/11\b/);
    await page.unroute('**/api/duplicates',fixture);
    await page.reload();
    await click("Duplicates");
    await page.getByRole('button',{name:/^Compare /}).click();
    const preview=page.locator('.duplicate-comparison video');
    const keeperUrl=await preview.getAttribute('src');
    await click('Later copy');
    const copyUrl=await preview.getAttribute('src');
    assert.ok(keeperUrl && copyUrl && keeperUrl!==copyUrl);
    await page.getByRole("button", {name: /Delete 1 duplicate permanently/}).click();
    await page.getByText(/^Deleted 1 duplicate\. Freed /).waitFor();
    await page.reload();
    await page.getByRole('button',{name:'Expand 20261212'}).click();
    await page.getByRole('button',{name:'Expand Card-095'}).click();
    await page.getByRole('button',{name:'Expand DCIM'}).click();
    await page.locator('.nav-file').filter({hasText:'F095-019.MP4'}).click();
    await click("Notes");
    await page.waitForFunction(()=>[...document.querySelectorAll('textarea')].some(t=>t.value==='Stranded draft'));
    await page.locator('.asset-tags').getByText('Recovered tag',{exact:true}).first().waitFor();
    console.log('recovered notes and tags from deleted location');
    assert.deepEqual(errors, []);
    console.log("permanent cleanup passed");
  } catch (e) {
    console.error(errors);
    console.log((await page.locator("body").innerText()).slice(-700));
    throw e;
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
