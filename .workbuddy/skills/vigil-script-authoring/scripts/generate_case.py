#!/usr/bin/env python3
"""generate_case.py: 用例脚手架生成器.

不直接调大模型, 只生成符合 SKILL.md + 用例管理规范的空骨架 + 完整 CASE_META + 注释引导.
大模型在 IDE 中根据需求往骨架里填具体步骤即可.

规范参考：.workbuddy/skills/vigil-script-authoring/SKILL.md §2 §3

目录约定（与规范 §1.1 一致）：
    outputs/test_cases/<domain>/case_<domain>_<slug>/case.py

用法:

    # --out 省略 → 自动按 outputs/test_cases/{domain}/{id}/case.py 生成
    # --author 可选：不传时自动从当前 git 分支名提取
    python generate_case.py \
        --id case_bus_realtime_eta \
        --title "实时公交 ETA 验证" \
        --domain bus \
        --feature realtime_bus_eta \
        --pages MainMapPage,RealtimeBusHomePage,BusLineDetailPage \
        --tier smoke \
        --priority P1

    # --out 指定完整文件路径（推荐）
    python generate_case.py \
        --id case_bus_realtime_eta \
        --title "实时公交 ETA 验证" \
        --domain bus \
        --feature realtime_bus_eta \
        --pages MainMapPage,RealtimeBusHomePage,BusLineDetailPage \
        --tier smoke \
        --priority P1 \
        --out outputs/test_cases/bus/case_bus_realtime_eta/case.py

会生成:

    <case_dir>/case.py          用例主文件（含完整 CASE_META 骨架）
    <case_dir>/case.md          用例说明（步骤/期望，需人工填写）
    <case_dir>/assets/templates/   (空目录, L3 模板资产)
    <case_dir>/logs/               (空目录, 运行时自动创建子目录)
"""
from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from pathlib import Path
from typing import List


PROJECT_ROOT = Path(__file__).resolve().parents[4]

# ── 走查模式（模式 D）────────────────────────────────────────────────────── #

_POIS_YAML = PROJECT_ROOT / "outputs" / "test_cases" / "poi_walkthrough" / "pois.yaml"


def _load_walkthrough_poi(uid: str) -> dict:
    """按 uid 读取 pois.yaml 中的 POI 条目（走查模式数据源）."""
    if not _POIS_YAML.exists():
        print(f"[error] 走查清单不存在: {_POIS_YAML}（先在 pois.yaml 登记POI, 再生成 case）",
              file=sys.stderr)
        return {}
    import yaml
    data = yaml.safe_load(_POIS_YAML.read_text(encoding="utf-8")) or {}
    for poi in data.get("pois") or []:
        if str(poi.get("uid")) == str(uid):
            return dict(poi)
    known = [str(p.get("uid")) for p in data.get("pois") or []]
    print(f"[error] pois.yaml 中未找到 uid={uid!r}; 已登记: {known}", file=sys.stderr)
    return {}


def _check_vlm_backend_available() -> None:
    """走查 VLM 后端配置预检（未配置仅警告, 不阻塞骨架生成）."""
    try:
        from outputs.vigil_core.perception.http_vlm_backend import (
            get_default_http_vlm_backend,
        )
        backend = get_default_http_vlm_backend()
        if backend.available():
            print(f"[info] VLM 后端就绪: model={backend.model}")
        else:
            print("[warn] VLM HTTP 后端未配置: 走查运行前请在 .env 设置 "
                  "VIGIL_HTTP_VLM_API_KEY（详见 references/phase2/poi-walkthrough-guide.md §2）",
                  file=sys.stderr)
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] VLM 后端预检失败({exc}), 走查运行前请确认配置", file=sys.stderr)


