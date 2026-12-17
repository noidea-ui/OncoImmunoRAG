import assert from "node:assert/strict";
import {createRequire} from "node:module";
import {readFile, readlink} from "node:fs/promises";
import {networkInterfaces} from "node:os";
import {spawn} from "node:child_process";
import {pathToFileURL} from "node:url";
import {resolve} from "node:path";
import {test} from "node:test";

const require = createRequire(import.meta.url);
const catalog = require("../demo/evidence-review/catalog.js");
const app = require("../demo/evidence-review/app.js");

if (process.env.EVIDENCE_NET_HOST) {
  assert.notEqual(await readlink("/proc/self/ns/net"), process.env.EVIDENCE_NET_HOST);
  assert.notEqual(process.getuid(), 0);
  assert.deepEqual(Object.keys(networkInterfaces()), ["lo"]);
}

test("exact structured query separates subgroup and endpoint instead of promoting a near miss", () => {
  const result = app.review(catalog, "synthetic", {
    population: "Marker-positive subgroup", endpoint: "Progression-free survival",
  });
  assert.equal(result.groups.length, 1);
  assert.deepEqual(result.groups[0].entries.map(x => x.row.key), ["demo-a2-marker"]);
  assert.deepEqual(result.groups[0].entries[0].checks.map(x => x.status), ["match", "match"]);
  const miss = app.review(catalog, "synthetic", {
    population: "Marker-positive subgroup", endpoint: "Overall survival",
  });
  assert.equal(miss.locations, 0);
  assert.equal(app.review(catalog, "synthetic", {endpoint: "Progression"}).invalid, true);
  assert.equal(app.review(catalog, "public", {arbitrary: "injected"}).locations, 0);
});

test("exact explicit NCT only groups known trials, not same aliases or unbound records", () => {
  const result = app.review(catalog, "synthetic");
  assert.equal(result.reports, 4);
  assert.equal(result.locations, 5);
  assert.equal(result.groups.length, 2);
  assert.equal(result.groups[0].reports, 2);
  assert.equal(result.groups[0].entries.length, 3);
  assert.deepEqual(result.groups[0].aliases, ["DEMO-A", "Example Study A"]);
  assert.equal(result.unboundReports, 1);
  assert.equal(result.unbound[0].row.alias, "DEMO-A");
  const strict = app.review(catalog, "synthetic", {comparator: "Example comparator B"});
  assert.equal(strict.unknownExcluded, 1);
  assert.equal(strict.mismatchedExcluded, 1);
  assert.equal(strict.unbound.length, 0);
});

test("public sources preserve versions, cutoff, figure and cohort without inventing fields", () => {
  const os = app.review(catalog, "public", {
    condition: "Locally advanced or metastatic urothelial cancer",
    population: "With liver metastases", endpoint: "Overall survival",
  });
  const row = os.groups[0].entries[0].row;
  assert.equal(os.locations, 1);
  assert.equal(row.locator, "Figure 3B");
  assert.equal(row.cutoff, "2023-08-08");
  assert.ok(app.sourceURL(row).startsWith("https://www.sciencedirect.com/"));
  const headToHead = app.review(catalog, "public", {
    population: "Intention-to-treat", endpoint: "Overall survival (interim)",
  });
  assert.equal(headToHead.groups[0].reports, 2);
  const c = app.contrast(...headToHead.groups[0].entries.map(x => x.row));
  assert.equal(c.relation, "same explicit NCT");
  assert.equal(c.details.find(x => x.field === "cutoff").status, "unresolved");
  assert.equal(c.details.find(x => x.field === "locator").status, "different");
});

test("compares separate and unresolved identities, and does not retain literal searches", () => {
  const d = catalog.synthetic;
  assert.equal(app.contrast(d[0], d[3]).relation, "different explicit NCTs");
  assert.equal(app.contrast(d[0], d[4]).relation, "unresolved");
  const state = app.review(catalog, "synthetic", {population: "Intention-to-treat"}, "FOllow-Up");
  const receipt = app.makeReceipt(catalog, state);
  assert.equal(receipt.literal_search_used, true);
  assert.equal(receipt.literal_search_included, false);
  assert.ok(!JSON.stringify(receipt).includes("FOllow-Up"));
  assert.equal(receipt.locations, 1);
  assert.equal(receipt.families[0].locations[0].location_id, "demo-a2-overall");
  assert.equal(receipt.families[0].locations[0].scope_match[0].status, "match");
  assert.equal(app.sourceURL({...catalog.public[0], url: "https://evil.example/"}), null);
  assert.equal(app.sourceURL({...catalog.public[0], url: "https://www.sciencedirect.com/redirect"}), null);
  assert.equal(app.sourceURL({...catalog.public[0], url: "javascript:alert(1)"}), null);
});

