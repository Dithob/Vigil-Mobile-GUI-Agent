"""编排层（Phase 5）：哪些用例、在哪台设备、按什么顺序跑。

计划内容：``scan.py``（**AST 静态扫描**读 ``case.py`` 元数据，不 import 用例模块）、
``manifest.py``（内禀/外挂分离，合并优先级：全局默认 < 按域默认 < 用例元数据 < 清单例外 < 任务覆盖）、
``plan.py`` / ``cluster.py`` / ``validate.py``、``device_pool.py`` / ``account_pool.py``、
``pytest_bridge.py``（序列化计划 + 动态生成测试类）。

设备与账号**一设备绑一账号**，保证并发下的幂等。
"""
