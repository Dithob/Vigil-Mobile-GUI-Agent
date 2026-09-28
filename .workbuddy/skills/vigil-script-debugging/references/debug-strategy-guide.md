# 定位策略升级路径与调试案例

> 本文档详细说明各定位策略的适用场景、升级路径、千分比区域使用方法和典型调试案例。

---

## 1. 定位策略分层概览

| 层级 | 策略代码 | 方法 | 稳定性 | 适用场景 |
|------|----------|------|--------|----------|
| L1 | `structural_locator` | resource-id / accessibility / XPath | ⭐⭐⭐⭐⭐ | 原生组件、系统弹窗 |
| L2 | `text_ocr_helper` | XML text / OCR + 正则 | ⭐⭐⭐⭐ | 动态文字、POI 名、ETA |
| L3 | `template_visual` | 模板匹配 | ⭐⭐⭐⭐ | 图标、画布按钮 |
| L4 | `custom_script` | case 私有过滤/排序 | ⭐⭐⭐ | 复杂列表候选 |
| L5 | `precise_xy_fallback` | 坐标（需 lint:allow-raw-xy） | ⭐⭐ | 最后兜底 |

---

## 2. 千分比坐标系详解

### 2.1 基本概念

将屏幕物理分辨率归一化映射到 1000×1000 虚拟空间：

```
物理坐标 (px_x, px_y) → 千分比坐标 (x_permil, y_permil)
x_permil = px_x / screen_width  × 1000
y_permil = px_y / screen_height × 1000
```

- 左上角：`(0, 0)`
- 右下角：`(1000, 1000)`
- 屏幕中心：`(500, 500)`

### 2.2 典型设备参考

| 设备 | 物理分辨率 | 千分比 1 单位 ≈ |
|------|-----------|----------------|
| 1080×2400 | 1080×2400 | 1.08px × 2.4px |
| 1080×1920 | 1080×1920 | 1.08px × 1.92px |
| 1440×3200 | 1440×3200 | 1.44px × 3.2px |

### 2.3 区域指定格式

```text
region="x1,y1,x2,y2"   # 千分比坐标，左上角 x1,y1 到右下角 x2,y2
```

### 2.4 常用区域模板

```text
# 全屏
region="0,0,1000,1000"

# 上半屏
region="0,0,1000,500"

# 下半屏
region="0,500,1000,1000"

# 中间区域（排除顶部导航和底部 Tab）
region="0,120,1000,880"

# 顶部状态栏+导航栏
region="0,0,1000,130"

# 底部 Tab 栏
region="0,900,1000,1000"

# 底部操作按钮区（Tab 上方）
region="0,800,1000,900"

# 右半屏
region="500,0,1000,1000"

# 左半屏
region="0,0,500,1000"
```

---

## 3. 修复策略详细流程

### 3.1 策略1：xml_rid（最高优先级）

**适用**：目标元素有 resource-id

**调试步骤**：

```text
1. snap() 获取当前 XML 树
2. 在 XML 输出中搜索目标元素（按 text/desc/类名关键词）
3. 找到节点的 resource-id 属性
4. 用 find MCP 验证：
   find(rid="com.tencent.map:id/xxx", kind="adb", device_id="...")
5. 修改 case.py：
   elem = find.xml(rid="com.tencent.map:id/xxx").resolve(screen)
```

**注意**：
- rid 可能跨版本变化，注意记录当前验证的 App 版本
- 若 rid 不唯一，搭配 `in_region()` 或 parent 路径限定

### 3.2 策略2：OCR + 千分比区域

**适用**：元素有可见文字但无 rid，或 rid 不可靠

**调试步骤**：

