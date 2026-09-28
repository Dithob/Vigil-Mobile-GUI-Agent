#!/usr/bin/env python3
"""lint_case.py: case.py 静态检查 (Skill 入口).

严重等级 (severity):
    error    : 阻塞缺陷, 默认让 main 退出 1.
    critical : 强烈不推荐写法, 默认不阻塞退出码 (考虑存量); 可用 --fail-on critical 提级.
    warning  : 一般问题.
    info     : 提示性建议.

强制规则:
    VIGIL-LINT-001: 禁止裸坐标 ``ctx.tap((x, y))`` (除非 pragma allow-raw-xy)
    VIGIL-LINT-002: 禁止裸 ``time.sleep(...)``，优先使用高级 wait API（wait.wait_for_text /
                   wait.wait_for_text_gone / wait.wait_for_page_change 等）
                   并配合 settle_ms 后置缓冲；必须强制等待时改用 ``ctx.sleep``
    VIGIL-LINT-003: 禁止 ``find.template("text_xxx")`` 文字模板
    VIGIL-LINT-004: 禁止使用 OmniParser index / 运行时直接点击 OP 结果
    VIGIL-LINT-006: [critical] CASE_META 必须存在并包含 id / title / domain / pages / author / created_at / updated_at
    VIGIL-LINT-007: 必须定义 LOCATOR_STRATEGY_SUMMARY 或 CASE_META.locator_strategy_summary
    VIGIL-LINT-008: 关键动作 description 必须包含 [locator=Lx strategy_code]
    VIGIL-LINT-009: When/Then 步骤上方应有简洁中文注释
    VIGIL-LINT-010: case 私有 helper 必须有 docstring
    VIGIL-LINT-010B: [critical] 私有 helper docstring 缺少 `intent:` / `capability:` 字段。
                   **影响后果**：缺少这两个字段时，common_method_search 私有轨 BM25
                   无法对该 helper 进行语义召回，导致后续 AI Session 写同类功能时
                   无法发现已有实现，产生重复造轮子 / 命名漂移。
                   最低要求（在任意一行 docstring 中包含即可）：
                       intent:     「中英混合同义词，空格分隔，如 dismiss popup 弹窗 关闭」
                       capability: 「vocab.yaml 中已存在的 id，如 popup.dismiss」
                   完整推荐（加分项，进一步提升检索质量）：
                       aliases:    「历史曾用函数名，如 _close_popup _handle_dialog」
                   示例:
                       def _dismiss_promo_dialog(ctx) -> bool:
                           \"\"\"关闭促销活动弹窗（驾车多方案页偶发）.
                           intent:     dismiss close popup dialog 弹窗 活动 关闭 浮层
                           capability: popup.dismiss
                           aliases:    _close_promo _handle_activity_popup
                           \"\"\"
    VIGIL-LINT-011: [critical] 禁止使用旧版 wait API (wait_until_text_appears /
                   wait_until_text_disappears / wait_until_page_changed); 它们只返回
                   bool, 没有 screen / element, 失败时 ctx.expect 无法生成 annotated
                   截图 → 证据链断裂. 改用 wait_for_text / wait_for_text_gone /
                   wait_for_page_change (返回 ElemHit), 并把 hit 与 hit.screen /
                   hit.element 一并传给 ctx.expect.
                   参考: outputs/vigil_toolbox/wait.py 顶部 docstring;
                         references/phase2/case-writing-guide.md (enhanced_wait 范式).
    VIGIL-LINT-012: [critical] ctx.expect 简单用法 (位置参 + 关键字参合计 <= 3 个,
                   且未传 screen / element / label) 缺乏可视化证据; 失败时只能落
                   "字符串原因", 没有断言截图标注, 影响证据链与失败定位. 应改为:
                       hit = wait.wait_for_text(ctx, ANCHOR, max_wait_seconds=8)
                       ctx.expect(hit, "失败信息",
                                  screen=hit.screen, element=hit.element,
                                  label="断言可视化标注")
                   参考: outputs/vigil_toolbox/wait.py::ElemHit 文档.
    VIGIL-LINT-013: [warning] 使用了 in_region(BBox(...)) 传入绝对像素坐标；绝对坐标与
                   设备分辨率绑定，跨设备运行时易定位偏移。
                   **优先改用 in_region_normalized_1000(n_x1, n_y1, n_x2, n_y2)**，
                   使用与 snap/crop/find MCP 工具一致的 1000×1000 归一化坐标系
                   （左上(0,0)，右下(1000,1000)），框架自动换算为当前设备像素坐标。
                   示例:
                       # ❌ 旧写法: 绑定分辨率
                       find.xml(desc="开始导航").in_region(BBox(0, 1300, 1080, 2340))
                       # ✅ 新写法: 归一化, 跨设备兼容
                       find.xml(desc="开始导航").in_region_normalized_1000(0, 556, 1000, 1000)
    VIGIL-LINT-014: [critical] 检测到 schema 跳首页写法（mapapp://map/maphome 等）。
                   schema 跳首页在 App 已在前台时可能不触发跳转，稳定性低于冷启动方式。
                   **必须改用 ctx.terminate_and_launch_app() 或 ctx.launch_app()**
                   （默认包名 com.tencent.map）：
                       ctx.terminate_and_launch_app(
                           description="[locator=L1 structural_locator] 强制重启进入首页"
                       )
                   即使是历史用例中的旧写法，本次涉及该用例修改时也必须一并修复，
                   不允许在 URL 末尾加 ? 规避检查，请直接替换为冷启动方式。
    VIGIL-LINT-015: [critical] 检测到通过 ctx.driver._shell() 执行 ADB 广播
                   ``am broadcast -a ADB_INPUT_TEXT`` 向 App 输入中文文本。
                   此方式绕过了框架的输入管道，与 App 输入焦点生命周期无关联，
                   可能导致中文乱码、输入丢失、失败时无截图证据。
                   **必须改用 ctx.input_text()**（框架统一输入通道，自动处理
                   焦点、IME、编码，失败时会产生 annotated 截图）：
                       ctx.input_text("要输入的文本",
                           description="[locator=L1 structural_locator] 输入..."
                       )
    VIGIL-LINT-016: [critical] 禁止使用 ctx.wait_until_stable / ctx.wait_until_xml_stable。
                   wait_until_stable 通过像素差异判断页面静止，在地图等持续动画页面
                   （路况刷新、定位点呼吸灯、Kuikly 渲染）会打满 max_wait_seconds 超时，
                   浪费大量时间。**必须改用 v2 wait API**：
                       wait.wait_for_text(ctx, ANCHOR, in_xml=False)
                       wait.wait_for_text_gone(ctx, PATTERN, in_xml=False)
                   v2 API 直接等待目标元素出现/消失，更精准且自带 settle_after_seconds
                   （默认 1s）缓冲，避免空等动画。
                   参考: outputs/vigil_toolbox/wait.py
    VIGIL-LINT-017: [critical] 检测到 case.py 中自定义了与框架 vigil_toolbox.wait 同名的
                   辅助函数（``_norm_region_to_px`` / ``_bbox_in_region`` /
                   ``_find_text_in_region`` / ``_region_image_hash``）。
                   框架版本使用 **1000×1000 归一化坐标** 体系，case 中自定义版本
                   可能使用像素坐标或不同签名，导致坐标体系混乱（归一化 vs 像素），
                   尤其在 swipe 场景中可能产生定位偏移。
                   **应直接从 ``vigil_toolbox.wait`` 导入使用框架版本**，或使用不同
                   命名避免与框架函数同名混淆。
                   示例:
                       # ❌ case 中自定义 _find_text_in_region(screen, pattern, y_min=0)
                       #    签名与框架不一致，y_min 是像素坐标
                       # ✅ from vigil_toolbox.wait import _find_text_in_region
                       #    或重命名为 _find_text_in_bottom_area 避免歧义
    VIGIL-LINT-018: [warning] 当 ctx.swipe 与区域辅助函数（``_norm_region_to_px`` /
                   ``_bbox_in_region`` / ``_find_text_in_region`` / ``_region_image_hash``）
                   同时使用时，检测 region 参数值域是否在 0-1000（归一化坐标）。
                   如果传入元组值 > 1000，可能是像素坐标误用为归一化坐标，
                   导致区域计算偏移。region 应为 (x1, y1, x2, y2)，值域 [0, 1000]。
                   示例:
                       # ❌ region=(0, 1300, 1080, 2340)  ← 像素坐标，值 > 1000
                       # ✅ region=(0, 556, 1000, 1000)    ← 归一化坐标
    VIGIL-LINT-019: [critical] [Android + iOS 双端] 检测到 mapapp://map/navigation
                   带有 fromcoord/tocoord 或 from/to 起终点坐标参数，
                   但缺少 ``&startSimulate=true`` 参数。
                   导航 schema 必须携带 startSimulate=true 以进入模拟导航模式，
                   否则会在真机上触发真实导航，影响测试稳定性和安全性。
                   示例:
                       # ❌ mapapp://map/navigation?from=xxx&to=xxx
                       # ✅ mapapp://map/navigation?from=xxx&to=xxx&startSimulate=true
    VIGIL-LINT-020: [warning] 检测到通过 ctx.driver._shell("input tap ...")
                   执行 ADB 点击操作。此方式绕过了框架的点击管道，无法自动
                   生成执行截图、annotated 标注和证据链，失败时无法定位。
                   **应改用 ctx.tap() / ctx.long_press() 等框架方法**，
                   它们会自动截图、支持 description 标注、失败时产生 annotated 截图：
                       # ❌ 旧写法: 无截图证据
                       ctx.driver._shell("input tap 500 800")
                       # ✅ 新写法: 框架方法, 有截图证据
                       ctx.tap(target, description="[locator=L1 structural_locator] 点击...")
    VIGIL-LINT-021: [critical] run() 必须使用 try/finally 结构编排:
                       def case_setup(ctx):        # 结构必需, 无前置需求时为 pass
                           ...
                       def case_teardown(ctx):     # 结构必需, 无清理需求时为 pass
                           ...                    # 现场清理统一收敛于此
                       def run(ctx):
                           try:
                               case_setup(ctx)
                               _stepN_xxx(ctx)
                           finally:
                               case_teardown(ctx)
                   缺失影响: 步骤中途失败时现场无法清理（注入数据残留 / 导航态
                   未退出 / App 停留深层页面），污染同设备后续用例。
                   即使不需要 setup / teardown，也必须保留 pass 空结构。
                   存量用例保持默认 --fail-on error 不阻断；**本次涉及修改的
                   用例必须一并重构为该结构**（新用例生成模板已内置）。
    VIGIL-LINT-022: [critical] CASE_META 必须包含 tier 字段且取值合法.
                   tier 是用例分层执行/筛选的关键维度, 缺失会导致用例无法
                   按层级编排 (smoke 冒烟 / baseline 基线 / greytest 灰度 /
                   regression 回归 / story 故事 / nav 导航离线分析 /
                   collector 采集器专用).
                   合法值: smoke / baseline / greytest / regression / story /
                           nav / collector / exploratory
                   多值组合用**逗号分隔** (与数据库 cases.tier 的
                   FIND_IN_SET 筛选 / split(",") 枚举约定一致):
                   "nav,baseline" 或列表 ["nav", "baseline"]; 单值场景保持
                   纯字符串, 与下游消费方 (pytest.mark.tier_* /
                   orchestration tier_in) 兼容. 入库前由
                   normalize_tier_for_db() 统一归一化.
                   采集器用例 (collectors/ 下) tier 必须为 "collector";
                   导航离线分析用例 tier 必须包含 "nav" (可组合 baseline/
                   greytest) — 由 lint_nav.py 的 NAV-LINT-C007 / A009 细化约束.
    VIGIL-LINT-023: [warning] ``ctx.swipe`` / ``ctx.swipe_fast`` 的**起点** (from_)
                   使用了绝对像素坐标字面量, 如 ``ctx.swipe((500, 1200), (0, -600))``。
                   起点绑定设备分辨率, 换一台机器 (1080x2340 / 1200x2670 /
                   1440x3200) 必定滑空。常见诱因: 定位器 resolve 失败后
                   "退化"成写死坐标, 表面上用例跑过了, 换设备立刻失败。
                   **优先改用元素定位起点**:
                       # ❌ 绑定分辨率
                       ctx.swipe((500, 1200), (0, -600), description="...")
                       # ✅ 元素定位 (L1/L2)
                       card = find.xml(desc=r"工具箱").or_text(r"工具箱").resolve(screen)
                       ctx.swipe(card, (0, -600),
                                 description="[locator=L1+L2 xml_desc] 上拉方案卡")
                       # ✅ 定位不稳时用归一化区域收窄, 而不是退化成坐标
                       find.text(r"工具箱").in_region_normalized_1000(0, 550, 1000, 1000)
                       # ✅ 纯地图画布等确实无可定位元素时, 按屏幕尺寸比例换算
                       x, y = int(screen.width * 0.5), int(screen.height * 0.55)
                       ctx.swipe((x, y), (0, -int(screen.height * 0.25)),  # lint:allow-raw-xy
                                 description="[locator=L5 ratio_fallback] 画布上滑")
                   说明:
                   - 第二个参数 ``to`` 在 ``offset=True`` (默认) 时是**相对偏移**
                     ``(dx, dy)``, 写字面量是推荐做法, 本规则不检查它;
                     ``offset=False`` 时 ``to`` 为绝对坐标, 一并检查。
                   - 由 ``screen.width/height`` 乘比例算出的表达式不会命中本规则。
                   - 豁免需在**该行或上一行**标注 ``# lint:allow-raw-xy``
                     (行级精确豁免, 不同于 VIGIL-LINT-001 的文件级 pragma)。
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


# ----------------- 数据结构 ----------------- #

# VIGIL-LINT-022: CASE_META.tier 合法取值集合
#   smoke       : 冒烟层, 分钟级快速验证
#   baseline    : 基线层, 日常核心回归
#   greytest    : 灰度层, 灰度版本验证
#   regression  : 回归层, 全量回归
#   story       : 故事层, 业务链路场景
#   nav         : 导航离线分析层 (基于采集产物的导航UI验证)
#   collector   : 采集器专用 (collectors/ 下的数据采集用例)
#   exploratory : 探索性用例
# tier 支持多值组合, 数据库(cases.tier)约定为**逗号分隔单字符串**:
#   - 筛选: FIND_IN_SET(%s, tier) > 0        (server/api/cases.py)
#   - 枚举: str(r["tier"]).split(",")        (server/api/cases.py)
# 写法: "nav" / "nav,baseline" / ["nav", "baseline"]; 归一化后逐项校验;
# 单值场景保持纯字符串与下游消费方兼容 (pytest.mark.tier_{tier} /
# orchestration tier_in 均为单字符串精确匹配).
VALID_TIERS = {
    "smoke", "baseline", "greytest", "regression", "story", "nav", "collector", "exploratory",
}

# 组合分隔符: 主分隔符为 ","(与数据库一致); "+" 作为宽容输入一并接受,
# 但 lint 提示与入库归一化(models.py)均输出 ","
_TIER_SEPARATORS = (",", "+")


def normalize_tiers(tier):
    """归一化 tier 字段为取值集合.

    支持:
      - 纯字符串: "baseline" / "nav" / "nav,baseline" / "nav+baseline"
      - 列表: ["nav", "baseline"]
    非法类型返回 None; 组合项为空/重复时返回空集(由调用方判非法).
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


