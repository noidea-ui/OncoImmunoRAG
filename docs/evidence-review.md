# OncoEvidence evidence review workbench

Research-use-only, static source-discovery prototype; this is not a clinical
decision tool, a comprehensive review, a deployed service, or clinician validation.
No patient entry, uploads, extraction of outcomes, effect estimates, advice,
backend, external search, user tracking, analytics, or browser persistence.
Publisher links open only on deliberate clicks.

## Run and inspect

Open `demo/evidence-review/index.html` in a browser with JavaScript enabled.
No installation, credentials, or data download are required. Run
`node --test tests/test_evidence_review.mjs` to check the search and receipt
logic. The optional branch workflow job attempts a render-only offline DOM check with
preinstalled Chrome, without installing software. Its logs distinguish whether
initial rendering passed, failed, or was skipped. Browser interactions,
visual review, and usability have not been verified by this check.

1. In **Synthetic walkthrough**, start with two reports in the same NCT. Compare
   the primary and follow-up anchors; they represent one trial, not independent
   confirmations. A separate NCT can reuse the same display name, and a missing
   NCT remains unbound.
2. Select a population and endpoint. Expand **Report version & analysis cutoff**
   to narrow a family to one exact report label or one explicitly verified cutoff.
   Publication and follow-up labels are never read as analysis dates.
   Results precisely follow catalog fields.
   Missing metadata does not satisfy a filter and is reported as excluded;
   contradictions are not silently expanded. An empty view is not medical evidence.
3. Switch to **Public reference metadata**. It contains selected EV-302 and
   CheckMate 274 bibliographic entries and figure locations derived from
   [ESMO Open](https://www.sciencedirect.com/science/article/pii/S2059702925014139),
   [JCO](https://ascopubs.org/doi/10.1200/JCO.24.00340), and
   [Annals of Oncology](https://www.sciencedirect.com/science/article/pii/S0923753425049300).
   These scope descriptions and article pointers do not verify clinical claims.
   No exact cutoff was entered when unverified. A follow-up report is not an
   analysis cutoff or a landmark result.
4. Export the receipt to receive exact catalog filters, counts and metadata
   for matching anchors. The literal search text is not included or persisted.

## What to validate before any clinical use

[OpenEvidence](https://www.openevidence.com/), [Elicit](https://elicit.com/),
and [Trip](https://www.tripdatabase.com/) already exemplify clinical information
discovery, evidence extraction, and filtered evidence search. This prototype
makes no comparison claim. Its specific hypothesis is that making trial-family
identity, report version/analysis cutoff, population, comparator, endpoint, and
native source anchor visible together could reduce incorrect source attribution.

The bundled fixtures test logic and UI, not clinician endorsement. A next study
could compare a same-corpus baseline with the verifier and with manual
PubMed/ClinicalTrials.gov navigation on 24 frozen tasks: 8 straightforward
answerable, 8 near-miss answerable, 8 unanswerable. Split by trial family to
avoid overlap with development data. Define exact joint identity and source
location before evaluation; record incorrect attributions among emitted links
as a numerator and denominator, correct coverage among answerable tasks,
abstentions, and time to source. Have two medical contributors independently
check a small reference set against primary sources and ask the supervising
clinician to adjudicate disagreements, before making performance claims.
No live testing or external contact is part of this prototype.

## Source navigation and what the link verifies

Public cards distinguish the **destination** (the paper) from the **location to
check** (a figure and panel label). A URL opens only when the bundled report,
NCT, DOI, exact article URL, entry key, population, endpoint and location match
the curated navigation registry. A mismatch emits no link. Receipts record the
destination level; an article entry must never count as a verified figure jump.

For [EV-302](https://www.sciencedirect.com/science/article/pii/S2059702925014139),
the authors' Results and Figure 3 identify PFS/OS and the strata with/without
liver metastases. The same figure is indexed in
[PubMed](https://pubmed.ncbi.nlm.nih.gov/40795788/). The four catalog rows are
individual panel labels in **one** figure. For example, the OS location for
patients with liver metastases is Figure 3B, not 3D. A textual figure reference
in the publisher view confirmed the panel labels, but did not expose a
verified reader destination fragment. The live publisher page was not
accessible to the test browser. Thus this build deliberately emits **zero
direct figure or panel links**. Open the article and use the explicit locator.
For any future deep link, record the exact original href and target identity,
verify that it lands at the displayed figure in the reader, and distinguish a
whole-figure landing from a panel landing. No remote images or article text are
bundled. Offline tests check routing and labels, not third-party availability.
