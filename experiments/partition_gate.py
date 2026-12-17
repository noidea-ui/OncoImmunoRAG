"""Offline only. Custodian runs separately with privately held registry and trusted
pins, never in developer CI. Success is conditional on inventory attestation,
not proof that all historical data were enumerated. No registry IDs are printed.
CLI: python partition_gate.py allow.json allow_sha inventory.json [registry.json registry_sha]
Input files must be validated against independent source records by their owner.
"""
import hashlib, json, sys, re
from pathlib import Path

def read(path, pin=None):
    raw = Path(path).read_bytes()
    if pin is not None and hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError()
    def distinct(pairs):
        obj=dict(pairs)
        if len(obj)!=len(pairs): raise ValueError()
        return obj
    return json.loads(raw,object_pairs_hook=distinct)

def token(x):
    return type(x) is str and x and x.strip() == x

def verify(allow, rows, reserve=None):
    if not isinstance(allow,dict) or not allow or not all(token(k) and isinstance(v,dict) and isinstance(v.get('families'),list) and v['families'] and all(token(f) for f in v['families']) and len(set(v['families']))==len(v['families']) and re.fullmatch('[0-9a-f]{64}',str(v.get('sha256',''))) for k,v in allow.items()):
        return False
    if not isinstance(rows,dict) or rows.get('complete') is not True:
        return False
    items = rows.get('items')
    if not isinstance(items,list) or not items:
        return False
    if reserve is not None:
        if not isinstance(reserve,dict) or reserve.get('complete') is not True:
            return False
        aliases, held = reserve.get('aliases'), reserve.get('reserved')
        if not isinstance(aliases,dict) or not isinstance(held,list) or not held:
            return False
        if not all(token(k) and token(v) and aliases.get(v)==v for k,v in aliases.items()):
            return False
        if not all(token(x) and aliases.get(x)==x for x in held):
            return False
    used=False
    for row in items:
        if not isinstance(row,dict): return False
        source,fs,role=(row.get(k) for k in ('source','families','role'))
        if not token(source) or not isinstance(fs,list) or not fs or not all(token(f) for f in fs) or len(set(fs))!=len(fs): return False
        if role=='citation_only': continue
        if role!='used' or source not in allow or set(fs)!=set(allow[source]['families']): return False
        if not token(row.get('path')) or hashlib.sha256(Path(row['path']).read_bytes()).hexdigest()!=allow[source]['sha256']: return False
        if reserve is not None and any(f not in aliases or aliases[f] in held for f in fs): return False
        used=True
    return used

def main(args):
    try:
        if len(args) not in (3,5): raise ValueError()
        a=read(args[0],args[1])
        r=read(args[3],args[4]) if len(args)==5 else None
        if len(args)==5 and (not isinstance(r,dict) or not re.fullmatch('[0-9a-f]{64}',str(r.get('inventory_sha256','')))): raise ValueError()
        rows=read(args[2],r['inventory_sha256'] if r is not None else None)
        ok=verify(a,rows,r)
    except (ValueError,OSError,TypeError):
        ok=False
    print(('custodian-conditional-pass' if len(args)==5 else 'development-only-pass') if ok else 'blocked')
    return 0 if ok else 1

if __name__=='__main__': sys.exit(main(sys.argv[1:]))
