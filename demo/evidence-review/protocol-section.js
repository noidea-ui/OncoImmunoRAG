(() => {
  "use strict";
  const d=document, id=k=>d.getElementById(k);
  const source=id("protocol-source"), version=id("protocol-version"), out=id("protocol-output");
  const choice=id("protocol-note-section"), note=id("protocol-note");
  const role=id("protocol-role"), status=id("protocol-status"), preview=id("protocol-pending");
  const confirm=id("protocol-confirm"), cancel=id("protocol-cancel");
  const plan="protocol-plan";
  let active=null, pending=null;
  const snapshots=new Map([
    ["PMC10169374",Object.freeze({name:"ABLATIVE-2 protocol",version:"1",sha:"21c8286cd97764616440b35b2ebaaef566009eea88c512653d1baf0d2afd2488",
      url:"https://link.springer.com/article/10.1186/s12885-023-10910-6",
      sections:Object.freeze(["Study population · Sec4","Study outcomes · Sec5"])})],
    ["PMC12335778",Object.freeze({name:"MIRINAE protocol",version:"1",sha:"07f1ef338a37c820a4db60022c3f07dcd21365f20e8addc3d98a0cb0b3c19eb7",
      url:"https://link.springer.com/article/10.1186/s12885-025-14673-0",
      sections:Object.freeze(["Objectives and endpoints / Endpoints · Sec4","Study population / Inclusion criteria · Sec8"])})]
  ]);
  function clearDraft(){
    note.value="";note.hidden=true;pending=null;confirm.disabled=true;
    preview.textContent="";preview.hidden=true;status.textContent="";
  }
  function clear(){
    clearDraft();
    out.replaceChildren();out.hidden=true;active=null;choice.disabled=true;
    choice.replaceChildren(new Option("Select a chapter for a note",""));
  }
  function reset(){clear();source.value="";version.value="";role.value="";}
  for(const node of [source,version,role])node.addEventListener("change",clear);
  cancel.addEventListener("click",reset);
  id("protocol-show").addEventListener("click",()=>{
    clear();
    if(role.value!==plan){
      status.textContent=role.value==="observed-results"
        ?"This directory lists trial protocol sections only, not observed results. / 此目录只导航试验方案，不提供实际结果。"
        :"Choose the report role before viewing sections. / 请先选择报告类型。";
      return;
    }
    const rec=snapshots.get(source.value);
    if(!rec||version.value!==rec.version){
      status.textContent="Select a protocol and its pinned version. / 请选择方案和固定版本。";
      return;
    }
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
    active={source:source.value,role:role.value,rec,sections};
    for(const [section,label] of sections)choice.append(new Option(label,section));
    choice.disabled=false;
  });
  function displayedSelection(){
    if(!active||active.source!==source.value||active.rec.version!==version.value||
      active.role!==plan||role.value!==plan)return null;
    const label=active.sections.get(choice.value);
    return label && choice.selectedOptions[0]?.textContent===label ? label : null;
  }
  choice.addEventListener("change",()=>{
    // Disabled controls cannot supersede the guidance for a missing or unsupported role.
    if(choice.disabled)return;
    clearDraft();
    const label=displayedSelection();
    if(!label)return;
    pending={active,section:choice.value,label};
    preview.textContent="Pending navigation / 待确认导航 · Protocol plan · "+active.source+"."+active.rec.version+
      " · "+label+" · Local evidence unverified.";
    preview.hidden=false;confirm.disabled=false;
  });
  confirm.addEventListener("click",event=>{
    const continueKeyboardPath=event.isTrusted&&event.detail===0&&d.activeElement===confirm&&confirm.matches(":focus-visible");
    const label=displayedSelection();
    if(!pending||pending.active!==active||pending.section!==choice.value||pending.label!==label||!label){
      clear();
      return;
    }
    note.value=[
      "NAVIGATION ONLY — local evidence unverified.",
      active.rec.name+" ("+active.source+"."+active.rec.version+")",
      "JATS snapshot SHA-256: "+active.rec.sha,
      "Navigation section: "+label,
      "Publisher document (whole article): "+active.rec.url
    ].join("\n");
    note.hidden=false;pending=null;confirm.disabled=true;
    preview.textContent="";preview.hidden=true;
    status.textContent="Navigation note prepared; local evidence remains unverified. / 导航便笺已就绪，未核验局部原文。";
    if(continueKeyboardPath)note.focus();
  });
  for (const event of ["input","change","submit"])
    id("filters").addEventListener(event,reset,true);
  id("reset").addEventListener("click",reset,true);
  window.addEventListener("pageshow",event=>{if(event.persisted)reset();});
  for(const radio of d.querySelectorAll("input[name=mode]"))radio.addEventListener("change",reset,true);
})();
