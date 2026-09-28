#!/usr/bin/env python3
"""eval_batch.py: 批量运行标准测试场景，输出检索质量报告.

用法:
    PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-knowledge-curation/scripts/eval_batch.py

    # 与 baseline 对比（先跑一次保存，再改完 vocab 后跑一次对比）
    PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-knowledge-curation/scripts/eval_batch.py --save-baseline
    PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-knowledge-curation/scripts/eval_batch.py --compare

详见: references/search-eval-playbook.md §2
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ── 路径 ──────────────────────────────────────────────────────────────
SKILL_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SKILL_ROOT.parents[2]
CMS_SCRIPT = PROJECT_ROOT / ".workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py"
BASELINE_PATH = SKILL_ROOT / "scripts" / ".eval_baseline.json"

# ── 标准测试场景集（见 search-eval-playbook.md §2）────────────────────
SCENARIOS: List[Dict[str, Any]] = [
    {
        "id": "S1",
        "desc": "弹窗关闭（全局 adopted 方法在 Top-3 内）",
        "keywords": ["dismiss", "弹窗", "close", "popup"],
        "domain": "walk",
        "expected_top1_fn_contains": None,  # Top-1 可以是含 dismiss 的候选函数
        "expected_cap_top1": "popup.dismiss",
        "check": "popup.dismiss 应为 Top-1 capability；adopted 方法应在 Top-3 内",
    },
    {
        "id": "S2",
        "desc": "等待算路（等待类函数精准召回）",
        "keywords": ["wait", "route", "算路", "等待"],
        "domain": "walk",
        "expected_cap_top1": "wait.route",
        "expected_top1_fn_contains": "route",
        "check": "route 相关函数应命中",
    },
    {
        "id": "S3",
        "desc": "按钮定位（通用定位能力）",
        "keywords": ["locate", "button", "定位", "按钮"],
        "domain": "walk",
        "expected_cap_top1": "button.locate",
        "expected_top1_fn_contains": None,
        "check": "button.locate 应为 Top-1 capability",
    },
    {
        "id": "S4",
        "desc": "POI 搜索（搜索函数召回）",
        "keywords": ["search", "poi", "搜索"],
        "domain": "walk",
        "expected_cap_top1": "search.poi_first",
        "expected_top1_fn_contains": "search",
        "check": "search 相关函数应命中",
    },
    {
        "id": "S5",
        "desc": "taxi 弹窗（domain 专属 capability 优先）",
        "keywords": ["dismiss", "弹窗", "popup"],
        "domain": "taxi",
        "expected_cap_top1": "taxi.popup.dismiss",
        "expected_top1_fn_contains": None,
        "check": "taxi 专属弹窗 capability 应排第一",
    },
    {
        "id": "S6",
        "desc": "登录校验（全局 lifecycle 方法）",
        "keywords": ["assert", "logged", "登录", "校验"],
        "domain": "walk",
        "expected_cap_top1": "login.check",
        "expected_top1_fn_contains": "logged",
        "check": "assert_logged_in [adopted] 应命中",
    },
    {
        "id": "S7",
        "desc": "首页等待（冷启动类方法）",
        "keywords": ["home", "wait", "首页", "加载"],
        "domain": "walk",
        "expected_cap_top1": "home.wait_for",
        "expected_top1_fn_contains": None,
        "check": "home 相关方法应命中",
    },
    {
        "id": "S8",
        "desc": "daijia domain 隔离（walk 函数不应排前）",
        "keywords": ["dismiss", "弹窗"],
        "domain": "daijia",
        "expected_cap_top1": "daijia.popup.dismiss",
        "expected_top1_fn_contains": None,
        "check": "daijia 专属 capability 应排第一",
    },
]


def _load_search_module():
    spec = importlib.util.spec_from_file_location("cms", CMS_SCRIPT)
    if not spec or not spec.loader:
        raise RuntimeError(f"找不到 common_method_search.py: {CMS_SCRIPT}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_scenario(mod, scenario: dict) -> dict:
    """运行单个场景，返回结果字典."""
    kws = scenario["keywords"]
    dom = scenario["domain"]
    try:
        r = mod.search(kws, domain=dom, top_k=3, include_private=False)
        cap_scores = r["query"].get("cap_scores", [])
        top1_cap = cap_scores[0]["id"] if cap_scores else None
        public_hits = r["public_hits"]
        top1_fn = public_hits[0]["fn"] if public_hits else None
        top1_status = public_hits[0]["status"] if public_hits else None
        top1_score = public_hits[0]["score"] if public_hits else 0
        expanded_count = len(r["query"]["expanded"])

        # 判断是否达到预期
        cap_ok = (top1_cap == scenario.get("expected_cap_top1")) if scenario.get("expected_cap_top1") else True
        fn_ok = (
            (scenario["expected_top1_fn_contains"] in (top1_fn or ""))
            if scenario.get("expected_top1_fn_contains") else True
        )
        passed = cap_ok and fn_ok

        return {
            "id": scenario["id"],
            "desc": scenario["desc"],
            "passed": passed,
            "cap_ok": cap_ok,
            "fn_ok": fn_ok,
            "top1_cap": top1_cap,
            "expected_cap": scenario.get("expected_cap_top1"),
            "top1_fn": top1_fn,
            "top1_status": top1_status,
            "top1_score": top1_score,
            "expanded_count": expanded_count,
            "all_caps": [c["id"] for c in cap_scores],
            "top3_fns": [(h["fn"], h["status"], round(h["score"], 1)) for h in public_hits[:3]],
        }
    except Exception as e:
        return {
            "id": scenario["id"],
            "desc": scenario["desc"],
            "passed": False,
            "error": str(e),
        }


def print_report(results: List[dict], baseline: Optional[dict] = None) -> int:
    """打印报告，返回失败场景数."""
    pass_count = sum(1 for r in results if r.get("passed"))
    fail_count = len(results) - pass_count

    print(f"\n{'='*70}")
    print(f"  检索质量评估报告  {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*70}")
    print(f"  总场景: {len(results)}  ✅ 通过: {pass_count}  ❌ 失败: {fail_count}")
    print(f"{'='*70}\n")

    for r in results:
        status = "✅" if r.get("passed") else "❌"
        sid = r["id"]
        desc = r["desc"]

        if "error" in r:
            print(f"{status} {sid} {desc}")
            print(f"     错误: {r['error']}")
            continue

        # 与 baseline 对比
        baseline_info = ""
        if baseline and sid in baseline:
            b = baseline[sid]
            b_fn = b.get("top1_fn", "-")
            if b_fn != r.get("top1_fn"):
                arrow = "→"
                baseline_info = f"  [baseline: {b_fn} {arrow} {r.get('top1_fn')}]"

        cap_mark = "✅" if r.get("cap_ok") else "❌"
        fn_mark = "✅" if r.get("fn_ok") else "❌"

        print(f"{status} {sid} {desc}{baseline_info}")
        print(f"     capability Top-1: {cap_mark} {r.get('top1_cap','?')}  "
              f"(期望: {r.get('expected_cap', 'any')})")
        print(f"     函数 Top-1: {fn_mark} {r.get('top1_fn','-')} "
              f"[{r.get('top1_status','-')}] score={r.get('top1_score',0):.1f}")
        print(f"     扩展词数: {r.get('expanded_count',0)}  "
              f"Top-3: {[(fn, st) for fn,st,_ in r.get('top3_fns',[])[:3]]}")
        print()

    if fail_count > 0:
        print(f"{'='*70}")
        print(f"  ❌ {fail_count} 个场景未达预期，详见 references/search-eval-playbook.md §3 诊断")
        print(f"{'='*70}\n")

    return fail_count


def save_baseline(results: List[dict]) -> None:
    baseline = {
        r["id"]: {
            "top1_cap": r.get("top1_cap"),
            "top1_fn": r.get("top1_fn"),
            "top1_score": r.get("top1_score"),
            "expanded_count": r.get("expanded_count"),
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        for r in results
    }
    BASELINE_PATH.write_text(json.dumps(baseline, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✅ baseline 已保存到 {BASELINE_PATH.relative_to(PROJECT_ROOT)}")


def load_baseline() -> Optional[dict]:
    if not BASELINE_PATH.exists():
        return None
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="批量运行检索质量评估场景")
    parser.add_argument("--save-baseline", action="store_true", help="运行后保存结果为 baseline")
    parser.add_argument("--compare", action="store_true", help="与 baseline 对比输出 diff")
    parser.add_argument("--ids", help="只运行指定场景 id（逗号分隔，如 S1,S3,S5）")
    args = parser.parse_args(argv)

    print("加载检索模块...")
    mod = _load_search_module()

    # 筛选场景
    scenarios = SCENARIOS
    if args.ids:
        wanted = {s.strip().upper() for s in args.ids.split(",")}
        scenarios = [s for s in SCENARIOS if s["id"] in wanted]
        if not scenarios:
            print(f"未找到场景 {wanted}，可用: {[s['id'] for s in SCENARIOS]}")
            return 1

    # 运行
    print(f"运行 {len(scenarios)} 个场景...\n")
    results = [run_scenario(mod, s) for s in scenarios]

    # 加载 baseline（如有）
    baseline = load_baseline() if args.compare else None

    # 报告
    fail_count = print_report(results, baseline)

    # 保存 baseline
    if args.save_baseline:
        save_baseline(results)

    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
