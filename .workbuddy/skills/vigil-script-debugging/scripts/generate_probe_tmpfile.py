#!/usr/bin/env python3
"""generate_probe_tmpfile.py: Figma 走查探针骨架生成器.

在 outputs/figma_probe_tmpfile/<wf-id>/ 下生成临时探针文件 tmp_probe.py。

探针文件与正式 case.py 的区别:
  - 不追求稳定性, 允许裸 sleep, 允许写死坐标
  - 不做 lint 检查, 不提交 git
  - 以「快速到达目标页面并截图」为唯一目标
  - 每次重新生成会覆盖已有文件

用法:
    python generate_probe_tmpfile.py \\
        --workflow-id wf-e16172a1 \\
        --page-id "3965:3352" \\
        --page-desc "打车多方案页" \\
        --schema "mapapp://map/routeplan?type=taxi" \\
        --out outputs/figma_probe_tmpfile/wf-e16172a1/

    # 也可以不指定 schema，生成空骨架，让 AI 填写探针逻辑
    python generate_probe_tmpfile.py \\
        --workflow-id wf-e16172a1 \\
        --page-id "3965:3352" \\
        --page-desc "打车多方案页"
"""
from __future__ import annotations

import argparse
import datetime
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[4]

_PROBE_TEMPLATE = '''"""
Figma 走查临时探针 — {workflow_id} / {page_id}

⚠️ 本文件是临时一次性探针，不追求稳定性，不做 lint 检查，不提交 git。
   以「快速到达目标页面并截图」为唯一目标。
   修改/重新生成会覆盖此文件。

生成时间: {created_at}
页面描述: {page_desc}
"""
import os
import time
import logging

from outputs.vigil_toolbox import schema_jump

logger = logging.getLogger(__name__)


PROBE_META = {{
    "workflow_id": "{workflow_id}",
    "page_id": "{page_id}",
    "page_desc": "{page_desc}",
    "save_dir": "{save_dir}",
    "created_at": "{created_at}",
}}


def _probe_navigate(ctx):
    """快速导航到目标页面.

    策略优先级（按顺序尝试）:
      1. schema 直跳（最快，推荐）
      2. 从首页逐步点击导航
      3. 其他路径
    """
    # ── 方式 1: schema 直跳（推荐，优先使用）─────────────────────────
    # 参考 outputs/vigil_toolbox/schema_jump.py 中的封装方法
    # 参考 knowledge/app_schema/mapapp协议.md 手动构造
    #
    # 示例（按实际页面修改）:
{navigate_code}


def _probe_snapshot(ctx):
    """截图保存到本地."""
    save_dir = PROBE_META["save_dir"]
    os.makedirs(save_dir, exist_ok=True)

    page_id_safe = PROBE_META["page_id"].replace(":", "_")
    save_path = os.path.join(save_dir, f"{{page_id_safe}}_actual.png")

    try:
        # 优先使用 ctx.snapshot_and_save（框架暴露的接口）
        ctx.snapshot_and_save(path=save_path)
        logger.info(f"截图已保存: {{save_path}}")
    except (AttributeError, TypeError):
        # 退化：直接 capture 后保存
        screen = ctx.capture()
        screen.save(save_path)
        logger.info(f"截图已保存（退化模式）: {{save_path}}")

    return save_path


def run(ctx):
    """探针主流程."""
    try:
        _probe_navigate(ctx)
        time.sleep(1)  # 等待页面稳定（临时探针允许裸 sleep）
        _probe_snapshot(ctx)
    finally:
        pass  # 探针不做现场清理
'''

# 默认 navigate 代码（当 --schema 未提供时）
_DEFAULT_NAVIGATE = '''\
    # TODO: 填写导航到目标页面的逻辑
    # 示例 1: schema 直跳打车页
    # schema_jump.taxi(ctx,
    #     origin={"name": "示例起点", "latitude": 0.00, "longitude": 0.00},
    #     dest={"name": "天安门", "latitude": 39.91, "longitude": 116.40}
    # )
    #
    # 示例 2: schema 直跳路线规划
    # schema_jump.routeplan(ctx, type="drive",
    #     from_name="示例起点", from_coord="0.00,0.00",
    #     to_name="天安门", to_coord="39.91,116.40"
    # )
    #
    # 示例 3: raw schema
    # schema_jump.raw(ctx, "mapapp://map/maphome?tabIndex=4")
    raise NotImplementedError("请填写导航逻辑")'''

# 当提供 --schema 时生成的 navigate 代码
_SCHEMA_NAVIGATE = '''\
    schema_jump.raw(ctx, "{schema}")'''


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 Figma 走查临时探针骨架")
    parser.add_argument("--workflow-id", required=True, help="Figma workflow ID（如 wf-e16172a1）")
    parser.add_argument("--page-id", required=True, help="Figma 节点 ID（如 3965:3352）")
    parser.add_argument("--page-desc", default="", help="页面描述（如 打车多方案页）")
    parser.add_argument(
        "--schema",
        default="",
        help="mapapp:// schema URL（如 mapapp://map/routeplan?type=taxi），不提供时生成空骨架",
    )
    parser.add_argument(
        "--save-dir",
        default="",
        help="截图保存目录，不提供时自动推断为 /tmp/<workflow_id>-shots/",
    )
    parser.add_argument(
        "--out",
        default="",
        help="探针文件输出目录，不提供时自动推断为 outputs/figma_probe_tmpfile/<workflow_id>/",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        default=True,
        help="是否覆盖已有探针文件（默认 True）",
    )
    args = parser.parse_args(argv)

    # 推断输出目录
    if args.out:
        out_dir = Path(args.out)
    else:
        out_dir = PROJECT_ROOT / "outputs" / "figma_probe_tmpfile" / args.workflow_id

    out_dir.mkdir(parents=True, exist_ok=True)
    probe_path = out_dir / "tmp_probe.py"

    if probe_path.exists() and not args.overwrite:
        print(f"[warn] 探针文件已存在（--overwrite=False 跳过）: {probe_path}", file=sys.stderr)
        return 0

    # 推断截图保存目录
    save_dir = args.save_dir if args.save_dir else f"/tmp/{args.workflow_id}-shots"

    # 生成 navigate 代码
    if args.schema:
        navigate_code = _SCHEMA_NAVIGATE.format(schema=args.schema)
    else:
        navigate_code = _DEFAULT_NAVIGATE

    # 渲染模板
    created_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    content = _PROBE_TEMPLATE.format(
        workflow_id=args.workflow_id,
        page_id=args.page_id,
        page_desc=args.page_desc or args.page_id,
        save_dir=save_dir,
        created_at=created_at,
        navigate_code=navigate_code,
    )

    probe_path.write_text(content, encoding="utf-8")
    print(f"已生成探针文件: {probe_path}")
    print(f"截图保存目录: {save_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
