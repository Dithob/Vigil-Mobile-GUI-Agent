# 项目级 Skill 存放目录

这是 Vigil 项目的 **Skill 落盘位置**。随 git 提交，团队成员拉取后自动可见。

## 目录规范

```
.workbuddy/skills/
├── README.md                  # 本文件
├── MIGRATION-NOTES.md         # 迁移记录：来源、去品牌化范围、遗留项
└── <skill-name>/              # 一个 Skill 一个目录，kebab-case
    ├── SKILL.md               # 必需，入口文件
    ├── references/            # 可选，详细文档（按需加载，不占启动上下文）
    ├── templates/             # 可选，模板文件
    └── scripts/               # 可选，可执行脚本
```

## SKILL.md 格式

```markdown
---
name: vigil-script-authoring
description: 触发场景写清楚——「当用户需要为某个用例编写自动化脚本时使用」
---

# 正文：写给未来的 Agent 看的操作手册
```

**两条硬规则**

1. **`description` 写触发场景，不写功能简介**。它决定 Agent 何时加载这个 Skill，写成「这个 Skill 能做什么」会导致该加载时不加载、不该加载时乱加载。
2. **正文只写 Agent 推不出来的东西**：本项目的输出格式约定、踩过的坑、必须遵守的流程。通用常识不用写。

## 三级加载策略（省上下文）

| 内容 | 放哪 | 何时读 |
| --- | --- | --- |
| 触发条件 + 核心流程 | `SKILL.md` 正文 | 每次加载 Skill 时 |
| 详细规范、大段示例 | `references/*.md` | 流程走到需要时再读 |
| 可复用机械操作 | `scripts/*.py` | 直接执行，不进上下文 |

## 本项目的 6 个业务 Skill

按 Vigil 流水线组织，职责边界互斥。

| Skill | 阶段 | 职责 | 关键资产 |
| --- | --- | --- | --- |
| `vigil-case-generation` | ② 用例生成 | 需求 → 完整用例 | **C1/C2/C3 强度分级**、维度展开、知识检索优先级 |
| `vigil-script-authoring` | ③ 脚本生成 | 用例 → 可执行脚本 | **九条铁律**、三阶段工作流、`original_scenario` 锁定、探索预算与熔断 |
| `vigil-script-debugging` | ③ / ④ | 失败诊断修复 + 稳定性审查 + 视觉走查 | 三条铁律、四阶段调试、A~H 八类风险、L1~L4 定位可靠性 |
| `vigil-case-ingest` | ① 输入侧 | 存量用例接入 + 功能点提炼 | 四段产出结构、不可自动化清单不丢弃、功能点/路径图提炼 |
| `vigil-knowledge-curation` | ④ 执行与沉淀 | 经验沉淀与代码查询 | 两步语义检索、四类经验自动沉淀、沉淀准入门槛、三级代码证据链 |
| `vigil-impact-selection` | 额外能力 | 变更影响面选例 | 风险可解释口径、防漏筛安全阀、证据等级 L1~L4 |

外加 1 个占位：

| Skill | 职责 | 状态 |
| --- | --- | --- |
| `vigil-platform-adapter` | 平台与外部系统适配（用例平台 / CI / 日志 / 覆盖分析） | **占位骨架**，契约已定，实现待接 |

## 决策流：用户说了什么 → 加载哪个 Skill

```
「根据需求写用例」             → vigil-case-generation
「把用例写成脚本」             → vigil-script-authoring
「脚本跑不通 / 帮我看看稳定性」 → vigil-script-debugging
「xlsx 用例转一下格式」        → vigil-case-ingest
「有没有现成的公共方法」       → vigil-knowledge-curation
「这个 MR 该跑哪些用例」       → vigil-impact-selection
「同步到平台 / 触发流水线」    → vigil-platform-adapter
```

## 架构铁律（所有 Skill 共同遵守）

| 铁律 | 内容 |
| --- | --- |
| 依赖方向 | `cli → 业务 skill → llm/device → config/mcp`，只能向下 |
| LLM 出口唯一 | 任何 Skill 都不许直接调厂商 SDK，必须走 `vigil.llm` |
| 设备出口唯一 | 不许绕过 MCP 直连 adb，必须走 `vigil-device-bridge` |
| 凭据不进仓库 | 平台 token 一律从环境变量读，配置用 `${VAR}` 占位 |
| 降级必须显式 | 工具不可用时明说，不许静默走低质量路径 |

## 用户级 Skill 的区别

`~/.workbuddy/skills/` 是**用户级**，仅本人可见、跨项目生效。判断标准：

- 和「移动端 UI 测试」「Vigil 的产物格式」强相关 → 放本项目
- 纯个人通用习惯（如某类文档排版偏好）→ 放用户级

## 相关

- 迁移来源与遗留项：`MIGRATION-NOTES.md`
- 经验库落盘规范：`knowledge/README.md`
- 附带的示例领域数据：`knowledge/example-domain/README.md`
