# case-writing-guide.md

> 配合 `outputs/` 框架，生成单文件 `case.py` 的标准写法——探针+编排模式。

## 1. case.py 文件结构

```text
case.py
├── 模块 docstring          # 需求覆盖范围 + 页面跳转链
├── imports
├── LOCATOR_STRATEGY_SUMMARY # 每步定位策略声明
├── CASE_META               # 元数据
├── 私有常量与正则 pattern
├── case_setup(ctx)          # 用例前置（无需求时 pass，结构必需）
├── case_teardown(ctx)       # 用例清理：现场清理统一收敛于此（无需求时 pass，结构必需）
├── run(ctx)                 # 薄编排层：try/finally 包裹，只调探针函数
├── # ===== case 私有 helper =====
│   ├── _locate_xxx(screen)  # 纯定位函数（无 ctx）
│   ├── _handle_xxx(ctx)     # 含 ctx 的辅助操作
│   └── _locator_result(...) # trace 回溯 helper
├── # ===== 探针函数（run() 编排单元，也可 --call 单独调用） =====
│   ├── _step1_xxx(ctx)
│   ├── _step2_xxx(ctx)
│   └── ...
├── # ===== 前置守卫 =====
│   └── _ensure_case_meta(ctx)
└── # @operation 注释
```

**核心原则**：`run()` 是探针函数的薄编排层，不内联任何操作逻辑。所有步骤代码写在探针函数中。

## 2. run() — 薄编排层（⚠️ 强制 try/finally 结构）

> **结构强制（VIGIL-LINT-021 critical）**：`run()` 必须用 try/finally 包裹——
> `try` 首行调 `case_setup(ctx)`，`finally` 调 `case_teardown(ctx)`。
> `case_setup` / `case_teardown` 必须定义，**即使无需求也保留 `pass` 空结构**；
> 现场清理（`lifecycle.teardown` / 数据 cleanup）统一收敛到 `case_teardown`。
> 目的：步骤中途失败时现场仍能清理（数据残留 / 导航态未退出 / App 停留深层页面都会污染后续用例）。

> **默认设备环境约束（禁止多余前置）**：
>
> 测试设备已预置以下默认环境，**这些条件在 `case_setup` 中一律不需要调用函数处理，直接 `pass` 即可**：
> - Mock 定位已固定为北京·示例起点南门（lat=0.000000, lng=0.000000）
> - 已配置路线原始轨迹导航模式
> - 测试账号已登录
> - 位置权限已授权
>
> **只有以下场景才需要在 `case_setup` 中显式操作**：切换非默认位置、预置/清除出行计划或行程指南、预置/清除家/公司地址、注入其他用户数据（收藏等）。

```python
def case_setup(ctx):
    """用例前置: 环境准备（无前置需求时保留 pass，结构必需）."""
    ctx.env.ensure_locked()
    ctx.evidence.case_meta["locator_strategy_summary"] = LOCATOR_STRATEGY_SUMMARY

def case_teardown(ctx):
    """用例清理: 现场恢复（无清理需求时保留 pass，结构必需）."""
    # lifecycle.teardown(ctx, back_to_home=True)  # 按需配置

def run(ctx):
    """主流程入口: 一句话描述完整流程.

    直接编排探针函数，探针既可在 run() 内连续调用（共享 ctx），
    也可通过 --call 单独调用（设备状态共享，ctx 重建）。
    """
    try:
        case_setup(ctx)
        _step1_go_home(ctx)
        _step2_tap_search_box(ctx)
        _step3_input_keyword(ctx)
        _step4_tap_sug_poi(ctx)
        _step5_click_route_btn(ctx)
        _step6_click_bike_tab(ctx)
        _step7_start_bike_navi(ctx)
        _step8_exit_navi(ctx)
    finally:
        case_teardown(ctx)
```

**规则**：
- `run()` 只做 `case_setup` → 探针序列 → `finally case_teardown` 的编排，不超过 15 行
- `case_setup` / `case_teardown` 必须定义（无需求时 `pass`），禁止删除
- 现场清理逻辑（`lifecycle.teardown` / `cleanup_xxx`）统一收敛到 `case_teardown`，不在 `run()` 内联
- 不在 `run()` 中写 `ctx.capture()` / `ctx.tap()` / `ctx.expect()` 等操作
- 每个探针函数对应一个完整的 `定位 → 动作 → 断言` 三段

## 3. 探针函数标准模板

有两种等价写法，根据是否有 XML 可用选择：

### 写法 A：传统三段式（L4 自定义筛选 / Kuikly 无 XML 场景）

```python
def _stepN_<verb>_<target>(ctx):
    """探针: 一句话描述本步操作与断言."""
    _ensure_case_meta(ctx)                          # 前置守卫
    screen = ctx.capture()                          # 感知
    elem = _locate_xxx(screen)                      # 定位（私有 helper 或 find 链）
    ctx.expect(elem is not None, "Then N 失败: ...") # 断言定位
    ctx.tap(elem, name="tap_xxx",                   # 动作
            description="[locator=Lx strategy] 一句话定位策略")
    ctx.wait_until_stable(**WS["page_transition"])   # 等待稳定
    ok = wait.wait_until_text_appears(ctx, ANCHOR, max_wait_seconds=8)  # 断言结果
    ctx.expect(ok, "Then N 失败: ...")
```

