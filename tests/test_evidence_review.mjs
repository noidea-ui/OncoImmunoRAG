import assert from "node:assert/strict";
import {createRequire} from "node:module";
import {readFile, readlink} from "node:fs/promises";
import {networkInterfaces} from "node:os";
import {test} from "node:test";

const require = createRequire(import.meta.url);
const catalog = require("../demo/evidence-review/catalog.js");
const app = require("../demo/evidence-review/app.js");

if (process.env.EVIDENCE_NET_HOST) {
  assert.notEqual(await readlink("/proc/self/ns/net"), process.env.EVIDENCE_NET_HOST);
  assert.notEqual(process.getuid(), 0);
  assert.ok(Object.keys(networkInterfaces()).every(name => name === "lo"));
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

test("selects one exact report version without counting a same-scope follow-up as another trial", () => {
  const criteria = {population: "Intention-to-treat", endpoint: "Overall survival",
    comparator: "Example comparator B", setting: "First-line"};
  const both = app.review(catalog, "synthetic", criteria);
  assert.equal(both.groups.length, 1);
  assert.equal(both.groups[0].reports, 2);
  assert.deepEqual(both.groups[0].entries.map(x => x.row.version),
    ["Synthetic primary report", "Synthetic follow-up report"]);
  const old = app.review(catalog, "synthetic", {...criteria, version: "Synthetic primary report"});
  assert.equal(old.locations, 1);
  assert.equal(old.groups[0].entries[0].row.key, "demo-a1-overall");
  assert.equal(old.groups[0].entries[0].checks.find(c => c.field === "version").status, "match");
  assert.equal(app.review(catalog, "synthetic", {version: "primary"}).invalid, true);
});

test("analysis cutoff rejects different dates and visibly excludes unknown dates", () => {
  const cutoff = app.review(catalog, "synthetic", {cutoff: "2025-08-20"});
  assert.deepEqual(cutoff.groups[0].entries.map(x => x.row.key), ["demo-a2-overall", "demo-a2-marker"]);
  assert.equal(cutoff.groups[0].reports, 1);
  assert.equal(cutoff.unknownExcluded, 1);
  assert.equal(cutoff.mismatchedExcluded, 2);
  assert.equal(cutoff.unbound.length, 0);
  assert.equal(app.review(catalog, "synthetic", {cutoff: "2025-08"}).invalid, true);
  assert.deepEqual(app.options(catalog.public).cutoff, ["2023-08-08"]);
  const pub = app.review(catalog, "public", {cutoff: "2023-08-08"});
  assert.equal(pub.unknownExcluded, 4);
  assert.equal(pub.groups[0].nct, "NCT04223856");
  assert.equal(app.review(catalog, "public", {cutoff: "2025"}).invalid, true);
});

test("receipt records exact chosen report filters and not literal search input", () => {
  const filters = {version: "Synthetic follow-up report", cutoff: "2025-08-20"};
  const scoped = app.review(catalog, "synthetic", filters, " FOLLOW-Up  ");
  const receipt = app.makeReceipt(catalog, scoped);
  assert.deepEqual(receipt.filters, filters);
  assert.equal(receipt.families[0].reports, 1);
  assert.deepEqual(receipt.families[0].locations[0].scope_match,
    [{field: "version", status: "match"}, {field: "cutoff", status: "match"}]);
  assert.equal(receipt.literal_search_used, true);
  assert.equal(receipt.literal_search_included, false);
  assert.ok(!JSON.stringify(receipt).includes(" FOLLOW-Up  "));
});

// Regression fixtures for fixed public metadata. No accuracy or usability claims.
const q = (input,filters={}) => app.review(catalog,"public",filters,"",input);
const keys = state => state.groups.flatMap(g => g.entries.map(x => x.row.key));
test("bilingual guided terms distinguish opposite populations and endpoints", () => {
  for (const [input,key] of [
    ["EV-302 有肝转移 OS","ev302-f3b"], ["EV302 无肝转移 PFS","ev302-f3c"],
    ["NCT04223856 without liver metastases overall survival","ev302-f3d"],
    ["ev302 WITH LIVER METASTASES progression-free survival","ev302-f3a"],
  ]) assert.deepEqual(keys(q(input)),[key]);
  assert.equal(q("CheckMate 274 ITT interim OS").locations,2);
  assert.equal(q("OS",{endpoint:"Progression-free survival (BICR)"}).locations,0);
});
test("bare polarity prompts; unrecognized, conflicting and unsupported negation do not broaden", () => {
  const ambiguous = q("EV-302 肝转移 OS"); assert.equal(ambiguous.locations,0);
  assert.equal(ambiguous.guide.code,"ask_liver");
  assert.deepEqual(keys(q("EV-302 肝转移 OS",{population:"Without liver metastases"})),["ev302-f3d"]);
  for (const input of ["EV-302 not OS","EV-302 OS OSNOT","EV-302 无肺转移 OS","EV-302 OR OS","not without liver metastases","OS PFS","EV-302 CheckMate 274","肝转移 或 无肝转移"]) {
    const s = q(input); assert.notEqual(s.guide.code,"ok"); assert.equal(s.locations,0);
    assert.throws(() => app.makeReceipt(catalog,s));
  }
});
test("dates must be labeled full cutoffs, never inferred from publication year", () => {
  assert.equal(q("EV-302 OS cutoff:2023-08-08").locations,2);
  assert.equal(q("CheckMate 274 OS cutoff:2023-08-08").locations,0);
  for (const term of ["2025","August 2025","2023-08-08","cutoff:2023-02-29","cutoff:2025","published:2023-08-08"])
    assert.notEqual(q("EV-302 "+term).guide.code,"ok");
  const receipt = app.makeReceipt(catalog,q("eV-302 有肝转移 OS 数据截止:2023-08-08"));
  assert.deepEqual(receipt.guided_scope_ids,["ev302","liver_yes","os"]);
  assert.equal(receipt.guided_cutoff,"2023-08-08"); assert.equal(receipt.guided_text_included,false);
  assert.ok(!JSON.stringify(receipt).includes("有肝转移"));
  const absent=app.makeReceipt(catalog,q("cutoff:1985-04-04"));
  assert.equal(absent.guided_cutoff,null); assert.ok(absent.guided_cutoff_not_in_catalog);
  assert.ok(!JSON.stringify(absent).includes("1985-04-04"));
});

test("oversized input fails rather than discarding an unknown tail", () => {
  const state=q("EV-302 OS "+"OS ".repeat(45)+"UNKNOWN");
  assert.equal(state.guide.code,"unsupported"); assert.equal(state.locations,0);
});

test("public navigation is article-level and a panel label never becomes an invented deep link", () => {
  for (const row of catalog.public) {
    const n = app.navigation(row);
    assert.equal(n.href, row.url); assert.equal(n.destination, "article");
    assert.equal(n.nativeFigureVerified, false); assert.ok(!new URL(n.href).hash);
    assert.ok(n.hint.includes(row.locator) && n.hint.includes(row.population) && n.hint.includes(row.endpoint));
  }
  const ev = catalog.public.find(x => x.key === "ev302-f3b");
  assert.equal(app.navigation(ev).figure, "Figure 3");
  assert.equal(app.navigation(ev).locator, "Figure 3B");
  for (const patch of [{doi:"wrong"}, {nct:"NCT02632409"}, {key:"ev302-f3a"},
    {id:"cm274-jco-expanded"}, {locator:"Figure 3D"}, {population:"Without liver metastases"},
    {endpoint:"Progression-free survival (BICR)"}, {url:ev.url+"#fig3"}, {url:catalog.public.at(-1).url}])
    assert.equal(app.navigation({...ev,...patch}), null);
  assert.ok(catalog.synthetic.every(row => app.navigation(row) === null));
  const rr = app.makeReceipt(catalog, app.review(catalog,"public"));
  for (const row of rr.families.flatMap(g => g.locations)) {
    assert.equal(row.destination_level,"article"); assert.equal(row.native_figure_link_verified,false);
  }
});

test("guided results carry honest article-only destination metadata and omit typed text", () => {
  const state=q("EV-302 有肝转移 OS");
  assert.deepEqual(keys(state),["ev302-f3b"]);
  const receipt=app.makeReceipt(catalog,state);
  const [record]=receipt.families[0].locations;
  assert.equal(record.destination_level,"article");
  assert.equal(record.native_figure_link_verified,false);
  assert.equal(record.source_location,"Figure 3B");
  assert.ok(!JSON.stringify(receipt).includes("有肝转移"));
});

test("public known trial with unmatched scope exposes only separate bibliography", () => {
  const state=q("CheckMate 274 PFS");
  assert.equal(state.locations,0);
  assert.equal(state.reports,0);
  assert.deepEqual(state.groups,[]);
  assert.equal(state.related.nct,"NCT02632409");
  assert.deepEqual(state.related.missing,[{field:"endpoint",unrecorded:false}]);
  assert.deepEqual(state.related.reports.map(r=>r.id),["cm274-jco-expanded","cm274-ann-oncol-update"]);
  for (const article of state.related.reports) {
    assert.ok(!new URL(article.href).hash && !ownLocator(article));
  }
  function ownLocator(article) { return Object.hasOwn(article,"locator"); }
  const receipt=app.makeReceipt(catalog,state);
  assert.equal(receipt.locations,0);
  assert.deepEqual(receipt.families,[]);
  assert.ok(!JSON.stringify(receipt).includes("cm274-jco-expanded"));
  assert.equal(q("EV-302 有肝转移 OS").related,null);
  assert.deepEqual(q("CheckMate 274 OS cutoff:2023-08-08").related.missing,[{field:"cutoff",unrecorded:true}]);
  assert.deepEqual(q("EV-302 OS cutoff:2024-08-08").related.missing,[{field:"cutoff",unrecorded:false}]);
  assert.deepEqual(q("EV-302 ITT OS").related.missing,[{field:"population",unrecorded:false}]);
});

test("related bibliography is suppressed for unbound intent, conflict, unknown words, and literal searches", () => {
  for (const input of ["EV-302 肝转移 OS","EV-302 OS PFS","CheckMate 274 unknown PFS","PFS","EV-302"])
    assert.equal(q(input).related,null,input);
  const conflict=q("CheckMate 274 PFS",{endpoint:"Overall survival"});
  assert.equal(conflict.guide.code,"conflict");
  assert.equal(conflict.related,null);
  assert.equal(q("CheckMate 274 PFS",{setting:"First-line"}).related,null);
  assert.equal(app.review(catalog,"public",{},"nonsense","CheckMate 274 PFS").related,null);
  assert.equal(app.review(catalog,"synthetic",{},"","CheckMate 274 PFS").related,null);
  const tampered={...catalog,public:catalog.public.map(r=>({...r,url:r.url+"#untrusted"}))};
  assert.equal(app.review(tampered,"public",{},"","CheckMate 274 PFS").related,null);
});

test("unscoped public results never generate a single-result handoff", () => { assert.equal(app.handoff(catalog,app.review(catalog,"public")),""); });
