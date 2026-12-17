import hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
CLI=Path(__file__).with_name('gated_replay.py').resolve()
class Replay(unittest.TestCase):
 def test_matrix(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); raw=b'violet cloud'; h=hashlib.sha256(raw).hexdigest()
   keys=['R','S']; allow={k:{'families':['F'],'sha256':h} for k in keys}
   a=root/'allow'; a.write_text(json.dumps(allow)); pin=hashlib.sha256(a.read_bytes()).hexdigest()
   rows=[dict(source=k,families=['F'],role='used',path=k+'.txt') for k in keys]
   for tag,items,changed,ok in [('valid',rows,False,True),('changed',rows,True,False),('unknown',rows+[dict(rows[0],source='T')],False,False),('missing',rows[:1],False,False),('path',[rows[0],dict(rows[1],path='R.txt')],False,False),('citation',rows+[dict(source='Z',families=['Z'],role='citation_only',path='absent')],False,True),('late',[rows[0],dict(rows[1],families=['G'])],False,False)]:
    with self.subTest(tag=tag):
     for k in keys: (root/(k+'.txt')).write_bytes(b'changed' if changed and k=='S' else raw)
     inv=root/'inv'; inv.write_text(json.dumps(dict(items=items,complete=True)))
     p=subprocess.run([sys.executable,CLI,root,a,pin,inv,'violet'],capture_output=True,text=True)
     self.assertEqual(p.returncode,0 if ok else 1); self.assertEqual(json.loads(p.stdout) if ok else p.stdout,keys if ok else '')
