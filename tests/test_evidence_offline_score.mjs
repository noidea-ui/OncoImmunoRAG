import assert from "node:assert/strict";
import {test} from "node:test";
import {spawnSync} from "node:child_process";
import {mkdtempSync,writeFileSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {fileURLToPath} from "node:url";
import {lockPredictions,score,sha256} from "../evaluation/offline_score.mjs";
const bytes=o=>Buffer.from(JSON.stringify(o));
const build=(edit=()=>{})=>{
  const task=(id)=>({id,query_packet_sha256:sha256(Buffer.from(id)),required_scope:["cutoff","cohort","boundary"]});
  const document=(document_id,anchors)=>({document_id,source_snapshot_sha256:sha256(Buffer.from(document_id)),anchors});
  const m={schema:"oe-offline-manifest-v1",benchmark_id:"synthetic-v1",k:2,
    documents:[document("d1",["p1","p2","p3"]),document("d2",["p1"]),document("d3",[])],
    tasks:["hit","mixed","unlisted","no-answer","unresolved","recall-miss","wrong-report"].map(task)};
  const exact={document_id:"d1",trial_id:"t1",report_id:"r1",anchor:"p1",scope:{cutoff:"2025-01-10",cohort:"A",boundary:"one-sided-upper"}};
  const alt={...exact,anchor:"p2",scope:{...exact.scope,cohort:"B"}};
  const row=(id,document_candidates,output)=>({id,document_candidates,output});
  const p={schema:"oe-offline-predictions-v1",run_id:"run-01",rows:[
    row("hit",["d1","d2"],exact),
    row("mixed",["d2","d1"],{...alt,scope:exact.scope}),
    row("unlisted",["d1"],{...exact,anchor:"p-not-approved"}),
    row("no-answer",["d3"],{...exact,document_id:"d3",anchor:null}),
    row("unresolved",["d1"],{...exact,scope:{cohort:null,boundary:null}}),
    row("recall-miss",["d2"],null),
    row("wrong-report",["d1"],{...exact,report_id:"r2",scope:{...exact.scope,boundary:"two-sided"}}),
  ]};
  const k={schema:"oe-offline-key-v1",rows:m.tasks.map(t=>t.id==="no-answer"
    ?{id:t.id,judgement:"unanswerable",targets:[]}
    :t.id==="unresolved"?{id:t.id,judgement:"unresolved",targets:[{...exact,scope:{cutoff:null,cohort:null,boundary:"one-sided-upper"}}]}
    :{id:t.id,judgement:"answerable",targets:t.id==="mixed"?[exact,alt]:[exact]})};
  edit(m,p,k);
  const mb=bytes(m),mh=sha256(mb);
  p.manifest_sha256??=mh;k.manifest_sha256??=mh;
  const pb=bytes(p),kb=bytes(k);
  return [mb,pb,sha256(pb),kb,sha256(kb)];
};
test("distinguishes document retrieval, report, position, exact attribution and unresolved",()=>{
  const args=build(),s=score(...args),m=s.summary;
  assert.deepEqual(lockPredictions(args[0],args[1]),{manifest_sha256:sha256(args[0]),predictions_sha256:args[2],tasks:7});
  assert.deepEqual(m.corpus_document_candidate_recall_at_k,{n:4,d:5,rate:.8});
  assert.deepEqual(m.output_document_coverage,{n:4,d:5,rate:.8});
  assert.deepEqual(m.output_report_coverage,{n:3,d:5,rate:.6});
  assert.deepEqual(m.output_position_coverage,{n:2,d:5,rate:.4});
  assert.deepEqual(m.exact_coverage,{n:1,d:5,rate:.2});
  assert.deepEqual(m.precision_given_scored_emission,{n:1,d:5,rate:.2});
  assert.deepEqual(m.false_emission_unanswerable,{n:1,d:1,rate:1});
  assert.deepEqual(m.emitted_on_unresolved,{n:1,d:1,rate:1});
  assert.deepEqual(m.unapproved_or_unknown_anchor,{n:2,d:6,rate:.333333});
  const by=Object.fromEntries(s.tasks.map(t=>[t.id,t]));
  assert.equal(by.mixed.scope_match_any_target,true);
  assert.equal(by.mixed.position_match,true);
  assert.equal(by.mixed.exact,false);
  assert.equal(by.unlisted.anchor_allowed,false);
  assert.equal(by.unresolved.output_scored,false);
  assert.deepEqual(by.unresolved.scope_audits,[{cutoff:"gold_unknown_prediction_omitted",cohort:"both_unknown",boundary:"prediction_unknown"}]);
  assert.equal(by["wrong-report"].scope_audits[0].boundary,"conflict");
  assert.ok(!JSON.stringify(s).includes("one-sided-upper"));
});
test("known prediction against unknown gold is separate and never scored right",()=>{
  const s=score(...build((_m,p)=>{p.rows[4].output.scope={cutoff:"2025-01-10",cohort:null};}));
  assert.deepEqual(s.tasks[4].scope_audits,[{cutoff:"gold_unknown",cohort:"both_unknown",boundary:"prediction_omitted"}]);
  assert.equal(s.tasks[4].exact,null);
});
test("all-abstention run precision is not applicable",()=>{
  const s=score(...build((_m,p)=>{for(const r of p.rows)r.output=null;}));
  assert.deepEqual(s.summary.precision_given_scored_emission,{n:0,d:0,rate:null});
  assert.deepEqual(s.summary.exact_coverage,{n:0,d:5,rate:0});
  assert.deepEqual(s.summary.abstention_all,{n:7,d:7,rate:1});
  assert.deepEqual(s.summary.corpus_document_candidate_recall_at_k,{n:4,d:5,rate:.8});
});
test("prediction and adjudication files must match the independently recorded byte digests",()=>{
  const args=build();
  const a=[...args];a[1]=Buffer.concat([a[1],Buffer.from("\n")]);assert.throws(()=>score(...a),/predictions bytes/);
  const b=[...args];b[3]=Buffer.concat([b[3],Buffer.from("\n")]);assert.throws(()=>score(...b),/key bytes/);
  assert.throws(()=>score(...build((_m,p)=>{p.manifest_sha256="a".repeat(64);})),/another manifest/);
  assert.throws(()=>score(...build((_m,_p,k)=>{k.manifest_sha256="a".repeat(64);})),/another manifest/);
});
test("rejects duplicated, missing, foreign, over-budget and out-of-candidate inputs",()=>{
  assert.throws(()=>score(...build((_m,p)=>{p.rows[1].id=p.rows[0].id;})),/duplicate task/);
  assert.throws(()=>score(...build((_m,p)=>{p.rows.pop();})),/result count/);
  assert.throws(()=>score(...build((_m,p)=>{p.rows[0].document_candidates=["d1","d4"];})),/candidate outside/);
  assert.throws(()=>score(...build((_m,p)=>{p.rows[0].document_candidates=["d1","d1"];})),/duplicate document candidate/);
  assert.throws(()=>score(...build((_m,p)=>{p.rows[0].document_candidates=["d1","d2","d3"];})),/budget/);
  assert.throws(()=>score(...build((_m,p)=>{p.rows[0].document_candidates=["d2"];})),/not from the locked candidates/);
});
test("rejects unapproved gold anchors and answerable keys with omitted or unknown scope",()=>{
  assert.throws(()=>score(...build((_m,_p,k)=>{k.rows[1].targets[1].anchor="not-approved";})),/gold anchor/);
  assert.throws(()=>score(...build((_m,_p,k)=>{k.rows[0].targets[0].scope.cutoff=null;})),/answerable key requires known fields/);
  assert.throws(()=>score(...build((_m,_p,k)=>{delete k.rows[0].targets[0].scope.cutoff;})),/omits required/);
  assert.throws(()=>score(...build((_m,p)=>{p.rows[0].output.scope.patient_name="not a valid field";})),/undeclared field/);
});

test("CLI can lock without the key, then join independently recorded bytes offline",()=>{
  const [m,p,ph,k,kh]=build();
  const temp=mkdtempSync(join(tmpdir(),"oe-score-test-"));
  const app=fileURLToPath(new URL("../evaluation/offline_score.mjs",import.meta.url));
  const run=(...args)=>spawnSync(process.execPath,[app,...args],{encoding:"utf8",cwd:temp});
  try {
    writeFileSync(join(temp,"m.json"),m);writeFileSync(join(temp,"p.json"),p);
    const lock=run("lock","m.json","p.json");
    assert.equal(lock.status,0,lock.stderr);
    assert.equal(JSON.parse(lock.stdout).predictions_sha256,ph);
    writeFileSync(join(temp,"k.json"),k);
    const result=run("score","m.json","p.json",ph,"k.json",kh);
    assert.equal(result.status,0,result.stderr);
    const out=JSON.parse(result.stdout);
    assert.equal(out.run_id,"run-01");
    assert.deepEqual(out.summary.exact_coverage,{n:1,d:5,rate:.2});
    const rejected=run("score","m.json","p.json",ph,"k.json","0".repeat(64));
    assert.equal(rejected.status,1);
    assert.equal(rejected.stdout,"");
    assert.match(rejected.stderr,/differ from recorded seal/);
  } finally {rmSync(temp,{recursive:true,force:true});}
});
