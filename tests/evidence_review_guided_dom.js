// CI-only driver loaded after the unmodified app scripts in a temporary page copy.
"use strict";
(() => {
  const d = document, id = key => d.getElementById(key);
  const check = (v,msg) => { if (!v) throw new Error(msg); };
  const submit = text => { id("guided-query").value=text; id("filters").requestSubmit(); };
  const locs = () => [...id("families").querySelectorAll("[data-location]")].map(e=>e.dataset.location).join(",");
  try {
    check(id("guided-wrap").hidden,"initial synthetic mode");
    d.querySelector("input[value=public]").click();
    check(!id("guided-wrap").hidden,"public mode");
    const publicCards=[...id("families").querySelectorAll("[data-location]")];
    check(publicCards.length===8 && publicCards.every(card => {
      const link=card.querySelector("a.source-link");
      return link && !link.hash && link.textContent.includes("Open article")
        && card.textContent.includes("No verified direct figure or panel link.");
    }),"public sources marked article only");
    submit("EV-302 肝转移 OS");
    check(!locs() && id("export").disabled && id("guide-status").textContent.includes("请在 Population"),"prompt");
    id("scope-population").value="Without liver metastases"; submit("EV-302 肝转移 OS");
    check(locs()==="ev302-f3d" && !id("export").disabled,"clarification");
    id("reset").click(); submit("EV-302 有肝转移 OS");
    check(locs()==="ev302-f3b" && id("active-scope").textContent.includes("有肝转移") && id("families").textContent.includes("Matches the applied guided constraints."),"positive");
    const matched=id("families").querySelector("[data-location='ev302-f3b']");
    const article=matched?.querySelector("a.source-link");
    check(article?.href==="https://www.sciencedirect.com/science/article/pii/S2059702925014139", "correct article URL");
    check(article?.getAttribute("aria-label")?.includes("not a figure link"), "accessible fallback label");
    check(matched.textContent.includes("Find Figure 3 in the paper, then check Figure 3B (With liver metastases; Overall survival). No verified direct figure or panel link."), "correct figure and panel label");
    check(id("handoff-text").value.includes("Figure 3B") && id("handoff-text").value.includes("With liver metastases"),"handoff panel");
    for (const [field,evt] of [["guided-query","input"],["keyword","input"],["scope-population","change"]]) {
      id(field).value=field==="scope-population"?"Without liver metastases":"edited";
      id(field).dispatchEvent(new Event(evt,{bubbles:true}));
      check(!id("handoff-text").value && id("export").disabled,"dirty "+field);
      id("reset").click(); submit("EV-302 有肝转移 OS");
    }
    submit("EV-302 无肝转移 PFS"); check(id("handoff-text").value.includes("Figure 3C") && !id("handoff-text").value.includes("Figure 3B"),"handoff refreshed"); check(locs()==="ev302-f3c","negative PFS");
    submit("EV-302 2025"); check(!locs() && id("export").disabled,"publication not cutoff");
    submit("EV-302 OS cutoff:2023-08-08"); check(locs()==="ev302-f3b,ev302-f3d","explicit cutoff");
    submit("EV-302 not OS"); check(!locs() && id("export").disabled,"unknown terms");
    check(!id("related-reports"),"unknown words have no bibliography");
    submit("EV-302 肝转移 OS");
    check(!id("related-reports"),"bare ambiguous scope has no bibliography");
    submit("CheckMate 274 OS PFS");
    check(!id("related-reports"),"conflicting scope has no bibliography");
    submit("CheckMate 274 PFS");
    check(!id("handoff-text").value,"no handoff for related"); const related=id("related-reports");
    check(!locs() && id("result-count").textContent.startsWith("0 report(s) · 0 catalog entry"),"exact results remain zero");
    check(related?.textContent.includes("相关论文，当前条件下未核实证据") &&
      related.textContent.includes("Endpoint has no verified match"),"separate bibliography and explicit reason");
    check([...related.querySelectorAll("li")].every(li => li.textContent.includes("Endpoint") && li.textContent.includes("本目录")), "per-report catalog-limited explanation");
    check(related.querySelectorAll("li").length===2 &&
      [...related.querySelectorAll("a")].every(a=>a.protocol==="https:" && !a.hash && a.rel.includes("noreferrer")),
      "deduplicated and article-only");
    check(!related.querySelector("[data-location], input"),"no exact result or comparison controls in bibliography");
    submit("CheckMate 274 OS cutoff:2023-08-08");
    check(id("related-reports")?.textContent.includes("Analysis cutoff is not recorded"),"unrecorded cutoff explained");
    submit("CheckMate 274 OS");
    check(locs() && !id("related-reports"),"fallback clears after exact matches return");
    // Paired representation check, not a surrogate for human performance.
    id("reset").click();
    const pairs = [];
    for (const [question,panel] of [["EV-302 有肝转移 OS","3B"],["EV-302 无肝转移 OS","3D"]]) {
      submit(question);
      const cards = [...id("families").querySelectorAll("[data-location]")];
      check(cards.length===1,"unique per query");
      const paper = cards[0].querySelector("a.source-link").href;
      const receipt=id("handoff-text").value;
      check(receipt.includes("Figure "+panel),"panel discriminates");
      pairs.push([paper,receipt]);
    }
    check(pairs[0][0]===pairs[1][0] && pairs[0][1]!==pairs[1][1],"same article distinct receipts");
    d.documentElement.dataset.pairedReceipt="2-queries_1-article_2-panel-receipts";
    const source=id("pending-snapshot"), page=id("pending-page"), out=id("pending-output");
    const trusted=id("pending-source-option").value;
    const change=(e,v)=>{e.value=v;e.dispatchEvent(new Event("change",{bubbles:true}));};
    const show=()=>id("pending-show").click();
    let exports=[];
    const ActualBlob=window.Blob, click=HTMLAnchorElement.prototype.click;
    window.Blob=class extends ActualBlob { constructor(parts, options){super(parts,options);exports.push(parts.join(""));} };
    HTMLAnchorElement.prototype.click=function(){if(!this.download) return click.call(this);};
    const baseline=[locs(), id("result-count").textContent, id("handoff-text").value];
    id("export").click();
    change(source,trusted);change(page,"105");show();
    check(!out.hidden && out.textContent.includes("Table 66") && out.textContent.includes("physical page 105"),"real locator in separate panel");
    check(out.querySelector("a").hostname==="www.accessdata.fda.gov" && !out.querySelector("a").hash,"trusted document-only source");
    id("export").click();
    check(exports.length===2 && exports[0]===exports[1] && !exports[1].includes("Table 66"),"byte-identical actual exported receipt");
    check(JSON.stringify(baseline)===JSON.stringify([locs(),id("result-count").textContent,id("handoff-text").value]),"handoff/count unchanged");
    change(page,"104"); check(out.hidden && !out.textContent,"page dirty clears"); show();
    check(out.textContent.includes("Table 65") && !out.textContent.includes("Table 66"),"no old table on changed page");
    change(source,"fda-761467s007-2026:invalid");change(page,"105");show();check(out.hidden,"wrong source blocked");
    change(source,trusted);change(page,"106");show();check(out.hidden,"wrong physical page blocked");
    change(page,"105");show();check(!out.hidden,"restored candidate");
    id("guided-query").dispatchEvent(new Event("input",{bubbles:true}));check(out.hidden && !out.textContent,"search dirty clears");
    change(source,trusted);change(page,"105");show();submit("EV-302 有肝转移 OS");check(out.hidden,"submitting clears");
    change(source,trusted);change(page,"105");show();d.querySelector("input[value=synthetic]").click();check(out.hidden,"mode clears");
    window.Blob=ActualBlob;HTMLAnchorElement.prototype.click=click;
    d.documentElement.dataset.pendingPageCi="passed";
    d.documentElement.dataset.guidedCi="passed";
  } catch(e) { d.documentElement.dataset.guidedCi="failed"; console.error(e); }
})();

