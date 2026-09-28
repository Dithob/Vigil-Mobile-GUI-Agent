"""定位层：L0–L5 五级证据源、链式构造、策略追踪与命中率自进化。

```python
from vigil.locator import Locator, activate

tracker = activate()                     # 一次执行开始时激活
locator = Locator().or_xml(rid="...:login").or_text(r"登录").require_visible()
result = locator.resolve(screen)
print(result.describe())                  # 命中 L1（第 1 个源：L1:xml:rid=...:login）
```

铁律：**框架不做隐式降级**。L1 到 L3 的降级必须由用例自己用 ``or_*`` 串出来，
因为只有作者知道"找不到这个按钮时退到图标识别是否可接受"。
"""

from __future__ import annotations

from vigil.locator.chain import Locator
from vigil.locator.evolve import DEFAULT_CACHE_PATH, EvolveCache, SourceStat
from vigil.locator.resolve import chain_key_of, resolve_chain
from vigil.locator.sources import SOURCE_RESOLVERS, resolve_source
from vigil.locator.tracker import (
    HitRecord,
    MissRecord,
    StrategyTracker,
    activate,
    current,
    deactivate,
)
from vigil.locator.types import (
    LEVEL_LABELS,
    LEVEL_ORDER,
    LocatorResult,
    LocatorSource,
    SourceKind,
    level_of_kind,
)

__all__ = [
    "DEFAULT_CACHE_PATH",
    "LEVEL_LABELS",
    "LEVEL_ORDER",
    "SOURCE_RESOLVERS",
    "EvolveCache",
    "HitRecord",
    "Locator",
    "LocatorResult",
    "LocatorSource",
    "MissRecord",
    "SourceKind",
    "SourceStat",
    "StrategyTracker",
    "activate",
    "chain_key_of",
    "current",
    "deactivate",
    "level_of_kind",
    "resolve_chain",
    "resolve_source",
]
