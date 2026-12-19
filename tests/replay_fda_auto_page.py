"""Fixed-pool structural page ranking, no clinical values or PDF artifacts in output."""

from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from math import log1p
from pathlib import Path
import logging
import re
import sys
from urllib.request import build_opener, HTTPRedirectHandler, Request

from pypdf import PdfReader

from scripts.pdf_grid_on_demand import CAPTION, MAX_BYTES, candidate
from tests.replay_pdf_grid_fda import URL, SHA
from tests.replay_pdf_grid_on_demand import pdf, rules


K = 3
WORD = re.compile(r"[a-z0-9]+")
FIXTURE = Path(__file__).with_name("fda_auto_page_frozen.json")
for namespace in ("pypdf", "pdfminer", "pdfplumber"):
    logging.getLogger(namespace).setLevel(logging.CRITICAL + 1)


def trusted_page_texts(data, digest, page_count):
    if not isinstance(data, bytes) or len(data) > MAX_BYTES or not data.startswith(b"%PDF-"):
        raise ValueError("Format or size gate failed")
    if sha256(data).hexdigest() != digest:
        raise ValueError("Snapshot identity gate failed")
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted or len(reader.pages) != page_count:
        raise ValueError("Page count or encryption gate failed")
    return [page.extract_text() or "" for page in reader.pages]


class PageRank:
    def __init__(self, texts):
        self.items = [Counter(WORD.findall(text.casefold())) for text in texts]
        self.df = Counter(token for item in self.items for token in item)
        self.mean = sum(sum(c.values()) for c in self.items) / len(self.items) if self.items else 0

    def rank(self, query):
        tokens = sorted(set(WORD.findall(query.casefold())))
        if not self.mean:
            return []
        rows = []
        for physical_page, counts in enumerate(self.items, 1):
            length = sum(counts.values())
            score = sum(
                log1p((len(self.items) - self.df[t] + 0.5) / (self.df[t] + 0.5))
                * counts[t] * 2.2 / (counts[t] + 1.2 * (0.25 + 0.75 * length / self.mean))
                for t in tokens if counts[t]
            )
            if score > 0:
                rows.append((score, physical_page))
        rows.sort(key=lambda hit: (-hit[0], hit[1]))
        return [page for _, page in rows[:K]]


def caption(text):
    matches = [CAPTION.match(line) for line in text.splitlines()]
    picked = [match[1].upper() for match in matches if match]
    if len(picked) != 1:
        return {"status": "ambiguous" if picked else "missing"}
    return {"status": "candidate", "label": "Table " + picked[0]}


def grid(data, digest, page):
    observed = candidate(data, digest, page)
    status = observed["status"]
    if status == "unverified_grid_candidate":
        if (observed["sha256"] != digest or observed["physical_page"] != page
                or len(observed["box"]) != 4 or observed["rows"] < 2 or observed["grid_cells"] < 4):
            raise ValueError("Grid binding or minimum geometry gate failed")
        return {"status": "candidate", "label": observed["table_label"]}
    if status not in {"ambiguous", "no_candidate"}:
        raise ValueError("Unexpected grid candidate state")
    return {"status": "ambiguous" if status == "ambiguous" else "missing"}


def same_pool_decisions(pages, texts, data, digest, *, grid_fn=grid):
    if (len(pages) > K or len(set(pages)) != len(pages)
            or any(type(p) is not int or p < 1 or p > len(texts) for p in pages)):
        raise ValueError("Candidate page budget or domain violated")
    # Two independent inspections of the exact ranked candidates; no replacement/refill.
    return {
        "caption": {page: caption(texts[page - 1]) for page in pages},
        "grid": {page: grid_fn(data, digest, page) for page in pages},
    }


def score(pages, arms, gold):
    p, label = gold
    if any(list(values) != pages for values in arms.values()):
        raise ValueError("Compared methods did not receive the same pages")
    row = {"target_page_rank": (pages.index(p) + 1 if p in pages else None), "ranked_pages": pages}
    for arm, labels in arms.items():
        out = labels.get(p)
        outcome = "not_searched" if out is None else out["status"]
        if outcome == "candidate":
            outcome = "exact" if out["label"] == label else "wrong"
        row[arm] = {
            "target_page_outcome": outcome,
            "other_ranked_pages_with_candidate": sum(
                v["status"] == "candidate" for pg, v in labels.items() if pg != p
            ),
        }
    return row