_WALKTHROUGH_CASE_TEMPLATE = '''"""
POI走查: {poi_name}

由 generate_case.py --walkthrough 生成的走查薄 case（模式 D）。
由 pois.yaml 驱动: schema跳转中页卡 → 多屏滑动截图 → VLM打包分析 → 逐验证点断言。
验证点清单见 pois.yaml 中 uid={uid} 条目; 走查逻辑在 _common/walkthrough_engine.py 共享引擎。
流程指南: .workbuddy/skills/vigil-script-authoring/references/phase2/poi-walkthrough-guide.md
"""
import logging

from outputs.test_cases.poi_walkthrough._common import walkthrough_engine

logger = logging.getLogger(__name__)

# 本 case 走查的 POI（pois.yaml 中的 uid）
POI_UID = "{uid}"

LOCATOR_STRATEGY_SUMMARY = [
    {{"step": "open_half_card", "locator": "L1", "strategy": "schema_jump",
     "summary": "mapapp://map/detail?uid=&name=&coord= 中页卡入口(showDetail=0), 只传 uid/name/coord 防自证"}},
    {{"step": "collect_screens", "locator": "L5+capture", "strategy": "precise_xy_swipe",
     "summary": "屏1 中页卡(等1.5s瓦片) → 慢速小幅拖拽展开全页卡屏2 → 小幅滑动至 dHash 相似(上限8屏, 相邻屏重叠保覆盖)"}},
    {{"step": "vlm_analyze", "locator": "L3 vlm_visual", "strategy": "vlm_analysis",
     "summary": "本次截图(+历史基准)与验证点打包一次 VLM 调用(通道 api/cli 可配, api 含视觉哨兵), data类语义比对, json代码块输出"}},
    {{"step": "assert_points", "locator": "L4", "strategy": "soft_expect_aggregate",
     "summary": "逐验证点 expect_optional + 汇总硬断言; conf<0.6 的 fail 降级待人工复核; PASS后更新对比基准"}},
]


CASE_META = {{
    "id": "{id}",
    "title": "{title}",
    "requirement_id": {requirement_id},
    "case_seq": None,
    "created_at": "{created_at}",
    "updated_at": "{created_at}",
    "domain": "poi_walkthrough",
    "feature": "poi_data_walkthrough",
    "author": "{author}",
    "contributors": [],
    "pages": {pages_repr},
    "preconditions": ["手机定位为北京", "已登录被测应用账号"],
    "platform": "android",
    "app_package": "com.tencent.map",
    "tier": "{tier}",
    "priority": "{priority}",
    "tags": ["poi_walkthrough", "vlm"],
    "app_compat": {{"verified_versions": [], "broken_versions": [], "min_version": "11.2.0"}},
    "stability_budget": {{"validation_runs": 5, "required_pass_rate": 0.9}},
    "time_budget": {{"max_case_seconds": 300, "max_step_seconds": 180}},
    "env": {{"city": "北京", "language": "zh-CN", "theme": "light", "font_scale": 1.0}},
    "lifecycle": "draft",
    "original_scenario": {{
        "given": ["手机定位为北京", "已登录被测应用账号"],
        "when": ["schema跳转POI详情中页卡", "上滑展开全页卡并逐屏滑动截图",
                 "截图与验证点打包发给视觉大模型分析"],
        "then": ["模型逐验证点返回判定, 汇总断言走查结论"],
    }},
}}


def run(ctx):
    try:
        case_setup(ctx)
        _walkthrough(ctx)
    finally:
        case_teardown(ctx)


def case_setup(ctx):
    """前置: 默认设备环境已预置(mock定位/账号登录/权限授权), 直接走查."""
    pass


def case_teardown(ctx):
    """现场清理: 走查引擎 run_walkthrough 内部已收敛 lifecycle.teardown 软清理
    (下一个走查 case 的 schema 跳转 restart_app=True 天然隔离), 此处无需额外操作."""
    pass


def _walkthrough(ctx):
    """探针: 读 POI 清单 → 共享引擎执行完整走查.

    intent:     poi walkthrough engine load poi yaml 走查 清单
    capability: poi.walkthrough
    """
    ctx.env.ensure_locked()
    ctx.evidence.case_meta["locator_strategy_summary"] = LOCATOR_STRATEGY_SUMMARY
    poi = walkthrough_engine.load_poi(POI_UID)
    walkthrough_engine.run_walkthrough(ctx, poi)
'''


_WALKTHROUGH_META_YAML_TEMPLATE = """id: {id}
title: {title}
requirement_id: null
case_seq: null
created_at: '{created_at}'
updated_at: '{created_at}'
domain: poi_walkthrough
feature: poi_data_walkthrough
author: {author}
contributors: []
pages:
{pages_yaml}
preconditions:
- 手机定位为北京
- 已登录被测应用账号
app_package: com.tencent.map
tier: {tier}
priority: {priority}
tags:
- poi_walkthrough
- vlm
app_compat:
  verified_versions: []
  broken_versions: []
  min_version: 11.2.0
stability_budget:
  validation_runs: 5
  required_pass_rate: 0.9
time_budget:
  max_case_seconds: 300
  max_step_seconds: 180
env:
  city: 北京
  language: zh-CN
  theme: light
  font_scale: 1.0
lifecycle: draft
poi_uid: '{uid}'
poi_source: poi_walkthrough/pois.yaml
"""


