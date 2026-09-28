#!/usr/bin/env python3
"""
Generate Markdown (.md) test-case document from AI-converted test case JSON structure.

This script replaces the previous XMind generator. It writes a single Markdown file
containing:

  1. BDD test cases organised by Feature path (heading hierarchy)
     - Feature: <顶级> / <二级> / ...
     - Scenario: xxx (priority + group tags)
     - Given / When / Then
  2. A trailing section "未自动化用例清单" that records cases which were skipped
     during conversion because their main capability is not automatable
     (A-class skip, see SKILL.md §3.0). These cases are **kept** in the document,
     not discarded, so that QA can do manual regression on them.
  3. A trailing section "部分步骤未自动化清单" that records individual steps
     stripped out from otherwise-convertible cases (B-class partial skip; e.g.
     intersection enlargement view / TTS broadcast content / multi-touch helper
     step). Each entry records which case + which step was stripped + why, so
     QA can complement with manual checks instead of silently losing coverage.
  4. A trailing section "回填信息清单" that records backfill information for each
     source test-case, mapping UID -> automation status / rate / case.py path /
     coverage scope. This enables downstream scripts (e.g. update_case_custom_fields.py
     from 用例管理平台-api skill) to batch-update the original text cases on 用例管理平台 platform
     with correct custom field values after the case.py is written and debugged.

Tree layout produced in markdown:

    # Feature: 所有用例

    ## Feature: <顶级>
    ### Feature: <二级> ...
    #### [Feature: [需xxx]]      <- grouping-tag sub-feature (auto, optional)

    ##### Scenario: <title>  `P0`
    - **Given**：...
      - **When**：<意图>（大致操作：...）
        - **Then**：...
      - **When**：...
        - **Then**：...

    ---
    # 未自动化用例清单（不可自动化 / 需手工回归）

    | 用例ID | 用例标题 | 不可达类别 | 原优先级 | 建议手工回归 |
    | --- | --- | --- | --- | --- |
    | ... | ... | ... | ... | ✅ 必须 |

    ---
    # 部分步骤未自动化清单（B 类：用例主体已转换，仅个别步骤剥离）

    | 用例ID | 用例标题 | 剥离的步骤 | 不可达类别 | 原优先级 | 建议手工回归 |
    | --- | --- | --- | --- | --- | --- |
    | ... | ... | 步骤3 红绿灯倒计时数值校验 | 实时数据精确值不可验证 | P1 | ⚠️ 推荐 |

Sorting rule (🔴 强制):
  同一 feature_path 下的 scenarios 按【分组标签 + Given 文本】联合排序，让需要相同
  环境/调度前提的用例自然相邻。given 句首已含分组标签时（如 "[需模拟导航] ..."），
  标签自然作为首位字典序排序键。详见 references/conversion_rules.md §7.4 / §7.5。

Usage:
    python generate_markdown.py <input_json> <output_md>

Input JSON formats supported:

  (1) Legacy list (BDD only, no skipped cases):
      [
        {
          "feature_path": [...],
          "scenarios": [...]
        }
      ]

  (2) Object with skipped cases (recommended):
      {
        "feature_groups": [
          {"feature_path": [...], "scenarios": [...]}
        ],
        "skipped": [                   # A class (整条跳过)
          {
            "case_id": "xxx",
            "title": "xxx",
            "reason": "车机模式",
            "priority": "P0"        // optional
          }
        ],
        "partial_skipped": [           # B class (单步剥离)
          {
            "case_id": "xxx",
            "title": "xxx",
            "step": "步骤3 验证红绿灯倒计时数值是否精确",
            "reason": "红绿灯倒计时数值",
            "priority": "P1"        // optional
          }
        ]
      }

Field constraints for each scenario:
  - given: 必须为非空陈述句（按 references §7.2 模板匹配）；含分组标签时写在句首方括号内
  - priority: 仅 P0/P1/P2/P3，不得包含分组标签
  - when/then: 只写正文，不带 When：/Then： 前缀；脚本会自动补前缀
  - then: 只能写可观察事实，严禁包含点击/输入/选择/返回/分享/复制等操作指令
  - steps: 长度 3~6；首步 when 含完整 schema/入口，第 2 步起写增量动作
"""

import json
import re
import sys


