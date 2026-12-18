(() => {
  "use strict";
  const d=document,id=k=>d.getElementById(k);
  const F=window.protocolNavigationFixture;
  function check(v,label){if(!v)throw Error(label);}
  const byURL=new Map(F.directory.map(x=>[x.url,x]));
  function recover(payload){
    const row=byURL.get(payload.url);
    if(!row)return [null,null,null];
    if(!Object.hasOwn(payload,"source")){
      // Receiver has the same fixed directory and can infer only unique fields.
      return [row.article,row.version,row.sections.length===1?row.sections[0]:null];
    }
    if(payload.source!==row.article)return [null,null,null];
    if(payload.version!==row.version||payload.sha!==row.sha)return [row.article,null,null];
    return [row.article,row.version,row.sections.includes(payload.location)?payload.location:null];
  }
  function select(e,v){e.value=v;e.dispatchEvent(new Event("change",{bubbles:true}));}
  function fromDOM(source,index){
    const ps=id("protocol-source"),pv=id("protocol-version"),out=id("protocol-output");
    select(ps,source);select(pv,"1");id("protocol-show").click();
    check(!out.hidden,"actual navigation visible");
    const [desc,pin]=out.querySelectorAll("p");
    const match=desc.textContent.match(/^(PMC\d+)\.(\d+) · section navigation only\./);
    const sha=pin.textContent.match(/^JATS snapshot SHA-256: ([0-9a-f]{64})$/);
    const link=out.querySelector("a");
    const items=[...out.querySelectorAll("li")];
    check(match&&sha&&link&&!link.hash&&items[index],"read versioned visible DOM and whole document link");
    return {source:match[1],version:match[2],sha:sha[1],url:link.href,location:items[index].textContent};
  }
  try{
    check(d.documentElement.dataset.protocolSectionCi==="passed","original browser controls/exports must already pass");
    const counts={article:[0,0,0],structured:[0,0,0]};
    for(const [name,source,location] of F.positive){
      const directory=F.directory.find(x=>x.article===source);
      const index=directory.sections.indexOf(location);
      check(index>=0,name+" frozen section index");
      const payload=fromDOM(source,index);
      const treatments={article:recover({url:payload.url}),structured:recover(payload)};
      const expected=[source,directory.version,location];
      for(const [arm,recovered] of Object.entries(treatments)){
        recovered.forEach((v,i)=>{if(v===expected[i])counts[arm][i]++;else check(v===null,name+" wrong nonabstention");});
      }
    }
    const p=fromDOM("PMC10169374",0);
    const other=fromDOM("PMC12335778",0);
    const variants={
      "wrong-version":{...p,version:"2"},
      "wrong-snapshot":{...p,sha:"0".repeat(64)},
      "missing-locator":{...p,location:undefined},
      "forged-scope":{...p,location:"Invented article-scope assertion · Sec4"},
      "other-source-same-id":{...p,location:other.location}
    };
    for(const name of F.negative){
      check(Object.hasOwn(variants,name),"frozen control");
      const structured=recover(variants[name]);
      check(structured[2]===null,name+" structured explicit abstention");
      if(name==="wrong-version"||name==="wrong-snapshot")check(structured[1]===null,name+" conflicting version withheld");
      check(recover({url:variants[name].url})[2]===null,name+" article carries no locator");
    }
    check(JSON.stringify(counts)===JSON.stringify({article:[4,4,0],structured:[4,4,4]}),"frozen recovery counts");
    d.documentElement.dataset.protocolNavigationBenchmark=JSON.stringify({counts,controls:F.negative.length});
  }catch(e){d.documentElement.dataset.protocolNavigationBenchmarkError=e.message;}
})();
