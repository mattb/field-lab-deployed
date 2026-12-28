// Launched by people_stress.py. Ask the parent process to stop/restart the
// actual Library server without changing the project or refreshing Chrome.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { once } = require("node:events");
const responses = require("node:readline").createInterface({ input: process.stdin });
async function server(command) {
  console.log(command);
  assert.equal((await once(responses, "line"))[0], "OK");
}
(async () => {
  const base = process.argv[2];
  assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
  const browser = await chromium.launch({
    channel: "chrome",
    headless: true,
    args: ["--disable-background-networking"],
  });
  const page = await browser.newPage({ viewport: { width: 1600, height: 1100 } });
  page.setDefaultTimeout(8000);
  const errors = [];
  let reads = 0;
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (request) => {
    const u = new URL(request.url());
    if (u.pathname === "/api/people/review") {
      if (!u.search) errors.push("Requested full project review");
      if (u.searchParams.has("content_id")) reads++;
    }
  });
  const cards = page.locator(".asset-card");
  const labels = ".people-review .face-card strong";
  async function verify(filename) {
    const i = Number(filename.slice(5, 9));
    const expected = [
      "Face " + String(i % 400).padStart(3, "0"),
      "Face " + String((i + 1) % 400).padStart(3, "0"),
      "Voice " + String(i % 160).padStart(3, "0"),
    ].sort();
    await page.waitForFunction(
      ({ filename, labels, expected }) => {
        const actual = [...document.querySelectorAll(labels)].map((el) => el.textContent).sort();
        return (
          document.querySelector(".detail-title h2")?.textContent === filename &&
          actual.length === 3 &&
          expected.every((name, i) => actual[i] === name)
        );
      },
      { filename, labels, expected }
    );
  }
  async function choose(i) {
    const card = cards.nth(i);
    const name = (await card.innerText()).match(/Scene\d+.mp4/)[0];
    const t = Date.now();
    await card.click();
    return { name, t };
  }
  try {
    const start = Date.now();
    await page.goto(base, { waitUntil: "domcontentloaded" });
    await cards.first().waitFor();
    console.log("Cards ready", Date.now() - start, "ms", await cards.count());
    const first = await choose(0);
    await page.getByRole("tab", { name: "People" }).click();
    await verify(first.name);
    console.log("First clip", Date.now() - first.t, "ms");
    const samples = [];
    for (let i = 1; i <= 100; i++) {
      if (i === 100) await page.getByText("Show more files", { exact: true }).click();
      const { name, t } = await choose(i);
      await verify(name);
      samples.push(Date.now() - t);
    }
    samples.sort((a, b) => a - b);
    console.log(
      "100 switches ms p50",
      samples[49],
      "p95",
      samples[94],
      "max",
      samples[99],
      "scoped reads",
      reads
    );
    assert.ok(reads >= 101);
    await server("STOP");
    const offline = await choose(101);
    await page.getByText("Reload People", { exact: true }).waitFor({ timeout: 15000 });
    await server("START");
    const resume = Date.now();
    await verify(offline.name);
    await page.getByText("Reload People", { exact: true }).waitFor({ state: "hidden" });
    console.log("Recovered after restart without page reload in", Date.now() - resume, "ms");
    await page.locator(".people-review .face-card").first().click();
    await page.locator(".person-appearance").first().waitFor();
    await page.locator(".review-detail .person-name-picker input").fill("Face 399");
    await page.locator(".person-candidate").filter({ hasText: "Face 399" }).waitFor();
    const matches = page.waitForResponse((r) => r.url().includes("matches=1"));
    await page.getByText("Review matches", { exact: true }).click();
    assert.ok((await matches).ok());
    const review = page.getByText("Review matches", { exact: true });
    await review.click();
    await review.click();
    await page.getByLabel("Compare person").selectOption({ label: "Face 399" });
    await page.locator(".face-comparison h3").filter({ hasText: "Face 399" }).waitFor();
    await choose(102);
    await choose(103);
    await verify((await choose(104)).name);
    assert.equal(await page.locator(".face-comparison").count(), 0);
    await page.locator(".people-review .face-card").filter({ hasText: "Face 104" }).click();
    await page.getByLabel("Person name", { exact: true }).fill("River");
    // Another editor saves a different name while this draft is open.
    const other = await page.evaluate(async () => {
      const data = await (await fetch("/api/people/review?summary=1")).json();
      const person = data.people.find((p) => p.name === "Face 105");
      return (
        await fetch("/api/people/name", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            person_id: person.id,
            name: "Sky",
            base_revision: data.edit_revision,
            baseline: { name: person.name, name_conflict: !!person.name_conflict },
          }),
        })
      ).status;
    });
    assert.equal(other, 200);
    const save = Date.now();
    await page.getByText("Save name", { exact: true }).click();
    await page.getByText("Name saved.", { exact: true }).waitFor();
    await page.locator(labels).filter({ hasText: "River" }).waitFor();
    await page.locator(labels).filter({ hasText: "Sky" }).waitFor();
    console.log("Rename confirmed in", Date.now() - save, "ms");
    assert.deepEqual(errors, []);
  } catch (error) {
    console.error(
      "Page errors",
      errors,
      "preview",
      (
        await page
          .locator(".detail-panel")
          .innerText({ timeout: 1000 })
          .catch(() => "")
      ).slice(0, 600)
    );
    throw error;
  } finally {
    await browser.close();
  }
})().finally(() => responses.close());
