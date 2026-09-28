"""用例层：数据模型、生成编排、去重与覆盖度自检。

Phase 3 起：``model.py``（``CaseMeta`` / ``OriginalScenario``）、``ordering.py``、
``generate.py``（需求 → 用例骨架）。

**事实源约定**：``case.py`` 是唯一事实源，``outputs/cases/*.json`` 只是
``vigil cases export`` 产出的**只读视图**，禁止反向回写。
"""
