// Live regression check. Uses Playwright from the same npx cache as verify-live-page.
import assert from "node:assert/strict";
import {existsSync, readdirSync} from "node:fs";
import {join} from "node:path";
import {interpret} from "../web/toys/beastscape/anatomy.mjs";

const cache = join(process.env.HOME, ".npm", "_npx");
const playwright = readdirSync(cache).map(name => join(cache, name, "node_modules/playwright/index.mjs")).find(existsSync);
assert.ok(playwright, "Playwright must be installed in the npx cache");
const {chromium} = await import(playwright);
const url = process.argv[2] || "https://cameronlampley.com/toys/beastscape/";
const screenshots = process.argv[3];
const browser = await chromium.launch({args: ["--enable-unsafe-swiftshader"]});
const errors = [];
const watch = page => page.on("pageerror", error => errors.push(error.message));
const graphOf = page => page.evaluate(() => window.currentGraph);
const ready = page => page.waitForFunction(() => window.currentGraph?.navigationStrategy === "umap");

try {
  const desktop = await browser.newPage({viewport: {width: 1400, height: 1120}, reducedMotion: "reduce"});
  watch(desktop);
  assert.equal((await desktop.goto(url)).status(), 200);
  await ready(desktop);
  await desktop.waitForFunction(() => document.querySelector("#creatureCanvas").dataset.specimen === window.currentGraph.id);
  const graph = await graphOf(desktop);
  const before = JSON.stringify(graph);
  const anatomy = interpret(graph);
  assert.equal(anatomy.parts.length, graph.nodes.length);
  assert.deepEqual(anatomy.connections.map(({a,b}) => ({a,b})), graph.edges.map(({a,b}) => ({a,b})));
  assert.ok(anatomy.parts.every(part => part.position.every(Number.isFinite)));
  assert.equal(JSON.stringify(graph), before);
  assert.equal(graph.atlasId.startsWith("open-ocean"), true);
  assert.equal(graph.anchors.length, 12);

  const viewport = desktop.locator("#creatureViewport");
  if (screenshots) await desktop.screenshot({path: join(screenshots, "beastscape-desktop.png")});
  const box = await viewport.boundingBox();
  const pose = await viewport.screenshot();
  await desktop.mouse.move(box.x + box.width * .5, box.y + box.height * .5);
  await desktop.mouse.down();
  await desktop.mouse.move(box.x + box.width * .66, box.y + box.height * .53, {steps: 6});
  await desktop.mouse.up();
  assert.notDeepEqual(await viewport.screenshot(), pose, "orbit changes the rendered view");
  const orbit = await viewport.screenshot();
  await desktop.mouse.wheel(0, -200);
  assert.notDeepEqual(await viewport.screenshot(), orbit, "zoom changes the rendered view");
  await desktop.locator("#resetCamera").click();
  await desktop.waitForTimeout(120);
  assert.deepEqual(await viewport.screenshot(), pose, "reset restores the default camera");
  await desktop.locator("#creatureMotion").check();
  const still = await viewport.screenshot();
  await desktop.waitForTimeout(350);
  assert.notDeepEqual(await viewport.screenshot(), still, "idle motion changes the rendered pose");

  await desktop.selectOption("#creatureView", "structural");
  assert.equal(await desktop.locator("#skeleton").isVisible(), true);
  await desktop.selectOption("#creatureView", "creature");
  await desktop.reload();
  await ready(desktop);
  assert.deepEqual(interpret(await graphOf(desktop)), anatomy);
  await desktop.waitForFunction(() => !document.querySelector("#enhanceStatus").textContent.startsWith("Checking"));
  console.log("Workbench:", await desktop.locator("#enhanceStatus").textContent());
  await desktop.close();

  const mobile = await browser.newPage({viewport: {width: 375, height: 850}, isMobile: true, hasTouch: true, reducedMotion: "reduce"});
  watch(mobile);
  await mobile.goto(url);
  await ready(mobile);
  await mobile.waitForFunction(() => document.querySelector("#creatureCanvas").dataset.specimen === window.currentGraph.id);
  assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth), 375);
  if (screenshots) await mobile.screenshot({path: join(screenshots, "beastscape-mobile.png")});
  const mobileView = mobile.locator("#creatureViewport");
  const mobilePose = await mobileView.screenshot();
  const rect = await mobileView.boundingBox();
  const cdp = await mobile.context().newCDPSession(mobile);
  const x = Math.round(rect.x + rect.width / 2), y = Math.round(rect.y + rect.height / 2);
  await cdp.send("Input.dispatchTouchEvent", {type: "touchStart", touchPoints: [{x,y}]});
  await cdp.send("Input.dispatchTouchEvent", {type: "touchMove", touchPoints: [{x:x+50,y:y+26}]});
  await cdp.send("Input.dispatchTouchEvent", {type: "touchEnd", touchPoints: []});
  assert.notDeepEqual(await mobileView.screenshot(), mobilePose, "touch drag orbits the creature");
  const touchOrbit = await mobileView.screenshot();
  await cdp.send("Input.dispatchTouchEvent", {type: "touchStart", touchPoints: [{x:x-25,y,id:0},{x:x+25,y,id:1}]});
  await cdp.send("Input.dispatchTouchEvent", {type: "touchMove", touchPoints: [{x:x-57,y,id:0},{x:x+57,y,id:1}]});
  await cdp.send("Input.dispatchTouchEvent", {type: "touchEnd", touchPoints: []});
  assert.notDeepEqual(await mobileView.screenshot(), touchOrbit, "two-finger pinch zooms");
  await mobile.selectOption("#space", "symbiotic-reef");
  await mobile.locator("#a").fill("345");
  await mobile.locator("#labToggle").click();
  await mobile.locator("#labNewExperimentName").fill("Reload test");
  await mobile.locator("#labNewExperiment").click();
  await mobile.locator("#labInspect").click();
  await mobile.locator("#labName").fill("Reef specimen");
  await mobile.locator("#labNotes").fill("Saved before the atlas reloads");
  const exported = mobile.waitForEvent("download");
  await mobile.locator("#exportSpecimen").click();
  assert.match((await exported).suggestedFilename(), /^symbiotic-reef-345-.*\.json$/);

  let releaseAtlas;
  const atlasGate = new Promise(resolve => { releaseAtlas = resolve; });
  await mobile.route("**/umap-atlas.v1.json?*", async route => {
    await atlasGate;
    await route.continue();
  });
  await mobile.reload({waitUntil: "domcontentloaded"});
  await mobile.locator("#labToggle").click();
  assert.equal(await mobile.locator("#labName").inputValue(), "Reef specimen");
  assert.match(await mobile.locator("#labNeighborNote").textContent(), /waiting/);
  const savedURL = mobile.url();
  assert.equal(new URL(savedURL).searchParams.get("a"), "345");
  releaseAtlas();
  await ready(mobile);
  await mobile.waitForFunction(() => document.querySelectorAll("#labNeighbors li").length === 6);
  assert.equal(await mobile.locator("#labNotes").inputValue(), "Saved before the atlas reloads");

  await mobile.unrouteAll();
  await mobile.evaluate(() => {
    const lab = JSON.parse(localStorage.getItem("beastscapeLab.v1"));
    const exp = lab.experiments[0];
    exp.beasts[exp.active_beast_key].generated.atlasId = "retired-atlas-id";
    exp.beasts[exp.active_beast_key].generated.coordinate = null;
    localStorage.setItem("beastscapeLab.v1", JSON.stringify(lab));
  });
  await mobile.route("**/umap-atlas.v1.json?*", route => route.fulfill({json: {spaces: [{}]}}));
  await mobile.reload();
  await mobile.waitForFunction(() => document.querySelector("#mapStatus").textContent.includes("unavailable"));
  assert.equal(mobile.url(), savedURL);
  await mobile.locator("#labToggle").click();
  assert.equal(await mobile.locator("#labName").inputValue(), "Reef specimen");
  assert.match(await mobile.locator("#labNeighborNote").textContent(), /unavailable/);
  assert.equal((await graphOf(mobile)).navigationStrategy, "authored");
  await mobile.unrouteAll();
  await mobile.reload();
  await ready(mobile);
  assert.match(await mobile.locator("#labNeighborNote").textContent(), /unavailable/);

  await mobile.evaluate(() => { Math.random = () => 0; });
  await mobile.locator("#randomSpecimen").click();
  const discovered = await graphOf(mobile);
  assert.equal(discovered.beastscapeId, "symbiotic-reef");
  assert.equal(discovered.navigationStrategy, "umap");
  assert.equal(discovered.anchors.length, 12);
  const savedCoordinates = new URL(savedURL).searchParams;
  assert.notDeepEqual(discovered.navigationCoordinate, ["a", "b", "c"].map(key => Number(savedCoordinates.get(key)) / 1000));

  await mobile.close();

  const fallback = await browser.newPage();
  watch(fallback);
  await fallback.addInitScript(() => {
    const getContext = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (kind, ...args) {
      return kind.startsWith("webgl") ? null : getContext.call(this, kind, ...args);
    };
  });
  await fallback.goto(url);
  await ready(fallback);
  await fallback.waitForFunction(() => document.querySelector("#creatureView").value === "fallback");
  assert.equal(await fallback.locator("#organism").isVisible(), true);
  await fallback.selectOption("#creatureView", "structural");
  assert.equal(await fallback.locator("#skeleton").isVisible(), true);
  assert.deepEqual(errors, []);
  console.log("Passed live atlas, old Lab reload, malformed data, JSON export, deterministic anatomy, desktop orbit/zoom, mobile touch, idle motion, and 2D fallback.");
} finally {
  await browser.close();
}