ALLOWED_PRIORITIES = {"P0", "P1", "P2", "P3"}
GROUP_TAG_PATTERN = re.compile(r"\[需[^\]]+\]")
GROUP_TAG_PREFIX_PATTERN = re.compile(r"^((?:\[需[^\]]+\])+)")
BDD_PREFIX_PATTERN = re.compile(r"^(When|Then)[：:]")
THEN_ACTION_PATTERN = re.compile(
    r"点击|输入(?!框)|选择|长按|拖动|滑动|上滑|下滑|返回|打开|关闭后|重启|重新启动|"
    r"分享到|分享至|识别二维码|扫描二维码|复制指南|复制到|发布动态(?!页面)|邀请好友|添加照片|添加文字"
)

# 建议手工回归级别对照（A 类跳过时使用）
REGRESSION_HINT_MAP = {
    "P0": "✅ 必须",
    "P1": "⚠️ 推荐",
    "P2": "⭕ 可选",
    "P3": "⭕ 可选",
}


def find_then_action_instruction(text):
    """Return the first operation-like phrase that should stay in When, not Then."""
    match = THEN_ACTION_PATTERN.search(text or "")
    return match.group(0) if match else ""


def has_group_tag(text):
    return bool(GROUP_TAG_PATTERN.search(text or ""))


def extract_leading_group_tags(given_text):
    """Return the concatenated [需xxx]... prefix at the start of given, or '' if none.

    Example: '[需模拟导航][需特殊车牌] 手机定位为...' -> '[需模拟导航][需特殊车牌]'
    """
    if not given_text:
        return ""
    match = GROUP_TAG_PREFIX_PATTERN.match(given_text)
    return match.group(1) if match else ""


# -------------------- Input normalisation --------------------

def normalize_input(raw):
    """Accept both legacy list-format and the new object-format.

    Returns a tuple (feature_groups, skipped_cases, partial_skipped_steps).
    """
    if isinstance(raw, list):
        return raw, [], []
    if isinstance(raw, dict):
        groups = raw.get("feature_groups") or raw.get("converted") or []
        skipped = raw.get("skipped") or raw.get("skipped_a") or []
        partial = (
            raw.get("partial_skipped")
            or raw.get("skipped_b")
            or raw.get("partial_skipped_steps")
            or []
        )
        backfill = raw.get("backfill") or []
        return groups, skipped, partial, backfill
    raise ValueError("input JSON must be a list or an object")


# -------------------- Validation --------------------

def validate_converted_data(feature_groups):
    """Fail fast for contract violations before writing markdown."""
    errors = []
    if not isinstance(feature_groups, list):
        errors.append("feature_groups: must be a list")
        return errors

    for group_index, group in enumerate(feature_groups):
        prefix = f"group[{group_index}]"
        feature_path = group.get("feature_path", []) or []
        if not isinstance(feature_path, list) or not feature_path:
            errors.append(f"{prefix}.feature_path: must be a non-empty list")
        else:
            for level_index, level in enumerate(feature_path):
                if has_group_tag(str(level)):
                    errors.append(
                        f"{prefix}.feature_path[{level_index}]: group tag must be in given, not feature_path: {level}"
                    )

        scenarios = group.get("scenarios", []) or []
        if not isinstance(scenarios, list):
            errors.append(f"{prefix}.scenarios: must be a list")
            continue

        for scenario_index, scenario in enumerate(scenarios):
            sprefix = f"{prefix}.scenarios[{scenario_index}]"
            title = scenario.get("title") or ""
            priority = scenario.get("priority") or ""
            given = scenario.get("given") or ""
            steps = scenario.get("steps", []) or []

            if not title:
                errors.append(f"{sprefix}.title: must be non-empty")

            if priority not in ALLOWED_PRIORITIES:
                errors.append(
                    f"{sprefix}.priority: must be one of {sorted(ALLOWED_PRIORITIES)}, got {priority!r}"
                )
            if has_group_tag(priority):
                errors.append(f"{sprefix}.priority: group tag must be in given, not priority: {priority}")

            labels = scenario.get("labels") or []
            if labels:
                if not isinstance(labels, list):
                    errors.append(f"{sprefix}.labels: must be a list if provided")
                else:
                    for label_index, label in enumerate(labels):
                        if has_group_tag(str(label)):
                            errors.append(
                                f"{sprefix}.labels[{label_index}]: group tag must be in given, not labels: {label}"
                            )

            if not given:
                errors.append(f"{sprefix}.given: must be non-empty")
            elif has_group_tag(given) and not given.startswith("[需"):
                errors.append(f"{sprefix}.given: group tag must appear at the beginning: {given}")

            if not isinstance(steps, list):
                errors.append(f"{sprefix}.steps: must be a list")
                continue
            if not (3 <= len(steps) <= 6):
                errors.append(f"{sprefix}.steps: must contain 3-6 items, got {len(steps)}")

            for step_index, step in enumerate(steps):
                stprefix = f"{sprefix}.steps[{step_index}]"
                when = step.get("when") or ""
                then = step.get("then") or ""
                if not when:
                    errors.append(f"{stprefix}.when: must be non-empty")
                elif BDD_PREFIX_PATTERN.match(when):
                    errors.append(
                        f"{stprefix}.when: do not include When prefix; generate_markdown.py adds it automatically"
                    )
                if not then:
                    errors.append(f"{stprefix}.then: must be non-empty")
                elif BDD_PREFIX_PATTERN.match(then):
                    errors.append(
                        f"{stprefix}.then: do not include Then prefix; generate_markdown.py adds it automatically"
                    )
                else:
                    action = find_then_action_instruction(then)
                    if action:
                        errors.append(
                            f"{stprefix}.then: assertion must not contain operation instruction {action!r}; "
                            "move the operation into when and keep then as observable facts only"
                        )

    return errors


