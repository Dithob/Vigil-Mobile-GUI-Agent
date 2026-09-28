---
name: vigil-knowledge-curation
description: 被测应用（被测应用）业务逻辑与代码联动查询 skill。基于 代码仓库服务, 知识库, codebase_search 三级工具链，从代码仓库定位到源码验证再到本地用例关联。触发关键词：查被测应用业务逻辑、查源码实现、验证登录检查、查Apollo配置、查Hippy模块、查跳转入口、被测应用代码怎么实现的、这个功能在哪个repo、代码证据。
---

# 被测应用业务查询 skill

基于 **代码仓库服务（主力）+ 知识库（辅助）+ codebase_search（本地关联）** 的工具链，
高效查询被测应用 Android 项目的业务逻辑实现。

## 何时使用

当用户询问以下场景时触发：
- XX 功能在哪个 repo/类里实现的
- XX 入口有没有登录检查
- XX Apollo 配置默认值是什么
- 这个 Hippy 模块需要登录吗
- 帮我找 XX 的源码证据
- case_xxx 为什么不稳定

## 核心原则：代码仓库服务 优先，知识库 为辅助降级

**代码仓库服务 search_project_code 是最可靠的工具**。大部分查询 代码仓库服务 就够了，不需要调 知识库。

## 工作流

### Level 1：代码仓库服务 定位 + 查代码（主力）

**第1步**：如果不知道 repo，先搜项目名：
```
mcp_call_tool(serverName="代码仓库服务", toolName="search_projects", arguments={"search": "关键词"})
```

常用映射（详见 `knowledge/example-domain/repo-list/repo-mapping.md`）：
- MapAppLauncher(id=80287)：首页/启动/Apollo/MapApi/Hippy管理
- MapAppRoute(id=63570)：路线多方案页
- TencentNav(id=63572)：导航/小结页/巡航
- MapAppBus(id=63568)：实时公交
- MapBusiness(id=63569)：UGC反馈
- MapAppFramework(id=63571)：框架层/主题

**第2步**：搜代码：
```
mcp_call_tool(serverName="代码仓库服务", toolName="search_project_code", arguments={"project_id": "id", "search": "关键函数名或字符串"})
```

### Level 2：知识库 辅助查代码上下文（仅在 代码仓库服务 不够时）

**仅在以下情况调用**：
1. 代码仓库服务 搜到文件但只返回一行，需要看完整函数体
2. 需要跨多个 repo 联合搜索

调用方式（**不传 search_domain，不传 data_type**，只传必需的三个参数）：
```
mcp_call_tool(
  serverName="知识库",
  toolName="knowledgebase_search",
  arguments={
    "query": "简短英文问题",
    "keyword": "分号;分隔;关键词",
    "knowledge_uuid": "<HEX>"
  }
)
```

**关键约束**：
- query 和 keyword 用简短英文（5个词以内），不要中文长句
- **不要传 search_domain**——实际可用的 domain 名不透明，传错会导致调用失败
- **不要传 data_type**——默认搜索所有类型更可靠
- 如果调用失败，立即降级回 代码仓库服务 搜更多代码
- iOS 查 knowledge_uuid="<HEX>"

### Level 3：codebase_search 关联本地用例

```
codebase_search(query="用例名或业务场景", path=".../outputs/")
```

## 常见查询模板

### 查询 Apollo 配置

```
Level 1: 代码仓库服务 search_project_code(80287, "配置key名")
→ 看 getBoolean/getString 第二个参数 = 默认值
→ 通常 Level 1 就能出结果，不需要 Level 2
```

### 查询登录检查

```
Level 1: 代码仓库服务 search_project_code(repo_id, "hasLogin|AccountManager")
→ 搜到调用 → 需要登录；搜不到 → 不需要登录
```

### 查询 Hippy 模块

```
Level 1: 代码仓库服务 search_project_code(80287, "checkHippyLogin|模块名")
→ 看是否 Apollo 动态白名单
```

## 输出格式

```markdown
| 步骤 | 工具 | 输入 | 输出 |
|:--:|------|------|------|
| 1 | 代码仓库服务 search_projects | 关键词 | repo名, id |
| 2 | 代码仓库服务 search_project_code | repo_id, 搜索词 | 文件名:行号, 代码片段 |
```

末尾附简洁结论。

## 注意事项

1. **代码仓库服务 是主力**：大部分问题 代码仓库服务 搜代码就能回答，不要习惯性调 知识库
2. **知识库 是辅助**：仅在 代码仓库服务 不够时尝试，且不传 search_domain 和 data_type
3. **MCP 参数简洁**：query/keyword 短英文，避免 JSON 解析失败
4. **每次只调一个 MCP**：顺序执行不并行
5. **代码仓库服务 搜不到缩短关键词**：短词命中率更高