### 写法 B：enhanced_wait（推荐，L1/L2 直接定位场景）

> `wait_until_xml_stable` 合并了「等图像稳定 + 等元素出现 + 返回 screen+element」，
> 消除手动 `capture → resolve → wait_until_text_appears` 三段拼接。

```python
def _stepN_<verb>_<target>(ctx):
    """探针(enhanced_wait): 一句话描述本步操作与断言."""
    _ensure_case_meta(ctx)
    # ① 等元素出现 + 图像稳定（合并 capture + resolve + wait）
    _, elem = ctx.wait_until_xml_stable(
        find.xml(desc="<desc>").or_text(r"<pattern>"),
        **WS_XML["xml_element_appears"],   # require_stable_first=False, max=8s
    )
    ctx.expect(elem is not None, "Then N 失败: ...")
    ctx.tap(elem, name="tap_xxx",
            description="[locator=L1 enhanced_wait] desc='<desc>' 出现 → tap")
    # ② tap 后等目标页出现（合并 wait_until_stable + wait_until_text_appears + capture）
    result_screen, anchor = ctx.wait_until_xml_stable(
        find.xml(text=ANCHOR.pattern).or_text(ANCHOR.pattern),
        **WS_XML["xml_list_appears"],      # require_stable_first=False, max=10s
    )
    ctx.expect(anchor is not None, "Then N 失败: ...")
```

**选择指南**：

| 场景 | 推荐写法 |
|---|---|
| L1 XML 可用，目标文字清晰 | 写法 B（enhanced_wait） |
| L4 自定义筛选（OCR 聚类 / 过滤广告） | 写法 A（先 capture 再私有 helper） |
| Kuikly WebView 无 XML，页面指纹对比 | 写法 A + `wait_until_xml_stable(locator=None)` |
| 等输入框聚焦 | 写法 B + `focused=True, **WS_XML["xml_input_focused"]` |

**命名规范**：`_stepN_<verb>_<target>`，N 从 1 开始递增，不带页面前缀。

**探针三段式**：

| 阶段 | 传统写法 | enhanced_wait 写法 |
|---|---|---|
| 定位 | `screen = ctx.capture(); elem = _locate_xxx(screen)` | `_, elem = ctx.wait_until_xml_stable(locator, **WS_XML[...])` |
| 动作 | `ctx.tap(elem, name=..., description=...)` | 同左 |
| 断言 | `ctx.expect(ok, "Then N 失败: ...")` | 同左（anchor 命中即断言） |

## 4. 前置守卫 — `_ensure_case_meta`

```python
def _ensure_case_meta(ctx):
    """确保 case_meta 中已写入 locator_strategy_summary.

    run() 内由 run() 统一初始化，探针无需重复；
    --call 单独调用时由本函数兜底初始化。
    """
    if "locator_strategy_summary" not in ctx.evidence.case_meta:
        ctx.env.ensure_locked()
        ctx.evidence.case_meta["locator_strategy_summary"] = LOCATOR_STRATEGY_SUMMARY
```

每个探针函数开头必须调用 `_ensure_case_meta(ctx)`。

## 5. 上下文状态共享规则

| 调用方式 | ctx 对象 | 设备状态 | 共享范围 |
|---|---|---|---|
| `run()` 内连续调探针 | **同一个** ctx | 同一个 driver | **完全共享**（evidence/case_meta/_last_screen） |
| `--call _step1` → `--call _step2` | 每次**新建** ctx | 同一个 driver | **仅设备页面状态共享** |
| `--run` 整跑 | 同一个 ctx | 同一个 driver | 完全共享 |

**关键约束**：
- ❌ 不要通过 `ctx.evidence.case_meta["_key"]` 在探针间传递状态
- ✅ 跨步状态通过**设备页面状态**隐式传递（截图检测当前页面）
- ✅ 探针必须**自愈式**：先检测当前是否已在目标状态，再做操作

**示例**（自愈式退出导航）：

```python
def _step8_exit_navi(ctx):
    """探针: 退出导航 → 验证小结页."""
    _ensure_case_meta(ctx)
    # 自愈: 先检测是否已在小结页（跨 --call 场景）
    screen = ctx.capture()
    if screen.find_text(SUMMARY_ANCHOR) is not None:
        return  # 已在目标页，跳过
    # 等待自然到达
    if wait.wait_until_text_appears(ctx, SUMMARY_ANCHOR, max_wait_seconds=60):
        return
    # 手动退出
    ctx.press_back()
    ctx.wait_until_stable(**WS["ui_response"])
    # ... 确认退出逻辑
    ctx.expect(summary_ok, "Then 8 失败: 未展示小结页")
```

## 6. 完整示例 — case11

以下为已验证通过的 case11 完整骨架，可直接作为新 case 模板：

