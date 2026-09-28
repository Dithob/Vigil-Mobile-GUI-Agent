# MCP Server 目录

存放 Vigil 自研的 MCP Server 源码。**声明**在 `configs/mcp.servers.json`（提交），**生效**在 `~/.workbuddy/mcp.json`（本地）。

## 为什么会有「声明」和「生效」两份

WorkBuddy 目前只支持**用户级** MCP 配置 `~/.workbuddy/mcp.json`，没有项目级配置文件。如果直接把 Server 配到全局，会出现两个问题：

1. 换台机器、换个同事，得口头传达配置 —— 不可复现
2. 配置里混着密钥，没法进 git

所以本项目把配置拆成两份：

```
configs/mcp.servers.json          ← 唯一事实源，进 git，可 review、可 diff
        │  手工合并（不是覆盖！）
        ▼
~/.workbuddy/mcp.json             ← 机器本地实际生效，含密钥，不进 git
```

## 部署步骤

1. 打开 `~/.workbuddy/mcp.json`（不存在就新建）
2. 把 `configs/mcp.servers.json` 里 `mcpServers` 的**每个 key 合并进去**，保留文件里原有的其它 Server
3. 密钥不要写死 —— 配置文件里用 `${VAR}` 占位，真实值放 `.env` 或系统环境变量
4. 回到 WorkBuddy → 连接器管理 → 找到新 Server → 点「信任」→ 启用

> ⚠️ 配置写完后 WorkBuddy **不会自动加载**，必须去连接器管理页手动点「信任」。
> ⚠️ 项目路径若变更，`configs/mcp.servers.json` 里的绝对路径要同步改。

## 规划的 Server

| Server | 目录 | 提供的能力 | 状态 |
| --- | --- | --- | --- |
| `vigil-device-bridge` | `servers/device-bridge/` | 启停 App、点击/滑动/输入、拉起调试桥 | 占位 |
| `vigil-ui-inspector` | `servers/ui-inspector/` | 导出控件树、截图、控件定位候选 | 占位 |
| `vigil-artifact-store` | `servers/artifact-store/` | 读写 `outputs/` 产物、归档版本 | 占位 |

## 每个 Server 的目录规范

```
servers/<name>/
├── README.md       # 能力清单 + 工具签名 + 启动方式
├── server.py       # 入口（configs/mcp.servers.json 里的 args 指向它）
└── requirements.txt
```

## 为什么用 MCP 而不是直接写进 Python 代码

设备控制和 UI 采集这类能力，**Agent 也需要在对话中直接调用**（比如「帮我在真机上复现一下这个用例」）。做成 MCP 后，这套能力同时服务两个消费者：

- **框架自身**：`src/vigil/device/` 通过 MCP 客户端调用，不必重复实现
- **Agent 交互**：你在 WorkBuddy 里直接用自然语言驱动真机

一份实现，两种用法。
