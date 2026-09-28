---
name: vigil-script-debugging
description: 被测应用 Figma 设计走查与截图上传 skill。当用户需要对指定 Figma workflow（wf-xxxxxxxx）进行 UI 走查时触发，完成：①调用 figma_auto_test 工具拉取设计截图；②结合测试用例/知识库理解走查意图；③使用 Pre-Step 全链路探索 + exec_step_with_observ 单步调试逐步到达目标页面并截图；④按"3步走"上传到 Figma 平台完成走查对比。触发关键词：figma走查、UI走查、设计走查、截图上传、上传截图到figma、figma对比、wf-开头的workflow id。
---

# vigil-script-debugging

> **目标**：从 Figma 设计平台拉取设计截图 → 结合用例/知识库推断走查意图 → Pre-Step 全链路探索确认路径 → 逐步单步调试到达目标页面 → 截图保存 → "3步走"上传到 Figma 平台完成 UI 走查对比。
> 
> **核心原则**：「探索到达」优先于「写稳定脚本」。探针文件是一次性临时文件，允许裸 sleep/写死坐标，**但必须使用 `exec_step_with_observ` 单步调试模式逐步推进**。

---

## 0. 全流程总览

```
┌── Phase 1（准备）──────────────────────────────────────────────┐
│  ① 拉取 Figma 设计图（via_curl=true 强制）                      │
│  ② 解析 需求平台 需求 + 关联已有测试用例                              │
│  ③ 检索 knowledge/ / ui_index_summary 推断页面跳转链              │
│  ④ 逐张图片分类（页面 vs 组件）+ 输出走查意图分析表                 │
└────────────────────────┬───────────────────────────────────────┘
                         ↓
┌── Phase 2（探索-截图循环）───────────────────────────────────────┐
│  ① Pre-Step【必须】：关键路径全链路探索                             │
│     spec_query(path) 确认页面跳转链                               │
│     spec_step_pack 逐页拉取 pitfalls/components                  │
│     snap / screenshot_with_ocr_and_yolo 逐页控件快照感知          │
│     find 验证关键控件可达性                                       │
│     关键路径确认 Gate（四项全通过）                                │
│                                                                 │
│  ② 逐组探针编写+单步调试（Pre-Step Gate 通过后开始）              │
│     for probe_group in groups:                                   │
│       连接设备 session_start                                     │
│       生成探针骨架 generate_probe_tmpfile                       │
│       for step in navigation_steps:                              │
│         exec_step_with_observ --call _step_xxx (MCP 单步)        │
│         失败 → 排查 → 回退/修正 → 重试                          │
│       到达目标页 → ctx.snapshot_and_save() 截图                   │
│                                                                 │
│  ③ 组件状态触发+截图（同一探针内追加步骤）                        │
│     触发弹窗/选中态/数据注入 → 等待渲染 → 截图                    │
└────────────────────────┬───────────────────────────────────────┘
                         ↓
┌── Phase 3（上传+收尾）─────────────────────────────────────────┐
│  ① "3步走"上传每张截图到 Figma：                                 │
│     Step 1: get_upload_url → 获取预签名 COS PUT URL             │
│     Step 2: curl PUT → 直传 COS（内网）/ base64（外网备用）      │
│     Step 3: upload(cos_url) → 完成落库 + 与 Figma 节点配对      │
│  ② 输出走查汇总报告                                             │
│  ③ session_stop 断开设备                                        │
└─────────────────────────────────────────────────────────────────┘
```

---

## 1. 铁律