```python
"""
case11: 首页搜索"国奥村东区南门"→Sug选点→POI详情→骑行路线→发起骑行导航→结束

页面跳转链: HomePage → SearchSugPage → SearchSugResultPage → PoiDetailMiddleCard
→ MultiRoutePage(骑行) → BikeNavigationPage → NavigationEndSmallCard
"""
import re
import logging
from typing import Optional

from outputs.vigil_core import find
from outputs.vigil_core.runtime.context import ExpectFailed
from outputs.vigil_core.runtime.wait_specs import WAIT_SPECS as WS
from outputs.vigil_core.types import Element
from outputs.vigil_toolbox import layout, click_target as ct, wait, assertions, schema_jump

logger = logging.getLogger(__name__)


LOCATOR_STRATEGY_SUMMARY = [
    {"step": "open_map_home",             "locator": "L1",   "strategy": "structural_locator",          "summary": "terminate_and_launch_app 冷启动进入首页（VIGIL-LINT-014）"},
    {"step": "home_click_search_box",     "locator": "L1+L2","strategy": "structural_locator+text_ocr_helper","summary": "L1 desc/text + L2 OCR 降级"},
    {"step": "sug_input_text",            "locator": "L2",   "strategy": "text_ocr_helper",              "summary": "YosemiteIME 输入中文"},
    {"step": "sug_tap_poi_suggestion",    "locator": "L1+L2","strategy": "structural_locator+text_ocr_helper","summary": "accessibility 模糊匹配 + OCR 降级"},
    {"step": "poi_detail_click_route_btn","locator": "L1",   "strategy": "structural_locator",           "summary": "desc='路线' 优先"},
    {"step": "multi_route_click_bike_tab","locator": "L1",   "strategy": "structural_locator",           "summary": "desc='骑行' 匹配选中/未选中态"},
    {"step": "multi_route_start_bike_navi","locator": "L1",  "strategy": "structural_locator",           "summary": "desc='电动车导航'（运行时校准）"},
    {"step": "bike_navi_verify",          "locator": "L1+L2","strategy": "structural_locator+text_ocr_helper","summary": "rid=navi_panel_containing + OCR 锚点"},
    {"step": "verify_summary_page",       "locator": "L1+L2","strategy": "structural_locator+text_ocr_helper","summary": "XML text + OCR 锚点"},
]

CASE_META = {
    "id": "case11_search_bike_navi",
    "title": "首页搜索→骑行导航全链路",
    "domain": "poi",
    "feature": "ranking",
    "pages": ["HomePage","SearchSugPage","SearchSugResultPage",
              "PoiDetailMiddleCard","MultiRoutePage","BikeNavigationPage","NavigationEndSmallCard"],
    "stability_budget": {"validation_runs": 10, "required_pass_rate": 0.95},
    "time_budget": {"max_case_seconds": 180, "max_step_seconds": 70},
    "env": {"city": "北京", "language": "zh-CN"},
    "app_package": "com.tencent.map",
    "preconditions": ["手机联网", "定位在北京"],
}

# ===== 私有常量 =====
SEARCH_KEYWORD = "国奥村东区南门"

# ===== 私有正则 =====
HOME_PAGE_ANCHOR      = re.compile(r"搜索|路线|附近|图层")
SUG_PAGE_ANCHOR       = re.compile(r"搜索|历史搜索|搜索建议")
SUG_RESULT_ANCHOR     = re.compile(r"国奥村|东区南门")
POI_DETAIL_ANCHOR     = re.compile(r"距你|路线|导航|地址")
MULTI_ROUTE_ANCHOR    = re.compile(r"驾车|公交|步行|骑行|打车")
BIKE_ROUTE_ANCHOR     = re.compile(r"公里|分钟|方案\d|推荐路线")
BIKE_NAVIGATION_ANCHOR = re.compile(r"公里|剩余|米后|km/h|退出")
SUMMARY_ANCHOR        = re.compile(r"路段里程|行程回顾|已到达|目的地是否找得到")
EXIT_CONFIRM_PATTERN  = re.compile(r"退出导航|确定退出|结束导航")


# ===== 主流程（薄编排层，强制 try/finally 结构） =====

def case_setup(ctx):
    """用例前置: 环境准备（无前置需求时保留 pass，结构必需）."""
    ctx.env.ensure_locked()
    ctx.evidence.case_meta["locator_strategy_summary"] = LOCATOR_STRATEGY_SUMMARY

def case_teardown(ctx):
    """用例清理: 现场恢复（无清理需求时保留 pass，结构必需）."""
    # lifecycle.teardown(ctx, back_to_home=True)  # 按需配置

def run(ctx):
    try:
        case_setup(ctx)
        _step1_go_home(ctx)
        _step2_tap_search_box(ctx)
        _step3_input_keyword(ctx)
        _step4_tap_sug_poi(ctx)
        _step5_click_route_btn(ctx)
        _step6_click_bike_tab(ctx)
        _step7_start_bike_navi(ctx)
        _step8_exit_navi(ctx)
    finally:
        case_teardown(ctx)


# ===== case 私有 helper =====

def _locate_search_box(screen):
    """L1 XML desc/text → L1 层级降级 → L2 OCR"""
    result = find.xml(desc=r"搜索地点|搜索输入|搜索").or_xml(text=r"搜索地点|搜索输入|搜索").resolve(screen)
    if result is not None:
        return result
    for node in (screen.xml_nodes or []):
        if not node.clickable:
            continue
        if node.text and re.search(r"搜索", node.text):
            return Element(bbox=node.bbox, kind="xml", text=node.text, name="search_box",
                           evidences=[f"xml:text_search:{node.text[:30]}"])
        if node.desc and re.search(r"搜索", node.desc):
            return Element(bbox=node.bbox, kind="xml", text=node.desc, name="search_box",
                           evidences=[f"xml:desc_search:{node.desc[:30]}"])
    return find.text(r"搜索地点|搜索").resolve(screen)


def _locate_sug_poi(screen):
    """L1 desc 模糊匹配 → L1 XML text → L2 OCR 聚类取最靠上"""
    result = find.xml(desc=r".*国奥村.*").or_xml(text=r"国奥村东区南门").resolve(screen)
    if result is not None:
        return result
    candidates = [l for l in (screen.ocr_lines or []) if re.search(r"国奥村", getattr(l, "text", ""))]
    candidates.sort(key=lambda l: getattr(l, "bbox", None).y1 if hasattr(l, "bbox") else 0)
    if candidates:
        hit = candidates[0]
        return Element(bbox=hit.bbox, kind="ocr", text=getattr(hit, "text", ""), name="sug_poi_item",
                       evidences=["ocr:sug_poi_国奥村"])
    return None


def _locate_route_button(screen):
    """L1 desc → L1 text → L2 OCR"""
    return find.xml(desc="路线").or_xml(desc="查看路线").or_xml(text="路线").or_text(r"路线|查看路线|去这里").resolve(screen)


def _locate_bike_tab(screen):
    """L1 desc → L1 text → L2 OCR"""
    return find.xml(desc=r"骑行").or_xml(text="骑行").or_text(r"骑行").resolve(screen)


def _locate_start_navi_button(screen):
    """L1 desc='电动车导航'(骑行Tab专属) → desc='开始导航' → L2 OCR"""
    return (find.xml(desc="电动车导航").or_xml(desc="开始导航").or_xml(desc="导航")
            .or_xml(text="电动车导航").or_xml(text="开始导航")
            .or_text(r"电动车导航|开始导航|导航").resolve(screen))


def _handle_bike_mode_dialog(ctx):
    """检测并关闭骑行模式选择弹窗（自行车/电动车/骑手），默认电动车已选中."""
    DIALOG_ANCHOR = re.compile(r"骑行管理|确认选择骑行方式")
    screen = ctx.capture()
    if screen.find_text(DIALOG_ANCHOR) is None:
        return
    confirm = find.xml(desc="确认选择骑行方式").or_text(r"确认").resolve(screen)
    if confirm is not None:
        ctx.tap(confirm, name="tap_confirm_bike_mode",
                description="[locator=L1] 关闭骑行模式弹窗")
        ctx.wait_until_stable(**WS["ui_response"])


def _wait_for_bike_route(ctx, pattern, max_wait_seconds=10.0):
    """循环等待路线方案文字，期间检测并关闭骑行弹窗."""
    import time as _time
    deadline = _time.monotonic() + max_wait_seconds
    while _time.monotonic() < deadline:
        screen = ctx.capture(stable=False)
        if screen.find_text(pattern) is not None:
            return True
        _handle_bike_mode_dialog(ctx)
        _time.sleep(0.5)
    return wait.wait_until_text_appears(ctx, pattern, max_wait_seconds=2)


# ===== 探针函数（run() 编排单元，也可 --call 单独调用） =====

def _step1_go_home(ctx):
    """探针: 冷启动进入地图首页."""
    _ensure_case_meta(ctx)
    # VIGIL-LINT-014: 进首页必须冷启动，禁止 schema 跳首页（含 schema_jump.home）
    ctx.terminate_and_launch_app(
        description="[locator=L1 structural_locator] 强制重启进入首页"
    )
    ok = wait.wait_until_text_appears(ctx, HOME_PAGE_ANCHOR, max_wait_seconds=10)
    ctx.expect(ok, "Then 1 失败: 未进入地图首页")


def _step2_tap_search_box(ctx):
    """探针: 首页点击搜索框，进入SUG页."""
    _ensure_case_meta(ctx)
    screen = ctx.capture()
    search_box = _locate_search_box(screen)
    ctx.expect(search_box is not None, "Then 2 失败: 首页未找到搜索框")
    ctx.tap(search_box, name="tap_search_box",
            description="[locator=L1+L2] 首页点击搜索框")
    ctx.wait_until_stable(**WS["input_focus"])
    ok = wait.wait_until_text_appears(ctx, SUG_PAGE_ANCHOR, max_wait_seconds=5)
    ctx.expect(ok, "Then 2 失败: 未进入SUG页")


def _step3_input_keyword(ctx):
    """探针: SUG页输入搜索关键词."""
    _ensure_case_meta(ctx)
    ctx.input_text(SEARCH_KEYWORD, name="input_search_keyword",
                   description="[locator=L2] YosemiteIME 输入中文")
    ctx.wait_until_stable(**WS["text_input"])
    ok = wait.wait_until_text_appears(ctx, SUG_RESULT_ANCHOR, max_wait_seconds=8)
    ctx.expect(ok, "Then 3 失败: SUG未返回相关结果")


def _step4_tap_sug_poi(ctx):
    """探针: SUG结果中点击目标POI，断言进入POI中页卡."""
    _ensure_case_meta(ctx)
    screen = ctx.capture()
    poi = _locate_sug_poi(screen)
    ctx.expect(poi is not None, "Then 4 失败: SUG中未找到目标POI")
    ctx.tap(poi, name="tap_sug_poi",
            description="[locator=L1+L2] 点击SUG中的目标POI")
    ctx.wait_until_stable(**WS["page_transition"])
    ok = wait.wait_until_text_appears(ctx, POI_DETAIL_ANCHOR, max_wait_seconds=8)
    ctx.expect(ok, "Then 4 失败: 未进入POI中页卡")


def _step5_click_route_btn(ctx):
    """探针: POI中页卡点击路线按钮，断言进入多方案页."""
    _ensure_case_meta(ctx)
    screen = ctx.capture()
    btn = _locate_route_button(screen)
    ctx.expect(btn is not None, "Then 5 失败: 未找到路线按钮")
    ctx.tap(btn, name="tap_route_btn",
            description="[locator=L1] POI中页卡点击路线按钮")
    ctx.wait_until_stable(**WS["page_transition"])
    ok = wait.wait_until_text_appears(ctx, MULTI_ROUTE_ANCHOR, max_wait_seconds=8)
    ctx.expect(ok, "Then 5 失败: 未进入多方案页")


def _step6_click_bike_tab(ctx):
    """探针: 多方案页点击骑行Tab → 处理弹窗 → 断言方案展示."""
    _ensure_case_meta(ctx)
    screen = ctx.capture()
    tab = _locate_bike_tab(screen)
    ctx.expect(tab is not None, "Then 6 失败: 未找到骑行Tab")
    ctx.tap(tab, name="tap_bike_tab",
            description="[locator=L1] 点击骑行Tab")
    ctx.wait_until_stable(**WS["ui_response"])
    _handle_bike_mode_dialog(ctx)
    ok = _wait_for_bike_route(ctx, BIKE_ROUTE_ANCHOR, max_wait_seconds=10)
    ctx.expect(ok, "Then 6 失败: 骑行方案未展示")


def _step7_start_bike_navi(ctx):
    """探针: 点击开始导航，断言进入骑行导航中."""
    _ensure_case_meta(ctx)
    screen = ctx.capture()
    btn = _locate_start_navi_button(screen)
    ctx.expect(btn is not None, "Then 7 失败: 未找到开始导航按钮")
    ctx.tap(btn, name="tap_start_bike_navi",
            description="[locator=L1] 点击'电动车导航'")
    ctx.wait_until_stable(**{"min_frames": 3, "diff_threshold": 200,
                              "max_wait_seconds": 20.0, "interval_seconds": 0.5})
    navi_screen = ctx.capture()
    navi_ok = (find.xml(rid="navi_panel_containing").resolve(navi_screen) is not None
               or navi_screen.find_text(BIKE_NAVIGATION_ANCHOR) is not None)
    ctx.expect(navi_ok, "Then 7 失败: 未进入骑行导航状态")


def _step8_exit_navi(ctx):
    """探针: 退出导航 → 验证小结页. 自愈式：先检测当前页面状态."""
    _ensure_case_meta(ctx)
    screen = ctx.capture()
    if screen.find_text(SUMMARY_ANCHOR) is not None:
        return  # 已在小结页
    if wait.wait_until_text_appears(ctx, SUMMARY_ANCHOR, max_wait_seconds=60, in_ocr=True):
        return  # 自然到达
    # 手动退出
    ctx.press_back()
    ctx.wait_until_stable(**WS["ui_response"])
    exit_screen = ctx.capture()
    exit_confirm = (find.xml(desc=EXIT_CONFIRM_PATTERN).or_xml(text=EXIT_CONFIRM_PATTERN)
                    .or_text(EXIT_CONFIRM_PATTERN).resolve(exit_screen))
    if exit_confirm is not None:
        ctx.tap(exit_confirm, name="tap_exit_confirm",
                description="[locator=L1+L2] 点击退出确认")
        ctx.wait_until_stable(**WS["page_transition"])
    ok = wait.wait_until_text_appears(ctx, SUMMARY_ANCHOR, max_wait_seconds=10, in_ocr=True)
    ctx.expect(ok, "Then 8 失败: 退出后未展示小结页")


# ===== 前置守卫 =====

def _ensure_case_meta(ctx):
    if "locator_strategy_summary" not in ctx.evidence.case_meta:
        ctx.env.ensure_locked()
        ctx.evidence.case_meta["locator_strategy_summary"] = LOCATOR_STRATEGY_SUMMARY


# ===== @operation =====
# @operation id=case11_search_bike_navi
# @operation from=HomePage to=NavigationEndSmallCard
# @operation intent=首页搜索→骑行导航→小结页
# @operation probes=_step1_go_home,_step2_tap_search_box,_step3_input_keyword,_step4_tap_sug_poi,_step5_click_route_btn,_step6_click_bike_tab,_step7_start_bike_navi,_step8_exit_navi
```

