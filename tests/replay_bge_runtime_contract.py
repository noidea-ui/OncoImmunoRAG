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


ISOLATION=json.loads((ROOT/"tests"/"fixtures"/"bge_arm_isolation_cases.json").read_text(encoding="utf-8"))


class OwnedFixtureNode:
    """Mimic only the structural payload touched here, not a loaded LlamaIndex type."""
    def __init__(self,node):
        self.node_id=node.node_id
        self.metadata=deepcopy(node.metadata)
        self.metadata["scope"]={"population":["private-frozen-scope"],"ancestor":["private-first-heading"]}
        self.text_resource=SimpleNamespace(text=node.get_content(),provenance={"fragments":["private-first-fragment"]})

    def get_content(self):
        return self.text_resource.text


def changed(hit,axis):
    if axis=="population":
        hit.node.metadata["scope"]["population"][0]="private-alternate-scope"
    elif axis=="ancestor":
        hit.node.metadata["scope"]["ancestor"].append("private-alternate-ancestor")
    elif axis=="text":
        hit.node.text_resource.text="PFS private alternate span"
    elif axis=="resource":
        hit.node.text_resource.provenance["fragments"].append("private-alternate-fragment")
    elif axis=="score":
        hit.score=.99
    else:
        raise AssertionError("unknown fixture mutation")


AXES=("population","ancestor","text","resource","score")


def nested(hits):
    for hit in hits:
        hit.node=OwnedFixtureNode(hit.node)
    return hits


def fixture_state(hits):
    return deepcopy([(hit.node.node_id,hit.score,hit.node.metadata,
                      hit.node.get_content(),hit.node.text_resource) for hit in hits])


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


