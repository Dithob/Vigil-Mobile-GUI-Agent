"""决策层（Phase 2）：双模式主导的切换点。

``Decider.next_action(ctx) -> Action | None`` 是唯一的决策接口，两个实现：

- ``LLMDecider``：程序内决策，组装 ``ctx`` 摘要 → ``vigil.llm`` → 结构化 ``Action``；
- ``AgentDecider``：把 ``ctx`` 交给外部 Agent（Skill 提示词驱动），
  动作经 MCP ``submit_action`` 回写队列。

由配置项 ``pipeline.decider``（``llm`` | ``agent``）选择，内核不感知差异。
"""
