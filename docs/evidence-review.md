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
logic. The integration branch requires a scripted offline Chrome check for
mixed-language form submission and article/figure/panel labeling. It does not
open publisher pages or measure visual quality or usability.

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

## Guided bilingual discovery (experimental branch)
In **Public reference metadata**, enter `EV-302 有肝转移 OS` in Guided query, then Apply scope. For this catalog it narrows to Figure 3B; `EV-302 无肝转移 PFS` returns Figure 3C. The bare `EV-302 肝转移 OS` returns no source until you choose With or Without liver metastases under Population and apply again. The active scope states the matched vocabulary. To change it, edit the query or a select menu and apply again. Reset clears both. Literal search still exists separately; all submitted conditions are intersected.

This is a finite bilingual vocabulary, **not free-text question answering, semantic retrieval, or proof of clinical correctness**. OS includes labeled interim OS, PFS includes explicitly labeled BICR PFS, and the original row keeps the exact label. Use interim OS for that narrower scope. Unknown wording, inconsistent tokens, and unsupported negation block results and export. Use `cutoff:YYYY-MM-DD` or `数据截止:YYYY-MM-DD`; publication dates, dates without a cutoff label, and follow-up years do not become analysis cutoffs. An empty set means only that the bundled metadata does not satisfy all constraints.

Receipt v2 adds canonical guided IDs and an explicitly requested date only if listed in the active catalog, not verbatim input or unmatched dates. These are isolated functional regression cases, not a held-out evaluation or clinician test.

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

## Related bibliography when exact scope has no verified source

A valid **public guided query** with an explicit trial and a population, endpoint
or analysis cutoff may have zero exact catalog matches. If checked article
destinations are available for the same registered trial, it can list those
articles separately under **相关论文，当前条件下未核实证据**. For example, the
bundled CheckMate 274 data list two reports but do not verify PFS for the query
`CheckMate 274 PFS`; the app does not show the OS figures as PFS. For a requested
cutoff, the app distinguishes a cutoff not recorded from a catalog cutoff with a
different date. An empty view is not proof that the literature has no evidence.

The fallback keeps the exact result count at zero, deduplicates by report,
respects the other explicit scope fields, and never adds article-only entries
to comparison or receipt output. Only prechecked article URLs are used; no
figure jumps, text snippets, or retrieval requests. Unsupported, conflicting
or ambiguous inputs, literal searches, and synthetic records do not trigger it.