```text
1. screenshot_with_ocr_and_yolo() 获取全屏 OCR 结果
2. 确认目标文字在 OCR 结果中的位置（bbox 坐标）
3. 计算千分比区域（宽泛覆盖 + 排除干扰）：
   - 目标在 bbox (x1_px, y1_px, x2_px, y2_px)
   - 转换为千分比并扩大 20-30%
   - 排除可能有同名文字的其他区域
4. 用 find MCP 验证：
   find(text="目标文字正则", region="x1,y1,x2,y2", kind="adb", device_id="...")
5. 修改 case.py：
   from outputs.vigil_toolbox.locator import BBox
   elem = find.text(r"目标文字").in_region(BBox(x1, y1, x2, y2)).resolve(screen)
```

**千分比区域圈定原则**：
- 宽泛：比实际位置大 20-30%，避免因设备差异导致元素偏移出区域
- 排除干扰：避免包含其他有相同文字的区域
- 示例：屏幕上有两个"导航"按钮（列表项和底部栏），用区域区分

### 3.3 策略3：XML + helper 筛选指定范围 OCR

**适用**：多个同名元素、动态文字需要上下文辅助判断

**调试步骤**：

```text
1. snap() 获取 XML 树 + OCR
2. 分析 XML 中目标区域的节点层级关系
3. 编写 helper 函数：
   - 先用 XML 定位父容器/兄弟节点
   - 再在限定范围内做 OCR 匹配
4. 验证 helper 逻辑（exec_step_with_observ 单步测试）
5. helper 需加 intent:/capability: docstring
```

**示例代码**：

```python
def _locate_route_time_in_card(ctx, screen) -> Optional[Element]:
    """在路线卡片区域内定位预计时间文字.

    intent:     locate route time eta 路线 时间 预计
    capability: locate.text_in_region
    """
    # 先用 XML 找到卡片容器
    card = find.xml(rid="com.tencent.map:id/route_card").resolve(screen)
    if not card:
        return None
    # 在卡片 bbox 范围内做 OCR 匹配
    return find.text(r"\d+分钟").in_region(card.bbox).resolve(screen)
```

### 3.4 策略A（图标）：L3 crop + template match

**适用**：图标/无文字按钮，XML 无有效 rid

**调试步骤**：

```text
1. 感知：screenshot_with_ocr_and_yolo() 查看屏幕上图标位置
   或 snap() + 读截图判断图标 bbox

2. 裁剪模板：
   crop(name="<icon_name>", bbox="x1,y1,x2,y2", kind="adb", device_id="...")
   注意：bbox 用像素坐标（从 YOLO/OCR 输出中获取）

3. 验证模板：
   template_verify(name="<icon_name>", region="x1,y1,x2,y2", threshold=0.4)
   - score ≥ 0.6 → 可用
   - score < 0.6 → 重新裁剪（可能包含了背景噪声）

4. 完整验证：
   find(template_img="<icon_name>", region="x1,y1,x2,y2", kind="adb", device_id="...")

5. 编码：
   screen = ctx.capture()
   elem = find.template("<icon_name>").in_region(BBox(x1, y1, x2, y2)).resolve(screen)
   ctx.tap(elem, name="tap_icon",
           description="[locator=L3 template_visual] template=<icon_name>")
```

**模板裁剪技巧**：
- 裁剪区域刚好包住图标，避免包含太多背景
- 如果图标有多种状态（选中/未选中），每种状态裁一个模板
- 模板名使用 `<功能描述>_icon` 格式，如 `collect_icon`、`share_icon`

---

## 4. 典型调试案例

### 案例1：按钮 rid 变更

**现象**：`find.xml(rid="com.tencent.map:id/btn_start")` 抛 ElementNotFound

**分析**：
```text
snap() → XML 中搜索 btn_start → 无匹配
搜索 button / start / 开始 → 找到 rid="com.tencent.map:id/navi_start_btn"
```

**修复**：更新 rid 值

### 案例2：多个同名"导航"按钮

**现象**：`find.text(r"导航")` 命中了列表中的导航按钮，而非底部操作栏的导航按钮