| # | 铁律 | 说明 |
|---|------|------|
| ① | **必须先连设备再探索** | Phase 2 必须先 `session_start`，否则跳过探针执行 |
| ② | **探针文件是临时一次性文件** | 放在 `outputs/figma_probe_tmpfile/wf-xxx/` 下，不提交 git，不做 lint，不追求稳定性 |
| ③ | **必须使用 via_curl=true 下载** | Phase 1 下载设计图时**禁止**尝试 save_dir 参数（会失败），直接使用 via_curl=true 模式 |
| ④ | **必须使用 "3步走" 上传** | Phase 3 上传时**禁止**直接传 image_path 或 image_data，必须：get_upload_url → curl PUT → upload(cos_url) |
| ⑤ | **必须使用 exec_step_with_observ 单步调试** | Phase 2 探索过程**禁止**一次性 run_case.py 执行完整探针，必须逐步单步调试直到到达目标页面 |
| ⑥ | **优先 schema 快速跳转** | 参考 `knowledge/app_schema/mapapp协议.md` 和 `schema_jump.py`；跳转比手动点击快 10 倍 |
| ⑦ | **截图必须配对 node_id** | 上传时 `node_id` 取自 Figma 下载时返回的文件名（如 `3965_3352_xxx.png` → node_id=`3965:3352`） |
| ⑧ | **单个页面最多 2 轮探索** | 超过 2 轮仍无法到达目标页面时，记录 skip，继续下一张图片 |
| ⑨ | **COS 上传必须走内网** | 预签名 URL 仅限内网 PUT；办公网直连会 403，需要确认网络环境 |
| ⑩ | **先判断图片类型再写探针** | Phase 1 必须先完成所有图片的「页面 vs 组件」分类，输出走查意图分析表，再开始 Phase 2 |
| ⑪ | **组件必须关联父页面** | 组件类图片不单独导航，必须找到所属父页面，在父页面的探针中追加组件截图步骤 |
| ⑫ | **状态无法触发时跳过并标注** | 组件的特定状态（加载态/错误态）若无法在探针中可靠触发，跳过并在报告中标注「需手动准备」|
| ⑬ | **必须结合用例和知识库推断路径** | Phase 1 分析阶段**必须**检索 test_cases/、knowledge/、ui_index_summary 来推断页面跳转链，不能仅凭图片猜测 |

---

## 2. Phase 1 — 准备

### 2.1 拉取 Figma 设计截图（强制 via_curl=true）

> **⚠️ 重要**：**禁止**先尝试 `save_dir` 参数（已知不可用），**必须**直接使用 `via_curl=true` 模式。

```
# Step 1: 调用 figma_auto_test 工具（via_curl=true 是唯一正确方式）
figma_auto_test(
  action="download",
  workflow_id="wf-e16172a1",   # 用户输入的 workflow id
  via_curl=true,                # ⚠️ 强制，不要省略
  offset=0,
  max_images=50
)

# Step 2: 把返回的 curl_script 写入脚本文件（禁止直接作为命令行执行）
write_to_file(
  filePath="/tmp/<returned_suggested_script_filename>",
  content="<返回的 curl_script 原样写入>"
)

# Step 3: 创建目标目录并执行脚本
execute_command("mkdir -p /tmp/wf-xxx && cd /tmp/wf-xxx && bash /tmp/<script_filename>")

# Step 4: 如果 has_more=true，用 next_offset 重复以上步骤
```

详见 `references/figma-download-guide.md`。

### 2.2 解析 需求平台 需求 + 关联测试用例

#### 2.2.1 解析 需求平台 需求

当 figma_auto_test 返回中包含 `需求平台_id` 时，调用 `需求平台_mcp_http` 获取需求详情：

```
proxy_execute_tool(
  tool_name="get_story_detail",
  params={"workspace_id": "<项目ID>", "id": "<需求平台_story_id>"}
)
```

#### 2.2.2 【新增】检索已有测试用例（必须）

> **核心改进**：Phase 1 必须**主动检索**本地已有的测试用例和知识库，推断页面跳转链和目标元素，而非仅凭 Figma 图片猜测。

**检索优先级**：

