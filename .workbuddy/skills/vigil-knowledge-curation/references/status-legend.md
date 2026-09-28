# 候选状态四色说明与准入规则

## 三道闸机制

每个候选函数经过三道闸综合评分，取最严级别：

| 闸 | 检查项 | 说明 |
|----|--------|------|
| 闸 1 | hash 唯一性 | 同名函数主版本占比 ≥ 60%，否则 red |
| 闸 2 | 外部依赖可解析性 | AST free vars 分类（全解析=green / 私有常量=yellow / 私有 helper=orange）|
| 闸 3 | 模式纯度 | 含 schema URL / 写死坐标 → red |

## 状态详解

### 🟢 green — 可原样沉淀

**条件**：
- hash 主版本占比 ≥ 60%（多数 case 实现相同）
- 外部依赖全部在框架/toolbox/stdlib 中可解析
- 函数体不含 case 私有 schema URL / 写死坐标

**处理**：直接将函数复制到 helpers.py，补充完整 docstring，跑 verify。

### 🟡 yellow — 参数化后可沉淀

**条件**：通常满足闸 1 + 闸 3，但：
- 依赖 case 私有大写常量（如 `BIKE_MODE_DIALOG_ANCHOR`）→ 将常量提为函数参数
- 缺 import（如 `_time` 实为 `import time as _time`）→ 补 import

**处理步骤**：
1. 查看 `issues` / `fix_hints` 字段
2. 按 fix_hint 修复（参数化 or 补 import）
3. 写入 helpers.py，跑 verify

**示例（参数化）**：
```python
# 原始：依赖 case 私有 ANCHOR 正则
def _handle_bike_mode_dialog(ctx):
    screen = ctx.capture()
    btn = find.xml(desc=BIKE_MODE_DIALOG_ANCHOR).resolve(screen)

# 沉淀后：正则提为参数（带默认值）
def handle_bike_mode_dialog(ctx, *,
    anchor_pattern=r"知道了|确认|选择骑行模式") -> bool:
    screen = ctx.capture()
    btn = find.xml(desc=anchor_pattern).resolve(screen)
    ...
```

### 🟠 orange — 需重构后才沉淀

**条件**：函数体依赖其他 case 私有 helper（如 `_locate_confirm_btn`）。

**处理步骤**：
1. 先递归判断依赖的私有 helper 是否也是 green/yellow 候选
2. 若是 → 先沉淀依赖，再沉淀本函数
3. 若依赖是 red / 无法沉淀 → 内联逻辑，或放弃沉淀

### 🔴 red — 不建议沉淀

**条件**（满足任一）：
- 同名函数主版本占比 < 60%（实现差异太大，沉淀一个版本会影响其他 case）
- 函数体含 case 私有 schema URL（如 `mapapp://map/routeplan?...&fromcoord=...`）
- 函数体含写死坐标（如 `ctx.tap((540, 1200), ...)`）

**处理**：保留在 case.py 内，不沉淀。AI 可通过 `case_index_search` + `@operation` 找到相似片段参考。

---

## 沉淀决策流程图

```
candidate.jsonl 中有 status=green/yellow 候选
  ↓
count ≥ 2 且 body_lines ≤ 50 ？
  Yes → 评估准入门槛
  No  → 低优先，可延后
  ↓
准入门槛 5 项全通过？
  Yes → 写入 helpers.py
  No  → 按 fix_hints 修复后再评估
  ↓
跑 verify 通过？
  Yes → 沉淀完成，提示用户确认
  No  → 修复 import 链
```

---

## 常见 fix_hints 对照表

| issue | fix_hint | 示例修复 |
|-------|----------|---------|
| `unresolved-names: ['_time']` | 补 `import time as _time` | 在函数顶部加 `import time as _time` |
| `depends-private-constants: ['ANCHOR']` | 将常量提为参数 | `def fn(ctx, pattern=r"默认值"):` |
| `depends-private-helpers: ['_helper']` | 先沉淀依赖 helper 或内联 | 递归处理依赖 |
| `contains-private-schema-or-coord` | 不沉淀 | 使用 `case_index_search` 复用片段 |
| `hash-divergent: 24%` | 实现分歧大，不沉淀 | 仅参考逻辑，在 case 内自行实现 |