**分析**：
```text
screenshot_with_ocr_and_yolo() →
  OCR 结果中有 2 个"导航"：
  - (350, 1400, 550, 1480) ← 列表项内
  - (400, 2200, 600, 2280) ← 底部操作栏
目标是底部操作栏的，千分比区域：(0, 850, 1000, 1000)
```

**修复**：
```python
# 修复前
elem = find.text(r"导航").resolve(screen)

# 修复后（加区域限定）
elem = find.text(r"导航").in_region(BBox(0, 850, 1000, 1000)).resolve(screen)
```

### 案例3：图标按钮无文字

**现象**：收藏图标（星形），XML 无 rid，OCR 无法识别

**分析**：
```text
screenshot_with_ocr_and_yolo() → YOLO 检测到 icon bbox
crop(name="collect_star_icon", bbox="920,180,1000,250") → 裁剪模板
template_verify(name="collect_star_icon", region="800,100,1000,300") → score=0.82
```

**修复**：
```python
screen = ctx.capture()
elem = find.template("collect_star_icon").in_region(BBox(800, 100, 1000, 300)).resolve(screen)
ctx.tap(elem, name="tap_collect",
        description="[locator=L3 template_visual] template=collect_star_icon, region=右上角")
```

### 案例4：页面未跳转

**现象**：点击后页面仍停留在上一页

**分析**：
```text
exec_step_with_observ 返回失败
读 after_ocr_annotated.png → 仍显示上一页内容
读 error_click_before.annotated.png → 点击位置标注正确
结论：可能是动画未结束 / 加载中
```

**修复**：增大等待时间或增加重试

```python
# 增加等待
import time
ctx.tap(elem, name="tap_target", description="[locator=L1 structural_locator] ...")
time.sleep(1)  # 等待跳转动画 ← ❌ 裸 sleep 违反 LINT-002

# 正确做法：用 wait_for_text 等待目标页锚点
from outputs.vigil_toolbox import wait
hit = wait.wait_for_text(ctx, r"目标页锚点文字", max_wait_seconds=10)
ctx.expect(hit, "页面应跳转到目标页",
           screen=hit.screen, element=hit.element, label="verify_page_jump")
```

---

## 5. adaptive_cache 裁剪冗余定位策略

### 5.1 背景

框架的 `_LocatorHitCache` 在每次 `Locator.resolve()` 时自动记录各 source 的命中/未命中统计。`run_case.py PASS` 后自动持久化到 `<case_dir>/assets/_adaptive_cache/<ts>_adaptive_cache.json`。

多 source 链式 Locator 中常见的冗余策略：
- 某个 rid 在当前 App 版本中不存在（hit=0, miss=N）
- 某个 OCR pattern 永远不会匹配目标元素（hit=0, miss=N）
- 某个 xml desc 历史退路已过时（hit_rate 极低）

这些冗余 source 不仅浪费匹配时间，还可能在页面状态异常时「碰巧」匹配到错误的元素，导致 case 预期外失败。

### 5.2 缓存文件解析

```json
{
  "version": 1,
  "saved_at": "20260627-120620",
  "stats": {
    "_XmlSource(rid='btn1')|_XmlSource(text='按钮')|_TextSource('按钮')": {
      "0": {"hit": 0, "miss": 5},
      "1": {"hit": 5, "miss": 0},
      "2": {"hit": 0, "miss": 5}
    }
  },
  "promoted": {
    "_XmlSource(rid='btn1')|_XmlSource(text='按钮')|_TextSource('按钮')": [1, 0, 2]
  }
}
```

**关键字段解读**：

| 字段 | 含义 |
|------|------|
| `stats.<key>.<idx>.hit` | source idx 命中次数 |
| `stats.<key>.<idx>.miss` | source idx 未命中次数 |
| `promoted.<key>` | 按 hit_rate 降序的推荐索引顺序 |
| key 格式 | `<SourceType>(params)` 用 `|` 分隔 |

### 5.3 冗余判定与裁剪决策