```
① 搜索 outputs/test_cases 下相关域的 case.py/case.md
   → 了解该功能的已有测试覆盖点和操作路径
   
② 检索 knowledge/被测应用/ 和 knowledge/页面业务知识/
   → 了解功能入口、页面跳转关系、业务规则
   
③ 检索 .workbuddy/skills/vigil-script-authoring/same_origin/ui_index_summary/
   → 获取页面路径链、resource-id、accessibility label
   
④ 使用 spec_query(path) 查询 specs 知识图谱
   → 确认页面间的跳转边和 components/pitfalls
   
⑤ 使用 case_index_search 查询历史 @operation 片段
   → 找到类似操作的代码片段参考
```

**示例**：

```text
# 假设 Figma 图片显示的是"首页热状态组"
→ codebase_search("首页 热状态 入口", path="outputs/test_cases")
→ 发现 case_home_hot_status.py 有相关操作
→ 读取 case.md 了解操作路径：schema_jump.home() → 点击热状态入口
→ spec_query(action="path", from_page="MapHomePage", to_page="HotStatusPage")
→ 确认跳转链：MapHomePage --tap(热状态入口)--> HotStatusExpandPage
```

### 2.3 逐图分析走查意图

#### 2.3.1 第一步：判断图片类型（页面 vs 组件）

下载到的每张 Figma 图片，**首先判断它是「完整页面」还是「页面内的某个组件/状态」**：

| 判断依据 | 页面（Page） | 组件/状态（Component/State） |
|---------|------------|---------------------------|
| 图片尺寸 | 接近手机全屏比例（9:19.5 左右） | 局部区域，明显比全屏小 |
| 内容特征 | 包含状态栏、导航栏或底部 Tab | 仅显示某一区块（卡片/弹窗/按钮组/列表项等）|
| 命名规律 | 含 "page"/"screen"/"首页"/"详情页" 等 | 含 "component"/"状态"/"empty"/"loading"/"error"/"selected" 等 |
| description 字段 | 描述整个页面功能 | 描述某个元素的特定状态 |

**判断结果决定后续处理策略不同**，见下文。

#### 2.3.2 对「完整页面」图片的分析

对每张**页面类**设计图，分析：

1. **目标页面**：这是哪个功能页面？对应哪个 PageId？
2. **跳转路径**：【结合 §2.2.2 检索结果】如何从首页到达该页面
3. **走查验证点**：需要对比哪些 UI 元素（布局、文字、颜色、图标、间距）
4. **可用 schema**：是否有对应的 schema 快速跳转（参考 `knowledge/app_schema/mapapp协议.md`）
5. **数据前置**：达到该页面是否需要特定数据（收藏列表、行程记录、登录态等）

**当不了解页面跳转路径时**（按优先级尝试）：
- [x] 搜索 `test_cases/` 目录找相关 case.py
- [x] 检索 `same_origin/ui_index_summary/` 找页面定位信息
- [x] 查询 `specs/` 知识图谱 `spec_query(path)`
- [x] 搜索 `knowledge/` 目录
- 多次尝试仍找不到的页面记录跳过，继续下一张

#### 2.3.3 对「组件/状态」图片的分析

**① 关联所属页面**

组件不能脱离页面单独走查——必须先确定它**属于哪个页面**：

```
分析步骤:
1. 查看同一 workflow 内其他图片，找出与此组件视觉上同属一个页面的「父页面图片」
2. 如果 description 中有 "属于 XXX 页" / "在 XXX 页面中" 等描述，直接提取
3. 如果 figma_auto_test 返回的 images[] 中有 parent_node_id 或 group 字段，用于关联
4. 仍无法确定时：codebase_search("<组件名称> 页面") 在 knowledge/ 和 ui_index_summary/ 中搜索
```

**② 识别组件触发的「状态条件」**

