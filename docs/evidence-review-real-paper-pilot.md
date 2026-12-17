# 原文查证先导任务与计分约定

用途：让医学方向参与者用公开试验报告完成“找对原文位置并解释归属”的任务。不是诊疗、推荐用药、临床效益研究，或竞品优劣结论。以下试验已被项目看过，**仅作开发及流程排错**。版本标签不能当作分析截止日，时间点生存率和全随访 HR 不能互换。按试验而非报告去重，参见 [Cochrane Handbook 第 5 章](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-05)。

## 四道开发题（给参与者时不带答案）

1. JAVELIN Bladder 100：找出 2021-06-04 截止的更新分析中，全体随机受试者的 OS 对比在哪里。不要链接首报、亚组森林图或 PFS。
2. 还是这项试验：把首报和更新分析分开定位。它们是两个独立试验吗？给出可复核的来源。
3. KEYNOTE-045 两年以上随访：在同一文章中分别定位总人群 OS 和 PFS。记录哪个面板对应哪个终点，并确认文章里的分析截止日。
4. KEYNOTE-052：找该试验中对比化疗的随机组间 OS 结果。如果目录中没有合格来源，指出具体哪项条件不满足，不要拿同药的 KEYNOTE-045 替代。

## 开发核对卡（非独立评分）

- **1：** [JCO 更新报告](https://ascopubs.org/doi/10.1200/JCO.22.01792)，NCT02603432，Results / Efficacy，Fig 1A。图 1B 是 OS 亚组；1C 是总体 PFS。截止日的依据在 Results / Patients，不要把文章发布日期当作它。比较是 avelumab + BSC 对 BSC，不是单组结果。
- **2：** [NEJM 首报](https://www.nejm.org/doi/full/10.1056/NEJMoa2002788)，DOI 10.1056/NEJMoa2002788，Abstract / Results 可定位首报总体 OS；[JCO 更新报告](https://ascopubs.org/doi/10.1200/JCO.22.01792) Methods / End Points 指明首报截止 2019-10-21，并引用首报；其 Results / Patients 指明更新截止 2021-06-04。两份报告归属同一个试验。不要把上述文章入口当作直接图锚点。
- **3：** [Annals of Oncology 随访报告（PMC 原文）](https://pmc.ncbi.nlm.nih.gov/articles/PMC6594457/)，DOI 10.1093/annonc/mdz127，NCT02256436，Figure 1A 是 OS，Figure 1B 是 PFS；Methods / Statistical analysis 明示 2017-10-26。仅定位 Figure 1 不足以区分两题。
- **4：** [KEYNOTE-052 首报（PubMed）](https://pubmed.ncbi.nlm.nih.gov/28967485/) 及[随访报告（PubMed）](https://pubmed.ncbi.nlm.nih.gov/32552471/)明示单臂设计，NCT02335424，不能给出题目要求的随机化疗组间比较；NCT02256436 是另一项试验。可以把 KEYNOTE-052 的单臂设计作为解释依据，但不能作为该组间结果。

## 两道高相似度对照（仍只算开发）

5. 把首报 PD-L1 阳性人群的 OS 问句只改成 PFS。两问的 HR 都是 0.56，但 OS 的 95% CI 是 0.40–0.79，PFS 是 0.43–0.73。见 [NEJM 首报 Abstract / Results](https://www.nejm.org/doi/full/10.1056/NEJMoa2002788)。只对数字或 DOI 都无法判这两问为正确。
6. 把 2019-10-21 截止、探索性 ≥1% TC/IC 定义的 PFS 问句，只把评估者从 BICR 改为研究者。见 [亚组报告 Fig 2](https://link.springer.com/article/10.1007/s12094-023-03358-4#Fig2)，分别是面板 b 与 d。2019-11-21 是数据快照，不是数据截止；这种 ≥1% 人群定义也不是首报的定义。评估方法是本题必须匹配的字段。

## 下一阶段如何区分“好查”与“真的查对”

- **机器评测。** 先锁定同一语料、每题相同的候选数、检索器及查询预算，分别跑词法、纯向量、混合、在同一个候选池上加归属核验。固定候选池的消融和前置检索约束实验分别计分。若某版本用人工给出的结构化查询或金标元数据，其他方法也给相同输入；把它列为 oracle 对照，不当成自然语言端到端成绩。
- **先拆开三个指标。** 候选中存在正确原文位置的比例，能正确给出完整归属的比例，发出来源中错归的比例。报告正确覆盖率、错误拒答和不可答任务的误报；零输出时错归率不可计算。不可答按固定语料限定，不能写成“全世界没有证据”。报告每题分母、按试验聚类；样本不够只报告描述性结果。
- **实际操作评测。** 以同一批已授权公开来源做等权限对照，比较原型与手动检索；交叉分配同难度但不同试验的任务，平衡先后顺序，避免第二次靠记忆。任务从看到题目到打开并选择正确原文位置计时，设同样时限；同时报告超时、错误、成功率和成功用时，不能把失败从速度比较里藏掉。确认链接是否真正定位面板，而不只是打开文章。仅收任务编号、用时、命中的位置和错误类型，不收患者信息、个人病例或敏感搜索原文。
- **归属金标字段。** 每题预先定义必须一致的 NCT、DOI/报告版本、显式截止或随访条件、比较组、人群、终点、面板或表格坐标。一个终点可有多个合格原文位置，允许清单必须先冻结；未核实的字段记 unknown，不能默认等于总体。由两人独立核，冲突由第三方裁决。保留工作集与从未看过的试验家族隔离；同一 NCT（含别名、随访、亚组、注册及期刊版本）只能出现在一侧。
- **竞品参照只做可检验假设。** [OpenEvidence](https://www.openevidence.foundation/announcements/openevidence-integrates-asco-guidelines-figures-and-flowcharts-into-specialty-oncology-model)已公开提供肿瘤指南原文链接，[Elicit](https://support.elicit.com/en/articles/14759154-systematic-reviews-in-elicit)已提供带出处的提取流程，[TrialMind](https://www.nature.com/articles/s41746-025-01840-7)已做临床证据综合。[MetaEvidence](https://evidence.metaso.cn/)公开展示中文全文/语义检索、PICO、终点及原文链接，[也描述了去重和停止合并规则](https://evidence.metaso.cn/meta-method)；这里只核了公开功能，未实际提交题目测输出。乳腺癌 [Living-OEP 先导研究](https://pubmed.ncbi.nlm.nih.gov/42729682/)报告了字段间差异明显的抽取表现，尚未验证医生工作流程的影响，不能将其分数直接与尿路上皮癌任务排名。验收问题是本产品能否在先定义的任务上更快找到并正确归属，并非它们“没有引用”。未经等条件实测，不写排名或超越。
- **发布边界。** 当前只保留公开文献元数据和链接，不拷贝正文、PDF 或图表；若将来索引或展示全文，逐篇记录许可、版本与使用限制。未获授权不招募、不联络，不做临床验证。
