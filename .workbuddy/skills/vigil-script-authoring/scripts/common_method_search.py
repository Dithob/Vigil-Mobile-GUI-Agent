#!/usr/bin/env python3
"""common_method_search.py: 公共方法语义检索工具.

工作流:
    ① AI 自身泛化查询词（中英混合）
    ② 调本工具: search(keywords=..., domain=..., top_k=10)
    ③ 内部逻辑:
       - alias 自动扩展（基于 vocab.yaml）
       - jieba 切分查询词
       - BM25 打分（含 IDF 自动衰减 + stopword 强制过滤）
       - 字段加权（fn_name+5 / aliases+4 / capability+3 / intent+2）
       - 已沉淀加分（status=adopted +2; adopted_by_count * 0.3）
    ④ 返回 Top-K + 匹配 token 明细 + import 示例

    双轨检索（v2）:
       - public_hits : helpers.py（adopted）+ _candidates.jsonl（scan/experience）
       - private_hits: 当前 case.py / domain 所有 case.py 的私有 helper 实时 BM25
         触发方式: include_private=True（默认开启）
         私有 helper docstring 含 `intent:` / `capability:` 字段时检索质量更高

设计依据: .workbuddy/skills/vigil-knowledge-curation/SKILL.md §4.2.7
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import yaml

# ── 路径常量 ─────────────────────────────────────────────────────────
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[3]
CASES_ROOT = PROJECT_ROOT / "outputs" / "test_cases"
VOCAB_PATH = CASES_ROOT / "_common" / "vocab.yaml"

# 私有 helper 排除规则（与 scan_common_candidates.py 保持一致）
_PRIVATE_EXCLUDE_PREFIXES: Tuple[str, ...] = (
    "_step", "_s1", "_s2", "_s3", "_s4", "_s5", "_s6", "_s7", "_e",
    "_ensure_case_meta", "_assert_logged_in",
)
_PRIVATE_MIN_BODY_LINES = 3


# ── 集中调优配置（修改此处即可影响全局检索行为）────────────────────────
class SearchConfig:
    """所有影响检索精准度的可调参数，集中在此处方便调优.

    核心逻辑链：
        keywords
            → rank_capabilities()     # 按 jieba+domain权重 对 capability 排名
            → Top-cap_top_n 个 cap    # 只展开最相关的前 N 个 capability
            → expand_aliases()        # canonical_terms 全展开，aliases 按 domain 过滤
            → query_tokens
            → _score_docs()           # 两层打分：原始词×orig_weight + 扩展词×1
    """

    # ── capability 选择参数 ────────────────────────────────────────────
    # 用 jieba 相似度选出 Top-N 个最相关 capability 再展开
    # 调小 → 更精准（只展开最匹配的 capability）
    # 调大 → 更全面（覆盖更多同义词）
    cap_top_n: int = 3

    # capability 相似度分数阈值：低于此值的 capability 即使在 Top-N 内也跳过
    # 避免相似度极低（纯偶然命中）的 capability 被错误展开
    cap_min_score: float = 2.0

    # domain 权重系数
    cap_weight_generic: float = 1.3   # 通用 capability（popup.dismiss / button.locate 等）
    cap_weight_current: float = 1.1   # 当前 domain 专属 capability
    cap_weight_other: float = 0.5     # 其他 domain 专属 capability（降权）

    # canonical_terms 命中时额外加分倍数（强信号）
    cap_canon_bonus: float = 2.0

    # ── BM25 打分参数 ──────────────────────────────────────────────────
    # 原始查询词得分放大倍数（用户真实意图信号）
    orig_weight: float = 2.0

    # 原始词覆盖率惩罚阈值：文档命中原始词比例低于此值且原始词 BM25 < 0.5 时降权
    orig_coverage_threshold: float = 0.25
    # 覆盖率不足时的得分惩罚系数
    orig_coverage_penalty: float = 0.5

    # ── 通用 capability 识别（无 domain 前缀的 capability id 前缀列表）─
    # 这些前缀的 capability 被视为通用，给予 cap_weight_generic 权重
    generic_cap_prefixes: Tuple[str, ...] = (
        "popup", "panel", "button", "tab", "item", "search", "mode", "card",
        "route", "wait", "input", "home", "navi", "app", "login", "page",
        "util", "region", "device", "swipe", "map", "toast", "waypoint", "dialog",
    )


# 全局配置实例（可在运行时替换整个对象进行 A/B 测试）
_cfg = SearchConfig()


def _load_module(filename: str):
    p = SCRIPT_DIR / filename
    spec = importlib.util.spec_from_file_location(filename.rstrip(".py"), p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_tok = _load_module("_tokenize.py")
_bm25 = _load_module("_bm25.py")
_scan = _load_module("scan_common_candidates.py")


# ── vocab 加载 ───────────────────────────────────────────────────────
def _load_vocab() -> dict:
    if not VOCAB_PATH.exists():
        return {"capabilities": [], "stopwords": []}
    return yaml.safe_load(VOCAB_PATH.read_text(encoding="utf-8")) or {}


# ── capability 相似度排名 ─────────────────────────────────────────────

def _is_generic_cap(cap_id: str) -> bool:
    """判断是否为通用 capability（无 domain 前缀）."""
    first = cap_id.split(".")[0]
    return first in _cfg.generic_cap_prefixes


def rank_capabilities(
    keywords: List[str],
    vocab: dict,
    *,
    domain: Optional[str] = None,
    top_n: int = 3,
    min_score: float = 2.0,
) -> List[Tuple[float, dict]]:
    """按 jieba 语义相似度 + domain 权重对 vocab.yaml 中的 capability 排名.

    算法：
        1. jieba 分词展开查询词和 capability 词表
        2. canonical_terms 命中 × cap_canon_bonus + aliases 命中 × 1
        3. domain 权重：通用 × 1.3 / 当前 domain × 1.1 / 其他 domain × 0.5
        4. 返回 score >= min_score 的 Top-N（按 score 降序）

    Args:
        keywords:  用户原始查询词列表
        vocab:     已加载的 vocab.yaml dict
        domain:    当前 domain（如 'walk'），用于调整权重
        top_n:     返回前 N 个 capability
        min_score: 最低分阈值

    Returns:
        [(score, cap_dict), ...] 降序排列，最多 top_n 条
    """
    # 用 jieba 切分原始查询词
    orig_tokens = set()
    for k in keywords:
        orig_tokens.update(_tok.tokenize(k.lower()))

    results: List[Tuple[float, dict]] = []
    for cap in vocab.get("capabilities", []) or []:
        # canonical_terms tokens
        canon_tokens: set = set()
        for t in (cap.get("canonical_terms") or []):
            canon_tokens.update(_tok.tokenize(t.lower()))

        # aliases tokens
        alias_tokens: set = set()
        for a in (cap.get("aliases") or []):
            alias_tokens.update(_tok.tokenize(a.lower()))

        all_tokens = canon_tokens | alias_tokens
        if not (orig_tokens & all_tokens):
            continue  # 无任何交集，直接跳过

        # 计算相似度原始分
        canon_hit = len(orig_tokens & canon_tokens)
        alias_hit = len(orig_tokens & alias_tokens - canon_tokens)
        raw = canon_hit * _cfg.cap_canon_bonus + alias_hit

        # domain 权重
        cap_id = cap.get("id", "")
        if _is_generic_cap(cap_id):
            weight = _cfg.cap_weight_generic
        elif domain and cap_id.startswith(f"{domain}."):
            # 当前 domain 专属 capability：正常权重
            weight = _cfg.cap_weight_current
        elif domain:
            # 有 domain 但不匹配：降权（隔离跨 domain 干扰）
            weight = _cfg.cap_weight_other
        else:
            # 无 domain：不降权，允许任何 domain 的 capability 被选中
            # （降权的目的是隔离跨 domain 干扰，无 domain 时无需隔离）
            weight = _cfg.cap_weight_generic

        score = raw * weight
        if score >= min_score:
            results.append((score, cap))

    results.sort(key=lambda x: -x[0])
    return results[:top_n]


def expand_aliases(
    keywords: List[str],
    vocab: dict,
    *,
    domain: Optional[str] = None,
    max_caps: int = 8,
) -> Tuple[List[str], List[str]]:
    """根据 vocab.yaml 的 capability 同义词扩展 keywords.

    升级版展开策略（精准 + 防雪崩）：
        1. 先用 rank_capabilities() 选出 Top-N 个最相似 capability
           （jieba 分词 + domain 权重，不再是「所有命中全展开」）
        2. 通用/当前 domain capability → 完整展开（canonical + aliases）
        3. 其他 domain capability → 只展开 canonical_terms（核心词）
        4. max_caps 作为最终上限兜底

    Returns:
        (expanded_keywords, hit_capability_ids)
    """
    original = frozenset(k.lower() for k in keywords if k)
    expanded = set(original)
    hit_caps: List[str] = []

    # 用相似度排名选 Top-N capability
    ranked = rank_capabilities(
        keywords, vocab,
        domain=domain,
        top_n=max_caps,
        min_score=_cfg.cap_min_score,
    )

    for _score, cap in ranked:
        cap_id = cap.get("id", "")
        terms = [t.lower() for t in (cap.get("canonical_terms") or [])]
        aliases = [a.lower() for a in (cap.get("aliases") or [])]

        # 判断是否完整展开 aliases
        full_expand = _is_generic_cap(cap_id) or (domain and cap_id.startswith(f"{domain}."))

        hit_caps.append(cap_id)
        expanded.update(terms)          # canonical_terms 始终展开
        if full_expand:
            expanded.update(aliases)    # 通用/当前 domain：完整展开

    return sorted(expanded), hit_caps


# ── 加载索引 (自动检测陈旧 + 重建) ───────────────────────────────────
def _load_index(domain: str, *, auto_rebuild: bool = True,
                force_rebuild: bool = False) -> Optional[dict]:
    """加载 <domain>/_common/_bm25_index.json.

    Args:
        auto_rebuild: True 时自动检测陈旧并触发重建 (默认)
        force_rebuild: True 时无视陈旧检测, 强制重建
    """
    if auto_rebuild or force_rebuild:
        try:
            res = _scan.ensure_fresh_index(domain, force=force_rebuild, quiet=True)
            if res.get("rebuilt"):
                # 静默重建后, 在 stderr 提示一次 (用户/AI 可见但不污染 JSON 输出)
                print(
                    f"[common_method_search] {domain}: 索引自动重建 ({res['reason']}, {res['duration_ms']}ms)",
                    file=sys.stderr,
                )
        except Exception as e:
            # 自动重建失败不阻塞检索 (退化为使用旧索引或返回空)
            print(f"[common_method_search] {domain}: 索引重建失败({e}), 使用现有索引",
                  file=sys.stderr)

    p = CASES_ROOT / domain / "_common" / "_bm25_index.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def _load_global_index() -> Optional[dict]:
    """全局 _common 也参与检索（lifecycle/popups 等已沉淀公共方法）."""
    # 全局 _common 没有 _bm25_index.json (没扫候选), 但有 helpers
    # 这里临时从 lifecycle/popups 解析
    out_docs = []
    for module_name in ("lifecycle", "popups"):
        py = CASES_ROOT / "_common" / f"{module_name}.py"
        if not py.exists():
            continue
        src = py.read_text(encoding="utf-8", errors="ignore")
        import ast as _ast
        try:
            tree = _ast.parse(src)
        except Exception:
            continue
        for node in _ast.walk(tree):
            if not isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                continue
            if node.name.startswith("_"):
                continue
            docstring = _ast.get_docstring(node) or ""
            tokens = _tok.tokenize(node.name + " " + docstring)
            out_docs.append({
                "fn": node.name,
                "module": f"outputs.test_cases._common.{module_name}",
                "status": "adopted",
                "domain": "_global",
                "docstring": docstring[:500],
                "tokens": tokens,
                "capability": None,
                "aliases": [],
                "intent": "",
            })
    if not out_docs:
        return None
    idx_meta = _bm25.build_index([d["tokens"] for d in out_docs])
    return {
        "domain": "_global",
        "N": idx_meta["N"],
        "avg_dl": idx_meta["avg_dl"],
        "idf": idx_meta["idf"],
        "docs": out_docs,
    }


# ── 私有 helper 实时扫描 ─────────────────────────────────────────────

def _parse_private_helper_meta(docstring: str) -> dict:
    """从私有 helper docstring 中解析 intent/capability/aliases 字段（可选）."""
    meta: Dict[str, Any] = {"intent": "", "capability": None, "aliases": []}
    for line in docstring.splitlines():
        s = line.strip()
        for key in ("intent", "capability", "aliases"):
            prefix = f"{key}:"
            if s.lower().startswith(prefix):
                val = s[len(prefix):].strip()
                if key == "aliases":
                    meta[key] = [a.strip() for a in re.split(r"[,\s]+", val) if a.strip()]
                else:
                    meta[key] = val
                break
    return meta


def _is_private_excluded(name: str) -> bool:
    """是否属于排除的私有函数（探针函数/框架内置）."""
    return name.startswith(_PRIVATE_EXCLUDE_PREFIXES)


def scan_private_helpers_from_files(
    case_files: List[Path],
) -> List[dict]:
    """从一组 case.py 文件中实时扫描私有 helper，返回可检索的 doc 列表.

    每个 doc 包含:
        fn / domain / case / case_name / lineno / tokens / docstring /
        intent / capability / aliases / snippet / has_structured_doc

    私有 helper 的 docstring 若含 intent:/capability: 字段，检索质量更高；
    否则退化为 fn_name + docstring 全文分词（召回率低但仍有效）。
    """
    import warnings
    warnings.filterwarnings("ignore", category=SyntaxWarning)

    docs: List[dict] = []
    for case_path in case_files:
        try:
            src = case_path.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(src)
        except Exception:
            continue

        src_lines = src.splitlines()
        try:
            case_rel = str(case_path.resolve().relative_to(PROJECT_ROOT))
        except ValueError:
            case_rel = str(case_path)
        case_name = case_path.parent.name

        # 推断 domain
        domain = "unknown"
        try:
            parts = case_path.resolve().relative_to(CASES_ROOT).parts
            if parts:
                domain = parts[0]
        except ValueError:
            pass

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not node.name.startswith("_"):
                continue
            if _is_private_excluded(node.name):
                continue
            if node.name == "run":
                continue
            body_lines = (node.end_lineno or node.lineno) - node.lineno
            if body_lines < _PRIVATE_MIN_BODY_LINES:
                continue

            docstring = ast.get_docstring(node) or ""
            meta = _parse_private_helper_meta(docstring)

            # 构建检索文本：fn_name + intent（高质量）+ docstring 全文 + 函数体片段
            end = node.end_lineno or node.lineno
            body_src = "\n".join(src_lines[node.lineno - 1: end])
            search_text_parts = [
                node.name,          # 函数名（BM25 字段加权命中）
                meta["intent"],     # intent 字段（有则高质量）
                " ".join(meta["aliases"]),  # aliases
                docstring,          # docstring 全文
                body_src[:300],     # 函数体片段（兜底）
            ]
            tokens = _tok.tokenize(" ".join(search_text_parts))

            docs.append({
                "fn": node.name,
                "domain": domain,
                "case": case_rel,
                "case_name": case_name,
                "lineno": node.lineno,
                "body_lines": body_lines,
                "docstring": docstring[:300],
                "snippet": body_src[:300],
                "tokens": tokens,
                "intent": meta["intent"],
                "capability": meta["capability"],
                "aliases": meta["aliases"],
                # 是否有结构化 docstring（含 intent:/capability:），影响检索质量提示
                "has_structured_doc": bool(meta["intent"] or meta["capability"]),
                "status": "private",
                "source": "case_private",
            })
    return docs


def build_private_index(docs: List[dict]) -> Optional[dict]:
    """为私有 helper doc 列表构建临时 BM25 索引（不落盘，内存中使用）."""
    if not docs:
        return None
    idx_meta = _bm25.build_index([d["tokens"] for d in docs])
    return {
        "domain": "_private_temp",
        "N": idx_meta["N"],
        "avg_dl": idx_meta["avg_dl"],
        "idf": idx_meta["idf"],
        "docs": docs,
    }


def collect_case_files(
    domain: Optional[str],
    current_case: Optional[Path],
    *,
    max_cases: int = 50,
) -> List[Path]:
    """收集需要扫描私有 helper 的 case.py 文件列表.

    策略（优先级递减）：
        1. current_case 不为 None → 只扫当前 case（最快、精确）
        2. domain 不为 None → 扫该 domain 下所有 case.py（中等）
        3. 两者都为 None → 跳过私有检索（避免全量扫描太慢）

    Args:
        max_cases: 防止 domain 下 case 过多导致超时（默认 50）
    """
    if current_case:
        p = Path(current_case).resolve()
        return [p] if p.exists() else []
    if domain:
        domain_dir = CASES_ROOT / domain
        if not domain_dir.exists():
            return []
        files = list(domain_dir.rglob("case.py")) + list(domain_dir.rglob("case_ios.py"))
        return files[:max_cases]
    return []


# ── 字段加权 ────────────────────────────────────────────────────────
def _field_boost(doc: dict, original_keywords: List[str]) -> float:
    """除 BM25 基础分外的字段加权 boost.

    加权优先级（从高到低）：
        +5.0 / 关键词命中函数名
        +4.0 / 关键词命中 aliases
        +3.5 / 关键词命中 capability（精确语义匹配）
        +2.0 / 关键词命中 intent
        +5.0 / status=adopted（已人工确认的高质量方法，优先于候选）
        +0.3*count / status=green/yellow（多次出现的候选）
        +1.5 / status=private 且有结构化 doc
        -3.0 / capability 与查询词完全不相关（防止标注错误的函数虚高）
    """
    kw_set = {k.lower() for k in original_keywords}
    boost = 0.0
    fn_lower = doc["fn"].lower()

    # 函数名命中
    for k in kw_set:
        if k in fn_lower:
            boost += 5.0

    # aliases 命中
    aliases_str = " ".join(doc.get("aliases") or []).lower()
    for k in kw_set:
        if k in aliases_str:
            boost += 4.0

    # capability 命中（将 cap id 拆分成词判断，如 popup.dismiss → {'popup','dismiss'}）
    cap_str = (doc.get("capability") or "").lower()
    if cap_str:
        cap_words = set(re.split(r"[.\s]+", cap_str))
        cap_hit = bool(kw_set & cap_words)
        if cap_hit:
            boost += 3.5
        # capability 存在但完全不相关时，小幅降权（防止标注不准的函数虚排）
        elif len(cap_str) > 3:
            boost -= 3.0

    # intent 命中
    intent = (doc.get("intent") or "").lower()
    if intent:
        for k in kw_set:
            if k in intent:
                boost += 2.0

    # adopted：已人工确认的公共方法，优先级高于任何候选
    if doc.get("status") == "adopted":
        boost += 5.0   # 从 2.0 提升到 5.0，确保 adopted 优先于候选

    # 候选次数加权
    if doc.get("status") in ("green", "yellow"):
        boost += min(doc.get("count", 1), 10) * 0.3

    # 私有 helper 有结构化 doc
    if doc.get("status") == "private" and doc.get("has_structured_doc"):
        boost += 1.5

    return boost


# ── 打分核心（共用） ─────────────────────────────────────────────────
def _score_docs(
    idx: dict,
    query_tokens: List[str],
    original_keywords: List[str],
    stopwords: set,
    *,
    min_score: float,
    original_tokens: Optional[List[str]] = None,
    original_weight: float = 2.0,
) -> List[dict]:
    """对一个索引的所有 doc 打分，返回 >= min_score 的 hit 列表.

    精准性优化：
        - original_tokens 不为 None 时，分两层打分：
            score = BM25(original_tokens) * original_weight + BM25(expand_only_tokens)
          原始查询词命中权重更高（默认 2x），扩展词作为辅助信号
        - 原始词覆盖率惩罚：若文档命中的原始词比例 < 25%，score *= 0.6
          避免「只命中扩展词、不命中原始词」的假阳性
    """
    hits = []
    idf = idx["idf"]
    avg_dl = idx["avg_dl"]

    # 预计算原始词 token 集（用于覆盖率检查）
    orig_set = frozenset(original_tokens or [])
    # 扩展词中去掉原始词（只作为辅助信号）
    expand_only = [t for t in query_tokens if t not in orig_set] if orig_set else query_tokens

    for doc in idx["docs"]:
        doc_token_set = set(doc["tokens"])

        if orig_set:
            # 两层打分：原始词 × orig_weight + 扩展词 × 1.0
            orig_filtered = [t for t in original_tokens if t not in stopwords]
            base_orig = _bm25.score(orig_filtered, doc["tokens"], idf, avg_dl, stopwords=stopwords)
            base_exp  = _bm25.score(expand_only, doc["tokens"], idf, avg_dl, stopwords=stopwords)
            base = base_orig * original_weight + base_exp

            # 原始词覆盖率惩罚
            orig_filtered_set = frozenset(t for t in orig_filtered if t not in stopwords)
            if orig_filtered_set:
                hit_orig_count = len(orig_filtered_set & doc_token_set)
                coverage = hit_orig_count / len(orig_filtered_set)
                if coverage < _cfg.orig_coverage_threshold and base_orig < 0.5:
                    base *= _cfg.orig_coverage_penalty
        else:
            base = _bm25.score(query_tokens, doc["tokens"], idf, avg_dl, stopwords=stopwords)

        boost = _field_boost(doc, original_keywords)
        final = base + boost
        if final < min_score:
            continue
        matched = sorted(set(query_tokens) & doc_token_set)
        doc_domain = doc.get("domain") or idx.get("domain")
        hit = {
            "fn": doc["fn"],
            "module": doc.get("module"),
            "domain": doc_domain,
            "status": doc.get("status"),
            "source": doc.get("source", "public"),
            "capability": doc.get("capability"),
            "intent": doc.get("intent"),
            "aliases": doc.get("aliases") or [],
            "docstring": (doc.get("docstring") or "")[:300],
            "snippet": (doc.get("snippet") or "")[:300],
            "cases": (doc.get("cases") or [])[:5],
            "count": doc.get("count"),
            "issues": doc.get("issues") or [],
            "score": round(final, 2),
            "score_breakdown": {
                "bm25_orig": round(base_orig * original_weight if orig_set else base, 2),
                "bm25_expand": round(base_exp if orig_set else 0.0, 2),
                "field_boost": round(boost, 2),
            },
            "matched_tokens": matched,
            "import_line": _make_import_line(doc, doc_domain),
            "usage_example": _make_usage_example(doc),
        }
        # 私有 hit 额外字段
        if doc.get("status") == "private":
            hit["case_name"] = doc.get("case_name")
            hit["case"] = doc.get("case")
            hit["lineno"] = doc.get("lineno")
            hit["has_structured_doc"] = doc.get("has_structured_doc", False)
            if not hit["has_structured_doc"]:
                hit["doc_quality_hint"] = (
                    "📝 该私有 helper 缺少 `intent:` / `capability:` 字段，"
                    "添加后检索质量显著提升（见私有 helper docstring 规范）"
                )
        hits.append(hit)
    return hits


# ── 主检索逻辑（双轨） ───────────────────────────────────────────────
def search(
    keywords: List[str],
    *,
    domain: Optional[str] = None,
    top_k: int = 10,
    include_global: bool = True,
    include_private: bool = True,
    current_case: Optional[str] = None,
    min_score: float = 0.5,
    private_min_score: float = 0.3,
    auto_rebuild: bool = True,
    force_rebuild: bool = False,
) -> Dict[str, Any]:
    """检索公共方法（双轨：公共 + 私有）.

    Args:
        keywords:        AI 自身泛化生成的多角度查询词
        domain:          限定 domain；None=只查全局
        top_k:           每轨返回前 K 个
        include_global:  是否同时查全局 _common
        include_private: 是否同时扫描私有 helper（默认 True）
        current_case:    当前正在编写的 case.py 路径；
                         传入时只扫该 case（最快）；
                         不传时扫 domain 全量（略慢）
        min_score:       公共命中最低分阈值
        private_min_score: 私有命中最低分阈值（稍低，容忍无结构化 doc）

    Returns:
        {
            "public_hits":  [...],   # 公共方法命中（adopted/green/yellow/experience）
            "private_hits": [...],   # 私有 helper 命中（需确认是否沉淀）
            "query":        {...},   # 查询信息（扩展词 / tokens / hit_capabilities）
            "stats":        {...},   # 统计（索引域 / 命中数 / 私有扫描数）
            "advice":       "..."    # AI 可直接读的建议文字
        }
    """
    vocab = _load_vocab()
    stopwords = set(str(s).lower() for s in (vocab.get("stopwords") or []) if s is not None)

    # capability 相似度排名（调试用，可查看每个候选 capability 的分数）
    cap_ranked = rank_capabilities(
        keywords, vocab,
        domain=domain,
        top_n=_cfg.cap_top_n,
        min_score=_cfg.cap_min_score,
    )

    # alias 扩展（传入 domain 启用精准过滤）
    expanded, hit_caps = expand_aliases(keywords, vocab, domain=domain, max_caps=_cfg.cap_top_n)
    query_tokens = _tok.tokenize(" ".join(expanded))
    query_tokens_filtered = [q for q in query_tokens if q not in stopwords]

    # 原始查询词 token（用于 _score_docs 的两层加权）
    original_tokens = _tok.tokenize(" ".join(k.lower() for k in keywords if k))
    original_tokens_filtered = [t for t in original_tokens if t not in stopwords]

    # ── 公共轨：加载已有索引 ──────────────────────────────────────────
    public_indices: List[dict] = []
    if domain:
        idx = _load_index(domain, auto_rebuild=auto_rebuild, force_rebuild=force_rebuild)
        if idx:
            public_indices.append(idx)
    else:
        # 无 domain 时：从 cap_ranked 推断可能的 domain，加载对应索引
        # 目的：用户搜索 "clear" 无 domain，capability 排名到 daijia.search.clear_input，
        #       但不加载 daijia 索引的话就找不到对应候选 → 自动推断并加载
        inferred_domains: List[str] = []
        for _s, cap in cap_ranked:
            cap_id = cap.get("id", "")
            if not _is_generic_cap(cap_id):
                # domain 专属 capability：取第一段作为 domain
                inferred = cap_id.split(".")[0]
                if inferred and inferred not in inferred_domains:
                    inferred_domains.append(inferred)
        # 最多加载 2 个推断 domain，避免加载过多
        for inferred_domain in inferred_domains[:2]:
            idx = _load_index(inferred_domain, auto_rebuild=auto_rebuild, force_rebuild=force_rebuild)
            if idx:
                public_indices.append(idx)
                print(
                    f"[common_method_search] 无 domain，从 capability 推断: {inferred_domain}",
                    file=sys.stderr,
                )

    if include_global:
        gidx = _load_global_index()
        if gidx:
            public_indices.append(gidx)

    public_hits: List[dict] = []
    for idx in public_indices:
        public_hits.extend(_score_docs(
            idx, query_tokens_filtered, keywords, stopwords,
            min_score=min_score,
            original_tokens=original_tokens_filtered,
        ))
    public_hits.sort(key=lambda h: -h["score"])
    public_hits = public_hits[:top_k]

    # ── 私有轨：实时扫描 case.py ──────────────────────────────────────
    private_hits: List[dict] = []
    private_scanned_files = 0
    private_unstructured_count = 0

    if include_private:
        # 推断扫描 domain：明确指定 > capability 推断 > 不扫
        scan_domain = domain
        if not scan_domain and not current_case:
            # 从 cap_ranked 推断第一个 domain 专属 capability 的 domain
            for _s, cap in cap_ranked:
                cap_id = cap.get("id", "")
                if not _is_generic_cap(cap_id):
                    scan_domain = cap_id.split(".")[0]
                    break

        case_files = collect_case_files(
            scan_domain,
            Path(current_case) if current_case else None,
        )
        private_scanned_files = len(case_files)
        if case_files:
            private_docs = scan_private_helpers_from_files(case_files)
            private_idx = build_private_index(private_docs)
            if private_idx:
                private_hits = _score_docs(
                    private_idx, query_tokens_filtered, keywords, stopwords,
                    min_score=private_min_score,
                    original_tokens=original_tokens_filtered,
                )
                private_hits.sort(key=lambda h: -h["score"])
                private_hits = private_hits[:top_k]
                private_unstructured_count = sum(
                    1 for h in private_hits if not h.get("has_structured_doc", True)
                )

    # ── 生成建议文字 ─────────────────────────────────────────────────
    advice = _build_advice(public_hits, private_hits, keywords, private_unstructured_count)

    return {
        "public_hits": public_hits,
        "private_hits": private_hits,
        "query": {
            "keywords": keywords,
            "original_tokens": original_tokens_filtered,
            "expanded": expanded,
            "tokens": query_tokens_filtered,
            "hit_capabilities": hit_caps,
            # 调试字段：capability 排名分数，便于调优 cap_top_n / cap_min_score
            "cap_scores": [
                {"id": cap.get("id"), "score": round(s, 2)}
                for s, cap in cap_ranked
            ],
            # 调试字段：当前生效的配置快照
            "config_snapshot": {
                "cap_top_n": _cfg.cap_top_n,
                "cap_min_score": _cfg.cap_min_score,
                "cap_weight_generic": _cfg.cap_weight_generic,
                "cap_weight_current": _cfg.cap_weight_current,
                "cap_weight_other": _cfg.cap_weight_other,
                "orig_weight": _cfg.orig_weight,
                "orig_coverage_threshold": _cfg.orig_coverage_threshold,
                "orig_coverage_penalty": _cfg.orig_coverage_penalty,
            },
        },
        "stats": {
            "domain": domain,
            "inferred_domains": [i.get("domain") for i in public_indices if i.get("domain") not in (domain, "_global", None)],
            "current_case": current_case,
            "public_indices_searched": [i.get("domain") for i in public_indices],
            "public_total_hits": len(public_hits),
            "private_scanned_files": private_scanned_files,
            "private_total_hits": len(private_hits),
            "private_unstructured_doc_count": private_unstructured_count,
        },
        "advice": advice,
    }


def _build_advice(
    public_hits: List[dict],
    private_hits: List[dict],
    keywords: List[str],
    private_unstructured: int,
) -> str:
    """根据双轨命中情况生成 AI 可直接消费的建议文字."""
    lines = []

    # 公共命中建议
    if public_hits:
        top = public_hits[0]
        if top["status"] == "adopted" and top["score"] >= 10:
            lines.append(
                f"✅ 公共方法命中：`{top['fn']}` (score={top['score']}, status=adopted)。"
                f"直接 import：`{top['import_line']}`"
            )
        elif top["status"] in ("green", "yellow") and top["score"] >= 10:
            lines.append(
                f"🟡 公共候选命中：`{top['fn']}` (score={top['score']}, status={top['status']})。"
                f"可评估沉淀到 helpers.py；当前 case 先 inline 实现。"
            )
        elif top["score"] >= 5:
            lines.append(
                f"⚠️  公共方法弱命中：Top-1 score={top['score']} < 10，语义不确定。"
                f"建议调 `codebase_search` 语义兜底。"
            )
        else:
            lines.append("❌ 公共方法无强命中（Top-1 score < 5）。")
    else:
        lines.append("❌ 公共方法无命中。")

    # 私有命中建议
    if private_hits:
        top_priv = private_hits[0]
        loc = f"{top_priv.get('case_name', '')}:L{top_priv.get('lineno', '?')}"
        if top_priv["score"] >= 8:
            lines.append(
                f"🔍 私有 helper 强命中：`{top_priv['fn']}` @ {loc} (score={top_priv['score']})。"
                f"{'已有结构化 docstring，可参考复用或评估沉淀。' if top_priv.get('has_structured_doc') else '⚠️ 缺少 intent:/capability: 字段，补充后检索质量更好。'}"
            )
        else:
            lines.append(
                f"🔍 私有 helper 弱命中：`{top_priv['fn']}` @ {loc} (score={top_priv['score']})。"
                f"可参考但语义匹配度一般。"
            )
        if len(private_hits) > 1:
            lines.append(
                f"   → 共 {len(private_hits)} 个私有 helper 命中，详见 private_hits 列表。"
            )
    else:
        lines.append("🔍 私有 helper 无命中（该能力为新能力）。")

    # 无结构化 doc 提示
    if private_unstructured > 0:
        lines.append(
            f"\n💡 有 {private_unstructured} 个私有命中缺少 `intent:`/`capability:` docstring 字段。"
            f"在 helper 的 docstring 里加上：\n"
            f"    intent:     「中英混合同义词，空格分隔，如 dismiss close popup 弹窗 关闭」\n"
            f"    capability: 「vocab.yaml 中已存在的 id，如 popup.dismiss」\n"
            f"    aliases:    「曾用函数名，如 _handle_popup _close_float」\n"
            f"可让后续 AI 检索命中率从 ~60% 提升至 ~90%+。"
        )

    # 综合行动建议
    if public_hits and public_hits[0]["status"] == "adopted" and public_hits[0]["score"] >= 10:
        pass  # 已有强命中，不需要额外建议
    elif not public_hits and not private_hits:
        lines.append(
            f"\n🆕 该能力（{keywords}）目前无任何命中，写新私有 helper 时：\n"
            f"    - 函数名含 capability 关键词（如 _dismiss_xxx, _locate_xxx_btn）\n"
            f"    - docstring 加 intent:/capability:/aliases: 字段（供后续检索）"
        )

    return "\n".join(lines)


def _make_import_line(doc: dict, doc_domain: Optional[str] = None) -> str:
    if doc.get("status") == "adopted" and doc.get("module"):
        mod = doc["module"]
        parts = mod.rsplit(".", 1)
        if len(parts) == 2:
            return f"from {parts[0]} import {parts[1]}"
    elif doc.get("status") in ("green", "yellow"):
        dom = doc_domain or doc.get("domain") or "<domain>"
        return f"# 候选 helper, 未沉淀; 评估后可迁移到 outputs/test_cases/{dom}/_common/helpers.py"
    elif doc.get("status") == "private":
        case = doc.get("case", "")
        lineno = doc.get("lineno", "?")
        return f"# 私有 helper, 来自 {case}:L{lineno}; 可 inline 复制或评估沉淀"
    return ""


def _make_usage_example(doc: dict) -> str:
    if doc.get("status") == "adopted" and doc.get("module"):
        mod = doc["module"].rsplit(".", 1)[-1]
        return f"{mod}.{doc['fn']}(ctx)"
    elif doc.get("status") == "private":
        return f"# 参考 {doc.get('case_name', '')}:{doc.get('fn')}(ctx)"
    return f"{doc['fn']}(ctx)  # 候选, 来源: {(doc.get('cases') or [''])[0]}"


# ── CLI ─────────────────────────────────────────────────────────────
def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="公共方法语义检索（双轨：公共 + 私有）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
调优参数说明（对应 SearchConfig 字段，覆盖默认值）：
  --cap-top-n N        选 Top-N 个最相似 capability 展开（默认 3）
  --cap-min-score F    capability 最低相似度分阈值（默认 2.0）
  --orig-weight F      原始查询词 BM25 得分放大倍数（默认 2.0）

典型调优场景：
  更精准（精准 capability）:  --cap-top-n 1
  更全面（召回更多候选）:      --cap-top-n 5 --cap-min-score 1.0
  原始词优先级更高:            --orig-weight 3.0
""",
    )
    parser.add_argument("--keywords", default=None,
                        help="逗号分隔的查询词；如 'popup,dismiss,close,弹窗'（--show-config 时可省略）")
    parser.add_argument("--domain", help="限定 domain（缺省只查全局）")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--no-global", action="store_true", help="不查全局 _common")
    parser.add_argument("--no-private", action="store_true", help="不扫描私有 helper")
    parser.add_argument("--current-case", help="当前 case.py/case_ios.py 路径（只扫该 case 的私有 helper）")
    parser.add_argument("--min-score", type=float, default=0.5)
    parser.add_argument("--private-min-score", type=float, default=0.3)
    parser.add_argument("--format", choices=["json", "text"], default="text")
    parser.add_argument("--no-auto-rebuild", action="store_true",
                        help="禁用陈旧自动重建 (默认开启)")
    parser.add_argument("--force-rebuild", action="store_true",
                        help="强制重建索引 (无视陈旧检测)")
    # ── 调优参数（覆盖 SearchConfig 默认值）──────────────────────────
    parser.add_argument("--cap-top-n", type=int, default=None,
                        help=f"Top-N capability 展开数（默认 {_cfg.cap_top_n}）")
    parser.add_argument("--cap-min-score", type=float, default=None,
                        help=f"capability 最低相似度阈值（默认 {_cfg.cap_min_score}）")
    parser.add_argument("--orig-weight", type=float, default=None,
                        help=f"原始词得分放大倍数（默认 {_cfg.orig_weight}）")
    parser.add_argument("--show-config", action="store_true",
                        help="打印当前 SearchConfig 配置后退出")
    args = parser.parse_args(argv)

    # 显示当前配置
    if args.show_config:
        print("SearchConfig（当前生效配置）:")
        for f in ("cap_top_n","cap_min_score","cap_weight_generic","cap_weight_current",
                  "cap_weight_other","cap_canon_bonus","orig_weight",
                  "orig_coverage_threshold","orig_coverage_penalty"):
            print(f"  {f:30s} = {getattr(_cfg, f)}")
        return 0

    if not args.keywords:
        parser.error("--keywords 为必填参数（--show-config 除外）")

    # 用 CLI 参数覆盖全局配置
    if args.cap_top_n is not None:
        _cfg.cap_top_n = args.cap_top_n
    if args.cap_min_score is not None:
        _cfg.cap_min_score = args.cap_min_score
    if args.orig_weight is not None:
        _cfg.orig_weight = args.orig_weight

    kws = [k.strip() for k in args.keywords.split(",") if k.strip()]
    result = search(
        kws,
        domain=args.domain,
        top_k=args.top_k,
        include_global=not args.no_global,
        include_private=not args.no_private,
        current_case=args.current_case,
        min_score=args.min_score,
        private_min_score=args.private_min_score,
        auto_rebuild=not args.no_auto_rebuild,
        force_rebuild=args.force_rebuild,
    )

    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        q = result["query"]
        print(f"\n查询: {kws}  domain={args.domain or '_global only'}")
        # capability 排名（核心调试信息）
        if q.get("cap_scores"):
            cap_str = "  ".join(f"{c['id']}({c['score']})" for c in q["cap_scores"])
            print(f"capability 排名: {cap_str}")
        print(f"扩展词({len(q['expanded'])}): {q['expanded']}")
        print(f"切分 tokens({len(q['tokens'])}): {q['tokens']}")

        stats = result["stats"]
        print(
            f"\n索引: {stats['public_indices_searched']}  "
            f"私有扫描: {stats['private_scanned_files']} 个 case.py"
        )

        # 公共命中
        print(f"\n{'='*50}")
        print(f"▶ 公共方法命中（Top {len(result['public_hits'])}）")
        print(f"{'='*50}")
        for i, h in enumerate(result["public_hits"], 1):
            _print_hit(h, i)

        # 私有命中
        print(f"\n{'='*50}")
        print(f"▶ 私有 Helper 命中（Top {len(result['private_hits'])}）")
        print(f"{'='*50}")
        if result["private_hits"]:
            for i, h in enumerate(result["private_hits"], 1):
                _print_hit(h, i, is_private=True)
        else:
            print("  （无命中）")

        # 建议
        if result.get("advice"):
            print(f"\n{'='*50}")
            print("▶ 建议")
            print(f"{'='*50}")
            print(result["advice"])

    return 0