| 常见状态类型 | 判断特征 | 触发/准备方法 |
|------------|---------|------------|
| **空态 / 无数据态** | 图片中有"暂无数据"/"还没有 xxx" 等文案 | 确保对应数据为空（不注入，或清理数据）|
| **加载态** | 图片中有骨架屏 / loading 动画 | 网络弱/抓包延迟模拟，或探针中监听特定时机截图 |
| **错误态** | 图片中有"加载失败"/"网络异常" 等 | 断网/mock 接口返回错误 |
| **有数据态（特定数量）** | 图片中有 N 条列表项 | 用 `data_inject`（seed_favorites/seed_plan 等）注入指定数量数据 |
| **选中/激活态** | 某元素有高亮/选中样式 | 探针中先点击对应元素触发选中，再截图 |
| **弹窗/浮层态** | 有浮层遮盖底部页面 | 探针中执行触发弹窗的操作（点击某按钮），再截图 |

#### 2.3.4 同组图片的关联分析输出

完成所有图片的类型判断后，输出一张**走查意图分析表**（在开始探索前）：

```
## 走查意图分析 · wf-e16172a1

### 需求平台 需求
- **名称**: 【AI】我的页面新增「我的钱包」入口产品需求文档
- **链接**: https://需求平台.internal/<ID>/prong/stories/view/<ID>
- **平台**: 双端(安卓&iOS)

### 已关联的测试用例/知识库
- case_home_hot_status.py → 首页热状态操作路径
- knowledge/被测应用/首页热状态.md → 热状态业务规则
- ui_index_summary/home.md → 首页控件定位信息

### 图片分类总览

| # | node_id | 类型 | 所属页面 | 状态描述 | 数据准备需求 | 推断跳转路径 | 来源依据 |
|---|---------|------|---------|---------|------------|-------------|---------|
| 1 | 3965:3352 | 页面 | MapHomePage（自身）| 默认态 | 无 | schema_jump.home() | case_home_hot_status.py |
| 2 | 3975:13184 | 页面 | MapHomePage（自身）| 多热状态折叠态 | 需多条热状态数据 | schema_jump.home() + data_inject | knowledge/热状态.md |
| 3 | 3979:20292 | 组件 | MapHomePage（↑ 同页）| 台风轨迹卡片 | 需台风数据 | 依赖上方页面导航 | spec_step_pack(HotStatusPage) |
```

此表指导 Phase 2 的探针编写顺序：**同属一个父页面的组件，与该页面合并为一次探针执行**，减少重复导航。

---

## 3. Phase 2 — 探索-截图循环

> **核心改进**：采用与 `vigil-script-authoring` 相同的 **Pre-Step → 逐步单步调试** 模式。
> 目标不是写稳定的 case.py，而是**根据页面不断探索和点击到达需要截图的页面**。

### 3.0 Pre-Step — 关键路径全链路探索（Phase 2 第一步，必须）

> **目的**：在动笔写任何探针代码之前，先通过 MCP 工具完整走一遍所有页面节点，建立「页面跳转链 + 每个节点的可用控件快照」，形成后续编写的唯一依据。
> **原则**：先看全、再下手。每个页面至少用 `snap` 或 `screenshot_with_ocr_and_yolo` 感知一次。

#### 3.0.1 页面跳转链确认（spec_query 路径规划）

```text
# 从起点页到终点页的完整跳转路径（BFS 多跳）
spec_query(action="path", from_page="<起始页>", to_page="<终止页>", max_hops=6)

# 拉取路径上每个中间页的 step pack（含 components / pitfalls / 出入跳转）
spec_step_pack(page="<PageId_1>")
spec_step_pack(page="<PageId_2>")
# ... 逐页拉取
```

> 若 spec_query 返回多条路径，优先选择与 **§2.2.2 检索到的测试用例操作路径** 最接近的那条。

#### 3.0.2 逐页控件快照感知（snap / screenshot_with_ocr_and_yolo）

按页面跳转顺序，**依次**将 App 导航到每个页面，对每个页面执行：

