from types import SimpleNamespace
from retrieval.scoped_selector import scoped_select
def picked(on, version, rows, trial="NCT00000001"):
    hits=[SimpleNamespace(node=SimpleNamespace(metadata={"file_name":f,"section_type":"primary"})) for f in ("old","updated","other")]
    return scoped_select(hits,1,enabled=on,trial=trial,version=version,bindings=rows)[0].node.metadata["file_name"]
t="NCT00000001"; rows=[(t,"early","old"),(t,"late","updated")]
assert picked(False,"late",rows)=="old"
assert picked(True,"late",rows)=="updated"
assert picked(True,None,rows)=="old"
assert picked(True,"unknown",rows)=="old"
assert picked(True,"late",rows+[(t,"late","other")])=="old"
assert picked(True,"late",rows+[("NCT00000002","late","updated")])=="old"
assert picked(True,"late",rows,trial="ambiguous")=="old"
print("7 fictional injected-list cases passed, k=1; BGE not run")