test("static app and data have no network requests, analytics, persistence, or remote assets", async () => {
  const [html, css, js, data] = await Promise.all(["index.html", "styles.css", "app.js", "catalog.js"]
    .map(name => readFile(new URL("../demo/evidence-review/" + name, import.meta.url), "utf8")));
  assert.match(html, /connect-src 'none'/);
  assert.doesNotMatch(html + css, /(?:src|href)\s*=\s*['"]https?:|@import|url\(/i);
  assert.doesNotMatch(js + data, /\b(?:fetch\s*\(|XMLHttpRequest\b|sendBeacon\b|localStorage\b|sessionStorage\b|document\.cookie\b|innerHTML\b)/);
});

if (process.env.EVIDENCE_CHROME) {
  test("headless Chrome offline smoke: render, compare, search, reset, change catalog, mobile width", {timeout: 30000}, async () => {
    const profile = process.env.EVIDENCE_CHROME_PROFILE;
    const child = spawn(process.env.EVIDENCE_CHROME, [
      "--headless", "--no-sandbox", "--disable-gpu", "--disable-background-networking",
      "--disable-sync", "--no-first-run", "--no-default-browser-check",
      "--user-data-dir=" + profile, "--remote-debugging-address=127.0.0.1",
      "--remote-debugging-port=0", "about:blank",
    ], {stdio: ["ignore", "ignore", "pipe"]});
    let startupError = "", socket;
    child.stderr.setEncoding("utf8");
    child.stderr.on("data", chunk => { startupError = (startupError + chunk).slice(-1800); });
    child.on("error", err => { startupError = err.message; });
    const flags = [];
    let nid = 0;
    const pending = new Map();
    function send(method, params = {}, sessionId) {
      return new Promise((resolve, reject) => {
        const id = ++nid;
        const timer = setTimeout(() => { pending.delete(id); reject(Error(method + " timed out")); }, 6000);
        pending.set(id, {resolve, reject, timer});
        socket.send(JSON.stringify({id, method, params, sessionId}));
      });
    }
    try {
      let devtools;
      for (let i = 0; i < 80; i++) {
        const stamp = await readFile(profile + "/DevToolsActivePort", "utf8").catch(() => "");
        const [port, path] = stamp.trim().split("\n");
        if (/^[0-9]{2,5}$/.test(port) && /^\/devtools\/browser\/[0-9a-f-]+$/.test(path)) {
          devtools = "ws://127.0.0.1:" + port + path;
          break;
        }
        if (child.exitCode !== null) break;
        await new Promise(resolve => setTimeout(resolve, 75));
      }
      if (!devtools) throw Error("Chrome did not initialize a loopback socket: " + startupError);
      socket = new WebSocket(devtools);
      await new Promise((resolve, reject) => {
        socket.addEventListener("open", resolve, {once: true});
        socket.addEventListener("error", () => reject(Error("Chrome loopback socket failed")), {once: true});
      });
      socket.addEventListener("message", ({data}) => {
        const event = JSON.parse(data);
        if (event.method === "Runtime.exceptionThrown") flags.push(event.method);
        if (event.method === "Network.requestWillBeSent" && /^https?:/.test(event.params.request.url)) {
          flags.push("remote request");
        }
        const wait = pending.get(event.id);
        if (wait) {
          clearTimeout(wait.timer); pending.delete(event.id);
          if (event.error) wait.reject(Error(event.error.message));
          else wait.resolve(event.result);
        }
      });
      const {targetId} = await send("Target.createTarget", {url: "about:blank"});
      const {sessionId} = await send("Target.attachToTarget", {targetId, flatten: true});
      const cdp = (method, params) => send(method, params, sessionId);
      await cdp("Runtime.enable"); await cdp("Network.enable"); await cdp("Page.enable");
      const url = pathToFileURL(resolve("demo/evidence-review/index.html")).href;
      await cdp("Page.navigate", {url});
      async function evaluate(expression) {
        const answer = await cdp("Runtime.evaluate", {expression, returnByValue: true});
        if (answer.exceptionDetails) throw Error("Browser evaluation failed: " + answer.exceptionDetails.text);
        return answer.result.value;
      }
      for (let i = 0; i < 50; i++) {
        if (await evaluate("!!document.querySelector('[data-location]')")) break;
        await new Promise(resolve => setTimeout(resolve, 70));
      }
      assert.equal(await evaluate("document.querySelectorAll('[data-location]').length"), 5);
      assert.match(await evaluate("document.querySelector('#result-count').textContent"), /4 report.*5 catalog/);
      await evaluate("document.querySelector('[value=demo-a1-overall]').click(); document.querySelector('[value=demo-a2-overall]').click()");
      assert.match(await evaluate("document.querySelector('#compare-content').textContent"), /Same registered trial/);
      await evaluate("document.querySelector('#scope-comparator').value='Example comparator B'; document.querySelector('button[type=submit]').click()");
      assert.match(await evaluate("document.querySelector('#unresolved').textContent"), /1 catalog entry/);
      assert.match(await evaluate("document.querySelector('#unresolved').textContent"), /not contradictory evidence/);
      await evaluate("document.querySelector('#scope-population').value='Marker-positive subgroup';document.querySelector('#scope-endpoint').value='Overall survival';document.querySelector('button[type=submit]').click()");
      assert.match(await evaluate("document.querySelector('.empty').textContent"), /No catalog entries match/);
      await evaluate("document.querySelector('#reset').click(); document.querySelector('input[value=public]').click()");
      assert.equal(await evaluate("document.querySelectorAll('[data-location]').length"), 8);
      assert.equal(await evaluate("document.querySelectorAll('.source-link[rel~=noreferrer]').length"), 8);
      await cdp("Emulation.setDeviceMetricsOverride", {width: 390, height: 844, mobile: true, deviceScaleFactor: 1});
      assert.equal(await evaluate("document.documentElement.scrollWidth <= window.innerWidth"), true);
      assert.deepEqual(flags, []);
    } finally {
      socket?.close();
      child.kill("SIGKILL");
    }
  });
} else {
  console.log("BROWSER_SMOKE not requested for this command");
}
