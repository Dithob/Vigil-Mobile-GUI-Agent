# Vigil — AI 辅助移动端 UI 测试框架

> 输入「沉淀经验 + 初步测试需求」→ 产出「完整测试用例」→ 产出「可执行自动化脚本」。

当前状态：**P0 + P1 已完成**（`config` / `device` / `llm` / `cli` 可跑通并有单测；
`perception` 感知层与 `locator` L0–L5 定位证据链已实现，含 ADB 驱动的三级/两级降级链；
`runtime` / `orchestration` / 平台层待实现，见 `src/vigil/README.md` 的实现顺序）。

- 技术栈：Python 3.11+ / Android 优先 / uiautomator2 / OpenAI 兼容 LLM 接口
- 流水线三阶段：`知识注入` → `用例生成` → `脚本生成`
- **主导模式可切换**：`pipeline.decider: llm | agent`（程序内决策 / Agent 经 MCP 回写决策，共用同一内核）
- **用例事实源是 `case.py`**：`outputs/cases/*.json` 只是 `vigil cases export` 的只读视图
- Agent 扩展点：项目级 Skill（`.workbuddy/skills/`）+ MCP Server（`configs/mcp.servers.json`）

---

## 一、目录结构

```
Vigil-Mobile-GUI-Agent/
├── .env.example                 # 环境变量模板（LLM Key / 设备序列号）
├── .gitignore
├── pyproject.toml               # 依赖、CLI 入口、ruff/pytest 配置
├── README.md
│
├── .workbuddy/                  # ★ WorkBuddy 项目级数据（随仓库提交，团队共享）
│   ├── skills/                  #   ★★ 项目级 Skill 落盘位置（每个 Skill 一个子目录）
│   └── memory/                  #   本地工作日志（已 gitignore，不提交）
│
├── configs/                     # ★ 配置中心
│   ├── default.yaml             #   主配置：流水线开关、路径、并发、重试
│   ├── llm.providers.yaml       #   LLM 厂商预设（base_url / model 映射表）
│   ├── device.yaml              #   Android 设备与 uiautomator2 参数
│   └── mcp.servers.json         #   ★★ MCP Server 注册表（唯一事实源）
│
├── mcp/                         # ★ 自研 MCP Server 源码
│   ├── servers/device-bridge/   #   设备控制：启停 App、点击、滑动、输入
│   ├── servers/ui-inspector/    #   UI 树 / 截图 / 控件定位信息采集
│   └── servers/artifact-store/  #   用例与脚本产物读写、版本归档
│
├── knowledge/                   # ★ 经验沉淀库（喂给 LLM 的领域上下文）
│   ├── guidelines/              #   测试设计准则：等价类、边界值、正交表
│   ├── patterns/                #   页面对象 / 组件交互模式（页面画像与交互图谱）
│   ├── cases/                   #   历史优质用例（Few-shot 素材）
│   ├── incidents/               #   历史缺陷与线上事故 → 回归经验
│   ├── specs/                   #   ★ 页面知识图谱（YAML 节点 + JSONL 边，Phase 3）
│   ├── same-origin/             #   同源源码索引快照（Phase 3）
│   └── example-domain/     #   示例域素材（含真实内部数据，已 gitignore）
│
├── inputs/                      # 测试需求输入
│   └── samples/                 #   需求样例，标明期望的输入格式
│
├── outputs/                     # 产物（可 gitignore，按需保留基线）
│   ├── cases/                   #   完整测试用例（JSON / YAML）
│   ├── scripts/                 #   生成的自动化脚本
│   └── reports/                 #   执行报告
│
├── templates/                   # 代码生成模板（Jinja2）
│   ├── uiautomator2/            #   u2 脚本骨架
│   └── pytest/                  #   pytest 用例骨架
│
├── src/vigil/                   # 主包（分层与依赖铁律见 src/vigil/README.md）
│   ├── cli.py                   #   命令行入口
│   ├── config/                  #   配置加载与校验（含跨文件冲突检测）
│   ├── llm/                     #   LLM 抽象层（OpenAI 兼容）
│   ├── knowledge/               #   经验库与页面图谱
│   ├── cases/                   #   用例建模、生成、去重
│   ├── scripts/                 #   用例 lint、骨架渲染、只读导出
│   ├── orchestration/           #   用例选择、清单合并、设备池 → pytest
│   ├── decider/                 #   决策层（llm | agent 双实现）
│   ├── device/                  #   驱动抽象 + 工厂（dummy / adb / iOS / 云真机）
│   ├── perception/              #   截图 / UI 树 / OCR / 模板 / 视觉后端
│   ├── locator/                 #   L0–L5 定位证据链（显式降级、可追踪、自进化）
│   ├── runtime/                 #   ctx：步骤 / 采集 / 断言 / 证据包
│   ├── runner/                  #   执行引擎与探索止损预算
│   ├── mcp/                     #   工具 schema（MCP 门面在仓库根 mcp/servers/）
│   └── report/                  #   报告渲染
│
├── platform/                    # ★ 平台最小版（独立包：FastAPI + MySQL + Vue 3，Phase 6）
├── assets/                      #   冻结版本 APK 归档（已 gitignore）
│
├── tests/                       # unit / integration
└── docs/
    └── architecture.md          # 分层设计与数据流
```

---

## 二、Skill 与 MCP 放哪里（重点）

### 2.1 Skill 落盘位置

WorkBuddy 支持两级 Skill，**本项目走项目级**，让测试经验随仓库走、团队共享：

