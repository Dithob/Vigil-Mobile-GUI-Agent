"""中英混排短文本切分器 (jieba + 正则边界识别).

策略:
    - 英文 / 下划线 / 数字: 按正则边界切分（保留 fn_name 中的语义结构）
    - 中文: jieba 切分 + 过滤单字
    - 业务词典: 自动加载 _common/jieba_userdict.txt 提升专名识别质量

设计要点:
    - 用户字典懒加载，单进程只加载一次
    - 中英分离用正则边界（避免 jieba 误处理英文）
    - 单字过滤（"的"/"是"等无意义字）
"""
from __future__ import annotations

import re
import warnings
from pathlib import Path
from typing import List, Optional

warnings.filterwarnings("ignore", category=UserWarning, module="jieba")
import jieba  # noqa: E402

jieba.setLogLevel(60)

# 业务词典默认位置（相对项目根）
DEFAULT_USERDICT = "outputs/test_cases/_common/jieba_userdict.txt"

# 中英/数字分隔正则（单一事实源）
# 注意: 英文 token 不含下划线（下划线视作 token 分隔符）, 否则 _dismiss_popup
# 会被切成 dismiss_popup 整体, 检索时无法命中 'popup' / 'dismiss' 单独词。
_TOKEN_BOUNDARY = re.compile(r"[a-z][a-z0-9]*|[\u4e00-\u9fa5]+|\d+")

_loaded = False
_loaded_path: Optional[str] = None


def load_userdict(path: Optional[str] = None) -> None:
    """加载业务词典（幂等）.

    Args:
        path: 词典路径; None 时使用 DEFAULT_USERDICT
    """
    global _loaded, _loaded_path
    target = path or DEFAULT_USERDICT
    if _loaded and _loaded_path == target:
        return
    p = Path(target)
    if p.exists():
        jieba.load_userdict(str(p))
    _loaded = True
    _loaded_path = target


def tokenize(text: str, *, min_chinese_len: int = 2) -> List[str]:
    """中英混排 → token 列表.

    Args:
        text: 输入文本
        min_chinese_len: 中文 token 最小长度（默认过滤单字）

    Returns:
        token 列表（已 lowercase）

    示例:
        >>> tokenize("关闭遮挡主流程的运行期弹窗")
        ['关闭', '遮挡', '主流程', '运行', '弹窗']
        >>> tokenize("_dismiss_blocking_popup_if_exists")
        ['dismiss', 'blocking', 'popup', 'if', 'exists']
    """
    if not text:
        return []
    load_userdict()
    text = text.lower()
    out: List[str] = []
    for m in _TOKEN_BOUNDARY.finditer(text):
        s = m.group()
        if not s:
            continue
        if s[0].isascii() or s[0].isdigit():
            # 英文/下划线/数字: 直接 lower (已 lower)
            out.append(s)
        else:
            # 中文: jieba 切分 + 过滤单字
            out.extend(t for t in jieba.lcut(s) if len(t) >= min_chinese_len)
    return out


def tokenize_unique(text: str) -> List[str]:
    """返回去重后的 token 列表 (保留首次出现顺序)."""
    seen = set()
    out = []
    for t in tokenize(text):
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


if __name__ == "__main__":
    # 简单 smoke test
    samples = [
        "关闭遮挡主流程的运行期弹窗（引导/广告/升级/活动）",
        "_dismiss_blocking_popup_if_exists",
        "切换 tab 并等待页面变化",
        "搜索 POI 并选择第一个结果",
    ]
    for s in samples:
        print(f"{s!r:80} → {tokenize(s)}")
