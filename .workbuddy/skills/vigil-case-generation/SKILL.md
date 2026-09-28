---
name: vigil-case-generation
description: 从测试需求生成完整测试用例。当用户提供需求链接、PRD、需求文档、需求描述或一句话功能说明，要求「写用例」「生成测试用例」「补全用例」「按强度分级出用例」时使用。输出按 C1/C2/C3 三个测试强度分级的完整用例，覆盖等价类、边界值、异常流、中断、权限、兼容性等测试设计维度。触发关键词：生成测试用例、写用例、C1用例、C2用例、C3用例、自测用例、根据需求写测试、需求转用例、用例补全、覆盖度查漏。不适用于：把已有用例转格式（用 vigil-case-ingest）、把用例写成脚本（用 vigil-script-authoring）。
---

# vigil-case-generation — 需求 → 完整用例

> **核心命题**：移动端 UI 测试的瓶颈不在「写脚本」，而在「想全用例」。
> 本 skill 的职责是把**粗略需求**扩展成**覆盖完整的用例集**，并在扩展过程中显式标注每个用例的来源依据与置信度。

---

## 一、两种输出模式

| 模式 | 触发 | 输出 |
| --- | --- | --- |
| **直接调用** | 用户直接对话 | 完整 Markdown 文档（含目录、附录、排版） |
| **被外部智能体调起** | 上下文含调度指令（「调起 skill」「作为子技能」） | **跳过 Markdown 排版**，结构化文本直接回传给调用方 |

> 判断依据：看当前上下文里是否有外部智能体的调度指令。被调起时不要自作主张排版，调用方要的是数据不是文档。

---

## 二、C1 / C2 / C3 强度分级

这是本 skill 最核心的产出结构。同一份需求生成三个强度，服务不同读者。

| 级别 | 名称 | 目标 | 读者 | 覆盖要求 |
| --- | --- | --- | --- | --- |
| **C1** | 能力测试 | 确认「这个功能能不能用」 | **研发必测** | 主流程 + 关键分支。一条用例对应一个明确能力点 |
| **C2** | 功能测试 | 确认「功能在正常范围内都对」 | 测试 | C1 + 等价类 + 边界值 + 常见异常流 |
| **C3** | 复合测试 | 确认「在真实世界的恶劣条件下也对」 | 测试 | C2 + 中断 + 权限 + 弱网 + 兼容性 + 并发交互 |

**分级原则**

- 级别不是「重要性」，是「**验证深度**」。C1 用例不该因为「重要」而写得比 C2 复杂
- 高一级必须**包含**低一级的用例，不是另起一套
- 每条用例必须标 `level`，没标的视为不合格产出

---

## 三、工作流

### Step 0：输入识别与环境检查

**先判断输入形态**，走不同路径：

| 输入 | 处理 |
| --- | --- |
| 需求平台链接（需求平台 / Jira / 内部需求系统） | 调 `vigil-platform-adapter` 拉详情；失败则要求用户粘贴文本 |
| 需求文档 / PRD（md / docx / pdf） | 直接解析 |
| 一句话描述 | 直接进入 Step 2，但**必须先向用户确认关键歧义** |
| Figma 设计稿链接 | 若设计稿 MCP 可用则读取；否则降级为文本推理并告知用户 |

> ⚠️ **降级必须显式**：任何工具不可用时要明说「XX 不可用，降级为 XX」，不要静默用低质量路径产出。

### Step 1：解析需求

提取结构化信息：

```
功能点    这个需求新增/修改了哪些能力
角色      谁会用到，权限差异是什么
前置条件  走通主流程需要什么状态
预期结果  每个功能点的可观测结果
约束      超时时间、分页大小、字数上限、开关依赖
受影响面  改了哪些已有页面/流程（回归范围）
```

**歧义必须提问**：如果需求里出现「可选/支持/尽量/优化」这类模糊词，且影响用例设计，**先问清楚再写**，不要猜。

### Step 2：知识检索

按优先级查经验库（详见 `references/knowledge-priority.md`）：