| 级别 | 路径 | 生效范围 | 本项目用途 |
| --- | --- | --- | --- |
| **项目级** ✅ | `{workspace}/.workbuddy/skills/<skill-name>/SKILL.md` | 当前仓库，随 git 共享 | 用例生成、脚本生成、经验沉淀等业务 Skill |
| 用户级 | `~/.workbuddy/skills/<skill-name>/SKILL.md` | 全项目，仅本人 | 与具体项目无关的通用 Skill |

**目录约定**：一个 Skill 一个子目录，目录下**必须**有 `SKILL.md`，可附带 `references/`、`scripts/`、`assets/`。

**SKILL.md 最小格式**：

```markdown
---
name: requirement-to-cases
description: 触发条件写清楚——「当用户提供初步测试需求并希望扩展为完整测试用例时使用」
---

# 正文：写给未来的 Agent 看的操作手册
```

> `description` 决定 Agent 何时加载这个 Skill，必须写明**触发场景**，而不是功能简介。

已预置的 7 个项目级 Skill（正文完整可沿用，部分引用待随实现同步修正）：

| Skill | 阶段 | 职责 |
| --- | --- | --- |
| `.workbuddy/skills/vigil-case-ingest/` | ① 输入侧 | 存量用例接入 + 反向提炼功能点与路径图 |
| `.workbuddy/skills/vigil-case-generation/` | ② 用例生成 | 需求 → 完整用例（C1/C2/C3 强度分级） |
| `.workbuddy/skills/vigil-script-authoring/` | ③ 脚本生成 | 用例 → uiautomator2 + pytest 脚本（九条铁律） |
| `.workbuddy/skills/vigil-script-debugging/` | ③/④ | 四阶段调试、A~H 八类风险、定位可靠性分级 |
| `.workbuddy/skills/vigil-knowledge-curation/` | ④ 沉淀 | 经验与公共方法的检索、沉淀、治理 |
| `.workbuddy/skills/vigil-impact-selection/` | 附加 | 基于 diff 的可解释风险用例筛选 |
| `.workbuddy/skills/vigil-platform-adapter/` | — | 平台/外部系统适配契约（占位：契约已写、实现待接） |

### 2.2 MCP 落盘位置

WorkBuddy **目前只有用户级 MCP 配置文件 `~/.workbuddy/mcp.json`**，没有项目级配置。因此本项目采用「**项目内声明 + 全局内生效**」双轨：

| 角色 | 路径 | 是否提交 |
| --- | --- | --- |
| **唯一事实源** | `configs/mcp.servers.json` | ✅ 提交，团队 review |
| **实际生效** | `~/.workbuddy/mcp.json` 的 `mcpServers` 字段 | ❌ 机器本地，含密钥 |
| Server 源码 | `mcp/servers/<name>/` | ✅ 提交 |

**部署流程**：把 `configs/mcp.servers.json` 里 `mcpServers` 的内容**合并**（不要覆盖）进 `~/.workbuddy/mcp.json`，然后回到 WorkBuddy「连接器管理」页找到新 Server → 点「信任」启用。

> ⚠️ 两个注意点：
> 1. 合并，不是覆盖 —— `~/.workbuddy/mcp.json` 里可能已有邮箱等其它 Server。
> 2. 密钥走 `.env` 注入，**不要**硬编码进 `configs/mcp.servers.json`（该文件会提交进 git）。文件里用 `${VAR}` 占位。

---

## 三、快速开始

```bash
# 1. 创建虚拟环境（推荐 3.11+）
python -m venv .venv
.venv/Scripts/activate        # Windows
# source .venv/bin/activate   # macOS / Linux

# 2. 安装依赖
pip install -e ".[dev]"

# 3. 准备环境变量
cp .env.example .env          # 然后填入 LLM_API_KEY

# 4. 验证设备连通（需已装 adb 并连上设备）
adb devices
```

命令已就位。除 `doctor` / `version` 外均为**显式未实现**（退出码 2 并打印计划阶段，不做假成功）：

```bash
vigil doctor                                # 自检：配置解析 / 路径 / 驱动
vigil cases generate -i inputs/xxx.md       # 需求 → 用例骨架          （Phase 4）
vigil cases export --json -i xxx/case.py    # 用例 → 只读 JSON 视图     （Phase 3）
vigil scripts lint -i xxx/case.py           # 静态检查（不通过即阻塞）  （Phase 3）
vigil scripts debug -i xxx/case.py --step 2 # 单步调试                 （Phase 4）
vigil knowledge index                       # 经验库索引               （Phase 3）
vigil knowledge spec --command path         # 页面图谱路径规划          （Phase 3）
vigil run -i xxx/case.py --driver dummy     # 执行用例                 （Phase 2）
```

> ⚠️ 若 `pip install` 报 `No matching distribution found for setuptools`，说明本机 pip 指数用的是
> **明文 HTTP 镜像**（会被环境拦截）。改用 HTTPS 索引即可：
>
> ```bash
> pip install --index-url https://pypi.org/simple/ -e ".[dev]"
> ```

---

## 四、下一步

1. 填 `configs/default.yaml` 与 `configs/device.yaml` 的实际参数
2. 实现 `src/vigil/llm/`（OpenAI 兼容客户端）—— 这是三阶段流水线的公共依赖
3. 把存量测试经验按 `knowledge/` 的四类目录归位
4. 逐个把占位 Skill 的正文补完

设计细节见 [`docs/architecture.md`](docs/architecture.md)。
