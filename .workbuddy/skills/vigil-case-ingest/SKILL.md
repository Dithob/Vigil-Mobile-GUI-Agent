---
name: vigil-case-ingest
description: 把存量测试用例接入 Vigil 体系，并支持从存量用例反向提炼功能点与路径图。当用户提供 xlsx/Excel/Markdown/CSV 用例文件、需求平台的用例导出 JSON，需要转成 Vigil 的结构化格式；或需要在功能点驱动体系冷启动阶段从老用例批量提炼功能点时使用。触发关键词：转换测试用例、用例转格式、xlsx用例转换、生成md用例、用例接入、功能点提取、老用例迁移、冷启动、用例反向解析、路径图提取。不适用于：从新需求生成用例（用 vigil-case-generation）。
---

# vigil-case-ingest — 存量用例接入与功能点提炼

> **两个职责**：① 把任意格式的存量用例转成 Vigil 的结构化输入；② 从存量用例反向提炼功能点与路径图，给经验库做冷启动。

---

## 一、支持的输入形态

| 输入 | 处理方式 |
| --- | --- |
| `.xlsx` / `.xls` 人工用例 | `scripts/read_xlsx.py` 读取 → 结构化 |
| `.md` / `.csv` / `.txt` 用例文本 | 直接解析 |
| 需求平台用例导出 JSON | 直接进入 Step 0 批量预处理 |
| 需求平台用例链接 | 调 `vigil-platform-adapter` 拉取详情 |

**平台链接处理规则**：从 URL 提取命名空间/仓库/目录标识 → 依次拉取版本 → 目录 → 用例列表（分页）→ 用例详情。
保留字段：`uid` / `name` / `priority` / `pre_conditions` / `steps[].content` / `steps[].expected_result` / 目录路径 / 自动化状态 / 标签。

---

## 二、职责 A：用例格式转换

### 输出形态

产物为 **单个 `.md` 文档**，四段结构：

1. **BDD 主体** — 按 Feature / Scenario / Given / When / Then 渲染的**可自动化**用例
2. **A 类清单（整条不可自动化）** — 不丢弃，表格形式追加在文末，作为人工回归依据
3. **B 类清单（部分步骤不可自动化）** — 记录「哪条用例的哪一步被剥离」，供人工补做核验
4. **回填信息清单** — 源用例 UID → 自动化状态 / 自动化率 / 脚本路径 / 覆盖范围，供下游回填平台

> **核心原则：不可自动化的部分不删除，只降级归档。** 直接删掉会让回归覆盖出现静默缺口。

### 工作流

```
第一步  读取源用例（scripts/read_xlsx.py）
第二步  加载知识（内置准则 + 领域知识，见 §四）
第三步  逐条转换：构建 Feature/Scenario → Given → When → Then
第四步  分类：可自动化 → 主体；整条不可自动化 → A 类；部分步骤 → B 类
第五步  强制校验（§五 清单）
第六步  scripts/generate_markdown.py 生成最终产物（唯一允许的产物生成脚本）
```

> ⚠️ 中间产物（读取出的 JSON、批量构造的中间态）统一放 `outputs/.tmp/`，便于复用与审核；**最终产物只能由 `generate_markdown.py` 生成**，禁止手写产物。

### 四段构建要点

| 环节 | 依赖什么知识 |
| --- | --- |
| Feature / Scenario | 用例目录结构与标题（不依赖外部知识） |
| **Given** | 前置条件模板表 + 分组标签清单 + 是否可用深链直达（见 `configs/` 的 schema 注册表） |
| **When** | 操作动词映射 + 页面画像的控件清单（标准控件名）+ 交互图谱的「操作后效果」+ 高频模板 |
| **Then** | 交互图谱的「操作后效果」+ 断言映射 |

**深链优先**：首个业务操作如果能用 App 的深链（schema / URL scheme）直达，优先改写成深链跳转——少一步 UI 操作就少一个不稳定因素。

---

## 三、职责 B：功能点与路径图提炼

用于「功能点驱动用例体系」的冷启动。

### 工作流（严格按序）

