"""Known-page structural comparison only; never prints FDA text."""
from collections import Counter
import json
from time import perf_counter
from urllib.request import build_opener, HTTPRedirectHandler, Request

from scripts.pdf_grid_on_demand import MAX_BYTES, candidate

URL = "https://www.accessdata.fda.gov/drugsatfda_docs/label/2026/761467s007lbl.pdf"
SHA = "550f2e5e64792ec0cfd54b477014e22f1bd743d52034e164491927ae44f28c64"
TARGETS = ((104, "Table 65"), (105, "Table 66"))

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def main():
    print("fda_single_request_start", flush=True)
    try:
        req = Request(URL, headers={"User-Agent": "OncoEvidence-Research/1.0 (single public reproducibility fixture)"})
        with build_opener(NoRedirect()).open(req, timeout=30) as f:
            if f.status != 200 or f.headers.get_content_type() != "application/pdf":
                raise ValueError("unexpected response")
            data = f.read(MAX_BYTES + 1)
    except Exception as exc:
        print("source_blocked", type(exc).__name__, getattr(exc, "code", None))
        raise SystemExit(2)
    counts, records = Counter(), []
    try:
        for page, target in (*TARGETS, (106, None)):
            start = perf_counter()
            result = candidate(data, SHA, page)
            status = result["status"]
            if status == "unverified_grid_candidate":
                assert result["sha256"] == SHA and result["physical_page"] == page
                assert len(result["box"]) == 4 and result["rows"] >= 2 and result["grid_cells"] >= 4
                outcome = ("correct" if result["table_label"] == target else "wrong") if target else (
                    "false_table66" if result["table_label"] == "Table 66" else "other_candidate")
            else:
                assert status in {"ambiguous", "no_candidate"}
                outcome = status
            if target:
                counts[outcome] += 1
            records.append(dict(page=page, target=target, outcome=outcome, result=result,
                                single_run_ms=round((perf_counter()-start)*1000, 2)))
    except Exception as exc:
        print("snapshot_or_replay_blocked", type(exc).__name__)
        raise SystemExit(2)
    print(json.dumps({"preselected_positive_pages": len(TARGETS), "positive_outcomes": counts,
                      "records": records}, sort_keys=True))
    assert records[-1]["outcome"] != "false_table66"

if __name__ == "__main__":
    main()
