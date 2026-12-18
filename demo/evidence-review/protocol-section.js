(() => {
  "use strict";
  const d=document, id=k=>d.getElementById(k);
  const source=id("protocol-source"), version=id("protocol-version"), out=id("protocol-output");
  const choice=id("protocol-note-section"), note=id("protocol-note");
  let active=null;
  const snapshots=new Map([
    ["PMC10169374",Object.freeze({name:"ABLATIVE-2 protocol",version:"1",sha:"21c8286cd97764616440b35b2ebaaef566009eea88c512653d1baf0d2afd2488",
      url:"https://link.springer.com/article/10.1186/s12885-023-10910-6",
      sections:Object.freeze(["Study population · Sec4","Study outcomes · Sec5"])})],
    ["PMC12335778",Object.freeze({name:"MIRINAE protocol",version:"1",sha:"07f1ef338a37c820a4db60022c3f07dcd21365f20e8addc3d98a0cb0b3c19eb7",
      url:"https://link.springer.com/article/10.1186/s12885-025-14673-0",
      sections:Object.freeze(["Objectives and endpoints / Endpoints · Sec4","Study population / Inclusion criteria · Sec8"])})]
  ]);
  function clear(){
    out.replaceChildren();out.hidden=true;active=null;
    note.value="";note.hidden=true;choice.disabled=true;
    choice.replaceChildren(new Option("Select a chapter for a note",""));
  }
  function reset(){clear();source.value="";version.value="";}
  for(const node of [source,version])node.addEventListener("change",clear);
  id("protocol-show").addEventListener("click",()=>{
    clear();
    const rec=snapshots.get(source.value);
    if(!rec||version.value!==rec.version)return;
    const desc=d.createElement("p");
    desc.textContent=source.value+"."+rec.version+" · section navigation only. No local span verified; not exact evidence.";
    const sourcePin=d.createElement("p");
    sourcePin.textContent="JATS snapshot SHA-256: "+rec.sha;
    const list=d.createElement("ul");
    for(const label of rec.sections){const li=d.createElement("li");li.textContent=label;list.append(li);}
    const link=d.createElement("a");
    link.href=rec.url;link.target="_blank";link.rel="noopener noreferrer";link.textContent="Open publisher document (whole article)";
    out.append(desc,sourcePin,list,link);out.hidden=false;
    const sections=new Map(rec.sections.map(label=>[label.split(" · ").at(-1),label]));
    active={source:source.value,rec,sections};
    for(const [section,label] of sections)choice.append(new Option(label,section));
    choice.disabled=false;
  });
  choice.addEventListener("change",()=>{
    note.value="";note.hidden=true;
    if(!active||active.source!==source.value||active.rec.version!==version.value)return;
    const label=active.sections.get(choice.value);
    if(!label)return;
    note.value=[
      "NAVIGATION ONLY — local evidence unverified.",
      active.rec.name+" ("+active.source+"."+active.rec.version+")",
      "JATS snapshot SHA-256: "+active.rec.sha,
      "Navigation section: "+label,
      "Publisher document (whole article): "+active.rec.url
    ].join("\n");
    note.hidden=false;
  });
  for (const event of ["input","change","submit"])
    id("filters").addEventListener(event,reset,true);
  id("reset").addEventListener("click",reset,true);
  for(const radio of d.querySelectorAll("input[name=mode]"))radio.addEventListener("change",reset,true);
})();
