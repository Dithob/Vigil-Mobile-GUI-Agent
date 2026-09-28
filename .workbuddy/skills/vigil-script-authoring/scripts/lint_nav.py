#!/usr/bin/env python3
"""lint_nav.py: 导航类 (_nav) 采集器 & 离线分析用例专用 Lint.

适用于 test_cases 下所有 *_nav 结尾的目录 (driving_nav / walk_nav / bike_nav / truck_nav ...).

检查规则:
  A) 采集器用例 (*/collectors/*):
     NAV-LINT-C001: CASE_META 必含 route_id / start_point / end_point
     NAV-LINT-C002: [info] 建议导入 orientationHelper (按需, 非强制)
     NAV-LINT-C003: ctx.tap/swipe/open_schema 必须带 description (annotated)
     NAV-LINT-C004: [info] 建议定义自适应坐标辅助函数 (按需, 非强制)
     NAV-LINT-C005: 必须有截图打 tag 机制 (_capture_with_tag)
     NAV-LINT-C006: [info] 双模式采集覆盖 (按需, 横竖屏非所有路线必选)
     NAV-LINT-C007: [critical] 采集器 tier 必须为 "collector"

  B) 离线分析用例 (case_lane_level_* / case_*/):
     NAV-LINT-A001: CASE_META 必含 depends_on_collection / collector_case
     NAV-LINT-A002: phase 字段必须是 "analysis"
     NAV-LINT-A003: 必须使用 helpers.load_screenshots() 加载产物
     NAV-LINT-A004: 必须使用 tag 筛选机制定位目标截图
     NAV-LINT-A005: [error] 离线分析用例禁止设备操作 (ctx.tap/swipe/input_text)
     NAV-LINT-A006: [critical] 分析步骤必须有执行流程日志 (step log)
     NAV-LINT-A007: [warning] 异常处理必须记录完整错误原因 (error context)
     NAV-LINT-A008: [warning] 断言/验证失败必须输出对比上下文 (assertion context)
     NAV-LINT-A009: [critical] 导航离线分析用例 tier 必须包含 "nav"
                    (可组合 baseline/greytest, 多值逗号分隔,
                     如 "nav" / "nav,baseline", 与数据库 FIND_IN_SET 约定一致)

用法:
    python lint_nav.py outputs/test_cases/driving_nav/
    python lint_nav.py outputs/test_cases/walk_nav/
    python lint_nav.py outputs/test_cases/*/  # 扫描所有 _nav
    python lint_nav.py --json --fail-on critical path/to/case.py
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


# ==================== 数据结构 ====================


class NavIssue:
    """导航类用例 Issue."""

    def __init__(self, code: str, message: str, lineno: int = 0,
                 severity: str = "error", category: str = "generic"):
        self.code = code
        self.message = message
        self.lineno = lineno
        self.severity = severity
        self.category = category  # "collector" | "analysis" | "common"

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "lineno": self.lineno,
            "severity": self.severity,
            "category": self.category,
        }

    def format(self, file: Path) -> str:
        sev_tag = f"[{self.severity.upper()}] " if self.severity in (
            "critical", "warning", "info") else ""
        return f"{file}:{self.lineno or 0}: {sev_tag}[{self.code}] {self.message}"


# ==================== 用例类型识别 ====================


def detect_case_type(path: Path, src: str, tree: ast.AST) -> str:
    """识别用例类型: collector / analysis / generic.
    
    判断规则:
      - collectors/ 目录下 -> "collector"
      - CASE_META.phase == "analysis" -> "analysis"
      - case_meta 含 depends_on_collection -> "analysis"
      - 文件名匹配离线分析模式 -> "analysis" (需确认无设备操作)
      - 其他 -> "generic"
    """
    path_str = str(path)
    if "/collectors/" in path_str or "\\collectors\\" in path_str:
        return "collector"

    case_meta = _extract_case_meta(tree)
    if case_meta and case_meta.get("phase") == "analysis":
        return "analysis"
    if case_meta and "depends_on_collection" in case_meta:
        return "analysis"

    # 文件名模式匹配离线分析用例
    stem = path.parent.name.lower()
    if any(kw in stem for kw in ("lane_level_", "intersection_", "speedometer_",
                                  "tunnel_", "service_area")):
        if not _has_device_operations(tree):
            return "analysis"

    return "generic"


# ==================== AST 工具函数 ====================


def _extract_case_meta(tree: ast.AST) -> Optional[dict]:
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "CASE_META":
                    try:
                        value = ast.literal_eval(node.value)
                    except Exception:
                        return {"__invalid_literal__": True, "__lineno__": node.lineno}
                    if isinstance(value, dict):
                        value["__lineno__"] = node.lineno
                        return value
    return None


def _call_qualname(call: ast.Call) -> str:
    func = call.func
    parts: List[str] = []
    while isinstance(func, ast.Attribute):
        parts.append(func.attr)
        func = func.value
    if isinstance(func, ast.Name):
        parts.append(func.id)
    return ".".join(reversed(parts))


def _get_kw_str(call: ast.Call, name: str) -> Optional[str]:
    """提取调用中关键字参数的字符串值.
    
    支持:
      - 字符串字面量: description="hello" → "hello"
      - f-string: description=f"hello {x}" → "<f-string>"
      - 变量引用: description=desc_var → "<dynamic>"
      
    返回 None 表示参数不存在或无法提取.
    """
    for kw in call.keywords:
        if kw.arg != name:
            continue
        # 字符串字面量
        if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
            return kw.value.value
        # f-string
        if isinstance(kw.value, ast.JoinedStr):
            return "<f-string>"
        # 变量引用 (动态值, 运行时确定)
        if isinstance(kw.value, ast.Name):
            return f"<dynamic:{kw.value.id}>"
    return None


def _has_device_operations(tree: ast.AST) -> bool:
    device_ops = {"ctx.tap", "ctx.long_press", "ctx.swipe",
                  "ctx.input_text", "ctx.open_schema", "ctx.press_back"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_qualname(node) in device_ops:
            return True
    return False


def _find_function_defs(tree: ast.AST) -> List[ast.FunctionDef]:
    return [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]


def _find_import_names(tree: ast.AST) -> Set[str]:
    names: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.add(node.module)
    return names


def _get_func_source(src: str, node: ast.AST) -> str:
    """获取节点对应的源代码文本."""
    if hasattr(node, "lineno") and hasattr(node, "end_lineno"):
        lines = src.splitlines(True)
        start = max(0, (node.lineno or 1) - 1)
        end = min(len(lines), (node.end_lineno or len(lines)))
        return "".join(lines[start:end])
    return ""


# ==================== 采集器专用检查 ====================


def check_collector(path: Path, src: str, tree: ast.AST) -> List[NavIssue]:
    """A) 采集器用例检查."""
    issues: List[NavIssue] = []
    case_meta = _extract_case_meta(tree)

    # --- NAV-LINT-C001: CASE_META 路线信息 ---
    issues.extend(_check_collector_route_info(case_meta))

    # --- NAV-LINT-C002: orientation_helper 导入 ---
    issues.extend(_check_collector_orientation(src, tree))

    # --- NAV-LINT-C003: 操作 description (annotated) ---
    issues.extend(_check_collector_description(tree))

    # --- NAV-LINT-C004: 自适应坐标辅助函数 ---
    issues.extend(_check_collector_adaptive_coords(tree))

    # --- NAV-LINT-C005: 截图打 tag 机制 ---
    issues.extend(_check_collector_tag_capture(tree))

    # --- NAV-LINT-C006: 双模式交互流程 ---
    issues.extend(_check_collector_dual_mode(src, tree))

    # --- NAV-LINT-C007: 采集器 tier 检查 ---
    issues.extend(_check_collector_tier(case_meta))

    return issues


def _check_collector_tier(case_meta: Optional[dict]) -> List[NavIssue]:
    """NAV-LINT-C007: 采集器用例 tier 必须为 "collector".

    采集器是数据采集专用用例 (非功能验证), 不参与功能回归分层
    (smoke/baseline/greytest/regression), 必须显式标记为 collector,
    避免被误编排进功能回归任务.
    """
    if not case_meta:
        return []

    lineno = case_meta.get("__lineno__", 1)
    tier = case_meta.get("tier")

    if not tier:
        return [NavIssue(
            "NAV-LINT-C007",
            "采集器 CASE_META 缺少 tier 字段, 采集器必须设置 tier='collector'",
            lineno=lineno, severity="critical", category="collector"
        )]
    if tier != "collector":
        return [NavIssue(
            "NAV-LINT-C007",
            f"采集器 tier='{tier}' 不正确, 采集器必须设置 tier='collector' "
            "(采集器是数据采集专用用例, 不参与功能回归分层)",
            lineno=lineno, severity="critical", category="collector"
        )]
    return []


def _check_collector_route_info(case_meta: Optional[dict]) -> List[NavIssue]:
    """NAV-LINT-C001: 采集器 CASE_META 必须包含路线信息."""
    if not case_meta:
        return [NavIssue(
            "NAV-LINT-C001",
            "采集器缺少 CASE_META，无法验证路线信息完整性",
            severity="critical", category="collector"
        )]

    lineno = case_meta.get("__lineno__", 1)
    required = {"route_id", "start_point", "end_point"}
    missing = required - set(case_meta.keys())
    
    issues: List[NavIssue] = []
    if missing:
        issues.append(NavIssue(
            "NAV-LINT-C001",
            f"采集器 CASE_META 缺少路线信息字段: {sorted(missing)} "
            "(必填: route_id, start_point, end_point)",
            lineno=lineno, severity="critical", category="collector"
        ))
    return issues


def _check_collector_orientation(src: str, tree: ast.AST) -> List[NavIssue]:
    """NAV-LINT-C002: [info] 采集器 orientation 支持检查 (按需, 非强制).

    横竖屏是路线级可选特性, 不是所有导航用例都需要支持.
    仅当路线需求明确要求横竖屏时才需要导入 orientation_helper.
    """
    imports = _find_import_names(tree)
    
    has_orientation_import = any(
        "orientation" in imp.lower() or "orient_helper" in imp.lower()
        for imp in imports
    )
    
    has_landscape_logic = bool(re.search(
        r'set_device_orientation.*landscape|orientation.*=.*"landscape"|'
        r'orientation_helper\.set_device',
        src, re.I
    ))

    has_portrait_logic = bool(re.search(r'portrait|竖屏', src))

    issues: List[NavIssue] = []

    if not has_orientation_import and not has_landscape_logic and not has_portrait_logic:
        issues.append(NavIssue(
            "NAV-LINT-C002",
            "采集器未检测到横竖屏切换逻辑. "
            "如该路线需求包含横竖屏测试, 建议添加 orientation_helper 支持 (非强制).",
            severity="info", category="collector"
        ))
    elif has_orientation_import or has_landscape_logic:
        if not has_portrait_logic:
            issues.append(NavIssue(
                "NAV-LINT-C002",
                "检测到横屏相关代码但缺少竖屏回退逻辑. 如需双模式请补全.",
                severity="info", category="collector"
            ))

    return issues


def _check_collector_description(tree: ast.AST) -> List[NavIssue]:
    """NAV-LINT-C003: 所有操作必须带 description (annotated 截图)."""
    actions = {"ctx.tap", "ctx.long_press", "ctx.swipe", 
               "ctx.input_text", "ctx.open_schema", "ctx.double_tap",
               "ctx.pinch_out", "ctx.pinch_in", "ctx.pinch_out_u2", "ctx.pinch_in_u2"}
    
    locator_re = re.compile(r"\[locator=L[1-5](?:[+\-]>?L[1-5])*\s+[^\]]+\]")
    issues: List[NavIssue] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        qn = _call_qualname(node)
        if qn not in actions:
            continue
        
        desc = _get_kw_str(node, "description")
        if not desc:
            issues.append(NavIssue(
                "NAV-LINT-C003",
                f"操作 {qn} 缺少 description 参数 (无法生成 annotated 截图). "
                f"格式: description='[locator=Lx strategy_code] 操作描述'",
                lineno=node.lineno, severity="critical", category="collector"
            ))
        elif not desc.startswith("<") and not locator_re.search(desc):
            # 仅对静态字符串检查 locator 格式; 跳过 f-string 和动态变量
            issues.append(NavIssue(
                "NAV-LINT-C003",
                f"操作 {qn} 的 description 缺少 [locator=Lx strategy_code] 标记. "
                f"当前: '{desc[:60]}...'",
                lineno=node.lineno, severity="warning", category="collector"
            ))

    return issues


def _check_collector_adaptive_coords(tree: ast.AST) -> List[NavIssue]:
    """NAV-LINT-C004: [info] 自适应坐标辅助函数建议 (按需, 非强制).

    自适应坐标函数 (_screen_relative_tap / _screen_relative_swipe) 是可选的最佳实践,
    用于跨设备分辨率兼容. 简单用例或固定设备可使用硬编码坐标.
    仅当需要多设备兼容时才建议添加.
    """
    func_names = {_f.name for _f in _find_function_defs(tree)}

    has_relative_tap = any(
        n.startswith("_") and ("relative" in n.lower() or "adaptive" in n.lower())
        and "tap" in n.lower()
        for n in func_names
    )
    has_relative_swipe = any(
        n.startswith("_") and ("relative" in n.lower() or "adaptive" in n.lower())
        and "swipe" in n.lower()
        for n in func_names
    )

    issues: List[NavIssue] = []
    if not has_relative_tap and not has_relative_swipe:
        issues.append(NavIssue(
            "NAV-LINT-C004",
            "采集器未定义自适应坐标辅助函数. "
            "如需跨设备兼容, 建议添加 _screen_relative_tap/_swipe (非强制).",
            severity="info", category="collector"
        ))

    return issues


def _check_collector_tag_capture(tree: ast.AST) -> List[NavIssue]:
    """NAV-LINT-C005: 采集器必须有截图打 tag 机制."""
    func_names = {_f.name for _f in _find_function_defs(tree)}
    
    has_capture_with_tag = any(
        "tag" in n.lower() and "capture" in n.lower()
        for n in func_names
    )

    src_lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            qn = _call_qualname(node)
            if "capture" in qn:
                for kw in node.keywords:
                    if kw.arg == "tag":
                        src_lines.append(node.lineno)
                        break

    issues: List[NavIssue] = []
    if not has_capture_with_tag and not src_lines:
        issues.append(NavIssue(
            "NAV-LINT-C005",
            "采集器未发现截图打 tag 机制 (_capture_with_tag 或 capture(tag=...)). "
            "后续离线分析用例依赖 tag 定位关键状态截图, 缺失会导致分析链断裂.",
            severity="critical", category="collector"
        ))

    return issues


def _check_collector_dual_mode(src: str, tree: ast.AST) -> List[NavIssue]:
    """NAV-LINT-C006: [info] 双模式采集覆盖检查 (按需, 非强制).

    仅在路线需求明确要求横竖屏双方向采集时才需要同时支持 portrait + landscape.
    """
    has_portrait = bool(re.search(r'\bportrait\b', src, re.I))
    has_landscape = bool(re.search(r'\blandscape\b', src, re.I))
    has_orientation_param = bool(
        re.search(r'orientation\s*=\s*["\']?(portrait|landscape)', src, re.I)
    )

    issues: List[NavIssue] = []
    if not has_portrait and not has_landscape and not has_orientation_param:
        return issues

    if has_portrait and has_landscape:
        pass
    elif has_portrait or has_landscape:
        issues.append(NavIssue(
            "NAV-LINT-C006",
            f"采集器仅支持{'竖屏' if has_portrait else '横屏'}模式. "
            f"如路线需求要求双方向覆盖, 建议补充{'横屏' if has_portrait else '竖屏'}采集路径.",
            severity="info", category="collector"
        ))

    return issues


# ==================== 离线分析用例专用检查 ====================


def check_analysis(path: Path, src: str, tree: ast.AST) -> List[NavIssue]:
    """B) 离线分析用例检查 (含增强日志规范)."""
    issues: List[NavIssue] = []
    case_meta = _extract_case_meta(tree)

    # --- 基础规则 ---
    issues.extend(_check_analysis_dependency(case_meta))
    issues.extend(_check_analysis_phase(case_meta))
    issues.extend(_check_analysis_load_method(tree))
    issues.extend(_check_analysis_tag_filter(tree))
    issues.extend(_check_analysis_no_device_ops(tree))

    # --- 增强日志规则 (新增) ---
    issues.extend(_check_analysis_step_logging(src, tree))   # A006
    issues.extend(_check_analysis_error_context(src, tree))   # A007
    issues.extend(_check_analysis_assertion_context(src, tree))  # A008

    # --- 分层规则 ---
    issues.extend(_check_analysis_tier(case_meta))            # A009

    return issues


def _normalize_tiers(tier):
    """tier 归一化为取值集合 (与 lint_case.normalize_tiers 逻辑一致).

    多值组合分隔符为 "," (与数据库 cases.tier 的 FIND_IN_SET 筛选 /
    split(",") 枚举约定一致); "+" 作为宽容输入一并接受.
    支持: "nav" / "nav,baseline" / "nav+baseline" / ["nav", "baseline"];
    非法类型返回 None; 含空组合项返回空集.
    """
    if isinstance(tier, str):
        parts = [p.strip() for p in tier.replace("+", ",").split(",")]
        if any(not p for p in parts):
            return set()
        return set(parts)
    if isinstance(tier, list):
        parts = []
        for item in tier:
            if not isinstance(item, str):
                return None
            parts.extend(p.strip() for p in item.replace("+", ",").split(","))
        if any(not p for p in parts):
            return set()
        return set(parts)
    return None


def _check_analysis_tier(case_meta: Optional[dict]) -> List[NavIssue]:
    """NAV-LINT-A009: 导航离线分析用例 tier 必须包含 "nav".

    导航离线分析用例基于采集产物做 UI 验证 (截图 OCR/模板匹配),
    属导航专用分层. tier 归一化后必须含 "nav"; 可同时组合 baseline
    (基线回归) 或 greytest (灰度验证), 如 "nav" / "nav+baseline" /
    "nav+greytest" / ["nav", "baseline"]. 不允许其他取值.
    """
    if not case_meta:
        return []

    lineno = case_meta.get("__lineno__", 1)
    tier = case_meta.get("tier")

    if not tier:
        return [NavIssue(
            "NAV-LINT-A009",
            "导航离线分析用例 CASE_META 缺少 tier 字段, 必须包含 'nav' "
            "(可组合 baseline/greytest, 多值逗号分隔, 如 'nav' / 'nav,baseline')",
            lineno=lineno, severity="critical", category="analysis"
        )]

    tiers = _normalize_tiers(tier)
    if tiers is None:
        return [NavIssue(
            "NAV-LINT-A009",
            f"tier 类型不合法 ({type(tier).__name__}), 必须为字符串或字符串列表",
            lineno=lineno, severity="critical", category="analysis"
        )]

    allowed_extra = {"baseline", "greytest"}
    problems = []
    if "nav" not in tiers:
        problems.append("缺少 'nav'")
    extra = tiers - {"nav"} - allowed_extra
    if extra:
        problems.append(f"非法组合项 {sorted(extra)} (仅可组合 baseline/greytest)")
    if not tiers:
        problems.append("空值")

    if problems:
        return [NavIssue(
            "NAV-LINT-A009",
            f"导航离线分析用例 tier={tier!r} 不合法: {'; '.join(problems)}; "
            "正确写法(多值逗号分隔): 'nav' / 'nav,baseline' / 'nav,greytest' / ['nav', 'baseline']",
            lineno=lineno, severity="critical", category="analysis"
        )]
    return []


def _check_analysis_dependency(case_meta: Optional[dict]) -> List[NavIssue]:
    """NAV-LINT-A001: 离线分析用例必须声明对采集器的依赖."""
    if not case_meta:
        return [NavIssue(
            "NAV-LINT-A001",
            "离线分析用例缺少 CASE_META, 无法验证依赖关系",
            severity="critical", category="analysis"
        )]

    lineno = case_meta.get("__lineno__", 1)
    required = {"depends_on_collection", "collector_case"}
    missing = required - set(case_meta.keys())

    issues: List[NavIssue] = []
    if missing:
        issues.append(NavIssue(
            "NAV-LINT-A001",
            f"离线分析用例 CASE_META 缺少依赖声明: {sorted(missing)} "
            "(必填: depends_on_collection=路线ID, collector_case=采集器目录)",
            lineno=lineno, severity="critical", category="analysis"
        ))
    return issues


def _check_analysis_phase(case_meta: Optional[dict]) -> List[NavIssue]:
    """NAV-LINT-A002: 离线分析用例 phase 必须是 analysis."""
    if not case_meta:
        return []

    lineno = case_meta.get("__lineno__", 1)
    phase = case_meta.get("phase")

    issues: List[NavIssue] = []
    if not phase:
        issues.append(NavIssue(
            "NAV-LINT-A002",
            "离线分析用例 CASE_META 缺少 phase 字段, 应设置为 'analysis'",
            lineno=lineno, severity="critical", category="analysis"
        ))
    elif phase != "analysis":
        issues.append(NavIssue(
            "NAV-LINT-A002",
            f"离线分析用例 phase='{phase}', 应设置为 'analysis'",
            lineno=lineno, severity="warning", category="analysis"
        ))
    return issues


def _check_analysis_load_method(tree: ast.AST) -> List[NavIssue]:
    """NAV-LINT-A003: 离线分析用例应使用标准加载方式."""
    has_standard_load = False
    
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            qn = _call_qualname(node)
            if "load_screenshot" in qn:
                has_standard_load = True

    issues: List[NavIssue] = []
    if not has_standard_load:
        issues.append(NavIssue(
            "NAV-LINT-A003",
            "未检测到标准的截图产物加载方法. "
            "推荐使用 helpers.load_screenshots(route_id) 或读取 manifest.json",
            severity="info", category="analysis"
        ))
    return issues


def _check_analysis_tag_filter(tree: ast.AST) -> List[NavIssue]:
    """NAV-LINT-A004: 离线分析用例应通过 tag 筛选目标截图."""
    has_tag_filter = False
    
    for node in ast.walk(tree):
        if isinstance(node, (ast.ListComp, ast.GeneratorExp)):
            src_text = ast.dump(node)
            if '"tag"' in src_text or "'tag'" in src_text:
                has_tag_filter = True
                break
        
        if isinstance(node, ast.Compare):
            src_text = ast.dump(node)
            if ('tag' in src_text and ('==' in src_text or 'in' in src_text)):
                has_tag_filter = True
                break

    issues: List[NavIssue] = []
    if not has_tag_filter:
        issues.append(NavIssue(
            "NAV-LINT-A004",
            "离线分析用例未检测到 tag 筛选机制. "
            "建议通过 screenshot['tag'] == 'target_tag' 定位关键状态截图.",
            severity="warning", category="analysis"
        ))
    return issues


def _check_analysis_no_device_ops(tree: ast.AST) -> List[NavIssue]:
    """NAV-LINT-A005: [error] 离线分析用例禁止设备操作."""
    device_ops = {
        "ctx.tap": "点击操作",
        "ctx.long_press": "长按操作",
        "ctx.swipe": "滑动操作",
        "ctx.input_text": "文本输入",
        "ctx.open_schema": "Schema跳转",
        "ctx.press_back": "返回键",
        "ctx.double_tap": "双击操作",
        "ctx.pinch_out": "放大操作",
        "ctx.pinch_in": "缩小操作",
    }

    issues: List[NavIssue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        qn = _call_qualname(node)
        if qn in device_ops:
            desc = device_ops[qn]
            issues.append(NavIssue(
                "NAV-LINT-A005",
                f"离线分析用例不应包含设备操作: {qn} ({desc}). "
                f"离线分析应对已有截图产物做 OCR/视觉验证, 不操作设备.",
                lineno=node.lineno, severity="error", category="analysis"
            ))

    return issues


# ==================== 离线分析增强日志检查 (A006~A008) ====================


def _check_analysis_step_logging(src: str, tree: ast.AST) -> List[NavIssue]:
    """NAV-LINT-A006: [critical] 离线分析步骤必须有执行流程日志.

    要求每个 _stepN_xxx 函数内部至少包含一条 step logging 语句,
    用于记录当前正在执行的步骤名称、输入数据和处理进度.
    
    合格示例:
        logger.info(f"[step_2_verify_lane] 开始验证车道级引导...")
        print(f"[STEP-2] 正在分析 lane_info: {lane_data}")
        logging.info(f"Step 3/5: 匹配路口形态")
    
    不合格: 函数体中无任何 logging/print/logger/info 调用.
    """
    issues: List[NavIssue] = []

    for func_node in _find_function_defs(tree):
        # 只检查 _step 开头的分析步骤函数
        if not func_node.name.startswith("_step"):
            continue

        func_src = _get_func_source(src, func_node)
        if not func_src:
            continue

        # 检测是否有 step logging 模式
        step_log_patterns = [
            r'(?:logger|logging)\.(?:info|debug|warning).*?(?:step|步骤|阶段)',
            r'(?:print|log).*?[Ss][Tt][Ee][Pp]',           # print(...step...) / print(f"...STEP...")
            rf'(?:logger|logging)\.(?:info|debug).*?["\'].*(?:{re.escape(func_node.name)}|\[\w*step\w*\])',
            r'f["\'].*?\[(?:STEP|step|Step)',               # f"[STEP-x]" / f"[step_xxx]"
        ]

        has_step_log = any(re.search(p, func_src, re.I) for p in step_log_patterns)

        if not has_step_log:
            issues.append(NavIssue(
                "NAV-LINT-A006",
                f"分析步骤函数 {func_node.name} 缺少执行流程日志. "
                f"每个步骤函数内应有 logger.info(f'[{func_node.name}] ...') 记录执行进度, "
                f"便于定位分析链中的瓶颈和失败点.",
                lineno=func_node.lineno, severity="critical", category="analysis"
            ))

    return issues


def _check_analysis_error_context(src: str, tree: ast.AST) -> List[NavIssue]:
    """NAV-LINT-A007: [warning] 异常处理必须记录完整错误原因.

    要求 except 分支中必须包含带上下文的错误日志,
    不能仅用 bare except 或 pass 吞掉异常.
    
    合格示例:
        except Exception as e:
            logger.error(f"[verify_speed] OCR识别失败: {e}, input={img_path}")
        except (ValueError, KeyError) as e:
            logger.warning(f"字段解析异常: {e}, raw={raw_data}")
    
    不合格:
        except Exception as e:
            logger.error("解析失败")          # 无 e 变量内容
        except:
            pass                              # bare except + pass
    """
    issues: List[NavIssue] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue

        # bare except (无类型)
        if node.type is None:
            issues.append(NavIssue(
                "NAV-LINT-A007",
                f"使用了 bare except (第{node.lineno}行), 建议指定具体异常类型如 Exception / ValueError.",
                lineno=node.lineno, severity="warning", category="analysis"
            ))
            continue

        # 检查 except body 是否有意义的错误处理
        body_src = ""
        for child in node.body:
            body_src += _get_func_source(src, child) or ""

        # 如果 body 为空或只有 pass
        body_stripped = body_src.strip()
        if not body_stripped or body_stripped == "pass\n":
            issues.append(NavIssue(
                "NAV-LINT-A007",
                f"except 分支(第{node.lineno}行)仅有 pass 或空体, 异常被静默吞掉. "
                f"建议添加: logger.error(f'[func_name] 操作描述失败: {{e}}')",
                lineno=node.lineno, severity="warning", category="analysis"
            ))
            continue

        # 有变量名但日志中未引用
        if node.name:
            var_name = node.name
            # 检查是否在日志/打印语句中引用了异常变量
            has_error_ref = bool(re.search(
                rf'(?:logger|logging|print|log).*?{re.escape(var_name)}[^_\w]',
                body_src, re.I
            ))
            
            has_logger_call = bool(re.search(
                r'(?:logger|logging)\.(?:error|exception|warning|critical)',
                body_src, re.I
            ))

            if has_logger_call and not has_error_ref:
                issues.append(NavIssue(
                    "NAV-LINT-A007",
                    f"except 分支(第{node.lineno}行)有日志调用但未包含异常变量 '{var_name}' 的详细信息. "
                    f"建议: logger.error(f'...失败原因: {var_name}')",
                    lineno=node.lineno, severity="warning", category="analysis"
                ))

    return issues


def _check_analysis_assertion_context(src: str, tree: ast.AST) -> List[NavIssue]:
    """NAV-LINT-A008: [warning] 断言/验证失败必须输出对比上下文.

    当断言或条件验证失败时, 需要输出实际值与期望值的对比信息,
    方便快速定位差异根因.
    
    合格示例:
        assert actual_count == expected_count, \
            f"POI数量不符: expected={expected_count}, actual={actual_count}, route={route_id}"
        
        if lane_text != expected:
            logger.warning(f"车道文字不匹配: expected='{expected}', got='{lane_text}', "
                          f"img={img_file}")
    
    不合格:
        assert result is not None                    # 无失败消息
        if actual != expected: raise ValueError()     # 无对比详情
    """
    issues: List[NavIssue] = []

    # 检查 assert 语句
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            # Assert 有 msg 参数则 OK
            if node.msg:
                continue
            
            # 尝试获取 assert 表达式源码
            assert_src = _get_assert_expr_src(src, node)
            issues.append(NavIssue(
                "NAV-LINT-A008",
                f"assert 语句(第{node.lineno}行)缺少失败上下文消息. "
                f"建议: assert {assert_src}, f'断言失败: expected=X, actual={{actual}}'",
                lineno=node.lineno, severity="warning", category="analysis"
            ))

    # 检查 Raise 语句 (if cond: raise Error("msg"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Raise):
            if isinstance(node, ast.If):
                # 检查 if 体末尾是否有 raise 且 raise 有消息参数
                issues.extend(_check_if_raise_with_context(src, node))
            continue

        if not isinstance(node.exc, ast.Call):
            continue
        exc_call = node.exc
        # raise SomeError() 无参数
        if not exc_call.args and not exc_call.keywords:
            # 检查是否有字符串常量作为第一个参数
            issues.append(NavIssue(
                "NAV-LINT-A008",
                f"raise 语句(第{node.linENO}行)异常对象无描述信息. "
                f"建议: raise AssertionError(f'验证失败: expected=X, actual=Y')",
                lineno=node.lineno, severity="warning", category="analysis"
            ))

    return issues


def _get_assert_expr_src(src: str, assert_node: ast.Assert) -> str:
    """提取 assert 表达式的源码文本."""
    lines = src.splitlines(True)
    if assert_node.lineno:
        line_idx = max(0, assert_node.lineno - 1)
        line = lines[line_idx].strip()
        # 移除 assert 关键字
        m = re.match(r'\s*assert\s+(.+)', line)
        if m:
            expr = m.group(1)
            # 移除可能的 , msg 部分
            if ',' in expr:
                expr = expr.rsplit(',', 1)[0]
            return expr.strip()[:80]
    return "<expression>"


def _check_if_raise_with_context(src: str, if_node: ast.If) -> List[NavIssue]:
    """检查 if 条件分支中的 raise 是否有上下文消息."""
    issues: List[NavIssue] = []

    # 查找 if body 中最后一个语句是否是 raise
    last_stmt = if_node.body[-1] if if_node.body else None
    if last_stmt and isinstance(last_stmt, ast.Raise):
        if isinstance(last_stmt.exc, ast.Call):
            call = last_stmt.exc
            if not call.args and not call.keywords:
                issues.append(NavIssue(
                    "NAV-LINT-A008",
                    f"条件判断后的 raise(第{last_stmt.lineno}行)无描述信息. "
                    f"建议: raise AssertionError(f'验证失败: condition={{cond}}, value={{val}}')",
                    lineno=last_stmt.lineno, severity="warning", category="analysis"
                ))

    return issues


# ==================== 主入口 ====================


def lint_file(path: Path) -> List[NavIssue]:
    """单个文件检查入口."""
    src = path.read_text(encoding="utf-8")
    
    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError as e:
        return [NavIssue(
            "NAV-LINT-PARSE", f"SyntaxError: {e.msg}",
            lineno=e.lineno or 0, severity="error"
        )]

    case_type = detect_case_type(path, src, tree)

    if case_type == "collector":
        return check_collector(path, src, tree)
    elif case_type == "analysis":
        return check_analysis(path, src, tree)
    else:
        # 通用 _nav 用例: 同时运行两套检查 (降低级别)
        issues = []
        for issue in check_collector(path, src, tree):
            if issue.severity in ("error", "critical"):
                issue.severity = "warning"
            issues.append(issue)
        for issue in check_analysis(path, src, tree):
            if issue.severity in ("error", "critical"):
                issue.severity = "warning"
            issues.append(issue)
        
        if not issues:
            issues.append(NavIssue(
                "NAV-LINT-INFO",
                f"用例被识别为通用类型 (非采集器/离线分析), 仅执行宽松检查. "
                f"如需完整检查, 请将用例放入 collectors/ 目录或设置 CASE_META.phase='analysis'",
                severity="info", category="common"
            ))
        
        return issues


# ==================== CLI ====================


_SEVERITY_RANK = {"info": 0, "warning": 1, "critical": 2, "error": 3}


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="导航类 (_nav) 采集器 & 离线分析用例专用 Lint",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  %(prog)s outputs/test_cases/driving_nav/          # 扫描 driving_nav 模块
  %(prog)s outputs/test_cases/walk_nav/             # 扫描 walk_nav 模块
  %(prog)s outputs/test_cases/truck_nav/            # 扫描 truck_nav 模块
  %(prog)s outputs/test_cases/*/                    # 扫描所有 _nav 目录
  %(prog)s --json --fail-on critical path/to/case.py      # JSON 输出 + CI 阻断

适用范围:
  所有 test_cases 下以 _nav 结尾的目录 (driving_nav, walk_nav, bike_nav, truck_nav ...)
"""
    )
    parser.add_argument("paths", nargs="+", help="case.py 文件或目录")
    parser.add_argument("--json", action="store_true", help="JSON 格式输出")
    parser.add_argument("--fail-on", choices=["error", "critical", "warning", "info"],
                        default="error", help="退出码门槛 (默认 error)")
    parser.add_argument("--category", choices=["all", "collector", "analysis"],
                        default="all", help="只检查指定类别")
    args = parser.parse_args(argv)

    targets: List[Path] = []
    for p in args.paths:
        path = Path(p)
        if path.is_dir():
            # 同时扫描 Android case.py 和 iOS case_ios.py
            targets.extend(path.rglob("case.py"))
            targets.extend(path.rglob("case_ios.py"))
        elif path.is_file():
            targets.append(path)

    all_issues: List[tuple] = []
    for path in targets:
        for issue in lint_file(path):
            if args.category != "all" and issue.category != args.category:
                continue
            all_issues.append((path, issue))

    if args.json:
        print(json.dumps(
            [{"file": str(p), **iss.to_dict()} for p, iss in all_issues],
            ensure_ascii=False, indent=2
        ))
    else:
        from collections import Counter
        cat_count = Counter(iss.category for _, iss in all_issues)
        sev_count = Counter(iss.severity for _, iss in all_issues)
        
        for path, issue in all_issues:
            print(issue.format(path))

        if all_issues:
            print(f"\n{'=' * 70}")
            print(f"[nav lint summary]")
            print(f"{'=' * 70}")
            
            for cat in ("collector", "analysis", "common"):
                if cat_count.get(cat):
                    print(f"  [{cat}] {cat_count[cat]} issues")
            
            sev_line = ", ".join(
                f"{k}={sev_count[k]}" 
                for k in ("error", "critical", "warning", "info") 
                if sev_count[k]
            )
            print(f"  [severity] {sev_line}")
            
            hints = {
                # --- 采集器规则 ---
                "NAV-LINT-C001": "采集器路线信息完整性",
                "NAV-LINT-C002": "[info] 横竖屏支持 (按需)",
                "NAV-LINT-C003": "操作 annotated 描述",
                "NAV-LINT-C004": "[info] 自适应坐标 (按需)",
                "NAV-LINT-C005": "截图打 tag 机制",
                "NAV-LINT-C006": "[info] 双模式采集 (按需)",
                # --- 离线分析基础规则 ---
                "NAV-LINT-A001": "采集器依赖声明",
                "NAV-LINT-A002": "phase 标识",
                "NAV-LINT-A003": "标准产物加载",
                "NAV-LINT-A004": "tag 筛选定位",
                "NAV-LINT-A005": "[error] 禁止设备操作 (离线)",
                # --- 离线分析增强日志规则 (新增) ---
                "NAV-LINT-A006": "[critical] 步骤执行流程日志",
                "NAV-LINT-A007": "[warning] 异常错误原因记录",
                "NAV-LINT-A008": "[warning] 断言对比上下文",
            }
            
            rule_codes = {iss.code for _, iss in all_issues}
            active_hints = {k: v for k, v in hints.items() if k in rule_codes}
            if active_hints:
                print(f"\n[active rules]")
                for code, desc in sorted(active_hints.items()):
                    print(f"  {code}: {desc}")

    threshold = _SEVERITY_RANK[args.fail_on]
    fail = any(_SEVERITY_RANK.get(iss.severity, 0) >= threshold for _, iss in all_issues)
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
