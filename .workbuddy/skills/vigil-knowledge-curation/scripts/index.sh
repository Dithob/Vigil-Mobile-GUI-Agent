#!/bin/bash
# index.sh: 查询历史 @operation 操作片段（CLI 等价 MCP case_index_search）
# 用法: bash index.sh [from_page] [to_page] [intent] [anchors]
#
# 示例:
#   bash index.sh MapStateCarRoute ToolboxPanel
#   bash index.sh "" "" "收藏" "收藏,star"
#   bash index.sh HomePage ""

set -e
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)"

FROM_PAGE="${1:-}"
TO_PAGE="${2:-}"
INTENT="${3:-}"
ANCHORS="${4:-}"
SCRIPT="$(dirname "$0")/../../vigil-script-authoring/scripts/case_index.py"
INDEX="operation_index.json"

echo "🔄 重建 @operation 索引..."
PYTHONPATH=. .venv/bin/python $SCRIPT build outputs/test_cases --out "$INDEX"

CMD="PYTHONPATH=. .venv/bin/python $SCRIPT search --index $INDEX"
[[ -n "$FROM_PAGE" ]] && CMD="$CMD --from-page $FROM_PAGE"
[[ -n "$TO_PAGE" ]] && CMD="$CMD --to-page $TO_PAGE"
[[ -n "$INTENT" ]] && CMD="$CMD --intent \"$INTENT\""
[[ -n "$ANCHORS" ]] && CMD="$CMD --anchors \"$ANCHORS\""

echo "🔍 搜索 @operation: from=$FROM_PAGE to=$TO_PAGE intent=$INTENT anchors=$ANCHORS"
echo "---"
eval $CMD

echo ""
echo "💡 提示: 历史操作片段用于参考实现，复制到当前 case.py 后按需修改。"
echo "   与 common_method_search 的区别:"
echo "   - index.sh: 找页面跳转 A→B 的操作步骤实现代码"
echo "   - search.sh: 找可直接 import 调用的公共方法函数"
