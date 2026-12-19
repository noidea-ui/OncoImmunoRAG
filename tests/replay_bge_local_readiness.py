"""Only dummy local bytes; no model, SQLite or network APIs are opened."""

import contextlib
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

from experiments.bge_local_readiness import SCHEMA,main


def sums(data):
    return sha256(data).hexdigest()


class Fixture:
    def __init__(self,tmp):
        self.home=Path(tmp).resolve()
        self.manifest=self.home/"private-controlled-manifest.json"
        self.roots={k:self.home/("private-directory-"+k) for k in ("model","index","freeze")}
        for root in self.roots.values():
            root.mkdir()
        revision="a"*40
        pre={
            "effective_query_prefix":"private test prefix with trailing space ",
            "effective_document_prefix":None,
            "normalize":True,"max_length":512,
        }
        def files(k,items):
            out=[]
            for name,dummy,role in items:
                f=self.roots[k]/name
                f.parent.mkdir(parents=True,exist_ok=True)
                f.write_bytes(dummy)
                out.append({"path":name,"sha256":sums(dummy),"bytes":len(dummy),"role":role})
            return out
        self.entry={
            "schema":SCHEMA,
            "attestations":{"authorized_existing_files":True,"disposable_index_copy":True,
                            "quiesced_snapshot":True,"network_blocked_runner":True},
            "model":{"repository":"BAAI/bge-large-en-v1.5","revision":revision,"preprocessing":dict(pre),
                     "files":files("model",[
                        ("private-weights.bin",b"Dummy weights not loadable","weight"),
                        ("nested/private-tokenizer.json",b"Dummy tokenizer","tokenizer"),
                        ("private-model-config.json",b"Dummy configuration","configuration"),
                     ])},
            "index":{"snapshot":"owner-test-snapshot","collection":"oncoimmuno_rag_22","dimension":1024,
                     "model_repository":"BAAI/bge-large-en-v1.5","model_revision":revision,
                     "preprocessing":dict(pre),"files":files("index",[
                         ("chroma.sqlite3",b"SQLite format 3\x00dummy-unopenable-db","sqlite_header"),
                         ("segments/private-nodes.bin",b"Dummy index segment","segment"),
                     ])},
            "freeze":{"bound_snapshot":"owner-test-snapshot","files":files("freeze",[
                ("private-inventory.json",b"Do not parse these inventory bytes","source_inventory"),
                ("private-questions.json",b"Do not parse these question bytes","questions"),
                ("private-reference.json",b"Do not parse these reference bytes","independent_reference"),
            ])},
        }

    def write(self,raw=None):
        raw=json.dumps(self.entry).encode() if raw is None else raw
        self.manifest.write_bytes(raw)
        return sums(raw)

    def cli(self,pin=None,extra=()):
        if pin is None:
            pin=self.write()
        argv=["--manifest",str(self.manifest),"--manifest-sha256",pin]
        for k,r in self.roots.items():
            argv += ["--"+k+"-root",str(r)]
        stream=io.StringIO()
        with contextlib.redirect_stdout(stream),contextlib.redirect_stderr(stream):
            status=main([*argv,*extra])
        raw=stream.getvalue()
        for marker in ("private-", "owner-test-snapshot", "oncoimmuno_rag", "private test prefix",
                       "BAAI", str(self.home), "a"*40, pin):
            if marker:
                assert marker not in raw
        return status,json.loads(raw)

    def change_file(self,section,relative,data,*,redeclare=False):
        (self.roots[section]/relative).write_bytes(data)
        if redeclare:
            item,=[f for f in self.entry[section]["files"] if f["path"]==relative]
            item["bytes"]=len(data)
            item["sha256"]=sums(data)


