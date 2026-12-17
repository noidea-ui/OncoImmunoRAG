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
    submit("EV-302 无肝转移 PFS"); check(locs()==="ev302-f3c","negative PFS");
    submit("EV-302 2025"); check(!locs() && id("export").disabled,"publication not cutoff");
    submit("EV-302 OS cutoff:2023-08-08"); check(locs()==="ev302-f3b,ev302-f3d","explicit cutoff");
    submit("EV-302 not OS"); check(!locs() && id("export").disabled,"unknown terms");
    d.documentElement.dataset.guidedCi="passed";
  } catch(e) { d.documentElement.dataset.guidedCi="failed"; console.error(e); }
})();
