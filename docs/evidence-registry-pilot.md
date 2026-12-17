# Registry → PubMed reference discovery pilot

This is an isolated source lane. It finds records that **ClinicalTrials.gov lists as
references**, validates the exact registry identity, and returns structured PubMed
pointers. No article, abstract, title, raw citation, patient data, outcome, population,
or comparator is copied into output. A `RESULT` reference type is a registry label,
not confirmation that a paper supports a specific claim. A missing retraction entry
only means no entry was returned in the selected fields, not that no retraction exists.

## Bounded run

The workflow only runs on `dot/evidence-registry-discovery`. Its GitHub Actions
job verifies the six add-only paths, runs the fixture tests and an offline smoke,
then runs the fixed live pilot. No API credentials, email, service changes, custom
URLs, external uploads, or deployment. The live client opens only two HTTPS requests
(one per preselected public NCT), more than one second apart. HTTPS host and paths
are hard-coded. It uses no redirects or retries, enforces a 12-second socket timeout and
512 KiB response limit, and requests only the five permitted field keys. The raw
response is held in memory, never logged or written to disk; no artifacts are uploaded.

- [ClinicalTrials.gov API overview](https://clinicaltrials.gov/data-about-studies/learn-about-api)
- [Single study endpoint and field selection](https://clinicaltrials.gov/data-api/about-api/api-migration#other-endpoints)
- [References module and documented field names](https://clinicaltrials.gov/data-api/about-api/study-data-structure#ReferencesModule)
- [NLM's separate, reverse-search `[si]` field](https://pubmed.ncbi.nlm.nih.gov/help/#secondary-source-id-si)

The exact request is `GET https://clinicaltrials.gov/api/v2/studies/{nctId}`
with `fields=NCTId,ReferencePMID,ReferenceType,RetractionPMID,LastUpdatePostDate`.
The allowlist is `NCT04223856` and `NCT02632409` only. A pointer is built from
a positively validated native reference PMID; the client does **not** request that
PubMed URL or perform an ESearch. If a later E-utilities pilot is considered, use a
separately approved project contact under the NCBI guidance.

## Reading the result

Search the Actions job log for `EVIDENCE_REGISTRY_PILOT`. The two JSON summaries
are clearly labeled `synthetic` and `live`. The live one includes retrieval UTC
time, last registry update posted, response SHA-256, list counts, and approved scalar
IDs, links, reference types and returned retraction PMID(s). The posted date is
the study-record update, not a publication or clinical analysis cutoff.

- `ok`: at least one valid PMID after exact registry-ID validation.
- `empty`: valid registry response but no structured PMID pointer in the selected fields.
- `partial`: a supported record with malformed supported rows or missing update date;
  a nonzero job status prevents treating it as a complete retrieval.
- `failed`: identity, request, format, or budget failure. This is **not** zero search results.

Two predeclared public-report PMIDs ([38446675](https://pubmed.ncbi.nlm.nih.gov/38446675/),
[34077643](https://pubmed.ncbi.nlm.nih.gov/34077643/)) are checked for presence
only. We have no separately established denominator of references recorded in
these registry entries and therefore report no candidate recall, clinical precision,
coverage of literature, or verified source-to-claim attribution. The service is
dynamic; repeat observations may differ as registry records change.

The workflow's offline commands (standard library only) are:

```bash
python3 -m unittest discover -s tests -p test_evidence_registry_discovery.py -v
python3 scripts/agent_evidence_registry_pilot.py
```

The live command is scoped to the reviewed GitHub Actions job:

```bash
python3 scripts/agent_evidence_registry_pilot.py --live
```
