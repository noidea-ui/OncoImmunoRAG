import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {index,normalizeQuery,rankQuery,replay} from "../evaluation/bibliographic_discovery.mjs";
const lock=JSON.parse(readFileSync(new URL("../evaluation/bibliographic_discovery_lock.json",import.meta.url)));
const rows=index(lock.corpus);
const strategy=(q)=>rankQuery(rows,q,3,.2).policies["metadata-gating"];
test("retains distinct same-family articles, rejects DOI and PMID duplicates",()=>{
  assert.equal(rows.filter(r=>r.nct==="NCT02632409").length,3);
  assert.throws(()=>index([...lock.corpus,lock.corpus[0]]),/unique report IDs/);
  const a=lock.corpus[0],b=lock.corpus[1];
  assert.throws(()=>index([a,{...b,doi:a.doi.toLowerCase()}]),/unique report IDs/);
});
test("same normalization shared by baseline and scope; family is not treated as publication",()=>{
  assert.deepEqual(normalizeQuery("CheckMate 274 亚组",rows).titleCues,["subgroup"]);
  assert.deepEqual(normalizeQuery("CheckMate 274 亚组",rows).family,["checkmate 274"]);
  assert.match(normalizeQuery("CheckMate 274 亚组",rows).shared,/subgroup/);
  assert.equal(strategy("CheckMate 274 的论文。").row,null);
});
test("conflicting IDs and year versus analysis date never force a scoped output",()=>{
  assert.equal(strategy("PMID 39393026 and DOI 10.1056/NEJMoa2312117").row,null);
  assert.equal(strategy("CheckMate 274 数据截止日在 2025 年。").reason,"unsupported-analysis-date");
  assert.deepEqual(normalizeQuery("Find DOI 10.1016/j.annonc.2025.09.139",rows).years,[]);
  assert.equal(strategy("CheckMate 274 2026 年卷期的论文。").row?.pmid,"41110694");
});
test("all selected reports come from the same three candidates regardless of policy",()=>{
  const result=replay(lock);
  assert.equal(result.summary.task_count,18);
  assert.equal(result.summary.registered_families,3);
  for(const row of result.cases){
    assert.equal(row.candidateIDs.length,3);
    for(const o of Object.values(row.outputs))if(o.pmid!==null)assert.ok(row.candidateIDs.includes(o.pmid));
  }
  assert.equal(result.cases.find(x=>x.id==="U04").outputs["metadata-gating"].pmid,null);
  assert.equal(result.cases.find(x=>x.id==="A06").outputs["metadata-gating"].pmid,"28131785");
  assert.equal(result.cases.find(x=>x.id==="U01").outputs["metadata-gating"].pmid,null);
});