class ReadinessTest(unittest.TestCase):
    def setUp(self):
        self.stack=tempfile.TemporaryDirectory()
        self.addCleanup(self.stack.cleanup)
        self.f=Fixture(self.stack.name)

    def check_blocked(self,reason,**kwargs):
        status,body=self.f.cli(**kwargs)
        self.assertEqual(status,2)
        self.assertEqual(body,{"status":"BLOCKED","reason":reason})

    def test_owner_pinned_dummy_metadata_ready_but_not_runtime(self):
        held=self.f.write()
        names=lambda:sorted(p for r in self.f.roots.values() for p in r.rglob("*") if p.is_file())
        before={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in names()}
        status,body=self.f.cli(pin=held)
        self.assertEqual(status,0)
        self.assertEqual(body["status"],"READY_FOR_FURTHER_CONTROLLED_SMOKE")
        self.assertEqual(body["checked_files"],{"model":3,"index":2,"freeze":3})
        self.assertTrue(body["did_not_open_sqlite_or_chroma"] and body["did_not_run_embedding"])
        for k in ("historical_equivalence_verified","collection_contents_verified","authorization_verified"):
            self.assertIs(body[k],False)
        self.assertEqual(before,{p:(p.read_bytes(),p.stat().st_mtime_ns) for p in names()})
        print("STD_LIB_SYNTHETIC_READY: dummy 3+2+3 hashed files; no runtime Chroma/model calls; no artifact content changes")

    def test_manifest_digest_duplicate_and_argument_privacy(self):
        self.f.write()
        self.check_blocked("MANIFEST_DIGEST_MISMATCH",pin="f"*64)
        digest=self.f.write(b'{"schema":"unused","schema":"repeated"}')
        self.check_blocked("DUPLICATE_MANIFEST_KEY",pin=digest)
        self.check_blocked("INVALID_ARGUMENTS",pin=digest,extra=("--private-operator-prompt",))

    def test_explicit_prefix_and_relation_required(self):
        pre=self.f.entry["model"]["preprocessing"]
        prefix=pre.pop("effective_query_prefix")
        self.check_blocked("INVALID_MANIFEST_SHAPE")
        pre["effective_query_prefix"]=prefix
        self.f.entry["index"]["preprocessing"]["effective_query_prefix"]=None
        self.check_blocked("INDEX_MODEL_RELATION_NOT_ATTESTED")
        self.f.entry["index"]["preprocessing"]["effective_query_prefix"]=prefix
        self.f.entry["freeze"]["bound_snapshot"]="different"
        self.check_blocked("FREEZE_RELATION_NOT_ATTESTED")

    def test_model_roles_missing_and_wrong_hash(self):
        items=self.f.entry["model"]["files"]
        config=self.f.entry["model"]["files"][1]
        items.remove(config)
        self.check_blocked("MODEL_FILE_ROLES_INCOMPLETE")
        items.append(config)
        payload=b"Dummy weights not loadable"
        self.f.change_file("model","private-weights.bin",payload[::-1])
        self.check_blocked("ARTIFACT_DIGEST_MISMATCH")

    def test_sqlite_sidecars_rejected_and_format_is_only_header_gate(self):
        adverse=self.f.roots["index"]/"chroma.sqlite3-wal"
        adverse.write_bytes(b"")
        self.check_blocked("ACTIVE_OR_UNSAFE_SQLITE_SIDECAR")
        adverse.unlink()
        self.f.change_file("index","chroma.sqlite3",b"not an sqlite artifact",redeclare=True)
        self.check_blocked("UNEXPECTED_INDEX_FILE_FORMAT")

    def test_index_digest_and_unfrozen_reference(self):
        pin=self.f.write()
        f=self.f.roots["index"]/"segments/private-nodes.bin"
        saved=f.read_bytes()
        f.write_bytes(saved[::-1])
        self.check_blocked("ARTIFACT_DIGEST_MISMATCH",pin=pin)
        f.write_bytes(saved)
        (self.f.roots["freeze"]/"private-reference.json").unlink()
        self.check_blocked("ARTIFACT_INVENTORY_MISMATCH",pin=pin)

    def test_escape_overlap_extra_or_missing_attestation(self):
        p=self.f.entry["model"]["files"][0]
        old=p["path"]
        p["path"]="../private-separate-source.bin"
        self.check_blocked("UNSAFE_RELATIVE_PATH")
        p["path"]=old
        previous=self.f.roots["freeze"]
        self.f.roots["freeze"]=self.f.roots["model"]
        self.check_blocked("OVERLAPPING_INPUT_ROOTS")
        self.f.roots["freeze"]=previous
        additional=self.f.roots["index"]/"non-declared-file"
        additional.write_bytes(b"not to read")
        self.check_blocked("ARTIFACT_INVENTORY_MISMATCH")
        additional.unlink()
        self.f.entry["attestations"]["quiesced_snapshot"]=False
        self.check_blocked("OPERATOR_ATTESTATION_MISSING")

    def test_unfollowable_links_at_leaf_and_parent(self):
        r=self.f.roots["model"]
        extra=self.f.home/"private-unapproved-model"
        extra.write_bytes(b"not a source")
        leaf=r/"private-weights.bin"
        saved=leaf.read_bytes()
        leaf.unlink()
        leaf.symlink_to(extra)
        self.check_blocked("UNSAFE_INPUT_FILE")
        leaf.unlink()
        os.link(extra,leaf)
        self.check_blocked("UNSAFE_INPUT_FILE")
        leaf.unlink()
        leaf.write_bytes(saved)
        parent=r/"nested"
        destination=self.f.home/"private-tokenizers-outside-root"
        parent.rename(destination)
        parent.symlink_to(destination,target_is_directory=True)
        self.check_blocked("UNSAFE_INPUT_FILE")


if __name__=="__main__":
    unittest.main()
