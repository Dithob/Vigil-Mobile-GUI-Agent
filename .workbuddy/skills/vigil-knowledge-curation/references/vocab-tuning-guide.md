# vocab.yaml 优化指南

> 本文档解释 vocab.yaml 如何影响检索精准度，以及如何科学地增删改词条。  
> 验证方法见 `search-eval-playbook.md`，维护规则见 `vocab-guide.md`。

---

## 1. 检索原理速览

`common_method_search` 的 capability 展开流程（理解调优的基础）：

```
用户查询词（如 dismiss, 弹窗, close, popup）
        ↓
rank_capabilities()            ← vocab.yaml 在这里发挥作用
  对每个 capability 计算：
    score = (canonical_terms 命中数 × 2 + aliases 命中数 × 1) × domain_weight
  按 score 排名，取 Top-N（默认 3）

        ↓
expand_aliases()
  Top-N capability 的词表展开：
    通用/当前 domain capability → canonical_terms + aliases 全部展开
    其他 domain capability     → 只展开 canonical_terms

        ↓
BM25 双层打分
  score = BM25(原始词) × 2.0 + BM25(扩展词) × 1.0
  + field_boost（函数名/capability/intent/aliases 字段匹配奖励）
```

**结论**：vocab.yaml 同时影响两个阶段——
- `rank_capabilities()`：决定哪些 capability 被选中（canonical_terms / aliases 的词覆盖度）
- `expand_aliases()`：决定扩展后的查询集合大小（扩展词越精准，BM25 区分度越高）

---

## 2. capability 设计原则

### 2.1 canonical_terms：只放「核心意图词」

**原则**：2-4 个词，必须是该能力的**最小语义核心**，是用户最自然会输入的词。

```yaml
# ✅ 好的 canonical_terms：精准覆盖核心意图
- id: popup.dismiss
  canonical_terms: [popup, dismiss]     # 弹窗+关闭，语义最小核心

# ❌ 错的 canonical_terms：把 aliases 的词混进来了
- id: popup.dismiss
  canonical_terms: [popup, dismiss, close, banner, overlay, 弹窗, 浮层]  # 太多，失去权重优势
```

**为什么**：canonical_terms 的命中在 `rank_capabilities()` 中权重 ×2（vs aliases 命中 ×1），过多词会稀释这个优势，且大量词反而会增加 capability 与不相关查询词的偶然交集。

### 2.2 aliases：放「完整同义词集」

**原则**：覆盖所有可能的查询方式，包括中英文同义词、常见动词变体、相关业务词。

```yaml
aliases:
  - close         # 英文同义
  - overlay       # 技术词
  - banner        # 类型词
  - 弹窗          # 中文核心词
  - 浮层          # 中文同义
  - 跳过          # 动作同义
  - 关闭          # 中文动词
  - 引导          # 场景词（引导浮层也属于弹窗）
```

**检验标准**：想象 10 个不同背景的人描述「关闭弹窗」，他们用的词都应该在 canonical_terms 或 aliases 里。

### 2.3 domain 前缀：专属 vs 通用

| capability ID 格式 | 展开策略 | 适用 |
|---|---|---|
| `popup.dismiss`（无 domain 前缀） | 通用，全量展开，权重 ×1.3 | 跨 domain 通用能力 |
| `taxi.popup.dismiss`（有 domain 前缀）| domain 匹配时全量展开，其他 domain 只展 canonical | 高度业务特化的实现 |

**设计决策**：如果一个能力的实现逻辑在不同 domain 差异很大（如打车弹窗需要多级降级、代驾弹窗有特殊 OCR 检测），**拆分为 domain 专属 capability**；如果逻辑通用，**用通用 capability + 不同的 `global_impl`**。

### 2.4 canonical_terms vs aliases 的词性规律

| 词类型 | 放哪里 | 示例 |
|--------|--------|------|
| 核心英文名词/动词（≤2 词） | canonical_terms | `popup, dismiss` |
| 英文同义词 / 技术词 | aliases | `overlay, banner, dialog` |
| 中文核心词（1-2 个） | aliases | `弹窗, 关闭` |
| 中文扩展词（场景/动作） | aliases | `浮层, 跳过, 引导` |
| 业务专名（POI/产品名） | **不放 vocab** → 放 jieba_userdict.txt | `驾车多方案, 工具箱面板` |

---

## 3. 常见问题与修复

### 问题 1：检索到无关函数排在前面

**症状**：搜索 `dismiss,弹窗` 时，一个「定位按钮」的函数排第一。

**诊断步骤**：
```bash
# 1. 查看 capability 排名，看哪个 capability 被选中
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py \
  --keywords "dismiss,弹窗" --domain walk --format json 2>/dev/null \
  | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['query']['cap_scores'])"

# 2. 检查误排函数的 capability 标注
# 若函数 capability=popup.dismiss 但实际功能是「定位按钮」→ 标注错误
```

**修复方向**：
| 根因 | 修复 |
|------|------|
| 函数的 `capability` 字段标注错误 | 修正该函数的 docstring capability 字段，改为正确的 capability id |
| 该词同时出现在多个 capability 的 aliases 中 | 将高频通用词移出 aliases，或加入 stopwords |
| 扩展词集太大导致通用词虚高 | 调整 `cap_top_n`（减小），或把泛化词移出 aliases |

### 问题 2：正确函数没有被检索到（召回率低）