def normalize_tier_for_db(tier) -> str:
    """tier 归一化为数据库存储格式 (逗号分隔单字符串, 项序保持稳定).

    "nav+baseline" -> "nav,baseline"; ["nav", "baseline"] -> "nav,baseline";
    "nav" -> "nav"; None/空 -> ""
    """
    tiers = normalize_tiers(tier)
    if not tiers:
        return ""
    return ",".join(sorted(tiers))


class Issue:
    def __init__(self, code: str, message: str, lineno: int = 0, severity: str = "error"):
        self.code = code
        self.message = message
        self.lineno = lineno
        self.severity = severity

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "lineno": self.lineno,
            "severity": self.severity,
        }

    def format(self, file: Path) -> str:
        sev_tag = f"[{self.severity.upper()}] " if self.severity in ("critical", "warning", "info") else ""
        return f"{file}:{self.lineno or 0}: {sev_tag}[{self.code}] {self.message}"


# ----------------- 主入口 ----------------- #


def lint_file(path: Path) -> List[Issue]:
    src = path.read_text(encoding="utf-8")
    issues: List[Issue] = []

    pragma_allow_xy = "lint:allow-raw-xy" in src
    pragma_allow_sleep = "lint:allow-sleep" in src

    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError as e:
        return [Issue("VIGIL-LINT-PARSE", f"SyntaxError: {e.msg}", lineno=e.lineno or 0)]

    case_meta = _extract_case_meta(tree)
    issues.extend(_check_case_meta(case_meta))
    if not pragma_allow_sleep:
        issues.extend(_check_no_time_sleep(tree))
    issues.extend(_check_no_text_template(tree))
    issues.extend(_check_no_op_index(tree))
    if not pragma_allow_xy:
        issues.extend(_check_no_raw_xy(tree))
    # VIGIL-LINT-023 刻意**不受**文件级 pragma_allow_xy 控制：
    # 该 pragma 是 "文件里任何一处出现即整文件失效"，280+ 文件已带它，
    # 会让 swipe 起点写死坐标彻底失去检测。本规则改用行级 pragma 精确豁免。
    issues.extend(_check_swipe_raw_xy(tree, src))
    issues.extend(_check_locator_strategy_summary(tree, case_meta))
    issues.extend(_check_action_locator_description(tree))
    issues.extend(_check_step_comments(src))
    issues.extend(_check_helper_docstrings(tree))
    issues.extend(_check_legacy_wait_api(tree))
    issues.extend(_check_simple_expect(tree))
    issues.extend(_check_in_region_raw_bbox(tree))
    issues.extend(_check_maphome_schema(src))
    issues.extend(_check_driver_shell_input(tree))
    issues.extend(_check_wait_until_stable(tree))
    issues.extend(_check_region_helper_shadow(tree))
    issues.extend(_check_swipe_region_helper_usage(tree))
    issues.extend(_check_navigation_start_simulate(src))
    if path.name == "case_ios.py" or (case_meta or {}).get("platform") == "ios":
        issues.extend(_check_ios_case(tree, src, case_meta))
    issues.extend(_check_driver_shell_tap(tree))
    issues.extend(_check_run_try_finally(tree))

    # 走查薄 case 专属规则（模式 D）: 路径或 domain 命中 poi_walkthrough 时激活
    _path_str = str(path).replace("\\", "/")
    if ("test_cases/poi_walkthrough" in _path_str
            or (case_meta or {}).get("domain") == "poi_walkthrough"):
        issues.extend(_check_walkthrough_case(path, tree, src))

    return issues


