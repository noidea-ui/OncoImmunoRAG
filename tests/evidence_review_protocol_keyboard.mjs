// Real Chrome CDP over pipes; explicit local assets only; no packages or URLs fetched.
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {readFile,readdir} from "node:fs/promises";
import {createServer} from "node:http";
import {join} from "node:path";
import {setTimeout as delay} from "node:timers/promises";

const F=JSON.parse(await readFile(new URL("./fixtures/evidence_review_protocol_keyboard.json",import.meta.url)));
const [chrome,work]=process.argv.slice(2);
const assets=["index.html","styles.css","app.js","catalog.js","protocol-section.js","pending-page.js","pending-section.js"];
const types={html:"text/html; charset=utf-8",css:"text/css; charset=utf-8",js:"text/javascript; charset=utf-8"};
const routes=new Map();
for(const arm of ["base","treatment"])for(const f of assets){
  routes.set("/"+arm+"/"+f,[types[f.split(".").at(-1)],await readFile(join(work,arm,f))]);
}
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

function observe(){
  const o=globalThis.trace={tab:0,reverseTab:0,typed:0,nativeChanges:0,keyboardConfirm:0,pointerConfirm:0};
  document.addEventListener("keydown",event=>{
    if(!event.isTrusted)return;
    if(event.key==="Tab"){o.tab++;if(event.shiftKey)o.reverseTab++;}
  },true);
  document.addEventListener("input",event=>{
    if(event.isTrusted&&event.target.id==="guided-query")o.typed++;
  },true);
  document.addEventListener("change",event=>{
    if(event.isTrusted&&event.target.id.startsWith("protocol-"))o.nativeChanges++;
  },true);
  document.addEventListener("click",event=>{
    if(!event.isTrusted||event.target.id!=="protocol-confirm")return;
    if(event.detail===0)o.keyboardConfirm++;
    else o.pointerConfirm++;
  },true);
}

function inspect(){
  const id=k=>document.getElementById(k);
  const a=document.activeElement;
  const focus=a.id||(a.matches("input[name=mode]")?"radio-"+a.value:
    a.matches(".skip")?"skip":a===document.body?"body":a.tagName);
  const style=getComputedStyle(a);
  const box=a.getBoundingClientRect();
  const confirm=id("protocol-confirm");
  return {
    focus,isVisible:a===document.body||!a.hidden&&box.width>0&&box.height>0,
    disabled:a.disabled===true,focusVisible:a.matches(":focus-visible"),
    outline:style.outlineStyle!=="none"&&parseFloat(style.outlineWidth)>=1,
    values:["source","version","role","note-section"].map(k=>id("protocol-"+k).value),
    instructions:id("protocol-status").textContent,
    instructionsRole:id("protocol-status").getAttribute("role"),
    pending:!id("protocol-pending").hidden&&id("protocol-pending").textContent.includes("Local evidence unverified"),
    pendingRole:id("protocol-pending").getAttribute("role"),
    directoryHidden:id("protocol-output").hidden,confirmDisabled:confirm.disabled,
    note:id("protocol-note").hidden?"":id("protocol-note").value,
    readonly:id("protocol-note").readOnly,
    selection:id("protocol-note").selectionEnd-id("protocol-note").selectionStart,
    guided:id("guided-query").value,
    exportDisabled:id("export").disabled,
    count:id("result-count").textContent,
    handoff:id("handoff-text").value,
    locs:[...id("families").querySelectorAll("[data-location]")].map(e=>e.dataset.location),
    related:!!id("related-reports")?.textContent.includes("Endpoint has no verified match"),
    trace
  };
}
const equal=(a,b,message)=>assert.ok(JSON.stringify(a)===JSON.stringify(b),message);
const fileSet=async()=>new Set(await readdir(join(work,"downloads")));
const keys={
  Tab:["Tab",9],Enter:["Enter",13,"\r"],Space:["Space",32," "],
  ArrowDown:["ArrowDown",40],ArrowRight:["ArrowRight",39],Home:["Home",36],End:["End",35]
};