# -------------------- Feature tree construction --------------------

def _ensure_subtree(parent_children, name):
    """Get or create a subtree node under parent_children."""
    if name not in parent_children:
        parent_children[name] = {"__children": {}, "__scenarios": []}
    return parent_children[name]


def build_feature_tree(feature_groups):
    """Aggregate feature_groups into a nested dict and dispatch grouping-tag buckets.

    Dispatch rule (see references/conversion_rules.md §7.5.8):
    - Scenarios whose `given` starts with `[需xxx]` tags are bucketed under a child
      feature node whose name equals the concatenated tag string.
    """
    feature_map = {}

    for group in feature_groups:
        path = group.get("feature_path", []) or ["未分类"]
        scenarios = group.get("scenarios", []) or []

        current = feature_map
        leaf = None
        for level in path:
            leaf = _ensure_subtree(current, level)
            current = leaf["__children"]

        if leaf is None:
            continue

        for sc in scenarios:
            given = sc.get("given") or ""
            tags = extract_leading_group_tags(given)
            if tags:
                tag_bucket = _ensure_subtree(leaf["__children"], tags)
                tag_bucket["__scenarios"].append(sc)
            else:
                leaf["__scenarios"].append(sc)

    return feature_map


# -------------------- Markdown rendering --------------------

def _heading_prefix(level):
    """Cap markdown heading level to 6 (`######`) but keep going visually below."""
    return "#" * min(level, 6)


def _format_feature_title(name):
    """Wrap raw feature name into `Feature: xxx` if not already prefixed."""
    if name.startswith(("Feature", "Scenario")):
        return name
    return f"Feature: {name}"


def _format_scenario_title(scenario):
    title = scenario.get("title") or ""
    if not title.startswith("Scenario"):
        title = f"Scenario: {title}"

    given_text = scenario.get("given", "") or ""
    leading_tags = extract_leading_group_tags(given_text)
    # 🔴 强制规则：将 Given 句首的方括号分组标签同步前缀到 Scenario 标题
    if leading_tags and not title.startswith(f"Scenario: {leading_tags}") \
            and leading_tags not in title:
        if title.startswith("Scenario: "):
            title = f"Scenario: {leading_tags} {title[len('Scenario: '):]}"
        elif title.startswith("Scenario:"):
            title = f"Scenario: {leading_tags} {title[len('Scenario:'):].lstrip()}"
        else:
            title = f"Scenario: {leading_tags} {title}"
    return title


