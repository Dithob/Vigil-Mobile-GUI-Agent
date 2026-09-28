#!/usr/bin/env python3
"""spec_check.py — specs 知识图谱健康检查 & 缓存管理工具.

子命令:
    check    [默认] 全面检查 specs 有效性，输出问题报告
    build           构建（或命中已有）pickle 缓存
    rebuild         强制重建 pickle 缓存（无论是否已有缓存）
    cache-info      显示当前缓存状态（是否存在、构建时间、指纹等）
    scaffold        为 test_cases 下所有模块在 specs/ 中建立空骨架目录

用法示例:
    # 全面检查并输出文本报告
    PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/spec_check.py check

    # 检查后输出 JSON 报告
    PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/spec_check.py check --format json

    # 预热缓存（specs 有变更才重建，否则直接命中）
    PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/spec_check.py build

    # 强制重建缓存
    PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/spec_check.py rebuild

    # 查看缓存状态
    PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/spec_check.py cache-info

    # 为所有 test_cases 模块自动建 specs 骨架（新增）
    PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/spec_check.py scaffold

检查项目:
    [文件层]
      F01  YAML/JSONL 语法合法性
      F02  必填字段完整性 (id / type / status)
      F03  status 合法性 (active/candidate/deprecated)
    [图层]
      G01  边端点节点存在性 (引用了不存在的 page/component id)
      G02  HAS_COMPONENT 双向一致性 (page.components ↔ component.pages)
      G03  孤立节点检测 (无任何边连接)
      G04  TRANSITION 自环检测
      G05  悬空 Pitfall (APPLIES_TO 目标不存在)
      G06  stub 节点检测 (被边引用但无 spec 文件)
    [质量层]
      Q01  缺少 stable_anchors 的 active Page
      Q02  缺少 aliases 的 active Page (影响 find --text 命中)
      Q03  candidate 节点占比过高警告
      Q04  重复 id 检测 (同类型节点 id 重复)
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


# ── 路径引导 ─────────────────────────────────────────────────────────────────

def _bootstrap_path() -> None:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "outputs" / "__init__.py").exists():
            if str(parent) not in sys.path:
                sys.path.insert(0, str(parent))
            return


_bootstrap_path()

from outputs.vigil_core.spec import (  # noqa: E402
    SpecGraph, SpecRepository,
    Node, Edge, NodeType, EdgeType,
)
from outputs.vigil_core.spec.graph import (  # noqa: E402
    _CACHE_FILENAME, _CACHE_VERSION, _specs_fingerprint,
)
from outputs.vigil_core.spec.repository import _load_structured, _iter_jsonl  # noqa: E402

try:
    import yaml  # type: ignore
    _HAS_YAML = True
except ImportError:
    _HAS_YAML = False


# ── 数据结构 ──────────────────────────────────────────────────────────────────

LEVEL_ERROR = "ERROR"
LEVEL_WARN  = "WARN"
LEVEL_INFO  = "INFO"


@dataclass
class Issue:
    code: str           # 如 F01, G01 …
    level: str          # ERROR / WARN / INFO
    message: str
    file: str = ""      # 关联文件（相对 specs 根）
    node_id: str = ""   # 关联节点 id

    def to_dict(self) -> dict:
        return {
            "code": self.code, "level": self.level,
            "message": self.message, "file": self.file, "node_id": self.node_id,
        }


@dataclass
class CheckReport:
    specs_root: str
    issues: List[Issue] = field(default_factory=list)
    stats: Dict[str, Any] = field(default_factory=dict)
    elapsed_s: float = 0.0

    @property
    def errors(self) -> List[Issue]:
        return [i for i in self.issues if i.level == LEVEL_ERROR]

    @property
    def warnings(self) -> List[Issue]:
        return [i for i in self.issues if i.level == LEVEL_WARN]

    def add(self, code: str, level: str, message: str,
            file: str = "", node_id: str = "") -> None:
        self.issues.append(Issue(code=code, level=level,
                                  message=message, file=file, node_id=node_id))

    def to_dict(self) -> dict:
        return {
            "specs_root": self.specs_root,
            "elapsed_s": round(self.elapsed_s, 3),
            "stats": self.stats,
            "summary": {
                "total": len(self.issues),
                "errors": len(self.errors),
                "warnings": len(self.warnings),
            },
            "issues": [i.to_dict() for i in self.issues],
        }


# ── 文件层检查 ────────────────────────────────────────────────────────────────

def _check_yaml_file(path: Path, rel: str, report: CheckReport) -> Optional[dict]:
    """加载 YAML/JSON 文件，记录语法错误，返回 dict 或 None。"""
    try:
        data = _load_structured(path)
    except Exception as e:
        report.add("F01", LEVEL_ERROR, f"语法错误: {e}", file=rel)
        return None
    if not isinstance(data, dict):
        report.add("F01", LEVEL_ERROR, f"根节点非 dict，实际为 {type(data).__name__}", file=rel)
        return None
    return data


def _check_jsonl_file(path: Path, rel: str, report: CheckReport) -> List[dict]:
    """加载 JSONL 文件，记录损坏行，返回解析成功的条目列表。"""
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    result: List[dict] = []
    for lineno, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                result.append(obj)
            else:
                report.add("F01", LEVEL_WARN,
                            f"第 {lineno} 行不是 JSON Object", file=rel)
        except json.JSONDecodeError as e:
            report.add("F01", LEVEL_ERROR,
                        f"第 {lineno} 行 JSON 解析失败: {e}", file=rel)
    return result


_VALID_STATUSES = {"active", "candidate", "deprecated"}
_VALID_EDGE_TYPES = set(EdgeType.ALL)
_VALID_NODE_TYPES = set(NodeType.ALL)


def _check_node_fields(data: dict, rel: str, report: CheckReport) -> None:
    """F02 必填字段 / F03 status 合法性。"""
    node_id = data.get("id", "")
    if not node_id:
        report.add("F02", LEVEL_ERROR, "缺少必填字段 'id'", file=rel)
    status = data.get("status", "active") or "active"
    if status not in _VALID_STATUSES:
        report.add("F03", LEVEL_ERROR,
                    f"status='{status}' 不合法，应为 active/candidate/deprecated",
                    file=rel, node_id=str(node_id))


def _check_edge_fields(obj: dict, rel: str, lineno_hint: str, report: CheckReport) -> None:
    """F02 边必填字段 / F03 status 合法性。"""
    for field_name in ("type", "src", "dst"):
        if not obj.get(field_name):
            report.add("F02", LEVEL_ERROR,
                        f"边缺少必填字段 '{field_name}' {lineno_hint}", file=rel)
    etype = obj.get("type", "")
    if etype and etype not in _VALID_EDGE_TYPES:
        report.add("F03", LEVEL_WARN,
                    f"边 type='{etype}' 不在已知类型集合中 {lineno_hint}", file=rel)
    status = obj.get("status", "active") or "active"
    if status not in _VALID_STATUSES:
        report.add("F03", LEVEL_ERROR,
                    f"边 status='{status}' 不合法 {lineno_hint}", file=rel)


# ── 图层检查 ──────────────────────────────────────────────────────────────────

def _check_graph(g: SpecGraph, repo: SpecRepository, report: CheckReport) -> None:
    """在已构建的图上执行 G01-G06 检查。"""
    nodes = {n.id: n for n in g.nodes()}
    edges = g.edges()

    # --- G01: 边端点存在性（排除 stub）---
    for e in edges:
        for endpoint_id in (e.src, e.dst):
            n = nodes.get(endpoint_id)
            if n is None:
                report.add("G01", LEVEL_ERROR,
                            f"边 {e.type} {e.src}->{e.dst} 端点 '{endpoint_id}' 不存在",
                            node_id=endpoint_id)
            elif n.attrs.get("_stub"):
                report.add("G06", LEVEL_WARN,
                            f"节点 '{endpoint_id}' 仅为 stub（被边引用但无 spec 文件），"
                            f"边来自 {e.type} {e.src}->{e.dst}",
                            node_id=endpoint_id)

    # --- G02: HAS_COMPONENT 双向一致性 ---
    # page -> component (via HAS_COMPONENT out)
    page_has = {}  # page_id -> set of comp_id
    for e in edges:
        if e.type == EdgeType.HAS_COMPONENT:
            page_has.setdefault(e.src, set()).add(e.dst)

    # component.pages 内联 -> page -> comp
    comp_pages_raw = {}  # comp_id -> set of page_id
    for cid, data in repo.load_components().items():
        pages_field = data.get("pages") or []
        if not isinstance(pages_field, list):
            pages_field = [pages_field]
        comp_pages_raw[cid] = {p if isinstance(p, str) else p.get("id")
                                for p in pages_field if p}

    for comp_id, page_ids in comp_pages_raw.items():
        for pid in page_ids:
            if pid and comp_id not in page_has.get(pid, set()):
                report.add("G02", LEVEL_WARN,
                            f"component '{comp_id}' 的 pages 字段列出了 '{pid}'，"
                            f"但该 page 的 components 字段未包含此组件（双向不一致）",
                            node_id=comp_id)

    # --- G03: 孤立节点 ---
    connected: set = set()
    for e in edges:
        connected.add(e.src)
        connected.add(e.dst)
    for nid, n in nodes.items():
        if n.attrs.get("_stub"):
            continue
        if nid not in connected:
            report.add("G03", LEVEL_WARN,
                        f"节点 '{nid}'（{n.type}）无任何边连接（孤立节点）",
                        node_id=nid)

    # --- G04: TRANSITION 自环 ---
    for e in edges:
        if e.type == EdgeType.TRANSITION and e.src == e.dst:
            report.add("G04", LEVEL_WARN,
                        f"TRANSITION 自环: {e.src} -> {e.dst}",
                        node_id=e.src)

    # --- G05: 悬空 Pitfall (APPLIES_TO 目标不存在且非 stub) ---
    for e in edges:
        if e.type == EdgeType.APPLIES_TO:
            target = nodes.get(e.dst)
            if target is None:
                report.add("G05", LEVEL_ERROR,
                            f"Pitfall '{e.src}' 的 APPLIES_TO 目标 '{e.dst}' 不存在",
                            node_id=e.src)


# ── 质量层检查 ────────────────────────────────────────────────────────────────

def _check_quality(g: SpecGraph, report: CheckReport) -> None:
    """Q01-Q04 质量层检查。"""
    nodes = g.nodes()
    page_nodes = [n for n in nodes if n.type == NodeType.PAGE and not n.attrs.get("_stub")]
    active_pages = [n for n in page_nodes if n.status == "active"]
    candidate_nodes = [n for n in nodes if n.status == "candidate"
                       and not n.attrs.get("_stub")]

    # Q01: active Page 无 stable_anchors
    for n in active_pages:
        anchors = n.attrs.get("stable_anchors") or []
        if not anchors:
            report.add("Q01", LEVEL_WARN,
                        f"active Page '{n.id}' 缺少 stable_anchors（至少 2 个建议）",
                        node_id=n.id)
        elif len(anchors) < 2:
            report.add("Q01", LEVEL_WARN,
                        f"active Page '{n.id}' 的 stable_anchors 仅 {len(anchors)} 个（建议 ≥ 2）",
                        node_id=n.id)

    # Q02: active Page 无 aliases
    for n in active_pages:
        aliases = n.attrs.get("aliases") or []
        if not aliases:
            report.add("Q02", LEVEL_WARN,
                        f"active Page '{n.id}' 缺少 aliases（影响 spec_query find --text 命中）",
                        node_id=n.id)

    # Q03: candidate 占比
    total_non_stub = [n for n in nodes if not n.attrs.get("_stub")]
    if total_non_stub:
        cand_ratio = len(candidate_nodes) / len(total_non_stub)
        if cand_ratio > 0.5:
            report.add("Q03", LEVEL_WARN,
                        f"candidate 节点占比 {cand_ratio:.0%}（{len(candidate_nodes)}/{len(total_non_stub)}），"
                        "建议 review 并升级为 active 或清理")

    # Q04: 重复 id
    from collections import Counter
    id_counter: Counter = Counter()
    for n in nodes:
        if not n.attrs.get("_stub"):
            id_counter[n.id] += 1
    for nid, cnt in id_counter.items():
        if cnt > 1:
            report.add("Q04", LEVEL_ERROR,
                        f"节点 id '{nid}' 在图中出现 {cnt} 次（可能来自不同类型文件的 id 冲突）",
                        node_id=nid)


# ── 主检查入口 ────────────────────────────────────────────────────────────────

def run_check(specs_root: Optional[str] = None) -> CheckReport:
    """执行全面检查，返回 CheckReport。"""
    t0 = time.monotonic()

    if specs_root:
        repo = SpecRepository(root=Path(specs_root))
    else:
        repo = SpecRepository.from_default()

    report = CheckReport(specs_root=str(repo.root))

    root = repo.root
    if not root.exists():
        report.add("F01", LEVEL_ERROR, f"specs 目录不存在: {root}")
        report.elapsed_s = time.monotonic() - t0
        return report

    # --- 文件层检查 ---

    # pages/
    page_ids_seen: set = set()
    pages_dir = root / "pages"
    if pages_dir.exists():
        for f in sorted(pages_dir.iterdir()):
            if not f.is_file() or f.suffix not in (".yaml", ".yml", ".json"):
                continue
            rel = str(f.relative_to(root))
            data = _check_yaml_file(f, rel, report)
            if data is None:
                continue
            _check_node_fields(data, rel, report)
            pid = data.get("id", "")
            if pid:
                if pid in page_ids_seen:
                    report.add("Q04", LEVEL_ERROR,
                                f"Page id '{pid}' 重复出现", file=rel, node_id=pid)
                page_ids_seen.add(pid)
    else:
        report.add("F01", LEVEL_WARN, "未找到 pages/ 目录")

    # components/
    comp_ids_seen: set = set()
    comps_dir = root / "components"
    if comps_dir.exists():
        for f in sorted(comps_dir.iterdir()):
            if not f.is_file() or f.suffix not in (".yaml", ".yml", ".json"):
                continue
            rel = str(f.relative_to(root))
            data = _check_yaml_file(f, rel, report)
            if data is None:
                continue
            _check_node_fields(data, rel, report)
            cid = data.get("id", "")
            if cid:
                if cid in comp_ids_seen:
                    report.add("Q04", LEVEL_ERROR,
                                f"Component id '{cid}' 重复出现", file=rel, node_id=cid)
                comp_ids_seen.add(cid)

    # edges.jsonl
    edges_path = root / "edges.jsonl"
    edges_data = _check_jsonl_file(edges_path, "edges.jsonl", report)
    for i, obj in enumerate(edges_data):
        _check_edge_fields(obj, "edges.jsonl", f"(条目#{i+1})", report)

    # operations.jsonl
    ops_path = root / "operations.jsonl"
    ops_data = _check_jsonl_file(ops_path, "operations.jsonl", report)
    for i, obj in enumerate(ops_data):
        if not obj.get("id"):
            report.add("F02", LEVEL_WARN,
                        f"operations.jsonl 第 {i+1} 条缺少 'id'", file="operations.jsonl")

    # cookbooks/
    cb_dir = root / "cookbooks"
    if cb_dir.exists():
        for f in sorted(cb_dir.rglob("*.jsonl")):
            rel = str(f.relative_to(root))
            entries = _check_jsonl_file(f, rel, report)
            for i, obj in enumerate(entries):
                if not obj.get("id"):
                    report.add("F02", LEVEL_WARN,
                                f"第 {i+1} 条缺少 'id'", file=rel)
                status = obj.get("status", "active") or "active"
                if status not in _VALID_STATUSES:
                    report.add("F03", LEVEL_ERROR,
                                f"第 {i+1} 条 status='{status}' 不合法", file=rel)

    # --- 构建图层检查 ---
    try:
        g = SpecGraph.build(repo)
    except Exception as e:
        report.add("G01", LEVEL_ERROR, f"图构建失败: {e}")
        report.elapsed_s = time.monotonic() - t0
        return report

    _check_graph(g, repo, report)
    _check_quality(g, report)

    # --- 收集统计 ---
    graph_stats = g.stats()
    report.stats = {
        "pages_files": len(page_ids_seen),
        "components_files": len(comp_ids_seen),
        "edges_jsonl": len(edges_data),
        "operations_jsonl": len(ops_data),
        **{f"graph_{k}": v for k, v in graph_stats.items()},
    }

    report.elapsed_s = time.monotonic() - t0
    return report


# ── 缓存管理 ──────────────────────────────────────────────────────────────────

def cmd_build(args) -> int:
    """预热缓存（有变更才重建）。"""
    repo = SpecRepository(root=Path(args.specs_root)) if args.specs_root else SpecRepository.from_default()
    cache_path = repo.root.parent / _CACHE_FILENAME

    t0 = time.monotonic()
    fingerprint = _specs_fingerprint(repo.root)

    # 检查是否已命中
    hit = False
    if cache_path.exists():
        try:
            with open(cache_path, "rb") as f:
                cached = pickle.load(f)
            if (cached.get("version") == _CACHE_VERSION
                    and cached.get("fingerprint") == fingerprint):
                hit = True
        except Exception:
            pass

    if hit:
        built_at = time.strftime(
            "%Y-%m-%d %H:%M:%S",
            time.localtime(cached.get("built_at", 0))
        )
        elapsed = time.monotonic() - t0
        print(f"[build] 缓存命中，无需重建。缓存构建于 {built_at}（{elapsed*1000:.0f}ms）")
        print(f"[build] 缓存文件: {cache_path}")
        return 0

    print(f"[build] specs 有变更，开始重建缓存…")
    g = SpecGraph.build_cached(repo, force_rebuild=True)
    elapsed = time.monotonic() - t0
    s = g.stats()
    print(f"[build] 完成: {s['node_total']} 节点，{s['edge_total']} 边，耗时 {elapsed*1000:.0f}ms")
    print(f"[build] 缓存文件: {cache_path}")
    return 0


def cmd_rebuild(args) -> int:
    """强制重建缓存。"""
    repo = SpecRepository(root=Path(args.specs_root)) if args.specs_root else SpecRepository.from_default()
    cache_path = repo.root.parent / _CACHE_FILENAME

    print(f"[rebuild] 强制重建缓存…")
    t0 = time.monotonic()
    g = SpecGraph.build_cached(repo, force_rebuild=True)
    elapsed = time.monotonic() - t0
    s = g.stats()
    print(f"[rebuild] 完成: {s['node_total']} 节点，{s['edge_total']} 边，耗时 {elapsed*1000:.0f}ms")
    print(f"[rebuild] 缓存文件: {cache_path}")
    return 0


def cmd_cache_info(args) -> int:
    """显示当前缓存状态。"""
    repo = SpecRepository(root=Path(args.specs_root)) if args.specs_root else SpecRepository.from_default()
    cache_path = repo.root.parent / _CACHE_FILENAME
    current_fp = _specs_fingerprint(repo.root)

    print(f"specs 目录    : {repo.root}")
    print(f"缓存文件      : {cache_path}")
    print(f"当前指纹      : {current_fp}")

    if not cache_path.exists():
        print("缓存状态      : 不存在（首次查询时自动创建）")
        return 0

    try:
        with open(cache_path, "rb") as f:
            cached = pickle.load(f)
    except Exception as e:
        print(f"缓存状态      : 损坏（{e}）")
        return 1

    cached_fp = cached.get("fingerprint", "N/A")
    cached_ver = cached.get("version", "N/A")
    built_at = time.strftime(
        "%Y-%m-%d %H:%M:%S",
        time.localtime(cached.get("built_at", 0))
    ) if cached.get("built_at") else "N/A"
    size_kb = cache_path.stat().st_size / 1024

    fp_match = "✓ 一致（有效）" if cached_fp == current_fp else "✗ 不一致（specs 已变更，下次查询自动重建）"
    ver_ok = "✓" if cached_ver == _CACHE_VERSION else f"✗（期望 {_CACHE_VERSION}，实际 {cached_ver}，将强制重建）"

    print(f"缓存构建时间  : {built_at}")
    print(f"缓存版本      : {cached_ver} {ver_ok}")
    print(f"缓存大小      : {size_kb:.1f} KB")
    print(f"指纹对比      : {fp_match}")

    if isinstance(cached.get("graph"), SpecGraph):
        g = cached["graph"]
        s = g.stats()
        print(f"图规模        : {s['node_total']} 节点，{s['edge_total']} 边")
        for ntype, cnt in sorted(s.get("nodes", {}).items()):
            print(f"  {ntype:<12}: {cnt}")
    return 0


# ── check 命令 ────────────────────────────────────────────────────────────────

def cmd_check(args) -> int:
    report = run_check(specs_root=args.specs_root)

    if args.format == "json":
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        return 1 if report.errors else 0

    # text 格式
    _print_text_report(report)
    return 1 if report.errors else 0


def _print_text_report(report: CheckReport) -> None:
    print("=" * 60)
    print(f"specs_check — specs 健康报告")
    print(f"specs 目录: {report.specs_root}")
    print(f"耗时: {report.elapsed_s*1000:.0f}ms")
    print("=" * 60)

    if report.stats:
        print("\n[ 统计 ]")
        for k, v in report.stats.items():
            print(f"  {k:<30}: {v}")

    errors = report.errors
    warnings = report.warnings

    if not report.issues:
        print("\n✓ 未发现任何问题")
        return

    if errors:
        print(f"\n[ ERROR × {len(errors)} ]")
        for issue in errors:
            loc = f" [{issue.file}]" if issue.file else ""
            nid = f" node={issue.node_id}" if issue.node_id else ""
            print(f"  {issue.code}{loc}{nid}")
            print(f"    {issue.message}")

    if warnings:
        print(f"\n[ WARN × {len(warnings)} ]")
        for issue in warnings:
            loc = f" [{issue.file}]" if issue.file else ""
            nid = f" node={issue.node_id}" if issue.node_id else ""
            print(f"  {issue.code}{loc}{nid}")
            print(f"    {issue.message}")

    print("\n[ 总结 ]")
    print(f"  ERROR: {len(errors)}  WARN: {len(warnings)}")
    if errors:
        print("  ✗ 存在 ERROR，请修复后再使用 spec_query 查询")
    else:
        print("  ✓ 无 ERROR（存在 WARN 不影响查询，但建议修复）")


# ── scaffold：为 test_cases 模块建空骨架 ─────────────────────────────────────

# 模块骨架中需要的空 JSONL 文件（内容为空数组占位）
_SCAFFOLD_JSONL = ("edges.jsonl", "operations.jsonl", "cookbooks/global.jsonl")

# 骨架中需要保证存在的空目录（以 .gitkeep 占位）
_SCAFFOLD_DIRS = ("pages", "components", "assets/templates", "cookbooks/pages", "cookbooks/components")

# 不应被识别为"模块"的 specs 顶层文件/目录
_NON_MODULE_NAMES = {"_common", "SCHEMA.md", "index.md"}


def _scaffold_module(module_dir: Path, module_name: str, *, dry_run: bool = False) -> list[str]:
    """在 module_dir 下创建标准骨架，已存在内容不覆盖。返回操作日志列表。"""
    actions: list[str] = []

    # 1. 空目录（.gitkeep）
    for sub in _SCAFFOLD_DIRS:
        d = module_dir / sub
        if not d.exists():
            if not dry_run:
                d.mkdir(parents=True, exist_ok=True)
                (d / ".gitkeep").touch()
            actions.append(f"  mkdir  {module_dir.name}/{sub}/")
        else:
            # 确保 .gitkeep 存在（若目录已空）
            gk = d / ".gitkeep"
            if not any(d.iterdir()) and not gk.exists():
                if not dry_run:
                    gk.touch()
                actions.append(f"  touch  {module_dir.name}/{sub}/.gitkeep")

    # 2. 空 JSONL 文件
    for rel in _SCAFFOLD_JSONL:
        f = module_dir / rel
        if not f.exists():
            if not dry_run:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("", encoding="utf-8")
            actions.append(f"  touch  {module_dir.name}/{rel}")

    # 3. index.md（每模块一份）
    idx = module_dir / "index.md"
    if not idx.exists():
        content = f"# specs/{module_name}\n\n> 模块：`{module_name}`  对应 `test_cases/{module_name}/`\n\n## 节点清单\n\n_（尚无内容，编写用例后由 spec_review / spec_sync 自动填充）_\n"
        if not dry_run:
            idx.write_text(content, encoding="utf-8")
        actions.append(f"  write  {module_dir.name}/index.md")

    return actions


def cmd_scaffold(args) -> int:
    """为 test_cases 下所有模块在 specs/ 中建空骨架目录（含 _common）。"""
    from outputs.vigil_core.spec.repository import default_specs_root

    specs_root = Path(args.specs_root) if args.specs_root else default_specs_root()
    cases_root = Path(args.cases_dir)
    dry_run = args.dry_run

    if not cases_root.exists():
        print(f"[scaffold] [abort] test_cases 目录不存在: {cases_root}", file=sys.stderr)
        return 2

    # 扫描 test_cases 下直接子目录作为模块列表
    modules = sorted(
        d.name for d in cases_root.iterdir()
        if d.is_dir() and not d.name.startswith(".")
    )

    if dry_run:
        print(f"[scaffold] [dry-run] specs_root={specs_root}")
        print(f"[scaffold] [dry-run] cases_root={cases_root}")
        print(f"[scaffold] 将处理模块: {', '.join(modules + ['_common'])}")
    else:
        print(f"[scaffold] specs_root={specs_root}")
        print(f"[scaffold] cases_root={cases_root}")

    total_actions = 0

    # 先保证 _common 存在
    all_module_names = ["_common"] + modules
    for module_name in all_module_names:
        module_dir = specs_root / module_name
        if not dry_run:
            module_dir.mkdir(parents=True, exist_ok=True)
        acts = _scaffold_module(module_dir, module_name, dry_run=dry_run)
        if acts:
            print(f"[scaffold] {module_name}/  ({len(acts)} 项操作{'（dry-run）' if dry_run else ''})")
            for a in acts:
                print(a)
            total_actions += len(acts)
        else:
            print(f"[scaffold] {module_name}/  已完整，跳过")

    # 更新 specs/index.md 顶层目录树
    idx_path = specs_root / "index.md"
    if idx_path.exists():
        existing_text = idx_path.read_text(encoding="utf-8")
        # 简单检测：有新模块未出现在 index 中则提示
        missing = [m for m in modules if m not in existing_text and m != "_common"]
        if missing:
            print(f"\n[scaffold] 提示：以下模块尚未出现在 specs/index.md 中，请手动补充：")
            for m in missing:
                print(f"  - specs/{m}/")

    if dry_run:
        print(f"\n[scaffold] dry-run 完成，共 {total_actions} 项操作待执行。去掉 --dry-run 后实际创建。")
    else:
        print(f"\n[scaffold] 完成，共执行 {total_actions} 项操作。")
    return 0


# ── CLI 入口 ──────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--specs-root", default=None,
                        help="自定义 specs 目录（默认 outputs/specs）")

    p = argparse.ArgumentParser(
        description="specs 知识图谱健康检查 & 缓存管理工具",
        parents=[common],
    )
    sub = p.add_subparsers(dest="cmd")
    sub.required = False  # 默认执行 check

    # check
    pc = sub.add_parser("check", help="全面检查 specs 有效性", parents=[common])
    pc.add_argument("--format", choices=["text", "json"], default="text")
    pc.set_defaults(func=cmd_check)

    # build
    pb = sub.add_parser("build", help="预热缓存（有变更才重建）", parents=[common])
    pb.set_defaults(func=cmd_build)

    # rebuild
    pr = sub.add_parser("rebuild", help="强制重建缓存", parents=[common])
    pr.set_defaults(func=cmd_rebuild)

    # cache-info
    pi = sub.add_parser("cache-info", help="显示缓存状态", parents=[common])
    pi.set_defaults(func=cmd_cache_info)

    # scaffold
    PROJECT_ROOT_FALLBACK = Path(__file__).resolve().parents[4]
    default_cases = str(PROJECT_ROOT_FALLBACK / "outputs" / "test_cases")
    ps = sub.add_parser("scaffold", help="为 test_cases 下所有模块建 specs 骨架目录", parents=[common])
    ps.add_argument("--cases-dir", default=default_cases,
                    help="test_cases 根目录（默认自动推导）")
    ps.add_argument("--dry-run", action="store_true",
                    help="只打印将执行的操作，不实际创建文件")
    ps.set_defaults(func=cmd_scaffold)

    return p


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        # 默认执行 check --format text
        args.format = "text"
        args.specs_root = None
        args.func = cmd_check
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