## 7. CASE_META 完整字段（规范 §3）

> 由 `generate_case.py` 生成骨架，**所有字段在提交前必须填完整**，`lint_case_meta.py` 会校验必填项。

```python
CASE_META = {
    # ===== 标识 =====
    "id": "case_bus_realtime_eta",         # 必填；与目录名完全一致；规范 §2.1 命名
    "title": "实时公交 ETA 验证",            # 必填
    "需求平台_id": "<ID>",                  # 无关联填 None，不要省略字段
    "需求平台_seq": 1,                          # 同一 需求平台 case 拆分序号；无则 None
    "created_at": "2026-06-22 14:30:00",    # 必填；用例创建时间，格式 YYYY-MM-DD HH:mm:ss

    # ===== 归属 =====
    "domain": "bus",                        # 必填；bus/search/driving/walking/cycling/taxi/profile/explore/trip
    "feature": "realtime_bus_eta",          # 必填；特性短语（snake_case）
    "author": "tianyuzwang",                # 必填；用例编写者（实际编写 case 的人）
    "contributors": [],                     # 协作者列表（可空）

    # ===== 业务上下文 =====
    "pages": ["MainMapPage", "RealtimeBusHomePage", "BusLineDetailPage"],
    "preconditions": ["手机定位为北京"],
    "app_package": "com.tencent.map",

    # ===== 分级 =====
    "tier": "smoke",                        # 必填；smoke / baseline / regression / exploratory
    "priority": "P1",                       # 必填；P0 / P1 / P2
    "tags": ["transit"],                    # 自由标签

    # ===== 兼容性 =====
    "app_compat": {
        "verified_versions": ["11.3.0"],    # 必填；至少有一个（Phase 3 跑通后填写）
        "broken_versions": [],
        "min_version": "11.2.0",
    },

    # ===== 稳定性预算 =====
    "stability_budget": {"validation_runs": 10, "required_pass_rate": 0.95},
    "time_budget": {"max_case_seconds": 180, "max_step_seconds": 70},
    "env": {"city": "北京", "language": "zh-CN", "theme": "light", "font_scale": 1.0},

    # ===== 生命周期 =====
    "lifecycle": "active",                  # draft → active（首次 PASS 后改）→ stable（run_case 自动推断）

    # ===== 原始场景（Phase 1 锁定，全程不可修改）=====
    "original_scenario": {
        "given":  ["手机定位为北京", "已打开被测应用"],
        "when":   ["从首页进入公交实时到站页", "查看线路 ETA"],
        "then":   ["验证 ETA 数值展示", "验证倒计时格式正确"],
    },
}
```

