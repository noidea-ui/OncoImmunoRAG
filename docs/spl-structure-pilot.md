# Archived SPL structure diagnostic

One source, one version, one target. [DailyMed archive](https://dailymed.nlm.nih.gov/dailymed/getArchivalFile.cfm?archive_id=988631)
and [NLM download contract](https://dailymed.nlm.nih.gov/dailymed/app-support-web-services.cfm).
The set/version endpoint is preferred. No live label fallback, login, patient data,
API, model, PDFs, database or production integration. No PR or auto-merge.

GitHub Actions only, on push to dot/spl-structure-pilot. The scope checker and
a second diff check require the six additions; this is not a protected merge gate.
Synthetic unittest fixtures run before any download. The online stage saves
one <=32 MiB ZIP under RUNNER_TEMP. XML validation and computation run as the
runner user with cleared environment in a different network namespace with only
loopback. No file extraction, no reading image contents, no uploaded artifacts.
The runner deletes the archive even after failure. The first run is discovery
only: a source hash, document ID and effective date are observations, not proof.

Table 33 is selected by explicit caption and section, not by the observed values.
Table 34 is required but excluded. Positions are 1-based section order / text-child
index, body row / cell ordinal, and depth-first note positions within the table.
Separate arm headers and a shared two-column HR cell are structural observations,
not treatment direction, subgroup, follow-up, causal or clinical claims.
Only direct inline IDs and uniquely resolved IDREFs within the table are tracked;
symbols and proximity do not prove footnote applicability. Unsupported layouts
should fail rather than guess. This cannot establish FDA PDF equivalence,
cross-label accuracy, independent validation or any downstream performance gain.

Rollback: leave this unmerged branch unused. No dependencies or baseline files changed.

Discovery run 50033669387 identified version 46 (effective 20261013).
Run 50033860445 reproduced both hashes, document UUID and date. It revealed
the distinction between anonymous inline notes and referenced definitions,
and endpoint-specific sample sizes in the body rather than in the arm headers.
Both discovery runs stopped, not accepted as passes. The pins now apply before
ZIP member access, before parsing and to all four header fields. Anonymous notes
are only recorded at their own cell, never promoted into IDREF targets. Repeated
references across cells are valid; duplicate targets or duplicate references in
one cell fail. These are development data, not a blinded evaluation.