async function exercise(arm){
  const created=await send("Target.createTarget",{url:"about:blank"});
  const attached=await send("Target.attachToTarget",{targetId:created.targetId,flatten:true});
  const call=(method,params)=>send(method,params,attached.sessionId);
  let presses=0;
  async function script(expression){
    const r=await call("Runtime.evaluate",{expression,returnByValue:true});
    if(r.exceptionDetails)throw Error("Read-only browser snapshot failed");
    return r.result.value;
  }
  async function press(name,modifiers=0,emitText=true){
    let key=name,text,vk,code;
    if(name==="Space")key=" ";
    if(keys[name])[code,vk,text]=keys[name];
    else if(/^[a-zA-Z]$/.test(name)){
      code="Key"+name.toUpperCase();vk=name.toUpperCase().charCodeAt(0);text=name;
    }else if(/^[0-9]$/.test(name)){code="Digit"+name;vk=name.charCodeAt(0);text=name;}
    else if(name==="-"){code="Minus";vk=189;text=name;}
    else throw Error("Unexpected frozen key");
    const evt={key,code,modifiers,windowsVirtualKeyCode:vk,nativeVirtualKeyCode:vk};
    await call("Input.dispatchKeyEvent",emitText&&text?
      {...evt,type:"keyDown",text,unmodifiedText:text}:{...evt,type:"rawKeyDown"});
    await call("Input.dispatchKeyEvent",{...evt,type:"keyUp"});
    presses++;
  }
  const state=()=>script("("+inspect.toString()+")()");
  const step=(back=false)=>press("Tab",back?8:0);
  async function tabTo(name,back=false,limit=75){
    for(let i=0;i<=limit;i++){
      const s=await state();
      if(s.focus===name){assert.ok(s.isVisible&&!s.disabled,"target focus must be visible and enabled");return i;}
      assert.ok(i<limit,"native tab path did not reach "+name);
      await step(back);
    }
  }
  async function choose(index){
    await press("Home");
    for(let i=0;i<index;i++)await press("ArrowDown");
  }
  async function type(s){
    for(const c of s)await press(c===" "?"Space":c,/[A-Z]/.test(c)?8:0);
  }
  async function download(){
    const before=await fileSet();
    await press("Space");
    for(let i=0;i<100;i++){
      const fresh=[...(await fileSet())].filter(x=>!before.has(x)&&!x.endsWith(".crdownload"));
      if(fresh.length===1)return readFile(join(work,"downloads",fresh[0]));
      await delay(50);
    }
    throw Error("Native keyboard download did not produce receipt");
  }

  await call("Page.enable");
  await call("Page.bringToFront");
  await call("Page.addScriptToEvaluateOnNewDocument",{source:"("+observe.toString()+")()"});
  await call("Page.navigate",{url:origin+"/"+arm+"/index.html"});
  for(let i=0;i<=100;i++){
    if(await script("document.readyState==='complete'&&!!document.getElementById('handoff-text')"))break;
    assert.ok(i<100,"workbench did not initialize");await delay(40);
  }
  assert.equal((await state()).focus,"body");
  await step();
  const skip=await state();
  assert.ok(skip.focus==="skip"&&skip.focusVisible&&skip.isVisible&&skip.outline,"visible initial keyboard skip");
  await tabTo("protocol-source");
  await step(true);
  assert.notEqual((await state()).focus,"protocol-source","reverse tab moves normally");
  await step();
  assert.equal((await state()).focus,"protocol-source");
  await choose(1);
  await tabTo("protocol-version");
  await choose(1);
  await tabTo("protocol-show");
  await press("Enter");
  let s=await state();
  assert.ok(s.instructionsRole==="status"&&s.instructions.includes("Choose the report role")&&
    s.directoryHidden&&s.confirmDisabled&&!s.note,"missing role has visible status and no note");
  await step(true);
  assert.equal((await state()).focus,"protocol-role");
  await press("End");
  await tabTo("protocol-show");
  await press("Enter");
  s=await state();
  assert.ok(s.instructions.includes("not observed results")&&s.directoryHidden&&s.confirmDisabled&&!s.note,
    "observed results role has visible bounded guidance");
  await step(true);
  await choose(1);
  await tabTo("protocol-show");
  await press("Enter");
  await tabTo("protocol-note-section");
  await choose(1);
  s=await state();
  equal(s.values,[F.source,F.version,F.role,F.section],"native selected intended scope");
  assert.ok(s.pending&&s.pendingRole==="status"&&!s.note&&!s.confirmDisabled&&s.trace.nativeChanges>=6,
    "native selection, valid pending status and no premature note");
  await tabTo("protocol-confirm");
  assert.ok((await state()).focusVisible,"Confirm has visible keyboard focus");
  await press("Space");
  s=await state();
  assert.ok(s.note.includes("NAVIGATION ONLY")&&s.note.includes("Study population · Sec4")&&
    s.readonly&&s.selection===0&&!s.pending&&s.confirmDisabled&&s.trace.keyboardConfirm===1,
    "trusted keyboard produced readonly unselected note");
  const immediate=s.focus;
  if(arm==="treatment")assert.ok(immediate==="protocol-note"&&s.focusVisible&&s.outline,"direct visible note focus");
  const toNote=await tabTo("protocol-note",false,14);
  await step(true);
  assert.equal((await state()).focus,"protocol-cancel","reverse from note, disabled Confirm skipped");
  await step();assert.equal((await state()).focus,"protocol-note");
  await step();assert.equal((await state()).focus,"local-source","forward from note no trap");

  await tabTo("radio-synthetic",true);
  await press("ArrowRight");
  await tabTo("guided-query");
  await type(F.exact_query);
  s=await state();
  assert.ok(s.guided===F.exact_query&&!s.note&&!s.handoff&&s.exportDisabled,"native text edits reset old aids/handoff");
  await press("Enter");
  s=await state();
  equal(s.locs,[F.exact_location],"ordinary keyboard exact lookup");
  assert.ok(!s.exportDisabled&&s.handoff.includes("Figure 3B")&&s.trace.typed>=F.exact_query.length,
    "exact handoff and edit events");
  const core=[s.locs,s.count,s.handoff];
  await tabTo("export");
  const before=await download();
  await step();
  assert.ok((await state()).focus==="handoff-text"&&(await state()).focusVisible,
    "normal handoff textarea independently keyboard reachable");

  async function stageAgain(){
    await tabTo("protocol-source");
    await choose(1);await tabTo("protocol-version");await choose(1);
    await tabTo("protocol-role");await choose(1);
    await tabTo("protocol-show");await press("Enter");
    await tabTo("protocol-note-section");await choose(1);await tabTo("protocol-confirm");
    assert.ok((await state()).pending,"second confirmed-scope keyboard draft");
  }
  await stageAgain();await press("Space");
  await tabTo("protocol-note",false,14);
  s=await state();
  equal([s.locs,s.count,s.handoff],core,"active navigation note never changes existing exact proof");
  await tabTo("export",true);
  const during=await download();
  assert.ok(before.equals(during),"exact downloadable receipt bytes changed");
  assert.ok(!/NAVIGATION ONLY|Study population · Sec4/.test(during.toString()),"protocol aid leaked into JSON");

  await tabTo("guided-query",true);
  await press("a",2,false);
  await type(F.zero_query);
  s=await state();
  assert.ok(s.guided===F.zero_query&&s.exportDisabled&&!s.note&&!s.handoff,"typing invalidated old navigation and handoff");
  await press("Enter");
  s=await state();
  assert.ok(s.related&&s.locs.length===0&&!s.handoff&&!s.exportDisabled,"related-only remains ordinary zero-record export");
  await tabTo("export");
  const zero=JSON.parse((await download()).toString());
  assert.ok(zero.locations===0&&zero.reports===0&&!zero.families.length&&!zero.unbound_locations.length,
    "ordinary receipt records zero exact matches");

  // Separate trusted pointer-only activation control after completing the keyboard arm.
  await stageAgain();
  const rect=await script("(()=>{const b=document.getElementById('protocol-confirm').getBoundingClientRect();return {x:b.x+b.width/2,y:b.y+b.height/2};})()");
  await call("Input.dispatchMouseEvent",{type:"mousePressed",...rect,button:"left",buttons:1,clickCount:1});
  await call("Input.dispatchMouseEvent",{type:"mouseReleased",...rect,button:"left",buttons:0,clickCount:1});
  s=await state();
  assert.ok(s.trace.pointerConfirm===1&&s.note&&s.focus!=="protocol-note","pointer confirms without moving note focus");
  assert.ok(s.trace.reverseTab>0&&s.trace.tab>0&&s.trace.keyboardConfirm===2,"trusted keyboard trace complete");
  assert.ok(!s.handoff&&s.locs.length===0,"pointer navigation unaffected related-only");
  await send("Target.closeTarget",{targetId:created.targetId});
  return {before,result:{immediateFocus:immediate,tabsToConfirmedNote:toNote,keyboardCommands:presses,
    authenticChanges:s.trace.nativeChanges,keyboardConfirmations:s.trace.keyboardConfirm,
    pointerConfirmations:s.trace.pointerConfirm,actualExportByteParity:true,noFocusTrap:true}};
}
try{
  const browser=await send("Browser.getVersion");
  await send("Browser.setDownloadBehavior",{behavior:"allowAndName",downloadPath:join(work,"downloads")});
  const base=await exercise("base"),treatment=await exercise("treatment");
  assert.ok(base.before.equals(treatment.before),"baseline and treatment ordinary evidence receipts differ");
  console.log("NATIVE_KEYBOARD_PASS "+JSON.stringify({browser:browser.product,base:base.result,
    treatment:treatment.result,relatedOnlyZeroRecord:true,exactReceiptParityAcrossArms:true,
    noopAssessment:"No screen-reader or accessibility compliance claim",network:"loopback-only"}));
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