```
Step 0  批量预处理
        按目录聚类 → 解析归属路径 → 标题解构（端/页面/模式/操作/对象/场景）
        → 主路径推荐 → 多验证点拆分 → 打类型标签
        产出 case_normalized.jsonl

Step 1  用例聚类（按 归属树叶子 > page > object > case_type）
        ⚠️ 展示聚类摘要后【等待用户确认】再继续

Step 2  逐聚类提炼功能点草稿（区分平台/模式变体）

Step 3  填充功能点字段（YAML，结构见 references/feature-point-rules.md）

Step 4  提炼路径图（页面 × 操作序列 × 是否主路径）

Step 5  输出复核清单 —— 只列两类需人工决策的事项：
        ① auto_inferred 字段核对  ② 拆分歧义（如跨端是否独立功能点）
```

### 产出清单

| 文件 | 内容 |
| --- | --- |
| `feature_points.yaml` | 全部功能点定义 |
| `feature_paths.yaml` | 全部路径图 |
| `ownership_tree.yaml` | 从归属路径自动构建的归属树 |
| `auto_inferred_report.md` | 所有自动推断字段汇总 |
| `review_checklist.md` | 负责人复核事项清单 |

### 强制标记

- 推断出来的字段必须标 `auto_inferred: true` + `inferred_from`，**给出推断依据**
- 无法推断的字段必须写 `[需负责人补全]`，不许编
- 主路径推荐必须给 `is_primary_reason`，不许只给结论

### 禁止行为

- ❌ 不要直接输出 BDD 格式用例（这是职责 A 的事）
- ❌ 不要省略 `[需负责人补全]` 或 `auto_inferred: true` 标记
- ❌ 不要把路径塞进功能点字段（两者是不同实体）
- ❌ 不要把跨端用例硬拆成单端功能点的简单加和

---

## 四、知识加载策略

| 层级 | 内容 | 加载策略 |
| --- | --- | --- |
| **本 skill 内置 references** | 转换准则、踩坑库、速查表、术语表、模板 | **始终全量加载**（skill 自包含） |
| 应用索引 + 元信息 | `knowledge/<domain>/index.md` + `metadata.json` | **始终加载** |
| 页面画像 | `knowledge/<domain>/profiles/<页面>.md` | **按需加载**（识别出涉及的页面后再读） |
| 交互图谱 | `knowledge/<domain>/graphs/<页面>.md` | **按需加载** |
| 大型业务背景库 | `knowledge/<domain>/experience/*.md` | **不强制加载**（仅在 references 信息不足时查阅） |

**优先级（冲突时）**：内置准则 > 源用例原文 > 大型业务背景库。

---

## 五、输出前强制校验

- [ ] 每条用例已识别类型并应用对应策略？
- [ ] 每条标题已做解构？
- [ ] 归属路径已自动提取归属树和 owner？
- [ ] 每条预期结果已做多验证点拆分？
- [ ] 跨端用例已生成 cross 功能点 + 跨平台引用？
- [ ] 所有 `auto_inferred` 字段给出推断依据？
- [ ] 主路径推荐给出推荐理由？
- [ ] 来源用例已挂回 `source_legacy_cases`？
- [ ] A 类 / B 类清单已完整落表，没有静默丢弃？

---

## 六、references 与 scripts

| 资源 | 内容 |
| --- | --- |
| `references/conversion-rules.md` | 转换准则（业务铁律，最高优先级） |
| `references/pitfalls.md` | 转换踩坑库（按严重度分级） |
| `references/quick-lookup.md` | 问题速查表 |
| `references/markdown-structure.md` | 目标 Markdown 输出结构 |
| `references/templates/` | 高频场景转换模板 |
| `references/feature-point-rules.md` | 功能点提炼规则 |
| `references/feature-point-example.md` | 功能点提炼完整示例 |
| `scripts/read_xlsx.py` | 读取 xlsx |
| `scripts/batch_convert.py` | 中间 JSON 批量构造（可选） |
| `scripts/generate_markdown.py` | 最终产物生成（唯一入口） |

> ⚠️ 示例数据：`knowledge/example-domain/terminology.md` 是示例领域的术语表，接自己的业务时替换。