# ----------------- 走查薄 case 专属规则（模式 D） ----------------- #


def _check_walkthrough_case(path: Path, tree: ast.AST, src: str) -> List[Issue]:
    """走查薄 case 专属规则（VIGIL-LINT-030/031）.

    VIGIL-LINT-030 (critical): 必须调用 walkthrough_engine.run_walkthrough——
        共享引擎是走查逻辑唯一载体（跳转/滑动截图/VLM/断言）, 薄 case 重写逻辑
        会导致行为漂移且无法享受引擎升级。
    VIGIL-LINT-031 (error): POI_UID 字面量必须存在于 pois.yaml——uid 拼错时
        运行期才 KeyError, 提前到 lint 暴露。
    """
    issues: List[Issue] = []

    # VIGIL-LINT-030: 引擎调用检测
    has_engine_call = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = getattr(func, "attr", None) or getattr(func, "id", "")
            if name == "run_walkthrough":
                has_engine_call = True
                break
    if not has_engine_call:
        issues.append(Issue(
            "VIGIL-LINT-030",
            "走查 case 必须调用 walkthrough_engine.run_walkthrough(ctx, poi)"
            "（共享引擎是唯一走查逻辑载体, 禁止在薄 case 重写跳转/滑动/VLM/断言逻辑;"
            " 生成请用 generate_case.py --walkthrough <uid>）",
            severity="critical",
        ))

    # VIGIL-LINT-031: POI_UID 存在性检测
    m = re.search(r'^POI_UID\s*=\s*["\']([^"\']+)["\']', src, re.M)
    if m is None:
        issues.append(Issue(
            "VIGIL-LINT-031",
            "走查 case 缺少 `POI_UID = \"<uid>\"` 定义（薄 case 靠 uid 关联 pois.yaml 清单）",
            severity="error",
        ))
    else:
        uid = m.group(1)
        uid_lineno = src[: m.start()].count("\n") + 1
        # case_poi_xxx/case.py → 上两级即 poi_walkthrough/（pois.yaml 所在目录）
        pois_yaml = path.parent.parent / "pois.yaml"
        if not pois_yaml.exists():
            issues.append(Issue(
                "VIGIL-LINT-031",
                f"走查清单不存在: {pois_yaml}",
                lineno=uid_lineno, severity="error",
            ))
        else:
            try:
                import yaml
                data = yaml.safe_load(pois_yaml.read_text(encoding="utf-8")) or {}
                known = {str(p.get("uid")) for p in data.get("pois") or []}
                if uid not in known:
                    issues.append(Issue(
                        "VIGIL-LINT-031",
                        f"POI_UID={uid!r} 在 pois.yaml 中不存在（uid 拼写错误, "
                        f"运行时会 KeyError; 已登记 {len(known)} 个 POI）",
                        lineno=uid_lineno, severity="error",
                    ))
            except Exception as exc:  # noqa: BLE001
                issues.append(Issue(
                    "VIGIL-LINT-031",
                    f"pois.yaml 解析失败, 无法校验 POI_UID: {exc}",
                    lineno=uid_lineno, severity="error",
                ))
    return issues


# ----------------- CASE_META / summary ----------------- #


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
                    return {"__not_dict__": True, "__lineno__": node.lineno}
    return None


def _check_case_meta(case_meta: Optional[dict]) -> List[Issue]:
    if case_meta is None:
        return [Issue("VIGIL-LINT-006", "缺少模块级 CASE_META", lineno=1, severity="critical")]
    lineno = case_meta.get("__lineno__", 1)
    if case_meta.get("__invalid_literal__") or case_meta.get("__not_dict__"):
        return [Issue("VIGIL-LINT-006", "CASE_META 必须是 dict 字面量", lineno=lineno, severity="critical")]
    required = {"id", "title", "domain", "pages", "author", "created_at", "updated_at", "tier"}
    missing = required - set(case_meta.keys())
    issues: List[Issue] = []
    if missing:
        issues.append(Issue("VIGIL-LINT-006", f"CASE_META 缺失字段: {sorted(missing)}", lineno=lineno, severity="critical"))
    # VIGIL-LINT-022: tier 类型与取值合法性
    tier = case_meta.get("tier")
    if "tier" not in missing:
        tiers = normalize_tiers(tier)
        if tiers is None:
            issues.append(Issue(
                "VIGIL-LINT-022",
                f"CASE_META.tier 类型不合法 ({type(tier).__name__}), 必须为字符串或字符串列表",
                lineno=lineno, severity="critical",
            ))
        else:
            bad = tiers - VALID_TIERS
            if bad or not tiers:
                issues.append(Issue(
                    "VIGIL-LINT-022",
                    f"CASE_META.tier={tier!r} 不合法, 非法项: {sorted(bad) or '(空值)'}; "
                    f"合法值: {sorted(VALID_TIERS)} (多值逗号分隔, 如 'nav,baseline')",
                    lineno=lineno, severity="critical",
                ))
    return issues


def _check_locator_strategy_summary(tree: ast.AST, case_meta: Optional[dict]) -> List[Issue]:
    has_global = False
    summary_len = 0
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id == "LOCATOR_STRATEGY_SUMMARY":
                has_global = True
                try:
                    value = ast.literal_eval(node.value)
                    summary_len = len(value) if isinstance(value, list) else 0
                except Exception:
                    return [Issue("VIGIL-LINT-007", "LOCATOR_STRATEGY_SUMMARY 必须是 list 字面量", lineno=node.lineno)]

    meta_summary = None
    if case_meta and isinstance(case_meta.get("locator_strategy_summary"), list):
        meta_summary = case_meta.get("locator_strategy_summary")

    if not has_global and not meta_summary:
        return [Issue("VIGIL-LINT-007", "缺少 LOCATOR_STRATEGY_SUMMARY 或 CASE_META.locator_strategy_summary", lineno=1)]
    if has_global and summary_len == 0:
        return [Issue("VIGIL-LINT-007", "LOCATOR_STRATEGY_SUMMARY 不能为空", lineno=1)]
    return []


# ----------------- 各项规则 ----------------- #


def _check_no_time_sleep(tree: ast.AST) -> List[Issue]:
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_qualname(node) == "time.sleep":
            issues.append(
                Issue(
                    "VIGIL-LINT-002",
                    "禁止使用 time.sleep, 优先使用高级 wait API (wait.wait_for_text / "
                    "wait.wait_for_text_gone / wait.wait_for_page_change 等) "
                    "并配合 settle_ms 参数做后置缓冲; "
                    "若确实需要强制等待(屏幕内容无法判断元素出现/消失), "
                    "使用 ctx.sleep 替代 time.sleep",
                    lineno=node.lineno,
                )
            )
    return issues


_TEXT_TEMPLATE_RE = re.compile(
    r"^(text|word|str|str_|font|chinese|char)_"
    r"|^(meishi|榜|排行|去这里|搜索|首页|按钮)_?",
    re.I,
)


def _check_no_text_template(tree: ast.AST) -> List[Issue]:
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        qn = _call_qualname(node)
        if qn not in ("find.template", "Find.template"):
            continue
        if not node.args or not isinstance(node.args[0], ast.Constant):
            continue
        name = node.args[0].value
        if isinstance(name, str) and _TEXT_TEMPLATE_RE.search(name):
            issues.append(
                Issue(
                    "VIGIL-LINT-003",
                    f"模板 {name!r} 看起来是文字模板, 请改用 find.text / find.ocr",
                    lineno=node.lineno,
                )
            )
    return issues


