"""Frozen finite bilingual navigation grammar. No observed clinical claims, no live model."""
import re
import unicodedata

SOURCES = {"PMC12335778": ["mirinae","pmc12335778"], "PMC10169374":["ablative-2","ablative 2","pmc10169374"]}
ROOT = ["main section","parent section","top-level","top level","overview","main heading","chapter itself","parent heading","父章节","父节","主章节","主标题","总章","总览","父标题","上级章节"]
CHILD = ["subsection","sub-section","child section","child heading","nested","under","within","子章节","子节","下的","之下","下属","小节","子标题"]
END = ["objective","objectives","endpoint","endpoints","outcome","outcomes","研究目标","研究目的","终点","结局"]
POP = ["population","participants","inclusion","eligibility","criteria","人群","入组","纳入","受试者"]
FOCUSED_POP = ["inclusion criteria","eligibility criteria","key inclusion","纳入标准","入组标准"]
NEG = ["not","without","except","exclude","rather than","not only","不要","不是","不含","而非","排除","别","不看","非"]
OBS = ["observed","results","efficacy estimate","response rate","hazard ratio","measured","median","结果报告","观察到","实际","疗效","结果论文","多少","具体数值","生存率"]
UNIT = {"PMC12335778":("objectives_endpoints","study_population"),"PMC10169374":("objectives_endpoints","study_population")}
FILL = "show me please find locate open where is are the a an of for in this at to navigate read from go take point which named titled study trial protocol section heading chapter document on only specifically its and the protocol version versioned data key table titles by i want looking for about under main nested child source your can could you my please just subgroup linked give let us of with full top named text v".split()
FILL_ZH = ["我想看","我想找","请问","请帮我","帮我","带我到","请","帮忙","我","只想","只看","想","查找","查","找","定位","打开","跳到","显示","看看","看","该","这篇","的","里","中","下","上","哪一节","在哪里","在哪","在","到","是","和","及","与","以及","标题","章节","这一节","这一章","一节","一章","目录","方案","试验","研究","文档","那一节","这个","那个","对应","只","具体","部分","一下","有关","有关的","请给我","给我","两个","两者","还是","或"]
def norm(x):
    return unicodedata.normalize("NFKC", x).casefold().replace("–","-").replace("—","-").replace("‑","-")
def pattern(x):
    return (r"(?<![a-z0-9])" if x[0].isascii() else "") + re.escape(x) + (r"(?![a-z0-9])" if x[-1].isascii() else "")
def anyof(text, xs):
    return any(re.search(pattern(x),text) for x in xs)
def strip_vocab(text, xs):
    for w in sorted(set(xs),key=len,reverse=True):
        text=re.sub(pattern(w)," ",text)
    return text
VER=re.compile(r"(?<![a-z0-9])(?:v(?:ersion)?\.?\s*|ver\.?\s*)(\d+(?:\.\d+)?)|(?:版本\s*|第\s*)(\d+(?:\.\d+)?)(?:\s*版)?|(?<=pmc12335778)\.(\d+)|(?<=pmc10169374)\.(\d+)|(?<![a-z0-9.])(\d+)\s*版")
def features(text):
    t=norm(text)
    docs=[d for d,aliases in SOURCES.items() if anyof(t,aliases)]
    vv=sorted(set(next(x for x in m.groups() if x is not None) for m in VER.finditer(t)))
    es=anyof(t,END); ps=anyof(t,POP)
    cat=("endpoint" if es else "population") if es!=ps else None
    d=docs[0] if len(docs)==1 else None
    v=vv[0] if len(vv)==1 else None
    root,child=anyof(t,ROOT),anyof(t,CHILD)
    namedroot=anyof(t,["objectives and endpoints","研究目标与终点","研究目的与终点"])
    if not child and namedroot: root=True
    if anyof(t,FOCUSED_POP) and not root: child=True
    path=None if root==child or not cat else ([] if root else ["objectives_endpoints" if es else "study_population"])
    rest=VER.sub(" ",t)
    vocab=sum(SOURCES.values(),[])+ROOT+CHILD+END+POP+FOCUSED_POP+NEG+OBS+FILL+FILL_ZH
    rest=strip_vocab(rest,vocab)
    residual=re.sub(r"[\s.,!?，。？、:：;；/\\()（）“”「」'\x22-]+","",rest)
    if anyof(t,OBS) or anyof(t,NEG): status="unsupported"
    elif len(docs)>1 or len(vv)>1 or es and ps or root and child:status="conflict"
    elif not d or not v or not cat:status="clarify"
    elif v!="1" or residual:status="unsupported"
    else:status="eligible"
    # Lexical tokens derived ONLY from raw user text. All arms get same string & ranked pool.
    lex=re.findall(r"[a-z]+",t)
    for words,tokens in [(["终点"],["endpoints"]),(["结局"],["outcomes"]),(["目的","目标","总览"],["objectives"]),(["人群","受试者"],["study","population"]),(["纳入","入组"],["key","inclusion","criteria"])]:
        if anyof(t,words):lex+=tokens
    return dict(doc=d,version=v,category=cat,path=path,status=status), " ".join(lex)
