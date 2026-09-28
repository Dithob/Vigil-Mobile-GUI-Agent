# template-asset-workflow.md

> **L3 模板资产从无到有**：何时生成模板、用 `debug_cli.crop` 怎么生成、用 `debug_cli.template` 怎么验证、怎么处理多尺度/主题变体、case.py 怎么消费。

模板匹配 (`L3 template_visual`) 是图标 / 地图画布按钮 / 固定视觉元素的首选定位策略，但模板**不会凭空出现**。本文档约束模板"探索 → 裁剪 → 验证 → 复用"的完整闭环。

---

## 1. 何时需要生成模板

| 场景 | 是否生成 | 说明 |
|---|---|---|
| 文字按钮（"搜索"/"美食榜"等） | ❌ 禁止 | 用 OCR / XML text；文字会变字体/字号/主题 |
| 图标按钮（定位、指北针、刷新、收藏） | ✅ 推荐 | XML 通常缺 `text/desc`，OCR 又不适用 |
| 地图画布内浮动按钮 / marker | ✅ 必须 | XML 不可见，是 L3 唯一合理来源 |
| 路线方式 tab 的图标 | ✅ 推荐 | L1 文本 + L3 图标双证据更稳 |
| 抽屉 handle | ✅ 推荐 | 形状稳定，文字稀少 |
| 动态数字 / 名称 / 文案 | ❌ 禁止 | VIGIL-TEMPLATE-001 / VIGIL-LINT-003 拦截 |

**判断口诀**：**视觉稳定且无可靠文字锚点 → 用模板**；**文字稳定或动态文字 → 用 OCR/XML**。

---

## 2. 模板资产存放规范

`OpenCVTemplateBackend` 按以下优先级查找模板：

```
1. ${VIGIL_TEMPLATE_ROOT}  (环境变量, 冒号分隔多目录)
2. <project_root>/outputs/specs/assets/templates/    ← 全局模板 (默认)
3. <project_root>/assets/templates/                        ← 工作区兜底
```

也可显式 `OpenCVTemplateBackend(search_dirs=[...])`。

**文件命名约定**：

| 文件 | 含义 |
|---|---|
| `<name>.png` | **主模板**，必须；`find.template("<name>")` 首选 |
| `<name>__<tag>.png` | 变体，例如 `<name>__0.85x.png`（小屏）/ `<name>__dark.png`（深色主题） |
| `<name>__bak-<ts>.png` | `crop` 覆盖前自动备份的旧主模板 |
| `<name>.meta.json` | 元数据：history（生成时间、bbox、设备、备注）、primary_file |

**落点选择**：

| 选项 | 命令 | 何时用 |
|---|---|---|
| 全局 `specs/assets/templates/` | `crop --dest global` (默认) | 多 case 共享、稳定图标 (定位按钮、搜索图标) |
| case 私有 `test_cases/.../assets/templates/` | `crop --dest case-private --case <case.py>` | 仅当前 case 用、临时探索、可能很快淘汰的模板 |
| 自定义 | `crop --dest custom --dest-dir <path>` | 临时实验 |

---

## 3. 完整工作流（图标场景）

> 假设 Phase 1 走到 step3，需要点击首页右下角"我的位置"图标。

### Step A — EXPLORE 找 bbox

```bash
python -m outputs.tools.debug_cli.snap --tag step3_my_location
# stdout 给 LLM 看 elements + OCR
# artifact: ./log/_debug/snap_step3_my_location/<ts>/screen.png
```

LLM 在 `screen.png` 上肉眼定位"我的位置"图标 bbox。常用方法：
- 看 OCR 输出中是否有附近的文字锚点（如"路线"）；
- 用图片查看器读 bbox 坐标（很多查看器有 ruler / 像素显示）；
- 如果有 XML 父容器，可以从 elements 输出的 bbox 推导子图标位置。

得到 `bbox = (612, 1078, 696, 1162)`（示例）。

### Step B — CROP 裁剪并落盘

```bash
python -m outputs.tools.debug_cli.crop \
    --name my_location \
    --bbox 612,1078,696,1162 \
    --dest global \
    --note "首页右下角定位按钮 / light theme / 720x1280"
```

输出：
```
saved:   <root>/outputs/specs/assets/templates/my_location.png
meta:    <root>/outputs/specs/assets/templates/my_location.meta.json
origin:  {kind: adb, device_id: emulator-5554, screen_size: [720, 1280],
          origin_screen_png: ./log/_debug/crop/.../origin_screen.png}
next step:
  python -m outputs.tools.debug_cli.template --name my_location
```

**自动备份**：若 `my_location.png` 已存在且未指定 `--tag`，会先复制为 `my_location__bak-<ts>.png`。

### Step C — TEMPLATE 验证命中

