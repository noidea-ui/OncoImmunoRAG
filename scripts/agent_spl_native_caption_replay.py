"""Paired, post-reveal local-caption replay; no text from an archive is emitted."""
import hashlib
import importlib.util
import os
import re
import socket
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import agent_spl_heldout as io
from scripts import probe_spl_generic as archive
from scripts import spl_native_trial_link as revised

SOURCES = {
    "Z1": {"id": "Z1", "set_id": "b129fdc9-1d8e-425c-a5a9-8a2ed36dfbdf", "version": 24, "archive_id": 976113},
    "Y2": {"id": "Y2", "set_id": "741ff3e3-dc1a-45a6-84e5-2481b27131aa", "version": 38, "archive_id": 902357},
}
PINS = {
    "Z1": {
        "document": "1cc0ed2a-2c33-4027-90bb-572d717b81d2", "effective": "20260728",
        "zip_sha256": "db479a28b2a8c3f722551d85723bb6110278dae1f6ee1605698ccef201ef3ffc",
        "xml_sha256": "c9c8f500188644d910f9e8da031e06cd019cfe4c8b32a578b34672c63491f378",
    },
    "Y2": {
        "document": "0142c57f-6211-4638-8c48-c215686871b8", "effective": "20250710",
        "zip_sha256": "c126ee26a01fc09c2d95ffb6b3cea77a21190e6e3ddd30cd9f0c68ab7a4da73e",
        "xml_sha256": "e9d8a53fd857ca32a7bbeb95cf565e7ac56d9126d92f0f3ce88f6f9fda4a77c9",
    },
}
TARGETS = {
    12: (13, 42, 1, 23,
         "8c0e90b61c2ce1ddfdf728d5516c4b253f5c8ee78b71d98e13df32c25f280cbc", "NCT01288911"),
    13: (14, 42, 1, 29,
         "4bb0b604b84f50b3e90ee85ea595d1d5ec6aa4884bc315b98e099882b53acc0a", "NCT02003924"),
    14: (15, 42, 1, 38,
         "3012c9b01230898871ccd66e14f16c38f2d405219a8835f15cc53435395347f2", "NCT02677896"),
    15: (16, 42, 1, 48,
         "4b474b7e14387dd3ffe82a0a3511ceee59a42256b7246afc69e97f24ec17e1c3", "NCT02319837"),
}
OLD_BLOB = "d605a7337755bb6bc5b8a9e2201540371e4c3583"


def require(ok, code):
    if not ok:
        raise ValueError(code)


def publish(key, item):
    print(key + " " + io.canonical(item).decode("ascii"), end="", flush=True)


def isolated(host):
    return (re.fullmatch(r"net:\[\d+\]", host)
            and os.readlink("/proc/self/ns/net") != host
            and {n for _, n in socket.if_nameindex()} == {"lo"}
            and os.geteuid() != 0 and not os.getenv("GITHUB_TOKEN"))


