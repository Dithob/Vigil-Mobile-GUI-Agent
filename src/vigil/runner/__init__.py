"""执行引擎（Phase 2 起）：用例加载、单条执行、失败重试与预算。

计划内容：``case_loader.py``（加载 ``case.py``；注意编排层只做 AST 扫描，不走本模块）、
``single.py``、``result.py``、``budget.py``（探索止损计数器：总时长 / 单步重试 /
全局探索轮次 / Pre-Step 感知次数 / 高级手势次数，超限抛 ``StopLossExceeded`` 转人工）。

不生成用例、不渲染报告（报告在 ``report/``）。
"""
