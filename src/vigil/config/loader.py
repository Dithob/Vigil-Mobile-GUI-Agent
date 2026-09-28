"""配置加载。

优先级（高 → 低）：**CLI 覆盖 > 环境变量 > yaml 文件 > 代码默认值**。

设计要点：
1. ``${VAR}`` / ``${VAR:-默认值}`` 递归插值在 pydantic 校验**之前**完成，插值结果一定是字符串；
   未设置的 ``${VAR}`` 会替换为空串并记一条 warning（不抛异常，便于 CI 无 .env 时也能跑）。
2. ``default.yaml`` 与 ``device.yaml`` 里重复的设备项做**一致性校验**：两处都非空且不相等即报错。
   这是刻意反着参考原型「同一事实多处存放、静默取其中一个」的做法。
3. LLM 只认 ``base_url`` + ``model``：provider 名的预设来自 ``llm.providers.yaml``，
   文件里没写值时按预设补，方便换厂商。
"""

from __future__ import annotations

import copy
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from vigil.config.models import Settings

__all__ = [
    "ConfigConflictError",
    "ConfigError",
    "interpolate",
    "load_settings",
]

_VAR_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")

# 允许通过环境变量覆盖的键（其余键只能改 yaml / CLI，避免隐式魔法）
_ENV_MAP: dict[str, str] = {
    "LLM_PROVIDER": "llm.provider",
    "LLM_MODEL": "llm.model",
    "LLM_BASE_URL": "llm.base_url",
    "LLM_API_KEY": "llm.api_key",
    "LLM_TEMPERATURE": "llm.temperature",
    "LLM_TIMEOUT": "llm.timeout",
    "DEVICE_SERIAL": "device.connection.serial",
    "ADB_HOST": "device.connection.adb_host",
    "ADB_PORT": "device.connection.adb_port",
    "VIGIL_DECIDER": "pipeline.decider",
    "VIGIL_APP_PACKAGE": "device.app.package",
    "VIGIL_APP_ACTIVITY": "device.app.activity",
}


class ConfigError(RuntimeError):
    """配置加载/校验失败。"""


class ConfigConflictError(ConfigError):
    """同一事实在两份配置文件里取值不一致。"""

    def __init__(self, key: str, first: tuple[str, Any], second: tuple[str, Any]) -> None:
        (src_a, val_a), (src_b, val_b) = first, second
        super().__init__(
            f"配置冲突：{key} 在 {src_a} 里是 {val_a!r}，在 {src_b} 里是 {val_b!r}。"
            f"请只保留一处，或让两处取同一个值。"
        )
        self.key = key


def _parse_env_file(path: Path) -> dict[str, str]:
    """极简 .env 解析：KEY=VALUE，跳过注释与空行，去掉成对引号。"""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key.strip()] = value
    return values


def interpolate(value: Any, env: Mapping[str, str], warn: Any) -> Any:
    """递归把 ``${VAR}`` 替换成 ``env`` 里的值；未设置时替换为空串并记 warning。"""
    if isinstance(value, str):
        def _replace(match: re.Match[str]) -> str:
            name, fallback = match.group(1), match.group(2)
            if name in env and env[name] != "":
                return env[name]
            if fallback is not None:
                return fallback
            warn(f"环境变量 {name} 未设置，已按空串处理")
            return ""

        return _VAR_PATTERN.sub(_replace, value)
    if isinstance(value, dict):
        return {key: interpolate(item, env, warn) for key, item in value.items()}
    if isinstance(value, list):
        return [interpolate(item, env, warn) for item in value]
    return value


def _prune_empty(value: Any) -> Any:
    """剪掉插值后变成空串/None 的项，让模型里的默认值生效。

    ``${VAR}`` 在环境变量未设置时会被替换成空串；如果直接交给 pydantic，
    ``adb_port: ${ADB_PORT}`` 会变成 ``""`` 而把默认端口顶掉。
    语义上「写了 ${VAR} 但环境变量没设」等于「这一项没配置」——所以删掉，
    交给代码默认值，而不是留一个空值污染配置。
    """
    if isinstance(value, dict):
        pruned: dict[str, Any] = {}
        for key, item in value.items():
            cleaned = _prune_empty(item)
            if cleaned is None or cleaned == "":
                continue
            pruned[key] = cleaned
        return pruned
    if isinstance(value, list):
        return [_prune_empty(item) for item in value]
    return value


