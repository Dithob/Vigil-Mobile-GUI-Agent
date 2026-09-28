# known-problems.md

> 被测应用常见 UI 自动化稳定性问题与推荐解法。详细背景见根方案文档 `docs/architecture.md` 第 6 节。

## 1. OCR 匹配动态文字太死板

**症状**：

```python
ctx.tap(find.ocr(r"天安门广场 1.2公里"))   # ❌
```

距离每天 / 每个定位不同；OCR 还可能把 "公里" 识别成 "公星"；POI 名后面经常跟广告 / 评分 / 营业状态。

**解法**：拆 "稳定语义 + 类型化正则"，不匹配整句；点击时上升到父卡片。

```python
POI_NAME_PATTERN = re.compile(r"天安门|天安门广场")
DISTANCE_PATTERN = re.compile(r"\d+(\.\d+)?\s*(米|公里|m|km|公[里星])")

screen = ctx.capture()
poi_lines = screen.find_ocr_lines(POI_NAME_PATTERN)
ctx.expect(poi_lines, "未找到目标 POI")
card = layout.expand_to_parent_card(poi_lines[0].bbox, screen)
ctx.tap(card.click_target(prefer="card_safe_area"))
```

工具：`vigil_toolbox.ocr.normalize_text` / `assertions.assert_distance_like` / `layout.expand_to_parent_card`。

---

## 2. 大模型错误地用模板匹配特定文字

**症状**：把 "美食榜"、"去这里" 文字截图做成模板。

**解法**：文字一律用 OCR / XML；模板仅用于稳定图形（搜索图标、定位按钮、指北针、返回箭头、路线 icon、地图 marker）。

`lint_case.py` 会通过 `VIGIL-LINT-003` 直接拦截疑似文字模板。

---

## 3. OCR 文本 bbox 正中间点击不到

**症状**：OCR 命中 "路线" 文字 bbox，点中心无反应；POI 卡片 bbox 大，中心可能被浮层遮挡。

**解法**：不要直接点 OCR bbox 中心，先转 ClickTarget。

```python
line = screen.find_text(r"天安门")
card = layout.expand_to_parent_card(line.bbox, screen)
ctx.tap(card.click_target(prefer="card_safe_area"))
```

策略对照见 `perception-strategy.md` 第 4 节。

---

## 4. 搜索结果排序变化

**症状**：希望点击 "第一条美食榜"，但第一条经常变成广告 / 推荐 / 附近热门。

**解法**：先按卡片类型过滤，明确排除 "广告 / 推广"，再按位置排序。

```python
cards = _extract_result_cards(screen)
cards = [c for c in cards if not c.has_text(r"广告|推广")]
cards = [c for c in cards if c.has_text(RANKING_TEXT_PATTERN)]
cards = layout.sort_top_to_bottom(cards)
ctx.tap(cards[0].click_target(prefer="card_safe_area"))
```

`_extract_result_cards` 是 case 私有 helper（参考 `layout.group_lines_to_cards`）。

---

## 5. 底部抽屉状态不一致

**症状**：同一页面抽屉可能是半屏 / 全屏 / 收起，OCR 顺序和可见元素都不同。

**解法**：

```python
state = layout.detect_bottom_sheet_state(ctx.capture())
if state != "full":
    _expand_bottom_sheet(ctx)        # case 私有 helper / 历史片段
    ctx.wait_until_stable()
```

---

## 6. 地图画布元素 XML 不可见

**症状**：marker / 定位点 / 路线 polyline / 地图浮动按钮无法通过 XML 找到。

**解法**：

```python
screen = ctx.capture()
marker = canvas.find_marker(
    screen, template="poi_marker",
    region=canvas.main_canvas_region(screen),
    near_text=r"天安门|故宫",
)
ctx.tap(marker.click_target(offset_dp=(0, -8)))   # 点 marker 锚点而非中心
ctx.expect_text_exists(r"详情|路线|收藏")
```

---

## 7. 动画 / 加载导致识别漂移

**症状**：截图时页面还在动画中，OCR / 模板识别位置抖动。

**解法**：

- 所有截图走 `ctx.capture(stable=True)` 或先 `ctx.wait_until_stable()`；
- 列表加载等待 loading 文案消失：`wait.wait_until_text_disappears(ctx, r"加载中|正在搜索")`；
- 点击后用 `ctx.expect_page_changed()` 而不是固定 sleep。

---

## 8. 权限 / 引导 / 活动弹窗干扰

**解法**：在 case 入口或历史 `@operation intent=关闭已知弹窗` 片段中按优先级处理：

1. 系统权限弹窗
2. 被测应用引导浮层
3. 活动 / 版本更新弹窗
4. 登录提示

每处理一个弹窗都要有断言（弹窗消失 / 首页锚点出现）。

---

## 9. schema 跳转后页面未稳定

**症状**：`ctx.open_schema(...)` 后立刻断言文字，可能落在过渡动画中。

**解法**：

```python
ctx.open_schema("mapapp://map/mippy?moduleName=realtimebus&...")
ctx.wait_until_stable(min_frames=3)
wait.wait_until_text_appears(ctx, r"实时公交|附近站点")
```

---

## 10. 多次执行才暴露的偶发抖动

**解法**：

- 永远跑 ≥ 10 次（`stability_budget.validation_runs`）；
- 偶发失败时优先看 `evidence/run_xxx/manifest.json` 中失败 step 的 `locator_chain` 哪一级 miss；
- 如果是 OCR 偶发漂移：加 `ctx.wait_until_stable()` 或扩展 `or_text` 多备份；
- 如果是 XML 偶发缺节点：增加 `or_template` 兜底；
- 不要在 case 里加 retry，retry 会掩盖问题。