def paired(rows, no_locator, data, digest, texts):
    ranker = PageRank(texts)
    score_rows = {}
    for case in rows:
        pages = ranker.rank(case["query"])
        compared = same_pool_decisions(pages,texts,data,digest)
        score_rows[case["probe"]] = score(pages,compared,case["gold"])
    # Broad/missing intent controls are not unique-target cases. Both methods
    # run no region decision for these probes; report only raw lexical counts.
    no_locator_counts = {case["probe"]:len(ranker.rank(case["query"])) for case in no_locator}
    raw_hit = sum(result["target_page_rank"] is not None for result in score_rows.values())
    counts = {
        "page_hits_at_3": raw_hit,
        "cases": len(score_rows),
        "correct_regions_unverified_locators": {
            arm:sum(v[arm]["target_page_outcome"]=="exact" for v in score_rows.values()) for arm in ("caption","grid")
        },
        "no_locator_rank_counts_without_region_decisions": no_locator_counts,
    }
    return counts,score_rows


def literal_text(text, y):
    if re.fullmatch(r"[a-zA-Z0-9: ]+",text) is None:
        raise ValueError("Unsupported synthetic fixture text")
    return f"BT /F1 12 Tf 72 {y} Td ({text}) Tj ET"


def run_synthetic(frozen):
    settings = frozen["synthetic"]
    streams = []
    for line,second,has_grid in settings["pages"]:
        pieces = [literal_text(line,700)]
        if second:
            pieces.append(literal_text(second,683))
        if has_grid:
            pieces.append(rules(655))
        streams.append("\n".join(pieces))
    data = pdf(streams)
    digest = sha256(data).hexdigest()
    texts = trusted_page_texts(data,digest,len(streams))
    counts,rows = paired(settings["neutral_queries"],settings["no_locator_unscored"],data,digest,texts)
    for case in settings["neutral_queries"]:
        row = rows[case["probe"]]
        assert (row["target_page_rank"] is not None)==case["page_hit"], case["probe"]
        for arm,wanted in case["expected"].items():
            # A missed raw page must be explicitly outside the inspected budget.
            actual = row[arm]["target_page_outcome"]
            assert actual == (wanted if case["page_hit"] else "not_searched"), (case["probe"],arm,actual)
    assert counts["no_locator_rank_counts_without_region_decisions"] == {"synthetic_no_overlap":0}
    assert [*rows["syn_budget_miss"]["ranked_pages"]]==[5,6,7]
    observed_pages = []
    def grid_spy(data,digest,page):
        observed_pages.append(page)
        return grid(data,digest,page)
    same_pool_decisions([5,6,7],texts,data,digest,grid_fn=grid_spy)
    assert observed_pages == [5,6,7]
    print(json.dumps({"synthetic_neutral_engineering_controls":counts,"rows":rows},sort_keys=True),flush=True)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def load_one_fda_snapshot():
    req = Request(URL,headers={"User-Agent":"OncoEvidence-Research/1.0 (single public reproducibility fixture)"})
    print("READ_ONE_OFFICIAL_FDA_B_SNAPSHOT_NO_RETRY",flush=True)
    with build_opener(NoRedirect()).open(req,timeout=30) as reply:
        if reply.status != 200 or reply.geturl()!=URL or reply.headers.get_content_type()!="application/pdf":
            raise ValueError("Pinned response type gate failed")
        return reply.read(MAX_BYTES+1)


def run_real_literal(frozen):
    # No disk artifacts, no quoted source text or values. Identity and page-count
    # checks precede any retrieval/ranking. Side effects cannot be retried here.
    settings = frozen["real"]
    try:
        data = load_one_fda_snapshot()
        texts = trusted_page_texts(data,SHA,settings["physical_pages"])
    except Exception as exc:
        print("FDA_B_SOURCE_OR_IDENTITY_GATE_BLOCKED",type(exc).__name__)
        return 2
    try:
        counts,rows = paired(
            settings["literal_identifier_control"],settings["no_locator_unscored"],data,SHA,texts
        )
        window = settings["known_window_outside_rank"]
        local_page = window["physical_page"]
        off = caption(texts[local_page-1])
        on = grid(data,SHA,local_page)
        known_window = {arm:{"status": outcome["status"],"matched_excluded_label":outcome.get("label")==window["must_not_label"]}
                        for arm,outcome in {"caption":off,"grid":on}.items()}
    except Exception as exc:
        print("FDA_B_PAGE_RANK_OR_GRID_READ_BLOCKED",type(exc).__name__)
        return 3
    print(json.dumps({
        "fda_b_literal_identifier_diagnostic_only":counts,
        "snapshot_pages_verified": len(texts),
        "ordinary_semantic_retrieval_scored": False,
        "rows":rows,
        "known_window_control_not_part_of_retrieval":known_window,
    },sort_keys=True),flush=True)
    return 0


def main():
    frozen = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if sys.argv[1:] == ["--synthetic"]:
        run_synthetic(frozen)
        return 0
    if sys.argv[1:] == ["--fda-b-literal-once"]:
        return run_real_literal(frozen)
    print("Select exactly one declared run mode")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
