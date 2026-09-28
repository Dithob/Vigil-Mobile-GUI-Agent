"""Vigil 命令行入口。

命令按阶段实现，**未实现的命令显式报错并说明计划阶段**（退出码 2），
不做"看起来能跑其实没实现"的假成功。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

from vigil import __version__
from vigil.config import ConfigError, load_settings
from vigil.config.models import Settings
from vigil.device import (
    DriverNotImplementedError,
    UnknownDriverError,
    create_driver,
    normalize_kind,
    png_size,
)

console = Console()

# 未实现命令 → 计划阶段
PLANNED: dict[str, str] = {
    "cases generate": "Phase 4",
    "cases export": "Phase 3",
    "scripts generate": "Phase 4",
    "scripts lint": "Phase 3",
    "scripts debug": "Phase 4",
    "knowledge index": "Phase 3",
    "knowledge search": "Phase 3",
    "knowledge spec": "Phase 3",
    "run": "Phase 2",
}

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Vigil — AI 辅助移动端 UI 测试框架（需求 + 经验 → 完整用例 → 可执行脚本）",
)
cases_app = typer.Typer(no_args_is_help=True, help="用例：生成 / 导出 / 校验")
scripts_app = typer.Typer(no_args_is_help=True, help="脚本：生成 / 静态检查 / 单步调试")
knowledge_app = typer.Typer(no_args_is_help=True, help="经验库：索引 / 检索 / 图谱查询")
app.add_typer(cases_app, name="cases")
app.add_typer(scripts_app, name="scripts")
app.add_typer(knowledge_app, name="knowledge")

_DECIDERS = ("llm", "agent")


# ---------------------------------------------------------------------- 公共工具


def _stub(command: str) -> None:
    console.print(f"[yellow]{command}[/yellow] 尚未实现，计划在 [bold]{PLANNED[command]}[/bold] 提供。")
    raise typer.Exit(code=2)


def _load(ctx: typer.Context, **overrides: Any) -> Settings:
    config_dir = (ctx.obj or {}).get("config_dir")
    decider = overrides.pop("decider", None)
    if decider:
        if decider not in _DECIDERS:
            console.print(f"[red]--decider 只能是 {' 或 '.join(_DECIDERS)}，收到 {decider!r}[/red]")
            raise typer.Exit(code=1)
        overrides["pipeline.decider"] = decider
    try:
        return load_settings(config_dir=config_dir, overrides={k: v for k, v in overrides.items() if v is not None})
    except ConfigError as exc:
        console.print(f"[red]配置错误：[/red]{exc}")
        raise typer.Exit(code=1) from exc


def _flag(ok: bool) -> str:
    return "[green]是[/green]" if ok else "[yellow]否[/yellow]"


# ---------------------------------------------------------------------- 命令


@app.callback()
def main(
    ctx: typer.Context,
    config_dir: Path | None = typer.Option(
        None, "--config-dir", "-c", help="配置目录，默认 ./configs（或环境变量 VIGIL_CONFIG_DIR）"
    ),
) -> None:
    """Vigil 命令行。"""
    ctx.obj = {"config_dir": config_dir}


@app.command()
def version() -> None:
    """打印版本号。"""
    console.print(f"vigil {__version__}")


@app.command()
def doctor(
    ctx: typer.Context,
    decider: str | None = typer.Option(None, "--decider", help="覆盖 pipeline.decider（llm|agent）"),
) -> None:
    """自检：配置解析、路径可达性、驱动可用性。"""
    settings = _load(ctx, decider=decider)

    config_table = Table(title="配置", show_header=False, title_justify="left")
    config_table.add_column(style="cyan", no_wrap=True)
    config_table.add_column()
    llm = settings.llm
    app = settings.device.app
    config_table.add_row("仓库根", str(settings.root))
    config_table.add_row("项目", settings.project.name)
    config_table.add_row("主导模式", settings.pipeline.decider)
    config_table.add_row(
        "LLM", f"{llm.provider} / {llm.model or '(未设置)'} @ {llm.base_url or '(未设置)'}"
    )
    config_table.add_row("LLM Key", _flag(bool(llm.api_key)))
    config_table.add_row(
        "设备", f"{settings.device.platform} / {settings.device.driver.name} / {settings.device.serial or '(自动选取)'}"
    )
    config_table.add_row(
        "被测 App", f"{app.package or '(未配置)'} {app.activity}".rstrip()
    )
    config_table.add_row("冻结版本", app.pinned_version or "(未设置)")
    config_table.add_row("并发设备", str(settings.runner.parallel_devices))
    console.print(config_table)

    path_table = Table(title="路径", show_header=True, title_justify="left")
    path_table.add_column("配置项", style="cyan", no_wrap=True)
    path_table.add_column("路径")
    path_table.add_column("存在", justify="center")
    for field in type(settings.paths).model_fields:
        path = getattr(settings.paths, field)
        path_table.add_row(field, str(path), _flag(path.exists()))
    console.print(path_table)

    console.print("[bold]驱动自检[/bold]")
    dummy = create_driver("dummy")
    dummy.connect()
    size = png_size(dummy.screenshot())
    xml_ok = bool(dummy.dump_xml())
    dummy.disconnect()
    console.print(
        f"  dummy：连接 OK，截图 {size[0]}x{size[1]}，UI 树 {'非空' if xml_ok else '空'}"
    )

    configured_kind = normalize_kind(settings.device.driver.name)
    try:
        driver = create_driver(configured_kind, serial=settings.device.serial, settle_delay=0)
    except DriverNotImplementedError as exc:
        console.print(f"  {configured_kind}：[yellow]{exc}[/yellow]")
    except UnknownDriverError as exc:
        console.print(f"  {configured_kind}：[red]{exc}[/red]")
    else:
        console.print(
            f"  {configured_kind}：已实现（{driver.__class__.__name__}）；"
            f"doctor 不连真机，设备可用性请用 `adb devices` 单独确认"
        )

    if settings.warnings:
        console.print("[bold]提示[/bold]")
        for message in settings.warnings:
            console.print(f"  [yellow]·[/yellow] {message}")

    console.print("[green]doctor 完成[/green]")


@app.command()
def run(
    ctx: typer.Context,
    case: Path = typer.Option(..., "--case", "-i", help="用例文件或目录"),
    driver: str | None = typer.Option(None, "--driver", help="驱动种类，如 dummy / uiautomator2"),
    decider: str | None = typer.Option(None, "--decider", help="覆盖 pipeline.decider（llm|agent）"),
) -> None:
    """执行用例（单条或一批）。"""
    _load(ctx, decider=decider, **({"device.driver.name": driver} if driver else {}))
    _stub("run")


@cases_app.command("generate")
def cases_generate(
    ctx: typer.Context,
    requirement: Path = typer.Option(..., "--input", "-i", help="测试需求文件"),
) -> None:
    """需求 → 用例。"""
    _load(ctx)
    _stub("cases generate")


@cases_app.command("export")
def cases_export(
    ctx: typer.Context,
    case: Path = typer.Option(..., "--input", "-i", help="用例文件或目录"),
    as_json: bool = typer.Option(False, "--json", help="导出为 JSON 只读视图"),
) -> None:
    """用例 → 只读导出视图（禁止反向回写 case.py）。"""
    _load(ctx)
    _stub("cases export")


@scripts_app.command("generate")
def scripts_generate(
    ctx: typer.Context,
    case: Path = typer.Option(..., "--input", "-i", help="用例文件或目录"),
) -> None:
    """用例 → 可执行脚本。"""
    _load(ctx)
    _stub("scripts generate")


@scripts_app.command("lint")
def scripts_lint(
    ctx: typer.Context,
    case: Path = typer.Option(..., "--input", "-i", help="用例文件或目录"),
) -> None:
    """静态检查（lint 不通过即阻塞落盘）。"""
    _load(ctx)
    _stub("scripts lint")


@scripts_app.command("debug")
def scripts_debug(
    ctx: typer.Context,
    case: Path = typer.Option(..., "--input", "-i", help="用例文件"),
    step: int | None = typer.Option(None, "--step", help="只跑第 N 步"),
) -> None:
    """单步调试。"""
    _load(ctx)
    _stub("scripts debug")


@knowledge_app.command("index")
def knowledge_index(ctx: typer.Context) -> None:
    """重建经验库索引。"""
    _load(ctx)
    _stub("knowledge index")


@knowledge_app.command("search")
def knowledge_search(
    ctx: typer.Context,
    query: str = typer.Option(..., "--query", "-q", help="检索词"),
) -> None:
    """检索经验库与公共方法。"""
    _load(ctx)
    _stub("knowledge search")


@knowledge_app.command("spec")
def knowledge_spec(
    ctx: typer.Context,
    command: str = typer.Option("stats", "--command", help="path | neighbors | find | stats"),
) -> None:
    """查询页面知识图谱。"""
    settings = _load(ctx)
    console.print(f"图谱根目录：{settings.abs_path(settings.paths.knowledge / 'specs')}")
    _stub("knowledge spec")


if __name__ == "__main__":  # pragma: no cover
    app()