def frozen(path):
    raw = path.read_bytes()
    blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
    require(blob == OLD_BLOB, "old_binder_pin")
    spec = importlib.util.spec_from_file_location("frozen_native_link", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load(label, work, old):
    src = SOURCES[label]
    path = work / label / "archive.zip"
    require(4 <= path.stat().st_size <= io.ARCHIVE_LIMIT, "archive_size")
    raw = path.read_bytes()
    args = (raw, src["set_id"], src["version"])
    ident, root = archive.archive_identity(*args, pins=PINS[label])
    prev = old.bind(*args, pins=PINS[label])
    nxt = revised.bind(*args, pins=PINS[label])
    require(prev["identity"] == ident == nxt["identity"], "unexpected_identity")
    return ident, root, prev["tables"], nxt["tables"]


def unique_label(rows, n):
    hits = [t for t in rows if t["printed_table"] == n]
    require(len(hits) == 1, "target_not_unique")
    return hits[0]


def caption_audit(root, goal, n):
    absolute, section, block, child, expected, _ = goal
    ns = archive.NS
    sections = list(root.iter(ns + "section"))
    node = list(sections[section - 1].findall(ns + "text")[block - 1])[child - 1]
    require(node is list(root.iter(ns + "table"))[absolute - 1], "native_locator")
    caps = node.findall(ns + "caption")
    require(len(caps) == 1, "native_caption_count")
    native = archive.visible(caps[0])
    require(hashlib.sha256(native.encode()).hexdigest() == expected, "native_caption_pin")
    # Bounded audit: no raw text, name tokens, text lengths, or paragraph content.
    return dict(colon=re.match(r"^Table\s+" + str(n) + r":", native, re.I) is not None,
                period=re.match(r"^Table\s+" + str(n) + r"\.", native, re.I) is not None,
                summary_heading="summary of efficacy results" in native.casefold(),
                efficacy_heading="efficacy results" in native.casefold(),
                radiographic_heading="radiographic progression-free survival" in native.casefold(),
                in_separator=" in " in native.casefold(), from_separator=" from " in native.casefold(),
                dash_separator=re.search(r"\s[-‐‑–—]\s", native) is not None,
                itt_population="(intent-to-treat population)" in native.casefold(),
                itt_analysis="(intent-to-treat analysis)" in native.casefold(),
                has_parenthetical="(" in native or ")" in native,
                approved_efficacy=revised.CAPTION_NATIVE_EFFICACY.fullmatch(native) is not None,
                approved_radiographic=revised.CAPTION_NATIVE_RADIOGRAPHIC.fullmatch(native) is not None)


def measure(work, host):
    require(isolated(host), "isolation")
    old = frozen(work / "old_binder.py")
    ident, root, previous, current = load("Z1", work, old)
    require(len(previous) == 15 and all(t.get("reason") == "unapproved_caption_grammar" for t in previous),
            "old_z1_regression")
    publish("SPL_CAPTION_SOURCE", dict(id="Z1", **ident))
    yident, _, yprev, ynext = load("Y2", work, old)
    ydigest = hashlib.sha256(io.canonical(yprev)).hexdigest()
    answers = []
    for num, goal in TARGETS.items():
        before, after = unique_label(previous, num), unique_label(current, num)
        for actual in (before, after):
            require(tuple(actual[k] for k in old.LOCATOR) == goal[:-1], "target_locator")
        require(before.get("reason") == "unapproved_caption_grammar", "old_reason")
        ok = after["status"] == "linked" and after.get("native_registry") == goal[-1]
        answer = dict(printed_table=num, table=after["table"], section=after["section"],
                      text=after["text"], table_child=after["table_child"],
                      old_reason=before["reason"], new_status=after["status"],
                      exit_caption_gate=after.get("reason") != "unapproved_caption_grammar",
                      exact_link=ok, caption_sha256=goal[-2],
                      shape=caption_audit(root, goal, num))
        if after["status"] == "linked":
            answer.update(native_registry=after["native_registry"],
                          anchor_child=after["anchor_child"], reference_child=after["reference_child"])
        else:
            answer["reason"] = after["reason"]
        answers.append(answer)
        publish("SPL_CAPTION_TARGET", answer)

    seen_before = {t["table"] for t in previous if t["status"] == "linked"}
    targets = {a["table"] for a in answers}
    extras = [dict(table=t["table"], printed_table=t["printed_table"],
                   section=t["section"], text=t["text"], table_child=t["table_child"],
                   caption_sha256=t["caption_sha256"])
              for t in current if t["status"] == "linked"
              and t["table"] not in targets and t["table"] not in seen_before]
    publish("SPL_CAPTION_SUMMARY", dict(
        stage="POST_REVEAL_DEVELOPMENT_ONLY", isolated=True, old_z1_rows=len(previous),
        new_z1_rows=len(current), scope_checked_targets=len(answers),
        exited_caption_gate=sum(a["exit_caption_gate"] for a in answers),
        exact_target_links=sum(a["exact_link"] for a in answers),
        wrong_target_links=sum(a["new_status"] == "linked" and not a["exact_link"] for a in answers),
        unscored_extra_link_count=len(extras), unscored_extra_links=extras,
        y2=dict(identity=yident, equal_all_rows=yprev == ynext, old_rows=len(yprev),
                new_rows=len(ynext), common_output_sha256=ydigest if yprev == ynext else None),
    ))
    require(yprev == ynext, "y2_has_changed")
    require(all(a["exit_caption_gate"] for a in answers), "caption_gate_remains")
    require(not any(a["new_status"] == "linked" and not a["exact_link"] for a in answers),
            "incorrect_target_link")


if __name__ == "__main__":
    try:
        mode, folder, extra = sys.argv[1:]
        path = Path(folder)
        if mode == "download" and extra in SOURCES:
            require(io.fetch(SOURCES[extra], path / extra) == "available", "download_unavailable")
            print("SPL_CAPTION_FETCH " + extra + " available")
        elif mode == "replay":
            measure(path, extra)
        else:
            raise ValueError("invalid_arguments")
    except Exception as exc:
        known = io.SAFE_REASONS | {"old_binder_pin", "archive_size", "unexpected_identity",
                "target_not_unique", "native_locator", "native_caption_count", "native_caption_pin",
                "isolation", "old_z1_regression", "target_locator", "old_reason", "y2_has_changed",
                "caption_gate_remains", "incorrect_target_link", "download_unavailable", "invalid_arguments"}
        code = str(exc) if type(exc).__name__ in ("ValueError", "Stop") and str(exc) in known else "refused"
        raise SystemExit("spl_caption_" + code) from None
