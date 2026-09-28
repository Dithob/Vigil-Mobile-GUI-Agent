# 完整 SOP：从私有 helper 到公共方法

## 触发场景

- Phase 3 run_case 通过后
- 或发现两个以上 case 写了相同逻辑的私有 helper
- 或用 `common_method_search` 未命中但发现候选已有高频 green 函数

---

## SOP 步骤

### Step 1：扫描候选清单

```bash
bash .workbuddy/skills/vigil-knowledge-curation/scripts/scan.sh DOMAIN
```

产物：`outputs/scripts/DOMAIN/_common/_candidates.jsonl`

### Step 2：读取候选，重点关注字段

```json
// 候选记录关键字段
{
  "fn": "_swipe_card_area_up",   // 候选函数名
  "count": 9,                    // 出现次数（越高优先级越高）
  "status": "green",             // 三道闸结果
  "status_desc": "可原样沉淀...", // 状态说明
  "issues": [],                  // 具体问题
  "fix_hints": [],               // 修复建议
  "snippet": "def _swipe...",    // 函数体首 400 字符
  "cases": ["case_bike_xxx"],    // 来源 case 列表
  "docstring": "..."             // 现有 docstring
}
```

### Step 3：按 status 决策

| status | count 条件 | 操作 |
|--------|-----------|------|
| green | ≥ 2 | 直接沉淀 (Step 4) |
| yellow | ≥ 2 | 按 fix_hints 修复后沉淀 (Step 5) |
| orange | 任意 | 先沉淀依赖，再评估 |
| red | 任意 | 跳过，用 @operation 片段复用 |

### Step 4：沉淀 green 函数

1. 从 `snippet` 取函数体
2. 补完整 docstring（参照 §4 模板）：
   ```python
   def func_name(ctx) -> ...:
       """一句话描述.
       intent:     「查询词 中英混合」
       capability: 「vocab.yaml 中的 id」
       aliases:    「历史曾用名」
       suitable:   「场景」
       unsuitable: 「反例」
       origin:     extracted from case_xxx@lineN (实例数=N)
       adopted_by: []
       """
   ```
3. 写入 `outputs/scripts/DOMAIN/_common/helpers.py`
4. 跑 verify（见 Step 6）

### Step 5：修复 yellow 函数

参照 `references/status-legend.md` 的常见 fix_hints 对照表：

| issue 类型 | 修复方式 |
|-----------|---------|
| 缺 import | 在函数顶加 `import xxx as xxx` |
| 依赖私有常量 | 提为参数（带默认值） |
| `_time` 未 import | 在函数顶加 `import time as _time` |

### Step 6：验证

```bash
# 检查 import 链 + 元数据字段合规
bash .workbuddy/skills/vigil-knowledge-curation/scripts/verify.sh DOMAIN
```

### Step 7：提示用户确认

```text
📦 公共函数沉淀建议（Phase 3 完成后）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
当前 case：case_DOMAIN_xxx
domain：DOMAIN

建议沉淀的函数:
[1] _swipe_card_area_up(ctx, name, description)
    → helpers.swipe_card_area_up(ctx)
    来源：case_a, case_b, ... (共 9 次)
    状态：🟢 green，可原样沉淀

是否确认沉淀？[y/n]
```

### Step 8：BM25 索引自动更新

沉淀后无需手动 `build-index`，下次 `common_method_search` 调用时自动检测 helpers.py mtime 变化并后台重建。

---

## 快捷命令汇总

```bash
# 扫描候选
bash .workbuddy/skills/vigil-knowledge-curation/scripts/scan.sh [domain]

# 语义检索
bash .workbuddy/skills/vigil-knowledge-curation/scripts/search.sh "关键词,逗号分隔" [domain]

# 校验 helpers.py
bash .workbuddy/skills/vigil-knowledge-curation/scripts/verify.sh [domain]

# 查历史 @operation
bash .workbuddy/skills/vigil-knowledge-curation/scripts/index.sh [from_page] [to_page]
```

---

## re-export 架构适用情况

当 domain 已有成熟的 `_xxx_helpers.py` 体系（如 bus / trip），直接修改旧文件风险高，采用 re-export + 薄包装代理模式：

```python
# _common/helpers.py 结构
"""DOMAIN 模块公共方法库.

能力索引 (供 BM25 检索):  ← 重要！让 module doc 参与 BM25 token
  func_a: 功能描述 中英关键词
  func_b: ...
"""
# 1. re-export 旧文件
from outputs.test_cases.DOMAIN._xxx_helpers import func_a, func_b

# 2. 代理函数（让 BM25 能检索到 re-export 的函数）
def go_to_xxx(ctx) -> None:
    """具体功能描述.
    intent: 相关查询词  ← 这里的 intent 让 BM25 能命中
    capability: xxx
    aliases: func_a
    ...
    """
    func_a(ctx)  # 一行调用

# 3. 新增 green/yellow 候选
def new_helper(ctx) -> ...:
    """..."""
```