```text
# 步骤 1：导航到目标页面（schema / 点击跳转）
# 步骤 2：快照感知（二选一）
snap()                          # 优先：获取 compact view（XML + OCR 合并行）
screenshot_with_ocr_and_yolo()  # 补充：密集 bbox 探测（OCR + 图标并行）

# 步骤 3：关键控件验证（针对走查涉及的具体元素）
find(strategy="rid", value="<resource-id>")   # L1 验证
find(strategy="text", value="<文字>")          # L2 验证
```

**感知产物记录格式**（逐页填写，供编写探针时直接引用）：

```
页面 <PageId>：
  - OCR 可见文字：[xxx, xxx, ...]
  - 关键 resource-id：[com.tencent.map:id/xxx, ...]
  - 待操作元素：[元素描述 → L? 定位策略]
  - 跳转触发元素：[点击 xxx → 进入 <下一页>]
  - 已知 Pitfall：[来自 spec_step_pack 的 pitfalls]
  - 渲染方式：<Kuikly / Hippy / 原生 / OpenGL>（影响定位策略选择）
```

#### 3.0.3 关键路径确认 Gate

完成所有页面感知后，必须在推进到 3.1 之前进行以下自检：

| 检查项 | 通过条件 |
|--------|----------|
| 页面链完整 | 每个目标页面都已感知过 |
| When 操作可落地 | 每条导航操作都已找到对应控件/方案 |
| Then 截图可落地 | 每个截图目标都已确认感知位置 |
| Pitfall 已知 | 路径上每页的 pitfalls 已读取，高风险坑已标注 |

> **任何一项未通过 → 补充感知，不得进入 3.1。**

### 3.1 连接设备

```
# MCP 工具（推荐）
session_start(kind="adb")

# 查询 device_id
session_status()
```

### 3.2 生成探针骨架

使用 `scripts/generate_probe_tmpfile.py` 生成临时探针文件：

```bash
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-debugging/scripts/generate_probe_tmpfile.py \
  --workflow-id wf-e16172a1 \
  --page-id "3965_3352" \
  --page-desc "首页默认态" \
  --schema "mapapp://map/maphome" \
  --out outputs/figma_probe_tmpfile/wf-e16172a1/
```

产物：`outputs/figma_probe_tmpfile/wf-e16172a1/tmp_probe.py`

### 3.3 【核心】逐步单步调试到达目标页面

> **核心改进**：**禁止**一次性 `run_case.py` 执行完整探针。必须使用 `exec_step_with_observ` **逐步单步调试**，每步都观察结果后再决定下一步。

#### 3.3.1 单步调试循环

```text
for step_i in navigation_steps:
    ① 基于 3.0 Pre-Step 感知产物决策：locator 策略 / action
    ② 写/修改 tmp_probe.py 中的 _stepN_xxx 函数
    ③ exec_step_with_observ(case_path="...", call="_step_i")  # MCP 单步
    ④ 观察 OCR / XML / 截图 结果
       通过 → 继续 step i+1
       失败 → 按 3.4 排查 → 修正 → 重试（最多 2 轮/步）
    
到达目标页面后：
    ⑤ 调用 _probe_snapshot(ctx) 截图保存
```

**MCP 调用示例**：

```json
{
  "serverName": "vigil-device-bridge",
  "toolName": "exec_step_with_observ",
  "arguments": "{\"case_path\": \"outputs/figma_probe_tmpfile/wf-e16172a1/tmp_probe.py\", \"call\": \"_probe_navigate\", \"kind\": \"adb\", \"device_id\": \"<device_id>\"}"
}
```

#### 3.3.2 探针函数编写规范

探针文件结构（**临时文件，不做 lint**）：