**症状**：有一个 `_dismiss_banner_if_any` 函数，搜索 `弹窗,close` 找不到它。

**诊断步骤**：
```bash
# 1. 确认该函数在 BM25 索引中
PYTHONPATH=. .venv/bin/python -c "
import json
idx = json.load(open('outputs/scripts/walk/_common/_bm25_index.json'))
for d in idx['docs']:
    if '_dismiss_banner' in d['fn']:
        print(d)
"

# 2. 查看函数 tokens
# 3. 检查查询 tokens 与函数 tokens 是否有交集
```

**修复方向**：
| 根因 | 修复 |
|------|------|
| 函数没有 `intent:` 字段，tokens 覆盖不足 | 补充 `intent: dismiss banner popup 弹窗 关闭 浮层` |
| 函数名用了无语义词（`_handle_xxx`） | 重命名为含 capability 关键词（`_dismiss_xxx`） |
| 相关词在 aliases 里但 alias 单词本身太泛（被 stopwords 过滤） | 确认词不在 stopwords 列表中 |
| capability 排名时正确 capability 未被选中 | 检查 `rank_capabilities()` 输出，查看该 capability 是否命中 |

### 问题 3：中文查询词命中率低

**症状**：搜索 `弹窗` 命中正确函数，但搜索 `活动弹窗` 命中不到。

**根因**：jieba 没有识别「活动弹窗」为词组，切分成了「活动」+「弹窗」两个词，其中「活动」在索引中没有对应 token。

**修复**：
```bash
# 在 jieba_userdict.txt 中添加：
echo "活动弹窗 100 n" >> outputs/scripts/_common/jieba_userdict.txt

# 同时确保 vocab.yaml 的 aliases 中有「活动」或「活动弹窗」
```

### 问题 4：搜索 taxi domain 的能力时命中了 walk 的函数

**根因**：通用 capability（`popup.dismiss`）展开的 aliases 同时命中了 walk 和 taxi 的函数。

**修复方向**：
- 如果这是预期行为（跨 domain 通用方法），则无需修复
- 如果希望优先 taxi domain，在查询时指定 `--domain taxi`，并确保 taxi 专属 capability（`taxi.popup.dismiss`）的 canonical_terms 覆盖你的查询词

---

## 4. 新增 capability 标准流程

满足以下任一条件时，提 PR 新增 capability：

1. 三个以上 case.py 中有功能相似但命名各异的私有 helper，且找不到合适的 capability 映射
2. `vocab_suggestions.jsonl` 中某建议出现 ≥ 3 次
3. 某个高频能力（在 10+ case 中出现）目前用的是其他 capability 的 aliases 覆盖，语义不准确

### 新增 capability PR 模板

```yaml
# 在 vocab.yaml capabilities 列表中追加：
- id: CATEGORY.ACTION            # 如 poi.select / navi.stop
  description: 一句话描述（中文，动词+名词）
  canonical_terms: [term1, term2]          # 2-4 个核心词，英文为主
  aliases: [syn1, syn2, 中文1, 中文2]      # 完整同义词，中英混合
  suitable_when: 适用场景（一句话）
  unsuitable_when: 不适用场景（一句话）
  global_impl: outputs.xxx.yyy      # 如有全局实现则填写
```

**PR 描述必须包含**：
1. 触发原因（附 `_candidates.jsonl` 截图或具体函数名）
2. 调优验证结果（见 `search-eval-playbook.md §3`）
3. 与现有相似 capability 的对比（为什么不用已有的）

---

## 5. stopwords 维护

### 何时新增 stopword

```bash
# 查看高频通用词建议
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/scan_common_candidates.py suggest-vocab
# 产物：outputs/scripts/_common/vocab_suggestions.jsonl
# 查看 ratio > 0.3 的词（30% 以上的 helper 都含该词）
```

新增前必须确认：
- [ ] 该词的 df（文档频率）确实 > 30%
- [ ] 去掉该词后，相关函数的 BM25 分数变化符合预期
- [ ] 该词在 vocab.yaml 的任何 capability 中都不应该作为区分性信号

### 绝不能成为 stopword 的词

即使 df > 30%，以下类型的词**不应该**加入 stopwords：
- **能力核心词**：`popup`, `dismiss`, `locate`, `search`（是区分 capability 的关键）
- **中文核心业务词**：`弹窗`, `搜索`, `定位`
- **动作词**：`wait`, `close`, `open`（可区分功能类别）

---

## 6. 调优参数速查

`common_method_search` 的 `SearchConfig` 参数（修改 `_cfg` 全局对象或通过 CLI 参数覆盖）：

| 参数 | 默认值 | 调优建议 |
|------|--------|----------|
| `cap_top_n` | 3 | 减小→精准（1 = 只展开最匹配的 capability），增大→全面（5 = 更多同义扩展） |
| `cap_min_score` | 2.0 | 调低→允许弱匹配 capability（增大召回），调高→只展开强匹配 |
| `cap_weight_generic` | 1.3 | 通用 capability 权重，调高→优先通用方法 |
| `cap_weight_current` | 1.1 | 当前 domain 专属权重，调高→优先 domain 内函数 |
| `cap_weight_other` | 0.5 | 其他 domain 降权，调低→更强隔离跨 domain 干扰 |
| `orig_weight` | 2.0 | 原始词放大倍数，调高→用户输入词比扩展词权重更大 |

**查看当前配置**：
```bash
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py --show-config
```
