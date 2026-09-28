#!/usr/bin/env python3
"""scan_common_candidates.py: 公共方法候选扫描器.

核心职责:
    ① --scan       : AST 遍历 case.py → 三道闸打标签 → 写 _candidates.jsonl
    ② --build-index: 为每个 domain 构建 BM25 索引 _bm25_index.json (gitignored)
    ③ --verify     : 校验 helpers.py module-level import 可加载 + 元数据合规
    ④ --suggest-vocab    : 自动建议 vocab.yaml 新词条 / stopwords (df > 30%)
    ⑤ --suggest-userdict : 从 knowledge/ 抽取业务专名建议

设计依据: .workbuddy/skills/vigil-knowledge-curation/SKILL.md §4.2

安全契约:
    - 机器只产出 _candidates.jsonl / _bm25_index.json / *_suggestions.* 等元数据
    - 绝不修改 case.py / helpers.py / vocab.yaml / jieba_userdict.txt
    - --verify 失败时 exit code != 0, 但不修改任何文件
"""
from __future__ import annotations

import argparse
import ast
import builtins
import hashlib
import importlib
import importlib.util
import io
import json
import re
import sys
import time
import warnings
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

# 被扫描的 case.py 中可能有 invalid escape sequence (如 "\d" 应写成 r"\d") 触发
# SyntaxWarning, 与本扫描工具无关, 静默掉避免输出污染.
warnings.filterwarnings("ignore", category=SyntaxWarning)

# ── 路径常量 ─────────────────────────────────────────────────────────
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[3]  # .workbuddy/skills/vigil-script-authoring/scripts -> project root
sys.path.insert(0, str(SCRIPT_DIR))  # 让 _tokenize / _bm25 可被相对加载

# 让脚本在子进程中也能找到项目根
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

CASES_ROOT = PROJECT_ROOT / "outputs" / "test_cases"
GLOBAL_COMMON = CASES_ROOT / "_common"
VOCAB_PATH = GLOBAL_COMMON / "vocab.yaml"
USERDICT_PATH = GLOBAL_COMMON / "jieba_userdict.txt"

# ── _tokenize / _bm25 动态加载（文件名带下划线，常规 import 失败）──────
def _load_module(filename: str):
    p = SCRIPT_DIR / filename
    spec = importlib.util.spec_from_file_location(filename.rstrip(".py"), p)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


_tok = _load_module("_tokenize.py")
_bm25 = _load_module("_bm25.py")

# ── 扫描排除规则 ─────────────────────────────────────────────────────
EXCLUDE_FN_PREFIXES: Tuple[str, ...] = (
    "_step", "_s1", "_s2", "_s3", "_s4", "_s5", "_s6", "_s7", "_e",
    "_ensure_case_meta", "_assert_logged_in",  # 已迁全局 _common.lifecycle
)
MIN_BODY_LINES = 4  # 太短的 helper 不视为候选

# ── 三道闸门门槛 ─────────────────────────────────────────────────────
GATE1_MAIN_RATIO = 0.6  # 同名函数主版本占比阈值; < 阈值 → red

# ── status 语义说明 (写入 jsonl 头, AI 无上下文也能理解) ────────────────
STATUS_DESC = {
    "green":  "🟢 可原样沉淀: hash 主版本占比>=60% + 外部依赖全部可解析 + 无 case 私有 schema",
    "yellow": "🟡 参数化后可沉淀: 含 case 私有常量(如 ANCHOR 正则) 或缺 import (如 _time), 修复后即可",
    "orange": "🟠 需重构后才沉淀: 依赖其他 case 私有 helper, 必须先沉淀依赖或内联",
    "red":    "🔴 不建议沉淀: 同名函数实现分歧大(<60%) 或含 case 私有 schema URL / 写死坐标",
}
STATUS_ORDER = {"green": 0, "yellow": 1, "orange": 2, "red": 3, "adopted": -1}

# 内置 + 框架公认可解析的全局名（用于判定 free var）
FRAMEWORK_GLOBALS = {
    "ctx", "logger", "find", "wait", "layout", "click_target", "ct",
    "assertions", "perception", "canvas", "ocr", "template", "startup",
    "lifecycle", "popups", "anchors", "WS", "WS_XML",
    # 常用 stdlib
    "re", "math", "time", "json", "os", "sys", "pathlib", "Path",
    "Counter", "defaultdict", "List", "Dict", "Optional", "Tuple", "Any",
    "ExpectFailed", "Element", "ElemHit",
}
BUILTIN_NAMES = set(dir(builtins))


