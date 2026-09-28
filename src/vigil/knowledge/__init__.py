"""经验库：图谱、四类经验条目、检索与沉淀。

Phase 3 起：``graph.py``（``knowledge/specs`` 图谱：YAML 节点 + JSONL 边）、
``index.py``、``retrieval.py``、``curation.py``。

约定：不引入图数据库，文件即真相源，按需在内存重建（可加 pickle 缓存）。
"""
