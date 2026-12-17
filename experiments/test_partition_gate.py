import hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
GATE=Path(__file__).with_name("partition_gate.py").resolve()
class Gate(unittest.TestCase):
 def test_matrix(self):
  with tempfile.TemporaryDirectory() as root:
   d=Path(root); (d/'text').write_bytes(b'fiction'); h=hashlib.sha256(b'fiction').hexdigest()
   def dump(name,obj):
    data=json.dumps(obj).encode();(d/name).write_bytes(data);return hashlib.sha256(data).hexdigest()
   sig=dump('allow',{'R':{'families':['A','B'],'sha256':h}})
   base={'source':'R','families':['A','B'],'path':'text','role':'used'}
   for name,row,held,complete,extra,expected in [
    ('clean',base,['Z'],True,[],0),('different-report',dict(base,source='S'),['Z'],True,[],1),
    ('family-collision',base,['B'],True,[],1),('aliased-collision',base,['Y'],True,[],1),
    ('subset',dict(base,families=['A']),['Z'],True,[],1),('incomplete',base,['Z'],False,[],1),
    ('citation',base,['Z'],True,[dict(base,source='Q',families=['Z'],role='citation_only')],0),
    ('unknown-role',dict(base,role='maybe'),['Z'],True,[],1),
    ('different-bytes',dict(base,path='allow'),['Z'],True,[],1)]:
    aliases={k:k for k in 'ABZY'}
    if name=='aliased-collision': aliases['B']='Y'
    inv=dump('rows',{'complete':complete,'items':[row]+extra})
    reg=dump('reg',{'aliases':aliases,'reserved':held,'complete':True,'inventory_sha256':inv})
    p=subprocess.run([sys.executable,GATE,'allow',sig,'rows','reg',reg],cwd=d,capture_output=True,text=True)
    self.assertEqual(p.returncode,expected,name);self.assertFalse(p.stderr,name)
