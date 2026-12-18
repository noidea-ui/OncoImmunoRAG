(() => {
  "use strict";
  const d=document,id=k=>d.getElementById(k);
  const BlobBefore=window.Blob, clickBefore=HTMLAnchorElement.prototype.click;
  const source=id("protocol-source"),version=id("protocol-version"),choice=id("protocol-note-section"),note=id("protocol-note");
  function check(v,msg){if(!v)throw Error(msg);}
  function choose(node,value){node.value=value;node.dispatchEvent(new Event("change",{bubbles:true}));}
  function show(s){choose(source,s);choose(version,"1");id("protocol-show").click();}
  function current(){return [id("families").querySelectorAll("[data-location]").length,
                             id("result-count").textContent,id("handoff-text").value];}
  try{
    check(d.documentElement.dataset.protocolNavigationBenchmark,"previous navigation controls passed");
    d.querySelector("input[value=public]").click();
    id("guided-query").value="EV-302 有肝转移 OS";id("filters").requestSubmit();
    const baseline=current(),exports=[];
    window.Blob=class extends BlobBefore {constructor(parts,o){super(parts,o);exports.push(parts.join(""));}};
    HTMLAnchorElement.prototype.click=function(){if(!this.download)return clickBefore.call(this);};
    id("export").click();
    show("PMC10169374");
    check(note.hidden&&!note.value&&choice.value==="","no note before explicit selection");
    choose(choice,"Sec4");
    const a=note.value;
    check(note.readOnly&&!note.hidden&&a.includes("ABLATIVE-2 protocol (PMC10169374.1)")&&a.includes("Study population · Sec4")&&
          a.includes("21c8286cd97764616440b35b2ebaaef566009eea88c512653d1baf0d2afd2488")&&
          a.includes("NAVIGATION ONLY")&&a.includes("local evidence unverified")&&
          a.includes("https://link.springer.com/article/10.1186/s12885-023-10910-6"),"first source-bound navigation note");
    choose(choice,"Sec5");
    check(note.value!==a&&note.value.includes("Study outcomes · Sec5"),"same-source sibling updates only the navigation note");
    choose(source,"PMC12335778");
    check(note.hidden&&!note.value&&choice.disabled,"source switch clears stale note");
    show("PMC12335778");choose(choice,"Sec4");
    check(note.value!==a&&note.value.includes("MIRINAE protocol (PMC12335778.1)")&&
          note.value.includes("Objectives and endpoints / Endpoints · Sec4")&&
          note.value.includes("07f1ef338a37c820a4db60022c3f07dcd21365f20e8addc3d98a0cb0b3c19eb7")&&
          !note.value.includes("Study population · Sec4"),"same section id disambiguated by source snapshot");
    id("export").click();
    check(exports.length===2&&exports[0]===exports[1]&&!exports[1].includes("NAVIGATION ONLY")&&
          JSON.stringify(baseline)===JSON.stringify(current()),"exact exported bytes, count and handoff remain identical");
    const forged=new Option("arbitrary","Sec999");choice.append(forged);choose(choice,"Sec999");
    check(note.hidden&&!note.value,"forged chapter refused");
    choose(choice,"Sec4");choose(choice,"");check(note.hidden&&!note.value,"unset chapter clears");
    choose(choice,"Sec4");choose(version,"");check(note.hidden&&!note.value&&choice.disabled,"version clears note");
    show("PMC10169374");choose(choice,"Sec4");id("guided-query").dispatchEvent(new Event("input",{bubbles:true}));
    check(note.hidden&&!note.value,"query edit clears note");
    show("PMC10169374");choose(choice,"Sec4");id("filters").requestSubmit();check(note.hidden&&!note.value,"submit clears note");
    show("PMC10169374");choose(choice,"Sec4");id("reset").click();check(note.hidden&&!note.value,"reset clears note");
    show("PMC10169374");choose(choice,"Sec4");d.querySelector("input[value=synthetic]").click();check(note.hidden&&!note.value,"mode clears note");
    d.documentElement.dataset.protocolNavigationNote="passed";
  }catch(e){d.documentElement.dataset.protocolNavigationNoteError=e.message;}
  finally{window.Blob=BlobBefore;HTMLAnchorElement.prototype.click=clickBefore;}
})();