**字段必填说明**（与 `lint_case_meta.py` 校验规则对应）：

| 字段 | 必填 | 说明 |
|------|------|------|
| `id` | ✅ | 与目录名完全一致 |
| `title` | ✅ | 中文标题 |
| `created_at` | ✅ | `YYYY-MM-DD HH:mm:ss` 格式 |
| `domain` | ✅ | 必须等于所在模块目录名 |
| `author` | ✅ | 用例编写者（实际编写 case 的人） |
| `tier` | ✅ | 决定调度频率 |
| `priority` | ✅ | 失败时的处理优先级 |
| `app_compat` | ✅ | 至少一个 `verified_versions`（Phase 3 跑通后填写） |
| `lifecycle` | ✅ | 默认 `draft`，首次 PASS 改 `active` |
| `需求平台_id` | ⚪ | 无则填 `None`，不要省略字段 |
| `original_scenario` | ✅ | Phase 1 第一步锁定，QA Judge 依赖此字段做意图守卫 |

## 8. 标准 import 集合

```python
import re
import logging
from typing import Optional

from outputs.vigil_core import find
from outputs.vigil_core.runtime.context import ExpectFailed
from outputs.vigil_core.runtime.wait_specs import WAIT_SPECS as WS, XML_WAIT_SPECS as WS_XML
from outputs.vigil_core.types import Element
from outputs.vigil_toolbox import layout, click_target as ct, wait, assertions, schema_jump
```

