"""Opt-in development replay; catalogue labels, not BGE, blinded gold, or verified figure links."""
from collections import Counter
from types import SimpleNamespace as NS

# Importing executes all original replay assertions before this opt-in arm.
from catalogue_scope_replay import A, B, CM, D, E, EV, I, J, L, M, P, V, bindings, cases, docs
from retrieval.scoped_selector import scoped_select

K = 3
ITT = "Intention-to-treat"
OS, INTERIM, PFS = "Overall survival", "Overall survival (interim)", "Progression-free survival (BICR)"
LIVER = "With liver metastases"
# Reviewed labels transcribed from demo/evidence-review/catalog.js@ee8830a50f747544325e26ccc566510fcb020f99.
CATALOG = {
    B: (EV, E, LIVER, OS, "Figure 3B"),
    D: (EV, E, "Without liver metastases", OS, "Figure 3D"),
    P: (EV, E, LIVER, PFS, "Figure 3A"),
    I: (CM, J, ITT, INTERIM, "Figure 1B"),
    M: (CM, J, "Tumor PD-L1 ≥1%", INTERIM, "Figure 2B"),
    L: (CM, A, ITT, INTERIM, "Figure 2A · ITT"),
}
# Explicit target constraints for the same cases in their frozen input order.
# These contain no answer row IDs or expected locators.
SCOPES = [
    (CM, A, ITT, INTERIM), (CM, J, ITT, INTERIM),
    (EV, E, LIVER, OS), (EV, E, LIVER, OS), (CM, J, ITT, INTERIM),
    (CM, A, ITT, INTERIM), (EV, E, LIVER, OS), (None, None, ITT, INTERIM),
]


def known(value):
    return isinstance(value, str) and value.strip().casefold() not in {"", "unknown", "n/a", "?"}


def exact(scope, hits, catalog):
    if not all(map(known, scope)):
        return None
    possible = []
    uncertain = False
    for hit in hits[:K]:
        meta = hit.node.metadata
        row = catalog.get(meta["key"])
        if row is None:
            # Unknown row in the requested report cannot certify uniqueness.
            uncertain |= meta["file_name"] == scope[1]
            continue
        if row[1] != meta["file_name"]:
            uncertain |= scope[1] in (row[1], meta["file_name"])
            continue
        if row[:2] != scope[:2]:
            continue
        # A known mismatch in either field rules out this row.
        if any(known(have) and have != want for have, want in zip(row[2:4], scope[2:4])):
            continue
        if not all(map(known, row[2:])):
            uncertain = True
            continue
        possible.append(meta["key"])
    return possible[0] if not uncertain and len(possible) == 1 else None


def injected(pool):
    return [NS(score=1-i/10, node=NS(metadata={
        "file_name": docs[key], "key": key, "section_type": "primary",
    })) for i, key in enumerate(pool[:K])]


def record(counts, want, pool, actual):
    if want is not None and want in pool:
        counts["answerable"] += 1
        counts["correct"] += actual == want
        counts["false_refusal"] += actual is None
        counts["wrong_answerable"] += actual not in (None, want)
    else:
        counts["no_exact"] += 1
        counts["false_output"] += actual is not None


def main():
    counts = {arm: Counter() for arm in ("untreated_top1", "report_top1", "exact_guard")}
    assert len(SCOPES) == len(cases)
    for (label, want, report, pool, _, _, resolved), scope in zip(cases, SCOPES):
        assert len(pool) <= K
        hits = injected(pool)
        trial, version = V[report] if resolved else (None, None)
        outputs = [scoped_select(hits, 1, enabled=enabled, trial=trial,
                                 version=version, bindings=bindings)[0].node.metadata["key"]
                   for enabled in (False, True)]
        outputs.append(exact(scope, hits, CATALOG))
        for arm, actual in zip(counts, outputs):
            record(counts[arm], want, pool, actual)
        print(f"{label} | intended={want} | untreated / report / exact={outputs}")
    summary = ("answerable", "correct", "false_refusal", "wrong_answerable", "no_exact", "false_output")
    print(summary)
    metrics = {arm: tuple(c[m] for m in summary) for arm, c in counts.items()}
    for arm, result in metrics.items():
        print(f"{arm}: {result}")
    assert list(metrics.values()) == [(5, 0, 0, 5, 3, 3), (5, 2, 0, 3, 3, 3), (5, 5, 0, 0, 3, 0)]

    scope = SCOPES[2]
    # Seven adverse checks added separately from the eight frozen pools.
    for index in (2, 3, 4):
        row = list(CATALOG[B])
        row[index] = "unknown"
        assert exact(scope, injected([B]), {B: tuple(row)}) is None
    assert exact(scope, injected([B, B]), CATALOG) is None
    assert exact(scope, injected([B, D]), {B: CATALOG[B], D: (*scope, "Table 99")}) is None
    assert exact(scope, injected([B, D]), {B: CATALOG[B]}) is None
    assert exact(scope, [NS(node=NS(metadata={"key": B, "file_name": J}))], CATALOG) is None
    print("7 adverse checks passed. Catalogue identifiers are not validated direct links.")


if __name__ == "__main__":
    main()
