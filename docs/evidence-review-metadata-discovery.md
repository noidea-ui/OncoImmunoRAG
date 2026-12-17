# Public report-discovery development replay

**Scope: bibliography only.** This frozen replay asks which journal article a searcher means. It scores exact PubMed report identity, not figure location, evidence support, intervention/comparator applicability, publication validity, or clinical usefulness. It never uses an abstract, study result, full text, external model, or live API at runtime. It is not a held-out test.

## Data and freeze

The fixture `evaluation/bibliographic_discovery_lock.json` was frozen at commit `19fd108a38b250e62e09e41bce9faa74d915e0bb` before the policy code. It contains 6 unique article records across 3 trial families from project-known development material or an explicit near-name comparator, and 18 hand-authored lookup tasks: 10 exactly identified, 5 absent/conflicting, 2 underspecified family-only, and 1 analysis-cutoff question outside the metadata scope. English and Chinese exercises are interrelated through the same families and target papers, not independent samples. No material from the project's held-out set is used.

The only source rows are public PubMed records: [EV-302 original](https://pubmed.ncbi.nlm.nih.gov/38446675/), [EV-302 subgroup publication](https://pubmed.ncbi.nlm.nih.gov/40795788/), [CheckMate 274 original](https://pubmed.ncbi.nlm.nih.gov/34077643/), [CheckMate 274 expanded efficacy](https://pubmed.ncbi.nlm.nih.gov/39393026/), [CheckMate 274 five-year/ctDNA publication](https://pubmed.ncbi.nlm.nih.gov/41110694/), and the unrelated, similarly named [CheckMate 275 publication](https://pubmed.ncbi.nlm.nih.gov/28131785/). A row contains only PMID, DOI, NCT, verbatim bibliographic title, issue year, and the PubMed link. DOI and PMID uniqueness are enforced separately; articles with one NCT are never deduplicated to one row. The year is the journal **issue year**, not an online-first date, cutoff, timepoint, or date of data capture. In particular, the expanded efficacy article is an online-first 2024/issue 2025 record, and the ctDNA article is online-first 2025/issue 2026.

## Equal-input experiment

Both variants receive the same literal query and indexed report metadata, and the same query preprocessing. Exact family alias strings derived from titles are linked to other reports with the same explicit NCT in the shared index. Both use common conservative punctuation/case tokenization and support a small number of deterministic bilingual title cues (e.g. 亚组 and subgroup). These are lexical aids, not full Chinese translation and not access to gold IDs. Analyzer contributions are **not** themselves compared; the experiment compares selection rules given the same front end.

All policies use the **same three candidates** from the original project's BM25 ranker and the same one-report emission cap. A policy cannot add a candidate or see the score key. The fixture labels are available only to the scorer, not passed to ranking or selection. The stage metrics are:

- **Lexical**: emit the top positive-scoring report. This deliberately nonselective lexical point is not a competitor stand-in.
- **Lexical margin**: same ranking, abstain when the first two positive scores differ by at most 20% of the top score. Fixed beforehand, not tuned to these 18 cases. The logged descriptive threshold sweep is not validation and can be compared only at equal or nearest emission counts with that qualification.
- **Metadata gating**: use the same positive candidates; require a unique candidate consistent with every recognized explicit DOI, PMID, NCT, family alias, issue year, exact title, and selected title terms. Neither a family name alone nor unsupported analysis dates establish a single report. If the necessary constraint is outside this small recognizer, a correct report can deliberately be withheld. No policy sees prefilled query fields. This is not a validated general free-text parser, and uniqueness applies only within the candidates. Unknown synonyms, negation, competing constraints, and questions about data versions remain open failure modes.

Report shared top-three candidate recall, exact discovery coverage among the 10 answerable requests, precision among emitted reports, wrong emissions on the 5 absent tasks, premature selection for the 2 underspecified and the 1 unsupported task, and abstention. “Absent” applies only to this corpus and joint constraints. No clinical outcomes or evidence anchors are defined or scored. A bibliographic answer with the right PMID still does not establish support for a claim. A feature or policy that fares well here must be validated on unseen independently labeled families before a broader claim. A real user study would separately measure time to a confirmed report and allow a multi-result discovery flow for underspecified questions.

## Reproduce

```sh
node --test tests/test_bibliographic_discovery.mjs
node evaluation/bibliographic_discovery.mjs
```

The `CASE` and `SUMMARY` lines record shared candidates, policy outcomes, denominators, and the fixture byte digest. The branch CI requires the four requested file changes only, checks that the pre-implementation fixture was not edited, and runs Node with no network as a non-root user. This does not claim human adoption, product superiority or independent generalization.