#### 5.3.1 确定的冗余（必须删除）

| 判定条件 | 示例 | 动作 |
|---------|------|------|
| `hit = 0 且 miss >= 1` | `{"hit": 0, "miss": 5}` | **删除**该 source |
| promoted 中排序末位且 `hit_rate = 0` | 推荐顺序 `[1,0,2]` 末位 `2` 命中率 0 | **确认后删除** |

#### 5.3.2 可能冗余（需评估）

| 判定条件 | 处理 |
|---------|------|
| `hit_rate < 0.15 且 total >= 5` | 大概率冗余；若为历史倒退兼容（旧版 rid），保留并加注释 `# 旧版本兼容，hit_rate=N%` |
| `hit_rate = 0 但 miss < 2` | 样本不足，暂时保留，多跑几次后再判断 |

### 5.4 裁剪操作示例

**场景**：3 source 链，source 0 和 2 始终 miss

```python
# 修改前
submit_btn = (
    find.xml(rid="com.tencent.map:id/submit")     # hit=0, miss=5 → 当前版本不存在此 rid
    .or_xml(text=r"^提交$")                        # hit=5, miss=0 → ✅ 有效
    .or_text(r"^提交$")                            # hit=0, miss=5 → OCR 无法识别此按钮格式
).resolve(screen)

# 修改后（仅保留有效 source）
submit_btn = find.xml(text=r"^提交$").resolve(screen)
```

**场景**：2 source 链，两个都有效但 source 0 命中率更高

```python
# 不需要裁剪。adaptive 已自动将 source 0 提到首位（promoted: [0, 1]），
# 但链中保留 source 1 作为降级安全网是合理的。
```

**场景**：promoted 推荐顺序与源码顺序不一致

```python
# 缓存显示 promoted: [1, 0]（source 1 命中率 0.9 > source 0 命中率 0.3）
# 修改源码，将命中率更高的 source 放到链的前面

# 修改前
back_btn = find.xml(desc=r"^返回$").or_xml(text=r"^返回$")  # source 0 hit_rate=0.3

# 修改后（source 提到首位）
back_btn = find.xml(text=r"^返回$").or_xml(desc=r"^返回$")  # source 1→0 hit_rate=0.9
```

### 5.5 裁剪后检查清单

| # | 检查项 | 要求 |
|---|--------|------|
| 1 | 裁剪后 locator 链至少保留 1 个 source | 不能删空 |
| 2 | 仅剩 1 个 source 时去掉了 `.or_xxx()` 调用 | `find.xml(rid=...)` 而非 `find.xml(rid=...).or_text(...)` |
| 3 | `LOCATOR_STRATEGY_SUMMARY` 同步更新 | strategy 从 `L1+L2` 改为 `L1`（若删除了 L2 降级）等 |
| 4 | `CHANGELOG.md` 记录裁剪变更 | 写清哪些 source 被删除、原因（hit_rate） |
| 5 | 裁剪后 lint 通过 | `lint_case <path>` 0 error |
| 6 | 裁剪后 run_case 通过 | 验证简化后的 locator 仍正常工作 |

---

## 6. 调试过程中的禁忌

| # | 禁忌 | 正确做法 |
|---|------|----------|
| 1 | 直接改 original_scenario 以"绕过"失败步骤 | 只修改定位策略，不改变操作意图 |
| 2 | 使用裸坐标 `ctx.tap((540, 1200))` | 用 find.xml / find.text / find.template |
| 3 | 添加 `time.sleep(N)` 等待 | 用 `wait.wait_for_text` / `wait_for_page_change` |
| 4 | 一次修改多个步骤再验证 | 一步一验证，逐个修复 |
| 5 | 在不理解用例意图的情况下修改断言 | 先理解 original_scenario.then，确认断言是否合理 |
| 6 | 预防性铺满 `popups.dismiss_if_present` | 只在确认有弹窗遮挡时使用 |
