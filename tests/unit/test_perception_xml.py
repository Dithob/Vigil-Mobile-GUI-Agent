"""UI 树解析单测：属性提取、容错、可见性、空树的歧义留痕。"""

from __future__ import annotations

import pytest

from vigil.perception import BBox, parse_bounds, parse_hierarchy


def test_parse_bounds_variants() -> None:
    assert parse_bounds("[0,0][1080,100]") == BBox(0, 0, 1080, 100)
    assert parse_bounds("[0, 0][10, 10]") == BBox(0, 0, 10, 10)
    assert parse_bounds("[0,0][1080,2340] 附加说明") == BBox(0, 0, 1080, 2340)
    assert parse_bounds("") is None
    assert parse_bounds(None) is None
    assert parse_bounds("没有坐标") is None


def test_parse_hierarchy_extracts_attributes(home_xml: str) -> None:
    result = parse_hierarchy(home_xml, width=1080, height=2340)

    assert result.parsed and result.root_tag == "hierarchy"
    assert len(result.nodes) == 4
    login = next(node for node in result.nodes if node.rid.endswith("/login"))
    assert login.text == "登录"
    assert login.desc == "登录按钮"
    assert login.cls == "android.widget.Button"
    assert login.clickable is True
    assert login.enabled is True
    assert login.visible is True
    assert login.bbox == BBox(80, 1500, 1000, 1620)


def test_disabled_node_is_kept_but_flagged(home_xml: str) -> None:
    """禁用状态要保留（它本身可能是断言对象），只是 enabled=False。"""
    result = parse_hierarchy(home_xml, width=1080, height=2340)

    agree = next(node for node in result.nodes if node.rid.endswith("/agree"))
    assert agree.enabled is False
    assert agree.clickable is False


def test_empty_xml_reports_ambiguity() -> None:
    """空串到底是抓取失败还是页面没节点——解析层必须把这份歧义显式记下来。"""
    result = parse_hierarchy("")

    assert result.nodes == []
    assert result.parsed is False
    assert any("无法区分" in message for message in result.warnings)


def test_malformed_xml_degrades_to_empty_without_raising() -> None:
    result = parse_hierarchy("<hierarchy><node bounds='[0,0][1,1]'")

    assert result.nodes == []
    assert result.parse_error != ""
    assert any("解析失败" in message for message in result.warnings)


def test_control_chars_are_cleaned_and_reported() -> None:
    xml = '<hierarchy><node bounds="[0,0][10,10]" text="a\x07b" /></hierarchy>'

    result = parse_hierarchy(xml)

    assert result.parsed is True
    assert result.nodes[0].text == "ab"
    assert any("控制字符" in message for message in result.warnings)


def test_node_without_bounds_is_skipped() -> None:
    xml = (
        "<hierarchy>"
        '<node text="没有坐标" />'
        '<node bounds="[0,0][5,5]" text="有坐标" />'
        "</hierarchy>"
    )

    result = parse_hierarchy(xml)

    assert [node.text for node in result.nodes] == ["有坐标"]


def test_off_screen_node_is_marked_invisible() -> None:
    xml = '<hierarchy><node bounds="[0,0][2000,4000]" text="超出屏幕" /></hierarchy>'

    result = parse_hierarchy(xml, width=1080, height=2340)

    assert result.nodes[0].visible is False


def test_hierarchy_root_is_not_treated_as_element() -> None:
    result = parse_hierarchy('<hierarchy rotation="0" bounds="[0,0][1080,2340]" />')

    assert result.nodes == []
    assert result.parsed is True
    assert any("0 个" in message for message in result.warnings)


@pytest.mark.parametrize("raw", ["<hierarchy/>", "<hierarchy></hierarchy>"])
def test_self_closing_and_paired_empty_trees_are_equivalent(raw: str) -> None:
    result = parse_hierarchy(raw)

    assert result.parsed is True
    assert result.nodes == []
