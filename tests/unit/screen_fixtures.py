"""P1 单测的共享素材与假后端。

**刻意不提交二进制 fixture**：截图用 ``make_png`` 现场生成，UI 树用字符串常量。
夹具可见、可 review、可 diff，也不会让仓库里躺一堆 PNG。

（放在这里而不是 ``conftest.py``：conftest 只负责把它们包成 pytest fixture，
需要直接 import 常量的测试文件就从本模块取。）
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from vigil.device.png import make_png
from vigil.perception.backends import Backends, select_backends
from vigil.perception.screen import Screen
from vigil.perception.types import BBox, IconHit, OcrLine, TemplateHit

# 一屏「登录页」：一个容器、一个可点的登录按钮、一个禁用状态的协议勾选框、一个注册入口
HOME_XML = """<hierarchy rotation="0">
  <node index="0" text="" resource-id="com.vendor.app:id/root" class="android.widget.FrameLayout"
        package="com.vendor.app" content-desc="" bounds="[0,0][1080,2340]" clickable="false" enabled="true" />
  <node index="1" text="登录" resource-id="com.vendor.app:id/login" class="android.widget.Button"
        package="com.vendor.app" content-desc="登录按钮" bounds="[80,1500][1000,1620]" clickable="true" enabled="true" />
  <node index="2" text="同意协议" resource-id="com.vendor.app:id/agree" class="android.widget.CheckBox"
        package="com.vendor.app" content-desc="" bounds="[80,1700][600,1760]" clickable="false" enabled="false" />
  <node index="3" text="注册" resource-id="com.vendor.app:id/register" class="android.widget.TextView"
        package="com.vendor.app" content-desc="" bounds="[80,1900][400,1960]" clickable="true" enabled="true" />
</hierarchy>"""

EMPTY_XML = '<hierarchy rotation="0" />'

HOME_SIZE = (1080, 2340)

LOGIN_RID = "com.vendor.app:id/login"
AGREE_RID = "com.vendor.app:id/agree"


def ocr_line(text: str, bbox: BBox, confidence: float = 0.95) -> OcrLine:
    return OcrLine(text=text, bbox=bbox, confidence=confidence)


# 与登录按钮位置对应的一行 OCR 文字，供 L2 证据源使用
LOGIN_OCR = ocr_line("登录", BBox(360, 1530, 720, 1590))
REGISTER_OCR = ocr_line("注册新账号", BBox(80, 1900, 400, 1960))
FOOTER_OCR = ocr_line("遇到问题？", BBox(80, 2200, 500, 2250))


class CountingOcrBackend:
    """记录调用次数的假 OCR：用来验证 Screen 的惰性解析。"""

    name = "counting-ocr"

    def __init__(self, lines: Sequence[OcrLine] = ()) -> None:
        self.calls = 0
        self._lines = list(lines)

    def read(self, png: bytes) -> list[OcrLine]:
        self.calls += 1
        return list(self._lines)


class FakeTemplateMatcher:
    name = "fake-template"

    def __init__(self, hits: Sequence[TemplateHit] = ()) -> None:
        self.calls = 0
        self._hits = list(hits)

    def match(self, png: bytes, template: bytes, threshold: float) -> list[TemplateHit]:
        self.calls += 1
        return [hit for hit in self._hits if hit.score >= threshold]


class CountingIconDetector:
    name = "counting-icons"

    def __init__(self, hits: Sequence[IconHit] = ()) -> None:
        self.calls = 0
        self._hits = list(hits)

    def detect(self, png: bytes) -> list[IconHit]:
        self.calls += 1
        return list(self._hits)


def make_test_screen(
    *,
    xml: str | None = HOME_XML,
    size: tuple[int, int] = HOME_SIZE,
    label: str = "登录页",
    backends: Backends | None = None,
) -> Screen:
    """造一屏。``xml=None`` 表示"没抓到 UI 树"。"""
    return Screen(
        make_png(size[0], size[1], (240, 240, 240)),
        xml,
        backends=backends if backends is not None else select_backends(prefer_real=False),
        label=label,
    )


ScreenFactory = Callable[..., Screen]
