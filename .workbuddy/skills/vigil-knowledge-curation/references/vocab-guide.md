# 词汇表 vocab.yaml 与业务词典 jieba_userdict.txt 维护指南

## 文件位置

```
outputs/scripts/_common/
├── vocab.yaml              ← 受控能力词表（PR review 维护）
├── jieba_userdict.txt      ← 业务专名词典（PR + AI 自动建议）
├── vocab_suggestions.jsonl ← 机器建议待 review（扫描时自动写入）
└── userdict_suggestions.txt← 机器建议待 review（扫描时自动写入）
```

---

## vocab.yaml 结构

```yaml
version: "1.0"
updated_at: "YYYY-MM-DD"

capabilities:
  - id: popup.dismiss              # 唯一 ID，format: CAT.ACTION
    description: 关闭遮挡主流程的运行期弹窗
    canonical_terms: [popup, dismiss]     # 检索时的标准词
    aliases: [close, overlay, 弹窗, 浮层]  # 同义词扩展
    suitable_when: 关键步骤后页面被弹窗遮挡
    unsuitable_when: 无弹窗场景预防性调用

stopwords:
  - step
  - screen
  - xml
  ...
```

## capability ID 命名规范

| 格式 | 示例 |
|------|------|
| `CAT.ACTION` | `popup.dismiss` / `tab.switch` / `input.locate_box` |
| 已有分类 | `popup` / `dialog` / `tab` / `input` / `search` / `swipe` / `home` / `navi` / `device` / `util` |

## 词汇表变更规则

### 允许不经 PR 直接操作的
- 向 `vocab_suggestions.jsonl` 写入建议（机器自动，待 review）
- 向 `userdict_suggestions.txt` 写入建议（机器自动，待 review）

### 必须 PR review 的
- 在 `vocab.yaml` 中新增 capability 条目
- 在 `vocab.yaml` 中修改现有 capability 的 canonical_terms / aliases
- 在 `vocab.yaml` 中新增 stopwords
- 在 `jieba_userdict.txt` 中新增词条
- **禁止删除任何词条**（只能标记 `deprecated_at: YYYY-MM-DD`）

---

## 何时需要新增 capability

触发新增 capability 的场景（满足任一）：

1. 新写的私有 helper 找不到合适的 capability 映射
2. `_candidates.jsonl` 中有多个相似功能但 capability 字段为空
3. `vocab_suggestions.jsonl` 中有建议且出现次数 ≥ 3

**不需要新增 capability 的情况**：
- 已有相似 capability 可以用 alias 覆盖
- 该功能是 case 特有的，无跨 case 复用价值

---

## jieba_userdict.txt 词条格式

```
# 格式: 词条 词频 词性
驾车多方案 100 n
工具箱面板 100 n
起点输入框 100 n
示例起点 100 nz   # 地点专名用 nz
示例终点 100 nz
```

**词频说明**：100 高于 jieba 默认词典（约 10-50），确保优先识别。

**词性说明**：
- `n` — 名词（功能名/页面名）
- `nz` — 专名（地点/产品名/POI）
- `v` — 动词（动作名）

## 自动建议触发方式

```bash
# 扫描 stopword 建议（df > 30% 的高频通用词）
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/scan_common_candidates.py suggest-vocab

# 从 knowledge/ 抽取业务专名建议（产物: userdict_suggestions.txt）
# （当前由 jieba_userdict.txt 初始化脚本处理，后续 scan 增量追加）
```

---

## stopwords 的作用与标准

**作用**：BM25 索引时强制将这些词的权重压为 0，防止通用词污染检索结果。

**何时需要新增 stopword**：
- 实测词频 df > 30%（即超过 30% 的 helper 都包含这个词）
- 该词是框架/API 通用词（如 `ctx` / `screen` / `xml` / `find`）
- 检索时该词的存在导致不相关结果排名靠前

**示例**（当前已有的 stopwords 及原因）：
```yaml
- step      # 几乎每个 helper 都有 "step" (step 1/2/3...)
- screen    # 47% 的 helper 都引用 screen 对象
- xml       # 框架 API 通用词
- find      # 框架核心 API, 无区分度
```
