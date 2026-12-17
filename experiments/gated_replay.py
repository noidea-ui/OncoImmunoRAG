"""Offline fictional development replay: python gated_replay.py ROOT ALLOW PIN INVENTORY QUERY.
One JSON output after complete validation; no persistent index. Snapshot paths must
be named exactly after their report ID inside ROOT. No custodian registry here."""
import hashlib, json, re, sys, tempfile
from pathlib import Path
from partition_gate import read, verify

def replay(root, allow, rows, query):
    snapshots = {}
    manifest = []
    with tempfile.TemporaryDirectory() as tmp:
        for i,row in enumerate(rows['items']):
            row = dict(row)
            manifest.append(row)
            if row.get('role') == 'citation_only':
                continue
            key = row['source']
            if (not re.fullmatch(r'[A-Za-z0-9_-]+',key) or key not in allow or key in snapshots
                or row['path'] != key+'.txt' or row['role'] != 'used'
                or set(row['families']) != set(allow[key]['families'])):
                raise ValueError()
            path = root / row['path']
            if path.is_symlink() or not path.is_file(): raise ValueError()
            data = path.read_bytes()
            snapshots[key] = data
            # The legacy verifier gets a private copy; the index sees the same bytes.
            frozen = Path(tmp)/str(i)
            frozen.write_bytes(data)
            row['path'] = str(frozen)
        if set(snapshots)!=set(allow) or not verify(allow,dict(rows,items=manifest)):
            raise ValueError()
    terms = set(query.casefold().split())
    scores = [(len(terms.intersection(data.decode('utf8').casefold().split())),key)
              for key,data in snapshots.items()]
    return [key for score,key in sorted(scores,key=lambda p:(-p[0],p[1])) if score]

if __name__=='__main__':
    try:
        root,a,pin,inv,q=sys.argv[1:]
        hits=replay(Path(root),read(a,pin),read(inv),q)
        print(json.dumps(hits))
    except (ValueError,OSError,TypeError,KeyError,AttributeError):
        sys.exit(1)
