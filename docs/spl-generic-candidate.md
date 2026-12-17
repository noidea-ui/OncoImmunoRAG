# Source-neutral SPL structure candidate

**Freeze before reveal.** This branch adds a Python standard-library candidate
and synthetic CI only. No target archive, real trial data, gold labels, or
network fetch is used in this stage. The specific pilot, main and applications
remain unchanged. The future benchmark must evaluate this immutable revision,
not a copy edited after seeing targets.

## Contract

In the repository root, import `scripts.probe_spl_generic`. Call
`probe(raw_zip, expected_set, expected_version, pins=None)`. The caller obtains
ZIP bytes separately and is responsible for sandboxing, provenance and mandatory
pins when benchmarking. This module has no URL, secrets, network interface or
publication path. It checks direct namespaced document metadata and optionally
pins the ZIP and XML SHA-256, document UUID and effective date. It reuses the
bounded in-memory XML and ZIP primitives from the earlier pilot, which reject
path traversal, duplicate members, oversize XML, malformed CRC, and DTDs.
Unused image members are never decompressed or emitted.

The result contains the six identity fields and zero or more records with exact
source geometry:

- `table` and `section` are global document-order 1-based ordinals. `text`
  is the direct section-local text-block ordinal. `table_child` is the table's
  immediate child ordinal of that block. A direct caption or an immediate
  preceding “Table <number>” paragraph supplies an exact caption SHA-256
  (SHA-256 of UTF-8 normalized visible text, case retained).
- `endpoint_row` and `row` are 1-based in the body only; `cell` is the
  physical cell index, `column` the logical starting column; `colspan` is
  exactly the validated span. Lower and upper CI values are independent
  decimal strings, with `bounds` physical/logical positions if they come
  from separate, explicitly labelled columns. `ci_level` is non-null only
  if explicit in the same metric label. There is no default confidence level.
- The parser recognizes a small exact endpoint vocabulary and at most an
  eight-row compatible endpoint band. An unrelated heading invalidates the
  band. It abstains on irregular widths, rowspans, ambiguous headers and
  unsupported/nested tables rather than trying to repair them.
- `header_evidence` hashes only text in the overlapping header cell(s);
  labels are whitespace-normalized, lowercased with Unicode casefold and
  common dash variants normalized before SHA-256 over UTF-8. Two arm
  columns do not prove ordered comparison. `contrast_order` reports
  left/right header label digests only for an explicit matching-span
  “A vs B” label. It does **not** prove the direction of the HR estimator.
- `registry` requires one explicit NCT identifier in the same caption;
  `population` and `hr_direction` are null, not inferred. No raw text is
  returned. Output is structural evidence, not clinical advice.

Use `match_gold(result, identity, expected_record)` only with independently
established data. It accepts exactly one matching record in exactly the
expected document/version/digests. Same HR printed in another document, row,
table, endpoint, header or CI is rejected. The result is
`match_structure_only` or `match_explicit_contrast`, not a blanket assertion
about all clinical fields. A failure to parse is an abstention in a benchmark,
not success on a known-answer case. Keep case-level failures and coverage.

## Checks and rollback

GitHub Actions runs only the exact five-file scope check and synthetic tests.
No application/lint/full-suite/medical validation or benchmark was performed
in Stage A. Keep the new branch unmerged; the original branch is unchanged.

## Open-development repair after blind scoring

The original blind parser and its scores remain at the earlier SHA. This branch
does **not** resolve the original blind miss rate: the two exact same archives
have now been seen and are used for open-development replay only; their ZIP/XML
hashes and document UUIDs must match the original run 50036246723. The scoped
change permits only the observed two-layer 3-column header geometry and an
explicit CI-qualified median row that preserves an already recognised,
compatible endpoint. Group headers are geometry only; inspect leaf hashes
without inventing comparator direction or population. A median row never opens
a new band and never resets its age. No trial IDs or new endpoint aliases are
added. A fresh disjoint holdout is required before making a generalization claim.

### Ownerless median disambiguation, still open development

The second repair only distinguishes a fully consumed ownerless measurement
suffix (for example, a preposition followed by an allowed unit and explicit
CI) from an explicit recognized endpoint name. It preserves an existing band
without opening or extending it. Before replay, the isolated prerequisite checks
the previously committed parser on byte-identical archives, confirms prior
prediction digest and checks the reported row grammar and geometry. It logs only
booleans and refuses replay if the hypothesis fails. This is not a new holdout.

### Exact PFS assessor qualifier, open development only

The isolated prerequisite checks the preceding commit and replay digest and
reconstructs the row band on two identical pinned sources. The only added
endpoint phrase is exactly “progression-free survival per bicr” after the
existing dash and whitespace normalization, in a valid three-column heading.
An accepted HR record preserves `assessor="BICR"` as a separate axis,
otherwise null; the gold comparator distinguishes these schemas and concepts.
No assessor, trial, population or direction is inferred. No unsupported rows,
longer labels, or other assessor phrases are accepted. Only a valid exact
band survives, subject to the same reset rules and eight-row limit.

### Immediate PFS event-summary row, open development only

An exactly labelled disease-progression-or-death percentage row with two
separately occupied arm positions and valid integer counts/percentages may
preserve a BICR PFS band only immediately after its authenticated heading.
This non-emitting row cannot refresh or start an endpoint, attach a different
assessor, or make a clinical classification. Both old replay identities and
canonical predictions are pinned. The prerequisite checks the exact original
reset and the one remaining expected added record before printing any repaired
predictions. Even all four open-development records would not change the
initial blind result or establish newly validated provenance.