> `WS` 用于 `ctx.wait_until_stable(**WS[...])` / `ctx.wait_until_xml_stable(**WS_XML[...])`；
> 只用传统写法时可省 `WS_XML`；两者都用时一并导入。

## 8.5 XML_WAIT_SPECS 规格选择表

> 配合 `ctx.wait_until_xml_stable(locator, **WS_XML[...])` 使用。

| 规格键 | 典型场景 | require_stable_first | max_wait_seconds |
|---|---|---|---|
| `xml_element_appears` | 等单个元素出现（按钮/搜索框/sug结果） | `False`（元素出现即返回） | 8s |
| `xml_input_focused` | 等输入框 `focused=True`（键盘已弹出） | `False` | 3s |
| `xml_list_appears` | 等列表/结果页出现（需网络返回） | `False` | 10s |
| `xml_after_stable` | 先等图像稳定再定位（精准截图场景） | `True` | 8s |
| `xml_template_appears` | 等 L3 模板命中（CV 较重，先稳定再跑） | `True` | 6s |

**使用示例**：

```python
# 等搜索框出现（单元素出现）
_, search_box = ctx.wait_until_xml_stable(
    find.xml(desc="搜索输入框").or_text(r"搜索地点|搜索"),
    **WS_XML["xml_element_appears"],
)

# 等输入框聚焦（键盘弹出后输入）
ctx.wait_until_xml_stable(focused=True, **WS_XML["xml_input_focused"])

# 等结果列表出现（合并 wait_until_stable + wait_until_text_appears + capture）
ranking_screen, _ = ctx.wait_until_xml_stable(
    find.xml(text=r"人气榜|第\d+名").or_text(r"人气榜|美食榜"),
    **WS_XML["xml_list_appears"],
)

# 等图像稳定后再做 OCR 定位（Kuikly 无 XML 场景）
detail_screen, _ = ctx.wait_until_xml_stable(**WS_XML["xml_after_stable"])
```

## 9. 定位策略（Locator 链）

**至少给 2 种证据**，证据顺序即 resolve 顺序：

