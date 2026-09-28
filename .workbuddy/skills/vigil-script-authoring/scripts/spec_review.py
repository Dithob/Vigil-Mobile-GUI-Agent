#!/usr/bin/env python3
"""spec_review.py: specs 知识图谱的受控写回 CLI.

纪律 (对齐方案文档):
    - 默认 dry-run, 只打印将写入的内容; 加 --apply 才落盘;
    - 新建 Page / Component 强制 status=candidate (除非显式 --status active 并加 --force);
    - 写入范围严格限定在 specs/<module>/ 子树内 (路径前缀校验, 防越权写);
    - 已存在的节点文件不覆盖, 除非 --force.

模块路由:
    - --module driving  → 写 specs/driving/pages/<id>.yaml 等
    - --module _common  → 写 specs/_common/pages/<id>.yaml 等（公共域）
    - 不传 --module     → 默认写 specs/_common/（安全兜底）

子命令:
    add-page      --id X [--module M] [--alias a] [--anchor "ocr:^美食榜$"] [--component PoiCard]
    add-component --id X [--module M] [--confidence 0.7] [--page P] [--asset tpl_name]
    add-edge      --type TRANSITION --src A --dst B [--module M] [--action "tap(...)"] [--weight 0.8]

用法:
    PYTHONPATH=. .venv/bin/python .../spec_review.py add-page --module driving --id CandidatePage_001 --anchor "ocr:^驾车$"
    PYTHONPATH=. .venv/bin/python .../spec_review.py add-page --module driving --id CandidatePage_001 --anchor "ocr:^驾车$" --apply
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None


def _bootstrap_path() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "outputs" / "__init__.py").exists():
            if str(parent) not in sys.path:
                sys.path.insert(0, str(parent))
            return parent
    return here.parents[-1]


PROJECT_ROOT = _bootstrap_path()

from outputs.vigil_core.spec import SpecRepository, default_specs_root  # noqa: E402
from outputs.vigil_core.spec.model import EdgeType  # noqa: E402
from outputs.vigil_core.spec.repository import _iter_jsonl  # noqa: E402

_DEFAULT_MODULE = "_common"


def _resolve_module_root(specs_root: Path, module: str) -> Path:
    """返回 specs_root/<module>/，确保模块名合法（防目录穿越）。"""
    # 拒绝包含路径分隔符或特殊字符的模块名
    if "/" in module or "\\" in module or ".." in module:
        raise ValueError(f"非法模块名: {module!r}")
    return specs_root / module


def _safe_within(target: Path, root: Path) -> bool:
    try:
        target.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _dump_yaml(data: dict) -> str:
    if yaml is not None:
        return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    return json.dumps(data, ensure_ascii=False, indent=2)


def _parse_anchor(spec: str) -> dict:
    """"ocr:^美食榜$" -> {kind: ocr, regex: ^美食榜$}; "xml:com.x:id/y" -> {...}."""
    if ":" not in spec:
        return {"kind": "ocr", "regex": spec}
    kind, _, value = spec.partition(":")
    kind = kind.strip().lower()
    if kind == "template":
        return {"kind": "template", "name": value}
    if kind == "xml":
        return {"kind": "xml", "resource_id": value}
    return {"kind": "ocr", "regex": value}


def _emit_and_write(target: Path, content: str, specs_root: Path, apply: bool,
                    *, append: bool = False) -> int:
    print(f"---- 将写入 {target} (mode={'append' if append else 'write'}) ----")
    print(content)
    if not apply:
        print("(dry-run) 未落盘。确认后追加 --apply。")
        return 0
    if not _safe_within(target, specs_root):
        print(f"[abort] 拒绝写入 specs 目录之外: {target}", file=sys.stderr)
        return 2
    target.parent.mkdir(parents=True, exist_ok=True)
    if append:
        with open(target, "a", encoding="utf-8") as f:
            f.write(content if content.endswith("\n") else content + "\n")
    else:
        target.write_text(content, encoding="utf-8")
    print(f"[applied] {target}")
    return 0


def cmd_add_page(args, specs_root: Path) -> int:
    module = args.module or _DEFAULT_MODULE
    module_root = _resolve_module_root(specs_root, module)

    status = args.status or "candidate"
    if status == "active" and not args.force:
        print("[warn] 新建 page 默认 candidate; 如需直接 active 请加 --force。已自动降级为 candidate。")
        status = "candidate"
    data = {"id": args.id, "type": "Page", "status": status}
    if args.alias:
        data["aliases"] = args.alias
    if args.source_case:
        data["source_case"] = args.source_case
    if args.anchor:
        data["stable_anchors"] = [_parse_anchor(a) for a in args.anchor]
    if args.component:
        data["components"] = args.component
    target = module_root / "pages" / f"{args.id}.yaml"
    if target.exists() and not args.force:
        print(f"[abort] {target} 已存在; 如需覆盖请加 --force。", file=sys.stderr)
        return 2
    print(f"[info] 写入模块: {module}")
    return _emit_and_write(target, _dump_yaml(data), specs_root, args.apply)


def cmd_add_component(args, specs_root: Path) -> int:
    module = args.module or _DEFAULT_MODULE
    module_root = _resolve_module_root(specs_root, module)

    status = args.status or "candidate"
    if status == "active" and not args.force:
        print("[warn] 新建 component 默认 candidate; 如需直接 active 请加 --force。已自动降级为 candidate。")
        status = "candidate"
    data = {"id": args.id, "type": "Component", "status": status}
    if args.confidence is not None:
        data["confidence"] = args.confidence
    if args.page:
        data["pages"] = args.page
    if args.asset:
        data["locators"] = [{"layer": "L3", "strategy": "template", "asset": a} for a in args.asset]
    target = module_root / "components" / f"{args.id}.yaml"
    if target.exists() and not args.force:
        print(f"[abort] {target} 已存在; 如需覆盖请加 --force。", file=sys.stderr)
        return 2
    print(f"[info] 写入模块: {module}")
    return _emit_and_write(target, _dump_yaml(data), specs_root, args.apply)


def cmd_add_edge(args, specs_root: Path) -> int:
    if args.type not in EdgeType.ALL:
        print(f"[abort] 未知边类型 {args.type}; 可选: {', '.join(EdgeType.ALL)}", file=sys.stderr)
        return 2

    module = args.module or _DEFAULT_MODULE
    module_root = _resolve_module_root(specs_root, module)

    attrs = {}
    if args.action:
        attrs["action"] = args.action
    if args.weight is not None:
        attrs["weight"] = args.weight
    edge = {
        "type": args.type,
        "src": args.src,
        "dst": args.dst,
        "attrs": attrs,
        "status": args.status or "candidate",
        "evidence": args.evidence or [],
    }
    # 去重: 已有同 (type,src,dst) 则累加 evidence
    edges_file = module_root / "edges.jsonl"
    existing = list(_iter_jsonl(edges_file))
    for e in existing:
        if (e.get("type"), e.get("src"), e.get("dst")) == (edge["type"], edge["src"], edge["dst"]):
            print(f"[info] 边已存在，将累加 evidence: {edge['type']} {edge['src']}->{edge['dst']}")
            break
    print(f"[info] 写入模块: {module}")
    line = json.dumps(edge, ensure_ascii=False)
    return _emit_and_write(edges_file, line, specs_root, args.apply, append=True)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--specs-root", default=None)
    common.add_argument("--module", default=None,
                        help=f"写入模块（默认 {_DEFAULT_MODULE}）；例：--module driving")
    common.add_argument("--apply", action="store_true", help="真正落盘 (默认 dry-run)")
    common.add_argument("--force", action="store_true", help="允许覆盖已存在文件 / 直接 active")

    p = argparse.ArgumentParser(description="specs 知识图谱受控写回", parents=[common])
    sub = p.add_subparsers(dest="cmd", required=True)

    pp = sub.add_parser("add-page", parents=[common])
    pp.add_argument("--id", required=True)
    pp.add_argument("--status")
    pp.add_argument("--alias", action="append")
    pp.add_argument("--anchor", action="append",
                    help='形如 "ocr:^美食榜$" / "template:ranking_star" / "xml:com.x:id/y"')
    pp.add_argument("--component", action="append")
    pp.add_argument("--source-case", dest="source_case")
    pp.set_defaults(func=cmd_add_page)

    pc = sub.add_parser("add-component", parents=[common])
    pc.add_argument("--id", required=True)
    pc.add_argument("--status")
    pc.add_argument("--confidence", type=float)
    pc.add_argument("--page", action="append")
    pc.add_argument("--asset", action="append")
    pc.set_defaults(func=cmd_add_component)

    pe = sub.add_parser("add-edge", parents=[common])
    pe.add_argument("--type", required=True)
    pe.add_argument("--src", required=True)
    pe.add_argument("--dst", required=True)
    pe.add_argument("--action")
    pe.add_argument("--weight", type=float)
    pe.add_argument("--status")
    pe.add_argument("--evidence", action="append")
    pe.set_defaults(func=cmd_add_edge)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    specs_root = Path(args.specs_root) if args.specs_root else default_specs_root()
    return args.func(args, specs_root)


if __name__ == "__main__":
    sys.exit(main())
