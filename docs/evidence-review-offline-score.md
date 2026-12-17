# Offline, sealed attribution scoring

This scorer has no dependencies beyond Node 20+, never reads documents, and makes no network or model calls. All built-in tests use fictional IDs. The earlier synthetic BM25 experiment is retained unchanged. This branch is scoring infrastructure, not a held-out experiment or a medical efficacy result.

## Three separate roles and files

1. **Release the neutral manifest to all retrieval operators.** It contains the same candidate budget, opaque task IDs, required field names, question-packet digests, frozen source snapshot digests, and a document-wide non-answer-specific whitelist of native anchor IDs. Use one immutable snapshot per document ID. Record the approved snapshot and locator definitions before generating predictions. Question packets (including the actual prompts, form inputs and scope vocabulary) and source snapshots are separate offline inputs to retrieval, not part of this score command. They must be verified by the retrieval runner against the manifest; the scorer checks the digests' format and binds the manifest bytes, but does not open or hash unseen snapshots or question packets. A whitelist containing only expected answers would leak the key; enumerate all eligible corpus anchors or a neutral pre-specified inventory.
2. **Have an independently blinded key holder adjudicate and seal a score key.** Store it in a separate access-controlled location, not beside the manifest, not in observable CI, and not in prompts, shared worktrees or logs. Record its byte SHA-256 before scores can influence it. Keep raw annotations outside these JSON files. Use independently adjudicated complete joint tuples, or mark unresolvable items explicitly. A digest is a tamper check, not a confidentiality control or verified timestamp. The release manager and scorer must enforce who can see each file, earlier recording times, and separation from the model operator. Revised judgments get a new sealed release and an audit trail.
3. **Run each retrieval method against the same manifest, corpus and question pack.** Use comparable access, candidates and output budgets. Serialize exactly one row per task, up to (k) distinct ranked corpus documents, and an output tuple or explicit null to abstain. Lock each predictions file with the first command and record the receipt outside the mutable result store before combining predictions with the key. Run scoring in the score holder's controlled offline environment. Compare independent runs only when manifest digests match and methodology is otherwise controlled.

```sh
node evaluation/offline_score.mjs lock manifest.json predictions.json
node evaluation/offline_score.mjs score manifest.json predictions.json PREDICTIONS_SHA256 score-key.json SCORE_KEY_SHA256
```

All files are UTF-8 JSON with a maximum size of 5 MB each. Digests are lowercase SHA-256 of exact file bytes including whitespace. Use closed field lists and anonymized codes, not support snippets, patient information, clinical notes, live URLs or source text. The examples below use strings of repeated hex digits as digest placeholders; replace them with actual hashes. This tool is not an ingestion tool. Identical versions and filters across competitors and a verified query/corpus snapshot runner are external requirements.

### Neutral manifest

```json
{"schema":"oe-offline-manifest-v1","benchmark_id":"pack-01","k":3,
 "documents":[{"document_id":"doc-01","source_snapshot_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","anchors":["table-1/row-1","table-1/row-2"]}],
 "tasks":[{"id":"q01","query_packet_sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","required_scope":["population","comparator","cutoff","boundary"]}]}
```

Codes identify content, not answer correctness. Anchor codes are unique within each document. Document IDs can represent separately frozen reports or versions, but that policy must be common to all arms and documented. With multiple document snapshots per report, explicitly label every acceptable snapshot/position as a separate target where justified.

### Predictions

```json
{"schema":"oe-offline-predictions-v1","manifest_sha256":"cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc","run_id":"method-a",
 "rows":[{"id":"q01","document_candidates":["doc-01"],
          "output":{"document_id":"doc-01","trial_id":"trial-01","report_id":"report-02","anchor":"table-1/row-1",
                    "scope":{"population":"overall","comparator":"arm-B","cutoff":"2025-02-01","boundary":"one-sided-upper"}}}]}
```

A prediction's tuple must point into its own candidate list. A known document with a missing or unapproved anchor remains an emission and can be counted as wrong; the scorer will not silently erase it. A missing scope key means omitted, a JSON null means explicitly unknown. Document, trial, report and anchor use opaque string codes (trial/report/anchor can be null on incomplete output). A field such as boundary must use a separately controlled vocabulary; one-sided-upper, one-sided-lower and two-sided are distinct, never substituted, and no unspecified tail is inferred. This evaluator compares declared facts; it does not numerically interpret a confidence interval or convert cutoff dates.

### Sealed score key

```json
{"schema":"oe-offline-key-v1","manifest_sha256":"cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
 "rows":[{"id":"q01","judgement":"answerable",
          "targets":[{"document_id":"doc-01","trial_id":"trial-01","report_id":"report-02","anchor":"table-1/row-1",
                      "scope":{"population":"overall","comparator":"arm-B","cutoff":"2025-02-01","boundary":"one-sided-upper"}}]}]}
```

**Answerable** requires at least one complete target with an allowed anchor and known required fields. **Unanswerable** requires an adjudicated absence within this frozen corpus and no targets (not a claim that no clinical evidence exists). **Unresolved** means the scorer does not know the truth; it may contain partial known targets for audit, or none. Known-vs-unknown in either direction, explicit null, omission, and known conflict differ. An unresolved label never improves precision when a method emits or penalizes it as known incorrect; its separate emission count makes this visible.

## Read the result

- **Document candidate recall@k**: at least one exact acceptable document is in the locked candidates, divided by answerable tasks. It does not require the report, trial, anchor or scope to be output.
- **Output tiers**: exact document; the same document plus trial and report; then the same report plus allowed anchor; then joint identity, exact anchor and all required known scope values on a **single** accepted tuple. A location from one gold item and scope from another is not correct. These denominators are answerable tasks, including abstentions.
- **Exact precision** uses adjudicated emissions only, reports (0/0) as `null`, and includes any emission on a known unanswerable item as wrong. Report with correct coverage and false emissions among known unanswerable tasks to prevent gaming by abstention. Report the unresolved count and unresolved emissions separately.
- **Per-field audit counts** are comparisons against each candidate gold target, not task-level precision. They distinguish known agreement, contradiction, gold/prediction unknown, omitted prediction and simultaneous unknowns. One task with multiple target tuples can contribute several comparisons. No source text or field values are printed.

Do not enter patient data, upload licensed full text, or publish a private key with this repository. A real benchmark still needs an independently curated legal source corpus with neutral manifest digests and complete locators, finalized query pack, separate scope vocabularies, genuinely unused trial families, independent adjudication of known positives, negatives and uncertainty, comparable locked outputs, and the two independently recorded digests. The branch does not generate any of those real inputs.
