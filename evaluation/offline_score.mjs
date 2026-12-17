import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync,readlinkSync,statSync} from "node:fs";
import {networkInterfaces} from "node:os";
import {resolve} from "node:path";
import {fileURLToPath} from "node:url";

const bytesLimit=5_000_000;
const own=(o,k)=>Object.hasOwn(o,k);
const safeId=(v)=>typeof v==="string"&&/^[A-Za-z0-9][A-Za-z0-9._:/-]{0,159}$/.test(v);
const validValue=(v)=>v===null||(typeof v==="string"&&v.length>0&&v.length<=200&&v.trim()===v&&!/[\u0000-\u001f\u007f]/u.test(v));
const validHash=(v)=>typeof v==="string"&&/^[a-f0-9]{64}$/.test(v);
const array=(v,msg)=>{assert.ok(Array.isArray(v),msg);return v;};
const checkId=(v,msg)=>assert.ok(safeId(v),msg);
const checkHash=(v,msg)=>assert.ok(validHash(v),msg);
function record(o,keys,msg) {
  assert.ok(o&&typeof o==="object"&&!Array.isArray(o),msg);
  assert.deepEqual(Object.keys(o).sort(),[...keys].sort(),msg);
}
function distinct(values,msg) {
  assert.equal(new Set(values).size,values.length,msg);
  return values;
}
function index(rows,key,msg) {
  const values=distinct(rows.map(r=>r?.[key]),msg);
  return new Map(values.map((v,i)=>[v,rows[i]]));
}
function fields(o,required,{complete=false,known=false}={}) {
  assert.ok(o&&typeof o==="object"&&!Array.isArray(o),"scope must be an object");
  for(const [k,v] of Object.entries(o)) {
    assert.ok(required.includes(k),"scope has undeclared field");
    assert.ok(validValue(v),"scope must use strings or explicit null");
    if(known) assert.notEqual(v,null,"answerable key requires known fields");
  }
  if(complete) assert.ok(required.every(k=>own(o,k)),"key omits required scope field");
}
function checkTuple(o,task,docs,{kind="output"}={}) {
  record(o,["document_id","trial_id","report_id","anchor","scope"],"source tuple schema");
  checkId(o.document_id,"document ID");
  assert.ok(docs.has(o.document_id),"tuple outside frozen corpus");
  for(const k of ["trial_id","report_id","anchor"]) {
    if(o[k]!==null||kind==="answerable") checkId(o[k],"tuple identity must be a code, or null when allowed");
  }
  if(kind!=="output"&&o.anchor!==null) {
    assert.ok(docs.get(o.document_id).has(o.anchor),"gold anchor outside document whitelist");
  }
  fields(o.scope,task.required_scope,{complete:kind!=="output",known:kind==="answerable"});
}
export function sha256(bytes) {return createHash("sha256").update(bytes).digest("hex");}
function parse(bytes,msg) {
  assert.ok(Buffer.isBuffer(bytes)&&bytes.length<=bytesLimit,msg);
  try {return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));}
  catch {assert.fail("input is not valid UTF-8 JSON");}
}
function baseManifest(bytes) {
  const m=parse(bytes,"manifest bytes");
  record(m,["schema","benchmark_id","k","documents","tasks"],"manifest schema");
  assert.equal(m.schema,"oe-offline-manifest-v1","manifest schema version");
  checkId(m.benchmark_id,"benchmark ID");
  assert.ok(Number.isInteger(m.k)&&m.k>=1&&m.k<=100,"candidate budget range");
  const docs=new Map();
  for(const d of array(m.documents,"documents array")) {
    record(d,["document_id","source_snapshot_sha256","anchors"],"document schema");
    checkId(d.document_id,"document ID");
    checkHash(d.source_snapshot_sha256,"source snapshot digest");
    assert.ok(!docs.has(d.document_id),"duplicate document");
    const a=distinct(array(d.anchors,"anchor whitelist"),"duplicate document anchor");
    for(const id of a) checkId(id,"anchor whitelist code");
    docs.set(d.document_id,new Set(a));
  }
  assert.ok(docs.size>0,"empty corpus");
  const rows=array(m.tasks,"tasks array");
  const tasks=index(rows,"id","duplicate task");
  assert.ok(tasks.size>0,"empty tasks");
  for(const t of tasks.values()) {
    record(t,["id","query_packet_sha256","required_scope"],"manifest task schema");
    checkId(t.id,"task ID");
    checkHash(t.query_packet_sha256,"query packet digest");
    const names=distinct(array(t.required_scope,"required scope list"),"duplicate scope field");
    assert.ok(names.length>0&&names.length<=32,"required scope field count");
    for(const k of names) checkId(k,"scope field code");
  }
  return {m,docs,tasks,manifest_hash:sha256(bytes)};
}
function prediction(base,predBytes) {
  const p=parse(predBytes,"predictions bytes");
  record(p,["schema","manifest_sha256","run_id","rows"],"predictions schema");
  assert.equal(p.schema,"oe-offline-predictions-v1","predictions schema version");
  assert.equal(p.manifest_sha256,base.manifest_hash,"predictions use another manifest");
  checkId(p.run_id,"run ID");
  return completeRows(p.rows,base.tasks,(r,t)=>{
    record(r,["id","document_candidates","output"],"prediction task schema");
    const c=distinct(array(r.document_candidates,"candidate list"),"duplicate document candidate");
    assert.ok(c.length<=base.m.k,"candidate budget exceeded");
    for(const id of c) assert.ok(base.docs.has(id),"candidate outside frozen corpus");
    if(r.output!==null) {
      checkTuple(r.output,t,base.docs);
      assert.ok(c.includes(r.output.document_id),"output not from the locked candidates");
    }
  });
}
function completeRows(rows,tasks,verify) {
  const map=index(array(rows,"task result array"),"id","duplicate task result");
  assert.equal(map.size,tasks.size,"task result count differs from manifest");
  for(const [id,t] of tasks) {
    const row=map.get(id);
    assert.ok(row,"missing task result");
    verify(row,t);
  }
  return map;
}
export function lockPredictions(manifestBytes,predBytes) {
  const base=baseManifest(manifestBytes);
  prediction(base,predBytes);
  return {manifest_sha256:base.manifest_hash,predictions_sha256:sha256(predBytes),tasks:base.tasks.size};
}
function scopeAudit(pred,gold,fields) {
  return Object.fromEntries(fields.map(k=>{
    const ref=gold[k];
    if(!own(pred,k)) return [k,ref===null?"gold_unknown_prediction_omitted":"prediction_omitted"];
    const got=pred[k];
    return [k,ref===null?(got===null?"both_unknown":"gold_unknown"):got===null?"prediction_unknown":got===ref?"match":"conflict"];
  }));
}
const ratio=(n,d)=>({n,d,rate:d===0?null:Number((n/d).toFixed(6))});
const sum=(list,f)=>list.filter(f).length;
export function score(manifestBytes,predBytes,predDigest,keyBytes,keyDigest) {
  checkHash(predDigest,"predictions lock digest");
  checkHash(keyDigest,"sealed key digest");
  assert.equal(sha256(predBytes),predDigest,"predictions bytes differ from recorded lock");
  assert.equal(sha256(keyBytes),keyDigest,"score-key bytes differ from recorded seal");
  const base=baseManifest(manifestBytes),preds=prediction(base,predBytes);
  const k=parse(keyBytes,"score key bytes");
  record(k,["schema","manifest_sha256","rows"],"score key schema");
  assert.equal(k.schema,"oe-offline-key-v1","score-key schema version");
  assert.equal(k.manifest_sha256,base.manifest_hash,"key uses another manifest");
  const keys=completeRows(k.rows,base.tasks,(row,task)=>{
    record(row,["id","judgement","targets"],"score-key task schema");
    assert.ok(["answerable","unanswerable","unresolved"].includes(row.judgement),"unknown adjudication");
    const a=array(row.targets,"score-key targets");
    if(row.judgement==="answerable") assert.ok(a.length>0,"answerable key needs a complete target");
    if(row.judgement==="unanswerable") assert.equal(a.length,0,"unanswerable key cannot contain targets");
    for(const t of a) checkTuple(t,task,base.docs,{kind:row.judgement});
    if(row.judgement==="unresolved"&&a.length) {
      assert.ok(a.some(t=>t.trial_id===null||t.report_id===null||t.anchor===null||Object.values(t.scope).includes(null)),
        "unresolved targets must expose some missing verification, or use no targets");
    }
  });
  const results=[];
  for(const [id,t] of base.tasks) {
    const p=preds.get(id),g=keys.get(id),o=p.output;
    const candidateRecall=g.judgement==="answerable"?g.targets.some(a=>p.document_candidates.includes(a.document_id)):null;
    const allowedAnchor=o===null?null:o.anchor!==null&&base.docs.get(o.document_id).has(o.anchor);
    const audits=o===null?[]:g.targets.map(a=>{
      const document=o.document_id===a.document_id;
      const trial=o.trial_id!==null&&a.trial_id!==null&&o.trial_id===a.trial_id;
      const report=document&&trial&&o.report_id!==null&&a.report_id!==null&&o.report_id===a.report_id;
      const position=report&&allowedAnchor&&o.anchor===a.anchor;
      const statuses=scopeAudit(o.scope,a.scope,t.required_scope);
      const scope=Object.values(statuses).every(v=>v==="match");
      return {document,trial,report,position,scope,statuses};
    });
    const output_scored=g.judgement!=="unresolved";
    results.push({id,judgement:g.judgement,candidate_recall:candidateRecall,emitted:o!==null,
      output_scored,anchor_allowed:allowedAnchor,
      document_match:g.judgement==="answerable"?audits.some(a=>a.document):null,
      report_match:g.judgement==="answerable"?audits.some(a=>a.report):null,
      position_match:g.judgement==="answerable"?audits.some(a=>a.position):null,
      scope_match_any_target:g.judgement==="answerable"?audits.some(a=>a.scope):null,
      exact:output_scored?audits.some(a=>a.position&&a.scope):null,
      scope_audits:audits.map(a=>a.statuses)});
  }
  const answerable=results.filter(a=>a.judgement==="answerable");
  const unanswerable=results.filter(a=>a.judgement==="unanswerable");
  const unresolved=results.filter(a=>a.judgement==="unresolved");
  const emitted=results.filter(a=>a.emitted&&a.output_scored);
  const exact=sum(answerable,a=>a.exact);
  const scopeStatus={};
  for(const row of results) for(const audit of row.scope_audits) for(const status of Object.values(audit)) {
    scopeStatus[status]=(scopeStatus[status]??0)+1;
  }
  return {schema:"oe-offline-score-v1",benchmark_id:base.m.benchmark_id,run_id:parse(predBytes,"predictions bytes").run_id,manifest_sha256:base.manifest_hash,
    predictions_sha256:predDigest,score_key_sha256:keyDigest,
    summary:{tasks:results.length,answerable:answerable.length,unanswerable:unanswerable.length,unresolved:unresolved.length,
      corpus_document_candidate_recall_at_k:ratio(sum(answerable,a=>a.candidate_recall),answerable.length),k:base.m.k,
      output_document_coverage:ratio(sum(answerable,a=>a.document_match),answerable.length),
      output_report_coverage:ratio(sum(answerable,a=>a.report_match),answerable.length),
      output_position_coverage:ratio(sum(answerable,a=>a.position_match),answerable.length),
      exact_coverage:ratio(exact,answerable.length),
      precision_given_scored_emission:ratio(exact,emitted.length),
      false_emission_unanswerable:ratio(sum(unanswerable,a=>a.emitted),unanswerable.length),
      abstention_answerable:ratio(sum(answerable,a=>!a.emitted),answerable.length),
      abstention_all:ratio(sum(results,a=>!a.emitted),results.length),
      emitted_on_unresolved:ratio(sum(unresolved,a=>a.emitted),unresolved.length),
      unapproved_or_unknown_anchor:ratio(sum(results,a=>a.emitted&&!a.anchor_allowed),sum(results,a=>a.emitted)),
      scope_audit_counts_across_target_comparisons:scopeStatus},
    tasks:results};
}
function readSafe(path) {
  const s=statSync(path);
  assert.ok(s.isFile()&&s.size<=bytesLimit,"inputs must be regular files <= 5,000,000 bytes");
  return readFileSync(path);
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  if(process.env.EVIDENCE_NET_HOST) {
    assert.notEqual(readlinkSync("/proc/self/ns/net"),process.env.EVIDENCE_NET_HOST);
    assert.notEqual(process.getuid(),0);
    assert.ok(Object.keys(networkInterfaces()).every(n=>n==="lo"));
  }
  const [cmd,...args]=process.argv.slice(2);
  try {
  if(cmd==="lock"&&args.length===2) console.log(JSON.stringify(lockPredictions(readSafe(args[0]),readSafe(args[1])),null,2));
  else if(cmd==="score"&&args.length===5) console.log(JSON.stringify(
    score(readSafe(args[0]),readSafe(args[1]),args[2],readSafe(args[3]),args[4]),null,2));
  else {console.error("Usage: node offline_score.mjs lock MANIFEST PREDICTIONS | score MANIFEST PREDICTIONS PREDICTIONS_SHA256 SCORE_KEY SCORE_KEY_SHA256");process.exitCode=2;}
  } catch(e) {console.error("Scoring input rejected: "+(e.code==="ERR_ASSERTION"?e.message:"unable to read input file"));process.exitCode=1;}
}
