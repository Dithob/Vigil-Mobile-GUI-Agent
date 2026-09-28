#!/usr/bin/env python3
"""case_index.py: 解析 case.py 中的 ``# @operation`` 注释, 建立历史操作索引.

每个 case 写完后, 用如下注释标注可复用片段:

    # @operation id=open_search_from_home
    # @operation from=MainMapPage
    # @operation to=SearchInputPage
    # @operation intent=打开首页搜索框
    # @operation anchors=搜索,search_icon
    # @operation stability=xml+ocr+template
    # @operation asset=assets/templates/search_icon.png

    def _open_search_from_home(ctx):
        ...

支持:
    - build: 扫描目录, 写出 operation_index.json
    - search: 按 from / to / intent / anchors 简单过滤
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional


_OP_PRAGMA_RE = re.compile(r"^\s*#\s*@operation\s+(\w+)\s*=\s*(.+?)\s*$")
# 支持单行多 key 格式: # @operation from=X to=Y
_OP_MULTI_RE = re.compile(r"(\w+)\s*=\s*(.+?)(?=\s+\w+\s*=|$)")

_COMMENT_RE = re.compile(r"^\s*#")


def parse_case(case_path: Path) -> List[Dict]:
    """从 case.py 中解析所有 @operation 块.

    每个 def 之前的连续 ``# @operation foo=bar`` 被视为一个块.
    支持单行多 key: ``# @operation from=X to=Y``
    注释行(以 # 开头)不会中断块, 只有非空非注释非 def 的代码行才会中断.
    """
    lines = case_path.read_text(encoding="utf-8").splitlines()
    blocks: List[Dict] = []
    cur: Dict[str, str] = {}

    def _flush_cur(fn_name: str, lineno: int):
        nonlocal cur
        cur["function"] = fn_name
        cur["case_file"] = str(case_path)
        cur["lineno"] = lineno
        # 拆 anchors
        if "anchors" in cur:
            cur["anchors"] = [a.strip() for a in cur["anchors"].split(",") if a.strip()]
        blocks.append(cur)
        cur = {}

    for i, raw in enumerate(lines, start=1):
        m = _OP_PRAGMA_RE.match(raw)
        if m:
            # 先尝试单 key 格式
            key, val = m.group(1), m.group(2)
            # 检测单行多 key: val 中包含 " key=" 模式
            if re.search(r"\s+\w+\s*=", val):
                # 多 key 格式, 用 _OP_MULTI_RE 全量提取
                for mm in _OP_MULTI_RE.finditer(f"{key}={val}"):
                    cur[mm.group(1)] = mm.group(2)
            else:
                cur[key] = val
            continue

        # 非 @operation 行
        line = raw.strip()
        if cur:
            if line.startswith("def "):
                fn_name = line[4:].split("(", 1)[0].strip()
                _flush_cur(fn_name, i)
            elif line == "" or _COMMENT_RE.match(raw):
                # 空行或注释行, 继续等 def
                continue
            else:
                # 代码行才中断
                cur = {}
    # 文件末尾若还有未 flush 的 cur (无紧随 def), 也保留
    if cur:
        cur["case_file"] = str(case_path)
        cur["lineno"] = i if lines else 0
        if "anchors" in cur:
            cur["anchors"] = [a.strip() for a in cur["anchors"].split(",") if a.strip()]
        blocks.append(cur)
        cur = {}
    return blocks


def build_index(cases_dir: Path) -> List[Dict]:
    out: List[Dict] = []
    # 同时索引 Android case.py 和 iOS case_ios.py
    for pattern in ("case.py", "case_ios.py"):
        for case_file in cases_dir.rglob(pattern):
            try:
                out.extend(parse_case(case_file))
            except Exception as e:
                print(f"[warn] parse {case_file} failed: {e}", file=sys.stderr)
    return out


def search_operations(
    index: List[Dict],
    *,
    from_page: Optional[str] = None,
    to_page: Optional[str] = None,
    intent: Optional[str] = None,
    anchors_any: Optional[List[str]] = None,
) -> List[Dict]:
    out = []
    for op in index:
        if from_page and from_page not in (op.get("from") or ""):
            continue
        if to_page and to_page not in (op.get("to") or ""):
            continue
        if intent and intent not in (op.get("intent") or ""):
            continue
        if anchors_any:
            ops_anchors = op.get("anchors", [])
            if not any(a in ops_anchors for a in anchors_any):
                continue
        out.append(op)
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="历史 case 操作索引工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_build = sub.add_parser("build")
    p_build.add_argument("cases_dir")
    p_build.add_argument("--out", default="operation_index.json")

    p_search = sub.add_parser("search")
    p_search.add_argument("--index", default="operation_index.json")
    p_search.add_argument("--from-page", dest="from_page")
    p_search.add_argument("--to-page", dest="to_page")
    p_search.add_argument("--intent")
    p_search.add_argument("--anchors", help="逗号分隔, 任一命中即可")

    args = parser.parse_args(argv)

    if args.cmd == "build":
        index = build_index(Path(args.cases_dir))
        # 输出紧凑 JSON 数组格式（每行一个 item，[ 开头 ] 结尾），减少 git 冲突
        with open(args.out, "w", encoding="utf-8") as f:
            f.write("[\n")
            for i, item in enumerate(index):
                line = json.dumps(item, ensure_ascii=False, separators=(",", ":"))
                if i < len(index) - 1:
                    f.write(line + ",\n")
                else:
                    f.write(line + "\n")
            f.write("]\n")
        print(f"已写入 {len(index)} 条 operation 到 {args.out} (紧凑 JSON 数组格式)")
        return 0

    if args.cmd == "search":
        # 直接 json.loads 读取（兼容紧凑数组和多行 indent 数组）
        index = json.loads(Path(args.index).read_text(encoding="utf-8"))
        anchors = [a.strip() for a in args.anchors.split(",")] if args.anchors else None
        hits = search_operations(
            index,
            from_page=args.from_page,
            to_page=args.to_page,
            intent=args.intent,
            anchors_any=anchors,
        )
        print(json.dumps(hits, ensure_ascii=False, indent=2))
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
