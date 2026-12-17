import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync,readlinkSync,statSync} from "node:fs";
import {networkInterfaces} from "node:os";
import {resolve} from "node:path";
import {fileURLToPath} from "node:url";

const sections=["development","index","qa"];
const strength=new Set(["nct","doi","pmid"]);
const weak=new Set(["alias","study_code"]);
const limit=2_000_000;
const safeId=(v)=>typeof v==="string"&&/^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$/.test(v);
const digest=(bytes)=>createHash("sha256").update(bytes).digest("hex");
function shape(o,keys,msg) {
  assert.ok(o&&typeof o==="object"&&!Array.isArray(o),msg);
  assert.deepEqual(Object.keys(o).sort(),[...keys].sort(),msg);
}
function list(o,min,max,msg) {assert.ok(Array.isArray(o)&&o.length>=min&&o.length<=max,msg);return o;}
function token(o) {
  assert.ok(o&&typeof o==="object"&&(strength.has(o.kind)||weak.has(o.kind)),"identifier type");
  shape(o,weak.has(o.kind)?["kind","value","namespace"]:["kind","value"],"identifier schema");
  assert.ok(typeof o.value==="string"&&o.value.length<=180&&!/[\p{Cc}\p{Cf}]/u.test(o.value),"identifier value");
  let v=o.value.trim().normalize("NFC").toLowerCase();
  if(o.kind==="nct") assert.ok(/^nct\d{8}$/.test(v),"NCT must have 8 digits");
  if(o.kind==="doi") {
    v=v.replace(/^(?:https:\/\/(?:dx\.)?doi\.org\/|doi:\s*)/,"");
    assert.ok(/^10\.\d{4,9}\/[a-z0-9!$&'()+,./:;=_~%-]+$/.test(v),"DOI requires a literal identifier, not a query or fragment");
  }
  if(o.kind==="pmid") assert.ok(/^[1-9]\d{0,8}$/.test(v),"PMID must be a non-zero numeric code");
  if(weak.has(o.kind)) {
    assert.ok(safeId(o.namespace),"aliases and study codes require a declared namespace");
    v=v.replace(/ +/g," ");
    assert.ok(v.length>0,"empty normalized alias");
    // Namespace is exact and punctuation is significant: no fuzzy search or alias discovery.
    return {key:JSON.stringify([o.kind,o.namespace,v]),kind:o.kind};
  }
  return {key:JSON.stringify([o.kind,v]),kind:o.kind};
}
function ids(o) {
  const d=new Map();
  for(const x of list(o,0,128,"identifier count")) {
    const t=token(x);
    d.set(t.key,t.kind);
  }
  assert.ok([...d.values()].filter(x=>x==="nct").length<=1,"one identity assertion cannot describe multiple NCTs");
  return d;
}
function bytesJSON(bytes) {
  assert.ok(Buffer.isBuffer(bytes)&&bytes.length<=limit,"input must be a UTF-8 JSON file no larger than 2 MB");
  try {return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));}
  catch {assert.fail("input is not valid UTF-8 JSON");}
}
function records(m,i) {
  shape(m,["schema","release_id","families"],"candidate manifest schema");
  shape(i,["schema","release_id","compartments"],"inventory schema");
  assert.equal(m.schema,"oe-overlap-candidates-v1","candidate manifest version");
  assert.equal(i.schema,"oe-overlap-inventory-v1","inventory version");
  assert.ok(safeId(m.release_id)&&safeId(i.release_id),"release IDs must be opaque codes");
  const rows=[],families=new Set(),comp=new Map();
  for(const f of list(m.families,1,300,"candidate family count")) {
    shape(f,["family_id","identity","identifiers"],"candidate family schema");
    assert.ok(safeId(f.family_id)&&!families.has(f.family_id),"candidate family ID missing or duplicated");
    assert.ok(["complete","incomplete","unknown"].includes(f.identity),"candidate family completeness");
    families.add(f.family_id);
    rows.push({id:f.family_id,role:"candidate",identity:f.identity,tokens:ids(f.identifiers)});
  }
  const familyCount=rows.length;
  for(const s of list(i.compartments,0,3,"inventory compartment count")) {
    shape(s,["name","coverage","snapshot_sha256","records"],"inventory compartment schema");
    assert.ok(sections.includes(s.name)&&!comp.has(s.name),"inventory compartment unknown or duplicated");
    assert.ok(["complete","incomplete","unknown"].includes(s.coverage),"inventory coverage declaration");
    assert.ok(s.snapshot_sha256===null&&s.coverage!=="complete" ||
      typeof s.snapshot_sha256==="string"&&/^[a-f0-9]{64}$/.test(s.snapshot_sha256),"complete inventory requires a snapshot digest");
    const keys=new Set();
    const counts={rows:0,unidentified:0,weak_only:0,unknown_provenance:0};
    for(const entry of list(s.records,0,2500,"inventory compartment record count")) {
      shape(entry,["record_id","provenance","identifiers"],"identity inventory record schema");
      assert.ok(safeId(entry.record_id)&&!keys.has(entry.record_id),"inventory record ID missing or duplicated");
      assert.ok(["used","indexed","cited-only","unknown"].includes(entry.provenance),"inventory provenance code");
      keys.add(entry.record_id);
      const tokens=ids(entry.identifiers);
      counts.rows++;
      if(entry.provenance==="unknown") counts.unknown_provenance++;
      if(!tokens.size) counts.unidentified++;
      else if(![...tokens.values()].some(t=>strength.has(t))) counts.weak_only++;
      rows.push({id:entry.record_id,role:s.name,provenance:entry.provenance,tokens});
    }
    comp.set(s.name,{declared:s.coverage, ...counts});
  }
  return {rows,familyCount,comp};
}
function graph(rows,accept) {
  // A bipartite graph over asserted identities and typed tokens. Expanding each
  // token once avoids materializing cliques for popular aliases.
  const buckets=new Map();
  for(let n=0;n<rows.length;n++) for(const [key,kind] of rows[n].tokens) if(accept(kind)) {
    if(!buckets.has(key)) buckets.set(key,[]);
    buckets.get(key).push(n);
  }
  return function walk(start) {
    const visitedToken=new Set(), prev=new Map([[start,null]]), queue=[start], ncts=new Set();
    for(let i=0;i<queue.length;i++) {
      const current=queue[i];
      for(const [key,kind] of rows[current].tokens) if(accept(kind)&&!visitedToken.has(key)) {
        visitedToken.add(key);
        if(kind==="nct") ncts.add(key);
        for(const next of buckets.get(key)) if(!prev.has(next)) {prev.set(next,{current,kind});queue.push(next);}
      }
    }
    return {prev,conflict:ncts.size>1};
  };
}
function pathTo(n,prev) {
  const path=[];
  while(prev.get(n)) {const p=prev.get(n);path.push(p.kind);n=p.current;}
  return path.reverse();
}
export function audit(candidateBytes,inventoryBytes) {
  const m=bytesJSON(candidateBytes), i=bytesJSON(inventoryBytes);
  const {rows,familyCount,comp}=records(m,i);
  const full=graph(rows,()=>true),strong=graph(rows,k=>strength.has(k)),nctOnly=graph(rows,k=>k==="nct");
  const coverage=Object.fromEntries(sections.map(s=>[s,comp.get(s)??{declared:"missing",rows:0,unidentified:0,weak_only:0,unknown_provenance:0}]));
  // A coverage declaration cannot compensate for unresolved identity assertions.
  const incomplete=sections.filter(s=>coverage[s].declared!=="complete"||coverage[s].unidentified||coverage[s].weak_only);
  const results=[];
  for(let f=0;f<familyCount;f++) {
    const family=rows[f];
    const linked=full(f), hardened=linked.conflict?strong(f):linked;
    const verified=hardened.conflict?nctOnly(f):hardened;
    const known=[],cited=[],unknown=[],ambiguous=[];
    const totals={known:0,cited_only:0,unknown:0,ambiguous:0};
    const evidenceLimit=25;
    for(const n of linked.prev.keys()) {
      if(n<familyCount) continue;
      const row=rows[n];
      const accepted=verified.prev.has(n);
      const category=!accepted?"ambiguous":row.provenance==="used"||row.provenance==="indexed"?"known":row.provenance==="cited-only"?"cited_only":"unknown";
      totals[category]++;
      if(totals[category]>evidenceLimit) continue;
      const selected=accepted?verified:linked;
      const evidence=pathTo(n,selected.prev);
      const hop={section:row.role,record_id:row.id,provenance:row.provenance,
        match:evidence.length===1?"direct":"connected",identifier_types:evidence};
      if(category==="ambiguous") ambiguous.push(hop);
      else if(category==="known") known.push(hop);
      else if(category==="cited_only") cited.push(hop);
      else unknown.push(hop);
    }
    const identityIncomplete=family.identity!=="complete"||![...family.tokens.values()].some(k=>strength.has(k));
    const blockers={inventory_incomplete:incomplete,identity_incomplete:identityIncomplete,
      unresolved_identifier_conflict:linked.conflict,matched_unknown_provenance:totals.unknown>0};
    const blocked=identityIncomplete||incomplete.length||linked.conflict||totals.unknown;
    const status=totals.known?"known_overlap":blocked?"cannot_rule_out":totals.cited_only?"cited_only":"no_known_overlap";
    results.push({family_id:family.id,status,blockers,match_counts:totals,evidence_limit_per_category:evidenceLimit,known,cited_only:cited,unknown,ambiguous});
  }
  const counts={known_overlap:0,cited_only:0,cannot_rule_out:0,no_known_overlap:0};
  for(const r of results) counts[r.status]++;
  return {schema:"oe-overlap-result-v1",candidate_release:m.release_id,inventory_release:i.release_id,
    candidate_manifest_sha256:digest(candidateBytes),inventory_sha256:digest(inventoryBytes),
    declared_coverage:coverage,counts,results,releases_compared_only:true,training_nonexposure_inferred:false};
}
function readSafe(path) {
  const s=statSync(path);assert.ok(s.isFile()&&s.size<=limit,"inputs must be regular files <= 2 MB");
  return readFileSync(path);
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  if(process.env.EVIDENCE_NET_HOST) {
    assert.notEqual(readlinkSync("/proc/self/ns/net"),process.env.EVIDENCE_NET_HOST);
    assert.notEqual(process.getuid(),0);
    assert.ok(Object.keys(networkInterfaces()).every(n=>n==="lo"));
  }
  if(process.argv.length!==4) {console.error("Usage: node family_overlap_audit.mjs CANDIDATE_MANIFEST INVENTORY");process.exitCode=2;}
  else try {console.log(JSON.stringify(audit(readSafe(process.argv[2]),readSafe(process.argv[3])),null,2));}
  catch(e) {console.error("Overlap audit input rejected: "+(e.code==="ERR_ASSERTION"?e.message:"unable to read input file"));process.exitCode=1;}
}