def _set_dotted(target: dict[str, Any], dotted_key: str, value: Any) -> None:
    parts = dotted_key.split(".")
    node = target
    for part in parts[:-1]:
        child = node.get(part)
        if not isinstance(child, dict):
            child = {}
            node[part] = child
        node = child
    node[parts[-1]] = value


def _get_dotted(source: Mapping[str, Any], dotted_key: str) -> Any:
    node: Any = source
    for part in dotted_key.split("."):
        if not isinstance(node, Mapping) or part not in node:
            return None
        node = node[part]
    return node


def _reconcile_device_section(
    base: Mapping[str, Any], detail: Mapping[str, Any], base_src: str, detail_src: str
) -> dict[str, Any]:
    """把 default.yaml 的 device 段与 device.yaml 合并，重复项必须一致。"""
    merged = copy.deepcopy(dict(detail))

    def _check(key: str, value_a: Any, value_b: Any) -> None:
        if (
            isinstance(value_a, str)
            and isinstance(value_b, str)
            and value_a.strip()
            and value_b.strip()
            and value_a != value_b
        ):
            raise ConfigConflictError(key, (base_src, value_a), (detail_src, value_b))

    # 直接同名的标量
    for key in ("platform",):
        if key in base:
            _check(f"device.{key}", base[key], merged.get(key))
            merged.setdefault(key, base[key])

    # driver: 字符串 vs mapping
    if "driver" in base and isinstance(base["driver"], str):
        _check("device.driver", base["driver"], _get_dotted(merged, "driver.name"))
        driver_node = merged.setdefault("driver", {})
        if isinstance(driver_node, dict):
            driver_node.setdefault("name", base["driver"])

    # serial: 顶层 vs connection.serial
    if "serial" in base:
        _check("device.serial", base["serial"], _get_dotted(merged, "connection.serial"))
        connection_node = merged.setdefault("connection", {})
        if isinstance(connection_node, dict):
            connection_node.setdefault("serial", base["serial"])

    # 被测 App：app_package / app_activity vs app.package / app.activity
    app_pairs = {
        "app_package": "package",
        "app_activity": "activity",
    }
    for base_key, detail_key in app_pairs.items():
        if base_key in base:
            _check(
                f"device.{base_key}",
                base[base_key],
                _get_dotted(merged, f"app.{detail_key}"),
            )
            app_node = merged.setdefault("app", {})
            if isinstance(app_node, dict):
                app_node.setdefault(detail_key, base[base_key])

    return merged


def _load_yaml(path: Path, *, required: bool) -> dict[str, Any]:
    if not path.is_file():
        if required:
            raise ConfigError(f"配置文件不存在：{path}")
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:  # pragma: no cover - 取决于用户手改
        raise ConfigError(f"配置文件解析失败：{path}（{exc}）") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"配置文件顶层必须是 mapping：{path}")
    return data


def _resolve_llm_preset(
    llm: dict[str, Any], presets: Mapping[str, Any], warn: Any
) -> dict[str, str]:
    provider = str(llm.get("provider") or "")
    preset = presets.get(provider) if provider else None
    resolved: dict[str, str] = {"provider": provider, "source": "yaml"}
    if not isinstance(preset, Mapping):
        if provider:
            warn(f"llm.providers.yaml 里没有厂商预设 {provider!r}，base_url 与 model 必须自己填全")
        return resolved
    models = preset.get("models") or {}
    if not llm.get("base_url"):
        llm["base_url"] = preset.get("base_url", "")
        resolved["base_url"] = str(llm["base_url"])
        resolved["source"] = "preset"
    if not llm.get("model"):
        llm["model"] = models.get("chat", "") if isinstance(models, Mapping) else ""
        resolved["model"] = str(llm["model"])
        resolved["source"] = "preset"
    return resolved


