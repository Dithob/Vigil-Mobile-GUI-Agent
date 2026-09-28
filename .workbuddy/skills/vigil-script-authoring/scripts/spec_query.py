#!/usr/bin/env python3
"""spec_query.py: specs 知识图谱查询 CLI (skill Phase 1 入口).

子命令:
    path      多跳路径规划   --from A --to B [--max-hops N] [--rel TRANSITION]
    pack      页面 step pack  --page P
    neighbors 邻接查询        --node N [--rel R] [--direction out|in|both]
    find      节点检索        [--type page|component|...] [--text 关键字]
    stats     图规模统计

用法:
    PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/spec_query.py \
        path --from SearchSugPage --to PoiDetailPage

    # 仅检索 driving + _common（降噪，多模块可多次传 --module）
    PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/spec_query.py \
        pack --page MapStateCarRoute --module driving

输出默认 JSON; --format text 输出人类可读摘要.
图后端为纯文件 (outputs/specs), 目录缺失时返回空结果, 不抛错.

缓存:
    默认启用 pickle 缓存，按 scope（模块集合）分别缓存。
    specs 文件任何变更后首次调用自动重建缓存。
    传入 --no-cache 可强制重建并覆写缓存。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _bootstrap_path() -> None:
    """把含 outputs 包的项目根加入 sys.path, 使脚本可独立运行."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "outputs" / "__init__.py").exists():
            if str(parent) not in sys.path:
                sys.path.insert(0, str(parent))
            return


_bootstrap_path()

from outputs.vigil_core.spec import SpecGraph, SpecRepository  # noqa: E402

# 友好别名: page -> Page
_TYPE_ALIAS = {
    "page": "Page", "component": "Component", "asset": "Asset",
    "pitfall": "Pitfall", "operation": "Operation",
}


def _build_graph(specs_root: str | None, no_cache: bool = False,
                 modules: list[str] | None = None) -> SpecGraph:
    """构建图。modules=None 表示全量；否则加载 _common + modules（模块化检索）。"""
    root = Path(specs_root) if specs_root else None
    if modules:
        repo = SpecRepository.for_modules(modules, root=root)
    elif root:
        repo = SpecRepository(root=root)
    else:
        repo = SpecRepository.from_default()
    return SpecGraph.build_cached(repo, force_rebuild=no_cache)


def _emit(data, fmt: str) -> None:
    if fmt == "json":
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return
    if isinstance(data, dict) and "pages" in data:
        print(" -> ".join(data["pages"]), f"(score={data['score']}, hops={data['hops']})")
        return
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_path(args, g: SpecGraph) -> int:
    paths = g.find_paths(args.from_page, args.to_page,
                         max_hops=args.max_hops, rel=args.rel, top_k=args.top_k)
    out = [p.to_dict() for p in paths]
    if args.format == "text":
        if not out:
            print(f"(无路径) {args.from_page} -> {args.to_page}")
        for p in out:
            actions = " | ".join(a for a in p["actions"] if a)
            print(f"{' -> '.join(p['pages'])}  [score={p['score']} hops={p['hops']}]  {actions}")
        return 0
    _emit(out, args.format)
    return 0


def cmd_pack(args, g: SpecGraph) -> int:
    _emit(g.step_pack(args.page), args.format)
    return 0


def cmd_neighbors(args, g: SpecGraph) -> int:
    edges = g.neighbors(args.node, rel=args.rel, direction=args.direction)
    _emit([e.to_dict() for e in edges], args.format)
    return 0


def cmd_find(args, g: SpecGraph) -> int:
    node_type = _TYPE_ALIAS.get(args.type, args.type) if args.type else None
    nodes = g.find_nodes(type=node_type, text=args.text)
    out = [n.to_dict() for n in nodes]
    if args.format == "text":
        for n in out:
            aliases = n["attrs"].get("aliases") or []
            mod = f" [{n.get('module', '')}]" if n.get("module") else ""
            print(f"[{n['type']}] {n['id']}{mod} {aliases} status={n['status']}")
        return 0
    _emit(out, args.format)
    return 0


def cmd_stats(args, g: SpecGraph) -> int:
    _emit(g.stats(), args.format)
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--specs-root", help="自定义 specs 目录 (默认 outputs/specs)")
    common.add_argument("--format", choices=["json", "text"], default="json")
    common.add_argument("--no-cache", action="store_true",
                        help="强制重建图（不使用 pickle 缓存）并覆写缓存文件")
    common.add_argument("--module", action="append", dest="modules", metavar="MODULE",
                        help="限定检索模块（可多次传）；不传则全量。"
                             "例：--module driving --module _common")

    p = argparse.ArgumentParser(description="specs 知识图谱查询 CLI", parents=[common])
    sub = p.add_subparsers(dest="cmd", required=True)

    pp = sub.add_parser("path", help="多跳路径规划", parents=[common])
    pp.add_argument("--from", dest="from_page", required=True)
    pp.add_argument("--to", dest="to_page", required=True)
    pp.add_argument("--max-hops", type=int, default=4)
    pp.add_argument("--rel", default="TRANSITION")
    pp.add_argument("--top-k", type=int, default=5)
    pp.set_defaults(func=cmd_path)

    pk = sub.add_parser("pack", help="页面 step pack", parents=[common])
    pk.add_argument("--page", required=True)
    pk.set_defaults(func=cmd_pack)

    pn = sub.add_parser("neighbors", help="邻接查询", parents=[common])
    pn.add_argument("--node", required=True)
    pn.add_argument("--rel")
    pn.add_argument("--direction", choices=["out", "in", "both"], default="out")
    pn.set_defaults(func=cmd_neighbors)

    pf = sub.add_parser("find", help="节点检索", parents=[common])
    pf.add_argument("--type")
    pf.add_argument("--text")
    pf.set_defaults(func=cmd_find)

    ps = sub.add_parser("stats", help="图规模统计", parents=[common])
    ps.set_defaults(func=cmd_stats)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    no_cache = getattr(args, "no_cache", False)
    modules = getattr(args, "modules", None)
    g = _build_graph(args.specs_root, no_cache=no_cache, modules=modules)
    return args.func(args, g)


if __name__ == "__main__":
    sys.exit(main())

