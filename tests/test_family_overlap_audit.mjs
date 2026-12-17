import assert from "node:assert/strict";
import {test} from "node:test";
import {spawnSync} from "node:child_process";
import {mkdtempSync,writeFileSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {fileURLToPath} from "node:url";
import {audit} from "../evaluation/family_overlap_audit.mjs";

const asBytes=o=>Buffer.from(JSON.stringify(o));
const nct=(n)=>({kind:"nct",value:"NCT"+String(n).padStart(8,"0")});
const doi=(value)=>({kind:"doi",value});
const pmid=(value)=>({kind:"pmid",value});
const alias=(value,namespace="fictional-lab")=>({kind:"alias",namespace,value});
const code=(value,namespace="fictional-lab")=>({kind:"study_code",namespace,value});
const candidate=(family_id,identifiers,identity="complete")=>({family_id,identifiers,identity});
const row=(record_id,provenance,identifiers)=>({record_id,provenance,identifiers});
const slot=(name,records=[],coverage="complete")=>({name,coverage,snapshot_sha256:coverage==="complete"?"a".repeat(64):null,records});
const m=(families)=>({schema:"oe-overlap-candidates-v1",release_id:"fictional-candidates",families});
const i=(compartments)=>({schema:"oe-overlap-inventory-v1",release_id:"fictional-inventory",compartments});
const run=(families,slots)=>audit(asBytes(m(families)),asBytes(i(slots)));

test("separates direct/connected known exposure, citation-only, unknown, and complete negatives",()=>{
  const results=run([candidate("a",[nct(1),alias("STUDY  ALPHA")]),
    candidate("b",[doi("https://doi.org/10.0000/fake.B")]),candidate("c",[nct(3)]),
    candidate("d",[nct(4)]),candidate("e",[nct(5)])],
  [slot("development",[row("a-used","used",[nct(1)]),row("b-bridge","cited-only",[doi("DOI:10.0000/fake.b"),nct(2)]),
    row("c-cited","cited-only",[nct(3)]),row("e-unknown","unknown",[nct(5)])]),
   slot("index",[row("b-index","indexed",[nct(2)])]),slot("qa",[])]);
  const [a,b,c,d,e]=results.results;
  assert.deepEqual(results.counts,{known_overlap:2,cited_only:1,cannot_rule_out:1,no_known_overlap:1});
  assert.deepEqual(a.known,[{section:"development",record_id:"a-used",provenance:"used",match:"direct",identifier_types:["nct"]}]);
  assert.deepEqual(b.known,[{section:"index",record_id:"b-index",provenance:"indexed",match:"connected",identifier_types:["doi","nct"]}]);
  assert.equal(c.cited_only.length,1);
  assert.equal(d.status,"no_known_overlap");
  assert.equal(e.blockers.matched_unknown_provenance,true);
  assert.equal(results.training_nonexposure_inferred,false);
  assert.ok(!JSON.stringify(results).includes("10.0000"));
  assert.ok(!JSON.stringify(results).includes("NCT00000001"));
});
test("keeps positive and cited matches visible when inventories are incomplete",()=>{
  const out=run([candidate("a",[nct(1)]),candidate("b",[nct(2)]),candidate("c",[],"unknown"),candidate("d",[nct(4)])],
    [slot("development",[row("a-used","used",[nct(1)]),row("b-reference","cited-only",[nct(2)])]),
    slot("index",[row("broken","used",[])])]);
  assert.deepEqual(out.declared_coverage.qa,{declared:"missing",rows:0,unidentified:0,weak_only:0,unknown_provenance:0});
  assert.equal(out.results[0].status,"known_overlap");
  assert.deepEqual(out.results[0].blockers.inventory_incomplete,["index","qa"]);
  assert.equal(out.results[1].status,"cannot_rule_out");
  assert.equal(out.results[1].cited_only.length,1);
  assert.equal(out.results[2].blockers.identity_incomplete,true);
  assert.equal(out.results[3].status,"cannot_rule_out");
});
test("normalizes scoped aliases conservatively and never equates them to study codes",()=>{
  const out=run([candidate("matches",[nct(1),alias(" Alpha   Trial ")]),
    candidate("other-namespace",[nct(2),alias("Alpha Trial","different-lab")]),
    candidate("other-punctuation",[nct(3),alias("Alpha-Trial")]),candidate("other-type",[nct(4),code("Alpha Trial")])],
    [slot("development",[row("alias","used",[alias("alpha trial"),pmid("12345")])]),slot("index"),slot("qa")]);
  assert.deepEqual(out.results.map(x=>x.status),["known_overlap","no_known_overlap","no_known_overlap","no_known_overlap"]);
  assert.deepEqual(out.results[0].known[0].identifier_types,["alias"]);
});
test("conflicting NCTs evict ambiguous bridge while a direct exact NCT still proves overlap",()=>{
  const out=run([candidate("collision",[nct(1),alias("reused")]),candidate("exact",[nct(1)])],
    [slot("development",[row("other-trial","used",[nct(2),alias("reused")])]),
    slot("index",[row("same-trial","indexed",[nct(1)])]),slot("qa")]);
  assert.deepEqual(out.results.map(x=>x.status),["known_overlap","known_overlap"]);
  assert.ok(out.results.every(x=>x.known.length===1&&x.blockers.unresolved_identifier_conflict&&x.ambiguous.length===1));
  assert.equal(out.results[0].known[0].record_id,"same-trial");
  const noExact=run([candidate("collision",[nct(1),alias("reused")])],
    [slot("development",[row("other-trial","used",[nct(2),alias("reused")])]),slot("index"),slot("qa")]);
  assert.equal(noExact.results[0].status,"cannot_rule_out");
  assert.equal(noExact.results[0].known.length,0);
});
test("DOI linked to conflicting registrations is ambiguous, not a clean negative or confirmed family",()=>{
  const out=run([candidate("a",[nct(1),doi("10.0000/fake")])],
    [slot("development",[row("wrong","used",[nct(2),doi("10.0000/fake")])]),slot("index"),slot("qa")]);
  assert.equal(out.results[0].status,"cannot_rule_out");
  assert.deepEqual(out.results[0].ambiguous[0].identifier_types,["doi"]);
});
test("does not call an unidentified or weak-only declared-complete compartment clean",()=>{
  const out=run([candidate("negative",[nct(9)])],
    [slot("development",[row("unbound","used",[alias("unbound")])]),slot("index"),slot("qa")]);
  assert.equal(out.results[0].status,"cannot_rule_out");
  assert.deepEqual(out.results[0].blockers.inventory_incomplete,["development"]);
  assert.equal(out.declared_coverage.development.weak_only,1);
});
test("rejects malformed types, duplicate sections and missing digest on declared complete inventory",()=>{
  const good=[candidate("a",[nct(1)])];
  assert.throws(()=>run([candidate("a",[nct(1),nct(2)])],[]),/multiple NCTs/);
  assert.throws(()=>run([candidate("a",[{kind:"alias",value:"ambiguous"}])],[]),/identifier schema/);
  assert.throws(()=>run(good,[slot("index"),slot("index")]),/duplicated/);
  assert.throws(()=>run(good,[{...slot("index"),snapshot_sha256:null}]),/snapshot digest/);
  assert.throws(()=>run([candidate("a",[doi("https://doi.org/10.0000/fake?extra=1")])],[]),/literal identifier/);
  const a=run([candidate("a",[])],[slot("development"),slot("index"),slot("qa")]);
  assert.equal(a.results[0].status,"cannot_rule_out");
});
test("CLI consumes two separate synthetic manifests without printing raw identifiers",()=>{
  const temp=mkdtempSync(join(tmpdir(),"oe-overlap-test-"));
  const app=fileURLToPath(new URL("../evaluation/family_overlap_audit.mjs",import.meta.url));
  const runArg=(...args)=>spawnSync(process.execPath,[app,...args],{encoding:"utf8",cwd:temp});
  try {
    writeFileSync(join(temp,"candidate.json"),asBytes(m([candidate("test-family",[nct(1)])])));
    writeFileSync(join(temp,"inventory.json"),asBytes(i([slot("development"),slot("index"),slot("qa")])));
    const out=runArg("candidate.json","inventory.json");
    assert.equal(out.status,0,out.stderr);
    assert.equal(JSON.parse(out.stdout).results[0].status,"no_known_overlap");
    assert.ok(!out.stdout.includes("NCT00000001"));
    writeFileSync(join(temp,"inventory.json"),"not JSON + PRIVATE_VALUE");
    const fail=runArg("candidate.json","inventory.json");
    assert.equal(fail.status,1);
    assert.ok(!fail.stderr.includes("PRIVATE_VALUE"));
  } finally {rmSync(temp,{recursive:true,force:true});}
});

test("limits returned paths without hiding total matches",()=>{
  const all=Array.from({length:31},(_,j)=>row("fake-record-"+j,"used",[nct(101)]));
  const result=run([candidate("many",[nct(101)])],[slot("development",all),slot("index"),slot("qa")]).results[0];
  assert.equal(result.known.length,25);
  assert.equal(result.match_counts.known,31);
});
