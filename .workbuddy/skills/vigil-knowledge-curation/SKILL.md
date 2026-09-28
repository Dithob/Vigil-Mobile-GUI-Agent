---
name: vigil-knowledge-curation
description: 经验库与公共方法的检索、沉淀和治理，以及对代码仓库的业务逻辑查询。当用户需要检索已有公共方法/helper、决定某个私有 helper 是否值得沉淀、把经验写进 knowledge/ 目录、维护受控词汇表、查询历史操作片段，或需要从代码仓库定位某个功能的实现、验证某个接口/配置是否存在时使用。触发关键词：查公共方法、有没有现成方法、沉淀经验、经验库、写进knowledge、词汇表维护、查历史操作片段、查业务逻辑、查源码实现、这个功能在哪个仓库、代码证据。不适用于：写脚本（用 vigil-script-authoring）。
---

# vigil-knowledge-curation — 经验沉淀与代码查询

> **目标**：让 Agent 写脚本时不重复造轮子，让沉淀过的知识持续被复用，而不是埋在某个脚本的私有 helper 里。

本 skill 是 Vigil「越用越准」回路的执行者。**没有它，框架只是个贵一点的 prompt 包装器。**

---

## 一、五个核心场景

| 场景 | 入口 | 时机 |
| --- | --- | --- |
| **写脚本前：查是否已有公共方法** | 语义检索（§二） | 写任何新 helper 之前，**必须**执行 |
| **执行通过后：扫候选 + 沉淀评估** | 候选扫描（§三） | 每次 `run_case` PASS 后**自动触发** |
| **把私有 helper 沉淀为公共方法** | 准入门槛（§四） | 候选评估通过后 |
| **维护词汇表 / 业务词典** | 词汇表治理（§六） | 检索命中率下降时 |
| **查代码仓库业务逻辑** | 代码查询（§七） | 需要源码证据时 |

---

## 二、语义检索：两步流程（写新 helper 前必做）

### 步骤 1 — 先自己泛化查询词

想清楚「我准备写的这个 helper 在做什么？它还应该叫什么？」，产出 5–10 个多角度词（中英混合）：

```
想关闭弹窗     → popup, dialog, overlay, dismiss, close, 弹窗, 浮层, 引导, 关闭, 跳过
想找公交入口   → enter, bus, 公交, 规划, 进入, 跳转
```

### 步骤 2 — 调用检索

```bash
# MCP 工具（推荐，自动重建索引）
# 通过 vigil-artifact-store / 检索工具调用
search_common_methods(keywords="popup,dismiss,弹窗", domain="bike", top_k=10)

# CLI 等价
bash skills/vigil-knowledge-curation/scripts/search.sh "popup,dismiss,弹窗" bike
```

### 结果消费规则

| 检索结果 | 动作 |
| --- | --- |
| 命中且签名匹配 | **直接用**，不要重写 |
| 命中但签名不匹配 | 评估是扩展已有方法还是新建（优先扩展） |
| 未命中 | 写新 helper，并在执行通过后进入沉淀流程 |

> ⚠️ **两步检索必须并行发起**：语义检索 + 全库精确匹配。只做其中一个会漏。

---

## 三、经验自动沉淀（执行通过后触发）

`run_case` 执行完成且至少一次 PASS 时**自动触发**，无需手动。

### 自动检测的四类经验

| 类型 | 检测依据 | 沉淀价值 |
| --- | --- | --- |
| `popup` | 函数名/体含 dismiss / close / skip / 弹窗 / 关闭 | 弹窗处理方式沉淀，防止每个脚本重新发现 |
| `unstable` | 含 wait / retry / stable / timeout | 不稳定修复策略沉淀 |
| `pitfall` | docstring 含 pitfall / 坑 / 注意 / hack / 多轮探索 | 踩坑结论，让后续直接避坑 |
| `anchor` | 模块级常量 `ANCHOR_*` / `PATTERN_*` | 可复用锚点正则沉淀 |

### 状态标识

- `source="experience"` 区分于普通扫描候选（`source="scan"`）
- 经验条目初始状态固定为 **yellow**（含脚本私有常量，参数化后才能沉淀为公共方法）
- 重新扫描时**保留**经验条目，不覆盖

---

## 四、沉淀准入门槛

一个私有 helper 要升级为公共方法，必须**全部**满足：

```
□ 在 ≥2 个不同脚本中被重复实现（或明显可预见会被重复）
□ 不含脚本私有常量（域名、账号、特定 POI 等）—— 如有则先参数化
□ 有明确的输入/输出契约（不是「一堆操作」的黑盒）
□ 在失败时能给出可读的错误信息
□ 已写标准 docstring（见下）
```

### docstring 标准模板

