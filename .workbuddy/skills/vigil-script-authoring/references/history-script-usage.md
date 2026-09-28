# history-script-usage.md

> 如何检索并参考历史 case 中的操作片段，避免把业务相似流程过早抽象到 toolbox。

## 1. 为什么不直接抽 toolbox

业务相似操作（"打开搜索"、"点击某个 tab 跳转某页"、"展开抽屉"）的形态会随版本变化：图标改 / 文案改 / id 改。

把它们抽到 `vigil_toolbox` 会让 toolbox 快速膨胀且业务化，难以维护。**正确的做法是把它们留在历史 case 里**，新 case 通过索引检索后复制改写。

只有 **业务无关、跨 case 可稳定复用** 的能力（bbox 几何、OCR 行排序、点击策略、稳定等待）才进 toolbox。

## 2. `@operation` 注释规范

每段值得复用的 helper 上方贴一组 `# @operation` 注释：

```python
# @operation id=open_search_from_home
# @operation from=MainMapPage
# @operation to=SearchInputPage
# @operation intent=打开首页搜索框
# @operation anchors=搜索,search_icon
# @operation stability=xml+ocr+template
# @operation asset=assets/templates/search_icon.png
def _open_search_from_home(ctx):
    search_box = find.text(r"^搜索").or_template("search_icon")
    ctx.tap(search_box)
    ctx.expect_text_exists(r"搜索地点|搜索商户")
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | ✅ | 操作唯一标识 |
| `from` | ✅ | 起始页面 ID（与 `specs/pages/` 对齐）|
| `to` | ✅ | 目标页面 ID |
| `intent` | ✅ | 一句话意图（中文或英文）|
| `anchors` | 可选 | 检索关键词，逗号分隔 |
| `stability` | 可选 | 该 helper 依赖的证据组合 |
| `asset` | 可选 | 依赖的模板图相对路径 |

## 3. 索引构建

```bash
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/case_index.py build outputs/test_cases --out operation_index.json
```

输出 JSON 数组，每条对应一个 helper：

```json
{
  "id": "open_search_from_home",
  "from": "MainMapPage",
  "to": "SearchInputPage",
  "intent": "打开首页搜索框",
  "anchors": ["搜索", "search_icon"],
  "stability": "xml+ocr+template",
  "function": "_open_search_from_home",
  "case_file": "outputs/scripts/poi/case_001/case.py",
  "lineno": 27
}
```

## 4. 检索

```bash
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/case_index.py search \
    --index operation_index.json \
    --from-page MainMapPage \
    --to-page SearchInputPage
```

或按意图 / 锚点：

```bash
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/case_index.py search --intent "打开搜索"
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/case_index.py search --anchors 搜索,search_icon
```

## 5. 复制改写流程

1. 检索得到候选 operation 列表；
2. 打开 `case_file:lineno`，**复制整段 helper 函数**到当前 `case.py`；
3. 按当前 case 的实际差异修改：关键词、点击策略、断言；
4. 修改后的 helper 保留 `# @operation` 注释（如果它仍有复用价值），**id 字段建议在前面加上当前 case 前缀避免冲突**；
5. 跑通 ≥ 10 次后重建索引。

**不要直接 import 别的 case 里的函数**：case 之间应当互相隔离。

## 6. 何时升级为 toolbox

只有同时满足以下条件，再考虑把某段历史 helper 上升到 `vigil_toolbox`：

- 出现频率 ≥ 5 个不同 case；
- 每次复制都几乎不修改（差异仅来自参数）；
- 不依赖任何业务术语 / 资产；
- 升级后能给一个清晰的 API 名字（input / output 都是标准对象）。

例：`group_lines_to_cards` / `expand_to_parent_card` / `merge_nearby_ocr_lines` 已经满足条件，因此进入 toolbox；而 `_open_search_from_home` 不满足（依赖 "搜索" 文案 / 搜索图标资产），仍以 operation 形式留在 case 里。