```python
# 文字目标: L1 XML → L2 OCR
find.xml(desc="搜索输入框").or_xml(text="搜索地点").or_text(r"^搜索")

# 图标目标: L1 XML → L3 模板
find.xml(desc="路线按钮").or_template("route_icon")

# 画布元素: L3 模板 → L5 坐标兜底
find.template("navi_exit_btn")  # L5 需 # lint:allow-raw-xy

# 视觉语义断言(颜色/样式/渲染/纯图形/多图对比): L3 vlm_visual —— 唯一可行手段 (SKILL.md §4.4.C)
from outputs.vigil_toolbox import vlm
vlm.verify(ctx, screen, "图中导航路线是否存在已行驶路段显示为灰色的轨迹?",
           label="行驶过路线灰色")
```

**L4 custom_script helper 必须写 locator_result**：

```python
return Element(
    bbox=node.bbox, kind="xml", text=label,
    evidences=["xml.content_desc:first_line_entry"],
    extra={"locator_result": {
        "success": True,
        "success_strategy": "L1 structural_locator + L4 custom_script",
        "success_source": "case_helper:_pick_first_line_card",
        "success_query": {"pattern": r"\d+\s*路", "exclude": "广告|收藏"},
    }},
)
```

## 10. 点击目标：不要直接点 OCR bbox 中心

```python
elem.click_target(prefer="card_safe_area")    # 卡片安全区
elem.click_target(prefer="left_center")       # 左侧中心
elem.click_target(offset_dp=(24, 0))          # 偏移
elem.click_target(expand_to_parent_card=True) # 扩展到父卡片
```

## 10.5 特殊点击操作

### 10.5.1 双击（ctx.double_tap）

> 适用场景：地图缩放、列表展开/折叠、双击进入详情等需要连续两次点击的交互。  
> **框架已原生支持**，参数与 `ctx.tap()` 完全兼容，额外提供 `interval_ms`（两次点击间隔，默认 100ms）。

```python
# 写法 A：L1 XML 定位 + 双击
_, zoom_btn = ctx.wait_until_xml_stable(
    find.xml(desc="放大按钮").or_xml(desc="zoom in"),
    **WS_XML["xml_element_appears"],
)
ctx.expect(zoom_btn is not None, "Then N 失败: 未找到放大按钮")
ctx.double_tap(zoom_btn, name="double_tap_zoom_in",
               description="[locator=L1 structural_locator] desc='放大按钮' 双击放大地图")
ctx.wait_until_stable(**WS["ui_response"])

# 写法 B：L2 OCR 定位 + 双击（150ms 间隔）
screen = ctx.capture()
elem = find.text(r"双击查看详情").resolve(screen)
ctx.expect(elem is not None, "Then N 失败: 未找到双击区域")
ctx.double_tap(elem, interval_ms=150, name="double_tap_detail",
               description="[locator=L2 text_ocr_helper] 双击查看详情")
ctx.wait_until_stable(**WS["page_transition"])

# 写法 C：L3 模板定位 + 双击（无文字图标）
from outputs.vigil_toolbox import icon_locator
elem = icon_locator.match_template(ctx, "map_zoom_in_icon")
ctx.expect(elem is not None, "Then N 失败: 未找到缩放图标")
ctx.double_tap(elem, name="double_tap_map_icon",
               description="[locator=L3 template_visual] template=map_zoom_in_icon 双击")
```

**LOCATOR_STRATEGY_SUMMARY 记录格式**：

```python
{"step": "double_tap_zoom", "locator": "L1", "strategy": "structural_locator",
 "summary": "双击地图放大按钮，desc='放大按钮'，interval_ms=100"},
```

**注意事项**：
- `interval_ms` 调节建议：100ms（默认）对大多数场景够用；地图缩放可适当加大到 150ms；< 50ms 可能被系统识别为单击
- 双击后必须有等待稳定（`wait_until_stable`）和断言（`ctx.expect*`）
- 不支持双指缩放等多点触控，此类需求见 SKILL.md §4.8

### 10.5.2 长按（ctx.long_press）

```python
# 已支持，长按 800ms（默认）弹出上下文菜单
ctx.long_press(elem, duration_ms=800, name="long_press_poi",
               description="[locator=L1 structural_locator] 长按 POI 弹出菜单")
```

### 10.5.3 双指缩放（仅 AdbDriver）

框架提供两种 pinch 实现，选择参考：

| | 方式一（推荐）| 方式二 |
|--|------------|-------|
| **API** | `ctx.pinch_out_u2` / `ctx.pinch_in_u2` | `ctx.pinch_out` / `ctx.pinch_in` |
| **定位** | None（全屏）或 `find.xml(rid=...)` | L1/L2/L3 任意定位，取 bbox 中心 |
| **幅度** | `percent`（百分比，0~100） | `spread`（像素距离，精细控制） |
| **首选场景** | 全屏缩放；已知 rid 的元素缩放 | 任意定位区域；需精确 spread 控制 |

**方式一（pinch_out_u2 / pinch_in_u2）**：

```python
# 全屏放大（target=None，d().pinch_out(percent, steps)）
ctx.pinch_out_u2(name="pinch_out_screen",
                 description="[locator=L1 u2_screen] 全屏双指放大")
ctx.wait_until_stable(**WS["ui_response"])

# L1 rid 元素放大（d(resourceId=rid).pinch_out(percent, steps)）
ctx.pinch_out_u2(find.xml(rid="map_view"), percent=80, steps=30,
                 name="pinch_out_map_u2",
                 description="[locator=L1 u2_element] rid=map_view percent=80 双指放大")
ctx.wait_until_stable(**WS["ui_response"])

# 全屏缩小
ctx.pinch_in_u2(name="pinch_in_screen",
                description="[locator=L1 u2_screen] 全屏双指缩小")
```