_CASE_TEMPLATE = '''"""
{title}

由 generate_case.py 生成的初始骨架.
规范参考：.workbuddy/skills/vigil-script-authoring/SKILL.md

写 case 时请遵循:
    1. case 私有正则 / helper 直接写在本文件;
    2. 业务相似步骤优先检索 @operation 历史片段, 复制后再改写;
    3. 业务无关的小工具走 vigil_toolbox;
    4. 关键动作后必须有断言;
    5. 严禁裸坐标 / 裸 time.sleep / 文字模板.
    6. original_scenario 不可修改——发现意图偏离时调 intent_guard.
    7. [VIGIL-LINT-010B critical] 每个私有 helper 的 docstring 必须包含:
           intent:     「中英混合同义词，空格分隔，如 dismiss popup 弹窗 关闭」
           capability: 「vocab.yaml 已存在 id，如 popup.dismiss」
       缺少这两个字段时，common_method_search 私有轨无法检索到此 helper，
       导致其他 AI Session 重复造轮子。详见 SKILL.md §3.5.1 / §6.2。
    8. [VIGIL-LINT-021 critical] run() 必须保持 try/finally 结构:
           try: case_setup(ctx) → 步骤探针;  finally: case_teardown(ctx).
           case_setup / case_teardown 即使无需逻辑也必须保留 pass 空结构,
           现场清理（lifecycle.teardown / 数据 cleanup）统一收敛到 case_teardown。
"""
import re
import logging
from typing import Optional

from outputs.vigil_core import find
from outputs.vigil_core.runtime.context import ExpectFailed
from outputs.vigil_core.runtime.wait_specs import WAIT_SPECS as WS, XML_WAIT_SPECS as WS_XML
from outputs.vigil_core.types import Element
from outputs.vigil_toolbox import layout, click_target as ct, wait, assertions, schema_jump
from outputs.test_cases._common import lifecycle

logger = logging.getLogger(__name__)


# ===== 定位策略声明 (必填, 每步一条) =====
LOCATOR_STRATEGY_SUMMARY = [
    # 示例:
    # {{"step": "open_via_schema", "locator": "L1", "strategy": "structural_locator",
    #   "summary": "schema_jump.xxx() 进入目标页（禁止手动拼接 mapapp:// URL）"}},
    # {{"step": "tap_target_button", "locator": "L1+L2",
    #   "strategy": "enhanced_wait: xml element + ocr fallback",
    #   "summary": "wait_until_xml_stable 等 desc='...' 出现 → tap"}},
    # {{"step": "swipe_list_up", "locator": "L1", "strategy": "structural_locator",
    #   "summary": "find.xml(rid='scroll_view') 作为起点，offset 向上滑动一屏"}},
]


CASE_META = {{
    # ===== 标识 =====
    "id": "{id}",
    "title": "{title}",
    "requirement_id": {requirement_id},                     # 关联 需求平台 用例 ID（纯数字字符串）；无则填 None
    "case_seq": None,                    # 同一 需求平台 case 拆分序号；无则填 None
    "created_at": "{created_at}",        # 用例创建时间，格式 YYYY-MM-DD HH:mm:ss
    "updated_at": "{created_at}",        # 最近一次修改 step/run 逻辑的时间（仅 step/run 变更时更新，Agent 自动维护）

    # ===== 归属 =====
    "domain": "{domain}",                # 业务域，与目录前缀对齐（bus/search/driving/...）
    "feature": "{feature}",              # 特性短语（snake_case）
    "author": "{author}",                # 用例编写者（实际编写 case 的人，应该从分支名中提取）
    "contributors": [],                  # 协作者列表

    # ===== 业务上下文 =====
    "pages": {pages_repr},               # 涉及页面链
    "preconditions": ["手机联网", "定位服务正常"],
{platform_block}

    # ===== 分级 =====
    "tier": "{tier}",                    # smoke / baseline / regression / exploratory / story / collector / greytest
    "priority": "{priority}",            # P0 / P1 / P2
    "tags": [],                          # 自由标签，如 ["transit", "kuikly"]

    # ===== 兼容性 =====
    "app_compat": {{
        "verified_versions": [],         # 跑通后填写，如 ["11.3.0"]
        "broken_versions": [],
        "min_version": "11.2.0",
    }},

    # ===== 稳定性预算 =====
    "stability_budget": {{"validation_runs": 10, "required_pass_rate": 0.95}},
    "time_budget": {{"max_case_seconds": 180, "max_step_seconds": 70}},
    "env": {{"city": "北京", "language": "zh-CN", "theme": "light", "font_scale": 1.0}},

    # ===== 生命周期 =====
    "lifecycle": "draft",                # draft（新建未跑通）→ active → stable；由 run_case 自动推进

    # ===== 原始场景（Phase 1 第一步锁定，全程不可修改）=====
    # ⚠️ 必填：从用户原始需求提取，Phase 1 第一步锁定，全程不可修改
    # "original_scenario": {{
    #     "given":  ["前置条件1", "前置条件2"],
    #     "when":   ["操作步骤1", "操作步骤2"],
    #     "then":   ["验证断言1"],
    # }},
}}


# ===== case 私有正则 (按需添加) =====
# 跳转使用 schema_jump 封装（禁止手动拼接 mapapp:// URL）
# PAGE_ANCHOR = re.compile(r"锚点文字|另一锚点")


def case_setup(ctx):
    """用例前置: 环境准备（⚠️ 结构必需，无需前置时保留 pass，禁止删除本函数）.

    常规写法（按需二选一，替换 pass）:
        lifecycle.setup(ctx, LOCATOR_STRATEGY_SUMMARY, go_home=True)  # 冷启动类
        lifecycle.setup(ctx, LOCATOR_STRATEGY_SUMMARY)                # schema 直跳类

    需要注入前置数据时（收藏/计划/家公司等）: 在此调用 seed_xxx(ctx, ...),
    对应的 cleanup_xxx 必须放到 case_teardown 中执行:
        from outputs.orchestration.fixtures.data_inject import (
            seed_favorites, cleanup_user_data,       # 收藏地点
            seed_plan, cleanup_plans,                # 出行计划
            seed_home_company, delete_home_company,  # 家/公司地址
            seed_route_favorites, cleanup_route_favorites,  # 路线收藏
        )
    """
    pass


def case_teardown(ctx):
    """用例清理: 现场恢复（⚠️ 结构必需，无需清理时保留 pass，禁止删除本函数）.

    常规写法（按需组合，替换 pass）:
        lifecycle.teardown(ctx, back_to_home=True)                   # 回首页
        lifecycle.teardown(ctx, back_to_home=True, stop_navi=True)   # 进入过导航态时
        cleanup_user_data(ctx, domains=["favorites"])                # 注入过数据时的对应清理
    """
    pass


def run(ctx):
    """主流程入口: 一句话描述完整流程.

    ⚠️ 结构强制（VIGIL-LINT-021）: run() 必须使用 try/finally 编排——
        - try 首行调用 case_setup(ctx)（无前置需求时 case_setup 内为 pass）
        - 步骤探针依次调用（薄编排层，不超过 15 行）
        - finally 调用 case_teardown(ctx)，步骤中途失败也确保现场清理
    """
    try:
        case_setup(ctx)
        # TODO: 在此填充探针调用序列（薄编排层，不超过 15 行）:
        #   _step1_open_page(ctx)
        #   _step2_tap_xxx(ctx)
        #   _step3_verify_xxx(ctx)
        raise NotImplementedError("请填充用例主流程")
    finally:
        case_teardown(ctx)


# ===== 探针函数 (run() 编排单元, 也可 --call 单独调用) =====

# --- 写法 0: 回到首页（Given「从首页开始」前置步骤）---
# 推荐使用 ctx.terminate_and_launch_app() 而非 schema 跳首页，稳定性更高。
# 默认包名 com.tencent.map（与 CASE_META["app_package"] 一致，可不传）。
# def _step0_launch_home(ctx):
#     """探针: 强制重启进入首页."""
#     _ensure_case_meta(ctx)
#     ctx.terminate_and_launch_app(
#         description="[locator=L1 structural_locator] 强制重启进入首页"
#     )
#     # 或等价写法: ctx.launch_app()  # force_stop=True 为默认值
#     ctx.wait_until_stable(**WS["app_launch"])
#     hit = wait.wait_for_text(ctx, re.compile(r"搜索地点|搜索"), max_wait_seconds=10)
#     ctx.expect(hit, "Given 失败: 首页未出现搜索框",
#                screen=hit.screen if hit else None, element=hit.element if hit else None,
#                label="首页搜索框")


# --- 写法 A: 传统三段式（L4 自定义筛选 / Kuikly 无 XML 场景）---
# def _step1_open_page(ctx):
#     """探针: schema 进入目标页."""
#     _ensure_case_meta(ctx)
#     ctx.open_schema(TARGET_SCHEMA, restart_app=True,
#                     description="[locator=L1 structural_locator] schema 进入目标页")
#     ctx.wait_until_stable(**WS["schema_jump"])
#     hit = wait.wait_for_text(ctx, PAGE_ANCHOR, max_wait_seconds=10)
#     ctx.expect(hit, "Then 1 失败: 未进入目标页",
#                screen=hit.screen if hit else None, element=hit.element if hit else None,
#                label="页面锚点")
#
#
# def _step2_tap_xxx(ctx):
#     """探针: 点击目标元素，断言页面跳转."""
#     _ensure_case_meta(ctx)
#     screen = ctx.capture()                          # 感知
#     elem = _locate_xxx(screen)                      # 定位 (私有 helper)
#     ctx.expect(elem is not None, "Then 2 失败: 未找到目标元素")
#     ctx.tap(elem, name="tap_xxx",
#             description="[locator=L1+L2 structural_locator] desc='...' 优先")
#     ctx.wait_until_stable(**WS["page_transition"])  # 等页面稳定
#     hit = wait.wait_for_text(ctx, PAGE_ANCHOR, max_wait_seconds=8)
#     ctx.expect(hit, "Then 2 失败: 未成功跳转",
#                screen=hit.screen if hit else None, element=hit.element if hit else None)
#
#
# --- 写法 B: enhanced_wait（推荐, L1/L2 直接定位场景）---
# def _step2_tap_xxx_enhanced(ctx):
#     """探针(enhanced_wait): 等目标元素出现 → tap → 等结果页锚点."""
#     _ensure_case_meta(ctx)
#     # wait_until_xml_stable 合并「等图像稳定 + 等元素出现 + 返回 screen+element」
#     # rid 支持简写: find.xml(rid="scroll_view") 自动匹配 com.tencent.map:id/scroll_view
#     _, elem = ctx.wait_until_xml_stable(
#         find.xml(rid="target_btn_id").or_xml(desc="目标按钮desc").or_text(r"目标文字|降级文字"),
#         **WS_XML["xml_element_appears"],            # require_stable_first=False, max=8s
#     )
#     ctx.expect(elem is not None, "Then 2 失败: 未找到目标元素")
#     ctx.tap(elem, name="tap_xxx",
#             description="[locator=L1 enhanced_wait] rid='...' 出现 → tap")
#     # tap 后等结果页锚点（合并 wait_until_stable + wait_until_text_appears + capture）
#     result_screen, anchor = ctx.wait_until_xml_stable(
#         find.xml(text=r"结果页锚点").or_text(r"结果页锚点"),
#         **WS_XML["xml_list_appears"],               # max=10s
#     )
#     ctx.expect(anchor is not None, "Then 2 失败: 结果页未出现锚点")
#
#
# --- 写法 C: swipe 滑动（起点用元素定位，终点用偏移量）---
# def _step3_swipe_list_up(ctx):
#     """探针: 列表向上滑动一屏."""
#     _ensure_case_meta(ctx)
#     # 起点用 rid 简写定位滚动容器，终点用相对偏移 (dx=0, dy=-400 向上滑)
#     ctx.swipe(
#         find.xml(rid="scroll_container"),
#         (0, -400),
#         duration_ms=300,
#         name="swipe_list_up",
#         description="[locator=L1 structural_locator] 列表向上滚动一屏",
#     )
#     ctx.wait_until_stable(**WS["ui_response"])
#
#
# --- 写法 D: double_tap 双击（适用于地图缩放/列表展开/双击进入详情等）---
# ⚠️ 仅支持单点双击；双指缩放请用写法 E
# def _step4_double_tap_zoom(ctx):
#     """探针: 双击地图放大."""
#     _ensure_case_meta(ctx)
#     # L1 写法：等目标元素出现后双击
#     _, zoom_btn = ctx.wait_until_xml_stable(
#         find.xml(desc="放大按钮").or_xml(desc="zoom in").or_text(r"放大|zoom"),
#         **WS_XML["xml_element_appears"],
#     )
#     ctx.expect(zoom_btn is not None, "Then N 失败: 未找到放大按钮")
#     ctx.double_tap(zoom_btn, interval_ms=100, name="double_tap_zoom",
#                    description="[locator=L1 structural_locator] desc='放大按钮' 双击")
#     ctx.wait_until_stable(**WS["ui_response"])
#     hit = wait.wait_for_text(ctx, re.compile(r"已放大|缩放级别"), max_wait_seconds=5)
#     ctx.expect(hit, "Then N 失败: 双击后未触发放大效果",
#                screen=hit.screen if hit else None, element=hit.element if hit else None)
#
#
# --- 写法 E1: pinch_out_u2/pinch_in_u2（方式一，uiautomator2 UiObject 风格，推荐首选）---
# 等价于 d().pinch_out(percent, steps) 或 d(resourceId=rid).pinch_out(percent, steps)
# ⚠️ 仅 AdbDriver 支持；SmartRunDriver 不支持，详见 SKILL.md §4.8.4
# def _step5_pinch_out_u2(ctx):
#     """探针: 双指放大地图（方式一，u2 UiObject 风格）.
#
#     intent:     pinch out zoom in map u2 双指 放大 缩放
#     capability: gesture.pinch
#     """
#     _ensure_case_meta(ctx)
#     # 方式 A：全屏放大（不传 target）
#     # ctx.pinch_out_u2(percent=100, steps=50, name="pinch_out_screen",
#     #                  description="[locator=L1 u2_screen] 全屏双指放大")
#
#     # 方式 B：rid 元素放大（推荐）
#     ctx.pinch_out_u2(find.xml(rid="map_view"), percent=80, steps=30,
#                      name="pinch_out_map_u2",
#                      description="[locator=L1 u2_element] rid=map_view percent=80 双指放大")
#     ctx.wait_until_stable(**WS["ui_response"])
#     # 断言：验证放大效果
#     # hit = wait.wait_for_text(ctx, re.compile(r"缩放级别"), max_wait_seconds=5)
#     # ctx.expect(hit, "Then N 失败: 双指放大后缩放级别未变化", screen=hit.screen if hit else None)
#
#
# --- 写法 E2: pinch_out/pinch_in（方式二，touch 接口逐步模拟，精细控制）---
# 任意 L1/L2/L3 定位，spread 像素精确控制；方式一不满足时使用
# def _step5_pinch_out_map(ctx):
#     """探针: 双指放大地图画布（方式二，touch 接口）.
#
#     intent:     pinch out zoom in map 双指 放大 缩放
#     capability: gesture.pinch
#     """
#     _ensure_case_meta(ctx)
#     screen, map_view = ctx.wait_until_xml_stable(
#         find.xml(rid="map_view").or_xml(desc="地图"),
#         **WS_XML["xml_element_appears"],
#     )
#     ctx.expect(map_view is not None, "Then N 失败: 未找到地图画布")
#     ctx.pinch_out(map_view, steps=25, name="pinch_out_map",
#                   description="[locator=L1 structural_locator] rid=map_view 双指放大")
#     ctx.wait_until_stable(**WS["ui_response"])
#
#
# def _step6_pinch_in_map(ctx):
#     """探针: 双指缩小地图画布（方式二，touch 接口）.
#
#     intent:     pinch in zoom out map 双指 缩小 收拢
#     capability: gesture.pinch
#     """
#     _ensure_case_meta(ctx)
#     screen, map_view = ctx.wait_until_xml_stable(
#         find.xml(rid="map_view").or_xml(desc="地图"),
#         **WS_XML["xml_element_appears"],
#     )
#     ctx.expect(map_view is not None, "Then N 失败: 未找到地图画布")
#     # 手动指定 spread（精确控制缩小幅度），steps=20（默认）
#     ctx.pinch_in(map_view, spread=200, name="pinch_in_map",
#                  description="[locator=L1 structural_locator] rid=map_view spread=200 双指缩小")
#     ctx.wait_until_stable(**WS["ui_response"])


# ===== case 私有定位 helper =====
# ⚠️ [VIGIL-LINT-010B critical] 每个私有 helper 必须包含 intent: + capability: 字段，
#    否则后续 AI 检索时无法发现此 helper（common_method_search 私有轨不可达）。
#
# 最低要求（两行即可）：
#     intent:     「中英混合同义词，空格分隔」
#     capability: 「vocab.yaml 中已存在的 id」
#
# 完整规范示例（推荐）：
# def _locate_xxx(screen):
#     """定位 xxx 按钮（L1 rid → L1 desc → L2 OCR 降级）.
#
#     intent:     locate find xxx button 定位 查找 按钮
#     capability: element.locate
#     aliases:    _find_xxx _get_xxx_element
#     suitable:   xxx 页面 xxx 按钮存在时
#     unsuitable: xxx 不可见 / 页面未加载完成时
#
#     证据来源: <模块>/ui-index.md:L<行> rid='...' / desc='...' / accessibility='...'
#     rid 支持简写: find.xml(rid="scroll_view") 自动匹配 com.tencent.map:id/scroll_view
#     """
#     return (
#         find.xml(rid="target_rid")               # 简写, 自动补全前缀
#         .or_xml(desc=r"目标desc")
#         .or_xml(text=r"目标text")
#         .or_text(r"目标OCR文字")
#     ).resolve(screen)
#
#
# --- 区域限制写法（优先使用 in_region_normalized_1000）---
#
# 【推荐】in_region_normalized_1000：使用 1000×1000 归一化坐标，与 snap/crop/find MCP 工具
#         返回的坐标体系一致，不随设备分辨率变化：
#
# def _locate_start_navi_btn(screen):
#     """定位底部"开始导航"按钮（在屏幕下半区查找，归一化 region）.
#
#     intent:     start navigate 开始导航 导航按钮
#     capability: element.locate
#     """
#     return (
#         find.xml(desc="开始导航").or_xml(text="开始导航").or_text(r"开始导航")
#         .in_region_normalized_1000(0, 600, 1000, 1000)  # 屏幕下 40% 区域
#     ).resolve(screen)
#
# def _locate_my_location_btn(screen):
#     """定位右下角"我的位置"图标（L3 模板，归一化 region 约束）.
#
#     intent:     my location 我的位置 定位按钮
#     capability: element.locate
#     """
#     return (
#         find.template("my_location_icon")
#         .in_region_normalized_1000(700, 650, 1000, 1000)  # 右下角 30%×35% 区域
#     ).resolve(screen)
#
# 【注意】不推荐直接使用 in_region(BBox(x1,y1,x2,y2)) 传入绝对像素坐标：
#   - 像素坐标与设备分辨率绑定（1080p vs 720p 差异巨大）
#   - 建议改用 in_region_normalized_1000(n_x1, n_y1, n_x2, n_y2) 统一归一化坐标


# ===== 前置守卫 =====

def _ensure_case_meta(ctx):
    """探针 --call 单独调用时的 case_meta 兜底（等价于 lifecycle.ensure_case_meta）.

    注: 在 run() 中已通过 lifecycle.setup 统一处理, 此函数仅供各探针函数开头调用,
    保证 --call 单独执行时也能正确写入 locator_strategy_summary.
    可直接替换为: lifecycle.ensure_case_meta(ctx, LOCATOR_STRATEGY_SUMMARY)
    """
    lifecycle.ensure_case_meta(ctx, LOCATOR_STRATEGY_SUMMARY)


# ===== 历史 @operation 片段示例, 复制后修改 =====
# # @operation id=open_search_from_home
# # @operation from=MainMapPage
# # @operation to=SearchInputPage
# # @operation intent=打开首页搜索框
# # @operation anchors=搜索,search_icon
# def _open_search_from_home(ctx):
#     _, search_box = ctx.wait_until_xml_stable(
#         find.xml(desc=r"搜索地点|搜索").or_text(r"^搜索"),
#         **WS_XML["xml_element_appears"],
#     )
#     ctx.expect(search_box is not None, "未找到搜索框")
#     ctx.tap(search_box, name="tap_search_box",
#             description="[locator=L1+L2 enhanced_wait] 搜索框出现 → tap")
#     hit = wait.wait_for_text(ctx, re.compile(r"搜索地点|搜索商户"), max_wait_seconds=5)
#     ctx.expect(hit, "未跳转到搜索页",
#                screen=hit.screen if hit else None, element=hit.element if hit else None)
'''


