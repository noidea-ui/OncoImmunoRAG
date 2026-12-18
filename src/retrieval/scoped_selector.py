"""Experimental adapter on existing selector. No changes to BGE scores or model.
Caller supplies independently verified (trial, report version, exact filename)
bindings, not inferred dates or version metadata on retrieved chunks."""
import re
from .selector import select_top_k

def scoped_select(hits, top_k, *, enabled=False, trial=None, version=None, bindings=()):
    canonical = None
    if enabled and isinstance(trial, str) and re.fullmatch(r"NCT[0-9]{8}", trial) and isinstance(version,str) and version.strip() == version and version:
        rows = list(bindings)
        names = {name for n,v,name in rows if n == trial and v == version}
        if len(names) == 1:
            name = next(iter(names))
            if isinstance(name,str) and name and {(n,v) for n,v,f in rows if f == name} == {(trial,version)}:
                canonical = name
    return select_top_k(hits, top_k, canonical_file=canonical)