# ── AST 工具 ────────────────────────────────────────────────────────
def _func_body_norm(src_lines: List[str], start: int, end: int) -> str:
    """归一化函数体（去注释/docstring/空白）用于 hash."""
    body = "\n".join(src_lines[start - 1:end])
    body = re.sub(r'"""[\s\S]*?"""', "", body)
    body = re.sub(r"'''[\s\S]*?'''", "", body)
    body = re.sub(r"#.*", "", body)
    body = re.sub(r"^\s*def\s+\w+\([^)]*\)[^:]*:", "", body, count=1)
    body = re.sub(r"\s+", " ", body).strip()
    return body


def _func_hash(body_norm: str) -> str:
    return hashlib.sha1(body_norm.encode("utf-8")).hexdigest()[:10]


def _module_defined_names(tree: ast.Module) -> Set[str]:
    """收集模块级顶层定义的名字（用于判定 free var 是否本文件可解析）."""
    names: Set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
        elif isinstance(node, ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    names.add(t.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                names.add(a.asname or a.name)
        elif isinstance(node, ast.Import):
            for a in node.names:
                names.add((a.asname or a.name).split(".")[0])
    return names


def _free_vars(node: ast.FunctionDef) -> Set[str]:
    """函数内引用的 Name，但不是局部参数/赋值/builtins."""
    local = {a.arg for a in node.args.args}
    if node.args.kwarg: local.add(node.args.kwarg.arg)
    if node.args.vararg: local.add(node.args.vararg.arg)
    for a in node.args.kwonlyargs: local.add(a.arg)

    for sub in ast.walk(node):
        if isinstance(sub, ast.Assign):
            for t in sub.targets:
                if isinstance(t, ast.Name):
                    local.add(t.id)
                elif isinstance(t, (ast.Tuple, ast.List)):
                    for e in t.elts:
                        if isinstance(e, ast.Name):
                            local.add(e.id)
        elif isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
            local.add(sub.target.id)
        elif isinstance(sub, ast.For) and isinstance(sub.target, ast.Name):
            local.add(sub.target.id)
        elif isinstance(sub, (ast.AugAssign,)) and isinstance(sub.target, ast.Name):
            local.add(sub.target.id)
        elif isinstance(sub, ast.NamedExpr) and isinstance(sub.target, ast.Name):
            local.add(sub.target.id)
        elif isinstance(sub, ast.comprehension):
            if isinstance(sub.target, ast.Name):
                local.add(sub.target.id)
        elif isinstance(sub, ast.ExceptHandler) and sub.name:
            local.add(sub.name)
        elif isinstance(sub, ast.Lambda):
            for a in sub.args.args:
                local.add(a.arg)

    free: Set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
            if sub.id not in local and sub.id not in BUILTIN_NAMES:
                free.add(sub.id)
    return free


def _is_private_constant(name: str) -> bool:
    """判定一个 free var 是否像 case 私有的大写常量（PATTERN/ANCHOR/SCHEMA 等）."""
    return bool(re.match(r"^[A-Z][A-Z0-9_]+$", name))


def _is_excluded(fn_name: str) -> bool:
    return fn_name.startswith(EXCLUDE_FN_PREFIXES)


# ── 三道闸门 ────────────────────────────────────────────────────────
def _classify_status(
    *,
    hash_main_ratio: float,
    unresolved_external: Set[str],
    private_constants: Set[str],
    private_helpers: Set[str],
    has_private_schema: bool,
) -> Tuple[str, List[str]]:
    """综合三道闸返回 (status, issues).

    status: green / yellow / orange / red
    """
    issues: List[str] = []

    # 闸 1: hash 唯一性
    gate1 = "green"
    if hash_main_ratio < GATE1_MAIN_RATIO:
        gate1 = "red"
        issues.append(
            f"hash-divergent: 主版本占比 {hash_main_ratio:.0%} < {GATE1_MAIN_RATIO:.0%}, 实现分歧大"
        )

    # 闸 2: 外部依赖
    gate2 = "green"
    if private_helpers:
        gate2 = "orange"
        issues.append(f"depends-private-helpers: {sorted(private_helpers)}")
    elif private_constants:
        gate2 = "yellow"
        issues.append(f"depends-private-constants(可参数化): {sorted(private_constants)}")
    elif unresolved_external:
        # 如 _time / e（exception 局部名）等可补 import 类
        gate2 = "yellow"
        issues.append(f"unresolved-names(可补 import): {sorted(unresolved_external)}")

    # 闸 3: 模式纯度
    gate3 = "green"
    if has_private_schema:
        gate3 = "red"
        issues.append("contains-private-schema-or-coord")

    # 综合: 取最严
    rank = {"green": 0, "yellow": 1, "orange": 2, "red": 3}
    chosen = max([gate1, gate2, gate3], key=rank.get)
    return chosen, issues


# ── 主扫描逻辑 ──────────────────────────────────────────────────────
def collect_helpers(domain: Optional[str] = None) -> List[dict]:
    """扫描所有 case.py 收集私有 helper 元信息."""
    out: List[dict] = []
    domains_dir = [CASES_ROOT / domain] if domain else [
        d for d in CASES_ROOT.iterdir()
        if d.is_dir() and not d.name.startswith("_") and not d.name.startswith(".")
    ]

    for ddir in domains_dir:
        if not ddir.exists():
            continue
        dname = ddir.name
        # 同时扫描 Android case.py 和 iOS case_ios.py
        case_files = list(ddir.rglob("case.py")) + list(ddir.rglob("case_ios.py"))
        for case_path in case_files:
            try:
                src = case_path.read_text(encoding="utf-8", errors="ignore")
                src_lines = src.splitlines()
                tree = ast.parse(src)
                module_defined = _module_defined_names(tree)
            except Exception:
                continue

            # 启发式: 函数体含私有 schema URL / 坐标元组
            def _has_private_schema(node_src: str) -> bool:
                return bool(
                    re.search(r"mapapp://", node_src)
                    or re.search(r"\(\s*\d{3,4}\s*,\s*\d{3,4}\s*\)", node_src)  # 像素坐标
                )

            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if _is_excluded(node.name):
                    continue
                if (node.end_lineno or node.lineno) - node.lineno < MIN_BODY_LINES:
                    continue

                body_norm = _func_body_norm(src_lines, node.lineno, node.end_lineno or node.lineno)
                if len(body_norm) < 50:
                    continue
                h = _func_hash(body_norm)

                free = _free_vars(node)
                # 分类
                resolved = (free & module_defined) | (free & FRAMEWORK_GLOBALS)
                unresolved = free - resolved - BUILTIN_NAMES
                private_consts = {n for n in unresolved if _is_private_constant(n)}
                # 私有 helper: 以 _ 开头的非常量名 (排除 _time / _logger 这类常见模块别名)
                private_helpers = {
                    n for n in unresolved
                    if n.startswith("_") and not n.startswith("__")
                    and not _is_private_constant(n)
                    and n not in {"_time", "_logger", "_re", "_json"}
                }
                # unresolved 中剩下的多为可补 import 的内置（_time / _json 等）或漏 import
                unresolved_other = unresolved - private_consts - private_helpers

                # 节选源码（前 300 字符，作 BM25 token 来源）
                try:
                    func_src = ast.unparse(node)[:500]
                except Exception:
                    func_src = body_norm[:500]

                docstring = ast.get_docstring(node) or ""

                out.append({
                    "fn": node.name,
                    "case": str(case_path.relative_to(PROJECT_ROOT)),
                    "case_name": case_path.parent.name,
                    "domain": dname,
                    "lineno": node.lineno,
                    "end_lineno": node.end_lineno or node.lineno,
                    "body_lines": (node.end_lineno or node.lineno) - node.lineno,
                    "hash": h,
                    "body_norm": body_norm[:1000],
                    "func_src": func_src,
                    "docstring": docstring,
                    "free_vars": sorted(free),
                    "private_constants": sorted(private_consts),
                    "private_helpers": sorted(private_helpers),
                    "unresolved_other": sorted(unresolved_other),
                    "has_private_schema": _has_private_schema(func_src),
                })
    return out


def build_candidates(domain: Optional[str] = None) -> Dict[str, List[dict]]:
    """对扫描结果按 domain + fn_name 聚合, 打 status 标签."""
    helpers = collect_helpers(domain)
    by_domain: Dict[str, List[dict]] = defaultdict(list)

    # 按 (domain, fn_name) 聚合
    grouped: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for h in helpers:
        grouped[(h["domain"], h["fn"])].append(h)

    for (dom, fn), instances in grouped.items():
        # 同名函数 hash 分布
        hash_counts = Counter(i["hash"] for i in instances)
        main_hash, main_count = hash_counts.most_common(1)[0]
        main_ratio = main_count / len(instances)
        main_instances = [i for i in instances if i["hash"] == main_hash]

        # 取主版本第一个作为代表
        repr_ = main_instances[0]

        # 三道闸
        status, issues = _classify_status(
            hash_main_ratio=main_ratio,
            unresolved_external=set(repr_["unresolved_other"]),
            private_constants=set(repr_["private_constants"]),
            private_helpers=set(repr_["private_helpers"]),
            has_private_schema=repr_["has_private_schema"],
        )

        # 切分 token: fn_name + docstring + func_src
        text = " ".join([repr_["fn"], repr_["docstring"], repr_["func_src"]])
        tokens = _tok.tokenize(text)

        # 收集所有 case 文件（含不同 hash 的版本）
        all_cases = sorted({i["case"] for i in instances})
        hash_summary = [{"hash": h_, "count": c_} for h_, c_ in hash_counts.most_common()]

        # fix_hint
        fix_hints: List[str] = []
        if repr_["private_constants"]:
            fix_hints.append(
                f"参数化 case 私有常量 {repr_['private_constants']} → 函数参数 / 内部从 ctx/screen 取值"
            )
        if repr_["unresolved_other"]:
            fix_hints.append(
                f"补 import: {repr_['unresolved_other']}（如 _time 实为 import time as _time）"
            )
        if repr_["private_helpers"]:
            fix_hints.append(
                f"依赖私有 helper {repr_['private_helpers']}, 需先沉淀依赖或内联"
            )

        by_domain[dom].append({
            "fn": fn,
            "domain": dom,
            "count": len(instances),
            "status": status,
            "status_desc": STATUS_DESC.get(status, ""),
            "issues": issues,
            "hash_main": main_hash,
            "hash_main_ratio": round(main_ratio, 3),
            "hash_summary": hash_summary,
            "lineno": repr_["lineno"],
            "body_lines": repr_["body_lines"],
            "free_vars": repr_["free_vars"],
            "private_constants": repr_["private_constants"],
            "private_helpers": repr_["private_helpers"],
            "unresolved_other": repr_["unresolved_other"],
            "docstring": repr_["docstring"][:300],
            "snippet": repr_["func_src"][:400],
            "tokens": tokens,
            "cases": all_cases,
            "fix_hints": fix_hints,
            "scan_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })

    return by_domain


# ── 输出 _candidates.jsonl（行级原子操作）─────────────────────────────
def write_candidates_jsonl(by_domain: Dict[str, List[dict]]) -> None:
    """每个 domain 写入自己的 _candidates.jsonl, 一行一条候选.

    格式约定 (供 AI / 人 / 工具消费):
        第 1 行: _meta (含 status 语义说明 / 扫描时间 / 字段说明)
        第 N 行: 一条候选记录 (按 status 优先级 + count 降序排列)

    合并策略:
        - scan 条目（无 source 字段）: 本次扫描结果（完整覆盖旧 scan 条目）
        - source="experience" 条目: **自动丢弃**（遗留格式，由 harvest_experience.py 产出，
          已不再由 run_case.py 自动触发；scan 时自动清理，避免 _candidates.jsonl 无限增长）
        - adopted 条目（来自 helpers.py）: 由 build_bm25_index 独立读取，不写入 jsonl
    """
    for dom, candidates in by_domain.items():
        target_dir = CASES_ROOT / dom / "_common"
        if not target_dir.exists():
            continue
        out = target_dir / "_candidates.jsonl"

        # ── 自动清理: 丢弃遗留 source=experience 条目 ──────────────────
        # scan 是全量覆盖式写入, 不再保留 experience 条目
        purged_count = 0
        if out.exists():
            for raw in out.read_text(encoding="utf-8").splitlines():
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    obj = json.loads(raw)
                except Exception:
                    continue
                if obj.get("source") == "experience":
                    purged_count += 1

        candidates_sorted = sorted(
            candidates,
            key=lambda c: (STATUS_ORDER.get(c["status"], 99), -c["count"]),
        )

        all_entries = candidates_sorted

        by_status = {
            "green":  sum(1 for c in all_entries if c.get("status") == "green"),
            "yellow": sum(1 for c in all_entries if c.get("status") == "yellow"),
            "orange": sum(1 for c in all_entries if c.get("status") == "orange"),
            "red":    sum(1 for c in all_entries if c.get("status") == "red"),
        }

        # 第 1 行: meta + Legend, 让 AI 一读 jsonl 就知道 status 含义
        meta_line: Dict[str, Any] = {
            "_meta": True,
            "domain": dom,
            "scanned_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "total": len(all_entries),
            "by_status": by_status,
            "status_legend": STATUS_DESC,
            "schema_hint": {
                "fn": "候选私有 helper 函数名",
                "count": "在本 domain 内出现的次数 (按函数名归并)",
                "status": "沉淀难度: green/yellow/orange/red (见 status_legend)",
                "issues": "本候选的具体问题 (按三道闸分类)",
                "fix_hints": "若想沉淀, 应做的具体修改",
                "cases": "来源 case 文件列表",
                "snippet": "函数体首 400 字符",
                "tokens": "BM25 分词结果",
            },
            "next_steps": [
                "(1) AI/人在 Phase 3 §5.2.1 评估 green/yellow 候选",
                "(2) 修复 issues / fix_hints 后写入 <domain>/_common/helpers.py",
                "(3) 跑 scan_common_candidates.py verify --domain <domain> 校验",
                "(4) 跑 scan_common_candidates.py build-index --domain <domain> 更新 BM25 索引",
            ],
        }

        lines = [json.dumps(meta_line, ensure_ascii=False)]
        lines.extend(json.dumps(c, ensure_ascii=False) for c in all_entries)
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")

        bs = by_status
        purge_note = f"  🗑purged_exp={purged_count}" if purged_count else ""
        print(
            f"  {dom:25s} total={len(all_entries):4d}  "
            f"🟢green={bs['green']:3d}  🟡yellow={bs['yellow']:3d}  "
            f"🟠orange={bs['orange']:3d}  🔴red={bs['red']:3d}"
            f"{purge_note}  → {out.relative_to(PROJECT_ROOT)}"
        )


# ── BM25 索引构建 ───────────────────────────────────────────────────
def _read_helpers_from_module(domain: str) -> List[dict]:
    """从 <domain>/_common/helpers.py 读取已沉淀的公共方法元数据.

    同时把 module docstring 的文本纳入全模块 BM25 token，
    让 re-export 函数通过 module 级注释被检索到。
    """
    helpers_py = CASES_ROOT / domain / "_common" / "helpers.py"
    if not helpers_py.exists():
        return []
    src = helpers_py.read_text(encoding="utf-8", errors="ignore")
    try:
        tree = ast.parse(src)
    except Exception:
        return []
    # 提取 module 级 docstring
    module_doc = ast.get_docstring(tree) or ""
    out: List[dict] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name.startswith("_"):
            continue
        docstring = ast.get_docstring(node) or ""
        # 合并 module docstring + 函数 docstring，让能力索引注释参与检索
        combined_text = node.name + " " + module_doc + " " + docstring
        meta = _parse_helper_metadata(docstring)
        tokens = _tok.tokenize(combined_text)
        out.append({
            "fn": node.name,
            "domain": domain,
            "module": f"outputs.test_cases.{domain}._common.helpers",
            "status": "adopted",
            "docstring": docstring,
            "tokens": tokens,
            **meta,
        })
    return out


def _parse_helper_metadata(docstring: str) -> dict:
    """从 docstring 解析 intent/capability/aliases/suitable/unsuitable/origin/adopted_by."""
    meta: Dict[str, Any] = {
        "intent": "", "capability": None, "aliases": [],
        "suitable": "", "unsuitable": "", "origin": "", "adopted_by": [],
    }
    for line in docstring.splitlines():
        s = line.strip()
        for key in ("intent", "capability", "aliases", "suitable", "unsuitable", "origin", "adopted_by"):
            prefix = f"{key}:"
            if s.lower().startswith(prefix):
                val = s[len(prefix):].strip()
                if key == "aliases":
                    meta[key] = [a.strip() for a in re.split(r"[,\s]+", val) if a.strip()]
                elif key == "adopted_by":
                    meta[key] = [a.strip() for a in re.split(r"[,\s\[\]]+", val) if a.strip()]
                else:
                    meta[key] = val
                break
    return meta


def build_bm25_index(domain: Optional[str] = None, *, quiet: bool = False) -> None:
    """为指定 domain（或全部 domain）构建 BM25 索引文件."""
    domains = (
        [domain] if domain else
        [d.name for d in CASES_ROOT.iterdir()
         if d.is_dir() and not d.name.startswith(("_", "."))]
    )
    for dom in domains:
        target_dir = CASES_ROOT / dom / "_common"
        if not target_dir.exists():
            continue
        cand_path = target_dir / "_candidates.jsonl"
        candidates: List[dict] = []
        if cand_path.exists():
            for line in cand_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                # 跳过首行 _meta legend
                if row.get("_meta"):
                    continue
                # 经验类条目若无 tokens，自动补充（fn + docstring + snippet + experience_type）
                if not row.get("tokens"):
                    text_parts = [
                        row.get("fn", ""),
                        row.get("docstring", ""),
                        row.get("snippet", ""),
                        row.get("experience_type", ""),
                    ]
                    row["tokens"] = _tok.tokenize(" ".join(text_parts))
                candidates.append(row)
        adopted = _read_helpers_from_module(dom)
        all_docs = candidates + adopted
        if not all_docs:
            continue
        docs_tokens = [d.get("tokens") or [] for d in all_docs]
        idx = _bm25.build_index(docs_tokens)
        # 记录源文件 mtime, 用于陈旧检测
        src_files = [
            target_dir / "_candidates.jsonl",
            target_dir / "helpers.py",
            CASES_ROOT / "_common" / "vocab.yaml",
            CASES_ROOT / "_common" / "jieba_userdict.txt",
        ]
        source_mtimes = {
            str(p.relative_to(PROJECT_ROOT)): int(p.stat().st_mtime)
            for p in src_files if p.exists()
        }
        out = {
            "domain": dom,
            "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "built_at_ts": int(time.time()),
            "source_mtimes": source_mtimes,
            "N": idx["N"],
            "avg_dl": idx["avg_dl"],
            "idf": idx["idf"],
            "df": idx["df"],
            "docs": [
                {
                    "fn": d["fn"],
                    "module": d.get("module"),
                    "status": d.get("status"),
                    "source": d.get("source", "scan"),
                    "experience_type": d.get("experience_type"),
                    "capability": d.get("capability"),
                    "intent": d.get("intent"),
                    "aliases": d.get("aliases") or [],
                    "docstring": (d.get("docstring") or "")[:500],
                    "snippet": d.get("snippet") or "",
                    "cases": d.get("cases") or [],
                    "count": d.get("count", 1),
                    "tokens": d["tokens"],
                    "issues": d.get("issues") or [],
                    "harvested_at": d.get("harvested_at"),
                }
                for d in all_docs
            ],
        }
        idx_path = target_dir / "_bm25_index.json"
        idx_path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        if not quiet:
            print(f"  {dom:25s} N={idx['N']:4d}  terms={len(idx['idf']):5d}  → {idx_path.relative_to(PROJECT_ROOT)}")


# ── 索引陈旧检测 + 自动重建 ─────────────────────────────────────────
def index_is_stale(domain: str) -> Tuple[bool, str]:
    """检查 <domain>/_common/_bm25_index.json 是否陈旧或缺失.

    检查顺序:
        1. 索引文件不存在 → stale
        2. source_mtimes 中记录的静态源文件 (helpers.py / vocab.yaml 等) 有更新 → stale
        3. 任意 case.py 的 mtime 比索引构建时间新 → stale (新 case 写了新 helper)
    """
    target_dir = CASES_ROOT / domain / "_common"
    idx_path = target_dir / "_bm25_index.json"
    if not idx_path.exists():
        return True, "索引文件不存在 (首次使用)"
    try:
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
    except Exception as e:
        return True, f"索引文件损坏: {e}"

    built_at_ts = idx.get("built_at_ts") or 0
    src_mtimes = idx.get("source_mtimes") or {}

    # 检查静态源文件 mtime
    if src_mtimes:
        for rel, recorded in src_mtimes.items():
            p = PROJECT_ROOT / rel
            if not p.exists():
                continue
            cur_mtime = int(p.stat().st_mtime)
            if cur_mtime > recorded:
                return True, f"{rel} 已更新 (mtime {cur_mtime} > 索引时间 {recorded})"
    else:
        return True, "旧版本索引缺 source_mtimes (需重建)"

    # 检查 case.py / case_ios.py 最大 mtime: 任意新 case 可能引入新 helper
    domain_dir = CASES_ROOT / domain
    if domain_dir.exists() and built_at_ts > 0:
        for pattern in ("case.py", "case_ios.py"):
            for case_py in domain_dir.rglob(pattern):
                if int(case_py.stat().st_mtime) > built_at_ts:
                    return True, f"{pattern} 有更新: {case_py.relative_to(PROJECT_ROOT)}"

    return False, "索引最新"


def ensure_fresh_index(domain: str, *, force: bool = False, quiet: bool = True) -> dict:
    """确保指定 domain 的 BM25 索引最新; 陈旧或缺失时自动 scan + build-index.

    Args:
        domain: 目标 domain
        force: True 时无视陈旧检测, 强制重建
        quiet: True 时不打印过程信息 (供 common_method_search 后台调用)

    Returns:
        {"rebuilt": bool, "reason": str, "duration_ms": int}
    """
    stale, reason = (True, "force=True") if force else index_is_stale(domain)
    if not stale:
        return {"rebuilt": False, "reason": reason, "duration_ms": 0}
    t0 = time.time()
    if not quiet:
        print(f"🔄 {domain}: 索引陈旧 ({reason}), 自动重建中...")
    by_dom = build_candidates(domain)
    if quiet:
        # 静默写 jsonl: 暂时屏蔽 print
        import contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            write_candidates_jsonl(by_dom)
    else:
        write_candidates_jsonl(by_dom)
    build_bm25_index(domain, quiet=quiet)
    dt = int((time.time() - t0) * 1000)
    return {"rebuilt": True, "reason": reason, "duration_ms": dt}


# ── verify: 校验 helpers.py module-level import 可加载 ───────────────
def verify_helpers(domain: Optional[str] = None) -> int:
    """校验 helpers.py 可加载 + 必填元数据."""
    fail = 0
    domains = (
        [domain] if domain else
        [d.name for d in CASES_ROOT.iterdir()
         if d.is_dir() and not d.name.startswith(("_", "."))]
    )
    for dom in domains:
        helpers_py = CASES_ROOT / dom / "_common" / "helpers.py"
        if not helpers_py.exists():
            continue
        # 跳过含连字符的 domain
        if "-" in dom:
            print(f"  ⚠️  {dom}: 目录名含连字符, 跳过 import 校验")
            continue
        mod_name = f"outputs.test_cases.{dom}._common.helpers"
        try:
            if mod_name in sys.modules:
                del sys.modules[mod_name]
            importlib.import_module(mod_name)
        except Exception as e:
            print(f"  ❌ {dom}: import 失败 - {e}")
            fail += 1
            continue
        # 解析所有顶层函数, 检查 docstring 必填字段
        src = helpers_py.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name.startswith("_"):
                continue
            ds = ast.get_docstring(node) or ""
            missing = []
            for k in ("intent", "capability", "suitable"):
                if not re.search(rf"^\s*{k}\s*:", ds, re.M | re.I):
                    missing.append(k)
            if missing:
                print(f"  ⚠️  {dom}.{node.name}: docstring 缺字段 {missing}")
                fail += 1
            elif len(ds) < 100:
                print(f"  ⚠️  {dom}.{node.name}: docstring 太短({len(ds)}字符, 建议 ≥ 200)")
        print(f"  ✅ {dom}: helpers.py import OK")
    return fail


# ── suggest-vocab: 自动建议 stopwords ────────────────────────────────
def suggest_vocab(*, df_threshold: float = 0.3) -> None:
    helpers = collect_helpers()
    N = len(helpers)
    if N == 0:
        print("没有可分析的 helper")
        return
    df: Counter = Counter()
    for h in helpers:
        text = h["fn"] + " " + h["docstring"] + " " + h["func_src"]
        for term in set(_tok.tokenize(text)):
            df[term] += 1
    out = []
    for term, c in df.most_common():
        ratio = c / N
        if ratio < df_threshold:
            break
        out.append({"term": term, "df": c, "ratio": round(ratio, 3)})
    suggest_path = GLOBAL_COMMON / "vocab_suggestions.jsonl"
    suggest_path.write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in out) + "\n",
        encoding="utf-8",
    )
    print(f"已写入 {len(out)} 条 stopword 建议 → {suggest_path.relative_to(PROJECT_ROOT)}")
    print("建议查看后 PR review 合入 vocab.yaml")


# ── purge-experience: 清理遗留 source=experience 条目 ────────────────
def purge_experience(domain: Optional[str] = None) -> int:
    """从 _candidates.jsonl 中删除所有 source=experience 条目.

    与 scan 不同, purge 不重新 AST 扫描 case.py, 仅做行级过滤:
    - 保留 _meta 行和 scan 条目
    - 删除 source=experience 条目
    - 重写 _meta 中的 total / by_status 统计

    Returns:
        总删除条目数
    """
    domains = (
        [domain] if domain else
        [d.name for d in CASES_ROOT.iterdir()
         if d.is_dir() and not d.name.startswith(("_", "."))]
    )
    total_purged = 0
    for dom in domains:
        target_dir = CASES_ROOT / dom / "_common"
        if not target_dir.exists():
            continue
        jsonl_path = target_dir / "_candidates.jsonl"
        if not jsonl_path.exists():
            continue

        meta_obj: Optional[Dict] = None
        kept: List[dict] = []
        purged = 0

        for raw in jsonl_path.read_text(encoding="utf-8").splitlines():
            raw = raw.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except Exception:
                continue
            if obj.get("_meta"):
                meta_obj = obj
                continue
            if obj.get("source") == "experience":
                purged += 1
                continue
            kept.append(obj)

        if purged == 0:
            print(f"  {dom:25s} 无 experience 条目, 跳过")
            continue

        # 重写 meta 统计
        if meta_obj is None:
            meta_obj = {}
        by_status = {
            "green":  sum(1 for c in kept if c.get("status") == "green"),
            "yellow": sum(1 for c in kept if c.get("status") == "yellow"),
            "orange": sum(1 for c in kept if c.get("status") == "orange"),
            "red":    sum(1 for c in kept if c.get("status") == "red"),
        }
        meta_obj.update({
            "_meta": True,
            "domain": dom,
            "scanned_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "total": len(kept),
            "by_status": by_status,
            "status_legend": STATUS_DESC,
            "schema_hint": {
                "fn": "候选私有 helper 函数名",
                "count": "在本 domain 内出现的次数 (按函数名归并)",
                "status": "沉淀难度: green/yellow/orange/red (见 status_legend)",
                "issues": "本候选的具体问题 (按三道闸分类)",
                "fix_hints": "若想沉淀, 应做的具体修改",
                "cases": "来源 case 文件列表",
                "snippet": "函数体首 400 字符",
                "tokens": "BM25 分词结果",
            },
            "next_steps": [
                "(1) AI/人在 Phase 3 §5.2.1 评估 green/yellow 候选",
                "(2) 修复 issues / fix_hints 后写入 <domain>/_common/helpers.py",
                "(3) 跑 scan_common_candidates.py verify --domain <domain> 校验",
                "(4) 跑 scan_common_candidates.py build-index --domain <domain> 更新 BM25 索引",
            ],
        })
        # 移除遗留 experience 统计字段
        meta_obj.pop("by_experience_type", None)

        lines = [json.dumps(meta_obj, ensure_ascii=False)]
        lines.extend(json.dumps(c, ensure_ascii=False) for c in kept)
        jsonl_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        bs = by_status
        print(
            f"  {dom:25s} 🗑purged={purged:4d}  "
            f"remaining={len(kept):4d}  "
            f"🟢green={bs['green']:3d}  🟡yellow={bs['yellow']:3d}  "
            f"🟠orange={bs['orange']:3d}  🔴red={bs['red']:3d}"
            f"  → {jsonl_path.relative_to(PROJECT_ROOT)}"
        )
        total_purged += purged

    return total_purged


# ── CLI ─────────────────────────────────────────────────────────────
def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="公共方法候选扫描器")
    parser.add_argument("mode", choices=["scan", "build-index", "verify", "suggest-vocab", "purge-experience", "all"],
                        help="操作模式")
    parser.add_argument("--domain", help="只处理指定 domain（缺省全量）")
    args = parser.parse_args(argv)

    t0 = time.time()
    if args.mode in ("scan", "all"):
        print("=== Scan: AST 提取 + 三道闸打标 ===")
        by_dom = build_candidates(args.domain)
        write_candidates_jsonl(by_dom)
    if args.mode in ("build-index", "all"):
        print("\n=== Build BM25 Index ===")
        build_bm25_index(args.domain)
    if args.mode in ("verify", "all"):
        print("\n=== Verify helpers.py ===")
        rc = verify_helpers(args.domain)
        if rc > 0:
            print(f"❌ 校验失败: {rc} 项")
            return 1
    if args.mode == "suggest-vocab":
        print("=== Suggest stopwords ===")
        suggest_vocab()
    if args.mode == "purge-experience":
        print("=== Purge legacy source=experience entries ===")
        n = purge_experience(args.domain)
        print(f"\n共清理 {n} 条遗留 experience 条目")
    print(f"\n用时 {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
