# UI Index 静态推理（已迁移）

> ⚠️ **本文档已迁移**。
>
> Phase 1 的同源工程静态推理功能已拆分为独立 skill：**`vigil-script-authoring`**。
>
> 请加载该 skill 执行 L1 静态推理：
>
> ```
> use_skill("vigil-script-authoring")
> ```
>
> 该 skill 负责：
> - 从自然语言操作描述判断涉及的仓库（repo）
> - 通过 `search_content` + `read_file` 检索 `same_origin/ui_index_summary/*/ui-index.md`
> - 产出结构化 `ui-index-predict.json`（含 `steps[].resource_id / accessibility / source_ref`）
> - 落盘到 `evidence/ui-index-predict.json`，供 `LOCATOR_STRATEGY_SUMMARY[*].static_hits` 直接消费
>
> 详见 `.workbuddy/skills/vigil-script-authoring/SKILL.md`。

---

## 同源仓库位置

ui-index.md 快照现有两处：
1. **工作区主本**：`same_origin/ui_index_summary/{repo}/ui-index.md`（主本）
2. **skill 内副本**：`.workbuddy/skills/vigil-script-authoring/same_origin/ui_index_summary/{repo}/ui-index.md`（副本）

`vigil-script-authoring` skill 优先读取工作区主本。
