# src/vigil — 主包分层说明

> 每个子目录都必须有 `__init__.py`，否则 `pip install -e .` 找不到包。
> 本文件是**依赖方向的唯一事实源**：改结构先改这里。

## 模块职责

| 模块 | 职责 | 依赖 | 不该做什么 |
| --- | --- | --- | --- |
| `cli.py` | typer 命令行入口，参数解析、调用流水线、渲染输出 | 全部 | 不放业务逻辑 |
| `config/` | 加载 `configs/*.yaml` + `.env`，`${VAR}` 插值、pydantic 校验、跨文件冲突检测 | pydantic | 不硬编码默认值以外的业务参数 |
| `llm/` | LLM 抽象层：`LLMProvider` 协议 + OpenAI 兼容实现 + 结构化输出校验重试 | openai | **其它模块一律不许直接 import openai** |
| `knowledge/` | 经验库与图谱：加载、索引、检索、沉淀 | config | 不做用例设计 |
| `cases/` | 用例数据模型、生成编排、去重、覆盖度自检 | llm, knowledge | 不碰设备 |
| `scripts/` | 用例静态检查（lint）、骨架渲染、只读导出、AST 元数据扫描 | templates | 不直接执行脚本 |
| `orchestration/` | 用例选择、清单合并、簇聚类、设备/账号池、对接 pytest | runner, cases | **不 import 用例模块**（只做 AST 扫描） |
| `decider/` | 决策层：`Decider.next_action(ctx) -> Action`，`llm` / `agent` 双实现 | llm, runtime | 不直接操作设备（走 runtime） |
| `device/` | 驱动抽象 + 工厂：dummy / adb / iOS / 云真机，统一原语 | - | 不许直连 adb（必须走驱动实现） |
| `perception/` | 感知：截图、UI 树解析、OCR、模板匹配、图标与视觉后端 | device | 不决定"点哪里"（那是 locator 的事） |
| `locator/` | 定位：L0–L5 五级证据源、链式构造、策略追踪、命中率自进化 | perception | **不做隐式降级**（降级由用例用 `or_*` 显式串） |
| `runtime/` | 运行时 `ctx`：原子步骤、采集、硬软断言、证据包、健康档案 | locator, device | 不含业务断言内容 |
| `runner/` | 用例加载与执行编排、失败重试、探索止损预算 | runtime, decider | 不生成用例 |
| `mcp/` | 工具 schema 注册表 + 测试用 stdio 客户端 | 无（见下方说明） | 不含业务工具实现（那些在仓库根的 `mcp/servers/`） |
| `report/` | 执行报告渲染（HTML / Markdown） | runner 产物 | 不含断言逻辑 |

## 依赖方向铁律

```
cli / platform（独立进程，只 subprocess 拉起 cli）
 └─▶ cases / scripts / knowledge / orchestration      业务 + 编排
      └─▶ decider(llm | agent)                         决策（可切换）
           └─▶ runtime → locator → perception → device  核心层
                └─▶ config                              基础设施

门面（依赖方向相反）：mcp/servers/* ──import──▶ device / perception / locator / runtime / knowledge / cases
```

**只能向下依赖，不许反向，不许同级横向依赖。** 具体收益：

- 换 LLM 厂商 → 只改 `llm/` + `configs/llm.providers.yaml`
- 加 iOS 支持 → 只改 `device/`（加一个驱动实现）
- 换测试框架（pytest → unittest）→ 只改 `orchestration/pytest_bridge.py` + `templates/`

### 两处与初版相反的约定（务必看清）

1. **`mcp/` 不再被 `device/` 依赖，而是反过来。** MCP 是内核的**第二个门面**：
   `mcp/servers/*/server.py` 反向 `import vigil.*`，让同一份内核实现同时服务
   「框架进程内调用」与「外部 Agent 经 MCP 调用」两个消费者。
   若每步设备操作都拉起 MCP 子进程，性能与调试都不可接受。
2. **`llm/` 不再是三阶段流水线的主力生成器。** 双模式主导下，模型只出现在三处：
   `LLMDecider`、视觉后端、失败修复；`agent` 模式下决策在 Agent 侧。

**平台层在仓库根的 `platform/`，不进本包。** 后端只允许 `import vigil.config`，
执行一律 `subprocess` 拉起 `vigil run`（复刻「平台不执行用例」的边界）。

## 关键设计决策

| 决策 | 选择 | 理由 |
| --- | --- | --- |
| 用例事实源 | `case.py`（元数据内嵌） | Agent 在真机上的探索成果就地沉淀；`outputs/cases/*.json` 只是只读导出视图 |
| 编排者 | 可切换：`pipeline.decider: llm \| agent` | 内核提供进程内 API + MCP 门面，两种编排者共用一套内核 |
| 设备能力 | 驱动抽象 + 工厂 | 一份实现服务「框架调用」与「Agent 对话驱动」两个消费者 |
| 定位 | 五级证据源 + 显式降级 | 定位是这套系统复杂度的大头，必须可解释、可追踪、可自进化 |
| 配置 | yaml + `${VAR}` 插值 + 跨文件一致性校验 | 同一事实只存一处；重复项不一致直接报错，不静默取值 |

## 实现顺序（与复刻计划 P0–P6 对齐）

1. **P0 地基**：`config/` → `device/`（驱动抽象 + dummy）→ `llm/` → `cli.py`
2. **P1 核心层①**：`device/`（adb 驱动）+ `perception/` + `locator/`
3. **P2 核心层②**：`runtime/` + `decider/` + `runner/` + `report/`
4. **P3 知识层**：`knowledge/` + `scripts/`（lint / 骨架 / 只读导出）+ `cases/`
5. **P4 双模式收口**：`mcp/` + `mcp/servers/*` + 生成链路
6. **P5 编排层**：`orchestration/` + 批跑
7. **P6 平台最小版**：`platform/`（独立包）

先把链路跑通，再补健壮性。每一阶段都必须做到「无真机也能跑单测」。
