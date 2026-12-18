(() => {
  "use strict";
  const d=document,id=k=>d.getElementById(k);
  const F=window.protocolNoteReceiverFixture;
  const D=window.protocolNavigationFixture.directory;
  const byURL=new Map(D.map(x=>[x.url,x]));
  const names=new Map([["PMC10169374","ABLATIVE-2 protocol"],["PMC12335778","MIRINAE protocol"]]);
  const warning="NAVIGATION ONLY — local evidence unverified.";
  const no=(status)=>({status,fields:[null,null,null]});
  function check(v,msg){if(!v)throw Error(msg);}
  function linkReceiver(url,want){
    const row=byURL.get(url);
    if(!row)return no("unidentified_article");
    if(row.article!==want.article)return no("wrong_article_scope");
    if(!want.location)return {status:"inferred_article_version_locator_missing",fields:[row.article,row.version,null]};
    const location=row.sections.includes(want.location)?want.location:null;
    return {status:location?"inferred_from_explicit_request":"unresolved_request",fields:[row.article,row.version,location]};
  }
  function noteReceiver(text,want){
    if(typeof text!=="string"||text.length>1000)return no("malformed_note");
    const lines=text.split("\n");
    if(lines[0]!==warning)return no("warning_missing_or_wrong");
    if(lines.length===4&&!lines.some(x=>x.startsWith("Navigation section: ")))return no("locator_missing");
    if(lines.length!==5)return no("malformed_note");
    const src=lines[1].match(/^([^()]+) \((PMC\d+)\.(\d+)\)$/);
    const sha=lines[2].match(/^JATS snapshot SHA-256: ([0-9a-f]{64})$/);
    const loc=lines[3].match(/^Navigation section: ([^\r\n]+)$/);
    const url=lines[4].match(/^Publisher document \(whole article\): (https:\/\/[^\s]+)$/);
    if(!src||!sha||!loc||!url)return no("malformed_note");
    const row=byURL.get(url[1]);
    if(!row||row.article!==src[2]||names.get(src[2])!==src[1]||row.article!==want.article)return no("wrong_article_scope");
    if(row.version!==src[3]||row.sha!==sha[1])return {status:"snapshot_contradiction",fields:[row.article,null,null]};
    if(!row.sections.includes(loc[1])||want.location&&want.location!==loc[1])
      return {status:"locator_contradiction",fields:[row.article,row.version,null]};
    return {status:"navigation_only",fields:[row.article,row.version,loc[1]]};
  }
  function change(el,val){el.value=val;el.dispatchEvent(new Event("change",{bubbles:true}));}
  function fromDOM(source,section){
    change(id("protocol-source"),source);change(id("protocol-version"),"1");id("protocol-show").click();
    change(id("protocol-note-section"),section);
    const textarea=id("protocol-note");
    const link=id("protocol-output").querySelector("a");
    check(textarea.readOnly&&!textarea.hidden&&link&&!link.hash,"actual readonly note and whole source link available");
    return [textarea.value,link.href];
  }
  try{
    check(d.documentElement.dataset.protocolNavigationNote==="passed","original browser controls preserved");
    const counts={link:[0,0,0],note:[0,0,0]};
    for(const [name,source,sec,requested] of F.positive){
      const row=D.find(x=>x.article===source);
      const target=row.sections.find(x=>x.endsWith(" · "+sec));
      const [note,url]=fromDOM(source,sec);
      const expected=[source,row.version,target], want={article:source,location:requested};
      for(const [arm,effect] of Object.entries({link:linkReceiver(url,want),note:noteReceiver(note,want)})){
        effect.fields.forEach((v,i)=>{if(v===expected[i])counts[arm][i]++;else check(v===null,name+" wrong positive");});
      }
    }
    const [intact,url]=fromDOM("PMC10169374","Sec4");
    const [sibling]=fromDOM("PMC10169374","Sec5");
    const [foreign,otherURL]=fromDOM("PMC12335778","Sec4");
    const lines=intact.split("\n");
    const want={article:"PMC10169374", location:"Study population · Sec4"};
    const variants={
      "valid-sibling-wrong-intent":[sibling,url,"locator_contradiction"],
      "other-source-same-Sec4":[foreign,otherURL,"wrong_article_scope"],
      "digest-forged":[intact.replace(/[0-9a-f]{64}/,"0".repeat(64)),url,"snapshot_contradiction"],
      "version-stale":[intact.replace("PMC10169374.1","PMC10169374.2"),url,"snapshot_contradiction"],
      "chapter-missing":[lines.filter((_,i)=>i!==3).join("\n"),url,"locator_missing"],
      "extra-line":[intact+"\nMalformed extra details",url,"malformed_note"],
      "conflicting-chapter-lines":[lines.slice(0,4).join("\n")+"\nNavigation section: Study outcomes · Sec5\n"+lines[4],url,"malformed_note"],
      "warning-missing":[lines.slice(1).join("\n"),url,"warning_missing_or_wrong"],
      "warning-forged":[intact.replace(warning,"VERIFIED MEDICAL EVIDENCE"),url,"warning_missing_or_wrong"]
    };
    const types={};
    let falsePromotions=0,linkInferred=0;
    for(const name of F.controls){
      const [note,providedURL,type]=variants[name];
      const got=noteReceiver(note,want);
      check(got.status===type&&got.fields[2]===null,name+" no promotion");
      if(got.fields[2]!==null)falsePromotions++;
      const inferred=linkReceiver(providedURL,want);
      if(inferred.fields[2]===want.location)linkInferred++;
      types[type]=(types[type]||0)+1;
    }
    check(JSON.stringify(counts)===JSON.stringify({link:[4,4,2],note:[4,4,4]}),"frozen context-aware recovery");
    check(linkInferred===8&&falsePromotions===0,"bare correct article is not a contradiction");
    d.documentElement.dataset.protocolNoteReceiver=JSON.stringify({counts,controls:F.controls.length,
      noteControlStates:types,falseNotePromotions:falsePromotions,linkInferredControls:linkInferred});
  }catch(e){d.documentElement.dataset.protocolNoteReceiverError=e.message;}
})();
