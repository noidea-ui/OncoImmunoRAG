"""Frozen fixture for end-to-end caption metadata cache parity; offline only."""

import json
from pathlib import Path
import unittest
from dataclasses import replace
from hashlib import sha256
from unittest.mock import patch

from tests import caption_position_cache as impl
from tests.replay_explicit_caption_page_synthetic import safe_text_line
from tests.replay_pdf_grid_on_demand import pdf,rules


F = json.loads(Path(__file__).with_name("caption_cache_frozen.json").read_text(encoding="utf-8"))
DEFAULT = F["settings"]["default_profile"]
WIDE = F["settings"]["alternate_profile"]


def fixture_bytes(*, page=1, blank=False, extra_label=False):
    # Literal the previous visual-order fixture; its physical text line differs from its stream order.
    title = "\n".join([
        "BT /F1 12 Tf 106 700 Td (42: cobalt heading) Tj ET",
        "BT /F1 12 Tf 72 700 Td (Table) Tj ET",
        rules(655),
    ])
    normal = safe_text_line("See Table 42 42 table 42 42 42",700)
    doc = [normal]*4
    doc[page-1] = title
    if blank:
        doc[-1] = ""
    if extra_label:
        doc[2] = safe_text_line("Table 43: other chapter",700)+"\n"+rules(655)
    return pdf(doc)


def pin(data):
    return impl.Pin("fixture-report","v1",sha256(data).hexdigest(),F["settings"]["expected_count"])


def scope(p):
    return (p.report,p.version)


def canonical(out):
    return json.dumps(out,sort_keys=True,allow_nan=False).encode("utf-8")


