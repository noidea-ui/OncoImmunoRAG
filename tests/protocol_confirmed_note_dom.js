// Driver loaded into both the actual base page and treatment page by isolated Chrome CI.
(() => {
  "use strict";
  const d=document, id=k=>d.getElementById(k), root=d.documentElement;
  const F=window.protocolConfirmedNoteCases;
  const source=id("protocol-source"), version=id("protocol-version"), role=id("protocol-role");
  const choice=id("protocol-note-section"), note=id("protocol-note"), pending=id("protocol-pending");
  const confirm=id("protocol-confirm"), section=id("protocol-output"), candidate=!!role;
  const HeldBlob=window.Blob, heldClick=HTMLAnchorElement.prototype.click;
  const warnings="NAVIGATION ONLY — local evidence unverified.";
  const counts={eligible:0,drafts:0,confirmed:0,roleNotes:{},stale:0,stalePending:0};
  const realNotes=[];
  function check(x,m){if(!x)throw Error(m);}
  function set(el,value){el.value=value;el.dispatchEvent(new Event("change",{bubbles:true}));}
  function visibleNote(){return !note.hidden && note.readOnly && note.value.length>0;}
  function noNote(){return note.hidden && !note.value;}
  function noPreview(){return !candidate || pending.hidden && !pending.textContent && confirm.disabled;}
  function load(src="PMC10169374",ver="1",wantRole="protocol-plan") {
    set(source,src);set(version,ver);if(role)set(role,wantRole);
    id("protocol-show").click();
  }
  function exactSearch(){
    d.querySelector("input[value=public]").click();
    id("guided-query").value="EV-302 有肝转移 OS";
    id("filters").requestSubmit();
  }
  function exactState(){
    return [
      [...id("families").querySelectorAll("[data-location]")].map(x=>x.dataset.location),
      id("result-count").textContent, id("handoff-text").value, id("export").disabled
    ];
  }
  function resetCase(action,carry){
    exactSearch();
    load();set(choice,"Sec4");
    if(candidate && carry==="confirmed")confirm.click();
    check(carry==="pending" ? noNote()&&!noPreview() : visibleNote(),action+" starts with fresh state");
    switch(action){
      case "source":set(source,"PMC12335778");break;
      case "version":set(version,"");break;
      case "new-query-input":id("guided-query").value="new query";id("guided-query").dispatchEvent(new Event("input",{bubbles:true}));break;
      case "new-query-submit":id("filters").requestSubmit();break;
      case "mode":d.querySelector("input[value=synthetic]").click();break;
      case "global-reset":id("reset").click();break;
      case "chapter-change":set(choice,"Sec5");break;
      case "forged-chapter":choice.append(new Option("arbitrary","Sec999"));set(choice,"Sec999");break;
      case "role-change":set(role,"observed-results");break;
      case "forged-source-on-confirm":source.value="PMC12335778";confirm.click();break;
      case "cancel":id("protocol-cancel").click();break;
      default:throw Error("unexpected frozen control");
    }
    check(noNote(),action+" removes old note");
    if(action==="chapter-change"){
      check(!pending.hidden&&!confirm.disabled&&pending.textContent.includes("Study outcomes · Sec5")&&
        !pending.textContent.includes("Study population · Sec4"),"chapter change starts new scoped draft");
      return;
    }
    check(noPreview(),action+" removes or invalidates old draft");
    if(candidate)confirm.click();
    check(noNote(),action+" cannot reconfirm old selection");
    if(["source","version","new-query-input","new-query-submit","mode","global-reset","role-change","cancel","forged-source-on-confirm"].includes(action)){
      check(choice.disabled&&choice.value===""&&section.hidden,action+" clears chapter view");
    }
    if(action==="cancel")check(!source.value&&!version.value&&!role.value,"cancel clears draft form");
  }
  try{
    check(F&&F.base==="1694aa88bdc5bd7f0daf5478a8223cabc869acd6","frozen base");
    exactSearch();
    const baseline=JSON.stringify(exactState()), outputs=[];
    check(exactState()[0].join(",")==="ev302-f3b" && !id("export").disabled,"exact workflow fixture");
    window.Blob=class extends HeldBlob {constructor(parts,o){super(parts,o);outputs.push(parts.join(""));}};
    HTMLAnchorElement.prototype.click=function(){if(!this.download)return heldClick.call(this);};
    id("export").click();

    for(const [src,ver,sec,label] of F.positives){
      load(src,ver);
      check(!section.hidden&&choice.value===""&&noNote()&&noPreview(),"nothing copied before chapter selection");
      check(choice.options.length===3,"unchanged two chapters per protocol");
      set(choice,sec);
      counts.eligible++;
      if(candidate){
        check(noNote()&&!pending.hidden&&!confirm.disabled&&pending.textContent.includes("Protocol plan")&&
              pending.textContent.includes(src+"."+ver)&&pending.textContent.includes(label)&&
              pending.textContent.includes("Local evidence unverified"),"bounded source/version/role/path preview");
        counts.drafts++;confirm.click();
        check(noPreview(),"affirmative click consumes pending state");
      }
      check(visibleNote(),"only navigation note available");
      const lines=note.value.split("\n");
      const link=section.querySelector("a");
      check(lines.length===5&&lines[0]===warnings&&lines[1].endsWith("("+src+"."+ver+")")&&
            /^JATS snapshot SHA-256: [0-9a-f]{64}$/.test(lines[2])&&
            lines[3]==="Navigation section: "+label&&link&&!link.hash&&
            lines[4]==="Publisher document (whole article): "+link.href,"receipt keeps only pinned article and path");
      realNotes.push(note.value);counts.confirmed++;
    }
    for(const [label,wantRole,baseExpected,newExpected] of F.roleCases){
      load("PMC10169374","1",wantRole);
      const shouldGet=candidate?newExpected:baseExpected;
      set(choice,"Sec4");if(candidate)confirm.click();
      check(visibleNote()===shouldGet,"role scenario "+label);
      if(!shouldGet)check(choice.disabled&&section.hidden&&noPreview()&&id("protocol-status").textContent,
                          "missing or unsupported role shows guidance only");
      counts.roleNotes[label]=Number(visibleNote());
    }
    id("export").click();
    check(outputs.length===2&&outputs[0]===outputs[1]&&!outputs[1].includes("NAVIGATION ONLY")&&
          baseline===JSON.stringify(exactState()),"exact state and actual JSON Blob bytes invariant");
    // Opaque transport within temporary CI DOM: checked for exact equality between arms, never printed.
    root.dataset.protocolConfirmedParity=btoa(unescape(encodeURIComponent(JSON.stringify([realNotes,outputs[0]]))));
    const baselineShared=new Set(["source","version","new-query-input","new-query-submit","mode","global-reset","forged-chapter"]);
    for(const action of F.invalidate){
      if(candidate){
        resetCase(action,"pending");counts.stalePending++;
        if(action!=="forged-source-on-confirm"){resetCase(action,"confirmed");counts.stale++;}
      }else if(baselineShared.has(action)){
        resetCase(action,"confirmed");counts.stale++;
      }
    }
    const tally=candidate?[4,4,4,10,11]:[4,0,4,7,0];
    check(JSON.stringify(Object.values(counts).filter(v=>typeof v==="number"))===JSON.stringify(tally),"frozen interaction tally");
    root.dataset.protocolConfirmedResult=(candidate?"confirm":"base")+":"+JSON.stringify(counts);
  }catch(e){root.dataset.protocolConfirmedError=e.message;}
  finally{window.Blob=HeldBlob;HTMLAnchorElement.prototype.click=heldClick;}
})();
