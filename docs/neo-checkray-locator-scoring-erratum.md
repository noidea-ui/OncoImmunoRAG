# Neo-CheckRay locator scoring erratum (v1.1 sensitivity)

The v1 preregistration at `292612373ce35669ed1d216cb763e98d777766b2` accepts the protocol's statistical-planning paragraph **or table** for Q03. The implemented v1 evaluator accepted only the section `Sec16`, omitting an admissible source: the contemporaneous protocol's statistical sample-size Table 2, bound to JATS `Tab2` in PMC8343924.1. The [publisher's protocol](https://link.springer.com/article/10.1186/s12885-021-08601-1) explicitly cites Table 2 in Sample size; the [NLM's copy](https://pmc.ncbi.nlm.nih.gov/articles/PMC8343924/) shows that the table characterizes the relevant design assumption, rather than a measured outcome. The same [versioned anchor replay](https://github.com/noidea-ui/OncoImmunoRAG/actions/runs/50281848701/job/155089859839) identifies `Tab2` as Table 2 on SHA256 `94df89011e6c14da3eaa45e976c30e75ef7d6e9be3b56fc712530d96e301692e`.

## Fixed predictions, two scoring interpretations

The [unchanged replay receipts](https://github.com/noidea-ui/OncoImmunoRAG/actions/runs/50295977007/job/155137702162) record `Tab2` as Q03's selected source under every configuration. v1 scores the selection `wrong_anchor`. For v1.1 only, the audited acceptable Q03 set includes both `Sec16` and `Tab2` in that exact source and its planned context. No new retrieval, citations, terms, queries, candidates, thresholds, or source downloads for rescoring. Method: require each configuration's eight logged rows, confirm Q03's actual logged winner equals `Tab2` and its v1 outcome was `wrong_anchor`, then change only its Q03 scoring label for v1.1. Preserve every other row.

| Panel index | Role gate | v1 correct / scorable | v1.1 correct / scorable | Unscorable answerable |
|---|---|---:|---:|---:|
| off | off | 1 / 3 | 2 / 3 | 3 |
| off | on | 1 / 3 | 2 / 3 | 3 |
| on | off | 1 / 3 | 2 / 3 | 3 |
| on | on | 1 / 3 | 2 / 3 | 3 |

Q01 remains a false refusal; Q02 remains correct; Q04–Q06 are unscorable (no independent panel units). Q07 and protocol-only C08 still abstain and are reported separately from the answerable denominator. This is post-run correction of a location-scoring implementation, not a pristine preregistered result, clinical gold, or a gain from either model, panel index, or role gate. In a user-facing receipt, the same source, table locator, and planned context must travel together; acceptance of the locator alone does not establish that an answer explains the assumptions.
