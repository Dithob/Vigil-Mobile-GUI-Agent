---
name: vigil-script-authoring
description: 被测应用同源工程 UI 索引查询 skill。专用于 UI 自动化 case 编写前的 Phase 1 静态推理阶段：接受自然语言的页面/操作描述，输出结构化的 ui-index-predict.json（含页面路径链、resource-id、accessibility、source_ref），供 vigil-script-authoring 的 LOCATOR_STRATEGY_SUMMARY 直接消费。
---

# vigil-script-authoring

> **职责单一**：本 skill 只做一件事 ——  
> 给定操作序列描述，从 23 个同源仓库的 `ui-index.md` 快照中推理出  
> **页面路径链 + 控件定位信息**，输出为 `ui-index-predict.json`。  
>
> **不写 case.py，不连设备，不执行任何动作。**

---

## 1. 何时使用

在 `vigil-script-authoring` Phase 1 阶段，拆需求之后、生成 case 骨架之前：

```
vigil-script-authoring Phase 1
  拆需求
    ↓
  [调用本 skill] → 产出 ui-index-predict.json
    ↓
  生成 case 骨架（LOCATOR_STRATEGY_SUMMARY 直接引用产物）
```

**触发词**：
- "查一下 xxx 页面的控件"
- "推理一下从 A 到 B 的路径"
- "先做 Phase 1 静态推理"
- 或 vigil-script-authoring 在 Phase 1 第 3 步主动调起本 skill

---

## 2. 工作流（5 步固定流程）

```
Step 1: 判仓库  ── 从操作描述中识别涉及的 1~3 个 repo
Step 2: 检索 ui-index  ── search_content → read_file 精读
Step 3: 构造路径链  ── A --exec--> B --jump--> C 格式
Step 4: 产出 predict 结构  ── 写入 static_hits 格式
Step 5: 落盘  ── 写到 evidence/ui-index-predict.json
```

### Step 1 — 判仓库

根据操作描述匹配候选 repo（参考 `same_origin/index.md` 总览表）：

| 操作特征 | 候选 repo |
|---------|----------|
| 路线/导航规划 | `kuiklyRoute` / `MapAppRoute` / `TencentNav` |
| POI 搜索/详情/收藏/周边 | `KuiklyPoi` / `MapAppPoi` |
| 搜索建议/SUG | `kuiklySug` |
| 榜单/人气榜 | `KuiklyPoi` / `MapAppPoi` |
| 实时公交 | `kuiklyBusLineDetail` / `MapAppBus` |
| 个人中心/收藏夹 | `KuiklyPersonalCenter` |
| 首页/主界面 | `MapAppLauncher` |
| AI 首页/语音 | `kuiklyAIHome` |
| 探索社区 | `kuiklyExplore` |
| Hippy 模块（打车/小结） | `HippyBundle` |
| 业务聚合（UGC/街景） | `MapBusiness` |

不确定时：先 `search_content` 在 `same_origin/ui_index_summary/**/ui-index.md` 全局搜索关键词。

### Step 2 — 检索 ui-index

**禁止全文 read_file**（每个 ui-index.md 10KB+），必须先用 `search_content` 命中候选行：

```python
search_content(
    pattern="人气榜|ranking|收藏|favorite",
    glob="same_origin/ui_index_summary/**/ui-index.md",
    outputMode="content",
    contextAround=3,
)
```

命中后，精读对应仓库 ui-index.md 的相关章节（通常是 `## 跳转关系图` 或 `## 组件清单`）：

```python
read_file(
    filePath="same_origin/ui_index_summary/KuiklyPoi/ui-index.md",
    offset=80, limit=60,
)
```

**高价值章节**（优先读）：
1. `## 跳转关系图` —— 页面跳转路径
2. `## 附录A：缺失标注清单` —— 已知不可定位的控件（直接标 `[需运行时校准]`）

### Step 3 — 构造路径链

格式：

```
A(页面 @ component=xxx, rid=yyy) --exec click--> B(页面 @ ...) --jump--> C(...)
```

- `--exec X-->` 本页面内操作（点击/输入/滑动）
- `--jump-->` 跨页面跳转
- 每个节点附至少一项：`resource_id` / `accessibility` / `xpath` / `source_ref`

### Step 4 — 产出格式（ui-index-predict.json）