(() => {
  // Fixed development-catalogue engineering cases, not independent gold.
  const jco="JCO, online October 2024 (2025 issue)";
  const ann="Annals of Oncology, 2026 issue (5-year minimum follow-up; not a 5-year landmark)";
  const itt="Intention-to-treat", pd="Tumor PD-L1 ≥1%";
  const os="Overall survival (interim)";
  const jurl="https://doi.org/10.1200/JCO.24.00340", aurl="https://doi.org/10.1016/j.annonc.2025.09.139";
  const tests=[
    ["earlier-ITT",jco,itt,"OS",[jco,itt,os,"Figure 1B"],jurl],
    ["updated-ITT",ann,itt,"OS",[ann,itt,os,"Figure 2A · ITT"],aurl],
    ["earlier-PDL1",jco,pd,"OS",[jco,pd,os,"Figure 2B"],jurl],
    ["updated-PDL1",ann,pd,"OS",[ann,pd,os,"Figure 2A · PD-L1 ≥1%"],aurl],
    ["two-versions","",itt,"OS",null,null],
    ["missing-PFS",ann,itt,"PFS",null,null]
  ];
  // The article-only receiver shares a fixed DOI→report-version crosswalk.
  // It sees no question or original selection, like the structured receiver.
  const versions=new Map([[jurl,jco],[aurl,ann]]);
  const id=k=>document.getElementById(k);
  const check=(v,m)=>{if(!v)throw Error(m);};
  const real=HTMLAnchorElement.prototype.click, BlobClass=window.Blob;
  try {
    const publicMode=document.querySelector("input[value=public]");
    if(!publicMode.checked)publicMode.click();
    const counts={article:[0,0,0,0], articleCatalogueConsensus:[0,0,0,0], structured:[0,0,0,0]};
    const outputs=[];
    for(const [name,version,pop,term,gold,url] of tests){
      id("reset").click();
      id("scope-version").value=version; id("scope-population").value=pop;
      id("guided-query").value="CheckMate 274 "+term; id("filters").requestSubmit();
      const hand=id("handoff-text").value;
      const locations=[...id("families").querySelectorAll("[data-location]")];
      if(!gold){
        check(locations.length===(name==="two-versions"?2:0),name+" frozen upstream count");
        check(!hand,name+" withheld exact handoff");outputs.push([name,"not-unique"]);continue;
      }
      check(locations.length===1 && hand,name+" unique");
      const source=locations[0].querySelector("a.source-link");
      const srcDOI=hand.split("\n").at(-1).match(/https:\/\/doi\.org\/\S+$/)?.[0];
      check(srcDOI===url && source && !source.hash,name+" article identity and no deep link");
      let captured;
      window.Blob=class extends BlobClass {constructor(parts,options){super(parts,options);captured=parts.join("");}};
      HTMLAnchorElement.prototype.click=()=>{};
      id("export").click();
      window.Blob=BlobClass; HTMLAnchorElement.prototype.click=real;
      const all=JSON.parse(captured).families.flatMap(f=>f.locations);
      check(all.length===1 && "https://doi.org/"+all[0].doi===url,name+" same upstream report");
      const [row]=all;
      const structured=[row.version,row.population,row.endpoint,row.source_location];
      check(hand.includes(gold[1]) && hand.includes(gold[3]),name+" visible handoff");
      const article=[versions.get(url),null,null,null];
      // Sensitivity (separate from frozen URL-only): intersect fields shared by
      // all rows for the cited DOI in the receiver's identical catalogue.
      const linked=window.EvidenceCatalog.public.filter(r=>"https://doi.org/"+r.doi===url);
      const articleCatalogueConsensus=["version","population","endpoint","locator"].map(field=>{
        const values=new Set(linked.map(r=>r[field]));
        return linked.length && values.size===1 ? [...values][0] : null;
      });
      for(const [arm,result] of Object.entries({article,articleCatalogueConsensus,structured}))
        result.forEach((v,i)=>{ if(v===gold[i])counts[arm][i]++;else check(v==null,name+" wrong "+arm+" "+i); });
      outputs.push([name,article.every((v,i)=>v===gold[i]),structured.every((v,i)=>v===gold[i])]);
    }
    check(JSON.stringify(counts)===JSON.stringify({article:[4,0,0,0],articleCatalogueConsensus:[4,0,4,0],structured:[4,4,4,4]}),"frozen metrics");
    document.documentElement.dataset.crossReportCi=JSON.stringify({counts,outputs});
  } catch(e) { document.documentElement.dataset.crossReportError=e.message; }
  finally { window.Blob=BlobClass; HTMLAnchorElement.prototype.click=real; }
})();