```python
def dismiss_common_dialogs(ctx, max_rounds: int = 3) -> int:
    """关闭当前页面上常见的引导/升级/权限弹窗。

    Args:
        ctx: 设备上下文
        max_rounds: 最多尝试关闭的轮数，防止死循环

    Returns:
        实际关闭的弹窗数量

    Pitfall:
        部分弹窗有关闭动画，动画未结束就查找下一个会误判为「无弹窗」。
        必须在每次关闭后等待页面稳定态。

    Example:
        >>> dismiss_common_dialogs(ctx)
        2
    """
```

> **`Pitfall` 段是必须的**。不写坑的公共方法等于把一个陷阱藏进了共享代码。

---

## 五、沉淀去向（写入 knowledge/ 的哪一类）

| 目录 | 装什么 | 判据 |
| --- | --- | --- |
| `knowledge/guidelines/` | 测试设计准则 | 可跨模块复用的方法论 |
| `knowledge/patterns/` | 页面对象 / 组件交互模式 | 与具体页面结构强相关 |
| `knowledge/cases/` | 历史优质用例 | 可作 Few-shot 素材 |
| `knowledge/incidents/` | 历史缺陷 / 线上事故 | 需转成回归用例的经验 |

### 条目格式

统一 Markdown + frontmatter，便于建索引：

```markdown
---
id: GL-0001                 # 前缀区分类型：GL/Guideline, PT/Pattern, CS/Case, INC/Incident
category: guidelines
module: 全局
tags: [边界值, 输入校验]
created: 2026-09-27
source: 需求评审 / 线上事故 / 个人经验
---

## 一句话结论
## 适用场景
## 具体做法
## 反例（这么写是错的）
```

**只记结论没用**。每条条目必须回答「**下次遇到同类情况，具体怎么测**」，否则 LLM 无法把它转成用例。

### 去重优先

写入前先检索是否已有同类条目。**有则合并，不要新增。** 知识库的敌人不是缺失，是重复且口径不一。

---

## 六、词汇表与业务词典治理

检索命中率低时，通常是词汇表的问题，不是检索算法的问题。

| 文件 | 作用 |
| --- | --- |
| `vocab.yaml` | 受控词汇表：概念 → 同义词映射 |
| `jieba_userdict.txt` | 中文分词用户词典：保证业务词不被切碎 |

**维护问诊**：命中率下降时先看这三个问题
1. 新出现的业务术语是否已加进词典？
2. 同一个概念是否被多种叫法分散（导致检索命中一半）？
3. 词汇表是否过宽（一个词映射到太多概念，导致误召）？

详见 `references/vocab-guide.md` 与 `references/vocab-tuning-guide.md`。

---

## 七、代码仓库业务逻辑查询

当需要源码级证据时（验证控件稳定性、确认配置开关、定位功能实现），按**三级工具链**查询：

```
1. 代码仓库检索     → 定位到仓库与文件
2. 源码精读         → 确认实现细节（这是最终证据）
3. 本地脚本关联     → 找到哪些脚本覆盖了这段代码
```

**核心原则：仓库检索优先，知识库为辅助降级。**

> 知识库（知识库 / wiki / 内部文档）可能过期，「代码怎么写」才是权威。知识库只用来**缩小搜索范围**，不用来下结论。

### 输出格式

查询结论必须带**证据链**：

```
结论：该按钮使用 resourceId 定位，因为它是原生控件
证据：{repo}/{path}:L123 → findViewById(R.id.xxx)，绑定在原生 View 上
影响：定位策略可靠，可稳定使用 resourceId
```

没有源码行号证据的结论，标为「推测」并降低置信度。

---

## 八、关键路径速查

| 资源 | 路径 |
| --- | --- |
| 经验库根 | `knowledge/` |
| 公共方法检索脚本 | `skills/vigil-knowledge-curation/scripts/search.sh` |
| 候选扫描脚本 | `skills/vigil-knowledge-curation/scripts/scan.sh` |
| 沉淀校验脚本 | `skills/vigil-knowledge-curation/scripts/verify.sh` |
| 索引重建 | `skills/vigil-knowledge-curation/scripts/index.sh` |
| 词汇表调优评估 | `skills/vigil-knowledge-curation/scripts/eval_batch.py` |

## 九、references 索引

| 文档 | 内容 |
| --- | --- |
| `references/search-playbook.md` | 语义检索完整操作手册 |
| `references/workflow.md` | 沉淀全流程 |
| `references/status-legend.md` | 候选状态（红/黄/绿）定义 |
| `references/vocab-guide.md` | 词汇表维护指南 |
| `references/vocab-tuning-guide.md` | 词汇表调优与验证 |
| `references/code-query-workflow.md` | 代码仓库查询工作流 |
