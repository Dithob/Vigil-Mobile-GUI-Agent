# recorder-and-annotator.md

> 过程记录 (record) 与点击标注 (annotate) 的开关、配置与产物.

## 1. 它们是什么

| 能力 | 说明 | 默认 |
|---|---|---|
| 过程记录 (`record_enabled`) | 每个 `ctx.tap / swipe / open_schema / input_text / press_*` 自动落盘 before / after 截图 (+ 可选 XML) | **开** |
| 点击标注 (`annotate_enabled`) | 在 before 截图上画出**这一步将要执行的位置**: 红色十字 / 圆点 (tap), 绿色箭头 (swipe), 顶部信息条 (schema/输入/按键). 中文 label 自带步骤编号 ① ② ③ ... | **开** (需 PIL) |
| 失败仅记录 (`on_failure_only`) | 只在该 step 失败时才落盘 before/after, 大幅省磁盘 | 关 |
| XML 落盘 (`record_xml`) | 是否同步落盘 UI dump XML; 关闭后只保留截图 | 开 |

## 2. 怎么开关

### 命令行 (`run_case.py`)

```bash
# 默认: record + annotate 全开
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/run_case.py case.py --runs 10

# 关掉过程记录 (只保留 manifest, 不落盘截图)
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/run_case.py case.py --no-record

# 关掉点击标注, 但保留原图
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/run_case.py case.py --no-annotate

# 仅在失败 step 落盘
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/run_case.py case.py --on-failure-only

# 不落盘 XML, 节省磁盘
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/run_case.py case.py --no-record-xml
```

### 编程式

```python
from outputs.vigil_core.runtime.factory import build_context
from outputs.vigil_core.runtime.recorder import RecorderConfig

# 全关 (CI 大批量回归常用)
ctx = build_context(driver_kind="adb", device_id="emulator-5554",
                    recorder=RecorderConfig.disabled())

# 只在失败时落盘
ctx = build_context(..., recorder=RecorderConfig.failure_only())

# 自定义
ctx = build_context(..., recorder=RecorderConfig(
    record_enabled=True,
    annotate_enabled=True,
    on_failure_only=False,
    record_xml=False,          # 不落 XML
    keep_after_screenshot=True,
))
```

## 3. 产物

```
_runs/<case_id>/<timestamp>/run_NNN/
├── manifest.json                  # 步骤序列 + 状态 + 耗时 + 设备 + recorder 配置
├── steps/
│   ├── 001_before.png             # 原始 before
│   ├── 001_before.annotated.png   # ← 点击位置 / 滑动箭头叠加图 (annotate 开启时)
│   ├── 001_before.xml             # XML dump (record_xml 开启时)
│   ├── 001_after.png              # 原始 after
│   └── 001_after.xml
├── steps/002_*.png/xml ...
└── exception.txt                  # 失败时的堆栈
```

`manifest.json` 中每个 step 的 `extra.annotated.before` 字段指向 annotated 文件名, 没有 PIL 时该字段缺失。

### 3.1 定位策略可回溯字段

每个关键 step 还会输出声明策略和实际命中策略，用于脚本调试与失败再生成：

```json
{
  "name": "tap_refresh",
  "locator_strategy": "L1+L2->L3 structural_locator+text_ocr_helper->template_visual",
  "concrete_locator_strategy": "L1 structural_locator",
  "locator_result": {
    "success_strategy": "L1 structural_locator",
    "success_source": "xml",
    "success_query": {"desc": "^刷新$|刷新数据|实时公交"},
    "attempts": [
      {
        "order": 1,
        "source": "xml",
        "strategy": "L1 structural_locator",
        "status": "hit",
        "hit_text": "实时公交 按钮",
        "hit_bbox": {"x1": 937, "y1": 383, "x2": 1058, "y2": 525}
      }
    ]
  }
}
```

字段说明：

| 字段 | 含义 | 调试用途 |
|---|---|---|
| `locator_strategy` | 脚本 `description` 中声明的策略 | 判断脚本意图 |
| `concrete_locator_strategy` | 运行时真正命中的策略 | 判断是否与预期一致 |
| `locator_result.success_source` | 命中的 source，如 `xml` / `ocr` / `template` / `case_helper` | 判断哪类能力有效 |
| `locator_result.success_query` | 实际查询条件 | 判断正则 / rid / desc 是否写对 |
| `locator_result.attempts` | 所有候选 source 的 miss/hit 顺序 | 定位失败根因 |
| `click_target.locator_result` | 点击点来源元素的定位结果 | 判断点击点和定位证据是否一致 |

失败修复时优先阅读顺序：

1. `step.error` / `case_error`；
2. `step.locator_result.attempts`；
3. `step.click_target.locator_result`；
4. `steps/*_before.annotated.png`；
5. `steps/*_after.png`。

## 4. annotator 标注样式

| 动作 | 样式 |
|---|---|
| `tap` / `click` | 红色十字 + 半透明红色圆点 + 黄底黑字标签 (含 ①②③ 序号) |
| `long_press` | 大号红圆点 + 虚线圆环 + 时长标签 (`800ms`) |
| `swipe` | 绿色起点圆点 + 绿色方向线段 + 三角箭头头 + 标签 |
| `open_schema` / `open_url` | 顶部黑色横幅 `🔗 schema → ...` |
| `input_text` / `type_text` | 顶部黑色横幅 `⌨ 输入: ...` |
| `press_key` / `press_button` | 顶部黑色横幅 `🔘 按键 BACK/HOME/...` |
| `expect` 通过 | 顶部绿色横幅 `✓ ...` |

如果运行环境没有 PIL (例如纯无头 CI), 框架自动降级为不标注, 不影响主流程。

## 5. 与 evidence 的关系

annotator 不修改原图, 始终在 before 截图副本上叠加。所以 `_before.png` 是 driver 拿到的**真实**截图, `_before.annotated.png` 是**这一步即将做什么**的可视化注释. 失败排查时可以先看 annotated 图判断意图, 再看原图判断实际页面状态。

## 6. 性能影响

| 配置 | 单步成本 (典型) |
|---|---|
| `record_enabled=False` | 0 (跳过截图保存) |
| `record_enabled=True, annotate_enabled=False` | 1 次截图磁盘写 |
| 全开 (默认) | 1 次截图保存 + 1 次 PIL 标注 (~50ms / 1080×2400 图) |
| 全开 + `record_xml=True` | + 1 次 XML 写 |

10 次重复执行的稳定性回归如果磁盘吃紧, 推荐 `--on-failure-only`.