```json
{
  "case_id": "case_007_food_ranking",
  "generated_at": "2026-06-09T21:58:00",
  "repos_used": ["kuiklySug", "KuiklyPoi", "KuiklyPersonalCenter"],
  "path_chain": "SearchSugPage --exec input 美食--> SearchSugResultPage --exec tap 人气榜--> PoiRankingPage --exec tap 首条--> PoiDetailPage --exec tap back--> PoiRankingPage",
  "steps": [
    {
      "step_id": "open_search_sug",
      "page": "SearchSugPage",
      "component": "搜索框 sug 历史态",
      "action": "schema mapapp://map/search?showSug=1",
      "resource_id": "",
      "accessibility": "",
      "source_ref": "kuiklySug/ui-index.md:L12",
      "note": "[schema 直达，无需控件定位]",
      "confidence": "high"
    },
    {
      "step_id": "input_food_keyword",
      "page": "SearchSugResultPage",
      "component": "搜索输入框",
      "action": "input_text('美食')",
      "resource_id": "com.tencent.map:id/search_input_edit_text",
      "accessibility": "搜索",
      "source_ref": "kuiklySug/ui-index.md:L28",
      "note": "",
      "confidence": "high"
    }
  ],
  "missing": [
    {
      "step_id": "tap_favorite_star",
      "reason": "收藏按钮图标在 ui-index 中未标注 resource_id，需运行时校准",
      "fallback": "L3 template:favorite_star_empty"
    }
  ]
}
```

### Step 5 — 落盘

将产物写入 `evidence/ui-index-predict.json`（case 目录下），路径约定：

```
outputs/scripts/{domain}/{feature}/{case_id}/evidence/ui-index-predict.json
```

若 case 目录尚未创建，写入 `./log/_ui_index_predict/{case_id}/ui-index-predict.json`。

---

## 3. 输出规范（硬约束）

| 字段 | 必填 | 规则 |
|------|------|------|
| `step_id` | ✅ | snake_case，对应 LOCATOR_STRATEGY_SUMMARY 的 step 字段 |
| `page` | ✅ | ui-index 中的页面名/章节标题 |
| `component` | ✅ | 控件功能描述（中文） |
| `resource_id` | 条件 | 有则填全限定 `com.tencent.map:id/xxx`；ui-index 中明确标注 `[无 resource_id]` 的可空 |
| `accessibility` | 条件 | 原文保留，含 `{var}` 视为动态 |
| `source_ref` | ✅ | `{repo}/ui-index.md:L{line}`，必须从实际检索结果引用 |
| `note` | 可空 | `[未在 ui-index 找到，需运行时校准]` 或 `[动态文本]` 等 |
| `confidence` | ✅ | `high`（直接命中）/ `medium`（推断）/ `low`（猜测，必须加 note） |

**禁止编造**：找不到对应控件 → `note` 标缺失 + `confidence: low`，不要瞎填 resource_id。

---

## 4. 与 vigil-script-authoring 的数据流

```
vigil-script-authoring
    输入: 自然语言操作描述 + case_id
    输出: evidence/ui-index-predict.json
         ↓
vigil-script-authoring Phase 1
    消费: 读取 ui-index-predict.json
    写入: LOCATOR_STRATEGY_SUMMARY[*].static_hits
         (resource_id / accessibility / source_ref 直接填入)
```

`vigil-script-authoring` 在 Phase 1 第 3 步的「L1 静态推理」中，应先调用本 skill 产出 JSON，再将 `steps[]` 映射到 `static_hits`。`confidence: low` 的条目在 `note` 中标 `[需运行时校准]`，Phase 2 时通过 `debug_cli.snap` + `debug_cli.find` 实测后回填。

---

## 5. 示例调用

用户输入：
```
给 case_007（sug 人气榜收藏）做 Phase 1 静态推理
```

本 skill 执行流程：
1. 判仓库：`kuiklySug`（SUG 页）、`KuiklyPoi`（榜单/详情）、`KuiklyPersonalCenter`（收藏）
2. 检索 `kuiklySug/ui-index.md` → 搜索框 rid + sug 结果结构
3. 检索 `KuiklyPoi/ui-index.md` → 榜单页锚点、收藏按钮状态、POI 详情页结构
4. 检索 `KuiklyPersonalCenter/ui-index.md` → 收藏夹页面结构
5. 构造路径链，产出 JSON，落盘 `{case_parent_dir}/evidence/ui-index-predict.json`

---

## 6. same_origin 资源位置

本 skill 所有的 ui-index 快照位于：

```
same_origin/ui_index_summary/{repo}/ui-index.md   (23 个仓库)
same_origin/index.md                               (仓库总览表)
same_origin/config/prompt/                         (ui-index 生成用的 prompt 模板)
```

> 以上路径均相对于 **工作区根目录** (`vigil/`)。
