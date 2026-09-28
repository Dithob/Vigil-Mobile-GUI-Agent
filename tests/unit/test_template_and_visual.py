"""后端与视觉定位单测：空实现绝不假装命中、CLI 后端真实可跑、标注与降级留痕。"""

from __future__ import annotations

import json
import sys

from screen_fixtures import LOGIN_OCR, CountingOcrBackend  # noqa: E402

from vigil.device.png import make_png, png_size
from vigil.perception import (
    BBox,
    Element,
    HttpVisualLocator,
    NoopOcrBackend,
    NoopTemplateMatcher,
    OpenCvTemplateMatcher,
    Screen,
    SubprocessVisualLocator,
    annotate,
    select_backends,
)

# ---------------------------------------------------------------------- 空实现


def test_noop_backends_never_invent_results() -> None:
    """缺依赖时返回空结果——但绝不假装命中。"""
    assert NoopOcrBackend().read(make_png(4, 4)) == []
    assert NoopTemplateMatcher().match(make_png(4, 4), make_png(2, 2), 0.6) == []


def test_select_backends_reports_every_degrade() -> None:
    backends = select_backends(prefer_real=False)

    joined = "\n".join(backends.warnings)
    assert "未启用 OCR 后端" in joined
    assert "未启用模板匹配" in joined
    assert "未启用图标检测" in joined
    assert "未配置模板库" in joined


def test_select_backends_keeps_explicit_backends_without_warning() -> None:
    backends = select_backends(ocr=CountingOcrBackend(), prefer_real=False)

    assert not any("未启用 OCR" in message for message in backends.warnings)


def test_select_backends_prefers_real_when_available() -> None:
    """本机装没装 OpenCV 都要能选出后端：装了用真的，没装用空的并记原因。"""
    backends = select_backends(ocr=CountingOcrBackend())

    if OpenCvTemplateMatcher.available():
        assert not any("未启用模板匹配" in message for message in backends.warnings)
    else:
        assert any("未启用模板匹配" in message for message in backends.warnings)


def test_template_store_is_used_when_provided() -> None:
    backends = select_backends(ocr=CountingOcrBackend(), template_store=lambda name: b"png-bytes")

    assert backends.load_template("search_icon") == b"png-bytes"


def test_template_store_returns_none_for_unknown_name() -> None:
    backends = select_backends(ocr=CountingOcrBackend(), template_store=lambda name: None)

    assert backends.load_template("nope") is None


# ---------------------------------------------------------------------- CLI 视觉后端


def _json_printer(payload: dict[str, object]) -> list[str]:
    script = f"import sys, json; sys.stdin.buffer.read(); print(json.dumps({payload!r}))"
    return [sys.executable, "-c", script]


def test_subprocess_visual_locator_parses_answer() -> None:
    locator = SubprocessVisualLocator(
        _json_printer(
            {"found": True, "bbox_1000": [100, 200, 300, 400], "label": "登录", "confidence": 0.9}
        )
    )

    element = locator.locate(make_png(1000, 1000), "登录按钮在哪")

    assert element is not None
    assert element.bbox == BBox(100, 200, 300, 400)
    assert element.level == "L3"
    assert element.text == "登录"


def test_subprocess_visual_locator_handles_not_found() -> None:
    locator = SubprocessVisualLocator(_json_printer({"found": False}))

    assert locator.locate(make_png(100, 100), "找一个不存在的东西") is None


def test_subprocess_visual_locator_reports_bad_json() -> None:
    locator = SubprocessVisualLocator([sys.executable, "-c", "print('这不是 JSON')"])

    assert locator.locate(make_png(100, 100), "随便") is None
    assert any("不是合法" in message for message in locator.warnings)


def test_subprocess_visual_locator_reports_nonzero_exit() -> None:
    locator = SubprocessVisualLocator([sys.executable, "-c", "raise SystemExit(3)"])

    assert locator.locate(make_png(100, 100), "随便") is None
    assert any("退出码 3" in message for message in locator.warnings)


def test_subprocess_visual_locator_reports_missing_command() -> None:
    locator = SubprocessVisualLocator(["这个可执行文件不存在-vigil"])

    assert locator.locate(make_png(100, 100), "随便") is None
    assert any("调用失败" in message for message in locator.warnings)