```
vigil skill 内置 references（铁律、模板，最高优先级）
    >
knowledge/guidelines/    测试设计准则
knowledge/patterns/      页面对象与交互模式
knowledge/incidents/     历史缺陷 → 回归经验
knowledge/cases/         历史优质用例（Few-shot 素材）
    >
需求原文
    >
knowledge/<domain>/      领域知识（页面画像、交互图谱），按需查阅
```

> **冲突裁定**：内置准则 > 需求原文 > 领域知识背景。领域知识只作背景参考，不覆盖准则。

### Step 3：维度展开

按 `configs/default.yaml → pipeline.case_generation.dimensions` 逐维度派生：

| 维度 | 展开方法 |
| --- | --- |
| `happy_path` | 需求主流程，串行步骤 |
| `equivalence_class` | 输入域划分等价类，每类取代表值 |
| `boundary_value` | 每个数值/长度边界的 ±1、0、最大值、超限 |
| `exception_flow` | 错误输入、服务异常、错误提示与恢复路径 |
| `interrupt` | 来电、切后台、杀进程、锁屏后恢复 |
| `permission` | 授权 / 拒绝 / 拒绝后不再询问 / 中途撤销 |
| `compatibility` | 按 `configs/device.yaml → compatibility_matrix` 裁剪 |
| `performance_smoke` | 启动耗时、首屏渲染、长列表滑动流畅度冒烟 |

**维度自检**：每个维度都要有产出。某维度确实不适用时，**显式写「不适用 + 原因」**，不要留空。

### Step 4：去重与合并

前置条件相同 + 操作相同 + 预期相同 → 合并，保留更高 level 的那条，来源需求累加。

### Step 5：覆盖度自检

```
□ 每条用例都有 level / dimension / priority / source_requirement？
□ 每个 dimension 都有产出，或有「不适用」说明？
□ C2 ⊇ C1，C3 ⊇ C2？
□ 所有 Then 都来自需求或经验库，没有凭空发明？
□ 需求里的每个功能点至少有 1 条 C1 用例？
□ 低于 min_cases_per_requirement 的需求已触发二次扩展？
```

### Step 6：产出

写入 `outputs/cases/<module>.json`，字段契约见 `docs/architecture.md`。

---

## 四、必填字段

```jsonc
{
  "id": "SEARCH-001",
  "title": "空关键词搜索展示提示",
  "level": "C1",                          // C1 | C2 | C3
  "dimension": "boundary_value",          // 见 default.yaml → dimensions
  "priority": "P1",
  "preconditions": ["已进入搜索页"],
  "steps":  [{ "action": "input", "target": "搜索框", "value": "" }],
  "expected": ["展示『请输入关键词』提示", "不发起网络请求"],
  "source_requirement": "约束：空关键词",   // ⭐ 不可省
  "confidence": 0.85
}
```

> **`source_requirement` 是硬要求**：用例被质疑时必须能立刻回溯到需求哪一句。写不出来的用例说明是凭空编的，应删掉。

---

## 五、references 索引

| 文档 | 内容 |
| --- | --- |
| `references/knowledge-priority.md` | 知识检索优先级与冲突裁定 |
| `references/test-patterns.md` | 各维度的用例设计套路与示例 |
| `references/output-schema.md` | 输出数据结构与校验规则 |
| `references/figma-analysis.md` | 设计稿分析流程（可选，需设计稿 MCP） |
| `references/pitfalls.md` | 生成用例的常见失误 |

## 六、与其他 skill 的边界

| 场景 | 用哪个 |
| --- | --- |
| 需求 → 用例 | **本 skill** |
| 已有用例 → 规范化格式 | `vigil-case-ingest` |
| 存量用例 → 反向提炼功能点（冷启动） | `vigil-case-ingest` |
| 用例 → 可执行脚本 | `vigil-script-authoring` |
| 用例在平台上的覆盖情况核查 | `vigil-platform-adapter` |

## 七、示例域说明

`knowledge/example-domain/` 是随项目附带的**示例领域数据**（来自一个真实的移动地图 App），用途是：

1. 验证 Vigil 端到端链路的真实样本
2. 演示「领域知识该怎么组织」

**它不是本项目的一部分**，接自己的业务时替换为 `knowledge/<你的 domain>/`。引用示例域数据时必须在产出中标注来源，避免把示例当结论。
