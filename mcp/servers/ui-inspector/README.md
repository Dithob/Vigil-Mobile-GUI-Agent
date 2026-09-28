# vigil-ui-inspector

UI 采集 MCP Server。为「用例 → 脚本」阶段提供**真实控件定位信息**，解决 LLM 凭空编造选择器的问题。

> 状态：**占位**，`server.py` 待实现。

## 规划的工具签名

| Tool | 入参 | 出参 | 用途 |
| --- | --- | --- | --- |
| `dump_hierarchy` | `serial?, compress?` | `{tree}` | 导出当前页面控件树 |
| `screenshot` | `serial?` | `{path, width, height}` | 截图并落盘 `outputs/reports/` |
| `resolve_locator` | `text?`, `resource_id?`, `desc?` | `[{by, value, bounds, confidence}]` | 给定线索反查可用定位符及其优先级 |
| `list_clickable` | `serial?` | `[{text, resource_id, desc, bounds}]` | 列出当前页所有可点击元素，供 Agent 挑选 |
| `wait_for_ui` | `text?, resource_id?, timeout` | `{found, elapsed}` | 等待页面到达稳定态 |

## 关键设计点

- **选择器必须是采集到的，不能是猜的**。生成脚本时若控件树里存在 `resourceId`，就绝不允许退化成 `xpath` 或坐标。
- `resolve_locator` 返回**候选列表 + 置信度**，而不是单一答案 —— 让调用方（LLM 或框架）按 `configs/device.yaml → locator_priority` 自主裁剪。
- 控件树体积很大，`compress: true` 时只保留可交互节点 + 有文本的节点，避免撑爆上下文。

## 启动

```bash
python mcp/servers/ui-inspector/server.py
```

## 待定事项

- WebView / 小程序容器内控件采集方案（原生 hierarchy 抓不到，需考虑 devtools 协议）
- 控件树压缩后的信息损失评估：剪枝会不会把关键定位符剪掉