def load_settings(
    *,
    config_dir: Path | str | None = None,
    env_file: Path | str | None = None,
    env: Mapping[str, str] | None = None,
    overrides: Mapping[str, Any] | None = None,
) -> Settings:
    """加载并校验配置。

    Args:
        config_dir: 配置目录，默认取环境变量 ``VIGIL_CONFIG_DIR`` 或 ``./configs``。
        env_file: 环境变量文件，默认取 ``<root>/.env``。
        env: 环境变量来源，默认取 ``os.environ``；测试可注入。
        overrides: CLI 级覆盖，键用点分路径，如 ``{"pipeline.decider": "agent"}``。
    """
    warnings: list[str] = []
    seen: set[str] = set()

    def warn(message: str) -> None:
        if message not in seen:
            seen.add(message)
            warnings.append(message)

    config_path = Path(
        config_dir or os.environ.get("VIGIL_CONFIG_DIR") or Path.cwd() / "configs"
    ).resolve()
    root = config_path.parent

    base_src = "configs/default.yaml"
    detail_src = "configs/device.yaml"

    default_doc = _load_yaml(config_path / "default.yaml", required=True)
    device_doc = _load_yaml(config_path / "device.yaml", required=False)
    providers_doc = _load_yaml(config_path / "llm.providers.yaml", required=False)

    # --- 1) 环境变量：.env 打底，os.environ 覆盖 ---
    resolved_env: dict[str, str] = {}
    resolved_env.update(_parse_env_file(Path(env_file) if env_file else root / ".env"))
    resolved_env.update(dict(os.environ if env is None else env))

    # --- 2) ${VAR} 插值，并剪掉"没配到值"的空占位 ---
    default_doc = _prune_empty(interpolate(default_doc, resolved_env, warn))
    device_doc = _prune_empty(interpolate(device_doc, resolved_env, warn))

    # --- 3) 环境变量按白名单覆盖 ---
    for env_key, dotted in _ENV_MAP.items():
        value = resolved_env.get(env_key)
        if value is None or value == "":
            continue
        target_doc = device_doc if dotted.startswith("device.") and device_doc else default_doc
        if dotted.startswith("device."):
            target_doc = default_doc
            _set_dotted(default_doc, dotted, value)
            stripped = dotted[len("device.") :]
            _set_dotted(device_doc, _env_key_to_device_path(stripped), value)
            if stripped not in {"app.package", "app.activity"}:
                _set_dotted(device_doc, stripped, value)
        else:
            _set_dotted(target_doc, dotted, value)

    # --- 4) device 段一致性合并 ---
    base_device = default_doc.get("device") or {}
    if not isinstance(base_device, Mapping):
        raise ConfigError(f"{base_src} 的 device 段必须是 mapping")
    merged_device = _reconcile_device_section(base_device, device_doc, base_src, detail_src)

    # --- 5) LLM 预设补全 ---
    llm_doc = default_doc.get("llm") or {}
    if not isinstance(llm_doc, Mapping):
        raise ConfigError(f"{base_src} 的 llm 段必须是 mapping")
    llm_doc = dict(llm_doc)
    presets = (providers_doc.get("providers") or {}) if providers_doc else {}
    llm_preset = _resolve_llm_preset(llm_doc, presets, warn)

    assembled: dict[str, Any] = {
        "root": root,
        "project": default_doc.get("project") or {},
        "paths": default_doc.get("paths") or {},
        "llm": llm_doc,
        "pipeline": default_doc.get("pipeline") or {},
        "runner": default_doc.get("runner") or {},
        "logging": default_doc.get("logging") or {},
        "device": merged_device,
    }

    # --- 6) CLI 覆盖 ---
    for dotted, value in (overrides or {}).items():
        if value is None:
            continue
        _set_dotted(assembled, dotted, value)

    # --- 7) 校验 ---
    try:
        settings = Settings.model_validate(assembled)
    except ValidationError as exc:
        raise ConfigError(f"配置校验失败：\n{exc}") from exc

    # --- 8) 解析路径 + 收集提示 ---
    settings.paths = settings.paths.model_copy(
        update={
            field: settings.abs_path(getattr(settings.paths, field))
            for field in type(settings.paths).model_fields
        }
    )
    if settings.logging.file is not None:
        settings.logging.file = settings.abs_path(settings.logging.file)
    settings.device.evidence.screenshot_dir = settings.abs_path(
        settings.device.evidence.screenshot_dir
    )
    settings.device.evidence.hierarchy_dir = settings.abs_path(
        settings.device.evidence.hierarchy_dir
    )

    if not settings.device.app.configured:
        warn(
            "被测 App 包名未配置（device.app.package 为空）。"
            "冻结版本 APK 侧载后用 `adb shell pm list packages | grep -i <关键字>` 实测填入，"
            "禁止臆造；也可用环境变量 VIGIL_APP_PACKAGE 注入。"
        )
    if not settings.llm.api_key:
        warn("LLM API Key 未配置（llm.api_key 为空），生成类命令会不可用。")
    settings.llm_preset = llm_preset
    settings.warnings = warnings
    return settings


def _env_key_to_device_path(stripped: str) -> str:
    """``connection.serial`` 这类路径在 device.yaml 里与 default.yaml 同名；直接返回。"""
    return stripped