_CASE_MD_TEMPLATE = """# {title}

> case_id: `{id}`
> domain: `{domain}` | author: `{author}` | tier: `{tier}` | priority: `{priority}`
> created_at: `{created_at}`

## 前置条件

- 手机联网，定位服务正常
- （按需补充其他前置条件）
- **数据注入（如无需数据前置可删除此节）**: 通过 `data_inject` 注入，在 `run()` 中 `setup` 后调用，`finally` 中清理。
  - 收藏地点: `seed_favorites(ctx, count=5)` / `cleanup_user_data(ctx, domains=["favorites"])`
  - 出行计划: `seed_plan(ctx)` / `cleanup_plans(ctx)`
  - 家/公司: `seed_home_company(ctx, home_poi=..., company_poi=...)` / `delete_home_company(ctx, home=True, company=True)`
  - 路线收藏: `seed_route_favorites(ctx, mode="car")` / `cleanup_route_favorites(ctx)`
  - 详见 `outputs/orchestration/fixtures/data_inject.py`

## 步骤与期望

| # | 操作 | 期望结果 |
|---|------|---------|
| 1 | （填充步骤） | （填充期望） |

## 页面跳转链

`{pages_chain}`

## 截图索引

> 运行后自动填充，或在 Phase 3 收尾时人工添加关键截图说明。

## 备注

<!-- 兼容性注意事项 / 已知问题 / 后续 TODO -->
"""