```python
"""
Figma 走查临时探针 — wf-e16172a1 / 3965:3352

⚠️ 临时文件，不做 lint，不提交 git
目标：快速到达目标页面并截图，不追求稳定性
"""
import os
import time
import logging

from outputs.vigil_toolbox import schema_jump

logger = logging.getLogger(__name__)


PROBE_META = {
    "workflow_id": "wf-e16172a1",
    "page_id": "3965:3352",
    "page_desc": "首页默认态",
    "save_dir": "/tmp/wf-e16172a1-shots",
}


def _probe_navigate(ctx):
    """快速导航到目标页面.
    
    基于 Pre-Step 感知产物编写，目标是「到达」而非「稳定」.
    允许裸 sleep、写死坐标、简化定位策略.
    """
    # 方式 1: schema 直跳（最快，推荐）
    schema_jump.home(ctx)
    
    # 方式 2: 如果需要多步操作（基于 Pre-Step 感知）
    # screen = ctx.capture()
    # btn = find.xml(desc=r"热状态").resolve(screen)
    # if btn:
    #     ctx.tap(btn, name="tap_hot_status")
    #     time.sleep(1)


def _probe_snapshot(ctx):
    """截图保存到本地."""
    save_dir = PROBE_META["save_dir"]
    os.makedirs(save_dir, exist_ok=True)

    page_id_safe = PROBE_META["page_id"].replace(":", "_")
    save_path = os.path.join(save_dir, f"{page_id_safe}_actual.png")

    try:
        # 方式 1: snapshot_and_save（优先）
        ctx.snapshot_and_save(path=save_path)
        logger.info(f"截图已保存: {save_path}")
    except (AttributeError, TypeError):
        # 方式 2: capture + image_bytes（退化）
        screen = ctx.capture()
        with open(save_path, "wb") as f:
            f.write(screen.image_bytes)
        logger.info(f"截图已保存（退化模式）: {save_path}")

    return save_path


def run(ctx):
    """探针主流程."""
    try:
        _probe_navigate(ctx)
        time.sleep(2)  # 等待页面稳定（探针允许裸 sleep）
        _probe_snapshot(ctx)
    finally:
        pass  # 探针不做现场清理
```

### 3.4 调试失败的排查

当 `exec_step_with_observ` 返回失败时：

| 顺序 | 排查内容 | 来源 |
|------|----------|------|
| **1** | 阅读 ERROR 内容 + traceback | stdout 输出 |
| **2** | 读 PAGE STATE 分析当前页面状态：截图 / OCR 文字 / XML 节点 | stdout + annotated 截图 |
| **3** | 对比 Pre-Step 感知产物，判断是否页面状态不符 | 综合 1 + 2 |
| **4** | 修正 locator 策略或增加等待时间 | 参考 3.0 感知产物 |

**常见失败原因**：

| 原因 | 表现 | 下一步 |
|------|------|--------|
| 定位未命中 | OCR/XML 无对应文字/节点 | 升级定位策略（L1→L2→L3）|
| 页面未跳转 | 当前页仍在上一页 | 增加等待时间或检查 schema 参数 |
| 弹窗遮挡 | 关键元素被弹窗覆盖 | 先关闭弹窗再操作 |
| 数据缺失 | 目标组件未出现 | 注入数据或标注「需手动准备」|

### 3.5 组件类图片的截图（合并到父页面探针）

**组件不单独生成探针文件**，而是在其所属父页面的探针文件中追加 `_probe_component_xxx` 函数：

```python
# 在同一个 tmp_probe.py 中，页面探针之后追加组件探针

def _probe_component_3979_20292_typhoon(ctx):
    """截取「台风轨迹卡片」组件.

    所属页面: MapHomePage（依赖 _probe_navigate 已到达该页面）
    目标状态: 台风轨迹卡片展示
    数据准备: 需要台风数据（如无法注入则跳过）
    """
    import time
    # 如果需要额外操作才能看到组件（如展开热状态列表）
    # screen = ctx.capture()
    # expand_btn = find.xml(desc=r"展开").resolve(screen)
    # if expand_btn:
    #     ctx.tap(expand_btn, name="expand_hot_status")
    #     time.sleep(1)
    
    time.sleep(0.5)  # 等待渲染
    save_path = os.path.join(PROBE_META["save_dir"], "3979_20292_typhoon_actual.png")
    try:
        ctx.snapshot_and_save(path=save_path)
    except (AttributeError, TypeError):
        screen = ctx.capture()
        with open(save_path, "wb") as f:
            f.write(screen.image_bytes)


def run(ctx):
    """探针主流程：先页面截图，再逐个组件截图."""
    try:
        _probe_navigate(ctx)                      # 导航到父页面
        _probe_snapshot(ctx)                      # 父页面整体截图
        _probe_component_3979_20292_typhoon(ctx)  # 组件截图 1
        # ... 更多组件截图
    finally:
        pass
```

