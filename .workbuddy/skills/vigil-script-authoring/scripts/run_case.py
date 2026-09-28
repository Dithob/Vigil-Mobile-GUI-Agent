#!/usr/bin/env python3
"""run_case.py: 加载 case.py 并按 stability_budget.validation_runs 执行 N 次.

用法:

    # adb 真机 (必须显式 --device-id, 多设备场景禁止省略)
    python run_case.py path/to/case_001/case.py --runs 10 --driver adb --device-id <serial>

    # 单测占位 (无设备)
    python run_case.py path/to/case_001/case.py --driver dummy --runs 1

    PYTHONPATH=. python ./.workbuddy/skills/vigil-script-authoring/scripts/run_case.py \
    ./outputs/test_cases/transit/route_plan/case_005_same_city_route_plan/case.py \
    --runs 1 --driver adb --device-id cej7tsvkucwoy9pj --out ./log/_runs_script \
    --log-file ./log/_runs_script/case_005.log --log-mode a

设备占用模型:
    - 脚本启动时通过 _session.acquire_explicit 占用指定设备, 写入 outputs/session/session.json 活跃 entry;
    - 整个 N 次执行期间复用同一 driver 实例, 设备保留在本进程内存;
    - capture 操作会自动更新该 entry 的 last_active_at 心跳;
    - 脚本退出时 (正常 / 异常) 释放该 entry, 不影响其他设备.

日志结果:
    - 控制台打印每次执行的 pass/fail + 耗时;
    - 每次执行单独写一个 evidence 子目录;
    - 最后输出聚合稳定性报告 (pass_rate / p50 / p95).

ANR/Crash 监控:
    通过 --crash-monitor 启用后, 在每次 case_module.run(ctx) 执行期间
    自动监控目标进程的 ANR 和 Crash, 结果保存在 evidence 目录的 crash_anr/ 下。

注: mobile-mcp 驱动需要由 Skill 的执行环境注入 mcp_call; 本脚本在
单独 CLI 场景下默认走 ``--driver adb`` 或 ``--driver dummy``.
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import logging
import statistics
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)
_PROJECT_ROOT = Path(__file__).resolve().parents[4]


def _relative_case_path(case_path: Path) -> str:
    """返回项目相对脚本路径，供数据库和跨机器 COS 关联使用。"""
    try:
        return case_path.resolve().relative_to(_PROJECT_ROOT).as_posix()
    except ValueError as exc:
        raise ValueError(f"用例脚本不在项目目录内: {case_path}") from exc


# ---------------------------------------------------------------------------
# 防竞态输出工具
#worker.py 以 capture_output=True 运行本脚本时，sys.stderr/stdout 是管道。
#   当父进程（worker）的管道读端提前关闭（communicate()竟态），写入会触发
#   BrokenPipeError。以下工具函数在 pipe 断开时自动降级到文件日志，避免
#   二次异常掩盖真实失败信息。
# ---------------------------------------------------------------------------

def _safe_print_exc(prefix: str = "") -> None:
    """向 sys.stderr 输出当前 traceback；pipe 断开时降级到 logger.error()。"""
    try:
        traceback.print_exc()
    except (BrokenPipeError, OSError):
        try:
            buf = io.StringIO()
            traceback.print_exc(file=buf)
            msg = buf.getvalue()
            logger.error("%s[run_case] traceback (stderr pipe broken):\n%s",
                         f"{prefix} " if prefix else "", msg)
        except Exception:
            pass


def _safe_stderr_print(msg: str) -> None:
    """向 sys.stderr 打印一行消息；pipe 断开时降级到 logger.warning()。"""
    try:
        print(msg, file=sys.stderr)
    except (BrokenPipeError, OSError):
        try:
            logger.warning("[run_case] stderr pipe broken, msg: %s", msg)
        except Exception:
            pass


def _safe_stdout_print(msg: str) -> None:
    """向 sys.stdout 打印一行消息；pipe 断开时降级到 logger.info()。"""
    try:
        print(msg)
    except (BrokenPipeError, OSError):
        try:
            logger.info("[run_case] stdout pipe broken, msg: %s", msg)
        except Exception:
            pass


def _load_case_module(case_path: Path):
    spec = importlib.util.spec_from_file_location("__vigil_case__", case_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载 case 文件: {case_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(case_path.parent))
    spec.loader.exec_module(mod)
    return mod


def _capture_env_check(ctx) -> Optional[Dict[str, Any]]:
    """失败 case 的环境快照: 回首页 OCR 定位城市, 写 run.log 结构化标记行.

    best-effort: 任何异常吞掉, 不影响失败结果上报。
    标记行格式: [ENV_CHECK] location_city=深圳 in_beijing=false source=home_ocr/top_bar
    batch_case_analyzer.analyze_failed_case 提取该行判定"环境问题(定位不在北京)"。
    """
    try:
        from outputs.test_cases._common import location as loc_common
        snap = loc_common.check_location_env(ctx)
        in_bj = snap.get("in_beijing")
        logger.info(
            "%s location_city=%s in_beijing=%s home_reached=%s source=%s%s",
            loc_common.ENV_CHECK_TAG,
            snap.get("city", "unknown"),
            "true" if in_bj is True else ("false" if in_bj is False else "unknown"),
            "true" if snap.get("home_reached") else "false",
            snap.get("source", ""),
            f" error={snap['error']}" if snap.get("error") else "",
        )
        return snap
    except Exception as e:
        _safe_stderr_print(f"[env_check] 环境快照失败(已忽略): {e}")
        return None


def run_once(
    case_module,
    *,
    driver,
    evidence_dir: Path,
    record_enabled: bool = True,
    annotate_enabled: bool = True,
    on_failure_only: bool = False,
    record_xml: bool = True,
    crash_monitor: Any = None,  # AndroidCrashANRMonitor instance (optional)
) -> Dict[str, Any]:
    """单次执行 case.run(ctx); driver 由调用方传入并复用.

    当 crash_monitor 不为 None 时, 仅在 case_module.run(ctx) 执行期间
    （call phase）进行 ANR/Crash 监控, setup 阶段（ctx 构建）不监控.
    """
    # 延迟 import 避免无 case 时也强加载框架
    from outputs.vigil_core.runtime.factory import build_context
    from outputs.vigil_core.runtime.recorder import RecorderConfig
    from outputs.config import get_config

    case_meta = getattr(case_module, "CASE_META", {})
    _rcfg = get_config().recorder  # 读取 config.yaml 中的 recorder 配置
    recorder = RecorderConfig(
        record_enabled=record_enabled,
        annotate_enabled=annotate_enabled,
        on_failure_only=on_failure_only,
        record_xml=record_xml,
        # XML 细分开关桥接 config.yaml (None=继承 record_xml; false=不落盘对应 XML)
        record_before_xml=getattr(_rcfg, "record_before_xml", None),
        record_after_xml=getattr(_rcfg, "record_after_xml", None),
        screenshot_after=_rcfg.screenshot_after,
        screenshot_verify=_rcfg.screenshot_verify,
        keep_after_screenshot=_rcfg.keep_after_screenshot,
    )
    ctx = build_context(
        driver=driver,
        evidence_dir=evidence_dir,
        case_meta=case_meta,
        recorder=recorder,
    )

    # 激活 scrcpy 持久流: case 内所有 capture() / wait_until_stable() 走快速通道
    if hasattr(ctx.driver, "activate_scrcpy_stream"):
        try:
            ctx.driver.activate_scrcpy_stream()
        except Exception:
            pass

    started = time.time()
    error: Optional[BaseException] = None
    env_check: Optional[Dict[str, Any]] = None

    # ---- call phase 开始 ----
    # 仅在用例执行阶段启动监控, setup 阶段不监控
    if crash_monitor is not None:
        case_id = case_meta.get("id", evidence_dir.parent.name)
        crash_monitor.start_for_case(case_id)

    try:
        case_module.run(ctx)
        status = "ok"
    except BaseException as e:  # 框架内部异常也抓
        error = e
        status = "fail"
        _safe_print_exc("run_once")
    finally:
        # ---- call phase 结束 ----
        if crash_monitor is not None:
            _collect_crash_result(crash_monitor, ctx, status)

        # 失败时环境快照: 回首页 OCR 定位城市, 落盘 [ENV_CHECK] 证据
        # (云设备定位可能不在北京, 该证据供失败分析判定环境问题)
        if status == "fail":
            env_check = _capture_env_check(ctx)

        ctx.evidence.finalize(status=status, error=error)
        # 注意: 这里不 driver.close(), 由外层统一在所有 run 结束后关闭

    elapsed_ms = int((time.time() - started) * 1000)
    result: Dict[str, Any] = {"status": status, "elapsed_ms": elapsed_ms, "evidence_dir": str(evidence_dir)}
    if env_check is not None:
        result["env_check"] = env_check

    # 回填 error_msg / failure_step (从 exception 中提取)
    if error is not None:
        result["error_msg"] = f"{type(error).__name__}: {error}"
        result["error_type"] = type(error).__name__
        # 从 traceback 提取 failure_step (最后一个 case 相关的 frame)
        try:
            tb = traceback.extract_tb(error.__traceback__)
            failure_step = ""
            for frame in reversed(tb):
                fname = frame.filename or ""
                # 优先取 case.py 中的 frame
                if "case" in fname and "run_case" not in fname:
                    failure_step = f"{Path(fname).name}:{frame.lineno}:{frame.name}"
                    break
            if not failure_step and tb:
                last = tb[-1]
                failure_step = f"{Path(last.filename or '').name}:{last.lineno}:{last.name}"
            result["failure_step"] = failure_step
        except Exception:
            result["failure_step"] = ""

    return result


def _collect_crash_result(monitor, ctx, case_status: str) -> None:
    """停止 crash monitor 并将结果写入 evidence. 静默失败."""
    try:
        result = monitor.stop_and_collect(evidence_dir=str(ctx.evidence.output_dir))
        if result.has_issues:
            # 记录到 evidence manifest
            crash_info = {
                "crash_count": len(result.crashes),
                "anr_count": len(result.anrs),
                "local_log_dir": result.local_log_dir,
                "cos_urls": result.cos_urls,
                "crashes": [
                    {"timestamp": c.timestamp, "message": c.message[:500]}
                    for c in result.crashes
                ],
                "anrs": [
                    {"timestamp": a.timestamp, "message": a.message[:500]}
                    for a in result.anrs
                ],
            }
            ctx.evidence.case_meta["crash_anr_monitor"] = crash_info
            _safe_stderr_print(f"[CrashMonitor] 用例[{result.case_name}] 检测到异常: {result.summary}")
            _safe_stderr_print(f"[CrashMonitor] 日志: {result.local_log_dir}")
            if result.cos_urls:
                for url in result.cos_urls:
                    _safe_stderr_print(f"[CrashMonitor] COS: {url}")
    except Exception as e:
        _safe_stderr_print(f"[CrashMonitor] 收集结果失败: {e}")


def _update_success_stats_md(case_dir: Path, summary: dict) -> None:
    """运行成功后自动更新 run_success_stats.md, 成功次数 +1."""
    from datetime import date

    case_name = case_dir.name  # e.g. case_bike_waypoint_add_route
    # 提取短名 (去掉 case_bike_ 前缀)
    short_name = case_name.replace("case_bike_", "")

    # 定位 stats 文件 (在 bike 父目录)
    stats_path = case_dir.parent / "run_success_stats.md"
    if not stats_path.exists():
        return  # 不存在则跳过 (非 bike 目录或其他情况)

    content = stats_path.read_text(encoding="utf-8")
    lines = content.splitlines()

    today = date.today().strftime("%Y-%m-%d")
    pass_count = summary.get("pass", 0)

    if pass_count == 0:
        print(f"[run_case] {case_name} pass=0, 跳过 stats 更新")
        return

    # 查找是否已有该用例行
    found = False
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if f"| {short_name} |" in stripped or f"| {case_name} |" in stripped:
            # 已有记录: 解析当前成功次数并 +1
            parts = [p.strip() for p in stripped.split("|")]
            # 格式: | 用例名 | 目录 | 成功次数 | 最后更新 | 备注 |
            # split by '|' → ['', ' name ', ' dir ', ' count ', ' date ', ' note ', '']
            if len(parts) >= 5:
                try:
                    old_count = int(parts[3]) if parts[3].isdigit() else 0
                except ValueError:
                    old_count = 0
                new_count = old_count + pass_count
                parts[3] = str(new_count)
                parts[4] = today
                new_lines.append(" | ".join(parts) + " |")
                found = True
                print(f"[run_case] stats 更新: {short_name} {old_count} → {new_count}")
            else:
                new_lines.append(line)
        elif stripped.startswith("**总计"):
            new_lines.append(line)  # 占位, 后面重算
        else:
            new_lines.append(line)

    if not found:
        # 新用例: 在表格末尾(总计行之前)插入
        insert_idx = len(new_lines)
        for i, l in enumerate(new_lines):
            if l.strip().startswith("---") or l.strip().startswith("**总计"):
                insert_idx = i
                break
        new_row = f"| {short_name} | {case_name} | {pass_count} | {today} | (auto) |"
        new_lines.insert(insert_idx, new_row)
        print(f"[run_case] stats 新增: {short_name} = {pass_count}")

    # 重算总计行
    total_pass = 0
    total_cases = 0
    for l in new_lines:
        s = l.strip()
        # 跳过: 非表头行、分隔符行、空行、总计行
        if (not s.startswith("|") or s.startswith("|--") or s.startswith("|-")
                or s.startswith("| 用例") or not s.strip().strip("|").strip()
                or s.startswith("**总计")):
            continue
        parts = [p.strip() for p in s.split("|")]
        # 表格格式: | 用例名 | 目录 | 成功次数 | 最后更新 | 备注 |
        # split 后 parts[3] = 成功次数
        if len(parts) >= 5 and parts[3].isdigit():
            total_pass += int(parts[3])
            total_cases += 1

    # 替换总计行
    final_lines = []
    for l in new_lines:
        if l.strip().startswith("**总计"):
            final_lines.append(f"**总计：** 成功 **{total_pass}** / 总计 **{total_cases}**")
        else:
            final_lines.append(l)

    stats_path.write_text("\n".join(final_lines), encoding="utf-8")
    print(f"[run_case] run_success_stats.md 已更新: {stats_path}")


def aggregate(runs: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(runs)
    pass_n = sum(1 for r in runs if r["status"] == "ok")
    durations = [r["elapsed_ms"] for r in runs]
    crash_anr_summary = []
    error_summary = []
    for r in runs:
        ev_dir = r.get("evidence_dir", "")
        manifest_path = Path(ev_dir) / "manifest.json" if ev_dir else None
        if manifest_path and manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                crash_info = manifest.get("case_meta", {}).get("crash_anr_monitor")
                if crash_info:
                    crash_anr_summary.append({
                        "evidence_dir": ev_dir,
                        "crash_count": crash_info.get("crash_count", 0),
                        "anr_count": crash_info.get("anr_count", 0),
                        "local_log_dir": crash_info.get("local_log_dir", ""),
                        "cos_urls": crash_info.get("cos_urls", []),
                    })
                # 提取 error_msg / failure_step
                case_error = manifest.get("case_error")
                if case_error:
                    error_summary.append({
                        "evidence_dir": ev_dir,
                        "error_msg": r.get("error_msg", case_error[:500]),
                        "failure_step": r.get("failure_step", ""),
                        "error_type": r.get("error_type", ""),
                    })
            except Exception:
                pass
    return {
        "runs": n,
        "pass": pass_n,
        "fail": n - pass_n,
        "pass_rate": (pass_n / n) if n else 0,
        "duration_ms_p50": int(statistics.median(durations)) if durations else 0,
        "duration_ms_p95": int(_percentile(durations, 95)) if durations else 0,
        "duration_ms_max": max(durations) if durations else 0,
        "crash_anr": crash_anr_summary or None,
        "errors": error_summary or None,
    }


def _percentile(values: List[int], p: int) -> float:
    if not values:
        return 0
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(len(s) * p / 100)) - 1))
    return s[k]


def _acquire_driver(
    driver_kind: str,
    device_id: Optional[str],
    *,
    platform: str = "android",
    app_id: str = "",
    appium_server_url: str = "",
    wda_url: Optional[str] = None,
    platform_version: str = "",
    device_name: str = "",
    auto_connect: bool = True,
    auto_start_appium: bool = True,
):
    """按平台获取并占用设备；iOS 在 run_case 进程内持有 Appium Session。

    Args:
        auto_connect: True 时自动拉起 WDA (iOS); False 时假设 WDA 已由外部管理。

    Raises:
        SystemExit(2): 参数缺失 (adb 类型必须显式 device_id)
        SystemExit(3): 设备不可用 / 已被占用
    """
    # 真实设备必须显式指定 device_id，避免多设备误连
    if driver_kind in {"adb", "appium"} and not device_id:
        print(
            f"[run_case] --driver {driver_kind} 时必须显式指定 --device-id (多设备场景下不允许自动选择)\n"
            "请通过 `python -m outputs.tools.debug_cli.session list` 查看可用设备",
            file=sys.stderr,
        )
        raise SystemExit(2)

    # device_id 格式校验: 拒绝文件路径 (常见误传 --device-id 为 case 文件路径)
    if device_id and ("/" in device_id or "\\" in device_id or device_id.endswith(".py")):
        print(
            f"[run_case] --device-id 值 {device_id!r} 看起来像文件路径, 而非设备 ID.\n"
            f"--device-id 应为 Android serial (如 192.168.1.100:5555) 或 iOS UDID (如 <ID>-<HEX>).\n"
            f"请检查命令行参数是否正确.",
            file=sys.stderr,
        )
        raise SystemExit(2)

    # mobile_mcp 不在 CLI 支持
    if driver_kind == "mobile_mcp":
        print(
            "[run_case] mobile_mcp 驱动需要 mcp_call 回调, 不能通过本脚本运行; "
            "请改用 IDE 内 Skill 入口或切到 --driver adb",
            file=sys.stderr,
        )
        raise SystemExit(2)

    from outputs.tools.debug_cli._session import acquire_explicit, claim_device, release_device

    try:
        owner = f"script:run_case.py:{__import__('os').getpid()}"
        if driver_kind == "dummy":
            driver, entry = acquire_explicit(
                kind="dummy", device_id=device_id or "dummy",
                owner=owner, allow_reclaim=True,
            )
        elif driver_kind == "appium":
            from outputs.vigil_core.device.factory import create_driver

            # Appium 自动启动
            from outputs.config import get_config as _get_cfg
            _cfg = _get_cfg().ios_appium
            _resolved_appium_url = appium_server_url or _cfg.server_url
            if auto_start_appium and _resolved_appium_url:
                from outputs.tools.debug_cli._session import _ensure_appium_alive
                _ensure_appium_alive(_resolved_appium_url)

            entry = claim_device(
                kind="appium", platform="ios", device_id=str(device_id),
                app_id=app_id, owner=owner, allow_reclaim=True,
            )
            # WDA 预检: auto_connect=True 时自动拉起 WDA + MJPEG forward
            _reclaim_mode = "auto"
            _mjpeg_port = 0
            if auto_connect:
                from outputs.config import get_config as _get_cfg
                _cfg = _get_cfg().ios_appium
                _resolved_wda_url = wda_url if wda_url is not None else (_cfg.wda_url or "auto")
                if _resolved_wda_url:
                    from outputs.tools.debug_cli._session import (
                        _ensure_wda_and_mjpeg_alive, _allocate_mjpeg_port, _read_mjpeg_ports,
                    )
                    # MJPEG 端口: 优先复用已分配的端口, 否则新分配
                    _existing_mjpeg = _read_mjpeg_ports()
                    _mjpeg_port = _existing_mjpeg.get(str(device_id), 0) or _allocate_mjpeg_port(str(device_id))
                    _resolved_wda_url = _ensure_wda_and_mjpeg_alive(
                        str(device_id), _resolved_wda_url,
                        mjpeg_port=_mjpeg_port, force=_reclaim_mode == "force",
                    )
                    # 更新 wda_url 供 create_driver 使用
                    wda_url = _resolved_wda_url
            try:
                # 从实际分配的 wda_url 解析端口
                from urllib.parse import urlparse as _urlparse
                _actual_wda_port = _urlparse(wda_url).port if wda_url else None
                driver = create_driver(
                    kind="appium", platform="ios", device_id=device_id,
                    app_id=app_id, appium_server_url=appium_server_url or None,
                    wda_url=wda_url, platform_version=platform_version or None,
                    device_name=device_name or None,
                    wda_local_port=_actual_wda_port,
                    mjpeg_server_port=_mjpeg_port,
                )
                driver.connect()
            except Exception:
                release_device(str(device_id), platform="ios", kind="appium", reason="run_case connect failed")
                raise
        else:
            driver, entry = acquire_explicit(
                kind=driver_kind, platform=platform, device_id=device_id,
                owner=owner, allow_reclaim=True,
            )
    except (RuntimeError, ValueError) as e:
        print(f"[run_case] 设备获取失败: {e}", file=sys.stderr)
        raise SystemExit(3)

    return driver, entry


def _create_crash_monitor(args, case_meta: dict, device_id: Optional[str]) -> Any:
    """根据 CLI 参数和配置决定是否创建 crash monitor.

    启用策略:
        1. --crash-monitor 显式指定 → 启用
        2. config.yaml crash_monitor.enabled = true → 启用
        3. 环境变量 VIGIL_CRASH_MONITOR_ENABLED=true → 启用
        4. 否则不启用

    Returns:
        AndroidCrashANRMonitor 实例, 或 None (不监控)
    """
    # iOS crash/syslog 使用独立监控链路；首期不允许误用 Android ANR monitor。
    if getattr(args, "platform", "android") == "ios":
        print("[run_case] iOS crash monitor 当前标记为 unavailable，跳过 Android ANR 监控", file=sys.stderr)
        return None

    # ── 决策: 是否启用 ──
    from outputs.config import get_config
    cfg = get_config().crash_monitor

    if args.crash_monitor is True:
        enabled = True
    elif args.crash_monitor is False:
        enabled = False
    else:
        enabled = cfg.enabled

    if not enabled:
        return None

    # ── 目标包名 ──
    package = (
        args.crash_package
        or case_meta.get("app_package")
        or case_meta.get("package")
        or case_meta.get("android_package")
    )
    if not package:
        print("[run_case] --crash-monitor 启用但未指定包名, 使用默认 com.tencent.map", file=sys.stderr)
        package = "com.tencent.map"

    # ── COS 上传器（可选） ──
    cos_uploader = None
    if not args.no_crash_upload and cfg.cos_secret_id and cfg.cos_secret_key and cfg.cos_bucket:
        from outputs.vigil_toolbox.crash_anr_monitor import COSUploader
        cos_uploader = COSUploader(
            secret_id=cfg.cos_secret_id,
            secret_key=cfg.cos_secret_key,
            region=cfg.cos_region,
            bucket=cfg.cos_bucket,
            cos_base_path=cfg.cos_base_path,
        )
        print(f"[run_case] COS 上传已配置: bucket={cfg.cos_bucket}, region={cfg.cos_region}", file=sys.stderr)

    # ── 创建 monitor ──
    from outputs.vigil_toolbox.crash_anr_monitor import AndroidCrashANRMonitor
    monitor = AndroidCrashANRMonitor(
        package_name=package,
        device_id=device_id,
        local_log_base=cfg.local_log_base,
        cos_uploader=cos_uploader,
    )
    _safe_stderr_print(f"[run_case] ANR/Crash 监控已启用: package={package}, device={device_id}")
    return monitor


def _add_extra_log_handler(log_file: str, mode: str = "a") -> None:
    """添加额外的文件日志 handler，使日志同时写入指定文件。

    在 setup_logging 之后调用，向 root logger 追加一个 FileHandler，
    不影响主日志配置。用于 --out 指定时将日志同步写入额外目录。
    """
    from outputs.config import get_log_config

    # 延迟创建目录(与 logging_config._ensure_log_dir 保持一致)
    from pathlib import Path
    log_path = Path(log_file)
    if not log_path.parent.exists():
        log_path.parent.mkdir(parents=True, exist_ok=True)

    handler = logging.FileHandler(log_file, mode=mode, encoding="utf-8")
    cfg = get_log_config()
    handler.setFormatter(logging.Formatter(cfg.fmt, cfg.datefmt))
    handler.setLevel(cfg.logging_level)
    logging.getLogger().addHandler(handler)
    print(f"[run_case] 额外日志输出到: {log_file}")


def _force_stop_app(device_id: Optional[str], package: str = "com.tencent.map") -> None:
    """执行 case 前强制关闭目标 App 并回到桌面，确保干净起始状态。

    通过 adb am force-stop + KEYCODE_HOME 实现。
    失败时仅打印警告，不中断执行。
    """
    if not device_id:
        return
    try:
        subprocess.run(
            ["adb", "-s", device_id, "shell", "am", "force-stop", package],
            capture_output=True, timeout=10,
        )
        subprocess.run(
            ["adb", "-s", device_id, "shell", "input", "keyevent", "KEYCODE_HOME"],
            capture_output=True, timeout=10,
        )
        print(f"[run_case] 已强制关闭 {package} 并回到桌面")
        time.sleep(1)
    except Exception as e:
        print(f"[run_case] 警告: 强制关闭 {package} 失败: {e}", file=sys.stderr)


def _upload_logs_to_cos(log_dir: str, case_id: str) -> dict:
    """上传整个执行日志目录到 COS 备份，返回 {cos_base_url, cos_files}。

    COS 路径: {prefix}/{case_id}/{dir_name}/
    遍历 dir 下所有文件（截图 + 日志 + trace + json），逐个上传。
    cos_files 为相对路径列表（相对于 COS base URL），前端直连 COS 拼接即可加载。
    依赖 scripts/.env.cos（凭证）+ scripts/cos_config.json（bucket/region/prefix）。

    Returns:
        {"cos_base_url": "...", "cos_files": ["run_001/snapshots/001.png", ...]}
        失败或凭证缺失返回空 dict（不抛异常）
    """
    import os as _os
    if not _os.environ.get("COS_SECRET_ID"):
        print("[run_case] COS 凭证未配置（COS_SECRET_ID 空），跳过日志备份")
        return {}
    try:
        import json as _json
        from pathlib import Path as _P
        from qcloud_cos import CosConfig, CosS3Client

        cos_conf_path = (
            _P(__file__).resolve().parents[3] / "scripts" / "cos_config.json"
        )
        cos_cfg = {}
        if cos_conf_path.exists():
            cos_cfg = _json.loads(cos_conf_path.read_text(encoding="utf-8"))
        region = cos_cfg.get("region", "ap-guangzhou")
        bucket = cos_cfg.get("bucket", "")
        prefix = cos_cfg.get("path_prefix", "ui_auto_test/logs")
        if not bucket:
            print("[run_case] COS bucket 未配置，跳过日志备份")
            return {}

        cos_client = CosS3Client(
            CosConfig(
                Region=region,
                SecretId=_os.environ["COS_SECRET_ID"],
                SecretKey=_os.environ.get("COS_SECRET_KEY", ""),
                Scheme="https",
            )
        )

        src = _P(log_dir)
        dir_name = src.name  # 时间戳目录名
        cos_base = f"{prefix}/{case_id}/{dir_name}"
        uploaded = 0
        cos_files: list[str] = []
        for file_path in src.rglob("*"):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(src)
            cos_key = f"{cos_base}/{rel.as_posix()}"
            try:
                cos_client.put_object(
                    Bucket=bucket,
                    Key=cos_key,
                    Body=open(file_path, "rb"),
                    ACL="public-read",
                )
                uploaded += 1
                cos_files.append(rel.as_posix())
            except Exception as _fe:
                if uploaded == 0:  # 首个文件失败才中止
                    print(f"[run_case] COS 首个文件上传失败 ({_fe})，中止上传", file=sys.stderr)
                    return {}
        cos_url = f"https://{bucket}.cos.{region}.myqcloud.com/{cos_base}"
        print(f"[run_case] COS 日志已备份: {uploaded} 个文件 → {cos_url}")
        return {"cos_base_url": cos_url, "cos_files": cos_files}
    except ImportError:
        print("[run_case] qcloud_cos SDK 未安装，跳过日志备份", file=sys.stderr)
    except Exception as _e:
        print(f"[run_case] COS 上传失败: {_e}", file=sys.stderr)
    return {}


def _write_health_cos_info(health_path: Path, cos_result: dict) -> None:
    """向 health.json 写入 cos_url + cos_files 字段（非关键操作，忽略失败）。
    
    cos_result: _upload_logs_to_cos 的返回值 {"cos_base_url", "cos_files"}
    cos_files 含原始文件列表 + 仅保留 PNG（cos_png_files），方便前端过滤。
    """
    if not cos_result or not cos_result.get("cos_base_url"):
        return
    try:
        import json as _json
        data = {}
        if health_path.exists():
            data = _json.loads(health_path.read_text(encoding="utf-8"))
        data["cos_url"] = cos_result["cos_base_url"]
        data["cos_files"] = cos_result.get("cos_files", [])
        data["cos_png_files"] = [
            f for f in cos_result.get("cos_files", []) if f.lower().endswith(".png")
        ]
        health_path.write_text(
            _json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def _sync_variant_result_to_database(
    case_meta: dict,
    case_path: Path,
    *,
    platform: str,
    pass_rate: float,
    sync_tier: bool = False,
) -> tuple[Optional[str], str]:
    """同步用例运行结果到 cases 表（统一落库，用 platform 字段区分平台）。

    不再分流到 case_variants 表；同一 case_id 的不同平台各占一行
    (cases 表 unique key = case_id + platform)。
    默认不覆盖已有行的 tier 字段（--db-sync-tier 可开启），保护 Web UI
    人工维护的 tier 不被 CASE_META 覆盖；新增行（首次入库）tier 正常写入。
    异常由调用方降级处理。
    """
    import datetime as _dt
    from scripts.db.models import upsert_case_from_case_meta

    required = case_meta.get("stability_budget", {}).get("required_pass_rate", 0)
    if pass_rate >= required and required > 0:
        stability = "stable"
    elif pass_rate > 0:
        stability = "unstable"
    else:
        stability = "failed"
    run_result = {
        "last_stability": stability,
        "last_pass_rate": pass_rate,
        "last_run_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": "run_case",
    }
    result_id = upsert_case_from_case_meta(
        case_meta, case_path=_relative_case_path(case_path),
        run_result=run_result, platform=platform,
        exclude_update_fields=() if sync_tier else ("tier",),
    )
    return result_id, stability


def _run_failure_triage(summary: Dict[str, Any]) -> None:
    """执行失败时自动做「成功基线 vs 失败截图」对比分诊（--triage 开启）。

    走**子进程**隔离，两个原因:
    1. 分诊要加载 OCR 模型（数百 MB 常驻），放进本进程会污染后续 run 的内存和耗时；
    2. 分诊是"锦上添花"的分析，它的任何失败都不应该影响用例执行结果。
    """
    if not summary.get("fail"):
        return
    failed = [r for r in (summary.get("results") or []) if r.get("status") != "ok"]
    evidence_dir = failed[0].get("evidence_dir") if failed else None
    if not evidence_dir:
        return
    script = _PROJECT_ROOT / "scripts" / "failure_triage" / "run.py"
    if not script.exists():
        _safe_stderr_print(f"[run_case] 未找到分诊脚本 {script}，跳过")
        return
    try:
        proc = subprocess.run(
            [sys.executable, str(script), "--evidence", str(evidence_dir), "--quiet"],
            cwd=str(_PROJECT_ROOT), timeout=600,
            capture_output=True, text=True,
        )
        if proc.stdout:
            _safe_stdout_print(proc.stdout.strip())
        if proc.returncode != 0 and proc.stderr:
            _safe_stderr_print(f"[run_case] 失败分诊异常: {proc.stderr.strip()[:500]}")
    except Exception as e:  # noqa: BLE001
        _safe_stderr_print(f"[run_case] 失败分诊跳过: {e}")


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="多次执行 case.py 并输出稳定性报告")
    parser.add_argument("case", help="case.py 路径")
    parser.add_argument("--runs", type=int, default=None, help="执行次数, 默认读 CASE_META.stability_budget")
    parser.add_argument("--platform", default=None,
                        help="设备平台；默认从 CASE_META 或 driver 推导，需在 platforms.yaml 配置")
    parser.add_argument("--driver", default=None,
                        help="设备驱动；默认由 platforms.yaml 的 default_driver 决定")
    parser.add_argument("--device-id", default=None,
                        help="Android serial 或 iOS UDID；真实设备时必填")
    parser.add_argument("--app-id", default="", help="iOS App bundle id，默认读 CASE_META/appium 配置")
    parser.add_argument("--appium-url", default="", help="Appium Server URL")
    parser.add_argument("--wda-url", default=None, help="预构建 WDA URL；传空字符串禁用")
    parser.add_argument("--platform-version", default="", help="iOS 版本")
    parser.add_argument("--device-name", default="", help="iOS 设备名称")
    parser.add_argument("--reclaim", default="auto", choices=["auto", "force", "reuse"],
                        help="WDA/MJPEG 进程复用策略: auto=复用若存活否则重建(默认); "
                             "force=强制杀旧进程重建; reuse=仅复用, 不存活则报错")
    parser.add_argument("--auto-connect", action="store_true", default=True,
                        help="自动建立设备连接 (iOS: 自动拉起 WDA + 端口转发); 默认开启"
                             "；可扩展为同时支持 云真机 的启动")
    parser.add_argument("--no-auto-connect", dest="auto_connect", action="store_false",
                        help="禁用自动连接 (假设 WDA 已由外部进程管理)")
    parser.add_argument("--auto-release", action="store_true", default=False,
                        help="执行结束后释放 session 占用 (从 session.json 移除 entry); "
                             "不再自动杀 WDA/MJPEG 进程, 批量跑测时可复用 WDA 省去 17s 冷启动")
    parser.add_argument("--stop-wda", action="store_true", default=False,
                        help="执行结束后停止 WDA/MJPEG 转发进程并释放端口注册; "
                             "仅调试完完全清理时使用; 批量跑测不加此参数")
    parser.add_argument("--auto-start-appium", action="store_true", default=True,
                        help="自动启动 Appium server (如未运行); 默认开启"
                             "；可扩展为同时支持 云真机 的启动")
    parser.add_argument("--no-auto-start-appium", dest="auto_start_appium", action="store_false",
                        help="禁用 Appium 自动启动 (假设已由外部管理)")
    parser.add_argument("--stop-appium", action="store_true", default=False,
                        help="执行结束后自动停止由本系统启动的 Appium server")
    parser.add_argument("--stable-device-id", default=None,
                        help="稳定设备 ID (云真机 环境下的纯数字设备 ID, 如 30983); "
                             "云真机 下 adb serial 为 127.0.0.1:xxxx 无法匹配 account_pool, "
                             "此时用此 ID 按 cloud_device_id 查找账号")
    parser.add_argument("--out", default="",
                        help="evidence + 额外日志输出根目录; 默认 <case_dir>/logs/. 指定后日志同步写入 <out>/<case_id>/<timestamp>/run.log")
    parser.add_argument("--no-db-sync", action="store_true", help="跳过数据库结果同步（本地框架测试用）")
    parser.add_argument("--db-sync-tier", action="store_true",
                        help="数据库同步时覆盖已有行的 tier 字段（默认不覆盖，保护 Web UI 人工维护的 tier）")
    parser.add_argument("--no-cos-backup", action="store_true", help="跳过 COS 日志备份（本地框架测试用）")
    parser.add_argument("--record", dest="record", action="store_true", default=True,
                        help="开启每步过程记录 (默认开启)")
    parser.add_argument("--no-record", dest="record", action="store_false",
                        help="关闭过程记录, 不保存 before/after")
    parser.add_argument("--no-video", dest="video", action="store_false", default=True,
                        help="关闭设备端录屏 (multi-device-runner 已开启外层 scrcpy 录屏时使用, "
                             "避免两套录屏写同一个 video.mp4 互相覆盖)")
    parser.add_argument("--annotate", dest="annotate", action="store_true", default=True,
                        help="在执行截图上画点击/滑动标注 (默认开启, 需 PIL)")
    parser.add_argument("--no-annotate", dest="annotate", action="store_false",
                        help="关闭点击标注")
    parser.add_argument("--on-failure-only", action="store_true",
                        help="仅在失败 step 落盘 before/after")
    parser.add_argument("--no-record-xml", dest="record_xml", action="store_false", default=True,
                        help="不落盘 XML (节省磁盘)")
    parser.add_argument("--log-file", default=None,
                        help="主日志文件路径; 不指定则默认 <case_dir>/logs/<timestamp>/run.log")
    parser.add_argument("--log-mode", default="a", choices=["a", "w"],
                        help="日志写入模式: a=追加 (默认), w=覆盖")

    # ── ANR/Crash 监控参数 ──
    parser.add_argument("--crash-monitor", action="store_true", default=None,
                        help="启用 ANR/Crash 监控 (默认从 config.yaml 读取)")
    parser.add_argument("--crash-package", default=None,
                        help="监控的目标包名, 默认从 CASE_META.app_package 读取")
    parser.add_argument("--no-crash-upload", action="store_true",
                        help="禁用 crash/ANR 日志的 COS 上传 (即使配置了 COS 密钥)")

    # ── 日志目录 COS 备份 ──
    parser.add_argument("--upload-logs-cos", action="store_true", default=False,
                        help="启用执行日志目录全量 COS 备份 (默认关闭; "
                             "multi-device-runner 场景由 runner 统一上传, 避免重复)")

    # ── Case 执行前清理 ──
    parser.add_argument("--no-force-stop", action="store_true",
                        help="跳过 case 执行前强制关闭被测应用的步骤")

    # ── 失败自动分诊 ──
    parser.add_argument("--triage", action="store_true",
                        help="执行失败时自动调用 scripts/failure_triage 做「成功基线 vs 失败截图」"
                             "对比分诊，判定是真缺陷还是用例问题（子进程运行，默认关闭）")

    args = parser.parse_args(argv)
    from scripts.multi_device_runner.platform_registry import get_platform_spec

    case_path = Path(args.case).resolve()
    case_dir = case_path.parent

    # ── 提前加载 case_module 以获取 CASE_META (用于采集器日志重定向) ──
    case_module = _load_case_module(case_path)
    case_meta = getattr(case_module, "CASE_META", {})
    args.platform = (
        args.platform
        or case_meta.get("platform")
        or ("ios" if args.driver == "appium" or case_path.name == "case_ios.py" else "android")
    )
    try:
        platform_spec = get_platform_spec(args.platform)
    except ValueError as exc:
        print(f"[run_case] {exc}", file=sys.stderr)
        return 2
    if args.driver is None:
        args.driver = platform_spec.default_driver
    if args.platform == "ios" and args.driver != "appium":
        print("[run_case] platform=ios 必须使用 --driver appium", file=sys.stderr)
        return 2
    if args.platform == "android" and args.driver == "appium":
        print("[run_case] --driver appium 必须使用 platform=ios", file=sys.stderr)
        return 2
    app_id = (
        args.app_id
        or case_meta.get("app_bundle_id")
        or case_meta.get("ios_bundle_id")
        or case_meta.get("bundle_id")
        or case_meta.get("app_package")
        or ""
    )
    variant_id = f"{case_meta.get('id', case_path.stem)}@{args.platform}"
    variant_health_dir = platform_spec.health_path(case_dir).parent

    # ── 日志配置 ──
    from outputs.config import LogConfig, set_log_config
    from outputs.logging_config import setup_logging

    timestamp = time.strftime("%Y%m%d-%H%M%S")

    # 判断是否依赖采集器: 若有 depends_on_collection/collector_case, 将日志写到采集器目录下
    _collection_id = (
        case_meta.get("depends_on_collection")
        or case_meta.get("collector_case", "").replace("collect_", "")
        or None
    )
    if _collection_id:
        # 采集器目录在**模块级**目录下(如 bike_nav/collectors/), 而非用例级目录
        # 使用 CASE_META.domain 获取模块名, 避免路径错误拼接到 case_bike_nav_xxx/collectors/
        _module_name = case_meta.get("domain", case_dir.name)
        if _module_name != case_dir.name:
            # 用例目录 != 模块目录 (如 case_bike_nav_milestone_broadcast vs bike_nav)
            # 修复: 直接使用 case_dir.parent 作为模块目录, 避免重复拼接 domain 名
            module_dir = case_dir.parent
        else:
            module_dir = case_dir
        collector_dir = module_dir / "collectors" / f"collect_{_collection_id}"
        if collector_dir.is_dir():
            logs_dir = collector_dir / "logs" / timestamp
            print(f"[run_case] 检测到采集器依赖: {_collection_id}, 日志重定向 -> {logs_dir}")
        else:
            logs_dir = case_dir / "logs" / timestamp
            print(f"[run_case] 警告: 采集器目录不存在 {collector_dir}, 回退到用例目录")
    else:
        logs_dir = platform_spec.logs_root(case_dir) / timestamp
    if args.out:
        logs_dir = Path(args.out) / case_meta.get("id", case_path.stem) / args.platform / timestamp

    # 主日志文件：--log-file 可指定自定义路径；否则默认 logs_dir/run.log
    if args.log_file is not None and args.log_file.strip() != "":
        primary_log_file = args.log_file
    else:
        primary_log_file = str(logs_dir / "run.log")
    log_cfg = LogConfig(file_path=primary_log_file, file_mode=args.log_mode)
    set_log_config(log_cfg)
    setup_logging(log_cfg)

    # ── 显式占用设备: 整个 runs 期间复用 ──
    driver, entry = _acquire_driver(
        args.driver, args.device_id,
        platform=args.platform,
        app_id=app_id,
        appium_server_url=args.appium_url,
        wda_url=args.wda_url,
        platform_version=args.platform_version,
        device_name=args.device_name,
        auto_connect=args.auto_connect,
        auto_start_appium=args.auto_start_appium,
    )
    print(
        f"[run_case] 已占用设备: platform={args.platform} kind={entry.kind} "
        f"device_id={entry.device_id} owner={entry.owner} variant={variant_id}"
    )

    # 云真机 环境: adb serial 为 127.0.0.1:xxxx, 注入 stable_device_id 供 data_inject 按 cloud_device_id 匹配账号
    if args.stable_device_id:
        driver.stable_device_id = args.stable_device_id
        print(f"[run_case] 已设置 stable_device_id={args.stable_device_id} (云真机 账号匹配用)")

    # ── ANR/Crash 监控: 初始化 monitor (复用所有 run) ──
    crash_monitor = _create_crash_monitor(args, case_meta, entry.device_id)
    runs_n = args.runs or case_meta.get("stability_budget", {}).get("validation_runs", 1)

    # evidence 与主日志必须共享同一个平台隔离的时间戳目录，
    # 否则 iOS 截图会错误落到 Android logs/<timestamp> 下。
    out_root = logs_dir

    results = []
    try:
        for i in range(runs_n):
            # 强制关闭被测应用并回到桌面，确保每次执行前处于干净状态
            if args.driver == "adb" and entry.device_id and not args.no_force_stop:
                _force_stop_app(entry.device_id)

            evidence_dir = out_root / f"run_{i + 1:03d}"
            print(f"[run {i + 1}/{runs_n}] -> {evidence_dir}")
            # 启动录屏 (每次执行独立录一段)
            # 注意: iOS AppiumIOSDriver.start_recording() 不接受参数,
            # Android AdbDriver.start_recording() 同样不接受参数;
            # output_path 在 stop_recording() 时传入.
            # --no-video: 外层 (multi-device-runner) 已开启录屏时关闭内部录屏,
            # 避免两套录屏写同一个 run_xxx/video.mp4 互相覆盖。
            if args.video and hasattr(driver, "start_recording"):
                try:
                    driver.start_recording()
                except Exception:
                    pass
            try:
                # driver 复用; 注意 build_context 内部会调用 driver.connect() (已 connected 时是 noop)
                result = run_once(
                    case_module,
                    driver=driver,
                    evidence_dir=evidence_dir,
                    record_enabled=args.record,
                    annotate_enabled=args.annotate,
                    on_failure_only=args.on_failure_only,
                    record_xml=args.record_xml,
                    crash_monitor=crash_monitor,
                )
            except BaseException as e:
                _safe_print_exc("main")
                error_msg = f"{type(e).__name__}: {e}"
                failure_step = ""
                try:
                    tb = traceback.extract_tb(e.__traceback__)
                    for frame in reversed(tb):
                        fname = frame.filename or ""
                        if "case" in fname and "run_case" not in fname:
                            failure_step = f"{Path(fname).name}:{frame.lineno}:{frame.name}"
                            break
                    if not failure_step and tb:
                        last = tb[-1]
                        failure_step = f"{Path(last.filename or '').name}:{last.lineno}:{last.name}"
                except Exception:
                    pass
                result = {
                    "status": "fail", "elapsed_ms": 0, "evidence_dir": str(evidence_dir),
                    "error": str(e), "error_msg": error_msg[:500],
                    "failure_step": failure_step, "error_type": type(e).__name__,
                }
            _safe_stdout_print(f"   -> {result['status']} ({result['elapsed_ms']} ms)")
            results.append(result)

            # 停止录屏并拉取 video.mp4
            # iOS AppiumIOSDriver.stop_recording(output_path) 需要 output_path 参数;
            # Android ScrcpyDriver.stop_recording(output_path, fps, codec) 同样需要.
            # --no-video 时跳过 (外层 runner 已负责录屏)。
            if args.video and hasattr(driver, "stop_recording"):
                try:
                    video_path = str(evidence_dir / "video.mp4")
                    driver.stop_recording(video_path)
                except Exception:
                    pass

            # ⚡ scrcpy segfault 修复: 每轮结束后清理持久流, 避免 App restart 后 C 扩展层野指针崩溃
            if hasattr(driver, "deactivate_scrcpy_stream"):
                try:
                    driver.deactivate_scrcpy_stream()
                except Exception:
                    pass
    finally:
        # 释放 driver + 移除 session entry
        try:
            driver.close()
        except Exception:
            pass
        try:
            from outputs.tools.debug_cli._session import release_device
            release_device(
                entry.device_id, platform=getattr(entry, "platform", None),
                kind=entry.kind, reason="run_case.py exit",
                stop_wda=args.stop_wda,
                stop_appium=args.stop_appium,
            )
        except Exception:
            pass

    summary = aggregate(results)
    summary["case"] = case_meta.get("id", case_path.stem)
    summary["platform"] = args.platform
    summary["variant_id"] = variant_id
    summary["budget"] = case_meta.get("stability_budget", {})
    summary["device"] = {"platform": args.platform, "kind": entry.kind, "device_id": entry.device_id}
    summary["results"] = results

    summary_path = out_root / "summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    _safe_stdout_print(json.dumps(summary, ensure_ascii=False, indent=2))

    # ── 失败自动分诊（--triage，默认关闭）──
    if args.triage:
        _run_failure_triage(summary)

    # ── 更新 health.json ──
    try:
        from outputs.vigil_core.runtime.health import update_health_json
        _versions = case_meta.get("app_compat", {}).get("verified_versions", [])
        app_version = _versions[0] if _versions else None
        variant_health_dir.mkdir(parents=True, exist_ok=True)
        health_path = update_health_json(
            variant_health_dir,
            results,
            case_meta=case_meta,
            app_version=app_version,
        )
        _safe_stdout_print(f"[run_case] health.json 已更新: {health_path}")
    except Exception as _he:
        _safe_stderr_print(f"[run_case] 警告: health.json 更新失败 ({_he})")

    # ── 同步运行结果到数据库 ──
    if args.no_db_sync:
        _safe_stdout_print("[run_case] 已按 --no-db-sync 跳过数据库同步")
    else:
        try:
            _cid, _stability = _sync_variant_result_to_database(
                case_meta, case_path,
                platform=args.platform,
                pass_rate=summary.get("pass_rate", 0),
                sync_tier=args.db_sync_tier,
            )
            if _cid:
                _safe_stdout_print(f"[run_case] 数据库已更新: id={_cid} "
                                   f"stability={_stability} pass_rate={summary.get('pass_rate', 0)}")
            else:
                _safe_stderr_print("[run_case] 数据库更新跳过（DB 不可用）")
        except Exception as _de:
            _safe_stderr_print(f"[run_case] 数据库更新失败 ({_de})")

    # ── 自动更新 run_success_stats.md ──
    try:
        if args.platform == "android":
            _update_success_stats_md(case_dir, summary)
    except Exception as _se:
        _safe_stderr_print(f"[run_case] 警告: run_success_stats.md 更新失败 ({_se})")

    # 注: 经验沉淀（harvest_experience.py）不再由 run_case 自动触发，
    # 改为由 vigil-script-authoring skill 中 §5.2.1 定义的 LLM 驱动流程按需执行，
    # 避免 _candidates.jsonl 因每次执行而无限增长。
    # 手动触发: PYTHONPATH=. .venv/bin/python .../harvest_experience.py <case.py>

    # ── COS 自动备份（防 AI 误删本地日志/截图）──
    # 每次执行后将全部产物（截图 + 日志 + trace + JSON）上传到 COS。
    # 即使本地文件被误删，COS 中仍有完整副本。
    # COS 不可用时降级跳过，不影响用例执行结果。
    if args.no_cos_backup:
        print("[run_case] 已按 --no-cos-backup 跳过 COS 备份")
    else:
        try:
            cos_result = _upload_logs_to_cos(str(out_root), case_meta.get("id", ""))
            if cos_result:
                hp = variant_health_dir / "health.json"
                if hp.exists():
                    _write_health_cos_info(hp, cos_result)
        except Exception as _ce:
            _safe_stderr_print(f"[run_case] COS 备份失败 ({_ce})，日志仅存本地")

    required = case_meta.get("stability_budget", {}).get("required_pass_rate", 0)
    return 0 if summary["pass_rate"] >= required else 1


if __name__ == "__main__":
    sys.exit(main())