def _check_no_op_index(tree: ast.AST) -> List[Issue]:
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "index":
            src = ast.dump(node.value)
            if "op_elements" in src or "op_elem" in src:
                issues.append(
                    Issue("VIGIL-LINT-004", "禁止使用 OmniParser 的 .index 属性, 用 bbox + type 生成模板资产", lineno=node.lineno)
                )
        if isinstance(node, ast.Subscript):
            src = ast.dump(node.value)
            if "op_elements" in src:
                issues.append(
                    Issue("VIGIL-LINT-004", "禁止直接用 op_elements[index] 作为运行时定位策略", lineno=node.lineno)
                )
    return issues


def _check_no_raw_xy(tree: ast.AST) -> List[Issue]:
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        qn = _call_qualname(node)
        if qn not in ("ctx.tap", "ctx.long_press"):
            continue
        for arg in node.args:
            if (
                isinstance(arg, ast.Tuple)
                and len(arg.elts) == 2
                and all(isinstance(e, ast.Constant) and isinstance(e.value, (int, float)) for e in arg.elts)
            ):
                issues.append(
                    Issue("VIGIL-LINT-001", "禁止裸坐标点击, 请改用 Locator 或 Element.click_target()", lineno=node.lineno)
                )
                break
    return issues


_LOCATOR_DESC_RE = re.compile(r"\[locator=L[1-5](?:[+\-]>?L[1-5])*\s+[^\]]+\]")


# ----------------- VIGIL-LINT-023 ----------------- #


def _is_literal_xy_tuple(node: ast.AST) -> bool:
    """判断是否为 (数字, 数字) 字面量元组（含一元负号，如 (-300, 0)）。

    由 screen.width/height 乘比例算出的表达式不会命中（那是跨设备安全写法）。
    """
    if not isinstance(node, ast.Tuple) or len(node.elts) != 2:
        return False
    for e in node.elts:
        if isinstance(e, ast.Constant) and isinstance(e.value, (int, float)):
            continue
        # -300 在 AST 中是 UnaryOp(USub, Constant)
        if (
            isinstance(e, ast.UnaryOp)
            and isinstance(e.op, (ast.USub, ast.UAdd))
            and isinstance(e.operand, ast.Constant)
            and isinstance(e.operand.value, (int, float))
        ):
            continue
        return False
    return True


def _get_kw_bool(call: ast.Call, name: str) -> Optional[bool]:
    for kw in call.keywords:
        if kw.arg == name and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, bool):
            return kw.value.value
    return None


