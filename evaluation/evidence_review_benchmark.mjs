import assert from "node:assert/strict";
import {createRequire} from "node:module";
import {readFileSync,readlinkSync} from "node:fs";
import {networkInterfaces} from "node:os";
import {fileURLToPath} from "node:url";
import {resolve} from "node:path";
const require=createRequire(import.meta.url);
const native=require("../demo/evidence-review/app.js");
const built=require("../demo/evidence-review/catalog.js");
const fields=Object.freeze(["nct","condition","setting","intervention","comparator","population","endpoint","version","cutoff"]);
const tokens=s=>(s??"").normalize("NFKC").toLowerCase().match(/[\p{L}\p{N}]+/gu)??[];
const compare=(a,b)=>a<b?-1:a>b?1:0;
const sortedScope=s=>Object.entries(s).sort((a,b)=>compare(a[0],b[0]));
const fieldsCoincide=(r,s)=>Object.entries(s).every(([f,v])=>!!v&&r[f]===v);
// No row key, opaque report ID, answer, task ID, reason or reference label is indexed.
function document(row) {
  return tokens([row.title,row.alias,row.locator,...fields.map(f=>row[f])].filter(Boolean).join(" "));
}
export function candidates(rows,text,scope,k) {
  const q=new Set(tokens([text,...sortedScope(scope).map(x=>x[1])].join(" ")));
  const docs=rows.map(document);
  const mean=docs.reduce((s,d)=>s+d.length,0)/docs.length;
  const df=new Map([...q].map(t=>[t,docs.reduce((s,d)=>s+Number(d.includes(t)),0)]));
  const b=.75,k1=1.2;
  return rows.map((row,i)=>{
    const d=docs[i],tf=new Map();
    for(const t of d) tf.set(t,(tf.get(t)??0)+1);
    let score=0;
    for(const t of q) {
      const n=tf.get(t)??0;
      if(n) score+=Math.log(1+(rows.length-df.get(t)+.5)/(df.get(t)+.5))*n*(k1+1)/(n+k1*(1-b+b*d.length/mean));
    }
    return {row,score};
  }).sort((a,b)=>b.score-a.score||compare(a.row.key,b.row.key)).slice(0,k);
}
export function decide(rows,text,scope,k) {
  const shared=candidates(rows,text,scope,k), positive=shared.filter(x=>x.score>0);
  const ranked=positive.map(x=>x.row);
  const {nct,...form}=scope;
  // The actual workbench filter checks the supplied form against this same closed candidate set.
  // Trial identity and the native-anchor requirement are additional benchmark policies.
  const scoped=native.review({synthetic:ranked},"synthetic",form);
  const eligible=scoped.groups.filter(g=>!nct||g.nct===nct).flatMap(g=>g.entries.map(e=>e.row))
    .filter(r=>!!r.id&&!!r.locator);
  return {keys:shared.map(x=>x.row.key),picks:{
    lexical:ranked[0]??null,
    "lexical-unique-top":ranked.length&&(!positive[1]||positive[0].score>positive[1].score+1e-10)?ranked[0]:null,
    "exact-scope":eligible.length===1?eligible[0]:null,
  }};
}
export function evaluate(lock,rows) {
  const methods=lock.protocol.methods, k=lock.protocol.candidate_budget;
  assert.equal(lock.protocol.output_budget,1);
  assert.equal(new Set(rows.map(r=>r.key)).size,rows.length);
  assert.equal(new Set(lock.cases.map(c=>c.id)).size,lock.cases.length);
  assert.ok(lock.cases.every(c=>c.gold===null||rows.some(r=>r.key===c.gold&&r.nct&&r.locator)));
  const trials=lock.cases.map(c=>{
    assert.ok(Object.keys(c.scope).every(k=>fields.includes(k)));
    // Neither candidate retrieval nor the three decision policies see the gold or task category.
    const {keys,picks}=decide(rows,c.text,c.scope,k);
    assert.equal(keys.length,k);
    const outcomes=Object.fromEntries(methods.map(m=>{
      const r=picks[m]; if(r) assert.ok(keys.includes(r.key));
      return [m,{pick:r?.key??null,exact:!!r&&r.key===c.gold,scope_only:!!r&&fieldsCoincide(r,c.scope)}];
    }));
    return {id:c.id,reason:c.reason,gold:c.gold,keys,outcomes};
  });
  const a=trials.filter(c=>c.gold!==null),u=trials.filter(c=>c.gold===null);
  const count=(arr,test)=>arr.filter(test).length;
  const ratio=(n,d)=>({n,d,rate:d?Number((n/d).toFixed(4)):null});
  const summary={tasks:trials.length,answerable:a.length,unanswerable:u.length,
    candidate_recall:ratio(count(a,c=>c.keys.includes(c.gold)),a.length),methods:{}};
  for(const m of methods) {
    const emitted=trials.filter(c=>c.outcomes[m].pick!==null);
    const correct=count(emitted,c=>c.outcomes[m].exact);
    const wrong=emitted.length-correct, falseEmit=count(u,c=>c.outcomes[m].pick!==null);
    summary.methods[m]={
      exact_given_emission:ratio(correct,emitted.length),
      wrong_attribution_given_emission:ratio(wrong,emitted.length),
      correct_coverage_answerable:ratio(correct,a.length),
      false_emission_unanswerable:ratio(falseEmit,u.length),
      abstention_all:ratio(trials.length-emitted.length,trials.length),
      abstention_answerable:ratio(count(a,c=>!c.outcomes[m].pick),a.length),
      abstention_unanswerable:ratio(u.length-falseEmit,u.length),
      scope_coincides_given_emission:ratio(count(emitted,c=>c.outcomes[m].scope_only),emitted.length),
      scope_coincides_but_wrong:count(emitted,c=>c.outcomes[m].scope_only&&!c.outcomes[m].exact)
    };
    assert.equal(count(a,c=>c.outcomes[m].exact),correct);
  }
  return {summary,trials};
}
const lock=JSON.parse(readFileSync(new URL("./evidence_review_synthetic_lock.json",import.meta.url),"utf8"));
if (process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  if(process.env.EVIDENCE_NET_HOST) {
    assert.notEqual(readlinkSync("/proc/self/ns/net"),process.env.EVIDENCE_NET_HOST);
    assert.notEqual(process.getuid(),0);
    assert.ok(Object.keys(networkInterfaces()).every(n=>n==="lo"));
  }
  assert.equal(lock.corpus,"demo/evidence-review/catalog.js#synthetic");
  assert.equal(lock.base,"9ff73d87d89ef716a7424c8d1e3a973e2420a03f");
  const {summary,trials}=evaluate(lock,built.synthetic);
  assert.deepEqual(evaluate(lock,[...built.synthetic].reverse()),{summary,trials});
  // Forced ambiguity and a missing source anchor must abstain even if all typed fields coincide.
  const r=built.synthetic[0];
  const duplicate={...r,id:"other-report",key:"duplicate-key",locator:"Synthetic alternative anchor"};
  assert.equal(decide([r,duplicate],"overall survival",{endpoint:r.endpoint},2).picks["exact-scope"],null);
  assert.equal(decide([{...r,locator:null}],"primary report",{version:r.version},1).picks["exact-scope"],null);
  assert.equal(decide([{...r,nct:null}],"primary report",{version:r.version},1).picks["exact-scope"],null);
  // A collision on the audit scope is deliberately not the same as a verified source.
  assert.equal(trials.find(t=>t.id==="U05").outcomes["exact-scope"].pick,null);
  for(const t of trials) console.log("CASE "+JSON.stringify(t));
  console.log("SUMMARY "+JSON.stringify(summary));
}
