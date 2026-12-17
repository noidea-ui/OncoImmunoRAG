# 冻结版 PDF HR 候选提取器

只面向**有文本层的 PDF**。在盲测前，只用合成文本和模拟 PDF 页对象验证实现。
规则、文档和测试未使用盲测文献 ID、URL、数值或定位数据。无 OCR、无模型，
不下载或保存文献、不读取目录，不接入应用，也不做行级医疗核验。

## 运行

仅在获准 runner 中输入现成 PDF。使用仓库锁定依赖中的 `pypdf==6.14.2`；
本分支不改锁文件或依赖。两个模式仅切换 pypdf 的文本提取，之后走相同页级解析器，
其中保留布局时才尝试列对齐。

```bash
python scripts/pdf_hr_extract.py /runner/input.pdf --document-id blind-001 --mode plain
python scripts/pdf_hr_extract.py /runner/input.pdf --document-id blind-001 --mode layout
```

可选 Python 接口是 `scripts.pdf_hr_extract.extract_pdf(path, document_id, extraction_mode)`。
`extract_pages([(physical_page, text_or_none), ...], document_id, extraction_mode)`
可接独立合成测试，`None` 表示某页读取失败。
文件打不开时，CLI 只输出结构化错误类型，退出码 2；单页出错保留其他页并记在 errors 中。
不要提交 PDF、缓存、全文或完整运行中间文件。

## 输出契约

CLI stdout 每次一份 JSON；没有原文段落或整页文本。

- `schema_version`、`document_id`、`extraction_mode`。
- `candidates`：每条含 `hr`、`ci_low`、`ci_high`、`ci_level_pct`。数值为十进制字符串；
  CI 不明确或无效时为 null。有限正值且可解析并不证明语义正确。
- `page` 是从 1 起的物理页。候选附 `line_start`、`line_end`、`column`、
  `source_locator`（如 `blind-001/plain/p4:l10-11:c1`），基于对应模式的提取文本，
  不是原图坐标，不应跨模式直接比较行号。另有 `table`（近邻标题线索，如 `table:2` 或 null）。
- 可选弱标签：`trial_id`、`trial_name`、`population`、`endpoint`、`comparison`、`analysis_time`。
  没有明确局部标签、标签冲突、没有可靠的列对齐时不补写，用 null。
- `counts` 包括物理页、非空文字页、候选数、错误数；`errors` 仅含页号和分类，无正文。

## 规则选择与预期失败

仅从明确 **HR / hazard ratio** 及数值附近产生候选，支持有限的相邻行拆分。
一行多个 HR 不共享局部归属标签。layout 模式可从短、明确、位置对齐的 HR 表头
关联连续数据行；标题和紧邻的显式字段仅是弱证据，不能替代原文核对。
不把发病人数、百分比、曲线图像或未标明的数字变成 HR。不推断未知亚组、比较、时间点和研究。
不跨页拼表，不覆盖扫描图、森林图图像和复杂重排。标签丢失、行列错配、重复与假阳性
都应作为盲测结果记录，不能事后把缺失当正确。即使严格匹配为零，仍报告候选覆盖和各字段缺失，
在另一份受控记录中比较两个模式，不用盲测结果反调本提交。

冻结工作流只选用合成回归模块和本提取器的合成用例；不会运行真实文献参考表测试。
