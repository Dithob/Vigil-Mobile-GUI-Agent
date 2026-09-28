# vigil-artifact-store

产物存取 MCP Server。管理 `outputs/` 下的用例与脚本，提供版本归档与结果回写。

> 状态：**占位**，`server.py` 待实现。

## 规划的工具签名

| Tool | 入参 | 出参 | 用途 |
| --- | --- | --- | --- |
| `write_cases` | `module, cases[]` | `{path, count}` | 落盘用例到 `outputs/cases/` |
| `read_cases` | `module?` | `{cases[]}` | 读取用例 |
| `write_script` | `module, filename, code` | `{path}` | 落盘脚本，写前跑 lint |
| `archive` | `run_id, note?` | `{archive_path}` | 归档一轮产物（用例+脚本+报告） |
| `append_result` | `case_id, status, evidence?` | `{ok}` | 回写执行结果 |
| `diff_runs` | `run_a, run_b` | `{added[], removed[], changed[]}` | 对比两轮产物差异 |

## 为什么单独抽一个 Server

产物读写看似简单，但这个项目里有两个复杂点值得收口：

1. **写前校验**。`write_script` 必须先跑 lint，把「生成了坏脚本」挡在落盘之前，而不是等执行时才炸。
2. **归档语义**。用例是会被反复迭代的资产，需要「一轮一归档」而非原地覆盖，否则无法回答「上一版哪条用例被删了」。

## 启动

```bash
python mcp/servers/artifact-store/server.py
```

环境变量 `VIGIL_WORKSPACE` 指定项目根目录，缺省取当前工作目录。