```bash
python -m outputs.tools.debug_cli.template --name my_location
```

输出（命中）：
```
# template  name=my_location  threshold=0.6  hits=1  elapsed=82.4ms
asset:    primary=my_location.png  variants=0

## HIT
  #0  score=0.96@1.00x  bbox=[612,1078,696,1162]  center=[654,1120]

artifact: ./log/_debug/template_my_location/<ts>/
annotated: ./log/_debug/template_my_location/<ts>/annotated.png  ← 看是否标在正确位置
```

输出（未命中）：
```
# template  name=my_location  threshold=0.6  hits=0
## MISS
建议:
  - 调低阈值: --threshold 0.3
  - 检查是否被屏幕缩放: 把 --region 限制到目标附近再试
  - 重新裁剪模板: ...
  - 添加多尺度变体: --tag 0.85x / 1.15x
```

### Step D — 多尺度 / 主题变体（按需）

如果项目要支持多种屏幕密度或深色主题，加变体：

```bash
# 小屏适配（同一图标但缩放 0.85）
python -m outputs.tools.debug_cli.crop \
    --name my_location --bbox <小屏 bbox> --tag 0.85x

# 深色主题
python -m outputs.tools.debug_cli.crop \
    --name my_location --bbox <深色屏 bbox> --tag dark
```

`OpenCVTemplateBackend` 会自动遍历 primary + 所有 `__*.png` 变体，叠加内置多尺度 `[1.0, 0.85, 0.7, 1.15]` 后取最高分。

### Step E — 在 case.py 中消费

```python
LOCATOR_STRATEGY_SUMMARY = [{
    "step": "tap_my_location",
    "locator": "L3",
    "strategy": "template_visual",
    "summary": "右下角定位按钮，模板 my_location.png（720x1280 light），多尺度兜底。",
    "static_hits": [{
        "component": "MyLocationButton",
        "template_asset": "outputs/specs/assets/templates/my_location.png",
        "verified_on_dump": "evidence/explore_step3.png",
        "note": "L1 不可用（无 rid/desc）; L3 score=0.96",
    }],
}]

def run(ctx):
    # ...
    btn = find.template("my_location", threshold=0.6)
    ctx.tap(
        btn,
        name="tap_my_location",
        description="[locator=L3 template_visual] 首页右下角定位按钮",
    )
    ctx.expect_text_exists(r"已为您定位|当前位置")
```

---

## 4. 常见问题与对策

### 4.1 模板命中位置偏移

**症状**：`template` 报 HIT，但 `annotated.png` 上框框偏移到旁边某个元素。

**对策**：
1. 模板裁得太小，特征不足 → 重新 crop，扩大 bbox（多包含 2~4 像素的边缘）；
2. 屏幕分辨率与裁剪时不一致 → 加 `--tag` 变体；
3. 用 `--region` 把搜索范围限制到目标附近。

### 4.2 多个误命中

**症状**：HIT 返回 3~5 个 bbox，其中只有 1 个是真的。

**对策**：
1. 提高 `--threshold`（默认 0.6，可调到 0.92）；
2. 加 `region` 缩范围：`find.template("...").in_region(BBox(500, 1000, 720, 1280))`；
3. 把模板做小，去掉容易出现在屏幕多处的"通用边框"等；
4. 用 `L3 + L4`：模板找候选，case helper 按位置 / 邻近文字过滤。

### 4.3 主题切换 / 字体放大后命中率降低

**对策**：
1. 不同主题各 crop 一个变体（`--tag dark`、`--tag light`）；
2. 字体放大场景：在 `CASE_META.env.font_scale` 锁定 1.0，避免运行时 OCR/模板基线漂移；
3. 必要时降低 threshold 到 0.4~0.5，但同时缩小 `region`。

### 4.4 模板该多大

| 目标尺寸 | 推荐 |
|---|---|
| 太小 (< 24px) | 特征不足，易误命中。建议裁剪时把整个图标 + 1~2 像素边距都包进来 |
| 太大 (> 250px) | 多尺度匹配慢；考虑只裁核心区域 |
| 长条形 (按钮+文字) | **拆**！只裁图标部分；文字部分用 OCR 兜底，写成 `L1+L3` |

### 4.5 OmniParser 辅助生成模板（可选）

如果有 OmniParser/YOLO 等图形识别能力，**只用 bbox 输出**，禁止用 index 作为运行时定位。流程：

```
OmniParser → 输出 [{type: icon_button, bbox: ...}, ...]
        → 用户/LLM 选定其中一个 bbox
        → debug_cli.crop --name X --bbox <bbox>
        → 后续运行只走 L3 模板
```

`OmniParser` 调用次数受 `template_seed_call_count ≤ 2` 预算约束（见落地方案 §8.2），不可在正常执行中反复调用。

