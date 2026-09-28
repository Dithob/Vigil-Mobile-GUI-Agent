"""脚本侧：lint、骨架渲染、只读导出与 AST 元数据扫描。

Phase 3 起：``lint.py``（对 ``case.py`` 做静态检查，**默认阻塞**——违规即非 0 退出）、
``ast_scan.py``（元数据静态扫描，编排层复用）、``skeleton.py``（生成骨架，
只含元信息 + 定位策略占位 + 执行占位，**不写步骤代码**）、``export.py``（只读 JSON 视图）。

Lint 规则表来源：``.workbuddy/skills/vigil-script-authoring/references/lint-rules.md``。
"""
