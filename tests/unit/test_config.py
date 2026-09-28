"""配置层单测：真实项目配置、${VAR} 插值、环境变量覆盖、冲突检测。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from vigil.config import ConfigConflictError, ConfigError, interpolate, load_settings

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_CONFIGS = REPO_ROOT / "configs"
NO_ENV_FILE = Path("__no_such_env_file__")

BASE_DEFAULT: dict[str, Any] = {
    "project": {"name": "vigil", "workspace": "."},
    "paths": {
        "knowledge": "knowledge",
        "inputs": "inputs",
        "outputs": "outputs",
        "templates": "templates",
        "cases_out": "outputs/cases",
        "scripts_out": "outputs/scripts",
        "reports_out": "outputs/reports",
    },
    "llm": {"provider": "deepseek", "model": "${LLM_MODEL}", "base_url": "${LLM_BASE_URL}"},
    "pipeline": {"knowledge_injection": {"enabled": True, "top_k": 12}},
    "runner": {"retries": 1},
    "logging": {"level": "INFO"},
    "device": {
        "platform": "android",
        "driver": "uiautomator2",
        "serial": "${DEVICE_SERIAL}",
        "app_package": "${VIGIL_APP_PACKAGE}",
        "app_activity": "${VIGIL_APP_ACTIVITY}",
    },
}

BASE_DEVICE: dict[str, Any] = {
    "platform": "android",
    "connection": {"mode": "usb", "serial": "${DEVICE_SERIAL}", "adb_host": "127.0.0.1"},
    "driver": {"name": "uiautomator2", "locator_priority": ["resourceId", "text"]},
    "app": {"package": "${VIGIL_APP_PACKAGE}", "activity": "${VIGIL_APP_ACTIVITY}"},
}

BASE_PROVIDERS: dict[str, Any] = {
    "providers": {
        "deepseek": {
            "base_url": "https://api.deepseek.com/v1",
            "models": {"chat": "deepseek-chat"},
        }
    }
}


def write_config_dir(
    root: Path,
    *,
    default: dict[str, Any] | None = None,
    device: dict[str, Any] | None = None,
    providers: dict[str, Any] | None = None,
) -> Path:
    """在临时目录里造一套最小可加载的配置。"""
    configs = root / "configs"
    configs.mkdir(parents=True, exist_ok=True)
    payloads = {
        "default.yaml": BASE_DEFAULT if default is None else default,
        "device.yaml": BASE_DEVICE if device is None else device,
        "llm.providers.yaml": BASE_PROVIDERS if providers is None else providers,
    }
    for name, data in payloads.items():
        (configs / name).write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )
    return configs


# ---------------------------------------------------------------------- 真实配置


def test_load_real_project_config() -> None:
    settings = load_settings(config_dir=REAL_CONFIGS, env_file=NO_ENV_FILE, env={})

    assert settings.root == REPO_ROOT
    assert settings.project.name == "vigil"
    # decider 默认 llm（D1 开关）
    assert settings.pipeline.decider == "llm"
    assert settings.pipeline.knowledge_injection.top_k == 12
    assert settings.pipeline.knowledge_injection.categories == [
        "guidelines",
        "patterns",
        "incidents",
        "cases",
    ]
    assert len(settings.pipeline.case_generation.dimensions) == 8
    assert settings.pipeline.script_generation.framework == "pytest"
    assert settings.runner.parallel_devices == 1
    assert settings.device.driver.locator_priority == [
        "resourceId",
        "text",
        "contentDesc",
        "xpath",
    ]
    assert settings.device.compatibility_matrix.android_versions == ["13", "14", "15"]


def test_real_config_resolves_llm_from_provider_preset() -> None:
    """default.yaml 里 base_url / model 只写 ${VAR}；env 为空时按 provider 预设补全。"""
    settings = load_settings(config_dir=REAL_CONFIGS, env_file=NO_ENV_FILE, env={})

    assert settings.llm.provider == "deepseek"
    assert settings.llm.base_url == "https://api.deepseek.com/v1"
    assert settings.llm.model == "deepseek-chat"
    assert settings.llm_preset["source"] == "preset"
    assert settings.llm.api_key == ""


def test_real_config_paths_are_absolute() -> None:
    settings = load_settings(config_dir=REAL_CONFIGS, env_file=NO_ENV_FILE, env={})

    for field in type(settings.paths).model_fields:
        assert getattr(settings.paths, field).is_absolute()
    assert settings.paths.knowledge == REPO_ROOT / "knowledge"
    assert settings.paths.cases_out == REPO_ROOT / "outputs" / "cases"


def test_real_config_warns_when_app_package_missing() -> None:
    """被测 App 包名留空时必须提示"用实测值填"，而不是悄悄用一个假包名。"""
    settings = load_settings(config_dir=REAL_CONFIGS, env_file=NO_ENV_FILE, env={})

    assert settings.device.app.package == ""
    assert not settings.device.app.configured
    assert any("被测 App 包名未配置" in item for item in settings.warnings)
    assert any("LLM API Key 未配置" in item for item in settings.warnings)


# ---------------------------------------------------------------------- 插值


def test_interpolate_handles_defaults_and_nested_structures() -> None:
    warnings: list[str] = []
    source = {
        "plain": "${A:-fb}",
        "list": ["${B}", "${A:-fb}"],
        "nested": {"deep": "${A:-fb}"},
        "untouched": 3,
    }

    result = interpolate(source, {}, warnings.append)

    assert result == {
        "plain": "fb",
        "list": ["", "fb"],
        "nested": {"deep": "fb"},
        "untouched": 3,
    }
    # ${B} 无默认值 → 记一条 warning；${A:-fb} 有默认值 → 不记
    assert len(warnings) == 1
    assert "B" in warnings[0]


def test_interpolate_prefers_env_over_default() -> None:
    warnings: list[str] = []
    assert interpolate("${A:-fb}", {"A": "real"}, warnings.append) == "real"
    assert warnings == []


# ---------------------------------------------------------------------- 覆盖与校验


def test_env_override_wins_over_yaml(tmp_path: Path) -> None:
    configs = write_config_dir(tmp_path)

    settings = load_settings(
        config_dir=configs,
        env_file=NO_ENV_FILE,
        env={
            "VIGIL_DECIDER": "agent",
            "VIGIL_APP_PACKAGE": "com.vendor.app",
            "VIGIL_APP_ACTIVITY": ".MainActivity",
            "DEVICE_SERIAL": "emulator-5554",
            "LLM_API_KEY": "sk-test",
            "ADB_PORT": "5037",
        },
    )

    assert settings.pipeline.decider == "agent"
    assert settings.device.app.package == "com.vendor.app"
    assert settings.device.app.configured
    assert settings.device.serial == "emulator-5554"
    assert settings.device.connection.adb_port == 5037
    assert settings.llm.api_key == "sk-test"
    assert not any("被测 App 包名未配置" in item for item in settings.warnings)


def test_cli_override_wins_over_env(tmp_path: Path) -> None:
    configs = write_config_dir(tmp_path)

    settings = load_settings(
        config_dir=configs,
        env_file=NO_ENV_FILE,
        env={"VIGIL_DECIDER": "agent"},
        overrides={"pipeline.decider": "llm"},
    )

    assert settings.pipeline.decider == "llm"


def test_unknown_decider_rejected(tmp_path: Path) -> None:
    configs = write_config_dir(tmp_path)
    with pytest.raises(ConfigError):
        load_settings(
            config_dir=configs,
            env_file=NO_ENV_FILE,
            env={},
            overrides={"pipeline.decider": "whoever"},
        )


def test_conflicting_driver_between_two_files_raises(tmp_path: Path) -> None:
    """同一事实（驱动）在两份文件里取值不一致 → 直接报错，不静默取其中一个。"""
    device = {**BASE_DEVICE, "driver": {"name": "dummy"}}
    configs = write_config_dir(tmp_path, device=device)

    with pytest.raises(ConfigConflictError) as excinfo:
        load_settings(config_dir=configs, env_file=NO_ENV_FILE, env={})

    message = str(excinfo.value)
    assert "device.driver" in message
    assert "uiautomator2" in message and "dummy" in message


def test_conflicting_app_package_between_two_files_raises(tmp_path: Path) -> None:
    default = {
        **BASE_DEFAULT,
        "device": {**BASE_DEFAULT["device"], "app_package": "com.a.app"},
    }
    device = {**BASE_DEVICE, "app": {"package": "com.b.app", "activity": ""}}
    configs = write_config_dir(tmp_path, default=default, device=device)

    with pytest.raises(ConfigConflictError) as excinfo:
        load_settings(config_dir=configs, env_file=NO_ENV_FILE, env={})

    assert "device.app_package" in str(excinfo.value)


def test_matching_duplicate_keys_are_accepted(tmp_path: Path) -> None:
    """两处都写同一个值不算冲突（比如都用 ${VIGIL_APP_PACKAGE}）。"""
    default = {
        **BASE_DEFAULT,
        "device": {**BASE_DEFAULT["device"], "app_package": "com.same.app"},
    }
    device = {**BASE_DEVICE, "app": {"package": "com.same.app", "activity": ""}}
    configs = write_config_dir(tmp_path, default=default, device=device)

    settings = load_settings(config_dir=configs, env_file=NO_ENV_FILE, env={})

    assert settings.device.app.package == "com.same.app"


def test_unknown_provider_warns(tmp_path: Path) -> None:
    default = {**BASE_DEFAULT, "llm": {"provider": "acme", "model": "", "base_url": ""}}
    configs = write_config_dir(tmp_path, default=default, providers={"providers": {}})

    settings = load_settings(config_dir=configs, env_file=NO_ENV_FILE, env={})

    assert settings.llm.provider == "acme"
    assert any("没有厂商预设" in item for item in settings.warnings)


def test_missing_default_yaml_raises(tmp_path: Path) -> None:
    configs = tmp_path / "configs"
    configs.mkdir()
    with pytest.raises(ConfigError):
        load_settings(config_dir=configs, env_file=NO_ENV_FILE, env={})
