// Real Chrome CDP over pipes; explicit local assets only; no packages or URLs fetched.
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {readFile} from "node:fs/promises";
import {createServer} from "node:http";
import {join} from "node:path";
import {setTimeout as delay} from "node:timers/promises";

const F=JSON.parse(await readFile(new URL("./fixtures/evidence_review_browser_restoration.json",import.meta.url)));
const [chrome,work]=process.argv.slice(2);
const assets=["index.html","styles.css","app.js","catalog.js","protocol-section.js","pending-page.js","pending-section.js"];
const types={html:"text/html; charset=utf-8",css:"text/css; charset=utf-8",js:"text/javascript; charset=utf-8"};
const routes=new Map();
for(const arm of ["base","treatment"])for(const f of assets){
  routes.set("/"+arm+"/"+f,[types[f.split(".").at(-1)],await readFile(join(work,arm,f))]);
}
routes.set("/away.html",[types.html,"<!doctype html><meta charset=utf-8><title>Offline away page</title>"]);
const server=createServer((req,res)=>{
  const entry=req.method==="GET"&&routes.get(req.url);
  if(!entry){res.writeHead(404);res.end();return;}
  res.writeHead(200,{"Content-Type":entry[0]});res.end(entry[1]);
});
await new Promise(r=>server.listen(0,"127.0.0.1",r));
const origin="http://127.0.0.1:"+server.address().port;
const child=spawn(chrome,["--headless=new","--no-sandbox","--disable-dev-shm-usage",
  "--disable-background-networking","--disable-component-update","--disable-sync","--no-first-run",
  "--remote-debugging-pipe","--user-data-dir="+join(work,"chrome")],
  {stdio:["ignore","ignore","ignore","pipe","pipe"]});
