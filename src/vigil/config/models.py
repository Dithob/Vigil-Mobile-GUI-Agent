"""配置模型。

字段与 ``configs/*.yaml`` 一一对应。约定：
- ``configs/default.yaml`` 管主配置（project / paths / llm / pipeline / runner / logging）；
- ``configs/device.yaml`` 管设备详情（connection / driver / app / evidence / timeouts）；
- 两份文件里重复出现的设备项**必须一致**，不一致直接报错（见 loader.ConfigConflictError），
  不允许"静默取其中一个"。
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

DeciderKind = Literal["llm", "agent"]


class ProjectSettings(BaseModel):
    name: str = "vigil"
    workspace: Path = Path(".")


class PathsSettings(BaseModel):
    """均为相对 ``project.workspace`` 的路径；loader 会解析成绝对路径。"""

    knowledge: Path
    inputs: Path
    outputs: Path
    templates: Path
    cases_out: Path
    scripts_out: Path
    reports_out: Path


class LLMSettings(BaseModel):
    provider: str = "deepseek"
    model: str = ""
    base_url: str = ""
    api_key: str = ""
    temperature: float = 0.2
    max_tokens: int = 8192
    timeout: int = 120
    max_retries: int = 3
    # 结构化输出校验失败时的追加重试次数
    schema_retry: int = 2


class KnowledgeInjectionSettings(BaseModel):
    enabled: bool = True
    top_k: int = 12
    categories: list[str] = Field(default_factory=list)
    index_required_over: int = 50


class CaseGenerationSettings(BaseModel):
    enabled: bool = True
    dimensions: list[str] = Field(default_factory=list)
    min_cases_per_requirement: int = 5
    dedup: bool = True


class ScriptGenerationSettings(BaseModel):
    enabled: bool = True
    framework: str = "pytest"
    driver: str = "uiautomator2"
    lint_before_write: bool = True
    output_layout: str = "package_per_module"


class PipelineSettings(BaseModel):
    # ★ 主导模式开关：llm = 程序内 LLM 决策；agent = 外部 Agent 经 MCP 回写动作
    decider: DeciderKind = "llm"
    knowledge_injection: KnowledgeInjectionSettings = Field(
        default_factory=KnowledgeInjectionSettings
    )
    case_generation: CaseGenerationSettings = Field(default_factory=CaseGenerationSettings)
    script_generation: ScriptGenerationSettings = Field(default_factory=ScriptGenerationSettings)


class RunnerSettings(BaseModel):
    retries: int = 1
    screenshot_on_failure: bool = True
    video_on_failure: bool = False
    parallel_devices: int = 1


class LoggingSettings(BaseModel):
    level: str = "INFO"
    file: Path | None = None


class ConnectionSettings(BaseModel):
    mode: Literal["usb", "wifi", "emulator"] = "usb"
    serial: str = ""
    adb_host: str = "127.0.0.1"
    adb_port: int = 5037
    wifi_address: str = ""


class DriverSettings(BaseModel):
    name: str = "uiautomator2"
    implicit_wait: int = 10
    settle_delay: float = 0.5
    locator_priority: list[str] = Field(
        default_factory=lambda: ["resourceId", "text", "contentDesc", "xpath"]
    )


class AppSettings(BaseModel):
    """被测 App。

    ``package`` / ``activity`` 留空表示"尚未确定"——必须由真机实测得出，禁止臆造：
    ``adb shell pm list packages | grep -i <关键字>``。
    """

    package: str = ""
    activity: str = ""
    reset_between_cases: bool = True
    clear_data_on_start: bool = False
    # 冻结版本：侧载指定版本 APK 后填入 versionName，禁止自动更新
    pinned_version: str = ""
    auto_update: bool = False

    @property
    def configured(self) -> bool:
        return bool(self.package)


class EvidenceSettings(BaseModel):
    screenshot_on_failure: bool = True
    screenshot_dir: Path = Path("outputs/reports/screenshots")
    dump_hierarchy_on_failure: bool = True
    hierarchy_dir: Path = Path("outputs/reports/hierarchy")


class TimeoutSettings(BaseModel):
    app_launch: int = 15
    page_transition: int = 8
    network_request: int = 20


class CompatibilityMatrix(BaseModel):
    android_versions: list[str] = Field(default_factory=list)
    resolutions: list[str] = Field(default_factory=list)
    locales: list[str] = Field(default_factory=list)


class DeviceSettings(BaseModel):
    platform: str = "android"
    connection: ConnectionSettings = Field(default_factory=ConnectionSettings)
    driver: DriverSettings = Field(default_factory=DriverSettings)
    app: AppSettings = Field(default_factory=AppSettings)
    evidence: EvidenceSettings = Field(default_factory=EvidenceSettings)
    timeouts: TimeoutSettings = Field(default_factory=TimeoutSettings)
    compatibility_matrix: CompatibilityMatrix = Field(default_factory=CompatibilityMatrix)

    @property
    def serial(self) -> str:
        return self.connection.serial


class Settings(BaseModel):
    """加载完成的配置。``root`` 为仓库根（含 ``configs/`` 的那一级）。"""

    root: Path
    project: ProjectSettings
    paths: PathsSettings
    llm: LLMSettings
    pipeline: PipelineSettings
    runner: RunnerSettings
    logging: LoggingSettings
    device: DeviceSettings
    # 加载过程中的非致命问题（缺环境变量、字段留空等），供 `vigil doctor` 展示
    warnings: list[str] = Field(default_factory=list)
    # 实际生效的 provider 预设信息，便于 doctor 显示
    llm_preset: dict[str, str] = Field(default_factory=dict)

    def abs_path(self, relative: str | Path) -> Path:
        """把仓库内的相对路径解析成绝对路径。"""
        path = Path(relative)
        return path if path.is_absolute() else (self.root / path)
