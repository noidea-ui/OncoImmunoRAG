"""Fixture-only adapters exercising explicit runtime gates and prior A/B rank."""

from copy import deepcopy
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from experiments import bge_runtime_contract as contract
from tests.replay_bge_local_readiness import Fixture


ROOT=Path(__file__).resolve().parents[1]
F=json.loads((ROOT/"tests"/"bge_runtime_contract_frozen.json").read_text(encoding="utf-8"))
base=runpy.run_path(str(ROOT/"tests"/"paired_pool_receipt_offline.py"))
rank_old=base["ev"]._rank_candidates
HIT=base["make_hit"]


def tiny_tensor():
    header=b'{"dummy":{"dtype":"F32","shape":[1],"data_offsets":[0,4]}}'
    return len(header).to_bytes(8,"little")+header+b"\x00"*4


class TrustedFixtureAdapter:
    def __init__(self):
        self.creations=[]
        self.encode_calls=[]
        self.retrievals=[]
        self.hit_objects=[]
        self.description=dict(collection="oncoimmuno_rag_22",count=3,dimension=1024,snapshot="owner-test-snapshot")
        self.embed_result=[0.0]*1024
        self.modify_after_retrieve=None
        self.fail_at=None
        self.pool_kind="ordinary"

    def local_embedder(self,plan):
        self.creations.append(("embedder",plan))
        if self.fail_at=="embedder":
            raise RuntimeError("private backend exception should not surface")
        return self

    def open_disposable(self,plan):
        self.creations.append(("copy",plan))
        if self.fail_at=="index":
            raise RuntimeError("private backend exception should not surface")
        return self

    def describe(self):
        return self.description

    def encode_query(self,query,**kw):
        self.encode_calls.append((query,kw))
        return self.embed_result

    def retrieve(self,vector,**kw):
        self.retrievals.append((len(vector),kw))
        hits=[
            HIT("private-id-1","private-file-1.pdf",score=.6),
            HIT("private-id-2","private-file-2.pdf",content="PFS synthetic",score=.3),
            HIT("private-id-3","private-file-3.pdf","table_summary",score=.1),
        ]
        for h in hits:
            h.node.metadata["scope_snapshot"]="owner-test-snapshot"
        if self.pool_kind=="empty":
            hits=[]
        elif self.pool_kind=="duplicate":
            hits[1].node.node_id=hits[0].node.node_id
        elif self.pool_kind=="foreign":
            hits[0].node.metadata["scope_snapshot"]="foreign-snapshot"
        elif self.pool_kind=="nan":
            hits[1].score=float("nan")
        if self.modify_after_retrieve is not None:
            self.modify_after_retrieve()
        self.hit_objects.append(hits)
        return hits


class SyntheticContractTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fixture=Fixture(tmp.name)
        self.original=self.fixture.home/"private-original"
        self.original.mkdir()
        (self.original/"chroma.sqlite3").write_bytes(b"untouchable original fixture")
        path=self.fixture.roots["model"]/"private-weights.bin"
        dst=path.with_suffix(".safetensors")
        path.rename(dst)
        self.fixture.entry["model"]["files"][0]["path"]=dst.name
        self.fixture.change_file("model",dst.name,tiny_tensor(),redeclare=True)
        self.adapt=TrustedFixtureAdapter()
        self.pair_calls=[]
        self.queries=("private synthetic query A","private synthetic query B")
        self.host=os.environ.get("SMOKE_HOST_NET_NS")

    def pair(self,raw,*,rerank_enabled):
        self.pair_calls.append((raw,rerank_enabled))
        return rank_old(raw,rerank_enabled=rerank_enabled)

    def invoke(self,**kwargs):
        pin=self.fixture.write()
        request=dict(manifest=self.fixture.manifest,pin=pin,roots=self.fixture.roots,
                     original=self.original,known_host_namespace=self.host,
                     version_probe=F["configured_package_lock"].__getitem__,
                     existing_adapter=self.adapt,rerank_pair=self.pair,queries=self.queries,expected_count=3)
        request.update(kwargs)
        value=contract.run_synthetic_contract(**request)
        enc=json.dumps(value)
        for marker in ("private-", "private synthetic query", "private test prefix", "backend exception",
                       "owner-test-snapshot", "oncoimmuno_rag_22", "BAAI",str(self.fixture.home)):
            self.assertNotIn(marker,enc)
        return value

    def blocked(self,why,**inputs):
        self.assertEqual(self.invoke(**inputs),{"status":"BLOCKED","reason":why})

    def test_exact_loader_context_single_pool_and_aggregate(self):
        self.assertEqual(contract.LOCK,F["configured_package_lock"])
        self.assertTrue(contract.observed_ci_isolation(self.host))
        result=self.invoke()
        self.assertEqual(result,{"status":"SYNTHETIC_CONTRACT_PASSED","runtime_verified":False,
                                 "queries":2,"retrieval_calls":2,"selected_counts":{"off":6,"on":6}})
        plans=dict(self.adapt.creations)
        self.assertEqual(set(plans),{"embedder","copy"})
        self.assertEqual(plans["embedder"].local_root,self.fixture.roots["model"])
        self.assertEqual(plans["embedder"].query_prefix,"private test prefix with trailing space ")
        self.assertEqual(plans["embedder"].document_prefix,"")
        self.assertTrue(plans["embedder"].normalize)
        self.assertEqual(plans["embedder"].max_length,512)
        self.assertTrue(plans["embedder"].local_files_only and plans["embedder"].use_safetensors)
        self.assertFalse(plans["embedder"].trust_remote_code)
        self.assertEqual(plans["copy"].local_copy,self.fixture.roots["index"])
        self.assertEqual(plans["copy"].migrations,"validate")
        self.assertFalse(plans["copy"].anonymized_telemetry or plans["copy"].allow_reset)
        self.assertEqual(self.adapt.encode_calls,[
            (q,dict(prefix="private test prefix with trailing space ",normalize=True,max_length=512))
            for q in self.queries
        ])
        self.assertEqual(len(self.adapt.retrievals),2)
        self.assertEqual(self.adapt.retrievals[0],(1024,dict(cap=25,mode="mmr",
                                                           vector_store_kwargs={"mmr_threshold":0.5})))
        self.assertEqual([x[1] for x in self.pair_calls],[False,True,False,True])
        self.assertIs(self.pair_calls[0][0],self.pair_calls[1][0])
        self.assertIs(self.pair_calls[2][0],self.pair_calls[3][0])
        self.assertIs(self.pair_calls[0][0],self.adapt.hit_objects[0])
        self.assertEqual((self.original/"chroma.sqlite3").read_bytes(),b"untouchable original fixture")
        self.assertFalse(any("_rerank_score" in h.node.metadata for h in self.adapt.hit_objects[0]))
        print("FIXTURE_RUNTIME_CONTRACT: two embeddings, two retrieval calls, four existing rerank arms; loader/client remain fake; post-run checks passed")

    def test_live_cli_unconditionally_blocks_even_with_fake_private_arguments(self):
        stream=io.StringIO()
        with patch.object(contract.ready,"readiness",side_effect=AssertionError("must not access")) as gate, \
             patch("sys.argv",["runtime.py","--real","private-original-path"]),contextlib.redirect_stdout(stream):
            self.assertEqual(contract.main(),2)
        gate.assert_not_called()
        self.assertEqual(json.loads(stream.getvalue()),{"status":"BLOCKED","reason":"REAL_RUNTIME_NOT_ENABLED"})

    def test_isolation_lock_and_aliased_original_before_any_factory(self):
        self.blocked("CI_ISOLATION_NOT_OBSERVED",known_host_namespace=None)
        self.blocked("CI_ISOLATION_NOT_OBSERVED",known_host_namespace=os.readlink("/proc/self/ns/net"))
        self.blocked("PINNED_RUNTIME_VERSION_MISMATCH",version_probe=lambda _:"bad-version")
        self.blocked("DISPOSABLE_COPY_NOT_BOUND",original=self.fixture.roots["index"])
        link=self.fixture.home/"private-alias"
        link.symlink_to(self.fixture.roots["index"],target_is_directory=True)
        self.blocked("DISPOSABLE_COPY_NOT_BOUND",original=link)
        self.assertEqual(self.adapt.creations,[])

    def test_picker_does_not_import_disguised_or_pickled_weight(self):
        dst=self.fixture.roots["model"]/"private-weights.safetensors"
        self.fixture.change_file("model",dst.name,b"not a safetensors payload",redeclare=True)
        self.blocked("INVALID_SAFETENSORS_HEADER")
        rename=dst.with_suffix(".bin")
        dst.rename(rename)
        self.fixture.entry["model"]["files"][0]["path"]=rename.name
        self.blocked("UNSUPPORTED_MODEL_FILE")
        self.assertEqual(self.adapt.creations,[])

    def test_expected_collection_count_and_dimension_fail_closed(self):
        self.adapt.description["dimension"]=768
        self.blocked("COLLECTION_CONTRACT_MISMATCH")
        self.adapt.description["dimension"]=1024
        self.blocked("COLLECTION_CONTRACT_MISMATCH",expected_count=4)
        self.assertEqual(self.adapt.retrievals,[])

    def test_nonfinite_or_wrong_shape_vector_stops_before_query(self):
        for vec in [[1.0],[float("inf")]*1024,[True]*1024]:
            with self.subTest(n=len(vec),probe="invalid"):
                self.adapt.embed_result=vec
                self.blocked("INVALID_QUERY_VECTOR")
        self.assertEqual(self.adapt.retrievals,[])

    def test_empty_duplicate_foreign_and_nonfinite_pool_never_rank(self):
        for kind in ("empty","duplicate","foreign","nan"):
            with self.subTest(kind=kind):
                self.adapt.pool_kind=kind
                self.blocked("INVALID_CANDIDATE_POOL")
        self.assertEqual(self.pair_calls,[])

    def test_mutated_comparison_or_cached_copy_withholds_aggregate(self):
        def changed_pair(raw,rerank_enabled):
            foreign=deepcopy(raw[0])
            foreign.node.node_id="other-pool"
            return [foreign,*raw[1:]],list(raw)
        self.blocked("PAIR_MUTATED_CANDIDATE_POOL",rerank_pair=changed_pair)
        touched=self.fixture.roots["index"]/"segments/private-nodes.bin"
        content=touched.read_bytes()
        self.adapt.modify_after_retrieve=lambda:touched.write_bytes(content[::-1])
        self.blocked("POST_RUN_ARTIFACT_CHANGE")

    def test_fixture_callback_exception_no_path_or_provider_details(self):
        self.adapt.fail_at="index"
        self.blocked("FIXTURE_ADAPTER_FAILED")


if __name__=="__main__":
    unittest.main()