---

## 5. 模板治理

### 5.1 模板生命周期

| 状态 | 处理 |
|---|---|
| `primary` | 当前主模板，被 `find.template(name)` 直接使用 |
| `variant`（`__*`） | 多尺度/主题/dpi 变体，backend 自动遍历 |
| `bak-<ts>` | 自动备份，**不参与匹配**（只是同名不同文件），但可手动 rename 还原 |

### 5.2 何时清理

- case 删除时，**全局模板** 不要清理（可能被其他 case 用）；
- **case 私有模板** 跟随 case 一起删；
- 全局模板超过 6 个月无人使用 + 失败率高 → 标 `stale`，下次失败时优先重新 crop。

### 5.3 模板与同源 ui-index 的关系

| 来源 | 用途 |
|---|---|
| `ui-index.md` | L1 静态推理：找页面、组件、resource-id、源码引用 |
| `specs/assets/templates/` | L3 模板资产：通过 `find.template(name)` 命中图标/画布按钮 |

两者解决的是不同问题；同一个图标 / 按钮在两边可以都有条目（L1 给文字 desc，L3 给视觉模板）。

---

## 6. 裁剪参数精调指南（实战经验）

> 基于 `activity_close_btn` 模板 6 次迭代（V1→V5）的血泪总结。
> 核心原则：**像素级验证 > 目测估算**。

### 6.1 常见失败模式与根因

| 失败现象 | 根因 | 典型场景 | 检测方法 |
|---------|------|---------|---------|
| **位置偏上/偏下** | bbox Y 轴偏差 20~50 norm 单位 | 目标附近有视觉相似的纯白/纯色区域 | 对比 `annotated.png` 中框与实际元素 |
| **框没截全** | 边界紧贴可见边缘，丢失抗锯齿像素 | 圆形/圆角按钮、渐变边缘图标 | 放大模板 PNG 看是否切到边缘 |
| **误匹配 #0** | `__bak-*.png` 被当作 variant 参与匹配 | 同一模板反复 crop 更新 | `template_verify` 输出中 `variants > 0` |
| **多命中 (hits>1)** | 模板特征太泛化（大片纯色/通用边框） | 关闭按钮旁有白色弹窗背景 | 降低阈值看哪些位置都命中 |

### 6.2 正确的裁剪参数设定流程

```
Step 1: snap 截图 → Step 2: 目测粗估 bbox → Step 3: crop 初版 → Step 4: template_verify 验证
    ↓ 发现问题 ↓
Step 5: 像素级分析修正 → Step 6: 重新 crop → Step 7: 再次 verify → Step 8: 清理 bak 文件
                                    ↓ 通过 ↓
                              Step 9: exec_step 实机点击验证
```

#### Step 2: 粗估 bbox 的注意事项

⚠️ **最容易犯的错误**：

```python
# ❌ 错误：目测估算，没考虑邻近干扰元素
bbox = (465, 645, 535, 690)  # 实际裁到的是弹窗白色尖端，不是关闭按钮!

# ✅ 正确：先确认目标与周围元素的相对位置关系
# 1. 找 OCR 锚点："立即领取" 按钮 y=610~630 → 关闭按钮在它下方
# 2. 找 XML 锚点：如果有关闭按钮的父容器 bbox，从父容器推导
# 3. 初次 bbox 宁大勿小，后续再收紧
bbox = (460, 685, 540, 730)  # 先给足余量
```

**口诀**：
- **上方有相似颜色元素时，Y 顶要保守（宁可多留空白）**
- **圆形/圆角元素，四边各留 3~5 norm 单位的抗锯齿余量**
- **文字背景复杂区域，X 方向宁宽勿窄**

#### Step 5: 像素级边界检测方法

当 `verify` 显示位置不对或框不完整时，用以下 Python 分析脚本精确定位：

```python
"""像素级圆形/图标边界检测 — 在截取的 screen.png 上运行"""
from PIL import Image
import numpy as np

img = Image.open("screen.png")
w, h = img.size

# === Y轴逐行扫描：找圆顶和圆底 ===
x1, x2 = int(468/1000*w), int(532/1000*w)  # X范围先固定

for norm_y in range(Y_MIN, Y_MAX):  # 在估计范围内搜索
    y = int(norm_y / 1000 * h)
    row = np.array(img.crop((x1, y, x2, y+1)).convert("RGB")).reshape(-1, 3)

    white_ratio = sum(1 for px in row if px.mean() > 220) / len(row) * 100
    light_ratio = sum(1 for px in row if px.mean() > 180) / len(row) * 100

    # 圆形特征行: 有明显白色像素(brightness>220)
    if white_ratio > 3:
        print(f"y_norm={norm_y}: white={white_ratio:.1f}% light={light_ratio:.1f}%")

# === X轴逐列扫描：找左圆弧和右圆弧 ===
y1, y2 = int(CIRCLE_TOP/1000*h), int(CIRCLE_BOTTOM/1000*h)

for norm_x in range(X_MIN, X_MAX):
    x = int(norm_x / 1000 * w)
    col = np.array(img.crop((x, y1, x+1, y2)).convert("RGB")).reshape(-1, 3)

    white_ratio = sum(1 for px in col if px.mean() > 220) / len(col) * 100

    if white_ratio > 8:
        print(f"x_norm={norm_x}: white={white_ratio:.1f}%")
```

