#!/bin/bash
# verify.sh: 校验 DOMAIN/_common/helpers.py import 链 + 元数据合规
# 用法: bash verify.sh [domain]
#   domain 缺省时校验所有模块
#
# 示例:
#   bash verify.sh bike
#   bash verify.sh         # 全量

set -e
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)"

DOMAIN="${1:-}"
SCRIPT="$(dirname "$0")/../../vigil-script-authoring/scripts/scan_common_candidates.py"

CMD="PYTHONPATH=. .venv/bin/python $SCRIPT verify"
[[ -n "$DOMAIN" ]] && CMD="$CMD --domain $DOMAIN"

echo "🔍 校验 helpers.py: ${DOMAIN:-全量}"
echo "---"
$CMD

echo ""
echo "✅ 若全部显示 import OK，沉淀成功。"
echo "⚠️  若有 ❌ 报错，说明 import 链有问题，需修复后重新验证。"