---

## 4. Phase 3 — 上传截图到 Figma（"3步走"强制流程）

> **⚠️ 核心改进**：**禁止**直接传 `image_path` 或 `image_data`（已知不可用或受限）。
> **必须**严格按照以下 3 步执行。

### Step 1: 获取预签名 COS 上传 URL

```json
{
  "serverName": "tencent-map-ai-test",
  "toolName": "figma_auto_test",
  "arguments": "{\"action\": \"get_upload_url\", \"workflow_id\": \"wf-e16172a1\", \"filename\": \"3965_3352_actual.png\"}"
}
```

**返回示例**：
```json
{
  "code": 0,
  "data": {
    "put_url": "http://<bucket>.cos-internal.../...",
    "cos_url": "https://<bucket>.cos.ap-guangzhou.../...",
    "key": "design-reviews/ui-test/wf-xxx/xxx.png",
    "expires_in": 300
  }
}
```

### Step 2: 直传 COS

#### 方案 A: 内网直传（CI/内网机器，首选）

```bash
curl -X PUT --upload-file /tmp/wf-e16172a1-shots/3965_3352_actual.png \
  '<put_url>' \
  -o /tmp/wf-e16172a1/upload_3965_3352.log \
  -w "HTTP_CODE:%{http_code}" 2>&1
```

**判断标准**:
- HTTP 200 → 上传成功，继续 Step 3
- HTTP 403 → 外网限制，切换方案 B

#### 方案 B: base64 上传（外网 办公网备用）

⚠️ 当 `put_url` 是 `cos-internal` 域名时，办公网直连会 403，必须走此方案。

```python
import base64
with open("/tmp/wf-e16172a1-shots/3965_3352_actual.png", "rb") as f:
    image_data = base64.b64encode(f.read()).decode()

# 调用 MCP 工具（服务端走内网上传，一步完成上传+落库）
figma_auto_test(
  action="upload",
  workflow_id="wf-e16172a1",
  screenshots=[{
    "image_data": image_data,       # base64 编码
    "filename": "3965_3352_actual.png",
    "node_id": "3965:3352"
  }]
)
# ⚠️ 方案 B 成功后直接结束，不需要再执行 Step 3
```

### Step 3: 落库（仅方案 A 内网 PUT 成功后需要此步）

```json
{
  "serverName": "tencent-map-ai-test",
  "toolName": "figma_auto_test",
  "arguments": "{\"action\": \"upload\", \"workflow_id\": \"wf-e16172a1\", \"screenshots\": [{\"url\": \"<cos_url>\", \"filename\": \"3965_3352_actual.png\", \"node_id\": \"3965:3352\"}]}"
}
```

**返回示例**：
```json
{
  "code": 0,
  "message": "截图上传完成，尚未启动 AI 走查",
  "data": {
    "uploaded_count": 1,
    "total_count": 1,
    "status": "pending"
  }
}
```

### 上传决策速查

| 场景 | 推荐方案 | 步骤 |
|------|---------|------|
| 内网 CI 环境 | 方案 A（curl PUT） | Step 1 → Step 2 → Step 3 |
| 办公网（外网） | 方案 B（base64） | Step 1 → Step 2B（一步完成） |
| 图片 < 500KB | 均可 | 方案 B 更简单 |
| 图片 > 2MB | 方案 A（避免 base64 内存溢出） | Step 1 → Step 2 → Step 3 |