**判断标准**：

| 元素类型 | 白色阈值 | 有效占比阈值 | 说明 |
|---------|---------|-------------|------|
| 圆形白底图标 | brightness > 220 | > 3% | 圆心区域高，边缘低 |
| 抗锯齿边缘 | brightness > 180 | > 10% | 圆弧外围的过渡区 |
| 叉号/线条 | brightness < 100 | N/A | 深色像素位置 |

### 6.3 `__bak-*.png` 变体陷阱（关键！）

**规则**：`OpenCVTemplateBackend` 将所有 `<name>__*.png` 视为 **variant 变体**参与匹配。

```bash
# crop.py 每次覆盖主模板前会自动备份:
activity_close_btn.png              ← 主模板
activity_close_btn__bak-20260703-133650.png  ← ⚠️ 这会被当 variant!
activity_close_btn__bak-20260703-133956.png  ← ⚠️ 这也会被当 variant!

# verify 结果:
# variants=2  ← 两个旧备份都在参与匹配!
# hits=10     ← 旧模板在错误位置也 score=1.000
```

**必须每次 crop 后清理**：

```bash
# 方法1: 手动删除
rm specs/assets/templates/activity_close_btn__bak-*.png

# 方法2: verify 前检查 variants 数量
python -m outputs.tools.debug_cli.template --name activity_close_btn --list-assets
# 如果看到 __bak-*.png，删除它们后再验证
```

### 6.4 不同形状的推荐裁剪策略

| 形状 | 推荐余量 | 特殊注意 |
|------|---------|---------|
| **圆形按钮** | 四边各 +4~6 norm 单位 | Y 底部最容易截不全（重力方向视觉重心偏移） |
| **方形图标** | 四边各 +2~3 norm 单位 | 直角边缘清晰，抗锯齿需求少 |
| **长条按钮** | 只裁图标部分，不包含文字 | 见 4.4「拆分原则」 |
| **圆角矩形** | 四角各 +5 norm 单位 | 圆角处抗锯齿带宽 |
| **不规则形状** | 外接矩形 +3~5 单位 | 用 `template_verify --threshold 0.4` 测试容错 |

### 6.5 验收 Checklist

每次完成模板裁剪后，必须通过以下全部检查：

```markdown
- [ ] `template_verify` 输出: hits=1, variants=0
- [ ] `annotated.png` 绿框精确包裹目标元素（无偏移、无遗漏）
- [ ] 模板 PNG 放大查看: 无边缘截断、无过多无关背景
- [ ] `__bak-*.png` 已删除或确认不存在
- [ ] meta.json.history 最新条目的 note 描述准确
- [ ] （可选）exec_step 实机点击一次，确认操作生效
```

---

## 8. 速查命令

```bash
# 列出某模板下所有资产文件（不做匹配）
python -m outputs.tools.debug_cli.template --name my_location --list-assets

# 用历史 snap 截图复盘（不连设备）
python -m outputs.tools.debug_cli.template --name my_location \
    --from-image log/_debug/snap_step3/<ts>/screen.png

# 落到 case 私有
python -m outputs.tools.debug_cli.crop \
    --name custom_marker --bbox 320,720,420,820 \
    --dest case-private --case outputs/scripts/.../case.py

# 用环境变量增加搜索目录（临时）
VIGIL_TEMPLATE_ROOT=/some/exp/templates python -m outputs.tools.debug_cli.template --name X
```

---

## 9. 验收

Phase 1 结束时，所有用 L3 的步骤必须满足：

- [ ] `LOCATOR_STRATEGY_SUMMARY[i].static_hits[*].template_asset` 指向真实存在的 png；
- [ ] 该模板用 `debug_cli.template --name X` 验证至少命中一次（`annotated.png` 已肉眼确认）；
- [ ] 若 case 跨多设备 / 多主题，至少有 2 个变体 (`<name>.png` + `<name>__*.png`)；
- [ ] `description` 写明 `[locator=L3 template_visual]`；
- [ ] `meta.json.history` 中有当次 crop 的 `bbox / device / note`。
