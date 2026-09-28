"""定位链单测：L1 命中、逐级降级、全 miss 留痕、区域限定、不可变语义。"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from screen_fixtures import AGREE_RID, HOME_SIZE, LOGIN_RID  # noqa: E402

from vigil.locator import (
    EvolveCache,
    Locator,
    StrategyTracker,
    activate,
    chain_key_of,
    deactivate,
)
from vigil.perception import BBox, Element, Screen


@pytest.fixture(autouse=True)
def _reset_global_tracker() -> object:
    """每个用例都从干净的全局追踪器开始，避免用例间互相污染。"""
    deactivate()
    yield None
    deactivate()


# ---------------------------------------------------------------------- L1 命中


def test_or_xml_hits_l1_at_first_position(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()

    result = Locator().or_xml(rid=LOGIN_RID).resolve(screen)

    assert result.hit is True
    assert result.level == "L1"
    assert result.matched_index == 0
    assert result.element is not None
    assert result.element.bbox == BBox(80, 1500, 1000, 1620)
    assert result.tried == [f"L1:xml:rid={LOGIN_RID}"]


def test_xml_conditions_are_conjunctive(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()

    both_ok = Locator().or_xml(rid=LOGIN_RID, text="登录").resolve(screen)
    text_mismatch = Locator().or_xml(rid=LOGIN_RID, text="注册").resolve(screen)

    assert both_ok.hit is True
    assert text_mismatch.hit is False


def test_xml_contains_match_by_default_and_exact_when_asked(
    make_screen: Callable[..., Screen],
) -> None:
    screen = make_screen()

    contains = Locator().or_xml(text="登录").resolve(screen)
    exact = Locator().or_xml(text="登录", exact=True).resolve(screen)
    exact_miss = Locator().or_xml(text="登", exact=True).resolve(screen)

    assert contains.hit is True
    assert exact.hit is True
    assert exact_miss.hit is False


def test_xml_picks_largest_candidate_by_area(make_screen: Callable[..., Screen]) -> None:
    """多个候选时取面积最大的（大容器优先，符合"点在容器里"的直觉）。"""
    screen = make_screen()

    result = Locator().or_xml(cls="android.widget").resolve(screen)

    assert result.element is not None
    assert result.element.bbox == BBox(0, 0, 1080, 2340)


# ---------------------------------------------------------------------- 降级与 miss


def test_chain_degrades_to_ocr_when_xml_misses(make_screen: Callable[..., Screen]) -> None:
    """L1 到 L2 的降级是作者显式用 or_* 串出来的，框架不隐式兜底。"""
    screen = make_screen()

    locator = Locator().or_xml(rid="com.vendor.app:id/not_here").or_text("登录")
    result = locator.resolve(screen)

    assert result.hit is True
    assert result.level == "L2"
    assert result.matched_index == 1
    assert result.element is not None
    assert result.element.source == "L2:ocr:登录"
    assert len(result.tried) == 2  # 只记尝试过的源


def test_tried_stops_at_the_hit(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()

    result = (
        Locator()
        .or_xml(rid=LOGIN_RID)
        .or_text("登录")
        .or_point(10, 10)
        .resolve(screen)
    )

    assert len(result.tried) == 1
    assert result.matched_index == 0


def test_all_miss_returns_none_with_full_chain(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()
    tracker = activate()

    result = (
        Locator()
        .or_xml(rid="com.vendor.app:id/nope")
        .or_text("不存在的文案")
        .resolve(screen)
    )

    assert result.hit is False
    assert result.element is None
    assert result.matched_index is None
    assert result.level is None
    assert len(result.tried) == 2
    assert len(tracker.misses) == 1
    assert tracker.misses[0].tried == result.tried
    assert "全 miss" in result.describe()


def test_single_source_chain_missing_returns_none(make_screen: Callable[..., Screen]) -> None:
    assert Locator().or_xml(rid="nope").find(make_screen()) is None


def test_empty_chain_misses_gracefully(make_screen: Callable[..., Screen]) -> None:
    result = Locator().resolve(make_screen())

    assert result.hit is False
    assert result.tried == []
    assert bool(Locator()) is False


# ---------------------------------------------------------------------- 区域限定


def test_region_1000_excludes_candidates_outside(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()

    inside = (
        Locator().or_xml(rid=LOGIN_RID).in_region_normalized_1000(0, 600, 1000, 720).resolve(screen)
    )
    outside = (
        Locator().or_xml(rid=LOGIN_RID).in_region_normalized_1000(0, 0, 1000, 300).resolve(screen)
    )

    assert inside.hit is True
    assert outside.hit is False


def test_region_1000_is_converted_using_current_screen_size() -> None:
    """归一化区域要按当前屏幕换算，换分辨率不失效。"""
    small = BBox.from_1000(100, 200, 300, 400, 1080, 2340)
    large = BBox.from_1000(100, 200, 300, 400, 2160, 4680)

    assert small == BBox(108, 468, 324, 936)
    assert large == BBox(216, 936, 648, 1872)
    assert small.to_1000(1080, 2340) == (100, 200, 300, 400)
    assert large.to_1000(2160, 4680) == (100, 200, 300, 400)
    assert small.px_tuple == (108, 468, 324, 936)


def test_region_filter_keeps_any_overlap(make_screen: Callable[..., Screen]) -> None:
    """区域过滤语义是「有任意交叠即保留」（宽松，与参考原型一致）。"""
    screen = make_screen()
    # 只覆盖登录按钮一小角（按钮 px 1642→1692 附近的右上一角）
    partial = Locator().or_xml(rid=LOGIN_RID).in_region_normalized_1000(0, 0, 100, 700)

    assert LOGIN_RID in screen.nodes[1].rid
    assert partial.resolve(screen).hit is True


def test_region_none_keeps_everything(make_screen: Callable[..., Screen]) -> None:
    assert Locator().or_xml(rid=LOGIN_RID).resolve(make_screen()).hit is True


# ---------------------------------------------------------------------- 可见性


def test_require_visible_accepts_visible_node(make_screen: Callable[..., Screen]) -> None:
    assert Locator().or_xml(rid=LOGIN_RID).require_visible().resolve(make_screen()).hit is True


def test_require_visible_rejects_offscreen_node() -> None:
    from screen_fixtures import make_test_screen as build

    xml = '<hierarchy><node bounds="[0,0][2000,4000]" text="超出屏幕" /></hierarchy>'
    screen = build(xml=xml, size=HOME_SIZE)

    without_visibility = Locator().or_xml(text="超出屏幕").resolve(screen)
    with_visibility = Locator().or_xml(text="超出屏幕").require_visible().resolve(screen)

    assert without_visibility.hit is True
    assert with_visibility.hit is False


# ---------------------------------------------------------------------- L4 / L5


def test_of_element_pins_l4_without_touching_screen(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()
    pinned = Element(bbox=BBox(5, 5, 15, 15), text="已物化")

    result = Locator.of(pinned).resolve(screen)

    assert result.level == "L4"
    assert result.element is not None
    assert result.element.source == "L4:pinned"
    assert result.tried == ["L4:pinned"]


def test_at_point_is_l5_and_region_can_reject_it(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()

    direct = Locator.at(540, 1560).resolve(screen)
    outside = Locator.at(540, 1560).in_region_normalized_1000(0, 0, 1000, 300).resolve(screen)

    assert direct.level == "L5"
    assert direct.element is not None
    assert direct.element.bbox == BBox(540, 1560, 541, 1561)
    assert outside.hit is False


def test_or_point_appends_to_chain(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()

    locator = Locator().or_xml(rid="nope").or_point(10, 20)
    result = locator.resolve(screen)

    assert result.level == "L5"
    assert result.matched_index == 1
    assert locator.levels() == ["L1", "L5"]


# ---------------------------------------------------------------------- 不可变与说明


def test_or_star_returns_new_object_and_keeps_original(make_screen: Callable[..., Screen]) -> None:
    base = Locator()
    extended = base.or_xml(rid=LOGIN_RID)

    assert base is not extended
    assert len(base) == 0
    assert len(extended) == 1
    assert base.sources == ()


def test_explain_describes_every_source() -> None:
    lines = (
        Locator()
        .or_xml(rid="a:id/b")
        .or_text("登录")
        .or_template("search_icon", 0.7)
        .in_region_normalized_1000(0, 0, 500, 500)
        .require_visible()
        .explain()
    )

    joined = "\n".join(lines)
    assert "[L1] UI 树属性匹配" in joined
    assert "[L2] OCR 文本正则" in joined
    assert "[L3] 模板匹配" in joined
    assert "区域限定" in joined
    assert "只接受可见候选" in joined


def test_aliases_and_chain_key_are_stable() -> None:
    first = Locator().or_xml(rid=LOGIN_RID).or_text("登录")
    second = Locator().or_text("登录").or_xml(rid=LOGIN_RID)

    assert first.aliases == [
        f"L1:xml:rid={LOGIN_RID}",
        "L2:ocr:登录",
    ]
    # chain_key 与书写顺序无关，便于命中率缓存复用
    assert first.chain_key() == second.chain_key() == chain_key_of(second.aliases)


# ---------------------------------------------------------------------- 追踪器


def test_activate_records_hit_position_and_level(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()
    tracker = activate()

    Locator().or_xml(rid="nope").or_text("登录").resolve(screen)

    assert len(tracker.hits) == 1
    record = tracker.hits[0]
    assert record.level == "L2"
    assert record.position == 1
    assert record.bbox == BBox(360, 1530, 720, 1590)
    assert tracker.level_distribution() == {"L2": 1}
    assert tracker.to_dict()["source_distribution"] == {"L2:ocr:登录": 1}
    # L2（文本正则）不算弱证据；只有走到视觉/坐标才算用了兜底
    assert tracker.used_fallback() is False


def test_used_fallback_is_true_for_visual_or_coordinate_hits(
    make_screen: Callable[..., Screen],
) -> None:
    screen = make_screen()
    tracker = activate()

    Locator().or_ocr("不存在的文案").or_point(10, 20).resolve(screen)

    assert tracker.used_fallback() is True
    assert tracker.level_distribution() == {"L5": 1}


def test_explicit_tracker_overrides_global(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()
    global_tracker = activate()
    local_tracker = StrategyTracker()

    Locator().or_xml(rid=LOGIN_RID).with_tracker(local_tracker).resolve(screen)

    assert len(local_tracker.hits) == 1
    assert global_tracker.hits == []


def test_tracker_reset_clears_records(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()
    tracker = activate()
    Locator().or_xml(rid=LOGIN_RID).resolve(screen)

    tracker.reset()

    assert tracker.hits == [] and tracker.misses == []
    assert tracker.to_dict()["hit_count"] == 0


# ---------------------------------------------------------------------- 结果序列化


def test_result_to_dict_includes_normalized_box(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()

    payload = Locator().or_xml(rid=LOGIN_RID).resolve(screen).to_dict(*screen.size)

    assert payload["hit"] is True
    element = payload["element"]
    assert element["bbox_px"] == [80, 1500, 1000, 1620]
    assert element["bbox_1000"] == [74, 641, 926, 692]
    assert element["center_px"] == [540, 1560]


def test_result_to_dict_on_miss(make_screen: Callable[..., Screen]) -> None:
    payload = Locator().or_xml(rid="nope").in_region_normalized_1000(0, 0, 10, 10).resolve(
        make_screen()
    ).to_dict()

    assert payload["hit"] is False
    assert payload["element"] is None
    assert payload["region_1000"] == [0, 0, 10, 10]
    assert payload["tried"] == ["L1:xml:rid=nope"]


def test_agree_node_is_disabled_but_locatable(make_screen: Callable[..., Screen]) -> None:
    """禁用元素仍可定位（它常常正是断言对象），是否可点由用例自己判断。"""
    result = Locator().or_xml(rid=AGREE_RID).resolve(make_screen())

    assert result.hit is True
    assert result.element is not None
    assert result.element.enabled is False


def test_evolve_not_used_when_not_injected(make_screen: Callable[..., Screen]) -> None:
    result = Locator().or_xml(rid="nope").or_text("登录").resolve(make_screen())

    assert result.evolved is False


def test_evolve_injected_but_samples_insufficient_keeps_order(
    make_screen: Callable[..., Screen], tmp_path
) -> None:
    cache = EvolveCache(path=tmp_path / "hits.json")
    screen = make_screen()

    result = Locator().or_xml(rid="nope").or_text("登录").with_evolve(cache).resolve(screen)

    assert result.matched_index == 1
    assert result.evolved is False
    assert cache.path is not None and not cache.path.exists()  # 未 save 不该落盘
