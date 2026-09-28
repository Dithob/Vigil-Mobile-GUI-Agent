"""运行时层（Phase 2）：``RunContext``、证据包与断言。

计划内容：``context.py``（``ctx``：原子步骤 / 采集 / 断言）、``actions.py``、``wait.py``
（图像稳定等待）、``evidence.py``（后台线程落盘证据包 + 收尾写清单 / 追踪 / 策略汇总）、
``health.py``（按最近 5 次推断生命周期）、``env_lock.py``（环境锁）。

断言用证据三件套：``ctx.expect(条件, 消息, screen=, element=, label=)``；
硬断言失败先落盘标注截图再抛异常，软断言只记 warning 并返回 False。
"""
