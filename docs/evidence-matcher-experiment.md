# HR 证据归属：独立纠正实验

**这是合成数据上的结构化匹配实验，不是接入应用的修复或临床核验。**
本分支从已复现错误的 pilot 提交开始，只新增 [匹配器](../src/grading/evidence_matcher.py)、
[测试](../tests/test_agent_evidence_matcher.py)、本说明、[任务单](tasks/T-evidence-matcher.json)
和 [GitHub 验证工作流](../.github/workflows/agent-evidence-matcher.yml)。
没有改动检索、PDF 解析、评分、生产配置或既有测试。当前应用不提供足够可信的结构化元数据，
因此故意没有调用此模块。

## 信任边界与契约

| 参数 | 谁决定 | 要求 |
| --- | --- | --- |
| `expected` | 受信任的调用方 | `EvidenceScope`；必须有试验 ID、文档 ID、报告版本、亚组 ID、结局 ID、时间点 ID、比较 ID，指标仅 `HR` |
| `curated_rows` | 受信任、独立整理的来源 | 不可变的 `EvidenceRow` 元组；每行含完整 scope、精确锚点和正的有限 `Decimal` 数值 |
| `proposed_anchor`、`proposed_value` | 不受信任的提案 | 提案只能给出锚点和 `Decimal` 数值；不能决定目标、补证据或选择用哪一行 |

各 ID 不区分来源格式的业务含义，由可信方预先分配；字符只允许 ASCII 字母、数字以及
`.`、`_`、`:`、`-`，首字符须为字母或数字，1–128 字符。比较**区分大小写**，
不做去空格、别名、模糊匹配或归一化。锚点必须是
`document_id/report_version/atomic_locator`，末段指向精确到一条数据的单元格或摘录，
不是只有页码的泛指。目录中一个完整锚点只可出现一次；不同报告即使使用相同局部位置，
也不是同一个锚点。锚点的真实性与粒度仍需独立核查，不能靠格式断定。

模块先验证可信范围与目录，按完整 scope 筛出唯一行；无行、重复或锚点冲突都暂扣，
不会参考提案挑一条。最后精确比较完整锚点和正的有限 Decimal：
`0.6` 与 `0.60` 数值相同，不存在舍入或容差。NaN、无穷、零、负值、字符串及浮点都不接受。
返回 `matched / exact_match` 或 `withheld` 加稳定原因；`matched` 仅指与这份整理数据相等。

## 合成对照的验收

沿用旧试验的三个固定情形，对同一目标和陈述只替换 HR：

| 提案 | 原有文件级检查 | 此实验预期 |
| --- | --- | --- |
| 目标论文、正确亚组 0.60 | 不拦截 | 精确匹配 |
| 同论文、错误亚组 0.80 | 不拦截 | 暂扣 |
| 其他论文、0.95 | 暂扣 | 暂扣 |

另测同值但归属错误、同一局部位置来自不同报告、范围缺失和重复、无效锚点和数值。
GitHub runner 在仓库根执行以下命令：

```bash
python scripts/agent_check.py docs/tasks/T-evidence-matcher.json \
  --base 4473746d5fd3d7cb08da8f57bca3da99ff0206da \
  --order-blob 277fc022e9bb5e690f2d12ec098b48f33764c6eb
PYTHONPATH=src:tests python -m unittest -v \
  test_agent_check test_agent_evidence test_agent_subgroup_pilot test_agent_evidence_matcher
```

分支工作流仅监听本实验分支 push；它还拒绝空测试、跳过和预期失败。
对照逐例输出 JSON，`not_blocked` 不代表证据已验证。完整应用、真实文献、其他效应量、
诊疗效益均不在结果范围内。下一步须先独立确认可信原文锚点及试验/报告版本/亚组等字段如何获取，
再考虑冻结标注、扩大盲测，或在另行授权且有试验对照的前提下接入应用。
