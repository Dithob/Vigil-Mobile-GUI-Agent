"""MCP 侧：工具 schema 注册表 + 测试用 stdio 客户端。

**注意依赖方向**（与脚手架初版相反）：``device/`` **不**依赖本模块。
MCP 是内核的**第二个门面**——``mcp/servers/*/server.py`` 反向 ``import vigil.*``，
让同一份内核实现同时服务「框架进程内调用」与「外部 Agent 经 MCP 调用」两个消费者。
本模块只放 schema（``registry.py``）与测试用客户端（``client.py``），不含业务实现。
"""