class NestedFixtureAdapter(TrustedFixtureAdapter):
    def __init__(self):
        super().__init__()
        self.before=[]

    def retrieve(self,vector,**kw):
        hits=nested(super().retrieve(vector,**kw))
        self.before.append(fixture_state(hits))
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

    def invoke(self,practice_runner=None,**kwargs):
        pin=self.fixture.write()
        request=dict(manifest=self.fixture.manifest,pin=pin,roots=self.fixture.roots,
                     original=self.original,known_host_namespace=self.host,
                     version_probe=F["configured_package_lock"].__getitem__,
                     existing_adapter=self.adapt,rerank_pair=self.pair,queries=self.queries,expected_count=3)
        request.update(kwargs)
        value=(practice_runner or contract.run_synthetic_contract)(**request)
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
        for i in range(2):
            raw=self.adapt.hit_objects[i]
            off,on=self.pair_calls[2*i][0],self.pair_calls[2*i+1][0]
            self.assertIsNot(off,on)
            self.assertIsNot(off,raw)
            self.assertIsNot(on,raw)
            self.assertTrue(contract.fixture_payloads(off)==contract.fixture_payloads(on))
            self.assertTrue(contract.fixture_payloads(off)==contract.fixture_payloads(raw))
        self.assertEqual((self.original/"chroma.sqlite3").read_bytes(),b"untouchable original fixture")
        self.assertFalse(any("_rerank_score" in h.node.metadata for h in self.adapt.hit_objects[0]))
        print("FIXTURE_RUNTIME_CONTRACT: two embeddings, two retrieval calls, four existing rerank arms; loader/client remain fake; post-run checks passed")

    def test_existing_real_evaluation_isolates_nested_arm_mutations(self):
        old=base["ev"]
        make=base["FakeIndex"]
        hits=nested([HIT("private-row-a","private-first.pdf",score=.6),
                     HIT("private-row-b","private-second.pdf",content="PFS example",score=.3),
                     HIT("private-row-c","private-third.pdf","table_summary",score=.1)])
        index_a,index_b=make(hits),make(hits)
        expected=fixture_state(hits)
        query=old.Query("private diagnostic","private input",("private-first.pdf",),"unknown")
        original=old.rerank_hits
        calls=[]
        def intercept(working,*,enabled,registry_lookup):
            calls.append(enabled)
            self.assertTrue(fixture_state(working)==expected)
            self.assertIsNot(working[0].node.metadata["scope"],hits[0].node.metadata["scope"])
            self.assertIsNot(working[0].node.text_resource.provenance,hits[0].node.text_resource.provenance)
            if not enabled:
                victim=working[0]
                before=deepcopy(victim)
                for axis in AXES:
                    changed(victim,axis)
                # Prove detachment while writes are still present, not only after rollback.
                self.assertTrue(fixture_state(hits)==expected)
                self.assertTrue(fixture_state(working)!=expected)
                victim.score=before.score
                victim.node.metadata=before.node.metadata
                victim.node.text_resource=before.node.text_resource
            return original(working,enabled=enabled,registry_lookup=registry_lookup)
        with patch.object(old,"registry_lookup",lambda _:None):
            clean=old._evaluate_query(index_a,query,capture_pool=True)
            with patch.object(old,"rerank_hits",side_effect=intercept):
                probed=old._evaluate_query(index_b,query,capture_pool=True)
        self.assertEqual(calls,[False,True])
        self.assertEqual(len(index_a.calls),1)
        self.assertEqual(len(index_b.calls),1)
        self.assertTrue(fixture_state(hits)==expected)
        self.assertTrue(clean==probed)
        serialized=json.dumps(old._receipt_payload([probed[2]],configured_index=False),allow_nan=False)
        self.assertFalse(any(value in serialized for value in ("private-", "PFS", "scope", "text_resource")))
        print("EXISTING_RANKER_DETACHED: 5 transient nested/scope/text/resource/source-score writes; "
              "one retrieval per pair; unchanged raw, ON, metrics and minimized receipt",flush=True)

    def test_pinned_wrapper_same_id_mutation_leaks_but_new_wrapper_blocks(self):
        self.assertEqual(ISOLATION["base"],"fcd5ef177ec72eb9265a01bfc455129082395912")
        original=runpy.run_path(os.environ["BGE_FIXTURE_ORIGINAL_WRAPPER"])["run_synthetic_contract"]
        old_adapter=NestedFixtureAdapter()
        new_adapter=NestedFixtureAdapter()
        before_order=[]
        mutated_order=[]
        def callback_for(adapter,observed):
            def callback(raw,*,rerank_enabled):
                observed.append((rerank_enabled,fixture_state(raw)==adapter.before[-1]))
                if not rerank_enabled:
                    for axis in AXES:
                        changed(raw[0],axis)
                output=rank_old(raw,rerank_enabled=rerank_enabled)
                if rerank_enabled:
                    mutated_order.extend(hit.node.node_id for hit in output[0])
                return output
            return callback
        legacy_seen=[]
        with patch.object(base["ev"],"registry_lookup",lambda _:None):
            legacy_result=self.invoke(practice_runner=original,existing_adapter=old_adapter,
                rerank_pair=callback_for(old_adapter,legacy_seen),queries=(self.queries[0],))
            # Compare actual clean rank on a separate fresh adapter pool. Nothing exported.
            clean_adapter=NestedFixtureAdapter()
            clean=clean_adapter.retrieve([0.0]*1024)
            before_order.extend(hit.node.node_id for hit in rank_old(clean,rerank_enabled=True)[0])
            self.assertTrue(before_order!=mutated_order)
            new_seen=[]
            self.blocked("PAIR_MUTATED_CANDIDATE_POOL",existing_adapter=new_adapter,
                rerank_pair=callback_for(new_adapter,new_seen),queries=(self.queries[0],))
        self.assertEqual(legacy_result["status"],"SYNTHETIC_CONTRACT_PASSED")
        self.assertEqual(legacy_seen,[(False,True),(True,False)])
        self.assertTrue(fixture_state(old_adapter.hit_objects[0])!=old_adapter.before[0])
        self.assertEqual(new_seen,[(False,True)])
        self.assertTrue(fixture_state(new_adapter.hit_objects[0])==new_adapter.before[0])
        self.assertEqual(len(old_adapter.retrievals),1)
        self.assertEqual(len(new_adapter.retrievals),1)
        print("PINNED_WRAPPER_REPRODUCED: same-ID OFF writes reached ON and changed order; "
              "updated wrapper blocked before ON without changing source pool",flush=True)

    def test_clean_nested_runtime_wrapper_and_allowed_rerank_annotation(self):
        adapter=NestedFixtureAdapter()
        seen=[]
        legal=[]
        def callback(raw,*,rerank_enabled):
            self.assertTrue(fixture_state(raw)==adapter.before[-1])
            self.assertIsNot(raw,adapter.hit_objects[-1])
            self.assertIsNot(raw[0].node.text_resource,adapter.hit_objects[-1][0].node.text_resource)
            seen.append(raw)
            result=rank_old(raw,rerank_enabled=rerank_enabled)
            legal.append([row.node.metadata.get("_rerank_score") for row in result[0]])
            return result
        result=self.invoke(existing_adapter=adapter,rerank_pair=callback,queries=(self.queries[0],))
        self.assertEqual(result,{"status":"SYNTHETIC_CONTRACT_PASSED","runtime_verified":False,
                                 "queries":1,"retrieval_calls":1,"selected_counts":{"off":3,"on":3}})
        self.assertEqual(len(seen),2)
        self.assertIsNot(seen[0],seen[1])
        self.assertIsNot(seen[0][0].node.metadata["scope"],seen[1][0].node.metadata["scope"])
        self.assertTrue(fixture_state(adapter.hit_objects[0])==adapter.before[0])
        self.assertTrue(any(type(score) is float for score in legal[1]))

    def test_same_id_payload_replacement_in_order_or_selection_fails_closed(self):
        for axis in (*AXES,"annotation","route_flag","route_target"):
            for slot in (0,1):
                with self.subTest(field=axis,result_slot=slot):
                    adapter=NestedFixtureAdapter()
                    seen=[]
                    def callback(raw,*,rerank_enabled):
                        seen.append(rerank_enabled)
                        answer=list(rank_old(raw,rerank_enabled=rerank_enabled))
                        copy=deepcopy(answer[slot][0])
                        if axis=="annotation":
                            copy.node.metadata["_rerank_score"]="private invalid metadata annotation"
                        elif axis=="route_flag":
                            copy.node.metadata["_canonical_routed"]=True
                        elif axis=="route_target":
                            copy.node.metadata["_canonical_target"]="private unexpected target"
                        else:
                            changed(copy,axis)
                        answer[slot]=[copy,*answer[slot][1:]]
                        return tuple(answer)
                    self.blocked("PAIR_MUTATED_CANDIDATE_POOL",existing_adapter=adapter,
                        rerank_pair=callback,queries=(self.queries[0],))
                    self.assertEqual(seen,[False])
                    self.assertEqual(len(adapter.retrievals),1)
                    self.assertTrue(fixture_state(adapter.hit_objects[0])==adapter.before[0])
        print("SAME_ID_REPLACEMENT_REJECTED: 16 order/selection substitutions, "
              "including invalid annotation; original pool unchanged",flush=True)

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
