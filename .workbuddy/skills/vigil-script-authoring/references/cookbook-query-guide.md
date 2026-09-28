# cookbook-query-guide.md

> 何时查 cookbook、何时新建。

## 1. cookbook 是什么

cookbook 不是无限知识库，而是 **问题 → 原因 → 解法** 的索引：

```text
specs/cookbooks/
├── global.jsonl                # 跨页面通用问题
├── components/
│   ├── PoiCard.jsonl
│   ├── BottomDrawer.jsonl
│   └── SearchBox.jsonl
└── pages/
    ├── SearchResultPage.jsonl
    └── PoiDetailPage.jsonl
```

每条 entry 一行 JSON，参见 `specs/cookbooks/global.jsonl` 示例。

## 2. 何时查 cookbook

### 写 case 前

```python
domain="poi", feature="ranking", pages=["SearchResultPage", "PoiRankingPage"]
```

查询规则：

- 先按 `page_id` 加载 `pages/<page>.jsonl`；
- 再按已知 `component_id`（`PoiCard / BottomDrawer / SearchBox`）加载 `components/<comp>.jsonl`；
- 最后加载 `global.jsonl` 里的通用禁忌。

### 失败后

输入失败证据：

```text
page_id=SearchResultPage
component_id=PoiCard
error_type=ocr_click_miss
```

查询顺序：

1. 精确：`page + component + error_type`；
2. 组件：`component + error_type`；
3. 全局：`global + error_type`；
4. 语义相似（向量检索，初版可缺）。

只有前 4 步全部 miss 才允许新建 entry。

## 3. 何时新建 cookbook entry

必须同时满足：

| 条件 | 含义 |
|---|---|
| 页面已匹配 | `page_id` 置信度 ≥ 0.75，或挂到已有 `component / global` |
| 不是已知问题 | 上述四类检索全部 miss |
| 证据完整 | 失败前后截图 / OCR / XML 摘要 / 失败 locator / 修复 patch |
| 修复已验证 | 修改后 ≥ 3 次执行通过 |
| 粒度合理 | 记录 "问题类型" 而不是 "一次 case 失败" |

如果页面无法匹配，**不允许直接创建新 page**，只写到 `cookbooks/_unclassified.jsonl`，状态 `candidate`，等后续归类。

## 4. 何时新建 page spec

只有页面匹配失败、且满足下表才创建 `specs/pages/<id>.yaml`：

| 条件 | 说明 |
|---|---|
| 多次截图稳定 | 不是加载中 / 动画中 / 弹窗遮挡 |
| 与已有 page 相似度低 | fingerprint 与现有 page < 0.6 |
| 有稳定锚点 | ≥ 2 个稳定 XML rid / OCR / 模板锚点 |
| 有页面转移关系 | 能说明从哪个页面、什么动作到达 |
| 通过人工或规则复核 | 初期人审，成熟后自动 candidate |

新 page 初始状态必须是 `candidate`：

```yaml
id: CandidatePage_20260607_001
status: candidate
source_case: case_023_food_ranking
stable_anchors:
  - {kind: ocr, regex: "^美食榜$"}
  - {kind: template, name: "ranking_card"}
transitions:
  from: SearchResultPage
  action: tap(result_item_first)
```

## 5. cookbook entry 标准字段

```json
{
  "id": "CB_PoiCard_0012",
  "scope": {"component_id": "PoiCard", "page_id": "SearchResultPage"},
  "problem": {
    "type": "ocr_click_miss",
    "symptom": "OCR 命中 POI 名称后点击 bbox 中心未进入详情页"
  },
  "cause": "OCR bbox 只覆盖文字, 中心点落在文字空白或非卡片热区",
  "solution": {
    "strategy": "expand_to_parent_card_and_click_safe_area",
    "code_hint": "elem.click_target(expand_to_parent_card=True, prefer='card_safe_area')"
  },
  "evidence": {"failed_cases": ["case_023_food_ranking"], "verified_runs": 3},
  "status": "active"
}
```

`status`：`active` / `candidate` / `deprecated`，仅 `active` 会进入 case 生成时的检索结果。

## 6. 编程式访问

```python
from outputs.vigil_core.spec.repository import SpecRepository

repo = SpecRepository.from_default(project_root)
entries = repo.load_cookbook_entries(
    page_id="SearchResultPage",
    component_id="PoiCard",
    scope_global=True,
)
```

返回的 entry 列表已按 status=active 过滤。
