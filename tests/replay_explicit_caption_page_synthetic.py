"""Synthetic-only explicit table-ID candidate strategy; no source access."""

from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.pdf_grid_on_demand import CAPTION
from tests.replay_fda_auto_page import K, PageRank, same_pool_decisions, score, trusted_page_texts
from tests.replay_pdf_grid_on_demand import pdf, rules


FIXTURE = Path(__file__).with_name("explicit_caption_page_frozen.json")
LABEL_QUERY = re.compile(r"[ \t]*table[ \t]+([0-9]{1,4}[A-Za-z]?)[ \t]*", flags=re.I|re.ASCII)
DOT_LEADERS = re.compile(r"(?:\.[ \t]*){3,}")


class CaptionShapeIndex:
    def __init__(self, texts, *, scope, expected_page_count):
        self.scope = scope
        # Treat blank output as unknown evidence, not proof the page has no label.
        self.complete = (
            type(expected_page_count) is int and expected_page_count > 0
            and expected_page_count == len(texts)
            and all(isinstance(text,str) and text.strip() for text in texts)
        )
        self.label_positions = {}
        if self.complete:
            for page,text in enumerate(texts,1):
                for line_number,line in enumerate(text.splitlines(),1):
                    match = CAPTION.match(line)
                    if match and not DOT_LEADERS.search(line):
                        key = match[1].upper()
                        self.label_positions.setdefault(key,[]).append((page,line_number))

    def rank_with_promotion(self, baseline, query, *, requested_scope):
        parsed = LABEL_QUERY.fullmatch(query)
        if not parsed:
            return baseline, "not_explicit_table_id"
        if (not self.scope or not requested_scope
                or len(self.scope)!=2 or any(not part for part in self.scope)
                or self.scope!=requested_scope):
            return baseline, "unbound_snapshot"
        if not self.complete:
            return baseline, "incomplete_inventory"
        positions = self.label_positions.get(parsed[1].upper(),())
        if not positions:
            return baseline, "no_caption_shape"
        if len(positions) != 1:
            return baseline, "ambiguous_caption_shape"
        page,_ = positions[0]
        # All-page pre-index is extra preprocessing, not a pure in-shortlist rerank.
        # Ranked budget stays constant and no inspection result can refill the shortlist.
        return [page,*[other for other in baseline if other!=page]][:K],"unique_caption_shape"


def safe_text_line(text,y):
    if re.fullmatch(r"[a-zA-Z0-9:. ]+",text) is None:
        raise ValueError("Unsupported synthetic fixture text")
    return f"BT /F1 12 Tf 72 {y} Td ({text}) Tj ET"


def source(rows,special):
    streams = []
    for n,(first,extra,want_grid) in enumerate(rows,1):
        captions = special.get(str(n),[t for t in (first,extra) if t])
        pieces = [safe_text_line(text,700-17*i) for i,text in enumerate(captions)]
        if want_grid:
            pieces.append(rules(655))
        streams.append("\n".join(pieces))
    data = pdf(streams)
    digest = sha256(data).hexdigest()
    return data,digest,trusted_page_texts(data,digest,len(rows))


def build_case(corpora,fixture,case):
    kind = "dups-expanded" if case.get("forceDuplicateOutsidePool") else "ordinary"
    data,digest,texts = corpora[kind]
    expected_page_count = len(texts)
    if case.get("inventory") == "blank_last":
        texts = texts[:-1]+[""]
    elif case.get("inventory") == "missing_last":
        texts = texts[:-1]
    direct_scope = tuple(fixture["approved_snapshot_scope"])
    wanted = {
        "locked":direct_scope,
        "wrong_version":(direct_scope[0],"v0"),
        "wrong_report":("other-report",direct_scope[1]),
        "missing":None,
    }[case["scope"]]
    return data,digest,texts,expected_page_count,direct_scope,wanted


def main():
    frozen = json.loads(FIXTURE.read_text(encoding="utf-8"))
    pages = frozen["pages"]
    corpora = {
        "ordinary":source(pages,frozen["special_page_lines"]),
        "dups-expanded":source(pages+frozen["duplicate_distractors"],frozen["special_page_lines"]),
    }
    tallies = {"case_count":0,"target_count":0,"base_page_hits":0,"caption_priority_page_hits":0,
               "base_grid_locators":0,"caption_priority_grid_locators":0,"unchanged_on_nonunique_or_unbound":0}
    reports = {}
    for case in frozen["cases"]:
        key = case["case"]
        data,digest,texts,count,bound,wanted = build_case(corpora,frozen,case)
        ranker = PageRank(texts)
        baseline = ranker.rank(case["query"])
        ix = CaptionShapeIndex(texts,scope=bound,expected_page_count=count)
        treated,status = ix.rank_with_promotion(baseline,case["query"],requested_scope=wanted)
        assert len(baseline) <= K and len(treated) <= K, key
        assert status == case["expected"], (key,status)
        tallies["case_count"] += 1
        entry = {"diagnostic":status}
        if status != "unique_caption_shape":
            assert treated == baseline, key
            tallies["unchanged_on_nonunique_or_unbound"] += 1
        else:
            assert treated[0] == case["selectedPage"], (key,treated)
        if case.get("forceDuplicateOutsidePool"):
            label = LABEL_QUERY.fullmatch(case["query"])[1]
            positions = ix.label_positions[label]
            assert len(positions) == 2 and any(p not in baseline for p,_ in positions), key
            entry["duplicate_confirmed_outside_baseline_pool"] = True
        if case.get("gold"):
            p,label = case["gold"]
            counts = {}
            tallies["target_count"] += 1
            if case.get("baselineMiss"):
                assert p not in baseline,key
            for arm,ranked in (("base",baseline),("caption_priority",treated)):
                decisions = same_pool_decisions(ranked,texts,data,digest)
                judged = score(ranked,decisions,(p,label))
                counts[arm] = {"page_rank":judged["target_page_rank"],
                               "grid":judged["grid"]["target_page_outcome"]}
                tallies[arm+"_page_hits"] += int(p in ranked)
                tallies[arm+"_grid_locators"] += int(counts[arm]["grid"]=="exact")
            entry["paired_outcomes"] = counts
        if case.get("expectNoGrid"):
            observed = same_pool_decisions(treated,texts,data,digest)["grid"][treated[0]]
            assert observed["status"]=="missing", (key,observed["status"])
            entry["grid_candidate_on_promoted_page"] = False
        reports[key] = entry
    assert tallies["case_count"] == 20
    print(json.dumps({"synthetic_only":True,"budget_each":K,"counts":tallies,"rows":reports},sort_keys=True))


if __name__ == "__main__":
    main()
