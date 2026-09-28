#!/usr/bin/env python3
"""harvest_experience.py: 经验自动沉淀器.

在 run_case.py 执行完成（PASS）后，自动从 case.py 中提取以下经验类条目，
增量追加到 <domain>/_common/_candidates.jsonl：

  experience_type = "popup"      弹窗处理（dismiss/close/skip 类）
  experience_type = "unstable"   不稳定修复（wait/retry/stable/timeout 类）
  experience_type = "pitfall"    踩坑记录（多轮探索才得出结论的 helper）
  experience_type = "anchor"     新增锚点正则（ANCHOR / PATTERN 大写常量）

设计原则：
  - 只追加 / 更新，不覆盖其他候选
  - 经验类条目 source="experience"，普通候选 source="scan"（两套并存）
  - 同一函数若已有 source="scan" 条目，补充 experience 标注而非新增行
  - 状态强制为 yellow（踩坑/弹窗/不稳定天然含 case 私有常量，需参数化后才沉淀）
  - 每条条目写入时间戳 + case 来源，便于 AI 溯源

被 run_case.py 在 PASS 后自动调用；也可 CLI 独立运行：

    PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/harvest_experience.py \
      outputs/test_cases/driving/case_driving_xxx/case.py

安全契约：
  - 绝不修改 case.py / helpers.py / vocab.yaml
  - 绝不删除 _candidates.jsonl 中已有行
  - 仅在所属 <domain>/_common/_candidates.jsonl 追加/更新经验条目
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import sys
import time
import warnings
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

warnings.filterwarnings("ignore", category=SyntaxWarning)

# ── 路径常量 ──────────────────────────────────────────────────────────
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[3]
CASES_ROOT = PROJECT_ROOT / "outputs" / "test_cases"

# ── 经验类函数识别规则 ────────────────────────────────────────────────

# 弹窗处理：函数名或函数体含这些关键词
POPUP_KEYWORDS_FN = re.compile(
    r"(dismiss|close|skip|cancel|popup|dialog|overlay|banner|float|浮层|弹窗|跳过|关闭|忽略)",
    re.I,
)
POPUP_KEYWORDS_BODY = re.compile(
    r"(dismiss_if_present|is_popup_present|popups\.|popup_text|dismiss_overlay"
    r"|click.*关闭|click.*跳过|click.*取消|click.*dismiss"
    r"|find\.text.*关闭|find\.text.*跳过)",
    re.I,
)

# 不稳定修复：多次等待/重试/容错
UNSTABLE_KEYWORDS_FN = re.compile(
    r"(wait|retry|stable|timeout|flaky|ensure|recover|repair|check|poll|稳定|等待|重试|恢复)",
    re.I,
)
UNSTABLE_KEYWORDS_BODY = re.compile(
    r"(wait_for_text|wait_for_page_change|wait_until_stable|stable_max_wait"
    r"|for.*retry|except.*continue|time\.sleep|max_wait|min_frames"
    r"|retry_count|try_count|attempt)",
    re.I,
)

# 踩坑/探索：函数有 docstring 且含"坑/注意/important/pitfall/workaround/hack"关键词
PITFALL_KEYWORDS_DOC = re.compile(
    r"(pitfall|坑|注意|important|workaround|hack|tricky|bypass|avoid"
    r"|多次|探索|trial|不稳定|偶发|概率|flaky|issue|fix|修复|修正)",
    re.I,
)

# 锚点常量：模块级大写常量 ANCHOR/PATTERN/REGEX
ANCHOR_CONSTANT = re.compile(r"^(ANCHOR|PATTERN|REGEX|REGEXP|TEXT|LOCATOR|SELECTOR)[_A-Z0-9]*$")

# 最小函数体行数
MIN_BODY_LINES = 3


# ── 经验类型判定 ──────────────────────────────────────────────────────

def _detect_experience_type(
    fn_name: str,
    body_src: str,
    docstring: str,
) -> Optional[str]:
    """判断函数属于哪种经验类型；None 表示非经验类候选."""
    # 1. 弹窗处理
    if POPUP_KEYWORDS_FN.search(fn_name) or POPUP_KEYWORDS_BODY.search(body_src):
        return "popup"

    # 2. 不稳定修复
    if UNSTABLE_KEYWORDS_FN.search(fn_name) or UNSTABLE_KEYWORDS_BODY.search(body_src):
        return "unstable"

    # 3. 踩坑记录（仅有 docstring 才认定，防止误判）
    if docstring and PITFALL_KEYWORDS_DOC.search(docstring):
        return "pitfall"

    return None


def _detect_anchor_constants(tree: ast.Module) -> List[Dict[str, Any]]:
    """从模块级提取 ANCHOR_XXX / PATTERN_XXX 大写常量（经验类锚点）."""
    results: List[Dict[str, Any]] = []
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for t in node.targets:
            if not isinstance(t, ast.Name):
                continue
            name = t.id
            if not ANCHOR_CONSTANT.match(name):
                continue
            # 取常量值（字符串常量才有意义）
            val = ""
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                val = node.value.value
            elif isinstance(node.value, ast.JoinedStr):
                val = "<f-string>"
            if val:
                results.append({
                    "constant_name": name,
                    "value_preview": val[:200],
                    "lineno": node.lineno,
                })
    return results


# ── 函数体提取 ────────────────────────────────────────────────────────

def _func_body_src(node: ast.FunctionDef, src_lines: List[str]) -> str:
    end = node.end_lineno or node.lineno
    return "\n".join(src_lines[node.lineno - 1: end])


def _func_hash(body_src: str) -> str:
    body_clean = re.sub(r"\s+", " ", body_src).strip()
    return hashlib.sha1(body_clean.encode("utf-8")).hexdigest()[:10]


# ── 从 case.py 中提取经验候选 ─────────────────────────────────────────

def extract_experience_candidates(case_path: Path) -> List[Dict[str, Any]]:
    """从 case.py 提取经验类候选（弹窗/不稳定/踩坑/锚点）.

    Returns:
        条目列表，每条含 experience_type / fn / snippet / docstring / lineno / hash 等字段
    """
    try:
        src = case_path.resolve().read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(src)
    except Exception as e:
        print(f"[harvest] ⚠️  解析失败 {case_path}: {e}", file=sys.stderr)
        return []

    src_lines = src.splitlines()
    try:
        case_rel = str(case_path.resolve().relative_to(PROJECT_ROOT))
    except ValueError:
        case_rel = str(case_path)
    case_name = case_path.parent.name
    # 尝试从 CASE_META 获取 domain
    domain = _extract_domain_from_case(tree, case_path)

    results: List[Dict[str, Any]] = []

    # 1. 函数级经验候选
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        # 排除 step 探针（_stepN_xxx）和 run()
        if node.name.startswith("_step") or node.name == "run":
            continue
        if (node.end_lineno or node.lineno) - node.lineno < MIN_BODY_LINES:
            continue

        body_src = _func_body_src(node, src_lines)
        docstring = ast.get_docstring(node) or ""
        exp_type = _detect_experience_type(node.name, body_src, docstring)
        if exp_type is None:
            continue

        h = _func_hash(body_src)
        results.append({
            "source": "experience",
            "experience_type": exp_type,
            "fn": node.name,
            "domain": domain,
            "case": case_rel,
            "case_name": case_name,
            "lineno": node.lineno,
            "end_lineno": node.end_lineno or node.lineno,
            "body_lines": (node.end_lineno or node.lineno) - node.lineno,
            "hash": h,
            "snippet": body_src[:400],
            "docstring": docstring[:300],
            "harvested_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })

    # 2. 锚点常量
    anchors = _detect_anchor_constants(tree)
    for anc in anchors:
        results.append({
            "source": "experience",
            "experience_type": "anchor",
            "fn": f"CONST:{anc['constant_name']}",
            "domain": domain,
            "case": case_rel,
            "case_name": case_name,
            "lineno": anc["lineno"],
            "end_lineno": anc["lineno"],
            "body_lines": 1,
            "hash": _func_hash(anc["value_preview"]),
            "snippet": f"{anc['constant_name']} = {anc['value_preview']!r}",
            "docstring": f"锚点常量（来自 {case_name}）",
            "harvested_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })

    return results


def _extract_domain_from_case(tree: ast.Module, case_path: Path) -> str:
    """从 CASE_META 或目录结构提取 domain."""
    # 优先从目录结构推断（test_cases/<domain>/case_<domain>_xxx/case.py）
    try:
        parts = case_path.relative_to(CASES_ROOT).parts
        if len(parts) >= 2:
            return parts[0]
    except ValueError:
        pass

    # 备选：从 CASE_META["domain"] 读
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id == "CASE_META":
                if isinstance(node.value, ast.Dict):
                    for k, v in zip(node.value.keys, node.value.values):
                        if (isinstance(k, ast.Constant) and k.value == "domain"
                                and isinstance(v, ast.Constant)):
                            return str(v.value)
    return "unknown"


# ── 增量写入 _candidates.jsonl ────────────────────────────────────────

def merge_into_candidates_jsonl(
    domain: str,
    new_entries: List[Dict[str, Any]],
    *,
    verbose: bool = True,
) -> int:
    """将经验类条目增量追加/更新到 <domain>/_common/_candidates.jsonl.

    合并策略：
    - 以 (fn, source="experience", experience_type) 为键去重
    - 若已存在相同 fn + experience_type 条目：
        - hash 相同 → 更新 harvested_at（保持新鲜度）+ 合并 cases 列表
        - hash 不同 → 保留旧条目并追加新变体（不删除，保留历史）
    - 新条目直接追加
    - 保留原有 source="scan" 条目不变
    - 返回新增/更新的条目数

    Status 赋值规则：
    - popup / unstable → yellow（含私有调用，参数化后可沉淀）
    - pitfall → yellow（需补完整 docstring 才沉淀）
    - anchor → yellow（常量需参数化）
    """
    target_dir = CASES_ROOT / domain / "_common"
    if not target_dir.exists():
        if verbose:
            print(f"[harvest] ⚠️  {domain}: _common 目录不存在，跳过", file=sys.stderr)
        return 0

    jsonl_path = target_dir / "_candidates.jsonl"

    # 读取现有内容
    existing_lines: List[str] = []
    meta_line: Optional[Dict] = None
    if jsonl_path.exists():
        for raw in jsonl_path.read_text(encoding="utf-8").splitlines():
            raw = raw.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except Exception:
                existing_lines.append(raw)
                continue
            if obj.get("_meta"):
                meta_line = obj
            else:
                existing_lines.append(raw)

    # 建立经验类索引（fn + experience_type → 行索引）
    exp_index: Dict[Tuple[str, str], int] = {}
    existing_parsed: List[Dict] = []
    for i, raw in enumerate(existing_lines):
        try:
            obj = json.loads(raw)
        except Exception:
            existing_parsed.append({})
            continue
        existing_parsed.append(obj)
        if obj.get("source") == "experience":
            key = (obj.get("fn", ""), obj.get("experience_type", ""))
            exp_index[key] = i

    added = 0
    updated = 0

    for entry in new_entries:
        # 赋予 status
        entry.setdefault("status", "yellow")
        entry.setdefault("status_desc",
            "🟡 经验沉淀（弹窗/不稳定/踩坑/锚点）：运行中自动发现，参数化后可沉淀到 helpers.py")
        entry.setdefault("issues", [
            f"source=experience ({entry.get('experience_type','unknown')}): "
            "需人工确认是否参数化沉淀到 helpers.py"
        ])
        entry.setdefault("fix_hints", [
            "补完整 docstring（intent/capability/suitable/unsuitable/origin）",
            "移除 case 私有常量引用（改为函数参数或从 ctx 取值）",
            "跑 verify --domain <domain> 确认 import 链可加载",
        ])

        key = (entry["fn"], entry.get("experience_type", ""))
        if key in exp_index:
            idx = exp_index[key]
            old = existing_parsed[idx]
            # 合并 cases
            old_cases = set(old.get("cases", [old.get("case", "")]))
            new_case = entry.get("case", "")
            merged_cases = sorted(old_cases | {new_case}) if new_case else sorted(old_cases)
            entry["cases"] = merged_cases

            if old.get("hash") == entry["hash"]:
                # hash 相同：仅更新时间戳和 cases
                old.update({
                    "harvested_at": entry["harvested_at"],
                    "cases": merged_cases,
                })
                existing_parsed[idx] = old
                updated += 1
            else:
                # hash 不同：追加新变体（保留历史）
                entry["fn"] = f"{entry['fn']}@{entry['hash'][:6]}"
                existing_parsed.append(entry)
                added += 1
        else:
            entry["cases"] = [entry.get("case", "")]
            existing_parsed.append(entry)
            exp_index[key] = len(existing_parsed) - 1
            added += 1

    if added == 0 and updated == 0:
        if verbose:
            print(f"[harvest] {domain}: 无新经验条目")
        return 0

    # 重写 _meta（更新统计）
    by_status = {"green": 0, "yellow": 0, "orange": 0, "red": 0}
    exp_counts: Dict[str, int] = {}
    for obj in existing_parsed:
        st = obj.get("status", "")
        if st in by_status:
            by_status[st] += 1
        et = obj.get("experience_type")
        if et:
            exp_counts[et] = exp_counts.get(et, 0) + 1

    if meta_line is None:
        meta_line = {}

    meta_line.update({
        "_meta": True,
        "domain": domain,
        "scanned_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "total": len(existing_parsed),
        "by_status": by_status,
        "by_experience_type": exp_counts,
        "status_legend": {
            "green":  "🟢 可原样沉淀: hash 主版本占比>=60% + 外部依赖全部可解析 + 无 case 私有 schema",
            "yellow": "🟡 参数化后可沉淀: 含 case 私有常量 / 弹窗处理 / 不稳定修复 / 踩坑经验，修复后即可",
            "orange": "🟠 需重构后才沉淀: 依赖其他 case 私有 helper",
            "red":    "🔴 不建议沉淀: 同名函数实现分歧大 / 含私有 schema URL / 写死坐标",
        },
        "experience_type_legend": {
            "popup":    "弹窗处理函数（dismiss/close/skip 相关）",
            "unstable": "不稳定修复函数（wait/retry/stable/timeout 相关）",
            "pitfall":  "踩坑记录（docstring 含 pitfall/注意/hack/多轮探索 关键词）",
            "anchor":   "锚点常量（ANCHOR_XXX / PATTERN_XXX 大写常量）",
        },
        "schema_hint": {
            "fn": "候选函数名 / CONST:常量名",
            "source": "scan=候选扫描器 | experience=经验自动沉淀器",
            "experience_type": "popup/unstable/pitfall/anchor（仅 source=experience 时有值）",
            "status": "沉淀难度: green/yellow/orange/red",
            "harvested_at": "最近一次经验沉淀时间（仅 source=experience）",
            "cases": "来源 case 文件列表",
            "snippet": "函数体首 400 字符",
        },
        "next_steps": [
            "(1) 查看 experience_type=popup/unstable/pitfall 的 yellow 条目",
            "(2) 人工评估是否值得参数化沉淀到 helpers.py",
            "(3) 补完整 docstring (intent/capability/suitable/unsuitable/origin)",
            "(4) 跑 verify --domain <domain> 确认 import 链",
            "(5) 沉淀后 BM25 索引在下次 common_method_search 时自动重建",
        ],
    })

    # 写回
    output_lines = [json.dumps(meta_line, ensure_ascii=False)]
    for obj in existing_parsed:
        if obj:  # 跳过解析失败的空行
            output_lines.append(json.dumps(obj, ensure_ascii=False))
    jsonl_path.write_text("\n".join(output_lines) + "\n", encoding="utf-8")

    if verbose:
        msg_parts = []
        if added:
            msg_parts.append(f"新增 {added} 条")
        if updated:
            msg_parts.append(f"更新 {updated} 条")
        exp_summary = ", ".join(f"{t}×{c}" for t, c in sorted(exp_counts.items()))
        print(
            f"[harvest] ✅ {domain}: {', '.join(msg_parts)} 经验条目"
            f"（{exp_summary}）→ {jsonl_path.relative_to(PROJECT_ROOT)}"
        )

    return added + updated


# ── 主入口 ────────────────────────────────────────────────────────────

def harvest_from_case(case_path: Path, *, verbose: bool = True) -> int:
    """从单个 case.py 提取经验并写入 _candidates.jsonl.

    Returns:
        新增/更新的条目数
    """
    case_path = case_path.resolve()
    if not case_path.exists():
        print(f"[harvest] ❌ case.py 不存在: {case_path}", file=sys.stderr)
        return 0

    entries = extract_experience_candidates(case_path)
    if not entries:
        if verbose:
            print(f"[harvest] {case_path.parent.name}: 未检测到经验类候选")
        return 0

    # 按 domain 分组（理论上一个 case.py 只属于一个 domain）
    by_domain: Dict[str, List[Dict]] = {}
    for e in entries:
        d = e.get("domain", "unknown")
        by_domain.setdefault(d, []).append(e)

    total = 0
    for domain, domain_entries in by_domain.items():
        if domain == "unknown":
            if verbose:
                print(f"[harvest] ⚠️  无法识别 domain，跳过 {len(domain_entries)} 条", file=sys.stderr)
            continue
        total += merge_into_candidates_jsonl(domain, domain_entries, verbose=verbose)

    return total


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(
        description="经验自动沉淀器：从 case.py/case_ios.py 提取弹窗/不稳定/踩坑经验并写入 _candidates.jsonl"
    )
    parser.add_argument("case", nargs="+", help="case.py 或 case_ios.py 路径（支持多个）")
    parser.add_argument("--quiet", action="store_true", help="静默模式")
    args = parser.parse_args(argv)

    total = 0
    for c in args.case:
        n = harvest_from_case(Path(c), verbose=not args.quiet)
        total += n

    if not args.quiet:
        print(f"\n[harvest] 共处理 {len(args.case)} 个 case，沉淀/更新 {total} 条经验条目")
    return 0


if __name__ == "__main__":
    sys.exit(main())
