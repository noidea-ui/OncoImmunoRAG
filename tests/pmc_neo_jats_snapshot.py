"""Verify two permitted, pinned JATS assets; emit only structural counts."""
from collections import Counter
import hashlib
import json
import re
from urllib.request import build_opener, Request
from urllib.error import URLError
from xml.etree import ElementTree as ET
from pmc_cloud_metadata_preflight import HOST, NoRedirect

LIMIT = 8 * 1024 * 1024
PINS = (
    ("PMC8343924","34362344","10.1186/s12885-021-08601-1","43a7f11bbdcdc9bce8d03b1f3677a435"),
    ("PMC13375581","42350643","10.1038/s41591-026-04453-z","603631f5416bac8dff09fc87c50a50b5"),
)
# Remove a narrowly recognized inert external JATS declaration, never use its DTD.
DT = re.compile(r'''\A(\s*(?:<\?xml[^?]*\?>\s*)?)<!DOCTYPE\s+article\s+PUBLIC\s+["']-//NLM//DTD JATS [A-Za-z0-9 .()/-]+//EN["']\s+["'](?:https?://jats\.nlm\.nih\.gov/[A-Za-z0-9/._-]+/)?JATS-[A-Za-z0-9._-]+\.dtd["']\s*>''')

def parse(raw):
    text = raw.decode("utf-8-sig")
    if len(raw) > LIMIT or "\x00" in text:
        raise ValueError("encoding_or_bound")
    text = DT.sub(r"\1", text, count=1)
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.I):
        raise ValueError("unapproved_declaration")
    return ET.fromstring(text)

def local(tag):
    return tag.rsplit("}",1)[-1]

def inventory(root, pin):
    pmc, pmid, doi, _ = pin
    if local(root.tag) != "article":
        raise ValueError("unexpected_root")
    metadata = root.find("./front/article-meta")
    if metadata is None:
        raise ValueError("missing_article_meta")
    ids = {}
    for elt in metadata.findall("article-id"):
        ids.setdefault(elt.get("pub-id-type",""), set()).add((elt.text or "").strip().lower())
    pmcs = ids.get("pmc",set()) | ids.get("pmcid",set())
    if pmcs and any(value not in {pmc.lower(),pmc[3:]} for value in pmcs):
        raise ValueError("wrong_pmcid")
    if ids.get("doi") != {doi} or ids.get("pmid") != {pmid}:
        raise ValueError("wrong_doi_or_pmid")
    sections = Counter()
    for node in root.iter():
        if local(node.tag) == 'sec':
            typ = node.get('sec-type','').lower()
            title = node.find("title")
            heading = "".join(title.itertext()).strip().lower() if title is not None else ""
            for name in ('results','methods','discussion'):
                if typ == name or heading == name:
                    sections[name] += 1
    counts = Counter(local(node.tag) for node in root.iter())
    return {"article_pmcid_present": bool(pmcs), "sections": dict(sections), "table_wraps": counts["table-wrap"],
            "figures": counts["fig"], "xref": counts["xref"], "ids_present": sum(bool(node.get("id")) for node in root.iter())}

def verify(raw, pin):
    if hashlib.md5(raw,usedforsecurity=False).hexdigest() != pin[-1]:
        raise ValueError("md5_mismatch")
    return inventory(parse(raw),pin)

def tests():
    assert parse(b'<article/>').tag == "article"
    assert parse(b'<!DOCTYPE article PUBLIC "-//NLM//DTD JATS Journal Publishing DTD v1.3 20210610//EN" "JATS-journalpublishing1-3.dtd"><article/>').tag == "article"
    for payload in (b'<!DOCTYPE article SYSTEM "https://example.com/a.dtd"><article/>',
                    b'<!DOCTYPE article [<!ENTITY x SYSTEM "file:///etc/hosts">]><article>&x;</article>',
                    b'<!DOCTYPE article PUBLIC "-//NLM//DTD JATS Test//EN" "JATS-test.dtd" [<!ENTITY x "a">]><article/>'):
        try:
            parse(payload)
        except ValueError:
            continue
        raise AssertionError("declaration accepted")
    try:
        verify(b"wrong",PINS[0])
    except ValueError as exc:
        assert str(exc) == "md5_mismatch"
    else:
        raise AssertionError("incorrect digest accepted")
    print("synthetic: safe XML/no entity or DTD access and digest rejection",flush=True)

def main():
    tests()
    opener = build_opener(NoRedirect())
    for pin in PINS:
        pmc = pin[0]
        record = {"pmcid":pmc,"version":1}
        try:
            with opener.open(Request(f"https://{HOST}/{pmc}.1/{pmc}.1.xml"),timeout=15) as result:
                raw = result.read(LIMIT+1)
            if len(raw) > LIMIT:
                raise ValueError("too_large")
            record.update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
            record.update(verify(raw,pin),status="verified_structure")
        except URLError as exc:
            record.update(status="source_unavailable",http=getattr(exc,"code",None))
        except (ValueError, ET.ParseError, OSError) as exc:
            reason = str(exc)
            record.update(status=reason if reason in {"md5_mismatch","too_large","unapproved_declaration","encoding_or_bound","unexpected_root","missing_article_meta","wrong_pmcid","wrong_doi_or_pmid"} else "unverified_structure")
        print(json.dumps(record,sort_keys=True),flush=True)

if __name__ == "__main__":
    main()
