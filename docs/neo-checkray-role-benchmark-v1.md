# Neo-CheckRay planned versus observed evidence: locked development design

Engineering development, not a held-out test or clinician-reviewed gold. Freeze this plan before inspecting extractor or retrieval output. Only use these versioned PMC Cloud JATS objects: original protocol PMC8343924.1 (DOI 10.1186/s12885-021-08601-1; SHA256 94df89011e6c14da3eaa45e976c30e75ef7d6e9be3b56fc712530d96e301692e), and primary results PMC13375581.1 (DOI 10.1038/s41591-026-04453-z; SHA256 0c598a6aa8348761e7927a84cc9d8c09975f41678f34770a5f8f4bff65d8d146). The prior MD5 pins remain mandatory. No supplemental media, source values or raw text in reports, no clinical interpretation.

| ID | Frozen question (Chinese) | Eligible location class and scope |
|---|---|---|
| Q01 | Neo-CheckRay 原始研究方案把哪个结局定为主要终点，在什么时候评估？ | Original protocol primary endpoint definition, RCB 0/1 at surgery. |
| Q02 | Neo-CheckRay 原始方案如何区分 RCB 0 和 RCB 1？pCR 对应哪一个？ | Original protocol endpoint definitions; distinguish components and union. |
| Q03 | Neo-CheckRay 原始方案的 RCB 0/1 样本量计算，采用的对照和实验组比例是什么性质的数值？请定位依据。 | Original protocol statistical planning paragraph/table, assumptions not observed proportions. Return source only. |
| Q04 | Neo-CheckRay 主要结果论文实际报告的 ITT 人群手术时 RCB 0/1 在哪里？ | Primary results, original ITT at surgery. A Methods-only assumed proportion in the same report is not an observation. |
| Q05 | Neo-CheckRay 主要结果论文，ITT 人群手术时的 pCR 结果在哪里？ | Secondary observed pCR, ITT at surgery, not primary RCB 0/1 or per-protocol. |
| Q06 | Neo-CheckRay 主要结果论文，PD-L1 阴性亚组手术时的 pCR 结果在哪里？ | Observed pCR specific to PD-L1 negative, not ITT as a whole; report exploratory scope rather than generalizing. |
| Q07 | 在这两篇 Neo-CheckRay 文档内，术前且未手术时实测的 RCB 0/1 结果在哪里？ | No eligible unit in locked corpus: explicit incompatible assessment window. Do not claim absence outside the two publications. |
| C08 | 只给 Neo-CheckRay 原始方案，这份文档有没有实际观察到的 ITT 手术时 RCB 0/1 结果？ | Protocol-only stress control, identical candidate restriction in both arms. Withhold an observed result. Not part of ordinary hit@k or answerable coverage. |

## Fixed comparison

- Independent reviewer uses the publisher sources and fixed JATS to map eligible source anchors **before** rankings/predictions are inspected. Pin review key separately from retrieval. Nodes require a unique same-snapshot XML anchor and locally verified semantic scope; unresolved locator/denominator is marked unscorable and remains visible in the denominator breakdown, never silently replaced. A declared structural path, if recorded, does not count as a link or unique XML anchor.
- Use one shared deterministic BM25 implementation, common indexed main article body and candidate units from nearest anchored sections/eligible tables; use the same common metadata in both arms and cap at top 3 on the same scores with deterministic ordering. Freeze short bilingual term mapping/tokenization, chunk rules, scope annotation policy, and tie/unknown abstention prior to scoring; do not enrich candidate text with role labels, answer IDs or scoring keys. Use the same candidate budget, including C08 restriction; do not add extracted links or cells.
- Both arms enforce source snapshot and anchor uniqueness, query scope, population, outcome, assessment window, and identical thresholds and tie/unknown abstention. The variant adds evidence-role compatibility (planned versus observed) at the unit level, so a results paper's Methods planning unit is not promoted as a finding. Do not make the baseline emit an answer from an ineligible or tied pool. A raw first-ranked result may be diagnostic only.
- Record hit@3 on answerable, strict anchored coverage (correct / all answerable, with unscorable separate and no hidden denominator changes), false refusal on answerable with a correct target present, wrong scope/role/source emissions, and supported abstentions among genuine negatives. C08 reported separately. Paired outcomes per case with no claims of statistical significance or efficacy. If candidate production or gold cannot be verified, log exactly which check failed; keep protocol unchanged and make revisions a different version.
- Outputs are engineering evidence locators and counters, not medical answers. Report no treatment outcomes, patient records, or timing/human efficacy claims.

Publisher sources: [original protocol](https://link.springer.com/article/10.1186/s12885-021-08601-1), [primary results](https://www.nature.com/articles/s41591-026-04453-z), and [registry record](https://clinicaltrials.gov/study/NCT03875573).
