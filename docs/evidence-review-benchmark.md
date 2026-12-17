# Scoped evidence discovery: synthetic candidate-gating test

**Status: development stress test only.** This tests the decision about whether to show a catalog location, not natural-language understanding, evidence extraction, a clinical finding, clinician preference, or comparative product performance. The source rows and labels are fictional. No test or workflow contacts a medical service.

## Reproduce

From the repository root with Node 20 or newer, run:

```sh
node --test tests/test_evidence_review.mjs
node evaluation/evidence_review_benchmark.mjs
```

The program prints every case's shared candidates and all three decisions, followed by a JSON summary with numerators and denominators. A zero denominator produces a null rate. Existing application files and the catalog are unchanged. The branch CI requires the original workbench tests and this analysis to run offline as a non-root user. It fails if the parent-to-head diff is not precisely the four approved benchmark paths or if the pre-implementation fixture has changed.

## What was locked

Commit `a483f7f7639584094422e297f8dfbed8e6f101d5` fixed 12 developer-authored cases (six answerable, six unanswerable), field selections, reference location or explicit absence, candidate budget 3, output budget 1, three policy names and the hash of the source corpus commit before committing the ranking code. All five synthetic locations (four reports, two explicitly registered families and one unbound record) from the parent workbench are used. Several tasks intentionally ask about the same source, so **12 cases do not represent 12 trials, novel articles, or independent samples**. Do not treat this fixture as a blind benchmark.

Each method receives the same query string, the same explicit form field selections, the same first-stage metadata, and the same three candidates in the same order. No method is given location keys, gold labels or case categories *as input*; an opaque key is used only for deterministic tie-breaking/output. Text includes ordinary terms such as "table" and "follow-up"; gold keys and a native location are never included in the query. The shared first stage tokenizes indexed display text and metadata; independent query terms are weighted by BM25 (k1 = 1.2, b = 0.75), with the typed form values appended to the query. Scores are used only within a query.

- **Lexical:** emits the first positive-scoring candidate. This is a simple retrieval baseline, not a medical product.
- **Lexical unique top:** uses the same ranking; abstains for a tied first place or no positive score. This is not a calibrated rejection policy.
- **Exact scope:** calls the workbench filter over the same positive candidates. Then requires an explicit matching requested registry ID (when supplied), a registered family, report ID, native locator, and exactly one eligible candidate. Abstention is possible for missing, mismatched and ambiguous candidates. No search outside the common three is allowed. Uniqueness among three does not imply corpus-wide uniqueness.

**Matching structured information is not equivalent to natural-language task completion.** Both arms see the same form information, but typed constraints are curated by the case author; no free-text scope inference, human input error, population synonym resolution or downstream clinician interpretation is evaluated. This can only measure the effect of using those controls under deliberately favorable metadata conditions. It is an oracle-scope ablation with respect to a free-text product, not an end-to-end free-text evaluation. In an eventual clinical user study, have readers enter their own queries without the locked fields or gold, retain separate form-assisted and free-text arms, and account for query-entry time.

## Interpret the counters together

Candidate recall is presence of the exact location in the shared top three, among answerable tasks. Correct coverage is correct emitted location / answerable; exact attribution is correct / emitted. Wrong attribution counts every other emission, including an emission on an unanswerable case. False emission on unanswerable cases, overall abstention and both class-specific abstentions are also reported. Scope coincidence means only that all explicitly selected field values match the emitted row. A row can pass scope coincidence yet lack a verifiable registry or source location; this is reported separately. An absent anchor here means absent from **this catalog**, not an absence of clinical evidence.

Inspect individual near misses: comparator substitution (U01/U04), follow-up versus primary and their analysis cutoffs (A01/A02/A05/U03), identity versus shared name (A04/A06/U06), subgroup/endpoint substitution (A03/U02), and unbound source with superficially matching fields (U05). One passing location does not establish a correct numeric effect estimate or verify a publication's contents. No calibrated abstention threshold, held-out human labels, same-coverage comparison or clinical applicability is demonstrated.

Before making an efficacy claim, use preregistered unseen trial families, independent expert gold and an abstention-aware baseline tuned only on a separate development split. Report per-task, per-family and macro results, frozen top-k candidate recall, negative-case false emissions and correct coverage at matched operating points. Measure time to an independently confirmed source as well as rate of failure to find it. Never score generic study mentions as exact support for a population, report version or endpoint.
