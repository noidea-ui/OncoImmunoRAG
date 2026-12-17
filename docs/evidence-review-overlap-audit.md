# Offline trial-family overlap audit

Checks whether a proposed evaluation family is already represented in **declared** development, retrieval-index, or QA metadata. It takes two versioned JSON manifests, reads no clinical documents, calls no services, and prints no raw identifiers. The bundled tests contain exclusively fictional identifiers. This is a conservative leakage screen, not proof of blind evaluation, clean retrieval provenance, or that a model has never seen a study during training.

```sh
node evaluation/family_overlap_audit.mjs candidate-families.json development-index-qa-inventory.json
```

## Input contract

Save separate UTF-8 JSON files (max 2 MB each). Keep a private inventory of opaque code-to-source mappings. Do not copy real holdout IDs into shared code, CI or logs. Record each opaque release ID and the original files' SHA-256 independently before screening. The tool hashes exact manifest bytes in its output; it does not open or verify the source release snapshots declared by the inventory.

**Candidate manifest** (all examples fictional):

```json
{"schema":"oe-overlap-candidates-v1","release_id":"candidate-pack-1",
 "families":[{"family_id":"family-a","identity":"complete",
   "identifiers":[{"kind":"nct","value":"NCT00000001"},
                  {"kind":"alias","namespace":"fictional-sponsor","value":"Example-A"}]}]}
```

Identity states are `complete`, `incomplete` or `unknown`; absent or unbound strong identifiers prevent a clean decision. Add every independently verified identifier owned by the same family. Include one explicit NCT when known and distinct report DOI/PMID aliases that can safely be attributed to that same trial.

**Independent exposure inventory**:

```json
{"schema":"oe-overlap-inventory-v1","release_id":"inventory-1",
 "compartments":[
   {"name":"development","coverage":"complete","snapshot_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "records":[{"record_id":"record-a","provenance":"used","identifiers":[{"kind":"nct","value":"NCT00000001"}]}]},
   {"name":"index","coverage":"unknown","snapshot_sha256":null,"records":[]},
   {"name":"qa","coverage":"incomplete","snapshot_sha256":null,"records":[]}]}
```

Separate every source assertion into its own record. One row means all of its identifiers are verified as belonging to **one** trial family. Do not attach a pooled review's DOI/PMID to several distinct families. For such documents, list independently verified family registrations/aliases as separate mention rows and determine the provenance for each. If a mention's family cannot be assigned, enter an empty identifier set and retain an unresolved inventory. In this audit, `used` means a development or QA artifact consumed, and `indexed` means this family appears in the supplied index inventory; these are overlap flags of different mechanisms, not proof that retrieval exposed the exact answer during model training. `cited-only` means the audited artifact merely mentioned it, without known usage/indexing; `unknown` does not mean safe.

For each of development, index and QA, declare `complete`, `incomplete` or `unknown`. A missing compartment is explicitly incomplete. A declaration of complete needs a lowercase SHA-256 of the audited source snapshot, using actual bytes (the example uses a placeholder). A complete empty compartment means an independently checked empty scope, not “no metadata could be located.” Empty and weak-only identity records conservatively prevent a clean-negative decision even when a compartment was declared complete. Limit the inventory to the independently reviewed metadata scope; 2,500 records per compartment and 128 identifiers per record are supported.

## What counts as a link

- `nct`, `doi`, `pmid` are typed, never cross-compared by text; recognized DOI resolver or DOI prefixes are removed and simple case/whitespace normalized. DOI percent encoding is not decoded. Typed clinical registration identifiers here are NCT only.
- `alias` and `study_code` additionally require the **same opaque namespace**, e.g. a verified sponsor or register source. Only NFC, case and ordinary spaces are normalized; punctuation is preserved, matching is exact, and no synonyms, fuzzy strings or guessed alias links are generated. Contested or guessed aliases should be withheld.
- Direct overlap shares an accepted typed token. Connected overlap follows exact links through other same-family assertions. If a connected component contains multiple distinct NCTs, alias/study-code bridges are not trusted as proof. If the strong-only component still contains multiple NCTs, only a direct match to the same explicit NCT can remain known. Other connections are kept as ambiguous, not erased. Identity assertions using >1 NCT on a single row are invalid.

## What to report

- `known_overlap`: accepted direct or connected identity in records declared used or indexed. Exclude from the clean holdout; a positive remains positive even if other compartments are incomplete. Keep index-only, development and QA evidence separate when interpreting.
- `cited_only`: accepted citation links only, with no incompleteness, unresolved conflict, or matched unknown provenance. Review whether the intended split allows this; do not silently relabel as never seen.
- `cannot_rule_out`: incomplete or missing inventory, unbound candidate identifiers, conflicting NCT component or identity matched with unknown provenance. Partial cited matches remain visible in this status.
- `no_known_overlap`: no matches or identified blockers **given the deposited manifests and exact rules**. This does not certify external corpus coverage, unrecorded prompt/code exposure, indexing behavior, or model training nonexposure. For confidential screening, give only eligible opaque family codes to the system developer; do not send them identifiers, candidate source metadata or adjudication notes.

CLI output includes only opaque family/record labels, compartment, provenance, match kind, identifier types, declared-coverage summaries and manifest file hashes. Match totals cover all linked records; at most 25 representative paths per category and family are included. Keep even this output within the trial-design team if opaque codes are linkable to blinded material. Nothing here makes an automated decision to publish, change a holdout, or contact a service.