_CHANGELOG_TEMPLATE = """# CHANGELOG

## v{created_at} — {author}
- 初始创建（自动生成骨架）
"""


def _slug(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]+", "_", s).strip("_")


# 分支命名规范（SKILL.md §10.1）：<type>/<owner>/<short-desc>
_BRANCH_VALID_TYPES = {"feature", "fix", "chore"}


def _get_author_from_git_branch() -> str | None:
    """从当前 git 分支名提取 author.

    分支格式（规范 §10.1）：<type>/<owner>/<short-desc>
    例如 chore/tianyuzwang/framework → author = tianyuzwang

    Returns:
        owner 段字符串；若分支不匹配预期格式或 git 不可用则返回 None。
    """
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, check=True,
        )
        branch = result.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None

    if not branch or branch == "HEAD":
        return None  # detached HEAD

    parts = branch.split("/")
    if len(parts) < 3:
        return None  # 不符合 <type>/<owner>/<short-desc> 格式

    if parts[0] not in _BRANCH_VALID_TYPES:
        return None  # type 段不在 feature/fix/chore 中

    author = parts[1]
    if not author:
        return None

    return author


def _load_source_case_meta(path: Path) -> dict:
    """通过 AST 安全读取 source case 的 CASE_META 字面量。"""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError) as exc:
        raise ValueError(f"无法读取 source case: {exc}") from exc
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if any(isinstance(t, ast.Name) and t.id == "CASE_META" for t in node.targets):
            value = ast.literal_eval(node.value)
            if isinstance(value, dict):
                return value
    raise ValueError(f"source case 缺少 CASE_META dict 字面量: {path}")