class MemoizedPositionsTests(unittest.TestCase):
    def setUp(self):
        self.data = fixture_bytes()
        self.pin = pin(self.data)
        self.cache = impl.CaptionCache(capacity=F["settings"]["capacity"],position_limit=F["settings"]["positions_per_entry"])
        self.tally = impl.CallCounter()

    def run_route(self,data=None,binding=None,*,query="table 42",profile=DEFAULT,request_scope=None):
        data = self.data if data is None else data
        bound = self.pin if binding is None else binding
        s = scope(bound) if request_scope is None else request_scope
        return impl.route(data,bound,s,profile,query,cache=self.cache,counter=self.tally)

    def test_primary_frozen_four_runs_identical_every_byte(self):
        control = impl.CallCounter()
        legacy = [impl.route(self.data,self.pin,scope(self.pin),DEFAULT,q,cache=None,counter=control)
                  for q in F["primary"]["queries"]]
        treatment = [self.run_route(query=q) for q in F["primary"]["queries"]]
        self.assertEqual(len(treatment),F["primary"]["identical_operations"])
        self.assertEqual(control.physical_extractor_calls,F["primary"]["expensive_calls_cache_off"])
        self.assertEqual(self.tally.physical_extractor_calls,F["primary"]["expensive_calls_cache_on"])
        self.assertEqual([x[1]["path"] for x in treatment],["miss_cached","hit","hit","hit"])
        self.assertEqual([canonical(x[0]) for x in legacy],[canonical(x[0]) for x in treatment])
        observed = treatment[0][0]
        self.assertEqual(observed["pages"][0],F["primary"]["known_expected_page"])
        self.assertEqual(observed["regions"][0]["status"],"unverified_grid_candidate")
        self.assertEqual(observed["regions"][0]["table_label"],"Table 42")
        print(json.dumps({"offline_primary":{
            "queries":len(treatment),"cache_off_physical_calls":control.physical_extractor_calls,
            "cache_on_physical_calls":self.tally.physical_extractor_calls,
            "cache_off_index_path_ms":[x[1]["cache_index_wall_ms"] for x in legacy],
            "cache_on_index_path_ms":[x[1]["cache_index_wall_ms"] for x in treatment],
            "cache_off_physical_ms":[x[1]["physical_extract_ms"] for x in legacy],
            "cache_on_physical_ms":[x[1]["physical_extract_ms"] for x in treatment],
            "candidate_scope_ranks_and_grid_payload_bytes_equal":True,
        }},sort_keys=True),flush=True)

    def test_metadata_reused_for_another_query_not_memoized_answer(self):
        positive,out1 = self.run_route(query="table 42")
        missing,out2 = self.run_route(query="table 87")
        self.assertEqual((out1["path"],out2["path"]),("miss_cached","hit"))
        self.assertEqual(self.tally.physical_extractor_calls,1)
        self.assertEqual(positive["priority"],"unique_caption_shape")
        self.assertEqual(missing["priority"],"no_caption_shape")
        self.assertNotEqual(canonical(positive),canonical(missing))

    def test_same_report_new_bytes_do_not_reuse_old_prioritized_page(self):
        first,_ = self.run_route()
        moved = fixture_bytes(page=2)
        second,metrics = self.run_route(moved,pin(moved))
        self.assertEqual(metrics["path"],"miss_cached")
        self.assertEqual((first["pages"][0],second["pages"][0]),(1,2))
        self.assertEqual(self.tally.physical_extractor_calls,2)
        with self.assertRaisesRegex(ValueError,"Snapshot bytes"):
            self.run_route(moved,self.pin)
        with self.assertRaisesRegex(ValueError,"Unsupported"):
            self.run_route(bytearray(self.data),self.pin)
        self.assertEqual(self.tally.physical_extractor_calls,2)

    def test_bound_report_version_profile_and_count_must_match(self):
        self.run_route()
        changed_version = replace(self.pin,version="v2")
        changed_report = replace(self.pin,report="new-report")
        for bound in (changed_version,changed_report):
            payload,timing = self.run_route(binding=bound)
            self.assertEqual(timing["path"],"miss_cached")
            self.assertEqual(payload["scope"],list(scope(bound)))
        with patch.object(impl,"_full_physical_lines",wraps=impl._full_physical_lines) as operation:
            _,timing = self.run_route(binding=changed_report,profile=WIDE)
            self.assertEqual(timing["path"],"miss_cached")
            self.assertEqual(operation.call_count,1)
            key = operation.call_args.args[1]
            self.assertEqual((key.profile,key.x_tolerance),(WIDE,6))
            self.assertTrue(key.package_version and key.revision)
        before = self.tally.physical_extractor_calls
        for kwargs in (
            {"request_scope":("wrong","v1")},{"request_scope":()},
            {"profile":"unknown"},{"binding":replace(self.pin,expected_pages=3)},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.run_route(**kwargs)
        self.assertEqual(self.tally.physical_extractor_calls,before)

    def test_blank_or_failed_new_snapshot_never_returns_old_or_persists_partial_scan(self):
        saved,_ = self.run_route()
        blank = fixture_bytes(blank=True)
        for _ in range(2):
            new,timing = self.run_route(blank,pin(blank))
            self.assertEqual(new["priority"],"incomplete_inventory")
            self.assertEqual(timing["path"],"miss_no_store")
            self.assertNotEqual(new["pages"],saved["pages"])
        moved = fixture_bytes(page=2)
        with patch.object(impl,"_full_physical_lines",side_effect=RuntimeError("test extraction failure")):
            with self.assertRaisesRegex(RuntimeError,"test extraction failure"):
                self.run_route(moved,pin(moved))
        self.assertEqual(len(self.cache.keys()),1)
        success,timing = self.run_route(moved,pin(moved))
        self.assertEqual((success["pages"][0],timing["path"]),(2,"miss_cached"))
        self.assertEqual(self.tally.physical_extractor_calls,5)

    def test_hard_entry_position_bound_without_truncating_routing(self):
        self.cache = impl.CaptionCache(capacity=2,position_limit=1)
        larger = fixture_bytes(extra_label=True)
        samples = [self.run_route(larger,pin(larger)) for _ in range(2)]
        off,_ = impl.route(larger,pin(larger),scope(pin(larger)),DEFAULT,"table 42",
                           cache=None,counter=impl.CallCounter())
        self.assertEqual(self.cache.keys(),())
        self.assertEqual(self.tally.physical_extractor_calls,2)
        self.assertEqual([x[1]["path"] for x in samples],["miss_no_store"]*2)
        self.assertEqual([canonical(x[0]) for x in samples],[canonical(off)]*2)

    def test_lru_capacity_and_detached_index_cannot_mutate_entry(self):
        self.run_route()
        key = self.cache.keys()[0]
        immutable = self.cache.get(key)
        self.assertTrue(immutable.complete)
        self.assertEqual(immutable.rows,(("42",((1,1),)),))
        view = immutable.detached_index(key)
        view.label_positions["42"].clear()
        view.label_positions["999"] = [(4,9)]
        self.assertEqual(self.cache.get(key).rows,(("42",((1,1),)),))
        o,timing = self.run_route()
        self.assertEqual((o["pages"][0],timing["path"]),(1,"hit"))
        data2,data3 = fixture_bytes(page=2),fixture_bytes(page=3)
        self.run_route(data2,pin(data2))
        self.run_route()
        self.run_route(data3,pin(data3))
        self.assertEqual([x.digest for x in self.cache.keys()],[self.pin.expected_digest,pin(data3).expected_digest])
        _,timing = self.run_route(data2,pin(data2))
        self.assertEqual(timing["path"],"miss_cached")
        self.assertEqual(len(self.cache.keys()),2)


if __name__ == "__main__":
    unittest.main()
