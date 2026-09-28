#!/usr/bin/env python3
"""spec_sync.py: 把 case 里的 ``@operation`` 注释同步进 specs 知识图谱 (派生数据).

产物 (均为派生, 可随时从 test_cases 全量重建):
    - specs/<module>/operations.jsonl : 该模块的 @operation (Operation 节点)
    - specs/<module>/edges.jsonl      : 该模块 @operation 派生的 candidate TRANSITION 边

模块推导规则:
    test_cases/driving/case_xxx/case.py → module=driving
    test_cases/bus/case_yyy/case.py     → module=bus
    不在 test_cases/<module>/ 下的      → module=_common

多人协作不冲突: A 同步 driving, B 同步 taxi, 各自只写自己模块的文件。

默认 dry-run, 只打印增量统计与样例; 加 --apply 才落盘.
复用同目录 case_index.py 的解析, 不重复造轮子.

用法:
    PYTHONPATH=. .venv/bin/python .../spec_sync.py --cases-dir outputs/test_cases
    PYTHONPATH=. .venv/bin/python .../spec_sync.py --cases-dir outputs/test_cases --apply
    # 只同步指定模块
    PYTHONPATH=. .venv/bin/python .../spec_sync.py --cases-dir outputs/test_cases --module driving --apply
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path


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


def _load_case_index_module():
    """以文件路径加载同目录 case_index.py (避免包名依赖)."""
    mod_path = Path(__file__).resolve().parent / "case_index.py"
    spec = importlib.util.spec_from_file_location("_case_index", mod_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore
    return mod


def _safe_within(target: Path, root: Path) -> bool:
    """校验 target 落在 root 子树内 (防越权写)."""
    try:
        target.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _rel(path_str) -> str:
    if not path_str:
        return ""
    try:
        return str(Path(path_str).resolve().relative_to(PROJECT_ROOT))
    except Exception:
        return str(path_str)


def _infer_module(case_file: str, cases_root: Path) -> str:
    """从 case_file 路径推导所属模块名。

    规则: test_cases/<module>/... → <module>；其他 → _common。
    """
    if not case_file:
        return "_common"
    try:
        rel = Path(case_file).resolve().relative_to(cases_root.resolve())
        # rel 的第一个部分即模块目录名
        parts = rel.parts
        if parts:
            return parts[0]
    except (ValueError, Exception):
        pass
    return "_common"


def operation_to_node(op: dict) -> dict:
    """把 case_index 解析出的 @operation 块规整为 Operation 节点行。"""
    return {
        "id": op.get("id") or op.get("function") or "",
        "type": "Operation",
        "from": op.get("from"),
        "to": op.get("to"),
        "intent": op.get("intent", ""),
        "anchors": op.get("anchors", []),
        "stability": op.get("stability"),
        "asset": op.get("asset"),
        "case_file": _rel(op.get("case_file")),
        "function": op.get("function"),
        "status": "active",
    }


def build_payload(cases_dir: Path):
    """解析 cases_dir 下所有 @operation，按模块分组返回。

    Returns:
        ops_by_module: {module: [op_dict, ...]}
        edges_by_module: {module: [edge_dict, ...]}
    """
    ci = _load_case_index_module()
    raw_ops = ci.build_index(cases_dir)

    ops_by_module: dict[str, list] = defaultdict(list)
    edges_by_module: dict[str, list] = defaultdict(list)

    for raw_op in raw_ops:
        if not (raw_op.get("id") or raw_op.get("function")):
            continue
        op = operation_to_node(raw_op)
        # 推导模块：用 case_file 原始路径（resolve 前）
        raw_case_file = raw_op.get("case_file", "")
        module = _infer_module(raw_case_file, cases_dir)
        ops_by_module[module].append(op)

        if op["from"] and op["to"]:
            edges_by_module[module].append({
                "type": "TRANSITION",
                "src": op["from"],
                "dst": op["to"],
                "attrs": {"action": op["intent"], "weight": 0.6},
                "status": "candidate",
                "evidence": [op["case_file"]] if op["case_file"] else [],
            })

    return dict(ops_by_module), dict(edges_by_module)


def _merge_edges(existing: list, new_edges: list) -> tuple[list, int]:
    """按 (type,src,dst) 合并; 已存在则累加 evidence, 不降级已 active 的边。"""
    index = {(e.get("type"), e.get("src"), e.get("dst")): e for e in existing}
    added = 0
    for ne in new_edges:
        key = (ne["type"], ne["src"], ne["dst"])
        if key in index:
            cur = index[key]
            seen = set(cur.get("evidence", []))
            for ev in ne.get("evidence", []):
                if ev and ev not in seen:
                    cur.setdefault("evidence", []).append(ev)
                    seen.add(ev)
        else:
            index[key] = ne
            existing.append(ne)
            added += 1
    return existing, added


def _write_jsonl(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
        + ("\n" if rows else ""),
        encoding="utf-8",
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="把 case @operation 分模块同步进 specs 图谱")
    parser.add_argument("--cases-dir", default=str(PROJECT_ROOT / "outputs" / "test_cases"))
    parser.add_argument("--specs-root", default=None, help="默认 outputs/specs")
    parser.add_argument("--module", default=None,
                        help="只同步指定模块（多次传 --module 或逗号分隔）；默认同步全部")
    parser.add_argument("--apply", action="store_true", help="真正落盘 (默认 dry-run)")
    args = parser.parse_args(argv)

    cases_dir = Path(args.cases_dir)
    specs_root = Path(args.specs_root) if args.specs_root else default_specs_root()

    # 解析 --module 过滤
    filter_modules: set[str] | None = None
    if args.module:
        filter_modules = {m.strip() for m in args.module.split(",") if m.strip()}

    ops_by_module, edges_by_module = build_payload(cases_dir)

    # 应用模块过滤
    if filter_modules:
        ops_by_module = {m: v for m, v in ops_by_module.items() if m in filter_modules}
        edges_by_module = {m: v for m, v in edges_by_module.items() if m in filter_modules}

    all_modules = sorted(set(list(ops_by_module.keys()) + list(edges_by_module.keys())))

    print(f"[scan]  cases_dir  = {cases_dir}")
    print(f"[scan]  specs_root = {specs_root}")
    total_ops = sum(len(v) for v in ops_by_module.values())
    total_edges = sum(len(v) for v in edges_by_module.values())
    print(f"[parse] operations = {total_ops}，分布在 {len(all_modules)} 个模块: {all_modules}")
    print(f"[derive] candidate TRANSITION 边 = {total_edges}")

    if not args.apply:
        print("\n(dry-run) 未写盘。将写入以下文件（确认后追加 --apply）:")
        for module in all_modules:
            ops_file = specs_root / module / "operations.jsonl"
            edges_file = specs_root / module / "edges.jsonl"
            print(f"  [{module}]  {len(ops_by_module.get(module, []))} ops -> {ops_file}")
            print(f"  [{module}]  {len(edges_by_module.get(module, []))} edges -> {edges_file}")
        return 0

    # 安全检查 + 落盘
    for module in all_modules:
        ops_file = specs_root / module / "operations.jsonl"
        edges_file = specs_root / module / "edges.jsonl"
        for f in (ops_file, edges_file):
            if not _safe_within(f, specs_root):
                print(f"[abort] 拒绝写入 specs 目录之外: {f}", file=sys.stderr)
                return 2

        # operations: 直接全量重写本模块（分模块后无跨模块冲突）
        ops = ops_by_module.get(module, [])
        _write_jsonl(ops_file, ops)

        # edges: 与已有边合并（保留 active 手工边）
        repo = SpecRepository.for_modules([module], root=specs_root)
        existing_module_edges = [
            e for e in repo.load_edges() if e.get("_module") == module or True
        ]
        # 只取本模块 edges 文件内容（不经聚合）
        from outputs.vigil_core.spec.repository import _iter_jsonl
        existing_edges = list(_iter_jsonl(edges_file))
        merged_edges, added = _merge_edges(existing_edges, edges_by_module.get(module, []))
        _write_jsonl(edges_file, merged_edges)

        print(f"[applied] [{module}] {len(ops)} ops -> {ops_file}")
        print(f"[applied] [{module}] {len(merged_edges)} edges (新增 {added}) -> {edges_file}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
