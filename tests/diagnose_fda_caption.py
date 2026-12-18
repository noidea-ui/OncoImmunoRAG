"""Read the locked snapshot once; publish only gate counts and categories."""
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader

from ingestion import table_extractor as t
from replay_fda_pdf_page_provenance import obtain, WINDOWS


def gates(text, label):
    loose = re.compile(r"\b" + r"[ \t\r\n]+".join(map(re.escape, label.split())) + r"\b", re.I)
    refs = list(loose.finditer(text))
    strict = [m for m in t._CAPTION_RE.finditer(text)
              if " ".join(m["full"].casefold().split()) == label]
    data = {"characters": len(text), "loose": len(refs), "strict": len(strict),
            "anchored": sum(not text[text.rfind("\n", 0, m.start())+1:m.start()].strip(" \t>") for m in refs),
            "punctuation": {"allowed": 0, "dash": 0, "other": 0},
            "caption_gates": [],
            "production_emits": sum(" ".join(x.label.casefold().split()) == label
                                    for x in t._extract_from_text("locked.pdf", text))}
    for m in refs:
        suffix = text[m.end():].lstrip()
        char = suffix[:1]
        cat = "allowed" if char in {".", ":", "："} else "dash" if char in {"-", "–", "—"} else "other"
        data["punctuation"][cat] += 1
    for m in strict:
        start = m.end()
        nxt = t._NEXT_CAPTION_RE.search(text, pos=start)
        end = nxt.start() if nxt else min(start + t._MAX_BODY_CHARS, len(text))
        body = text[start:end]
        lines = [ln for ln in body.splitlines() if ln.strip()]
        endpoint = bool(t._detect_endpoints(m["full"] + " " + m["title"] + " " + body))
        rendered, _ = t._render_markdown(m["full"], m["title"], lines) if len(lines) >= t._MIN_BODY_LINES and endpoint else ("", 0)
        data["caption_gates"].append({"body_lines": len(lines), "body_chars": len(body),
                                      "bound": "next_caption" if nxt else "cap" if end < len(text) else "page_end",
                                      "endpoints_pass": endpoint, "render_pass": bool(rendered)})
    return data


def main():
    good = gates("Table 1. Synthetic OS\nHeading\nHR 0.50\n95% CI 0.3 to 0.6\n", "table 1")
    assert good["anchored"] == good["strict"] == 1 and good["caption_gates"][0]["endpoints_pass"]
    malformed = gates("Table 1 — Synthetic OS\nHR 0.50", "table 1")
    assert malformed["strict"] == 0 and malformed["punctuation"]["dash"] == 1
    assert gates("Refer to Table 1 for further details.", "table 1")["anchored"] == 0
    print("diagnostic synthetic gates verified", flush=True)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "locked-b.pdf"
        if not obtain(path):
            raise SystemExit(2)
        reader = PdfReader(path)
        targets = {page + shift for _, page in WINDOWS for shift in (-1, 0, 1)}
        report = {"page_count": len(reader.pages), "windows": {}}
        for page in sorted(targets):
            item = reader.pages[page - 1]
            plain = item.extract_text() or ""
            layout = item.extract_text(extraction_mode="layout") or ""
            report["windows"][page] = {
                label: {"plain": gates(plain, label), "layout_diagnostic_only": gates(layout, label)}
                for label, _ in WINDOWS
            }
        print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