def _check_swipe_raw_xy(tree: ast.AST, src: str) -> List[Issue]:
    """VIGIL-LINT-023: ctx.swipe / swipe_fast 起点使用绝对像素坐标字面量.

    ``VIGIL-LINT-001`` 只覆盖 ctx.tap / ctx.long_press，且其 pragma 是**文件级**
    （文件里任何一处 ``lint:allow-raw-xy`` 就整文件失效），导致 swipe 起点写死
    坐标长期无人拦截 —— 换设备分辨率后必定滑空。本规则单独覆盖 swipe 起点，
    并改用**行级** pragma 精确豁免。
    """
    lines = src.splitlines()

    def _line_allows(lineno: int) -> bool:
        """该行或上一行带 # lint:allow-raw-xy → 豁免（行级精确豁免）。"""
        for ln in (lineno, lineno - 1):
            if 1 <= ln <= len(lines) and "lint:allow-raw-xy" in lines[ln - 1]:
                return True
        return False

    issues: List[Issue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        qn = _call_qualname(node)
        if qn not in ("ctx.swipe", "ctx.swipe_fast"):
            continue
        if not node.args:
            continue

        # 旧式 4 坐标调用 ctx.swipe(x1, y1, x2, y2)
        if (
            len(node.args) >= 4
            and all(
                isinstance(a, ast.Constant) and isinstance(a.value, (int, float))
                for a in node.args[:4]
            )
        ):
            if not _line_allows(node.lineno):
                issues.append(
                    Issue(
                        "VIGIL-LINT-023",
                        (
                            f"{qn} 使用旧式 4 绝对坐标调用 (x1, y1, x2, y2), "
                            f"绑定设备分辨率, 换机必定滑空。应改用元素定位起点 "
                            f"ctx.swipe(find.xml(...).resolve(screen), (dx, dy)) "
                            f"或按 screen.width/height 比例换算。"
                        ),
                        lineno=node.lineno,
                        severity="warning",
                    )
                )
            continue

        # 起点 from_ 为字面量坐标元组
        if _is_literal_xy_tuple(node.args[0]) and not _line_allows(node.lineno):
            issues.append(
                Issue(
                    "VIGIL-LINT-023",
                    (
                        f"{qn} 的**起点**使用绝对像素坐标字面量, 绑定设备分辨率, "
                        f"换机 (1080x2340 / 1200x2670 / 1440x3200) 必定滑空。"
                        f"应优先用元素定位: "
                        f"card = find.xml(desc=...).or_text(...).resolve(screen); "
                        f"ctx.swipe(card, (0, -600), ...); "
                        f"定位不稳时用 in_region_normalized_1000 收窄而非退化成坐标; "
                        f"确实无可定位元素 (纯地图画布) 时按 "
                        f"int(screen.width * r) / int(screen.height * r) 换算, "
                        f"并在该行标注 # lint:allow-raw-xy。"
                    ),
                    lineno=node.lineno,
                    severity="warning",
                )
            )

        # offset=False 时终点 to 也是绝对坐标
        if (
            len(node.args) >= 2
            and _get_kw_bool(node, "offset") is False
            and _is_literal_xy_tuple(node.args[1])
            and not _line_allows(node.lineno)
        ):
            issues.append(
                Issue(
                    "VIGIL-LINT-023",
                    (
                        f"{qn} 传了 offset=False, 此时终点 to 为**绝对坐标**, "
                        f"字面量绑定分辨率。改用默认 offset=True 的相对偏移 "
                        f"(dx, dy), 或按 screen 尺寸比例换算。"
                    ),
                    lineno=node.lineno,
                    severity="warning",
                )
            )
    return issues


def _check_action_locator_description(tree: ast.AST) -> List[Issue]:
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        qn = _call_qualname(node)
        if qn not in {"ctx.tap", "ctx.long_press", "ctx.swipe", "ctx.input_text", "ctx.open_schema"}:
            continue
        desc = _get_kw_str(node, "description")
        if not desc:
            issues.append(
                Issue(
                    "VIGIL-LINT-008",
                    f"关键动作 {qn} 缺少 description='[locator=Lx strategy_code] ...'",
                    lineno=node.lineno,
                )
            )
            continue
        if not _LOCATOR_DESC_RE.search(desc):
            issues.append(
                Issue(
                    "VIGIL-LINT-008",
                    f"关键动作 {qn} 的 description 缺少 [locator=Lx strategy_code] 标记",
                    lineno=node.lineno,
                )
            )
    return issues


# ----------------- VIGIL-LINT-009 / 010 ----------------- #

_STEP_KEYWORD_RE = re.compile(r"^\s*(When|Then|Given|And|But|Step)\b", re.I)
_CTX_ACTION_RE = re.compile(r"\bctx\.(tap|press_enter|open_schema|long_press|swipe|input_text|expect|capture)\b")


def _check_step_comments(src: str) -> List[Issue]:
    """VIGIL-LINT-009: When/Then 步骤上方应有简洁中文注释."""
    lines = src.splitlines()
    issues: List[Issue] = []
    for i, line in enumerate(lines, start=1):
        if not _STEP_KEYWORD_RE.match(line):
            continue
        # 向上看 3 行内是否有中文注释
        window_start = max(0, i - 4)
        window = "\n".join(lines[window_start:i])
        has_cn_comment = bool(re.search(r"#\s*[^#]*[\u4e00-\u9fff]", window))
        # 或看当前步骤块内部是否有 ctx 动作，且上方有中文注释
        if not has_cn_comment:
            issues.append(
                Issue(
                    "VIGIL-LINT-009",
                    "步骤块上方缺少中文注释，请添加一行简洁说明「动作+定位+断言」",
                    lineno=i,
                    severity="info",
                )
            )
    return issues


def _check_helper_docstrings(tree: ast.AST) -> List[Issue]:
    """VIGIL-LINT-010 / VIGIL-LINT-010B: 私有 helper docstring 规范检查.

    VIGIL-LINT-010 [info]:
        case 私有 helper（下划线开头函数）必须有 docstring。

    VIGIL-LINT-010B [critical]:
        私有 helper docstring 缺少 `intent:` / `capability:` 字段。
        影响后果：缺少这两个字段时，common_method_search 私有轨 BM25 无法对该
        helper 进行语义召回，导致后续 AI Session 写同类功能时无法发现已有实现，
        产生重复造轮子 / 命名漂移。

        最低修复（在 docstring 中加上任意一行即可显著提升召回率）：
            intent:     dismiss popup 弹窗 关闭   # 中英混合同义词，空格分隔
            capability: popup.dismiss             # vocab.yaml 中已存在的 id

        完整推荐（进一步提升，加 aliases）：
            def _dismiss_promo_dialog(ctx) -> bool:
                \"\"\"关闭促销活动弹窗.
                intent:     dismiss close popup dialog 弹窗 活动 关闭 浮层
                capability: popup.dismiss
                aliases:    _close_promo _handle_activity_popup
                \"\"\"
    """
    _SEARCH_FIELDS = re.compile(r"^\s*(intent|capability)\s*:", re.M | re.I)
    # 排除：探针函数、框架内置守卫
    _EXCLUDE = (
        "_step", "_s1", "_s2", "_s3", "_s4", "_s5", "_s6", "_s7", "_e",
        "_ensure_case_meta", "_assert_logged_in",
    )
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        name = node.name
        if not name.startswith("_"):
            continue
        if name.startswith("__") or name == "_":
            continue
        if name == "run":
            continue
        if name.startswith(_EXCLUDE):
            continue
        body_lines = (node.end_lineno or node.lineno) - node.lineno
        if body_lines < 3:
            continue

        has_docstring = (
            node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
        )
        if not has_docstring:
            # VIGIL-LINT-010: 完全缺少 docstring（info 级，历史 case 兼容）
            issues.append(
                Issue(
                    "VIGIL-LINT-010",
                    (
                        f"helper '{name}' 缺少 docstring，请简洁说明用途、输入证据、规则与返回值。"
                        f"同时建议加 intent:/capability: 字段（见 VIGIL-LINT-010B），"
                        f"否则 common_method_search 私有轨无法检索到此 helper。"
                    ),
                    lineno=node.lineno,
                    severity="info",
                )
            )
        else:
            # VIGIL-LINT-010B: 有 docstring 但缺 intent:/capability:（critical 级）
            docstring = ast.get_docstring(node) or ""
            if not _SEARCH_FIELDS.search(docstring):
                issues.append(
                    Issue(
                        "VIGIL-LINT-010B",
                        (
                            f"helper '{name}' docstring 缺少 `intent:` / `capability:` 字段 "
                            f"[影响: 后续检索不可达，AI 无法发现此 helper 导致重复造轮子]。"
                            f" 最低修复：在 docstring 中加入 "
                            f"'intent: <中英混合同义词>' + 'capability: <vocab id>'。"
                            f" 示例：intent: dismiss popup 弹窗  capability: popup.dismiss"
                        ),
                        lineno=node.lineno,
                        severity="critical",
                    )
                )
    return issues


# ----------------- VIGIL-LINT-011 / 012 ----------------- #

# 旧版 wait API 名单 (不带 module 前缀, 通过 attribute 名识别, 兼容 wait.* / wait_module.* 等多种 import 形式).
_LEGACY_WAIT_FUNCS = {
    "wait_until_text_appears",
    "wait_until_text_disappears",
    "wait_until_page_changed",
}
_LEGACY_WAIT_REPLACEMENT = {
    "wait_until_text_appears": "wait_for_text",
    "wait_until_text_disappears": "wait_for_text_gone",
    "wait_until_page_changed": "wait_for_page_change",
}


def _check_legacy_wait_api(tree: ast.AST) -> List[Issue]:
    """VIGIL-LINT-011: 禁用旧版 wait_until_* API.

    旧 API 仅返回 bool, 失败时 ctx.expect 拿不到 screen / element, 无法生成 annotated
    断言截图, 证据链断裂. 改用新版 wait_for_text / wait_for_text_gone /
    wait_for_page_change (返回 ElemHit, 含 screen + element).
    """
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        # 兼容 ``wait.wait_until_text_appears(...)`` / ``wait_until_text_appears(...)``
        # 两种调用形态, 取最末段 attr 名.
        func_name = ""
        f = node.func
        if isinstance(f, ast.Attribute):
            func_name = f.attr
        elif isinstance(f, ast.Name):
            func_name = f.id
        if func_name not in _LEGACY_WAIT_FUNCS:
            continue
        new_api = _LEGACY_WAIT_REPLACEMENT[func_name]
        issues.append(
            Issue(
                "VIGIL-LINT-011",
                (
                    f"使用了旧版 wait API '{func_name}' (仅返回 bool, 无法输出执行后的 assert 截图标注, "
                    f"会影响用例失败时的证据链). 应优先使用新版 'wait.{new_api}(...)' (返回 ElemHit), "
                    f"再把 hit / hit.screen / hit.element 一并传给 ctx.expect. "
                    f"参考: outputs/vigil_toolbox/wait.py 顶部 docstring."
                ),
                lineno=node.lineno,
                severity="critical",
            )
        )
    return issues


# 命中即"传入了证据物料"的关键字, 任一命中即认为不属于"简单用法".
_EXPECT_EVIDENCE_KW = {"screen", "element", "label", "elements", "annotation"}


def _check_simple_expect(tree: ast.AST) -> List[Issue]:
    """VIGIL-LINT-012: ctx.expect 简单用法的 critical 提示.

    判定条件 (任一为真则放过):
        - 关键字参中带了 screen / element / label 等证据物料;
        - 位置参 + 关键字参合计 > 3 (经验阈值, 复杂调用一般已带 screen / element).

    其余视为"简单用法": 失败时仅留下字符串原因, 没有 annotated 截图, 影响证据链.
    """
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if _call_qualname(node) != "ctx.expect":
            continue
        # 已显式传证据 kw → 放过
        kw_names = {kw.arg for kw in node.keywords if kw.arg}
        if kw_names & _EXPECT_EVIDENCE_KW:
            continue
        # **kwargs 解包形式 (kw.arg is None) 视为已传证据, 放过
        if any(kw.arg is None for kw in node.keywords):
            continue
        total_args = len(node.args) + len(node.keywords)
        if total_args > 3:
            continue
        issues.append(
            Issue(
                "VIGIL-LINT-012",
                (
                    "ctx.expect 简单用法 (参数<=3 且未带 screen/element/label): "
                    "失败时不会输出执行后的 assert 截图标注, 影响证据链与失败定位. "
                    "应优先使用新版 wait.wait_for_text / wait_for_text_gone / wait_for_page_change "
                    "返回的 ElemHit, 再把 hit + hit.screen + hit.element 一并传入 ctx.expect, "
                    "形如 ctx.expect(hit, '失败原因', screen=hit.screen, element=hit.element, label='断言可视化标注'). "
                    "参考: outputs/vigil_toolbox/wait.py::ElemHit 文档."
                ),
                lineno=node.lineno,
                severity="critical",
            )
        )
    return issues


def _check_in_region_raw_bbox(tree: ast.AST) -> List[Issue]:
    """VIGIL-LINT-013: 检测 in_region(BBox(...)) 裸坐标用法.

    绝对像素坐标与设备分辨率绑定，跨设备易偏移。
    应优先改用 in_region_normalized_1000(n_x1, n_y1, n_x2, n_y2)（1000×1000 归一化坐标）。
    """
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        # 检测 .in_region(...) 调用
        if not (isinstance(node.func, ast.Attribute) and node.func.attr == "in_region"):
            continue
        # 检查参数是否是 BBox(...) 构造调用或裸元组/整数
        for arg in node.args:
            # BBox(x1, y1, x2, y2) 调用
            if isinstance(arg, ast.Call):
                func = arg.func
                func_name = ""
                if isinstance(func, ast.Name):
                    func_name = func.id
                elif isinstance(func, ast.Attribute):
                    func_name = func.attr
                if func_name == "BBox":
                    issues.append(
                        Issue(
                            "VIGIL-LINT-013",
                            (
                                "in_region(BBox(...)) 使用了绝对像素坐标，与设备分辨率绑定，跨设备易偏移。"
                                "优先改用 in_region_normalized_1000(n_x1, n_y1, n_x2, n_y2)，"
                                "使用与 snap/crop/find MCP 工具一致的 1000×1000 归一化坐标系，"
                                "框架自动换算为当前设备像素坐标。"
                                "示例: .in_region(BBox(0,1300,1080,2340)) → .in_region_normalized_1000(0,556,1000,1000)"
                            ),
                            lineno=node.lineno,
                            severity="warning",
                        )
                    )
                    break
    return issues


# VIGIL-LINT-014: schema 跳首页检测（文本扫描，不依赖 AST）。
# 仅匹配纯跳首页写法（无参数或仅有空查询字符串），带实际参数的 schema 不告警。
# 告警范围（等价于"无有效参数"）：
#   mapapp://map/maphome
#   mapapp://map/maphome/
#   mapapp://map/maphome/?
#   mapapp://map/maphome?
# 不告警（带实际参数）：
#   mapapp://map/maphome/?tabIndex=2
#   mapapp://map/maphome/?xxx=xx
#   mapapp://map/maphome?tabIndex=2
# 规则：路径后紧跟行尾、引号、空白，或仅有 /? / ? 而没有后续 key=value 时才告警。
_MAPHOME_BARE_RE = re.compile(
    r'mapapp://map/maphome'   # 基础前缀
    r'/?'                    # 可选尾部斜杠
    r'\??'                   # 可选 ?
    r'(?=["\'\s\\]|$)',      # 后面紧跟引号/空白/行尾 → 无参数，告警
    re.IGNORECASE,
)


def _check_maphome_schema(src: str) -> List[Issue]:
    """VIGIL-LINT-014: 检测 schema 跳首页写法，强制要求改用冷启动方式.

    仅在 mapapp://map/maphome 后面没有实际查询参数（key=value）时才告警。
    带参数的 schema（如 mapapp://map/maphome/?tabIndex=2）用于跳转到具体功能页，
    不属于跳首页，不在本规则约束范围内。

    schema 跳首页在 App 已在前台时可能不触发跳转，稳定性低于冷启动。
    即使是历史用例的旧写法，本次修改时也必须一并替换为 ctx.terminate_and_launch_app()
    或 ctx.launch_app()（默认 com.tencent.map）。
    """
    issues: List[Issue] = []
    lines = src.splitlines()
    for lineno, line in enumerate(lines, start=1):
        # 跳过注释行
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        if _MAPHOME_BARE_RE.search(line):
            issues.append(
                Issue(
                    "VIGIL-LINT-014",
                    (
                        "检测到 schema 跳转首页写法（mapapp://map/maphome），"
                        "在 App 已在前台时可能不触发跳转，稳定性低于冷启动方式。"
                        " 必须改用 ctx.terminate_and_launch_app() 或 ctx.launch_app()"
                        "（默认包名 com.tencent.map），即使是历史用例本次修改时也应一并修复。"
                    ),
                    lineno=lineno,
                    severity="critical",
                )
            )
    return issues


# VIGIL-LINT-015: ctx.driver._shell() 执行 ADB_INPUT_TEXT 广播
_ADB_INPUT_TEXT_RE = re.compile(r'am broadcast.*-a\s+ADB_INPUT_TEXT', re.IGNORECASE)


def _check_driver_shell_input(tree: ast.AST) -> List[Issue]:
    """VIGIL-LINT-015: 检测通过 ctx.driver._shell() 执行 ADB 广播输入中文.

    ctx.driver._shell("am broadcast -a ADB_INPUT_TEXT ...") 绕过了框架输入管道，
    可能导致中文乱码、输入丢失、失败时无截图证据。
    必须改用 ctx.input_text()。
    """
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        qn = _call_qualname(node)
        # 匹配 ctx.driver._shell(...)
        if qn not in ("ctx.driver._shell", "driver._shell"):
            continue
        # 检查任一参数是否包含 ADB_INPUT_TEXT
        for arg in node.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                if _ADB_INPUT_TEXT_RE.search(arg.value):
                    issues.append(
                        Issue(
                            "VIGIL-LINT-015",
                            (
                                "检测到通过 ctx.driver._shell() 执行 ADB_INPUT_TEXT 广播输入，"
                                "此方式绕过框架输入管道，可能导致中文乱码、输入丢失、失败时无截图证据。"
                                " 必须改用 ctx.input_text()（框架统一输入通道，自动处理焦点/IME/编码）。"
                            ),
                            lineno=node.lineno,
                            severity="critical",
                        )
                    )
                    break
    return issues


def _check_wait_until_stable(tree: ast.AST) -> List[Issue]:
    """VIGIL-LINT-016: 禁止使用 ctx.wait_until_stable / ctx.wait_until_xml_stable.

    wait_until_stable 通过像素差异判断页面静止，在地图等持续动画页面
    （路况刷新、定位点呼吸灯、Kuikly 渲染）会打满 max_wait_seconds 超时，
    浪费大量时间。应改用 v2 wait API (wait_for_text / wait_for_text_gone /
    wait_for_page_change)，直接等待目标元素出现/消失，更精准且自带
    settle_after_seconds 缓冲。
    """
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        qn = _call_qualname(node)
        if qn in ("ctx.wait_until_stable", "ctx.wait_until_xml_stable"):
            issues.append(
                Issue(
                    "VIGIL-LINT-016",
                    (
                        f"使用了 '{qn}' (像素稳定等待), 在地图等持续动画页面会打满超时浪费时间。"
                        f"应改用 v2 wait API: wait.wait_for_text(ctx, ANCHOR) "
                        f"或 wait.wait_for_text_gone(ctx, PATTERN), "
                        f"直接等待目标元素出现/消失, 更精准且自带 settle_after_seconds 缓冲。"
                        f"参考: outputs/vigil_toolbox/wait.py"
                    ),
                    lineno=node.lineno,
                    severity="critical",
                )
            )
    return issues


# VIGIL-LINT-017 / 018: 区域辅助函数使用规范

# 框架 vigil_toolbox.wait 中定义的区域辅助函数集合
_FRAMEWORK_REGION_HELPERS = {
    "_norm_region_to_px",
    "_bbox_in_region",
    "_find_text_in_region",
    "_region_image_hash",
}


def _check_region_helper_shadow(tree: ast.AST) -> List[Issue]:
    """VIGIL-LINT-017: 检测 case.py 中自定义了与框架同名的区域辅助函数.

    框架 vigil_toolbox.wait 中定义了 _norm_region_to_px / _bbox_in_region /
    _find_text_in_region / _region_image_hash，它们使用 1000×1000 归一化坐标。
    case 中自定义同名函数可能使用像素坐标或不同签名，导致坐标体系混乱。
    """
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        if node.name in _FRAMEWORK_REGION_HELPERS:
            issues.append(
                Issue(
                    "VIGIL-LINT-017",
                    (
                        f"case 中自定义了 '{node.name}'，与框架 vigil_toolbox.wait 同名。"
                        f"框架版本使用 1000×1000 归一化坐标，自定义版本可能使用像素坐标"
                        f"或不同签名，导致坐标体系混乱（尤其在 swipe 场景中产生定位偏移）。"
                        f"应直接 from vigil_toolbox.wait import {node.name}，"
                        f"或重命名以避免歧义（如 _find_text_in_bottom_area）。"
                    ),
                    lineno=node.lineno,
                    severity="critical",
                )
            )
    return issues


def _check_swipe_region_helper_usage(tree: ast.AST) -> List[Issue]:
    """VIGIL-LINT-018: ctx.swipe 与区域辅助函数同时使用时，校验 region 参数值域.

    当 case 中同时存在 ctx.swipe 调用和 _find_text_in_region /
    _region_image_hash / _norm_region_to_px 调用时，检查 region 参数
    是否使用了 1000×1000 归一化坐标（值域 0-1000）。值 > 1000 可能是
    像素坐标误用。
    """
    issues: List[Issue] = []

    # 先检测是否有 ctx.swipe 调用
    has_swipe = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_qualname(node) == "ctx.swipe":
            has_swipe = True
            break
    if not has_swipe:
        return issues

    # 检测区域辅助函数调用中 region 参数的值域
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func_name = ""
        f = node.func
        if isinstance(f, ast.Attribute):
            func_name = f.attr
        elif isinstance(f, ast.Name):
            func_name = f.id
        if func_name not in _FRAMEWORK_REGION_HELPERS:
            continue

        # 检查 region= 关键字参数
        region_arg = None
        for kw in node.keywords:
            if kw.arg == "region":
                region_arg = kw.value
                break
        # _norm_region_to_px / _region_image_hash 的 region 是第一个位置参数
        if region_arg is None and func_name in ("_norm_region_to_px", "_region_image_hash"):
            if node.args and len(node.args) >= 1:
                region_arg = node.args[0]

        if region_arg is None:
            continue

        # 尝试解析 region 元组的值
        if isinstance(region_arg, ast.Tuple) and len(region_arg.elts) == 4:
            values = []
            all_const = True
            for elt in region_arg.elts:
                if isinstance(elt, ast.Constant) and isinstance(elt.value, (int, float)):
                    values.append(elt.value)
                else:
                    all_const = False
                    break
            if all_const and values:
                max_val = max(values)
                if max_val > 1000:
                    issues.append(
                        Issue(
                            "VIGIL-LINT-018",
                            (
                                f"{func_name} 的 region 参数值 {tuple(values)} 中存在 > 1000 的值，"
                                f"可能是像素坐标误用为归一化坐标。"
                                f"region 应使用 1000×1000 归一化坐标 (值域 [0, 1000])，"
                                f"如 (0, 556, 1000, 1000)。"
                                f"若需像素坐标，请先通过 _norm_region_to_px 转换。"
                            ),
                            lineno=node.lineno,
                            severity="warning",
                        )
                    )
    return issues


# VIGIL-LINT-019: mapapp://map/navigation 带起终点坐标时必须有 startSimulate=true
_NAVIGATION_SCHEMA_RE = re.compile(r"mapapp://map/navigation", re.IGNORECASE)
_FROM_TO_RE = re.compile(r"[?&](from|to)=", re.IGNORECASE)


def _check_navigation_start_simulate(src: str) -> List[Issue]:
    """VIGIL-LINT-019: mapapp://map/navigation 带起终点坐标时必须携带 startSimulate=true.

    触发条件 (全部满足):
        1. 字符串中出现 ``mapapp://map/navigation``
        2. 携带了起终点坐标参数:
           - ``fromcoord`` + ``tocoord`` (同时存在)
           - 或 ``from=`` + ``to=`` (同时存在)
        3. 缺少 ``startSimulate=true`` (或 URL 编码 ``startSimulate%3Dtrue``)

    此为 Android/iOS 双端通用 critical 规则。导航 schema 不带 startSimulate=true
    会在真机上触发真实导航，不仅影响测试稳定性，还存在安全风险。
    """
    issues: List[Issue] = []
    lines = src.splitlines()
    for lineno, line in enumerate(lines, start=1):
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        if not _NAVIGATION_SCHEMA_RE.search(line):
            continue

        # 已有 startSimulate=true → 放过 (含 URL 编码形式)
        if "startSimulate=true" in line or "startSimulate%3Dtrue" in line:
            continue

        # 检测 fromcoord + tocoord 同时存在
        has_fromcoord = "fromcoord" in line
        has_tocoord = "tocoord" in line
        coord_pair = has_fromcoord and has_tocoord

        # 检测 from= + to= 同时存在 (通过 ?& 边界避免误匹配)
        from_to_matches = set(m.group(1).lower() for m in _FROM_TO_RE.finditer(line))
        param_pair = "from" in from_to_matches and "to" in from_to_matches

        if not (coord_pair or param_pair):
            continue

        issues.append(
            Issue(
                "VIGIL-LINT-019",
                (
                    "检测到 mapapp://map/navigation 带有起终点坐标参数 "
                    "(fromcoord/tocoord 或 from/to)，但缺少 &startSimulate=true 参数。"
                    " 导航 schema 必须带上 startSimulate=true 以进入模拟导航模式，"
                    " 否则会在真机上触发真实导航，影响测试稳定性与安全性。"
                    " 示例: mapapp://map/navigation?from=xxx&to=xxx&startSimulate=true"
                ),
                lineno=lineno,
                severity="critical",
            )
        )
    return issues


_IOS_ANDROID_TOKEN_RE = re.compile(
    r"com\.tencent\.map:id/|com\.android\.|android\.permission|\b(?:adb|uiautomator2)\b",
    re.IGNORECASE,
)


def _check_ios_case(tree: ast.AST, src: str, case_meta: Optional[dict]) -> List[Issue]:
    """iOS 变体禁止绕过 Context 或引用 Android 专属能力。"""
    issues: List[Issue] = []
    meta = case_meta or {}
    meta_line = int(meta.get("__lineno__", 1) or 1)
    if meta.get("platform") != "ios":
        issues.append(Issue("VIGIL-IOS-001", "case_ios.py 必须声明 CASE_META.platform='ios'", meta_line, "critical"))
    if not (meta.get("app_bundle_id") or meta.get("ios_bundle_id") or meta.get("bundle_id")):
        issues.append(Issue("VIGIL-IOS-002", "iOS 用例缺少 CASE_META.app_bundle_id", meta_line, "critical"))

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif node.module:
                names = [node.module]
            if any(name == "appium" or name.startswith("appium.") or name.startswith("uiautomator2") for name in names):
                issues.append(Issue(
                    "VIGIL-IOS-003",
                    "case_ios.py 禁止直接 import Appium/uiautomator2；必须通过 ctx/DeviceDriver 保留 Evidence",
                    node.lineno, "critical",
                ))
        if isinstance(node, ast.Call):
            qn = _call_qualname(node)
            if qn in {"ctx.press_back", "ctx.pinch_out_u2", "ctx.pinch_in_u2"}:
                issues.append(Issue(
                    "VIGIL-IOS-004",
                    f"iOS 不支持平台专属调用 {qn}；使用导航返回控件或平台无关 pinch API",
                    node.lineno, "critical",
                ))
            # ctx.press_key("BACK") — iOS 没有全局 BACK 键
            if qn == "ctx.press_key":
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.upper() == "BACK":
                        issues.append(Issue(
                            "VIGIL-IOS-004",
                            "iOS 不支持 ctx.press_key('BACK')；iOS 没有全局 BACK 键，"
                            "请使用可定位的导航返回按钮或经验证的边缘返回 helper",
                            node.lineno, "critical",
                        ))
                        break
            if qn in {"ctx.driver.shell", "ctx.driver._shell", "driver.shell", "driver._shell"}:
                issues.append(Issue(
                    "VIGIL-IOS-005", "iOS 用例禁止 Driver shell/ADB 旁路", node.lineno, "critical"
                ))
            # iOS 输入校验: 禁止绕过 ctx 直接调 driver.input_text / input_text_to_element
            if qn in {
                "ctx.driver.input_text", "ctx.driver.input_text_to_element",
                "driver.input_text", "driver.input_text_to_element",
                "self.driver.input_text", "self.driver.input_text_to_element",
            }:
                issues.append(Issue(
                    "VIGIL-IOS-008",
                    f"iOS 输入禁止绕过 Context 直接调 {qn}；"
                    "应使用 ctx.input_text(text) 或 ctx.input_text(text, target=Locator) 保留 Evidence",
                    node.lineno, "critical",
                ))
            # iOS 输入校验: ctx.input_text 缺少 description
            if qn == "ctx.input_text":
                has_desc = any(kw.arg == "description" for kw in node.keywords)
                if not has_desc:
                    issues.append(Issue(
                        "VIGIL-IOS-009",
                        "iOS ctx.input_text 缺少 description；"
                        "输入动作应注明定位策略（方式A tap聚焦后输入 / 方式B target元素直输）",
                        node.lineno, "warning",
                    ))
        if isinstance(node, ast.Attribute) and node.attr == "_driver":
            issues.append(Issue(
                "VIGIL-IOS-006", "禁止访问 ctx.driver._driver 绕过 Context/Evidence", node.lineno, "critical"
            ))
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _IOS_ANDROID_TOKEN_RE.search(node.value):
                issues.append(Issue(
                    "VIGIL-IOS-007",
                    f"iOS 用例包含 Android 专属标识: {node.value[:80]!r}",
                    getattr(node, "lineno", 1), "critical",
                ))
    return issues


# VIGIL-LINT-020: ctx.driver._shell("input tap ...") 执行 ADB 点击
_INPUT_TAP_RE = re.compile(r'input\s+tap\s+', re.IGNORECASE)


def _check_driver_shell_tap(tree: ast.AST) -> List[Issue]:
    """VIGIL-LINT-020: 检测通过 ctx.driver._shell("input tap ...") 执行 ADB 点击.

    此方式绕过框架点击管道，无法自动生成执行截图、annotated 标注和证据链，
    失败时无法定位。应改用 ctx.tap() / ctx.long_press() 等框架方法。
    """
    issues: List[Issue] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        qn = _call_qualname(node)
        # 匹配 ctx.driver._shell(...) / driver._shell(...)
        if qn not in ("ctx.driver._shell", "driver._shell"):
            continue
        # 检查任一参数是否包含 input tap
        for arg in node.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                if _INPUT_TAP_RE.search(arg.value):
                    issues.append(
                        Issue(
                            "VIGIL-LINT-020",
                            (
                                "检测到通过 ctx.driver._shell('input tap ...') 执行 ADB 点击，"
                                "此方式绕过框架点击管道，无法自动生成执行截图和 annotated 标注，"
                                "失败时无法定位。 应改用 ctx.tap() / ctx.long_press() 等框架方法"
                                "（自动截图、支持 description 标注、失败时产生 annotated 截图）。"
                            ),
                            lineno=node.lineno,
                            severity="warning",
                        )
                    )
                    break
    return issues


# ----------------- VIGIL-LINT-021: run() try/finally 结构 ----------------- #


def _called_func_names(nodes) -> set:
    """收集一组 AST 节点内所有函数调用的名字（Name.id / Attribute.attr）."""
    names: set = set()
    for node in nodes:
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                func = sub.func
                if isinstance(func, ast.Name):
                    names.add(func.id)
                elif isinstance(func, ast.Attribute):
                    names.add(func.attr)
    return names


def _check_run_try_finally(tree: ast.AST) -> List[Issue]:
    """VIGIL-LINT-021: run() 必须使用 try/finally 结构 + case_setup / teardown 函数.

    强制结构:
        def case_setup(ctx):        # 结构必需, 无前置需求时函数体为 pass
            ...
        def case_teardown(ctx):     # 结构必需, 无清理需求时函数体为 pass
            ...                     # 现场清理统一收敛于此

        def run(ctx):
            try:
                case_setup(ctx)
                _stepN_xxx(ctx)
            finally:
                case_teardown(ctx)  # 步骤中途失败也确保现场清理

    检查项:
        1. 模块级必须定义 case_setup 函数;
        2. 模块级必须定义名字以 teardown 结尾的函数（case_teardown / xxx_teardown）;
        3. run() 主体必须包含 try/finally（finalbody 非空）;
        4. try 块中必须调用 case_setup(...);
        5. finally 块中必须调用 teardown 函数。

    缺失影响: 步骤中途失败时现场无法清理（注入数据残留 / 导航态未退出 /
    App 停留深层页面），污染同设备后续用例。
    """
    issues: List[Issue] = []

    # 模块级函数收集
    module_funcs = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

    run_def = module_funcs.get("run")
    if run_def is None:
        # run 不存在时由框架加载报错，不属于本规则范畴
        return issues

    # 1. case_setup 函数必须定义
    if "case_setup" not in module_funcs:
        issues.append(
            Issue(
                "VIGIL-LINT-021",
                "缺少 case_setup(ctx) 函数定义（无前置需求时函数体为 pass，结构必需）。"
                " run() 的 try 块首行应调用 case_setup(ctx)。",
                lineno=run_def.lineno,
                severity="critical",
            )
        )

    # 2. teardown 函数必须定义（名字以 teardown 结尾，如 case_teardown）
    teardown_funcs = [name for name in module_funcs if name.endswith("teardown")]
    if not teardown_funcs:
        issues.append(
            Issue(
                "VIGIL-LINT-021",
                "缺少 teardown 函数定义（如 case_teardown(ctx)；无清理需求时函数体为 pass，"
                "结构必需）。现场清理（lifecycle.teardown / 数据 cleanup）应统一收敛到该函数。",
                lineno=run_def.lineno,
                severity="critical",
            )
        )

    # 3-5. run() 的 try/finally 结构检查
    try_nodes = [n for n in ast.walk(run_def) if isinstance(n, ast.Try) and n.finalbody]
    if not try_nodes:
        issues.append(
            Issue(
                "VIGIL-LINT-021",
                "run() 未使用 try/finally 结构。必须改为: try: case_setup(ctx) → 步骤探针; "
                "finally: case_teardown(ctx)，确保步骤中途失败也执行现场清理。"
                "（即使无 setup/teardown 需求，也必须保留 pass 空结构）",
                lineno=run_def.lineno,
                severity="critical",
            )
        )
        return issues

    teardown_func_set = set(teardown_funcs)

    # 4. try 块中调用 case_setup
    if "case_setup" in module_funcs:
        setup_called = any(
            "case_setup" in _called_func_names(t.body) for t in try_nodes
        )
        if not setup_called:
            issues.append(
                Issue(
                    "VIGIL-LINT-021",
                    "run() 的 try 块中未调用 case_setup(ctx)（应在 try 块首行调用）。",
                    lineno=run_def.lineno,
                    severity="critical",
                )
            )

    # 5. finally 块中调用 teardown 函数
    if teardown_func_set:
        teardown_called = any(
            _called_func_names(t.finalbody) & teardown_func_set for t in try_nodes
        )
        if not teardown_called:
            issues.append(
                Issue(
                    "VIGIL-LINT-021",
                    "run() 的 finally 块中未调用 teardown 函数（如 case_teardown(ctx)），"
                    "步骤中途失败时现场无法清理。",
                    lineno=run_def.lineno,
                    severity="critical",
                )
            )

    return issues


# ----------------- helper ----------------- #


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
    for kw in call.keywords:
        if kw.arg == name and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
            return kw.value.value
    return None


# ----------------- CLI ----------------- #


_SEVERITY_RANK = {"info": 0, "warning": 1, "critical": 2, "error": 3}


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="mapapp case.py 静态检查")
    parser.add_argument("paths", nargs="+", help="case.py 文件或目录")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument(
        "--fail-on",
        choices=["error", "critical", "warning", "info"],
        default="error",
        help=(
            "退出码门槛 (默认 error). "
            "新生成 case 强烈建议使用 --fail-on critical，可同时检查: "
            "VIGIL-LINT-010B (私有 helper 缺 intent:/capability:，影响后续检索可达性); "
            "VIGIL-LINT-011/012 (旧版 wait API / ctx.expect 简单用法). "
            "存量 case 保持默认 --fail-on error 不阻断流水线。"
        ),
    )
    args = parser.parse_args(argv)

    targets: List[Path] = []
    for p in args.paths:
        path = Path(p)
        if path.is_dir():
            targets.extend(path.rglob("case.py"))
            targets.extend(path.rglob("case_ios.py"))
        elif path.is_file():
            targets.append(path)

    all_issues: List[tuple] = []
    for path in targets:
        for issue in lint_file(path):
            all_issues.append((path, issue))

    # ---- _nav 目录自动联动 lint_nav ----
    # 检测到路径含 "_nav/" 时, 自动执行 lint_nav.py 检查
    # 参考 SKILL.md §5 Phase 3: "case 路径包含 *_nav/ → 两套 Lint 都执行"
    # 匹配规则: 路径中包含 <任意字符>_nav/ (如 driving_nav/, bike_nav/, walk_nav/)
    _nav_pattern = re.compile(r"\w+_nav[/\\]")
    _nav_paths = [p for p in targets if _nav_pattern.search(str(p))]
    if _nav_paths:
        import subprocess
        _lint_nav_script = Path(__file__).parent / "lint_nav.py"
        if not _lint_nav_script.is_file():
            print("[auto-lint-nav] ⚠️ lint_nav.py 不存在, 跳过联动检查", file=sys.stderr)
        else:
            print(f"\n[auto-lint-nav] 🔄 检测到 {len(_nav_paths)} 个 _nav 用例, 自动执行 lint_nav...", file=sys.stderr)
            for nav_path in _nav_paths:
                try:
                    result = subprocess.run(
                        [sys.executable, str(_lint_nav_script), str(nav_path)],
                        capture_output=True, text=True, timeout=30,
                    )
                    # 解析 lint_nav stdout 输出, 注入到 all_issues
                    _nav_output = result.stdout.strip()
                    if _nav_output:
                        # 提取 NAV-LINT-* 行
                        for line in _nav_output.splitlines():
                            m = re.match(
                                r"(?P<file>.+?):(?P<line>\d+):\s*\[(?P<sev>\w+)\]\s*\[(?P<code>NAV-LINT-\S+)\]\s*(?P<msg>.+)",
                                line,
                            )
                            if m:
                                issue = Issue(
                                    code=m.group("code"),
                                    message=f"[auto-lint-nav] {m.group('msg')}",
                                    lineno=int(m.group("line")),
                                    severity=m.group("sev").lower(),
                                )
                                all_issues.append((Path(m.group("file")), issue))
                except subprocess.TimeoutExpired:
                    print(f"[auto-lint-nav] ⚠️ lint_nav 超时: {nav_path}", file=sys.stderr)
                except Exception as e:
                    print(f"[auto-lint-nav] ⚠️ lint_nav 异常: {e}", file=sys.stderr)

    if args.json:
        print(
            json.dumps(
                [{"file": str(p), **iss.to_dict()} for p, iss in all_issues],
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        # 按 severity 分组打印, critical 单独高亮.
        from collections import Counter
        sev_count = Counter(iss.severity for _, iss in all_issues)
        for path, issue in all_issues:
            print(issue.format(path))
        if all_issues:
            summary = ", ".join(f"{k}={sev_count[k]}" for k in ("error", "critical", "warning", "info") if sev_count[k])
            print(f"\n[lint summary] {summary}")
            if sev_count.get("critical"):
                print(
                    "[hint] critical 级别包含严重影响质量的写法。默认不影响退出码；\n"
                    "  如需 CI 强制阻断，追加 --fail-on critical。\n"
                    "  VIGIL-LINT-010B: 私有 helper 缺 intent:/capability: → 后续检索不可达，\n"
                    "    修复：在 docstring 中加 'intent: <词>' + 'capability: <id>'。\n"
                    "  VIGIL-LINT-011/012: 旧版 wait API / ctx.expect 简单用法 → 证据链断裂。\n"
                    "  VIGIL-LINT-014: schema 跳首页写法 → 必须改用 ctx.terminate_and_launch_app()\n"
                    "    或 ctx.launch_app()（默认 com.tencent.map）。\n"
                    "  VIGIL-LINT-015: ctx.driver._shell() ADB_INPUT_TEXT → 必须改用\n"
                    "    ctx.input_text()（框架统一输入通道）。\n"
                    "    from/to 但缺 startSimulate=true → 真机触发真实导航，必须补上该参数。\n"
                    "  VIGIL-LINT-020: ctx.driver._shell('input tap ...') → 无法追踪截图，\n"
                    "    应改用 ctx.tap() / ctx.long_press() 等框架方法。\n"
                    "  VIGIL-LINT-021: run() 缺 try/finally 结构 → 步骤失败时现场无法清理。\n"
                    "    修复：try: case_setup(ctx) → 步骤探针; finally: case_teardown(ctx)。\n"
                    "    即使无 setup/teardown 需求也保留 pass 空结构（本次修改的用例必须重构）。"
                )

    threshold = _SEVERITY_RANK[args.fail_on]
    fail = any(_SEVERITY_RANK.get(iss.severity, 0) >= threshold for _, iss in all_issues)
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
