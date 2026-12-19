"""Frozen PDF B literal labels: shared baseline, separately indexed caption text."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from time import perf_counter

import pdfplumber

from scripts.pdf_grid_on_demand import CAPTION
from tests.replay_explicit_caption_page_synthetic import CaptionShapeIndex, DOT_LEADERS, main as original_synthetic, safe_text_line
from tests.replay_fda_auto_page import K, PageRank, SHA, URL, grid, load_one_fda_snapshot, score, trusted_page_texts
from tests.replay_pdf_grid_on_demand import pdf, rules


CONTRACT = Path(__file__).with_name("fda_caption_key_replay_frozen.json")
EXPECTED_PAGES = 192


def timed(call, *args, **kwargs):
    started = perf_counter()
    result = call(*args, **kwargs)
    return result, round((perf_counter() - started) * 1000, 3)


def physical_lines(data, count):
    """Physical text lines only; never run grid detection here."""
    with pdfplumber.open(BytesIO(data)) as doc:
        if len(doc.pages) != count or [p.page_number for p in doc.pages] != list(range(1, count + 1)):
            raise ValueError("Physical-line inventory did not match the fixed snapshot")
        return [
            "\n".join(line["text"] for line in page.extract_text_lines(layout=False, return_chars=False))
            for page in doc.pages
        ]


def lookup_grid(data, digest, candidate_pages, page_count):
    if (len(candidate_pages) > K or len(set(candidate_pages)) != len(candidate_pages)
            or any(type(p) is not int or p < 1 or p > page_count for p in candidate_pages)):
        raise ValueError("Invalid candidate budget or page")
    return {p:grid(data,digest,p) for p in candidate_pages}


def io_plan(query, scope, ranker, raw_index, line_index):
    pool, ms = timed(ranker.rank, query)
    raw, raw_ms = timed(raw_index.rank_with_promotion, pool, query, requested_scope=scope)
    lines, line_ms = timed(line_index.rank_with_promotion, pool, query, requested_scope=scope)
    return {
        "bm25": (pool, "bm25", ms, 0.0),
        "raw_caption_key": (*raw, ms, raw_ms),
        "physical_line_caption_key": (*lines, ms, line_ms),
    }


def shape_locator_counts(texts, expected_page, table_label):
    """Evaluator-only diagnostic; raw text and source content never leave this function."""
    want = table_label.removeprefix("Table ").upper()
    target = elsewhere = 0
    for p,text in enumerate(texts,1):
        for line in text.splitlines():
            match = CAPTION.match(line)
            if match and not DOT_LEADERS.search(line) and match[1].upper()==want:
                if p == expected_page:
                    target += 1
                else:
                    elsewhere += 1
    return {"at_expected_page":target,"elsewhere":elsewhere}


def replay(data, digest, page_count, scope, cases, adjacent=None):
    raw, raw_ms = timed(trusted_page_texts, data, digest, page_count)
    lines, lines_ms = timed(physical_lines, data, page_count)
    ranker, rank_index_ms = timed(PageRank, raw)
    raw_index, raw_index_ms = timed(CaptionShapeIndex,raw,scope=scope,expected_page_count=page_count)
    line_index, line_index_ms = timed(CaptionShapeIndex,lines,scope=scope,expected_page_count=page_count)

    # Entire prediction and inspection stage receives only the predeclared query,
    # fixed scope and snapshot. References are attached only after all arms finish.
    decisions = {}
    for case in cases:
        plan = io_plan(case["query"],scope,ranker,raw_index,line_index)
        by_arm = {}
        for arm,(pages,priority,base_rank_ms,caption_policy_ms) in plan.items():
            locations, inspect_ms = timed(lookup_grid,data,digest,pages,page_count)
            by_arm[arm] = (pages,priority,base_rank_ms,caption_policy_ms,locations,inspect_ms)
        decisions[case["probe"]] = by_arm

    labels = {}
    for case in cases:
        by_arm = decisions[case["probe"]]
        expected_page, expected_label = case["gold"]
        located = {}
        for arm,(pages,priority,base_rank_ms,caption_policy_ms,locations,inspect_ms) in by_arm.items():
            status = score(pages,{arm:locations},case["gold"])
            located[arm] = {
                "page_rank":status["target_page_rank"],
                "ranked_pages":pages,
                "priority_rule":priority,
                **status[arm],
                "bm25_query_ms_shared":base_rank_ms,
                "extra_caption_rule_ms":caption_policy_ms,
                "grid_inspector_ms":inspect_ms,
            }
        labels[case["probe"]] = {
            "arms":located,
            "observed_shapes_after_ranking":{
                "raw_caption_key":shape_locator_counts(raw,expected_page,expected_label),
                "physical_line_caption_key":shape_locator_counts(lines,expected_page,expected_label),
            },
        }
    aggregate = {
        arm:{
            "hit_at_3":sum(row["arms"][arm]["page_rank"] is not None for row in labels.values()),
            "target_grid_locator":sum(row["arms"][arm]["target_page_outcome"]=="exact" for row in labels.values()),
            "denominator":len(labels),
        }
        for arm in ("bm25","raw_caption_key","physical_line_caption_key")
    }
    out = {
        "verified_pages":page_count,
        "literal_only":True,
        "semantic_questions_scored":False,
        "shared_candidate_max":K,
        "blank_text_pages":{"pypdf_plain":sum(not row.strip() for row in raw),
                            "pdfplumber_physical_lines":sum(not row.strip() for row in lines)},
        "caption_complete_preconditions":{"raw_caption_key":raw_index.complete,
                                          "physical_line_caption_key":line_index.complete},
        "preprocess_ms_single_run":{
            "raw_text_and_snapshot_validation":raw_ms,
            "raw_bm25_index":rank_index_ms,
            "raw_caption_key_index":raw_index_ms,
            "physical_line_text":lines_ms,
            "physical_line_caption_key_index":line_index_ms,
        },
        "aggregate":aggregate,
        "rows":labels,
    }
    if adjacent is not None:
        p = adjacent["physical_page"]
        label = adjacent["must_not_label"]
        adjacent_grid = grid(data,digest,p)
        out["adjacent_known_window_not_retrieval"] = {
            "grid_status":adjacent_grid["status"],
            "grid_matched_excluded_label":adjacent_grid.get("label")==label,
            "raw_caption_shapes_at_window":shape_locator_counts(raw,p,label)["at_expected_page"],
            "physical_line_caption_shapes_at_window":shape_locator_counts(lines,p,label)["at_expected_page"],
        }
    return out


def offline():
    original_synthetic()  # prior frozen 20 independent shape and scope controls, no HTTP
    # Draw number first and Word Table later at its earlier physical x coordinate.
    # This intentionally contrasts stream order with visual line ordering.
    pieces = [
        "BT /F1 12 Tf 106 700 Td (42: cobalt heading) Tj ET",
        "BT /F1 12 Tf 72 700 Td (Table) Tj ET",
        rules(655),
    ]
    text_distractors = [safe_text_line("See Table 42 42 table 42 42 42",700)]*3
    data = pdf(["\n".join(pieces),*text_distractors])
    digest = sha256(data).hexdigest()
    predicted = replay(data,digest,4,("fixture","v1"),[
        {"probe":"synthetic_visual_order","query":"table 42","gold":[1,"Table 42"]}
    ])
    record = predicted["rows"]["synthetic_visual_order"]
    assert record["observed_shapes_after_ranking"]["raw_caption_key"]["at_expected_page"]==0
    assert record["observed_shapes_after_ranking"]["physical_line_caption_key"]["at_expected_page"]==1
    assert record["arms"]["bm25"]["target_page_outcome"]=="not_searched"
    assert record["arms"]["raw_caption_key"]["target_page_outcome"]=="not_searched"
    assert record["arms"]["physical_line_caption_key"]["target_page_outcome"]=="exact"
    assert predicted["blank_text_pages"]=={"pypdf_plain":0,"pdfplumber_physical_lines":0}
    for bad_digest,bad_count in [("0"*64,4),(digest,5)]:
        try:
            trusted_page_texts(data,bad_digest,bad_count)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid snapshot accepted")
    print(json.dumps({"offline_net_disabled_fixture_only":predicted},sort_keys=True),flush=True)


def one_shot():
    fixed = json.loads(CONTRACT.read_text(encoding="utf-8"))
    src = fixed["snapshot"]
    if (src["url"] != URL or src["sha256"] != SHA
            or src["expected_pages"] != EXPECTED_PAGES or src["read_once"] is not True):
        print("PINNED_CONTRACT_MISMATCH_NO_FETCH",flush=True)
        return 2
    try:
        # Exactly one call of the pre-existing guarded, no-redirect reader.
        data = load_one_fda_snapshot()
    except Exception as exc:
        print("SOURCE_BLOCKED_DO_NOT_RETRY",type(exc).__name__,flush=True)
        return 2
    try:
        result = replay(data,SHA,EXPECTED_PAGES,tuple(src["scope"]),fixed["cases"],fixed["known_window"])
    except Exception as exc:
        # Never disclose text, exception details, bytes or config in real logs.
        print("IDENTITY_OR_EXPERIMENT_BLOCKED_DO_NOT_RETRY",type(exc).__name__,flush=True)
        return 3
    print(json.dumps({"one_shot_fda_b_caption_key_replay":result},sort_keys=True),flush=True)
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--offline"]:
        offline()
    elif sys.argv[1:] == ["--once"]:
        raise SystemExit(one_shot())
    else:
        raise SystemExit("Select the declared offline or one-shot mode.")