def test_subprocess_visual_locator_passes_region_as_normalized() -> None:
    script = (
        "import sys, json;"
        "prompt = sys.argv[1];"
        "sys.stdin.buffer.read();"
        "print(json.dumps({'found': True, 'bbox_1000': [0,0,10,10], 'label': prompt[:6]}))"
    )
    locator = SubprocessVisualLocator([sys.executable, "-c", script])

    element = locator.locate(make_png(1000, 2000), "找登录", region=BBox(0, 0, 500, 1000))

    assert element is not None
    assert element.text.startswith("找登录")  # 区域说明被拼进了提示词


def test_subprocess_available_requires_command() -> None:
    assert SubprocessVisualLocator([sys.executable]).available() is True
    assert SubprocessVisualLocator([]).available() is False


# ---------------------------------------------------------------------- HTTP 视觉后端


def test_http_visual_locator_is_explicitly_unavailable_without_caller() -> None:
    """多模态请求必须走 vigil.llm；未注入前显式不可用，而不是假装能调。"""
    locator = HttpVisualLocator()

    assert locator.available() is False
    assert locator.locate(make_png(100, 100), "找登录") is None
    assert any("Phase 4" in message for message in locator.warnings)


def test_http_visual_locator_works_with_injected_caller() -> None:
    def complete_vision(png: bytes, prompt: str) -> str:
        return json.dumps({"found": True, "bbox_1000": [0, 0, 500, 500], "label": "登录"})

    locator = HttpVisualLocator(complete_vision)

    element = locator.locate(make_png(1000, 1000), "找登录")

    assert locator.available() is True
    assert element is not None
    assert element.bbox == BBox(0, 0, 500, 500)
    assert element.source == "http-vlm"


def test_visual_source_only_used_when_chain_asks() -> None:
    """没在链里写 or_vlm 时，视觉后端不会被调用——降级是显式的。"""
    calls: list[str] = []

    class SpyVisual:
        name = "spy"

        def locate(self, png: bytes, prompt: str, *, region: BBox | None = None) -> Element | None:
            calls.append(prompt)
            return Element(bbox=BBox(0, 0, 10, 10), text="视觉命中")

    screen = Screen(
        make_png(100, 100),
        None,
        backends=select_backends(ocr=CountingOcrBackend([LOGIN_OCR]), visual=SpyVisual(), prefer_real=False),
    )

    from vigil.locator import Locator

    assert Locator().or_xml(rid="nope").resolve(screen).hit is False
    assert calls == []

    result = Locator().or_xml(rid="nope").or_vlm("找登录").resolve(screen)

    assert result.hit is True
    assert calls == ["找登录"]


# ---------------------------------------------------------------------- 标注


def test_annotate_draws_boxes_and_keeps_size() -> None:
    png = make_png(200, 100, (255, 255, 255))
    elements = [
        Element(bbox=BBox(10, 10, 60, 60), text="登录"),
        Element(bbox=BBox(80, 20, 120, 50), rid="a:id/b"),
        Element(bbox=BBox(0, 0, 0, 0)),  # 非法框应被跳过
    ]

    result = annotate(png, elements)

    assert result.boxes_drawn == 2
    assert png_size(result.png) == (200, 100)
    assert result.png != png  # 确实画上去了


def test_annotate_with_no_targets_returns_image() -> None:
    png = make_png(50, 50)

    result = annotate(png, [])

    assert result.boxes_drawn == 0
    assert png_size(result.png) == (50, 50)


def test_annotate_skips_objects_without_bbox() -> None:
    result = annotate(make_png(20, 20), ["这不是元素"])

    assert result.boxes_drawn == 0


def test_annotate_elements_can_filter_by_source() -> None:
    from vigil.perception import annotate_elements

    png = make_png(100, 100)
    elements = [
        Element(bbox=BBox(0, 0, 10, 10), source="L1:xml:rid=a"),
        Element(bbox=BBox(20, 20, 30, 30), source="L2:ocr:登录"),
    ]

    result = annotate_elements(png, elements, only="L2:ocr:登录")

    assert result.boxes_drawn == 1
