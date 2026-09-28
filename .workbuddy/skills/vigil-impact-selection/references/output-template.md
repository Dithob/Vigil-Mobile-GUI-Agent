# 风险可解释用例筛选报告模板

## 无 diff 时的终止输出

完全没有任何文件级 diff 时，只输出以下终止说明：

```markdown
无法筛选：未获取到任何代码 diff。

已尝试的数据源：<代码仓库服务 MR/commit / 代码库+分支 compare / 测试包 Branch+组件 tag / 本地 git diff / 用户输入>
缺失信息：<缺少代码库 / 目标分支 / 基准分支 / MR 链接 / commit id / 完整 diff / diff 与本次筛选目标无法对应>
需要补充：请提供 MR 链接、commit id、代码库+目标分支+基准分支，或完整 diff 后再进行风险可解释用例筛选。
```

## 部分 diff 初步风险推断模板

拿到部分文件级 diff（部分组件/仓库有 diff，存在信息缺口）时输出：

```markdown
# 基于部分 diff 的初步风险推断

> ⚠️ 当前为部分 diff，不是最终测试范围。以下推断基于已回收证据，不输出 P0/P1/P2/Excluded 分层。

## 本次变更

本次 diff 推测涉及：<一句话描述>

变更来源：<测试包截图 / 分支反查 / 近似基准分支对比>

证据等级：<A/B/C/D，逐项说明>

## 影响面

已确认影响（证据等级 A/B）：
- <页面/模块/组件>：<证据来源>

推断影响（证据等级 C/D/E）：
- <方向>：<证据来源与置信度>

## 候选 domain

基于已回收证据，建议重点关注的测试域：
| domain | 关联原因 | 证据等级 |
|---|---:|---|

## 残余风险

- <未覆盖组件的风险>
- <基准分支近似的风险>
- <被测组件可能复用的风险>

## 未覆盖范围

| 组件/仓库 | 是否拿到 diff | 缺失原因 |
|---|---|---|
| <组件名> | <否/部分> | <tag 未映射 / 分支不存在 / 权限不足> |

## 需要补充的信息

请提供以下任一信息以升级为完整 diff 报告：
1. <信息 1>
2. <信息 2>
```

## 完整报告模板

```markdown
# 基于 diff 的需执行用例筛选报告

## 本次变更

本次 diff 修改：<一句话描述本次变更>

变更来源：<MR / commit / 代码库分支对比 / 测试包分支反查 / git diff>

变更文件 / 符号：
- <file>::<class/function/config> —— <变化摘要>

影响半径：<page|module|cross_module|global|unknown>

## 影响链路

<CodeSymbol> -> <Component> -> <Page/Module> -> <UserPath> -> <Assertion>

说明：
- <节点1>：<证据来源与解释>
- <节点2>：<证据来源与解释>
- <节点3>：<证据来源与解释>

## 证据链

| 证据等级 | 来源 | 查询/输入 | 发现 | 结论 |
|---|---|---|---|---|
| A | 代码仓库服务/git diff | <query> | <finding> | <impact> |
| B | spec_query/spec_step_pack | <query> | <finding> | <impact> |
| C | case_index_search | <query> | <finding> | <covered cases> |
| D | cases DB | <filter> | <finding> | <candidate pool> |

## 候选池收敛过程

| 阶段 | 数量 | 收敛条件 |
|---|---:|---|
| 数据库全量用例 | <N> | cases 表只读查询 |
| 同域/相关 feature 候选 | <N> | domain/feature/title/description 初筛 |
| specs/case_index 命中候选 | <N> | 页面/组件/operation 证据命中 |
| P0/P1 建议执行集合 | <N> | 评分阈值与代表性聚类 |

## 需执行用例

| 优先级 | case_id | domain | 分数 | 入选原因 | 证据 |
|---|---|---|---:|---|---|
| P0 | <case_id> | <domain> | <score> | <为什么能发现本次 diff 缺陷> | <A/B/C/D> |
| P1 | <case_id> | <domain> | <score> | <为什么建议执行> | <A/B/C/D> |

## 可排除用例

排除原则：这些 case 与本次 diff 的页面、组件、操作路径、断言点无明确交集，缺乏发现本次 diff 引入缺陷的证据。

| case_id / 范围 | domain | 排除原因 | 证据 |
|---|---|---|---|
| <case_id 或 domain/聚类> | <domain> | <页面路径不经过变更组件 / 断言目标无关 / 无共享配置> | <spec/case_index/db> |

## 较小集合合理性说明

本次从 <全量N> 条用例收敛到 <执行N> 条，收敛依据为：

1. 只保留直接覆盖变更页面/组件/断言的 P0。
2. 对相邻路径和同域弱相关用例按页面/组件/断言点聚类，只保留代表性 P1。
3. 对无页面/组件/操作/断言交集的用例排除，并记录排除理由。
4. 对证据不足的链路进入残余风险，不伪装成已证明。

## 残余风险

- <风险1>：<例如：若营业时间组件被其他卡片复用但未体现在代码调用链中，可能存在遗漏。当前未发现调用关系。>
- <风险2>：<例如：Apollo 灰度条件可能导致不同用户画像下展示差异，建议补充配置确认。>

## 执行建议

建议执行：<P0数量> 条 P0 + <P1数量> 条 P1。

若执行资源不足，最低集合：
- <case_id>：<覆盖核心变更断言>

若需扩大回归，优先补充：
- <case_id/domain/feature>：<原因>
```

## JSON 用例列表产物（完整 diff 必须同步生成）

完整报告输出的同时，必须用 `write_to_file` 生成一份结构化 JSON，默认路径 `evidence/diff_case_selection_<标识>.json`：

```json
{
  "generated_at": "<ISO时间>",
  "diff_source": "<MR/commit/需求平台 story/分支对比 标识>",
  "diff_completeness": "full",
  "blast_radius": "page|module|cross_module|global",
  "total_candidate_pool": <全量N>,
  "selected_count": <P0+P1+(P2)数量>,
  "cases": [
    {
      "priority": "P0|P1|P2",
      "case_id": "<case_id>",
      "domain": "<domain>",
      "case_path": "<case_path>",
      "score": <int>,
      "reason": "<入选原因，对应 Markdown 表格中的说明>",
      "evidence_levels": ["A", "B", "..."]
    }
  ],
  "excluded_domains_summary": [
    {"domain": "<domain>", "count": <int>, "reason": "<排除理由摘要>"}
  ],
  "residual_risks": ["<残余风险1>", "<候选池过窄提示，若适用>"]
}
```

要求：
- `cases` 必须与 Markdown"需执行用例"表格逐条对应，不能只导出子集。
- 生成后必须在回复正文中告知 JSON 文件路径。
- 若 `selected_count` 相对 `total_candidate_pool` 压缩比例过大（如 <1%）且目标组件缺乏直接自动化覆盖，`residual_risks` 必须包含明确提示，供用户判断是否需要人工扩大范围。
