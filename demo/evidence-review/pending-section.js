(() => {
  "use strict";
  const d=document, id=k=>d.getElementById(k);
  const source=id("local-source"), version=id("local-version"), section=id("local-section");
  const out=id("local-output");
  const rows=Object.freeze([
    Object.freeze({source:"synthetic-A",version:"v1",section:"Example section",span:"Span A",paragraph:1}),
    Object.freeze({source:"synthetic-A",version:"v1",section:"Example section",span:"Span B",paragraph:2})
  ]);
  const allowedSources=new Set(["synthetic-A","synthetic-B"]);
  const allowedVersions=new Set(["v1","v2"]);
  const allowedSections=new Set(["Example section","Other section"]);
  function clear(){out.replaceChildren();out.hidden=true;}
  function reset(){clear();source.value="";version.value="";section.value="";}
  for(const node of [source,version,section])node.addEventListener("change",clear);
  id("local-show").addEventListener("click",()=>{
    clear();
    if(!allowedSources.has(source.value)||!allowedVersions.has(version.value)||!allowedSections.has(section.value))return;
    const matches=rows.filter(r=>r.source===source.value&&r.version===version.value&&r.section===section.value);
    const description=d.createElement("p");
    description.textContent=matches.length
      ? "Pending locations in a fixed synthetic example. Navigation hints only; no verified evidence."
      : "Not extracted for this synthetic source, version and section.";
    out.append(description);
    if(matches.length){
      const list=d.createElement("ul");
      for(const row of matches){
        const li=d.createElement("li");li.textContent=row.span+" · paragraph "+row.paragraph;list.append(li);
      }
      out.append(list);
    }
    out.hidden=false;
  });
  for (const event of ["input","change","submit"])
    id("filters").addEventListener(event,reset,true);
  id("reset").addEventListener("click",reset,true);
  window.addEventListener("pageshow",event=>{if(event.persisted)reset();});
  for(const radio of d.querySelectorAll("input[name=mode]"))radio.addEventListener("change",reset,true);
})();
