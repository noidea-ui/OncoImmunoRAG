# OncoEvidence｜队友演示验收单（约 8–10 分钟）

**演示目标：**同一份报告、同一个终点，换人群后必须换图板；目录没核实的范围不冒充精确结果；待核导航不能混进交接或导出。演示的是固定目录的可核验定位，不是临床答案。

## 启动：只在获准环境里跑固定版本

固定 [UI 提交 `ff96cf7d`](https://github.com/noidea-ui/OncoImmunoRAG/commit/ff96cf7d9f7786725142924b72f11bfbb0f83e48)。在已经能读取这个提交的研究仓库根目录执行下列 Bash 命令。它只把演示文件复制到临时目录、在本机回环地址启动网页，不切换分支、不改仓库、不部署。需要 Git、Bash（Windows 可用 Git Bash）、`tar`、`mktemp`、Python 3 和浏览器；不需要模型、数据库、登录信息或实际病历。如果当前环境没有这个提交，从已获准的 GitHub 副本打开固定快照；不要改用主分支。回环地址只限制这个演示服务器，不会切断浏览器的外网访问。不要点击任何出版商或 FDA 链接。

```bash
(
  set -euo pipefail
  pin=ff96cf7d9f7786725142924b72f11bfbb0f83e48
  tmp="$(mktemp -d)"
  trap 'rm -rf -- "$tmp"' EXIT
  git archive "$pin" demo/evidence-review | tar -xf - -C "$tmp"
  python3 -m http.server 8765 --bind 127.0.0.1 --directory "$tmp/demo/evidence-review"
)
```

用浏览器打开 `http://127.0.0.1:8765/`，选择 **Public reference metadata**。演示结束按 Ctrl+C。若端口已占用，同时改命令和浏览器地址里的端口。验收时记「通过 / 未通过 / 未演示」，对失败项记下浏览器版本与步骤；不要把本机没触发的浏览器缓存说成通过或失败。

## A. 两个命中，一个明确不命中

把下面的文本逐条**替换**进 **Guided query / 组合检索**，每次点击 **Apply scope**。两条命中的全文章链接应相同，**不要打开**；对照图板、人群、终点和交接文字。

| 查询 | 应看到的目录结果 | 交接和导出判据 |
| --- | --- | --- |
| `EV-302 有肝转移 OS` | 1 条：有肝转移，Overall survival，**Figure 3B** | 交接和 JSON 只写本条；不能混进 3D。 |
| `EV-302 无肝转移 OS` | 1 条：无肝转移，Overall survival，**Figure 3D**。同文同终点，只换人群。 | 同一个整篇文章目的地址，交接和 JSON 改为 3D，不能残留 3B。 |
| `CheckMate 274 PFS` | **0 条精确目录结果**；同试验相关报告单列，说明本目录未核实该终点，不能当作 PFS 证据。 | 无精确交接；仍可导出合法的零记录检索回执，`reports`、`locations` 均为 0。不是“文献中没有 PFS”。 |

前两条同属 NCT04223856，目录报告版本为 `ESMO Open, August 2025`，报告的数据截止记录为 `2023-08-08`。下载 JSON 后看 `families[].locations[]` 中的 `population`、`endpoint`、`source_location`、版本和截止日期；核对 `native_figure_link_verified: false`。**Figure 3B/3D 是文内定位标签，链接仅指向整篇文章。**JSON 是目录范围和位置回执，不含逐字查询、临床结论或待核便笺。

## B. 导航与精确结果各走各的

1. **先固定一条精确结果。**重新提交 3B 查询，导出一份 JSON 作对照。保持结果不动，进入 **方案章节导航**：用 Tab / Shift+Tab、方向键和 Enter / 空格，依次选择 **ABLATIVE-2 → Version 1 → Protocol plan → Show known sections → Study population · Sec4**。
2. **先待确认，再产出便笺。**选章节后先显示 **Pending navigation**；用空格确认，焦点应直接落在只读 `NAVIGATION ONLY` 便笺。Tab / Shift+Tab 可以正常离开，没有自动复制。切换来源、版本或角色应撤下原便笺；选择 **Observed results** 后请求章节只给范围提示，不生成实际结果便笺。确认后的便笺注明固定版本、章节和整篇文章地址，**未核验局部原文**。
3. **待核信息不混入导出。**可另打开固定的 FDA 原页开发示例（页 **105**）和虚构段落示例（**Example A → Version 1 → Example section**），仅查看待核提示，不点原文。完成上述导航操作后，再次导出 3B 时，精确条目、交接文本和下载的 JSON 内容应与第 1 步一致；便笺、FDA/Table 66 或 Span A 不在回执中。
4. **两种清除分开验。**先在三种导航提示都可见时，在同一标签页访问本机 `http://127.0.0.1:8765/styles.css` 再退回。如果浏览器确实从返回缓存恢复原页面，三种导航提示都消失，已应用的 3B 精确结果、交接和 JSON 不变。冷重载不是缓存恢复；未确认恢复机制就标「未演示」，看下面的 Chrome 记录。再重新生成便笺，开始键入 3D 查询：尚未提交时，旧便笺和旧交接消失，导出按钮暂禁用；提交后应恢复可导出的新 3D 精确回执。不要把输入中还看见的旧结果卡当成已应用的新查询。

## 证据链接：三次不同版本的离线检查

- [当前固定版本：原生键盘与真正下载的 JSON](https://github.com/noidea-ui/OncoImmunoRAG/actions/runs/50468476530/job/155723848608) · [测试](https://github.com/noidea-ui/OncoImmunoRAG/blob/ff96cf7d9f7786725142924b72f11bfbb0f83e48/tests/evidence_review_protocol_keyboard.mjs)。从初始 Tab 开始，版本对照中确认后到便笺由 **2 次 Tab → 0 次**；原来仍可用键盘达到便笺。测试核对精确 JSON 字节不变、无键盘陷阱、鼠标确认不强制抢焦点，以及相关报告的零记录回执。
- [前一版：实际 Chrome 返回缓存恢复](https://github.com/noidea-ui/OncoImmunoRAG/actions/runs/50465958123/job/155716051294) · [测试](https://github.com/noidea-ui/OncoImmunoRAG/blob/ff96cf7d9f7786725142924b72f11bfbb0f83e48/tests/evidence_review_browser_restoration.mjs)。两个版本各确认两次原生缓存恢复；旧版保留 3 种旧导航，新版清除，精确结果、交接和 JSON 字节不变。另有独立的模拟事件检查，不能代替原生验证。
- [更早目录浏览器检查：同一文章、两个不同图板](https://github.com/noidea-ui/OncoImmunoRAG/actions/runs/50249058202/job/154979691108) · [对照断言](https://github.com/noidea-ui/OncoImmunoRAG/blob/ff96cf7d9f7786725142924b72f11bfbb0f83e48/tests/evidence_review_guided_dom.js#L61-L72) · [当前目录行](https://github.com/noidea-ui/OncoImmunoRAG/blob/ff96cf7d9f7786725142924b72f11bfbb0f83e48/demo/evidence-review/catalog.js#L39-L44)。原日志确认两条查询、一个文章链接、两个不同定位；不是当前键盘 CI 又单独跑了这两个查询，也不是人工成绩。

## 这次没有证明

没有跑真实 BGE/Chroma，没有打开封存 H1，也不能据此推断独立文献的召回率或泛化。没有重新取全文或核对临床数值，不证明临床正确性、临床人员用时、可用性、读屏效果、跨浏览器无障碍合规、或强于 Elicit、TrialMind 等产品。两条命中都是已知目录开发例，不是盲题。后续用独立标注、同权限同预算的留出题验证，再谈性能。