详见 `references/figma-upload-guide.md`。

---

## 5. 走查报告输出

完成所有截图上传后，输出走查汇总报告：

```
## Figma 走查完成 · wf-e16172a1

### 基本信息
- **Workflow ID**: wf-e16172a1
- **需求平台 需求**: 【AI】我的页面新增「我的钱包」入口
- **走查时间**: 2026-08-25 19:00 ~ 19:30
- **设备**: Android 3DK0225528047952

### 走查结果
| # | node_id | 类型 | 所属页面 | 状态 | 截图路径 | 上传状态 | 备注 |
|---|---------|------|---------|------|---------|---------|------|
| 1 | 3965:3352 | 页面 | MapHomePage | 默认态 | /tmp/.../3965_3352_actual.png | ✅ 已上传 | — |
| 2 | 3979:20292 | 组件 | MapHomePage | 台风轨迹 | /tmp/.../3979_20292_actual.png | ✅ 已上传 | 注入了台风数据 |
| 3 | 3975:13184 | 页面 | MapHomePage | 折叠态 | — | ⏭ 跳过 | 无法触发多条热状态 |

### 统计
- 走查图片总数：N 张（页面 X 张 / 组件 Y 张）
- 成功上传：M 张
- 跳过（无法到达页面）：K 张
- 需手动准备：J 张

### 关键发现
#### ✅ 符合设计的部分
1. ...

#### ❌ 不符合设计的部分
1. ...

#### ⚠️ 需进一步验证的部分
1. ...

### 关联的知识库/用例来源
- case_home_hot_status.py → 提供了热状态操作路径
- knowledge/首页热状态.md → 提供了业务规则
- ui_index_summary/home.md → 提供了控件定位信息

### 后续处理建议
...
```

---

## 6. references 索引

| 文档 | 内容 |
|------|------|
| `references/figma-download-guide.md` | figma_auto_test download 参数详解 + **via_curl=true 强制模式** + 分页循环策略 |
| `references/figma-upload-guide.md` | **"3步走"上传流程**（get_upload_url → curl PUT → upload）+ base64 备用方案 + node_id 解析规则 |
| `references/probe-writing-guide.md` | 临时探针文件编写规范 + **exec_step_with_observ 单步调试模式** + snapshot_and_save 用法 + 探索止损策略 |

---

## 7. scripts 索引

| 脚本 | 用途 |
|------|------|
| `scripts/generate_probe_tmpfile.py` | 生成 `outputs/figma_probe_tmpfile/<wf-id>/tmp_probe.py` 临时探针骨架 |

---

## 附录：常见问题排查

### Q1: 下载图片时 save_dir 参数报错怎么办？
**A**: 这是已知限制。**必须**使用 `via_curl=true` 参数，将返回的 curl_script 写入文件后执行。参见 §2.1。

### Q2: 上传图片时 image_path 参数不可用怎么办？
**A**: 这是已知限制。**必须**使用 "3步走" 流程：get_upload_url → curl PUT → upload(cos_url)。参见 §4。

### Q3: 探针执行后截图是桌面而不是目标页面怎么办？
**A**: 可能原因：
1. schema 跳转参数错误（检查 schema_jump 方法是否正确）
2. App 未在前台（先执行 terminate_and_launch_app 冷启动）
3. 等待时间不足（增加到 3-5 秒）

### Q4: 如何判断应该用 schema 跳转还是手动点击？
**A**: 优先级：
1. **schema 直跳**（最快）：参考 `schema_jump.py` 封装的方法
2. **Pre-Step 感知后的 click**：基于 snap/find 结果点击具体元素
3. **坐标兜底**（最后选择）：探针允许写死坐标

### Q5: 组件状态无法触发怎么办？
**A**: 在报告中标注「需手动准备」，并说明需要的触发条件（如"需要有进行中的打车订单"）。不要无限尝试触发。
