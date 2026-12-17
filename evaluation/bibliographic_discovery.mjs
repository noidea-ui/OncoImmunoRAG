import assert from "node:assert/strict";
import {readFileSync,readlinkSync} from "node:fs";
import {networkInterfaces} from "node:os";
import {fileURLToPath} from "node:url";
import {resolve} from "node:path";
import {sha256} from "./offline_score.mjs";
import {candidates} from "./evidence_review_benchmark.mjs";

const norm=s=>s.normalize("NFKC").toLowerCase();
const words=s=>norm(s).match(/[\p{L}\p{N}]+/gu)?.join(" ")??"";
const uniq=a=>[...new Set(a)];
const isIssueYear=y=>Number.isInteger(y)&&y>=1900&&y<=2099;
const aliases=s=>uniq([...norm(s).matchAll(/\b(ev|checkmate)[ -]*(\d{2,4})\b/g)].map(([,stem,number])=>stem+" "+number));
const plainDoi=s=>norm(s).replace(/[.,;。；]+$/,"");
const titleCueMatchers=[
  {cue:"subgroup",pattern:/\bsubgroup\b|亚组/u},
  {cue:"expanded efficacy",pattern:/\bexpanded efficacy\b|扩展疗效|扩大疗效/u},
  {cue:"ctdna",pattern:/\bctdna\b/u}
];
export function index(corpus) {
  function checkRows(key) {assert.equal(uniq(corpus.map(key)).length,corpus.length,"unique report IDs required");}
  checkRows(r=>r.pmid);checkRows(r=>plainDoi(r.doi));
  const allAliases=new Map();
  for(const r of corpus) {
    assert.match(r.pmid,/^[1-9]\d{0,8}$/);
    assert.match(r.doi,/^10\.\d{4,9}\//);
    assert.match(r.nct,/^NCT\d{8}$/);
    assert.ok(isIssueYear(r.issue_year));
    assert.equal(r.source,"https://pubmed.ncbi.nlm.nih.gov/"+r.pmid+"/");
    assert.deepEqual(Object.keys(r).sort(),["doi","issue_year","nct","pmid","source","title"]);
    assert.ok(typeof r.title==="string"&&r.title.length>4);
    allAliases.set(r.nct,uniq([...(allAliases.get(r.nct)??[]),...aliases(r.title)]));
  }
  return corpus.map(r=>({...r,aliases:allAliases.get(r.nct),key:r.pmid,version:String(r.issue_year),
    alias:[...allAliases.get(r.nct),"PMID",r.pmid,"DOI",r.doi].join(" ")}));
}
export function normalizeQuery(text,indexed) {
  const x=norm(text),doi=[],pmid=[],nct=[];
  // Strip exact IDs from the year/title parser; a year inside a DOI is not the issue year.
  const textWithoutIds=x.replace(/\b10\.\d{4,9}\/[a-z\d._;()/:-]+/g,s=>{doi.push(plainDoi(s));return " ";})
    .replace(/\bpmid\s*[:：]?\s*(\d{1,9})\b/g,(_s,id)=>{pmid.push(id);return " ";})
    .replace(/\bnct\d{8}\b/g,s=>{nct.push(s.toUpperCase());return " ";});
  const years=uniq([...textWithoutIds.matchAll(/\b(?:19|20)\d{2}\b/g)].map(([s])=>Number(s)));
  const titleCues=titleCueMatchers.filter(x=>x.pattern.test(textWithoutIds)).map(x=>x.cue);
  const family=aliases(textWithoutIds);
  const normalizedTitle=" "+words(textWithoutIds)+" ";
  const fullTitle=indexed.filter(r=>normalizedTitle.includes(" "+words(r.title)+" ")).map(r=>r.pmid);
  const unsupported=/\b(?:analysis|data)\s+cut[ -]?off\b|数据.{0,3}截止|分析.{0,3}(?:截止|截点)|截止日/u.test(x);
  const caveat=/\b(?:except|excluding|rather than|not|or)\b|而不是|不是|排除|或者/u.test(x);
  // Same deterministic bilingual cues and alias text appended for BOTH candidate policies.
  // Never inject gold PMIDs or titles from the parsed exact-title result.
  const shared=[x,...titleCues,...family].join(" ");
  return {shared,doi:uniq(doi),pmid:uniq(pmid),nct:uniq(nct),years,titleCues,family,fullTitle,unsupported,caveat};
}
function scopeDecision(positive,q) {
  if(q.unsupported) return {row:null,reason:"unsupported-analysis-date"};
  if(q.caveat) return {row:null,reason:"unsupported-negation-or-disjunction"};
  // Family by itself does not identify a publication. Keep the candidate list but don't choose.
  if(!(q.pmid.length||q.doi.length||q.fullTitle.length||q.years.length||q.titleCues.length)) {
    return {row:null,reason:"no-usable-report-level-constraint"};
  }
  const eligible=positive.filter(({row:r})=>q.pmid.every(s=>s===r.pmid)&&q.doi.every(s=>s===plainDoi(r.doi))&&
    q.nct.every(s=>s===r.nct)&&q.years.every(y=>y===r.issue_year)&&
    q.family.every(a=>r.aliases.includes(a))&&q.titleCues.every(a=>(" "+words(r.title)+" ").includes(" "+a+" "))&&
    (!q.fullTitle.length||(q.fullTitle.length===1&&q.fullTitle[0]===r.pmid)));
  return {row:eligible.length===1?eligible[0].row:null,
    reason:eligible.length===1?"one-compatible-candidate":eligible.length===0?"no-compatible-candidate":"multiple-compatible-candidates"};
}
function selectWithMargin(nodes,t) {
  if(!nodes.length) return null;
  const [a,b]=nodes;
  const gap=b?(a.score-b.score)/a.score:1;
  return b&&gap<=t?null:a.row;
}
export function rankQuery(indexed,query,k,margin) {
  const q=normalizeQuery(query,indexed);
  const all=candidates(indexed,q.shared,{},k);
  const positive=all.filter(x=>x.score>0);
  return {candidateIDs:all.map(({row})=>row.pmid),positive,
    policies:{lexical:{row:positive[0]?.row??null},
      "lexical-margin":{row:selectWithMargin(positive,margin)},"metadata-gating":scopeDecision(positive,q)}};
}
const rate=(n,d)=>({n,d,rate:d===0?null:Number((n/d).toFixed(6))});
const count=(rows,p)=>rows.filter(p).length;
function metrics(rows,get) {
  const exact=rows.filter(x=>x.judgement==="exact"),other=rows.filter(x=>x.judgement!=="exact");
  const departures=rows.filter(x=>get(x)!==null);
  const hits=count(exact,x=>get(x)===x.pmid);
  const per=(by)=>{const a=other.filter(x=>x.judgement===by);return rate(count(a,x=>get(x)!==null),a.length);};
  const correctByLanguage=Object.fromEntries(["en","zh"].map(l=>{
    const a=exact.filter(x=>x.language===l);return [l,rate(count(a,x=>get(x)===x.pmid),a.length)];
  }));
  return {complete_report_coverage:rate(hits,exact.length),exact_given_emission:rate(hits,departures.length),
    uncorrect_emission_all:rate(departures.length-hits,rows.length),emitted:departures.length,
    absent_false_emission:per("absent"),underspecified_premature_selection:per("underspecified"),
    unsupported_premature_selection:per("unsupported"),abstention:rate(rows.length-departures.length,rows.length),
    exact_by_language:correctByLanguage};
}
export function replay(lock) {
  assert.equal(lock.schema,"oe-bibliographic-development-lock-v1");
  const p=lock.protocol;
  assert.equal(p.output_budget,1);
  // The reused ranker fixes BM25 controls; assert the recorded controls match.
  assert.deepEqual(p.bm25,{k1:1.2,b:.75});
  const indexed=index(lock.corpus), ids=new Set(indexed.map(r=>r.pmid));
  assert.ok(p.candidate_budget>=1&&p.candidate_budget<=indexed.length);
  assert.equal(uniq(lock.cases.map(c=>c.id)).length,lock.cases.length);
  const scored=lock.cases.map(({id,query,judgement,pmid,language})=>{
    assert.ok(["en","zh"].includes(language));
    assert.ok(["exact","absent","underspecified","unsupported"].includes(judgement));
    assert.ok(judgement==="exact"?ids.has(pmid):pmid===null);
    const {candidateIDs,positive,policies}=rankQuery(indexed,query,p.candidate_budget,p.lexical_margin);
    return {id,judgement,pmid,language,candidateIDs,
      outputs:Object.fromEntries(Object.entries(policies).map(([m,{row,reason}])=>{
        assert.ok(!row||candidateIDs.includes(row.pmid));
        return [m,{pmid:row?.pmid??null,...(reason?{reason}:{})}];
      })),
      marginSweep:p.descriptive_margin_sweep.map(t=>selectWithMargin(positive,t)?.pmid??null)};
  });
  const a=scored.filter(x=>x.judgement==="exact");
  const by=Object.fromEntries(["exact","absent","underspecified","unsupported"].map(j=>[j,count(scored,x=>x.judgement===j)]));
  const summary={development_only:true,task_count:scored.length,by_judgement:by,report_count:indexed.length,
    registered_families:uniq(indexed.map(r=>r.nct)).length,shared_candidate_budget:p.candidate_budget,
    candidate_report_recall:rate(count(a,x=>x.candidateIDs.includes(x.pmid)),a.length),
    methods:Object.fromEntries(["lexical","lexical-margin","metadata-gating"].map(m=>[m,metrics(scored,x=>x.outputs[m].pmid)])),
    lexical_margin_sweep_descriptive:p.descriptive_margin_sweep.map((threshold,i)=>({
      threshold,...metrics(scored,x=>x.marginSweep[i])
    }))};
  return {summary,cases:scored.map(({marginSweep,...c})=>c)};
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  if(process.env.EVIDENCE_NET_HOST) {
    assert.notEqual(readlinkSync("/proc/self/ns/net"),process.env.EVIDENCE_NET_HOST);
    assert.notEqual(process.getuid(),0);
    assert.ok(Object.keys(networkInterfaces()).every(n=>n==="lo"));
  }
  const source=readFileSync(new URL("./bibliographic_discovery_lock.json",import.meta.url));
  const out=replay(JSON.parse(source));
  assert.deepEqual(out,replay({...JSON.parse(source),corpus:JSON.parse(source).corpus.reverse()}));
  for(const row of out.cases) console.log("CASE "+JSON.stringify(row));
  console.log("SUMMARY "+JSON.stringify({...out.summary,lock_sha256:sha256(source)}));
}
