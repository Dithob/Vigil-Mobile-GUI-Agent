"""PNG 工具的极简实现：只做「造图」与「量尺寸」，不引入 Pillow。

驱动层需要一个不依赖第三方库的 PNG 能力：
- ``png_size``：从字节流直接解析分辨率（避免为了量尺寸而多连一次设备）；
- ``make_png``：确定性生成纯色 PNG，供 dummy 驱动与单测夹具使用。
"""

from __future__ import annotations

import struct
import zlib

__all__ = ["PNG_SIGNATURE", "make_png", "png_size"]

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# 纯色图的编码结果只取决于 (width, height, rgb)，缓存起来避免重复压缩
_PNG_CACHE: dict[tuple[int, int, tuple[int, int, int]], bytes] = {}


def _chunk(tag: bytes, payload: bytes) -> bytes:
    body = tag + payload
    return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def make_png(width: int = 1, height: int = 1, rgb: tuple[int, int, int] = (255, 255, 255)) -> bytes:
    """生成一张纯色 PNG（8 bit truecolor，无 alpha）。"""
    if width < 1 or height < 1:
        raise ValueError(f"PNG 尺寸必须为正：{width}x{height}")
    key = (width, height, rgb)
    cached = _PNG_CACHE.get(key)
    if cached is not None:
        return cached
    row = b"\x00" + bytes(rgb) * width  # 每行前置 filter 字节 0
    raw = row * height
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    data = (
        PNG_SIGNATURE
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw, 6))
        + _chunk(b"IEND", b"")
    )
    _PNG_CACHE[key] = data
    return data


def png_size(data: bytes) -> tuple[int, int]:
    """从 PNG 字节流解析 ``(width, height)``。

    只读 IHDR（紧跟在 8 字节签名 + 4 字节长度 + 4 字节类型之后）。
    """
    if len(data) < 24 or not data.startswith(PNG_SIGNATURE):
        raise ValueError("不是合法的 PNG 字节流（签名或长度不符）")
    tag = data[12:16]
    if tag != b"IHDR":
        raise ValueError(f"PNG 首个 chunk 不是 IHDR，而是 {tag!r}")
    width, height = struct.unpack(">II", data[16:24])
    return int(width), int(height)
