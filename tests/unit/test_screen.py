"""``Screen`` 单测：惰性解析、指纹、后端降级留痕、一体化分析。"""

from __future__ import annotations

from collections.abc import Callable

from screen_fixtures import (  # noqa: E402 - 依赖 pytest 把本目录加入 sys.path
    FOOTER_OCR,
    LOGIN_OCR,
    REGISTER_OCR,
    CountingIconDetector,
    CountingOcrBackend,
    FakeTemplateMatcher,
    make_test_screen,
    ocr_line,
)

from vigil.device.png import make_png
from vigil.perception import BBox, Screen, select_backends
from vigil.perception.analyze import analyze
from vigil.perception.backends import Backends
from vigil.perception.types import IconHit, TemplateHit


def test_size_is_parsed_from_png(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen(size=(720, 1280))

    assert screen.size == (720, 1280)
    assert screen.width == 720 and screen.height == 1280


def test_backends_are_lazy(make_screen: Callable[..., Screen], ocr_backend: CountingOcrBackend) -> None:
    """构造 Screen 时不该调后端；只有真正访问时才解析一次并缓存。"""
    screen = make_screen()

    assert ocr_backend.calls == 0
    assert len(screen.ocr_lines) == 3
    assert ocr_backend.calls == 1
    _ = screen.ocr_lines
    _ = screen.ocr_lines
    assert ocr_backend.calls == 1


def test_nodes_are_lazy_but_cached(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()

    assert len(screen.nodes) == 4
    assert screen.xml_result is screen.xml_result  # 同一个解析结果对象


def test_ocr_lines_are_sorted_in_reading_order(
    make_screen: Callable[..., Screen],
) -> None:
    """后端乱序返回时，Screen 必须按阅读顺序重排（上→下、同行 左→右）。"""
    shuffled = CountingOcrBackend([FOOTER_OCR, REGISTER_OCR, LOGIN_OCR])
    screen = make_screen(
        backends=select_backends(ocr=shuffled, prefer_real=False),
    )

    assert [line.text for line in screen.ocr_lines] == ["登录", "注册新账号", "遇到问题？"]


def test_same_row_lines_sorted_by_x() -> None:
    left = LOGIN_OCR
    right = ocr_line("右侧", BBox(800, 1535, 1000, 1595))
    backend = CountingOcrBackend([right, left])

    screen = make_test_screen(
        xml=None, backends=select_backends(ocr=backend, prefer_real=False)
    )

    assert [line.text for line in screen.ocr_lines] == ["登录", "右侧"]


def test_visible_nodes_sorted_by_area_desc(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()

    areas = [node.bbox.area for node in screen.visible_nodes()]
    assert areas == sorted(areas, reverse=True)
    assert areas[0] > areas[-1]


def test_empty_xml_is_reported_but_not_fatal(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen(xml=None)

    assert screen.nodes == []
    assert any("没有可用的 UI 树" in message for message in screen.warnings)
    assert screen.xml_result.parsed is False


def test_fingerprint_uses_image_and_xml(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()

    assert screen.fingerprint_kind == "image+xml"
    assert "-" in screen.fingerprint


def test_fingerprint_without_xml_is_image_only_and_warns(
    make_screen: Callable[..., Screen],
) -> None:
    """只有图片指纹时检测不出"结构变了但图没变"，必须记 warning 而不是假装等价。"""
    screen = make_screen(xml=None)

    assert screen.fingerprint_kind == "image"
    assert any("仅基于图片" in message for message in screen.warnings)


def test_is_same_page_compares_fingerprints(make_screen: Callable[..., Screen]) -> None:
    first = make_screen()
    same = make_screen()
    other = make_screen(xml='<hierarchy><node bounds="[0,0][9,9]" text="别的页" /></hierarchy>')

    assert first.is_same_page(same) is True
    assert first.is_same_page(other) is False


def test_template_hits_without_store_returns_empty(make_screen: Callable[..., Screen]) -> None:
    screen = make_screen()

    assert screen.template_hits("search_icon") == []


def test_template_hits_uses_store_and_matcher(make_screen: Callable[..., Screen]) -> None:
    matcher = FakeTemplateMatcher([TemplateHit(name="", bbox=BBox(10, 20, 60, 70), score=0.81)])
    backends: Backends = select_backends(
        ocr=CountingOcrBackend(),
        templates=matcher,
        template_store=lambda name: make_png(50, 50),
        prefer_real=False,
    )
    screen = make_screen(backends=backends)

    hits = screen.template_hits("search_icon", 0.6)

    assert len(hits) == 1
    assert hits[0].name == "search_icon"  # 名字由 Screen 补回，便于追踪来源
    assert hits[0].score == 0.81
    assert matcher.calls == 1
    _ = screen.template_hits("search_icon", 0.6)
    assert matcher.calls == 1  # 同阈值命中缓存


def test_template_hits_respects_threshold(make_screen: Callable[..., Screen]) -> None:
    matcher = FakeTemplateMatcher([TemplateHit(name="", bbox=BBox(10, 20, 60, 70), score=0.5)])
    backends = select_backends(
        ocr=CountingOcrBackend(),
        templates=matcher,
        template_store=lambda name: make_png(50, 50),
        prefer_real=False,
    )
    screen = make_screen(backends=backends)

    assert screen.template_hits("icon", 0.6) == []


def test_elements_merges_all_sources(make_screen: Callable[..., Screen]) -> None:
    icons = CountingIconDetector([IconHit(label="search", bbox=BBox(900, 100, 960, 160), score=0.9)])
    backends = select_backends(ocr=CountingOcrBackend([LOGIN_OCR]), icons=icons, prefer_real=False)
    screen = make_screen(backends=backends)

    sources = {element.source for element in screen.elements()}

    assert "ocr" in sources and "icon" in sources


def test_summary_shape(make_screen: Callable[..., Screen]) -> None:
    summary = make_screen().summary()

    assert summary["node_count"] == 4
    assert summary["ocr_line_count"] == 3
    assert summary["xml_state"] == "parsed"
    assert summary["fingerprint_kind"] == "image+xml"


def test_analyze_merges_backends_without_changing_results(
    backends: Backends,
) -> None:
    """并行跑 OCR 与图标不能影响结果（合并顺序固定）。"""
    analysis = analyze(
        make_png(1080, 2340),
        "<hierarchy><node bounds=\"[0,0][10,10]\" text=\"a\" /></hierarchy>",
        backends=backends,
        label="测试屏",
    )

    assert analysis.label == "测试屏"
    assert analysis.node_count == 1
    assert len(analysis.ocr_lines) == 3
    assert analysis.ocr_text().splitlines()[0] == "登录"
    assert analysis.fingerprint_kind == "image+xml"
    assert analysis.summary()["ocr_lines"] == 3
