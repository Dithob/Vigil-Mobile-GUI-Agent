"""定位层（Phase 1）：L0–L5 五级证据源与链式构造。

计划内容：
- ``types.py``：``BBox`` / ``Element`` / ``LocatorSource`` / ``LocatorResult``；
- ``chain.py``：``or_xml`` / ``or_text`` / ``or_ocr`` / ``or_template`` / ``or_vlm``，
  每次追加返回**不可变新对象**；
- ``resolve.py``：逐源尝试，第一个命中即采用，记录命中位次与未命中链；
- ``tracker.py``：全局策略追踪（层级 / 来源 / 链式位次 / 命中框 / 置信度）；
- ``evolve.py``：跨执行持久化的命中率缓存（样本 ≥3 即按命中率重排）。

铁律：**框架不做隐式降级**——L1 到 L3 的降级必须由用例自己用 ``or_*`` 串出来。
"""