def main(argv: List[str] | None = None) -> int:
    import datetime

    parser = argparse.ArgumentParser(description="生成 case 骨架（符合用例管理规范 §1.1 §2 §3）")
    parser.add_argument("--platform", choices=["android", "ios"], default="android")
    parser.add_argument("--source-case", default="",
                        help="Android source case.py；platform=ios 时默认在同目录生成 case_ios.py")
    parser.add_argument("--app-bundle-id", default="com.tencent.sosomap.dailybuild",
                        help="iOS App bundle id")
    parser.add_argument("--id", default=None,
                        help="case_id；使用 --source-case 时默认继承")
    parser.add_argument("--title", default=None, help="用例标题；使用 --source-case 时默认继承")
    parser.add_argument("--domain", default=None,
                        help="业务域；使用 --source-case 时默认继承")
    parser.add_argument("--feature", default=None, help="特性短语；使用 --source-case 时默认继承")
    parser.add_argument("--pages", default=None, help="页面链，逗号分隔；使用 --source-case 时默认继承")
    parser.add_argument("--author", default=None,
                        help="用例编写者（可选；不传时自动从当前 git 分支名提取）")
    parser.add_argument("--tier", required=True,
                        choices=["smoke", "baseline", "regression", "exploratory", "story",
                                 "collector", "greytest"],
                        help="用例分级（必填：smoke / baseline / regression / exploratory / story / collector / greytest）")
    parser.add_argument("--priority", required=True,
                        choices=["P0", "P1", "P2"],
                        help="优先级；source case 模式默认继承")
    parser.add_argument("--requirement_id", default=None,
                        help="关联 需求平台 用例 ID（纯数字字符串）；可选")
    parser.add_argument("--out", default=None,
                        help="输出路径: 可以是 case.py 文件路径、case 目录、或父目录；"
                             " 未指定时按规范目录 outputs/test_cases/{domain}/{id}/case.py 生成")
    parser.add_argument("--walkthrough", default=None, metavar="POI_UID",
                        help="走查模式（模式 D）: 从 test_cases/poi_walkthrough/pois.yaml 按 uid 读 POI, "
                             "自动填充 title/domain/feature/pages 并用走查薄 case 模板生成; "
                             "流程见 references/phase2/poi-walkthrough-guide.md")
    args = parser.parse_args(argv)

    source_path = Path(args.source_case).resolve() if args.source_case else None
    source_meta: dict = {}
    if source_path is not None:
        if args.platform != "ios":
            print("[error] --source-case 当前仅用于 platform=ios 迁移", file=sys.stderr)
            return 1
        if not source_path.is_file():
            print(f"[error] source case 不存在: {source_path}", file=sys.stderr)
            return 1
        try:
            source_meta = _load_source_case_meta(source_path)
        except ValueError as exc:
            print(f"[error] {exc}", file=sys.stderr)
            return 1

    # ── 走查模式（模式 D）: 从 pois.yaml 读 POI 数据自动填充 ──
    walkthrough_poi: dict = {}
    if args.walkthrough:
        walkthrough_poi = _load_walkthrough_poi(args.walkthrough)
        if not walkthrough_poi:
            return 1
        _check_vlm_backend_available()  # 生成不阻塞, 仅提前暴露配置缺失
        if args.platform != "android":
            print("[error] 走查模式当前仅支持 android", file=sys.stderr)
            return 1

    args.id = args.id or source_meta.get("id")
    args.title = args.title or source_meta.get("title")
    args.domain = args.domain or source_meta.get("domain")
    args.feature = args.feature or source_meta.get("feature")
    args.tier = args.tier or source_meta.get("tier")
    args.priority = args.priority or source_meta.get("priority")
    if args.walkthrough:
        # 走查模式默认值（用户显式传参可覆盖）
        args.title = args.title or f"POI走查: {walkthrough_poi.get('name', '')}".rstrip(": ")
        args.domain = "poi_walkthrough"
        args.feature = "poi_data_walkthrough"
    required_values = {
        "id": args.id, "title": args.title, "domain": args.domain,
        "feature": args.feature, "tier": args.tier, "priority": args.priority,
    }
    missing = [key for key, value in required_values.items() if not value]
    if missing:
        print(f"[error] 缺少必填参数/可继承字段: {missing}", file=sys.stderr)
        return 1
    if args.pages:
        pages = [p.strip() for p in args.pages.split(",") if p.strip()]
    else:
        pages = list(source_meta.get("pages") or [])
    if args.walkthrough and not pages:
        pages = ["MainMapPage", "PoiDetailPage"]
    if not pages:
        print("[error] 缺少 pages；请传 --pages 或在 source CASE_META 中提供", file=sys.stderr)
        return 1
    created_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # ⚠️ 强制约束（SKILL.md §3.6）：author 必须从当前 git 分支名提取
    # 分支格式：<type>/<owner>/<short-desc>（规范 §10.1）
    git_author = _get_author_from_git_branch()
    if git_author is None:
        print(
            "[error] 无法从当前 git 分支提取 author。\n"
            "  要求分支命名格式：<type>/<owner>/<short-desc>（type ∈ feature/fix/chore）\n"
            "  示例：feature/tianyuzwang/bus-realtime-eta\n"
            "  请切换到符合规范的分支后重试。",
            file=sys.stderr,
        )
        return 1
    if args.author is not None and args.author != git_author:
        print(
            f"[warn] --author={args.author} 与 git 分支 owner={git_author} 不一致，"
            f"已强制使用 git 分支 owner。",
            file=sys.stderr,
        )
    author = git_author

    target_filename = "case_ios.py" if args.platform == "ios" else "case.py"
    target_md_filename = "case_ios.md" if args.platform == "ios" else "case.md"
    # source 迁移默认同目录；新建仍按 domain/case_id 创建目录。
    if source_path is not None:
        case_dir = source_path.parent
    elif args.out is None:
        _domain_slug = _slug(args.domain)
        if args.id.startswith("collect_"):
            case_dir = Path(f"outputs/test_cases/{_domain_slug}/collectors/{args.id}")
        else:
            case_dir = Path(f"outputs/test_cases/{_domain_slug}/{args.id}")
    else:
        out_path = Path(args.out)
        if out_path.name in {"case.py", "case_ios.py"}:
            case_dir = out_path.parent
            target_filename = out_path.name
        elif out_path.name == args.id:
            case_dir = out_path
        else:
            case_dir = out_path / args.id

    target_path = case_dir / target_filename
    if target_path.exists():
        print(f"[error] 目标脚本已存在，拒绝覆盖: {target_path}", file=sys.stderr)
        return 1
    if source_path is None and case_dir.exists():
        print(f"[error] case 目录已存在: {case_dir}", file=sys.stderr)
        return 1
    case_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "assets" / args.platform / "templates").mkdir(parents=True, exist_ok=True)
    (case_dir / "logs" / args.platform).mkdir(parents=True, exist_ok=True)

    if args.platform == "ios":
        platform_block = (
            '    "platform": "ios",\n'
            f'    "app_bundle_id": {args.app_bundle_id!r},\n'
            f'    "source_case": {source_path.name!r},\n' if source_path else
            '    "platform": "ios",\n'
            f'    "app_bundle_id": {args.app_bundle_id!r},'
        )
    else:
        platform_block = '    "platform": "android",\n    "app_package": "com.tencent.map",'
    if args.walkthrough:
        # 走查模式（模式 D）: 用走查薄 case 模板 + 附带 case_meta.yaml
        content = _WALKTHROUGH_CASE_TEMPLATE.format(
            poi_name=walkthrough_poi.get("name", ""),
            uid=args.walkthrough,
            id=args.id,
            title=args.title,
            pages_repr=repr(pages),
            author=author,
            tier=args.tier,
            priority=args.priority,
            requirement_id=repr(args.requirement_id),
            created_at=created_at,
        )
        target_path.write_text(content, encoding="utf-8")
        print(f"已生成: {target_path}")
        pages_yaml = "\n".join(f"- {p}" for p in pages)
        meta_yaml_path = case_dir / "case_meta.yaml"
        meta_yaml_path.write_text(
            _WALKTHROUGH_META_YAML_TEMPLATE.format(
                id=args.id, title=args.title, created_at=created_at, author=author,
                pages_yaml=pages_yaml, tier=args.tier, priority=args.priority,
                uid=args.walkthrough,
            ),
            encoding="utf-8",
        )
        print(f"已生成: {meta_yaml_path}")
        print("[hint] 走查 case 下一步: lint_case.py → run_case.py --driver adb --runs 1"
              "（流程: references/phase2/poi-walkthrough-guide.md §3 Step 4）")
        return 0
    content = _CASE_TEMPLATE.format(
        id=args.id,
        title=args.title,
        domain=args.domain,
        feature=args.feature,
        pages_repr=repr(pages),
        author=author,
        tier=args.tier,
        priority=args.priority,
        requirement_id=repr(args.requirement_id),
        created_at=created_at,
        platform_block=platform_block,
    )
    target_path.write_text(content, encoding="utf-8")
    print(f"已生成: {target_path}")

    # case.md / case_ios.md — 用例说明
    pages_chain = " → ".join(pages) if pages else "（待填充）"
    md_content = _CASE_MD_TEMPLATE.format(
        id=args.id,
        title=args.title,
        domain=args.domain,
        author=author,
        tier=args.tier,
        priority=args.priority,
        created_at=created_at,
        pages_chain=pages_chain,
    )
    (case_dir / target_md_filename).write_text(md_content, encoding="utf-8")
    print(f"已生成: {case_dir / target_md_filename}")

    # CHANGELOG.md — 用例变更日志（规范 §4.1.C）
    changelog_content = _CHANGELOG_TEMPLATE.format(
        created_at=created_at,
        author=author,
    )
    changelog_path = case_dir / "CHANGELOG.md"
    if changelog_path.exists():
        with changelog_path.open("a", encoding="utf-8") as changelog:
            changelog.write(
                f"\n## v{created_at} — {author}\n"
                f"- 新增 {args.platform} 平台脚本 `{target_filename}`\n"
            )
        print(f"已更新: {changelog_path}")
    else:
        changelog_path.write_text(changelog_content, encoding="utf-8")
        print(f"已生成: {changelog_path}")

    # ── 同步 CASE_META 到数据库（替代 sync_cases 文件扫描）──
    # 生成即入库：避免 AI 改错文件 meta 导致后续同步失败。
    # DB 不可用时降级跳过，不影响用例文件生成。
    case_meta = {
        "id": args.id,
        "title": args.title,
        "requirement_id": args.requirement_id,
        "case_seq": None,
        "created_at": created_at,
        "updated_at": created_at,
        "domain": args.domain,
        "feature": args.feature,
        "author": author,
        "contributors": [],
        "pages": pages,
        "preconditions": ["手机联网", "定位服务正常"],
        "platform": args.platform,
        **({"app_bundle_id": args.app_bundle_id, "source_case": source_path.name if source_path else None}
           if args.platform == "ios" else {"app_package": "com.tencent.map"}),
        "tier": args.tier,
        "priority": args.priority,
        "tags": [],
        "app_compat": {"verified_versions": [], "broken_versions": [], "min_version": "11.2.0"},
        "stability_budget": {"validation_runs": 10, "required_pass_rate": 0.95},
        "time_budget": {"max_case_seconds": 180, "max_step_seconds": 70},
        "env": {"city": "北京", "language": "zh-CN", "theme": "light", "font_scale": 1.0},
        "lifecycle": "draft",
    }
    try:
        from scripts.db.models import upsert_case_from_case_meta
        try:
            case_rel = target_path.resolve().relative_to(PROJECT_ROOT).as_posix()
        except ValueError as exc:
            raise ValueError(f"生成路径必须位于项目目录内: {target_path}") from exc
        cid = upsert_case_from_case_meta(
            case_meta, case_path=case_rel, platform=args.platform,
        )
        if cid:
            print(f"已写入数据库: cases.case_id={cid}")
        else:
            print("[warn] 数据库写入跳过（DB 不可用），用例文件已正常生成", file=sys.stderr)
    except Exception as _e:
        print(f"[warn] 数据库写入失败 ({_e})，用例文件已正常生成", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