def _print_hit(h: dict, idx: int, *, is_private: bool = False) -> None:
    prefix = "🔍" if is_private else "📦"
    print(f"\n{prefix} [{idx}] {h['fn']}  score={h['score']}  status={h['status']}")
    if is_private:
        loc = f"{h.get('case_name', '')}:L{h.get('lineno', '?')}"
        print(f"    location  : {loc}  ({h.get('case', '')})")
        quality = "✅ 有结构化 doc" if h.get("has_structured_doc") else "⚠️  缺 intent:/capability:"
        print(f"    doc质量   : {quality}")
    else:
        print(f"    module    : {h.get('module', '-')}")
    print(f"    capability: {h.get('capability') or '-'}")
    print(f"    matched   : {h['matched_tokens']}")
    bd = h.get("score_breakdown", {})
    if "bm25_orig" in bd:
        print(f"    score     : orig×2={bd['bm25_orig']} + expand={bd['bm25_expand']} + boost={bd['field_boost']}")
    else:
        print(f"    score     : bm25={bd.get('bm25_base', bd.get('bm25_orig', 0))} + boost={bd.get('field_boost', 0)}")
    if h.get("intent"):
        print(f"    intent    : {h['intent']}")
    if h.get("issues"):
        print(f"    issues    : {h['issues']}")
    if h.get("import_line"):
        print(f"    import    : {h['import_line']}")
    if h.get("usage_example"):
        print(f"    usage     : {h['usage_example']}")
    if h.get("doc_quality_hint"):
        print(f"    💡        : {h['doc_quality_hint'][:120]}")



if __name__ == "__main__":
    sys.exit(main())