let remaining=Buffer.alloc(0), serial=0;
const waiting=new Map();
const send=(method,params={},sessionId)=>{
  const id=++serial;
  return new Promise((resolve,reject)=>{
    waiting.set(id,{resolve,reject});
    child.stdio[3].write(JSON.stringify({id,method,params,...(sessionId?{sessionId}:{})})+"\0");
  });
};
child.on("exit",()=>{for(const wait of waiting.values())wait.reject(Error("Chrome terminated"));});
child.stdio[4].on("data",chunk=>{
  remaining=Buffer.concat([remaining,chunk]);
  let split;
  while((split=remaining.indexOf(0))>=0){
    const packet=JSON.parse(remaining.subarray(0,split).toString());
    remaining=remaining.subarray(split+1);
    const wait=waiting.get(packet.id);
    if(wait){waiting.delete(packet.id);packet.error?wait.reject(Error("CDP rejected method")):wait.resolve(packet.result);}
  }
});
function bootstrap(){
  globalThis.track={boot:performance.timeOrigin,shows:[],clicks:0};
  addEventListener("pageshow",e=>track.shows.push({persisted:e.persisted,trusted:e.isTrusted}));
  document.addEventListener("click",e=>{if(e.isTrusted&&e.target.id==="protocol-confirm")track.clicks++;},true);
  const BuiltinBlob=Blob, anchor=HTMLAnchorElement.prototype.click;
  globalThis.captured=[];
  window.Blob=class extends BuiltinBlob{
    constructor(parts,meta){super(parts,meta);captured.push(parts.join(""));}
  };
  HTMLAnchorElement.prototype.click=function(){if(!this.download)anchor.call(this);};
}
function helper(){
  const id=x=>document.getElementById(x);
  const set=(f,v)=>{id(f).value=v;id(f).dispatchEvent(new Event("change",{bubbles:true}));};
  const query=q=>{
    const mode=document.querySelector("input[value=public]");
    if(!mode.checked)mode.click();
    id("guided-query").value=q;id("filters").requestSubmit();
  };
  const draft=(n)=>{
    set("protocol-source",n.source);set("protocol-version",n.version);set("protocol-role",n.role);
    id("protocol-show").click();set("protocol-note-section",n.chapter);
  };
  const pages=n=>{
    set("pending-snapshot",id("pending-source-option").value);set("pending-page",n.physical_page);id("pending-show").click();
    set("local-source",n.local_source);set("local-version",n.local_version);set("local-section",n.local_section);id("local-show").click();
  };
  const marks=()=>({note:!id("protocol-note").hidden&&id("protocol-note").readOnly&&!!id("protocol-note").value,
    pending:!id("protocol-pending").hidden&&!!id("protocol-pending").textContent,
    page:!id("pending-output").hidden&&!!id("pending-output").textContent,
    section:!id("local-output").hidden&&!!id("local-output").textContent,
    blank:!id("protocol-note").value&&id("protocol-note").hidden&&id("protocol-pending").hidden
      &&id("protocol-confirm").disabled&&id("protocol-output").hidden
      &&!id("protocol-source").value&&!id("protocol-version").value&&!id("protocol-role").value
      &&id("pending-output").hidden&&!id("pending-output").textContent
      &&id("local-output").hidden&&!id("local-output").textContent});
  const exact=()=>[...id("families").querySelectorAll("[data-location]")].map(e=>e.dataset.location);
  const proof=()=>{
    id("export").click();
    return {locs:exact(),count:id("result-count").textContent,handoff:id("handoff-text").value,
      exportEnabled:!id("export").disabled,receipt:captured.at(-1),article:id("families").querySelector("a.source-link")?.href};
  };
  const related=()=>{
    const r=id("related-reports"), before=captured.length;
    id("export").click();
    const payload=captured.length===before+1?captured.at(-1):"";
    const receipt=payload?JSON.parse(payload):null;
    const zeroReceipt=!!receipt&&receipt.reports===0&&receipt.locations===0&&receipt.families.length===0
      &&receipt.unbound_locations.length===0&&!/NAVIGATION ONLY|Table 66|Span A|ev302-f3b/.test(payload);
    return {locations:exact().length,count:id("result-count").textContent.startsWith("0 report(s)"),
      zeroReceipt,handoff:!id("handoff-text").value,reasons:!!r?.textContent.includes("Endpoint has no verified match")};
  };
  return {id,set,query,draft,pages,marks,proof,related};
}
const same=(a,b,n)=>assert.ok(JSON.stringify(a)===JSON.stringify(b),n); // do not print receipt content on mismatch
const count=s=>+s.note + +s.page + +s.section;
async function armTest(arm){
  const created=await send("Target.createTarget",{url:"about:blank"});
  const attached=await send("Target.attachToTarget",{targetId:created.targetId,flatten:true});
  const call=(m,p)=>send(m,p,attached.sessionId);
  await call("Page.enable");
  await call("Page.bringToFront");
  await call("Page.addScriptToEvaluateOnNewDocument",{source:"("+bootstrap.toString()+")()"});
  const evaluate=async(expression)=>{
    const r=await call("Runtime.evaluate",{expression,returnByValue:true});
    if(r.exceptionDetails)throw Error("Browser evaluation failed");
    return r.result.value;
  };
  const run=expr=>evaluate("(()=>{const h=("+helper.toString()+")();const f="+JSON.stringify(F)+";"+expr+"})()");
  async function ready(path){
    for(let i=0;i<120;i++){
      let doc;
      try{
        doc=await evaluate("({path:location.pathname,complete:document.readyState==='complete',track:globalThis.track, type:performance.getEntriesByType('navigation')[0]?.type})");
      }catch{}
      if(doc?.path===path&&doc.complete&&doc.track?.shows.length)return doc;
      await delay(50);
    }
    throw Error("Native navigation did not complete");
  }
  async function history(offset,path){
    const nav=await call("Page.getNavigationHistory",{});
    const entry=nav.entries[nav.currentIndex+offset];
    assert.ok(entry?.url===origin+path,"history target");
    await call("Page.navigateToHistoryEntry",{entryId:entry.id});
    return ready(path);
  }
  const route="/"+arm+"/index.html";
  await call("Page.navigate",{url:origin+route});
  const boot=(await ready(route)).track.boot;
  await run("h.query(f.exact_query);");
  const proof=await run("return h.proof();");
  assert.ok(proof.locs[0]===F.exact_location&&proof.locs.length===1&&proof.exportEnabled&&
    proof.handoff.includes("Figure 3B")&&proof.receipt&&proof.article,"initial exact proof");
  const prepare=async()=>{
    await run("h.draft(f.navigation);h.pages(f.navigation);h.id('protocol-confirm').focus();");
    const pending=await run("return h.marks();");
    assert.ok(pending.pending&&!pending.note&&pending.page&&pending.section,"three staged aids");
    assert.ok(await run("return document.activeElement===h.id('protocol-confirm');"),"confirmation is focused");
    const key={key:" ",code:"Space",windowsVirtualKeyCode:32,nativeVirtualKeyCode:32};
    await call("Input.dispatchKeyEvent",{...key,type:"keyDown",text:" ",unmodifiedText:" "});
    await call("Input.dispatchKeyEvent",{...key,type:"keyUp"});
    const s=await run("return {marks:h.marks(),clicks:track.clicks};");
    assert.ok(count(s.marks)===3&&!s.marks.pending&&s.clicks>0,"keyboard generated genuine confirmation click");
  };
  await prepare();
  same(await run("return h.proof();"),proof,"auxiliary workflow changed exact receipt");
  const last=await run("return [track.boot,track.shows.length];");
  await call("Page.navigate",{url:origin+"/away.html"});
  await ready("/away.html");
  const firstBack=await history(-1,route);
  const backKinds=[];
  async function checkBack(doc,before,seq){
    const event=doc.track.shows.at(-1);
    const m=await run("return h.marks();");
    if(doc.track.boot===before&&doc.track.shows.length>seq&&event?.trusted&&event?.persisted){
      if(arm==="base")assert.ok(count(m)===3,"persisted base should show old aids");
      else assert.ok(m.blank,"persisted treatment failed to clear navigation aids");
      same(await run("return h.proof();"),proof,"retained evidence receipt bytes changed");
      backKinds.push("native-persisted");
    }else{
      assert.ok(doc.track.boot!==before&&event?.trusted&&!event.persisted&&doc.type==="back_forward",
         "unknown browser restoration result");
      assert.ok(count(m)===0&&!m.pending,"cold revisit must not retain old derived aids");
      await run("h.query(f.exact_query);");
      same(await run("return h.proof();"),proof,"ordinary re-query after cold revisit changed exact receipt");
      backKinds.push("cold-back-forward_then-re-query");
    }
  }
  await checkBack(firstBack,last[0],last[1]);
  await prepare();
  const preForward=await run("return [track.boot,track.shows.length];");
  await history(1,"/away.html");
  await checkBack(await history(-1,route),preForward[0],preForward[1]);
  console.log("NATIVE_HISTORY "+JSON.stringify({arm,backKinds}));

  await prepare();
  await evaluate("dispatchEvent(new PageTransitionEvent('pageshow',{persisted:false}))");
  assert.ok(count(await run("return h.marks();"))===3,"nonpersisted event must not reset");
  await evaluate("dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))");
  assert.ok((await evaluate("track.shows.at(-1).trusted"))===false,"synthetic event must be labeled untrusted");
  const forced=await run("return h.marks();");
  assert.ok(arm==="base"?count(forced)===3:forced.blank,"synthetic persisted projection");
  same(await run("return h.proof();"),proof,"simulated restore touched exact proof");
  await run("h.draft(f.navigation);h.pages(f.navigation);");
  assert.ok((await run("return h.marks();")).pending,"fresh draft after restore");
  await evaluate("dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))");
  assert.ok((await run("return h.marks();")).pending===(arm==="base"),"pending stage policy");
  for(const [field,value] of [["protocol-source","PMC12335778"],["protocol-version",""],["protocol-role","observed-results"]]){
    await prepare();
    const m=await run("h.set("+JSON.stringify(field)+","+JSON.stringify(value)+");return h.marks();");
    assert.ok(!m.note&&!m.pending&&m.page&&m.section,"protocol-only change should clear only protocol aid");
  }
  await prepare();
  const changed=await run("h.query(f.nonexact_query);return {marks:h.marks(),related:h.related()};");
  assert.ok(changed.marks.blank&&changed.related.locations===0&&changed.related.count&&
    changed.related.zeroReceipt&&changed.related.handoff&&changed.related.reasons,"related-only zero-record receipt and stale isolation");
  await run("h.query(f.exact_query);");
  same(await run("return h.proof();"),proof,"fresh evidence handoff/export mismatch");
  assert.ok(boot>0,"instrumented initial boot");
  await send("Target.closeTarget",{targetId:created.targetId});
  return {backKinds,simulatedPersistedAuxiliaryViews:count(forced),keyboard:true,unchangedExactProof:true};
}
try{
  const browser=await send("Browser.getVersion");
  const base=await armTest("base"),treatment=await armTest("treatment");
  console.log("BROWSER_RESTORATION_PASS "+JSON.stringify({browser:browser.product,base,treatment,
    separateSyntheticEvent:true,relatedOnlyHandoff:false,relatedOnlyZeroRecordExport:true,network:"loopback-only test server"}));
}finally{
  if(child.exitCode===null){
    const exited=new Promise(resolve=>child.once("exit",resolve));
    void send("Browser.close").catch(()=>{});
    await Promise.race([exited,delay(2500)]);
    if(child.exitCode===null){child.kill("SIGKILL");await exited;}
  }
  server.closeAllConnections();
  await new Promise(resolve=>server.close(resolve));
}
