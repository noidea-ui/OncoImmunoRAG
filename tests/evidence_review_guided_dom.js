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
    d.querySelector("input[value=public]").click();
    submit("EV-302 有肝转移 OS");
    const lsource=id("local-source"), lversion=id("local-version"), lsec=id("local-section"), lout=id("local-output");
    const lshow=()=>id("local-show").click();
    const lselect=(s,v,sec)=>{change(lsource,s);change(lversion,v);change(lsec,sec);lshow();};
    exports=[];
    window.Blob=class extends ActualBlob { constructor(parts, options){super(parts,options);exports.push(parts.join(""));} };
    HTMLAnchorElement.prototype.click=function(){if(!this.download) return click.call(this);};
    const before=[locs(),id("result-count").textContent,id("handoff-text").value];
    id("export").click();
    lselect("synthetic-A","v1","Example section");
    check(!lout.hidden && lout.querySelectorAll("li").length===2 &&
          lout.textContent.includes("Span A") && lout.textContent.includes("Span B") && !lout.querySelector("a"),"two navigation-only spans");
    check(out.hidden,"FDA pending-page panel remains separate");
    id("export").click();
    check(exports.length===2 && exports[0]===exports[1] && !exports[1].includes("Span A"),"actual receipt bytes unchanged by synthetic spans");
    check(JSON.stringify(before)===JSON.stringify([locs(),id("result-count").textContent,id("handoff-text").value]),"exact results, counts and handoff unchanged");
    change(lversion,"v2");
    check(lout.hidden && !lout.textContent,"version change clears stale pending");
    lshow();check(lout.textContent.includes("Not extracted") && !lout.querySelector("li"),"known setup with no extraction distinct");
    lselect("synthetic-B","v1","Example section");
    check(lout.textContent.includes("Not extracted") && !lout.querySelector("li"),"no other source bleed");
    lselect("synthetic-A","v1","Example section");
    id("guided-query").dispatchEvent(new Event("input",{bubbles:true}));
    check(lout.hidden && !lout.textContent,"query edit clears spans");
    lselect("synthetic-A","v1","Example section");submit("EV-302 有肝转移 OS");
    check(lout.hidden && !lout.textContent,"query submit clears spans");
    lselect("synthetic-A","v1","Other section");
    check(!lout.hidden && lout.textContent.includes("Not extracted"),"section has independent status");
    d.querySelector("input[value=synthetic]").click();
    check(lout.hidden && !lout.textContent,"mode clears spans");
    window.Blob=ActualBlob;HTMLAnchorElement.prototype.click=click;
    d.documentElement.dataset.pendingSectionCi="passed";
    d.querySelector("input[value=public]").click();
    submit("EV-302 有肝转移 OS");
    const psource=id("protocol-source"), pversion=id("protocol-version"), pout=id("protocol-output");
    const pshow=()=>id("protocol-show").click();
    const pselect=(s,v)=>{change(psource,s);change(pversion,v);pshow();};
    exports=[];
    window.Blob=class extends ActualBlob { constructor(parts, options){super(parts,options);exports.push(parts.join(""));} };
    HTMLAnchorElement.prototype.click=function(){if(!this.download) return click.call(this);};
    const pbaseline=[locs(),id("result-count").textContent,id("handoff-text").value];
    id("export").click();
    pselect("PMC10169374","1");
    check(!pout.hidden && pout.textContent.includes("Sec4") && pout.textContent.includes("Sec5") &&
          pout.textContent.includes("21c8286cd97764616440b35b2ebaaef566009eea88c512653d1baf0d2afd2488"),"first protocol pinned sections");
    check(pout.querySelector("a")?.href==="https://link.springer.com/article/10.1186/s12885-023-10910-6" &&
          !pout.querySelector("a").hash,"trusted whole document only");
    change(source,trusted);change(page,"105");show();
    lselect("synthetic-A","v1","Example section");
    check(!out.hidden && !lout.hidden && !pout.hidden &&
          out.textContent.includes("Table 66") && lout.textContent.includes("Span B"),"three independent panels visible");
    id("export").click();
    check(exports.length===2 && exports[0]===exports[1] && !exports[1].includes("PMC10169374"),"actual export bytes unaffected");
    check(JSON.stringify(pbaseline)===JSON.stringify([locs(),id("result-count").textContent,id("handoff-text").value]),"exact results, counts and handoff unaffected");
    change(psource,"PMC12335778");check(pout.hidden && !pout.textContent && !out.hidden && !lout.hidden,"change source clears only its panel");
    pshow();check(pout.textContent.includes("Sec8") && !pout.textContent.includes("Sec5") &&
                 pout.textContent.includes("07f1ef338a37c820a4db60022c3f07dcd21365f20e8addc3d98a0cb0b3c19eb7"),"second protocol matched");
    check(pout.querySelector("a")?.href==="https://link.springer.com/article/10.1186/s12885-025-14673-0" &&
          !pout.querySelector("a").hash,"second whole document only");
    const forge=d.createElement("option");forge.value="9";forge.textContent="forged version";pversion.append(forge);
    change(pversion,"9");pshow();check(pout.hidden && !pout.textContent,"forged version refused");
    pselect("PMC10169374","");check(pout.hidden,"unset version refused");
    pselect("not-in-catalog","1");check(pout.hidden,"unknown source refused");
    pselect("PMC10169374","1");id("guided-query").dispatchEvent(new Event("input",{bubbles:true}));
    check(pout.hidden && !pout.textContent && out.hidden && lout.hidden,"editing clears all pending panels");
    pselect("PMC10169374","1");id("reset").click();check(pout.hidden && !pout.textContent,"reset clears protocol");
    pselect("PMC10169374","1");d.querySelector("input[value=synthetic]").click();check(pout.hidden && !pout.textContent,"mode clears protocol");
    window.Blob=ActualBlob;HTMLAnchorElement.prototype.click=click;
    d.documentElement.dataset.protocolSectionCi="passed";
    d.documentElement.dataset.guidedCi="passed";
  } catch(e) { d.documentElement.dataset.guidedCi="failed"; console.error(e); }
})();