def render_scenario(scenario, heading_level):
    title = _format_scenario_title(scenario)
    priority = scenario.get("priority") or "P0"
    given_text = scenario.get("given", "") or ""
    steps = scenario.get("steps", []) or []
    notes = (scenario.get("notes") or "").strip()
    # NOTE: `knowledge_gaps` 字段已废弃（旧版会在 Scenario 段尾渲染 blockquote）。
    # 转换时遇到画像/图谱缺失应基于已有知识 + 源用例原文推导补全，不再标记缺口。
    # 字段仍保留向后兼容，但**不再渲染**到 md 中，避免产物被未实现完成度噪音污染。

    lines = []
    lines.append(f"{_heading_prefix(heading_level)} {title}  `{priority}`")
    lines.append("")
    lines.append(f"- **Given**：{given_text}")
    for step in steps:
        when_text = (step.get("when") or "").strip()
        then_text = (step.get("then") or "").strip()
        lines.append(f"    - **When**：{when_text}")
        lines.append(f"        - **Then**：{then_text}")

    if notes:
        lines.append("")
        lines.append(f"> 备注：{notes}")

    lines.append("")
    return lines


def render_feature_subtree(name, subtree, heading_level):
    """Recursively render a feature subtree node + its scenarios in Markdown."""
    lines = []
    lines.append(f"{_heading_prefix(heading_level)} {_format_feature_title(name)}")
    lines.append("")

    # 先递归输出子 Feature
    for child_name, child_tree in subtree["__children"].items():
        lines.extend(render_feature_subtree(child_name, child_tree, heading_level + 1))

    # 🔴 强制规则：同一 feature_path 下的 scenarios 按【分组标签 + Given 文本】联合排序
    sorted_scenarios = sorted(
        subtree["__scenarios"],
        key=lambda s: (s.get("given") or "", s.get("title") or "")
    )
    for sc in sorted_scenarios:
        lines.extend(render_scenario(sc, heading_level + 1))

    return lines


def render_feature_groups(feature_groups):
    feature_map = build_feature_tree(feature_groups)

    lines = []
    lines.append("# Feature: 所有用例")
    lines.append("")

    for name, subtree in feature_map.items():
        lines.extend(render_feature_subtree(name, subtree, heading_level=2))

    return lines


# -------------------- Skipped (non-automatable) cases section --------------------

def render_skipped_section(skipped_cases):
    """Render the trailing 未自动化用例清单 table.

    Each entry should be a dict with optional fields:
        case_id, title, reason (不可达类别), priority, manual_regression
    Missing fields are filled with sensible defaults.
    """
    if not skipped_cases:
        # 即便没有跳过用例，也明确标注一段，便于阅读者确认"没遗漏"。
        return [
            "---",
            "",
            "# 未自动化用例清单（不可自动化 / 需手工回归）",
            "",
            "_本次转换没有命中 A 类不可自动化规则的用例。_",
            "",
        ]

    lines = [
        "---",
        "",
        "# 未自动化用例清单（不可自动化 / 需手工回归）",
        "",
        "| 用例ID | 用例标题 | 不可达类别 | 原优先级 | 建议手工回归 |",
        "| --- | --- | --- | --- | --- |",
    ]

    for case in skipped_cases:
        case_id = str(case.get("case_id") or case.get("id") or "").strip() or "-"
        title = str(case.get("title") or "").strip().replace("|", "\\|") or "-"
        reason = str(case.get("reason") or case.get("category") or "").strip() or "-"
        priority = str(case.get("priority") or "").strip() or "-"
        manual = case.get("manual_regression")
        if not manual:
            manual = REGRESSION_HINT_MAP.get(priority, "⭕ 可选")
        lines.append(f"| {case_id} | {title} | {reason} | {priority} | {manual} |")

    lines.append("")
    return lines


# -------------------- Partial-skipped (B-class step strip) section --------------------

# -------------------- Backfill (回填信息清单) section --------------------