**方式二（pinch_out / pinch_in，touch 接口）**：

```python
# L1 rid 定位 + 双指放大，spread 自动取 bbox 宽度 35%
screen, map_view = ctx.wait_until_xml_stable(
    find.xml(rid="map_view").or_xml(desc="地图"),
    **WS_XML["xml_element_appears"],
)
ctx.expect(map_view is not None, "Then N 失败: 未找到地图画布")
ctx.pinch_out(map_view, steps=25, name="pinch_out_map",
              description="[locator=L1 structural_locator] rid=map_view 双指放大")
ctx.wait_until_stable(**WS["ui_response"])

# 手动指定 spread（像素精细控制）
ctx.pinch_out(map_view, spread=200, steps=20, name="pinch_out_large",
              description="[locator=L1 structural_locator] rid=map_view spread=200 大幅放大")

# 双指缩小
ctx.pinch_in(map_view, name="pinch_in_map",
             description="[locator=L1 structural_locator] rid=map_view 双指缩小")
ctx.wait_until_stable(**WS["ui_response"])

# 全屏中心兜底（无法定位到具体元素时）
screen = ctx.capture()
cx, cy = screen.width // 2, screen.height // 2
ctx.pinch_out((cx, cy), spread=250, name="pinch_out_center",  # lint:allow-raw-xy
              description="[locator=L5 raw_xy] 全屏中心双指放大")
```

**LOCATOR_STRATEGY_SUMMARY 格式**：

```python
# 方式一
{"step": "pinch_out_map_u2", "locator": "L1", "strategy": "u2_element",
 "summary": "d(resourceId='map_view').pinch_out(percent=80, steps=30)"},
# 方式二
{"step": "pinch_out_map", "locator": "L1", "strategy": "structural_locator",
 "summary": "rid=map_view，spread=auto(35%bbox)，steps=25"},
```

```python
ctx.tap((540, 1200))            # ❌ 裸坐标          (VIGIL-LINT-001)
time.sleep(2)                   # ❌ 裸 sleep        (VIGIL-LINT-002)
find.template("text_meishi")    # ❌ 文字模板        (VIGIL-LINT-003)
op_elements[0].index            # ❌ OmniParser idx  (VIGIL-LINT-004)
ctx.swipe((500, 1200), (0, -600))  # ❌ swipe 起点绝对坐标 (VIGIL-LINT-023)
```

### 11.x `ctx.swipe` 起点禁止写死绝对坐标（VIGIL-LINT-023）

最常见的踩坑路径：定位器 `resolve` 返回 `None` → 图省事把起点"退化"成
`(500, 1200)` → 当前设备跑过了 → **换一台分辨率不同的机器立刻滑空**。

```python
# ❌ 绑定设备分辨率（1080x2340 / 1200x2670 / 1440x3200 各不相同）
ctx.swipe((500, 1200), (0, -600), description="...")

# ✅ 首选：元素定位起点
card = find.xml(desc=r"工具箱").or_text(r"工具箱|停车点").resolve(screen)
ctx.swipe(card, (0, -600),
          description="[locator=L1+L2 xml_desc] 上拉方案卡")

# ✅ 定位不稳时：用归一化区域收窄，而不是退化成坐标
handle = (
    find.xml(desc=r"工具箱|停车点|每周主题")
    .or_text(r"工具箱|停车点|每周主题")
    .in_region_normalized_1000(0, 550, 1000, 1000)
).resolve(screen)

# ✅ 确实无可定位元素（纯地图画布拖动）：按屏幕尺寸比例换算 + 行级 pragma
x, y = int(screen.width * 0.5), int(screen.height * 0.55)
ctx.swipe((x, y), (0, -int(screen.height * 0.25)),  # lint:allow-raw-xy
          description="[locator=L5 ratio_fallback] 地图画布上滑")
```

要点：
- 第二个参数 `to` 在默认 `offset=True` 时是**相对偏移** `(dx, dy)`，写字面量
  （如 `(0, -600)`）是推荐做法，本规则不检查它；`offset=False` 时它才是绝对
  坐标，同样禁止字面量。
- 由 `screen.width` / `screen.height` 乘比例算出的表达式不会命中该规则。
- 豁免用**行级** `# lint:allow-raw-xy`（写在该行或上一行）。注意
  `VIGIL-LINT-001` 的 pragma 是**文件级**的（文件里任何一处出现就整文件失效），
  `VIGIL-LINT-023` 刻意不复用它，避免检测被大范围绕过。

## 12. 失败修复流程

1. 看 `manifest.json` 的 `error` + `locator_strategy` + `concrete_locator_strategy`
2. 看 `locator_result.attempts` 判断哪层 miss / hit
3. 看 `before.annotated.png / after.png` 判断"没找到 / 点错 / 页面没换"
4. 查该页面 cookbook（`references/cookbook-query-guide.md`）
5. 修复优先级：case.py 私有逻辑 > 资产模板 > toolbox > 页面 spec
6. 修完后 `run_case.py --runs 10`，达标才算修好
