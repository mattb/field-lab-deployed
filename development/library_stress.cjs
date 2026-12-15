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
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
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
    await click("Apply to 9 selected clips");
    await txt("Updated 9 clips").waitFor();
    await click("Undo last copy");
    await txt("Copy undone").waitFor();
    console.log("copy undo passed");
    await cards.nth(1).click();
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
    await page.getByRole('button',{name:'Expand 20261212'}).click();
    await page.getByRole('button',{name:'Expand Card-095'}).click();
    await page.getByRole('button',{name:'Expand DCIM'}).click();
    await page.locator('.nav-file').filter({hasText:'F095-019.MP4'}).click();
    await click('2 locations');
    const locations=await page.locator('.clip-locations').innerText();
    assert.match(locations,/F095-019.MP4/);
    assert.match(locations,/F096-019.MP4/);
    console.log('stalled probes, single clip and both physical locations passed');
    await click("Duplicates");
    await page.getByRole("button", {name: /Delete 1 duplicate permanently/}).click();
    await txt("Deleted 1 duplicate.").waitFor();
    assert.deepEqual(errors, []);
    console.log("permanent cleanup passed");
  } catch (e) {
    console.log((await page.locator("body").innerText()).slice(-700));
    throw e;
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