def render_backfill_section(backfill_entries):
    """Render the trailing 回填信息清单 table.

    Each entry is a dict with:
        case_id: 源用例 UID
        status: 已自动化 / 部分自动化 / 无法自动化 / 待自动化
        rate: 自动化率（数字，如 100 / 50 / 0）
        case_path: case.py 相对路径（如 outputs/test_cases/sug/case_sug_brand_noresult_explain/case.py）
        coverage: 覆盖范围描述（如 "全部步骤" / "已覆盖：步骤1-3；未覆盖：步骤4"）
    """
    if not backfill_entries:
        return [
            "---",
            "",
            "# 回填信息清单（用于回填用例管理平台文本用例的自定义字段）",
            "",
            "_本次转换没有回填信息需要记录。_",
            "",
        ]

    lines = [
        "---",
        "",
        "# 回填信息清单（用于回填用例管理平台文本用例的自定义字段）",
        "",
        "| 源用例 UID | UI自动化状态 | UI自动化率 | UI自动化用例路径 | 覆盖范围 |",
        "| --- | --- | --- | --- | --- |",
    ]

    for entry in backfill_entries:
        case_id = str(entry.get("case_id") or "").strip() or "-"
        status = str(entry.get("status") or "").strip() or "-"
        rate = str(entry.get("rate") or "").strip() or "-"
        case_path = str(entry.get("case_path") or "").strip().replace("|", "\\|") or "-"
        coverage = str(entry.get("coverage") or "").strip().replace("|", "\\|") or "-"
        lines.append(f"| {case_id} | {status} | {rate} | {case_path} | {coverage} |")

    lines.append("")
    return lines


def render_partial_skipped_section(partial_skipped_steps):
    """Render the trailing 部分步骤未自动化清单 table (B-class step strip).

    Each entry should be a dict with optional fields:
        case_id, title, step (被剥离的步骤描述), reason (不可达类别),
        priority, manual_regression
    Missing fields are filled with sensible defaults.

    与 A 类清单的根本区别：A 类是整条用例不进 BDD；B 类是用例已转换到 BDD 中，
    但里头**个别步骤**被剥离了；本表格逐步骤记录"是哪条用例的哪一步被剥离"，
    QA 在跑完 BDD 自动化后可以拿这张表去补做对应的人工核验，避免静默丢失覆盖。
    """
    if not partial_skipped_steps:
        return [
            "---",
            "",
            "# 部分步骤未自动化清单（用例主体已转换，仅个别步骤剥离）",
            "",
            "_本次转换没有 B 类步骤剥离记录。_",
            "",
        ]

    lines = [
        "---",
        "",
        "# 部分步骤未自动化清单（B 类：用例主体已转换，仅个别步骤剥离）",
        "",
        "| 用例ID | 用例标题 | 剥离的步骤 | 不可达类别 | 原优先级 | 建议手工回归 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]

    for entry in partial_skipped_steps:
        case_id = str(entry.get("case_id") or entry.get("id") or "").strip() or "-"
        title = str(entry.get("title") or "").strip().replace("|", "\\|") or "-"
        step = str(entry.get("step") or entry.get("step_desc") or "").strip().replace("|", "\\|") or "-"
        reason = str(entry.get("reason") or entry.get("category") or "").strip() or "-"
        priority = str(entry.get("priority") or "").strip() or "-"
        manual = entry.get("manual_regression")
        if not manual:
            manual = REGRESSION_HINT_MAP.get(priority, "⭕ 可选")
        lines.append(f"| {case_id} | {title} | {step} | {reason} | {priority} | {manual} |")

    lines.append("")
    return lines


# -------------------- Entrypoint --------------------

def create_markdown(input_json_path, output_md_path):
    with open(input_json_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    feature_groups, skipped_cases, partial_skipped_steps, backfill_entries = normalize_input(raw)

    validation_errors = validate_converted_data(feature_groups)
    if validation_errors:
        print("Converted JSON validation failed:", file=sys.stderr)
        for error in validation_errors:
            print(f"  - {error}", file=sys.stderr)
        sys.exit(2)

    body_lines = render_feature_groups(feature_groups)
    skipped_lines = render_skipped_section(skipped_cases)
    partial_lines = render_partial_skipped_section(partial_skipped_steps)
    backfill_lines = render_backfill_section(backfill_entries)

    content = "\n".join(body_lines + skipped_lines + partial_lines + backfill_lines).rstrip() + "\n"

    with open(output_md_path, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"Markdown file generated: {output_md_path}")
    print(f"  · feature_groups: {len(feature_groups)}")
    print(f"  · skipped (A-class) cases: {len(skipped_cases)}")
    print(f"  · partial_skipped (B-class) steps: {len(partial_skipped_steps)}")
    print(f"  · backfill entries: {len(backfill_entries)}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} <input_json> <output_md>")
        sys.exit(1)
    create_markdown(sys.argv[1], sys.argv[2])
