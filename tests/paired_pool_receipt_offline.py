"""Standard-library paired receipt replay; fake storage, production experiment and selector."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def forbidden(*args, **kwargs):
    raise AssertionError("offline test unexpectedly opened storage or loaded a model")


def fake_module(name, **bindings):
    mod = ModuleType(name)
    mod.__dict__.update(bindings)
    return mod


stubs = {
    name: fake_module(name, **bindings)
    for name, bindings in {
        "chromadb": {"PersistentClient": forbidden},
        "yaml": {"safe_load": forbidden},
        "llama_index": {},
        "llama_index.core": {"VectorStoreIndex": forbidden},
        "llama_index.embeddings": {},
        "llama_index.embeddings.huggingface": {"HuggingFaceEmbedding": forbidden},
        "llama_index.vector_stores": {},
        "llama_index.vector_stores.chroma": {"ChromaVectorStore": forbidden},
    }.items()
}
with patch.dict(sys.modules, stubs):
    from scripts import run_search_ab_eval as ev


class FakeIndex:
    def __init__(self, hits):
        self.hits, self.created, self.calls = hits, [], []

    def as_retriever(self, **kw):
        self.created.append(kw)
        return self

    def retrieve(self, text):
        self.calls.append(text)
        if len(self.calls) > 1:
            raise AssertionError("Each comparison must retrieve exactly once")
        return iter(self.hits)


def make_hit(node_id, filename, section="primary", content="secret fixture excerpt", score=0.1):
    return SimpleNamespace(
        score=score,
        node=SimpleNamespace(
            node_id=node_id,
            metadata={"file_name": filename, "section_type": section, "private_marker": "hidden"},
            get_content=lambda: content,
        ),
    )


class PairedPoolTest(unittest.TestCase):
    def setUp(self):
        self.a = make_hit("private:id/a", "a-hidden.pdf", score=0.52)
        self.b = make_hit("private:id/b", "b-hidden.pdf", content="PFS excerpt", score=-0.12)
        self.c = make_hit("private:id/c", "c-hidden.pdf", "table_summary", score=float("nan"))
        self.query = ev.Query("private query label", "secret query text", ("a-hidden.pdf",), "unknown")

    def test_receipt_preserves_experiment_and_maps_deep_copies(self):
        hits = [self.a,self.b,self.c]
        baseline = FakeIndex(hits)
        audited = FakeIndex(hits)
        bad_reg = lambda name: None
        with patch.object(ev, "registry_lookup", bad_reg), patch.object(ev, "rerank_hits", ev.rerank_hits) as rerank:
            def rerank_isolated(copies, *, enabled, registry_lookup):
                self.assertEqual(len(copies), 3)
                for c,h in zip(copies,hits,strict=True):
                    self.assertIsNot(c,h)
                    self.assertIsNot(c.node,h.node)
                    self.assertNotIn("_rerank_score",c.node.metadata)
                return real_rerank(copies,enabled=enabled,registry_lookup=registry_lookup)
            real_rerank = rerank
            # Rebind to an observer that calls the real selector and detects cross-arm metadata writes.
            with patch.object(ev, "rerank_hits", side_effect=rerank_isolated) as observed:
                before_a,before_b,absent = ev._evaluate_query(baseline,self.query)
                audited_a,audited_b,trace = ev._evaluate_query(audited,self.query,capture_pool=True)
                self.assertEqual(observed.call_count,4)
        self.assertIsNone(absent)
        self.assertEqual([m.__dict__ for m in (before_a,before_b)], [m.__dict__ for m in (audited_a,audited_b)])
        for ix in (baseline,audited):
            self.assertEqual(ix.calls,[self.query.text])
            self.assertEqual(ix.created,[{"similarity_top_k":25,"vector_store_query_mode":"mmr","mmr_threshold":0.5}])
        self.assertEqual([row["alias"] for row in trace["off"]["ordered"]],[1,2,3])
        self.assertEqual([row["alias"] for row in trace["on"]["ordered"]],[2,1,3])
        self.assertEqual([row["alias"] for row in trace["off"]["selected"]],[3,1,2])
        self.assertEqual([row["alias"] for row in trace["on"]["selected"]],[3,2,1])
        self.assertTrue(all("_rerank_score" not in hit.node.metadata for hit in hits))
        artifact = ev._receipt_payload([trace],configured_index=False)
        self.assertEqual(artifact["execution"],"offline-fixture")
        self.assertEqual(artifact["queries"][0]["ordinal"],1)
        self.assertEqual(trace["raw"], [
            {"alias":1,"rank":1,"score":0.52},
            {"alias":2,"rank":2,"score":-0.12},
            {"alias":3,"rank":3,"score":None},
        ])
        serialized = json.dumps(artifact,allow_nan=False)
        for marker in ("hidden", "private", "secret", "excerpt", "pdf", "node_id", "file_name", "data/", "_summary"):
            self.assertNotIn(marker,serialized)
        print("offline-fixture only: one retrieval per run; A/B unchanged; aliases cover changed order and selection")

    def test_bad_ids_and_budget_fail_closed(self):
        for hits in ([self.a,self.a], [make_hit("","x-hidden.pdf")], [make_hit("  leading","x-hidden.pdf")]):
            with self.subTest(hits=hits),self.assertRaises(ValueError):
                ev._evaluate_query(FakeIndex(hits),self.query,capture_pool=True)
        huge = [make_hit(str(i),"x-hidden.pdf") for i in range(26)]
        with self.assertRaises(ValueError):
            ev._evaluate_query(FakeIndex(huge),self.query,capture_pool=True)

    def test_arm_cannot_invent_drop_or_repeat_pool_members(self):
        aliases,_ = ev._pool_rows([self.a,self.b,self.c])
        for ordered,selected in (([self.a,self.b],[]), ([self.a,self.b,self.b],[self.a]), ([self.a,self.b,self.c],[self.c,self.c]), ([self.a,self.b,self.c],[make_hit("foreign","x-hidden.pdf")])):
            with self.assertRaises(ValueError):
                ev._arm_rows(aliases,ordered,selected)

    def test_zero_results_is_valid_and_nonfinite_or_nonnumeric_is_unknown(self):
        _,_,trace = ev._evaluate_query(FakeIndex([]),self.query,capture_pool=True)
        self.assertEqual(trace,{"raw":[],"off":{"ordered":[],"selected":[]},"on":{"ordered":[],"selected":[]}})
        for value in (float("inf"),float("-inf"),True,10**1024,"0.3",None):
            self.assertIsNone(ev._finite_score(SimpleNamespace(score=value)))
        self.assertIsNone(ev._finite_score(SimpleNamespace()))

    def test_legacy_cli_does_not_create_receipt_and_does_not_overwrite_prior(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ix = FakeIndex([self.a,self.b])
            with patch.object(ev,"_PROJECT_ROOT",root),patch.object(ev,"_QUERIES",(self.query,)),patch.object(ev,"_open_index",return_value=ix) as open_index,contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ev.main([]),0)
                path = root/"holdout"/"search_ab"
                receipt = path/"_paired_pool_receipt.json"
                self.assertFalse(receipt.exists())
                self.assertEqual(set(json.loads((path/"_summary.json").read_text())["metrics"]),{"arm_a_off","arm_b_on"})
                receipt.write_text("existing output")
                with self.assertRaises(FileExistsError):
                    ev.main(["--paired-pool-receipt"])
                self.assertEqual(receipt.read_text(),"existing output")
                self.assertEqual(open_index.call_count,1)

    def test_opt_in_cli_writes_separate_minimized_offline_file(self):
        real_payload = ev._receipt_payload
        # The real CLI requests the configured route label; the simulated index
        # is injected here, so mark the test artifact as a fixture instead.
        def serialize_fixture(traces, *, configured_index):
            self.assertTrue(configured_index)
            return real_payload(traces, configured_index=False)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ix = FakeIndex([self.a,self.b,self.c])
            with patch.object(ev,"_PROJECT_ROOT",root),patch.object(ev,"_QUERIES",(self.query,)),patch.object(ev,"_open_index",return_value=ix),patch.object(ev,"_receipt_payload",side_effect=serialize_fixture),contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ev.main(["--paired-pool-receipt"]),0)
            target = root/"holdout"/"search_ab"
            text = (target/"_paired_pool_receipt.json").read_text(encoding="utf-8")
            self.assertIn(self.query.text, (target/"_summary.json").read_text(encoding="utf-8"))
            parsed = json.loads(text)
            self.assertEqual(set(parsed),{"schema","execution","declared","queries"})
            self.assertEqual(parsed["execution"],"offline-fixture")
            self.assertEqual(set(parsed["queries"][0]),{"ordinal","raw","off","on"})
            self.assertNotIn("hidden",text)
            self.assertNotIn(self.query.text,text)
            self.assertNotIn(str(root),text)
            self.assertEqual(ix.calls,[self.query.text])


if __name__ == "__main__":
    unittest.main()
