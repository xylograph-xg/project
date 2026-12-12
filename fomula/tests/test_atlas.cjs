// Run against the built offline page with Playwright and local Chrome.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { resolve } = require("node:path");
const { pathToFileURL } = require("node:url");

async function verify() {
  const folder = resolve(process.argv[1], "../..", process.env.FOMULA_OUT || "../../process/fomula");
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const page = await browser.newPage({ offline:true });
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.setDefaultTimeout(5000);
    await page.goto(pathToFileURL(resolve(folder, "index.html")).href);
    const el = selector => page.locator(selector).first();
    const click = selector => el(selector).click();
    await el("#spaceStats:not(:empty)").waitFor();
    assert.equal(await page.locator("#record .formula").count(), 0);
    await click("#spaceSide .pending-link button");
    assert.equal(await page.locator("#spaceSide .space-node-list button").count(), 60);
    await click('#spaceSide [data-start="60"]');
    await click("#spaceSide .space-node-list button");
    await click("#spaceSide [data-family-of]");
    assert.ok(await el("#familyDetail .variant").isVisible());
    await click("#familyDetail .variant [data-jump]");
    assert.ok(await el("#record .formula").isVisible());
    await el("#query").fill("");
    assert.equal(await page.locator("#record .formula").count(), 12);
    await click('#record [data-offset="12"]');
    const id = await el("#record [data-family-of]").getAttribute("data-family-of");
    const formula = await el("#record .formula").elementHandle();
    await click("#record [data-pick]");
    assert.ok(await formula.evaluate(node => node.isConnected));
    await click("#record [data-family-of]");
    await click(`#familyDetail .variant [data-jump="${id}"]`);
    assert.ok(await el(`#record [data-family-of="${id}"]`).isVisible());
    await click('[data-tab="explore"]');
    assert.match(await el("#preview").textContent(), /本地图谱版本/);
    await click("#selection [data-pick]");
    assert.equal(await el("#basket").textContent(), "0");
    await click('[data-tab="learn"]');
    assert.ok(await el("#routeDetail .katex").isVisible());
    await click("#routeDetail [data-jump]");
    await click("#record [data-family-of]");
    await el("#familyQuery").fill("no-results-0000-test");
    assert.ok(await el("#familyDetail .empty").isVisible());
    await el("#familyQuery").fill("");
    await click("#familyNext");
    await click("#examples summary");
    await click('#graph [data-kind="derived"]');
    assert.ok(await el("#modelDetail .katex").isVisible());
    await click('[data-tab="space"]');
    await el("#spaceQuery").fill("OLED");
    await click("#spaceMatches [data-space-id]");
    assert.deepEqual(errors, []);
    console.log("Offline atlas interactions passed");
  } finally {
    await browser.close();
  }
}

verify().catch(error => { console.error(error); process.exitCode = 1; });
