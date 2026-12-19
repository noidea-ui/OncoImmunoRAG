(() => {
  "use strict";
  const d=document, id=k=>d.getElementById(k);
  const scope=id("pending-snapshot"), page=id("pending-page"), out=id("pending-output");
  const SHA="550f2e5e64792ec0cfd54b477014e22f1bd743d52034e164491927ae44f28c64";
  const source="fda-761467s007-2026:"+SHA;
  const url="https://www.accessdata.fda.gov/drugsatfda_docs/label/2026/761467s007lbl.pdf";
  const rows=new Map([["104","Table 65"],["105","Table 66"]]);
  function clear(){out.replaceChildren();out.hidden=true;}
  function reset(){clear();scope.value="";page.value="";}
  scope.addEventListener("change",()=>{clear();page.value="";});
  page.addEventListener("change",clear);
  id("pending-show").addEventListener("click",()=>{
    clear();
    const label=rows.get(page.value);
    if(scope.value!==source || !label)return;
    const desc=d.createElement("p");
    desc.textContent=label+" · PDF physical page "+page.value+" (printed page not verified). Precomputed structural candidate; evidence and cell values not verified.";
    const link=d.createElement("a");
    link.href=url;link.target="_blank";link.rel="noopener noreferrer";link.textContent="Open original FDA PDF (document only)";
    out.append(desc,link);out.hidden=false;
  });
  for (const event of ["input","change","submit"])
    id("filters").addEventListener(event,reset,true);
  id("reset").addEventListener("click",reset,true);
  window.addEventListener("pageshow",event=>{if(event.persisted)reset();});
  for (const radio of d.querySelectorAll("input[name=mode]"))radio.addEventListener("change",reset,true);
  id("pending-source-option").value=source;
})();
