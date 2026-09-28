"""P1 单测的 pytest 夹具（素材与假后端定义在 ``screen_fixtures.py``）。"""

from __future__ import annotations

import pytest
from screen_fixtures import (  # noqa: E402 - 依赖 pytest 把本目录加入 sys.path
    FOOTER_OCR,
    HOME_XML,
    LOGIN_OCR,
    REGISTER_OCR,
    CountingOcrBackend,
    make_test_screen,
)

from vigil.perception.backends import Backends, select_backends


@pytest.fixture()
def home_xml() -> str:
    return HOME_XML


@pytest.fixture()
def ocr_backend() -> CountingOcrBackend:
    return CountingOcrBackend([LOGIN_OCR, REGISTER_OCR, FOOTER_OCR])


@pytest.fixture()
def backends(ocr_backend: CountingOcrBackend) -> Backends:
    """带 OCR 的离线后端组合（不依赖任何真实 OCR/OpenCV）。"""
    return select_backends(ocr=ocr_backend, prefer_real=False)


@pytest.fixture()
def make_screen(backends: Backends):
    """造一屏的工厂；``xml=None`` 表示没抓到 UI 树。"""

    def _make(**kwargs: object):
        kwargs.setdefault("backends", backends)
        return make_test_screen(**kwargs)  # type: ignore[arg-type]

    return _make
