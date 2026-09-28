# 探索式调试工作流（Exploratory Debugging）

> **本文职责**：回答 **"Phase 1 现在下一步该怎么调？"**
>
> - 想知道 **流程顺序 / 每一步先做什么**：看本文；
> - 想知道 **`ctx` / `find` / `Screen` / `vigil_toolbox` / `debug_cli` 具体有哪些 API/参数**：看 [runtime-and-cli-capability-matrix.md](runtime-and-cli-capability-matrix.md)；
> - 想知道 **L3 模板资产怎么从无到有沉淀**：看 [template-asset-workflow.md](template-asset-workflow.md)。
>
> **核心原则**：Phase 1 不是“先把整份 `case.py` 写完再统一调试”，而是 **对每个用户步骤执行一轮 `EXPLORE → WRITE → VERIFY`**。LLM 必须连接真实设备，把每一步的 UI 实况粘回上下文，再写下一步代码。

---

## 1. 先记住：本文和能力清单怎么分工

| 你现在的问题 | 去哪里看 |
|---|---|
| 我现在下一步先做什么？ | **本文** |
| 这一步该用哪个 CLI 命令？ | 本文 + [capability-matrix §7](runtime-and-cli-capability-matrix.md#7-debug_cli-命令矩阵phase-1-explore--verify-主战场) |
| 这行 case.py 应该用 `ctx.*`、`find.*` 还是 `screen.*`？ | [capability-matrix §1~§4](runtime-and-cli-capability-matrix.md#1-casepy-runctx-可用的运行时门面ctx) |
| OCR / 模板在脚本里到底怎么暴露？ | [capability-matrix §3~§4.4](runtime-and-cli-capability-matrix.md#3-screen-直接可用的感知-api-l2l3-暴露给脚本的核心通道) |
| 图标按钮怎么做模板、怎么验证命中？ | [template-asset-workflow.md](template-asset-workflow.md) + [capability-matrix §7.3](runtime-and-cli-capability-matrix.md#73-l3-模板资产生命周期图标--画布按钮必看) |

---

## 2. Phase 1 = N 个小循环，不是 1 次大生成

```text
Phase 0：拆需求 + 数据注入 + 静态推理 + 取设备
                      ↓
Phase 1：for step i in 用户步骤
           1) EXPLORE  看当前屏幕真实状态
           2) WRITE    只补当前步最小代码
           3) VERIFY   立刻执行并确认页面变化
           失败只回退当前步；通过再进入下一步
                      ↓
Phase 2：lint + run_case --runs N + 入库
```

### 2.1 每一轮循环的产物

每个步骤都至少要留下四类东西：

- **实况证据**：当前屏幕 `screen.png / ui.xml / view.json`；
- **写代码依据**：LLM 会话里能看到的 `snap` 输出或等价观测；
- **代码落点**：`case.py` 中当前步新增的 1~3 行动作 + 断言；
- **验证结果**：`find` / `exec_step` / after capture 的成功或失败证据。

### 2.2 一眼判断自己卡在哪一层

| 现象 | 你现在该做的事 |
|---|---|
| 不知道当前页上到底有什么 | 回 `EXPLORE`，先 `snap` |
| 已经看见目标，但不知道脚本里怎么表达 | 回 [capability-matrix](runtime-and-cli-capability-matrix.md) 查 API 归属 |
| 代码写出来了，但不确定 locator 是否稳 | 先 `debug_cli.find` |
| helper 看起来对，但不确定页面是否真变了 | `debug_cli.exec_step --call _helper` |
| 图标目标根本没有文本/XML | `crop` 沉淀模板，再 `template` 验证 |
| **L1+L2 多次 miss，不确定怎么继续** | **查阅 SKILL.md §4.4.1 定位手册**，按决策树升级到 L3 |

---

## 3. EXPLORE — 先看真实屏幕，不凭空写代码

### 3.1 首选：`debug_cli.snap`

```bash
python -m outputs.tools.debug_cli.snap --tag step{i}
```

它解决的是 **“当前屏幕真实长什么样”**：

- 输出前 30 个有效控件；
- 输出按阅读顺序排列的 OCR 文本；
- 自动落 artifact 到 `./log/_debug/snap/<ts>/`；
- stdout 可以直接粘回 LLM 会话继续写代码。

> 命令参数、artifact 结构、同栈保证，统一看 [capability-matrix §7.2](runtime-and-cli-capability-matrix.md#72-屏幕--感知explore)。

### 3.2 什么时候用 `screenshot_with_ocr` / `screenshot_with_ocr_and_yolo`

当 `snap` 还不够时再升级：

| 场景 | 命令 |
|---|---|
| 想看更密集的 OCR bbox | `screenshot_with_ocr` |
| 想同时看 OCR 与 YOLO/OmniParser bbox | `screenshot_with_ocr_and_yolo` |
| 只是看页面上有哪些文本和控件 | `snap` 就够了 |

**原则**：这些命令是探索与沉淀资产用的，不是让你直接拿 bbox 当点击坐标。

### 3.3 图标 / 画布按钮场景：EXPLORE 里必须多一步模板沉淀

> **⚠️ L3 模板匹配是必要且有效的图标类元素识别手段**。当目标元素满足以下任一条件时，应**优先且积极地**使用 L3：
> - XML 中无 resource-id / content-desc / text 属性
> - OCR 无法识别（纯图标、无文字按钮）
> - L1 + L2 多次尝试后仍未命中
> - 地图画布上的浮层按钮 / marker / icon
>
> **不要因为"L3 是第三层"就认为它是最后手段** —— 对于图标类元素，L3 就是第一选择。
> 详细升级决策树见 **SKILL.md §4.4.1 定位手册**。

如果目标没有稳定 XML、没有可用文本，而是图标、浮层按钮、地图画布元素，那么 EXPLORE 阶段必须执行：

```bash
# 1) 先 snap 看位置
python -m outputs.tools.debug_cli.snap --tag step{i}

# 2) 裁剪成模板
python -m outputs.tools.debug_cli.crop \
    --name my_target --bbox x1,y1,x2,y2 --dest global

# 3) 立即验证模板命中
python -m outputs.tools.debug_cli.template --name my_target
```

这是 **L3 模板资产从无到有** 的最短闭环。细节看：

- [template-asset-workflow.md](template-asset-workflow.md)
- [capability-matrix §7.3](runtime-and-cli-capability-matrix.md#73-l3-模板资产生命周期图标--画布按钮必看)

### 3.4 EXPLORE 结束前，必须做一次“静态推理 vs 实况”对照

对 `LOCATOR_STRATEGY_SUMMARY[i].static_hits` 逐项核对：

| 静态推理结果 | 实况情况 | 处理 |
|---|---|---|
| rid / desc / text 在 dump 中存在 | 命中 | 标记已验证，记下 dump 证据 |
| rid 失效，但能看到新 text/desc | 半命中 | 改用新的可见锚点 |
| 动态文案出现，但值和静态猜测不一致 | 变体命中 | 记录真实样本，归纳正则 |
| 全部不存在 | 失效 | 当前步切到 L2/L3/L4，禁止硬写 L1 |

### 3.5 EXPLORE 的完成标准

进入 WRITE 前，至少满足：

- [ ] 当前屏幕有 dump 证据；
- [ ] 你知道目标是文字/控件还是图标/模板；
- [ ] 你知道下一行代码应该走 `ctx.*`、`find.*` 还是 `screen.*`；
- [ ] 若是图标场景，模板已至少验证过一次是否能命中。

---

## 4. WRITE — 只为当前步写最小增量代码

### 4.1 写多少才对

**每次只写当前步的最小闭环**：

- 1~3 行动作代码；
- 1 行后置断言；
- 必要时补 1 个只服务当前 case 的私有 helper。

示意：

```python
# explore: evidence/explore_step3.xml  右下角存在开始导航按钮，rid=route_nav
btn = find.xml(rid="com.tencent.map:id/route_nav").or_text(r"开始导航")
ctx.tap(btn, name="tap_start_nav", description="[locator=L1 structural_locator] 点击开始导航")
ctx.expect_text_exists(r"导航中|预计.*到达|时速")
```

### 4.2 这一步到底用哪层 API

这里只给 **决策**，具体 API 清单统一查能力表：

| 诉求 | 优先入口 | 详见 |
|---|---|---|
| 点击/输入/schema/返回 | `ctx.*` | [capability-matrix §1](runtime-and-cli-capability-matrix.md#1-casepy-runctx-可用的运行时门面ctx) |
| 定位单个目标 | `find.*` | [§2](runtime-and-cli-capability-matrix.md#2-find-链唯一的定位入口) |
| 处理多候选、排序、筛选 | `screen.*` + `vigil_toolbox.layout` | [§3](runtime-and-cli-capability-matrix.md#3-screen-直接可用的感知-api-l2l3-暴露给脚本的核心通道)、[§4](runtime-and-cli-capability-matrix.md#4-vigil_toolbox业务无关工具脚本里高频复用) |
| 文字重识别 / OCR 局部区域 | `vigil_toolbox.ocr` | [§4.3](runtime-and-cli-capability-matrix.md#43-ocr--文本规范化--局部识别) |
| 图标 / 模板点击 | `find.template(name)` | [§2.1](runtime-and-cli-capability-matrix.md#21-链式起始) |

### 4.3 WRITE 的硬约束

- **不要**一次写多个用户步骤；
- **不要**为了图省事直接 `driver.tap(x, y)`；
- **不要**自己 import OCR / OpenCV backend；
- **不要**用裸 `time.sleep` 充当等待；
- **不要**先写一个“未来可能会用到”的通用 helper 再说。

### 4.4 什么时候补私有 helper

只在这几类场景补：

- 需要在多个候选里筛一个；
- 需要做当前 case 专属的文本清洗/广告过滤；
- 需要从多行 OCR 拼成一个业务语义对象；
- 需要把多步观察固化成一个 `@operation` 候选。

如果发现它明显会被很多 case 复用，就不要直接下沉；先走“主动举手协议”，见 [capability-matrix §6](runtime-and-cli-capability-matrix.md#6-能力缺口的主动举手协议再次强调)。

---

## 5. VERIFY — 写完当前步，立刻验证，不拖到最后

### 5.1 三个常用验证动作

| 你要验证什么 | 命令 | 作用 |
|---|---|---|
| locator 链有没有命中、走到哪一层 | `debug_cli.find` | 验证 `find.xxx().or_xxx()` |
| helper 单独跑起来对不对 | `debug_cli.exec_step --call _helper` | 验证私有 helper |
| 整段 `run(ctx)` 当前能不能通 | `run_case.py <case_path> --runs 1` | 验证当前 case 主流程（统一入口） |

具体参数与输出看 [capability-matrix §7.4](runtime-and-cli-capability-matrix.md#74-定位--helper-验证write--verify)。

### 5.2 一组最短闭环命令示例

```bash
# 0) 设备会话（Phase 0 只做一次）
python -m outputs.tools.debug_cli.session start --kind adb

# 1) EXPLORE
python -m outputs.tools.debug_cli.snap --tag step3

# 2) [如为图标] 沉淀并验证模板
python -m outputs.tools.debug_cli.crop --name route_nav_icon --bbox 480,1820,600,1880 --dest global
python -m outputs.tools.debug_cli.template --name route_nav_icon

# 3) VERIFY locator
python -m outputs.tools.debug_cli.find \
  --rid com.tencent.map:id/route_nav \
  --or-text '开始导航' \
  --or-template route_nav_icon

# 4) VERIFY helper / run
python -m outputs.tools.debug_cli.exec_step --case outputs/scripts/.../case.py --call _open_route

# 完整执行（统一使用 run_case.py，不再用 --run）
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/run_case.py \
  outputs/scripts/.../case.py --runs 1 --driver adb --device-id <serial>
```

### 5.3 失败时怎么回退

| 失败现象 | 正确动作 |
|---|---|
| locator miss（L1 rid/desc/text 均无命中） | **查阅 SKILL.md §4.4.1 定位手册**：按决策树升级策略；不要盲猜新 rid |
| L1+L2 二次 miss（XML+OCR 均无可信元素） | **⚠️ 强制升级 L3 模板匹配**：`screenshot_with_ocr_and_yolo` → `crop` → `template_verify` → `find.template()` |
| 点了没反应 | 检查 clickable、点击区域、是否点错候选 |
| 页面变了但断言没过 | 用新的实况文本修正断言 |
| OCR 抓不到想要的文本 | 切 L2/L4，必要时局部 OCR |
| 模板命中差或不稳定 | 回模板流程补变体/缩 region/调阈值 |

> **L3 鼓励使用原则**：L3 模板匹配是对图标类、无文字按钮、画布元素的**必要且有效**识别手段。当 L1 和 L2 多次定位不到时，应立即启用 L3，而非继续反复尝试 L1/L2 或直接跳到 L5 坐标。

**只修当前步**，不要把前面已经稳定的步骤重写掉。

### 5.4 VERIFY 通过后才允许推进

当前步只有在以下条件都满足时，才算通过：

- [ ] 当前动作真的触发了预期页面变化；
- [ ] 当前断言能在真实实况下通过；
- [ ] 如果用了模板，模板验证结果可复现；
- [ ] 代码与证据路径能对应得上。

---

## 6. 一个常见的完整节奏

### 6.1 文字/控件场景

```text
snap
  ↓
根据真实 text / rid / desc 写 find.xml 或 find.text
  ↓
ctx.tap / ctx.input_text / ctx.expect_*
  ↓
debug_cli.find 验证 locator
  ↓
exec_step --call（单步） 或 run_case.py --runs 1（完整执行）
```

### 6.2 图标/画布场景

```text
snap
  ↓
crop 沉淀模板
  ↓
template 验证模板命中
  ↓
case.py 中写 find.template(name)
  ↓
exec_step 验证点击后页面变化
```

---

## 7. 反模式（看到就要停）

| 反模式 | 为什么错 | 正确替代 |
|---|---|---|
| 不连设备就开始写完整个 case | 所见非所得，第一次跑大概率挂 | 先 `session start`，再逐步 EXPLORE |
| 一次 dump 后直接连写 4~5 步 | 页面已经变了，证据过期 | 一步一 dump |
| 明明是图标场景却硬写 OCR 点击 | bbox 不稳、误点率高 | 先沉淀模板 |
| L1+L2 miss 后直接跳到 L5 坐标 | L5 依赖分辨率/env lock，不可跨设备复用 | **先尝试 L3 模板匹配**（查阅 §4.4.1 定位手册） |
| 反复尝试 L1/L2 超过 2 次仍不升级 | 浪费时间，无文字元素 L1/L2 永远不会命中 | 判定为图标场景 → 直接 L3 |
| 直接 import `RapidOCR` / `OpenCVTemplateBackend` | 绕过统一运行时，trace/evidence/caching 失效 | 用 `screen.*` / `find.template` / `vigil_toolbox.ocr` |
| 用 `time.sleep` 顶替等待 | 慢且不稳 | `ctx.wait_until_stable` / `vigil_toolbox.wait.*` |

---

## 8. Phase 1 结束前的验收

- [ ] 每个用户步骤都经过 `EXPLORE → WRITE → VERIFY`；
- [ ] 每一步都有真实 dump 证据；
- [ ] 每段新增代码都能追溯到对应的实况观察；
- [ ] 图标场景已走模板沉淀闭环；
- [ ] `run_case.py --runs 1` 已能端到端跑通至少一次；
- [ ] 确认可以进入 Phase 3，再交给 `run_case.py --runs N` 做稳定性验证。
