#!/bin/bash
# scan.sh: 扫描候选公共方法（更新 _candidates.jsonl + 重建 BM25 索引）
# 用法: bash scan.sh [domain]
#   domain 缺省时全量扫描所有模块
#
# 示例:
#   bash scan.sh bike
#   bash scan.sh          # 全量

set -e
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)"

DOMAIN="${1:-}"
SCRIPT="$(dirname "$0")/../../vigil-script-authoring/scripts/scan_common_candidates.py"

if [[ -n "$DOMAIN" ]]; then
    echo "📂 扫描 domain: $DOMAIN"
    PYTHONPATH=. .venv/bin/python $SCRIPT scan --domain "$DOMAIN"
    echo ""
    echo "📊 构建 BM25 索引..."
    PYTHONPATH=. .venv/bin/python $SCRIPT build-index --domain "$DOMAIN"
else
    echo "📂 全量扫描..."
    PYTHONPATH=. .venv/bin/python $SCRIPT all
fi

echo ""
echo "✅ 完成！候选清单: outputs/test_cases/DOMAIN/_common/_candidates.jsonl"
echo "   首行 _meta 包含 status_legend 说明，直接读 jsonl 即可理解四色状态。"
