"""配置加载与校验。

对外只暴露 ``load_settings`` 与模型类型；其它模块不许直接读 yaml。
"""

from __future__ import annotations

from vigil.config.loader import (
    ConfigConflictError,
    ConfigError,
    interpolate,
    load_settings,
)
from vigil.config.models import Settings

__all__ = [
    "ConfigConflictError",
    "ConfigError",
    "Settings",
    "interpolate",
    "load_settings",
]
