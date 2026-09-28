#!/bin/bash
# search.sh: 语义检索公共方法
# 用法: bash search.sh "popup,dismiss,弹窗" [domain] [top_k]
#
# 示例:
#   bash search.sh "popup,close,弹窗" bike
#   bash search.sh "enter,bus,公交" bus 5

set -e
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)"

KEYWORDS="${1:?用法: bash search.sh \"kw1,kw2,...\" [domain] [top_k]}"
DOMAIN="${2:-}"
TOP_K="${3:-10}"
SCRIPT="$(dirname "$0")/../../vigil-script-authoring/scripts/common_method_search.py"

CMD="PYTHONPATH=. .venv/bin/python $SCRIPT --keywords \"$KEYWORDS\" --top-k $TOP_K"
[[ -n "$DOMAIN" ]] && CMD="$CMD --domain $DOMAIN"

echo "🔍 搜索: $KEYWORDS  domain=${DOMAIN:-_global}  top_k=$TOP_K"
echo "---"
eval $CMD
