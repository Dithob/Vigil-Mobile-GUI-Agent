---
name: vigil-script-debugging
description: 被测应用 UI 自动化用例稳定性审查 skill。当用户写完 case.py 或要求 review 用例稳定性时，结合 代码仓库服务 源码和 知识库 知识库分析不稳定因素。分析维度：页面渲染方式(Kuikly/Hippy/原生)、控件定位策略(XML desc/OCR/坐标)、时序与等待策略、数据/环境依赖、错误处理与降级。输出稳定性分析报告，可直接追加到 case_stability_analysis.csv。触发关键词：review用例稳定性、分析不稳定因素、审查case、检查失败风险、stability review、用例稳定性审查。
---

# vigil-script-debugging

> **目标**：根据 case.py 实现代码，反向审核页面的源码实现（代码仓库服务）和已知问题（知识库），给出系统化的稳定性评估报告。

---

## 1. 使用场景

- 用户写完一个新的 case.py，需要评估稳定性
- 用户想了解某个已有 case.py 的失败风险
- 用户准备将 case 提交到 CI，需要做上线前稳定性检查
- 用户在调试失败的 case，需要从源码层面理解为什么不稳定

---

## 2. 审查流程（三步走）

```
┌── Step 1: 静态分析 case.py ─────────────────────────────────────────────────┐
│  读取 case.py 源代码，提取：                                                  │
│  - 页面/模块链路（从 schema/UI 操作到最终页面的完整路径）                       │
│  - 定位策略（L1 XML rid/desc → L2 OCR → L3 坐标 → L4 模板匹配）               │
│  - 等待策略（sleep 固定等待 vs wait_for_text 轮询 vs wait_until_stable）      │
│  - 断言策略（精确断言 vs 模糊匹配 vs 弱断言/跳过）                              │
│  - 依赖项（登录态、GPS、历史记录、家/公司地址、Apollo 配置、后端数据）            │
│  - 错误处理（try/except、None 守卫、降级逻辑）                                  │
└──────────────────────────────────────────────────────────────────────────────┘
                           ↓
┌── Step 2: 源码验证（代码仓库服务 + 知识库） ────────────────────────────────────────┐
│  对 Step 1 识别出的每个页面/模块，查询源码确认：                                 │
│  a) 渲染方式（Kuikly/Hippy/原生 XML/OpenGL）→ 决定定位策略可靠性               │
│  b) 控件属性（resource-id / content-desc / text 是否稳定）                     │
│  c) Apollo 动态控制（该页/入口是否受 Apollo 开关影响）                          │
│  d) 已知问题（知识库 知识库中是否有相关的 bug / 风险文档）                        │
│  详见 references/code-evidence-guide.md                                │
└──────────────────────────────────────────────────────────────────────────────┘
                           ↓
┌── Step 3: 风险评估 + 生成报告 ────────────────────────────────────────────────┐
│  结合 Step 1 + Step 2 的结果，按 A~H 八类风险框架输出报告：                      │
│  A=架构风险  B=环境/弹窗  C=硬编码坐标  D=OCR/定位脆弱                         │
│  E=数据依赖    F=时序竞态    G=错误处理缺失  H=环境依赖                         │
│  每条风险标注【致命/高风险/中风险/低风险】+ 具体修改建议                         │
│  输出可直接追加到 case_stability_analysis.csv 的行内容                         │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Step 1: 静态分析 case.py

读取用户指定的 case.py 文件，提取以下信息：

### 3.1 页面/模块链路

从 case.py 的 `run()` 方法或各 `_stepN_*` 方法中提取：

- 跳转方式：`open_schema()` / `from_home()` / UI 操作链 / adb命令
- 经过的页面：首页 → 搜索页 → POI详情页 → 路线页 → 导航页...
- 每个页面的类型（参考 `references/page-render-types.md`）

### 3.2 定位策略矩阵

对每个控件交互，记录：

| 策略层级 | 代码特征 | 可靠性 |
|---------|---------|--------|
| L1 XML | `find(rid=...)` / `find(desc=...)` / `find(text=...)` | 高（原生）→ 低（Kuikly desc） |
| L2 OCR | `find(text="xxx")` 或 `screen.ocr_lines` | 中（受字体/分辨率/遮挡影响） |
| L3 坐标 | `ctx.tap((x,y))` / `swipe` | 低（分辨率相关） |
| L4 模板 | `template_verify` | 中（受主题/分辨率影响） |
| L5 OCR坐标 | OCR文字→取坐标→点击 | 极低（文字标注≠可点击区域） |

### 3.3 等待策略

- 固定 sleep：`time.sleep(N)` → **只要发现立即标记为风险点**
- 轮询等待：`wait_for_text(...)` / `wait_until_stable`
- UI 响应轮询：`_poll_xml_desc(...)`

### 3.4 断言策略

- 精确断言（equals）→ 数据波动即失败
- 正则模糊匹配（contains/regex）→ 较好
- 弱断言/条件跳过（skip when missing）→ 最稳定

### 3.5 依赖项清单

| 依赖类型 | 检查方式 |
|---------|---------|
| 登录态 | 代码中是否有登录检查/自愈 |
| GPS 定位 | 是否依赖真实 GPS
| 历史数据 | 是否依赖已有历史记录/收藏 |
| 家/公司地址 | 是否检查已设置 |
| Apollo 配置 | 入口是否可能被开关关闭 |
| 后端数据 | 搜索结果、运力、天气等 |

### 3.6 错误处理

- 是否有 None 守卫（`if element is None: return/skip`）
- 是否有 try/except 静默吞错
- 是否有重试机制
- 降级策略是否存在

---

## 4. Step 2: 源码验证

### 4.1 代码仓库服务 源码查询

对每个关键页面/组件，使用 代码仓库服务 MCP 工具查询：

```
# 搜索策略
- 页面类名：如 DriveRoutePage、WalkNavPage
- 控件 ID：如 iv_overview、navi_panel_crossing_normal_view
- Apollo Key：如 route_tab_display、home_driver_entrance
- 渲染框架：Kuikly/Hippy 相关代码
```

**Android 平台主要仓库（知识库 git 可直接语义检索）：**
- `MapAppRoute` — 路线规划页
- `TencentNav` — 导航页
- `MapAppPoi` — POI 详情页
- `MapAppLauncher` — 首页/入口
- `MapBusiness` — 驾车/货车/步行 Tab
- `KuiklyBusiness` — Kuikly 渲染的页面（搜索SUG/沿途搜/多方案等）

**代码仓库服务 精确代码搜索常用项目 ID：**
- Android: `map-android/MapAppRoute`、`map-android/TencentNav`、`map-android/MapAppLauncher`

### 4.2 知识库 知识库查询

对每个页面组件的已知问题：
```
- knowledge_uuid: <HEX> (Android 平台)
- knowledge_uuid: <HEX> (iOS 平台，部分有 android 参考)
- query: "<页面名> 已知问题 稳定性"
- keyword: "页面名;Apollo;Kuikly;渲染;bug"
```

### 4.3 关键验证项

| 检查项 | 查询内容 | 风险判断 |
|--------|---------|---------|
| 渲染框架 | 该页面使用 Kuikly/Hippy/原生？ | Kuikly→desc不可靠；Hippy→无XML |
| resource-id 稳定性 | 源码中 android:id 是否固定？ | 动态生成→L1 策略不可靠 |
| content-desc 稳定性 | 源码中 setContentDescription 是否动态？ | 动态生成→L1 desc 不可靠 |
| Apollo 开关 | 源码中是否有 Apollo.getBoolean(...)？ | 有开关→入口可能动态消失 |
| AB 实验 | 源码中是否有 ABTestManager？ | 有实验→功能不同用户不同 |
| 异步渲染 | 页面是同步还是异步加载？ | 异步→需要轮询等待 |
| 地图画布 | 该标记/气泡在底图层还是 View 层？ | 底图层→无 XML，不可 OCR 定位 |

---

## 5. Step 3: 风险评估 + 生成报告

### 5.1 风险分类框架

| 代码 | 类别 | 致命风险示例 |
|------|------|------------|
| A | 架构/渲染方式 | Kuikly 热更新 desc 变化；Hippy 无 XML；OpenGL 不可定位 |
| B | 环境/弹窗/登录 | 运营弹窗阻断；未登录功能不可用；Apollo 关闭入口 |
| C | 硬编码/坐标 | 固定坐标 swipe(540,1800)；_MAP_TOP=340 硬编码 |
| D | OCR/定位脆弱 | OCR 正则过窄；字体/分辨率变化即误判 |
| E | 数据/后端依赖 | 搜索结果随算法变化；运力波动；天气实时数据 |
| F | 时序/竞态/等待 | sleep 固定等待；页面异步加载未轮询；Toast 错过 |
| G | 错误处理缺失 | 无 None 守卫；try/except 静默吞错导致假通过 |
| H | 环境/硬件依赖 | GPS；蓝牙耳机；微信登录 |

### 5.2 风险等级

- **【致命】**：100% 会在某些条件下失败，且无兜底
- **【高风险】**：大概率不稳定，需立即改进
- **【中风险】**：偶发失败，建议优化
- **【低风险】**：基本稳定，可保持

### 5.3 输出格式

输出两部分：

**A. 稳定性分析报告（Markdown）**
```
## case_xxx 稳定性分析报告

### 页面链路
首页(Kuikly) → 驾车多方案(Kuikly) → 导航原生

### 风险项

| # | 类别 | 等级 | 位置 | 风险描述 | 源码证据 | 建议 |
|---|------|------|------|---------|---------|------|
| 1 | A | 致命 | step3 L45 | Kuikly渲染 desc 动态生成 | RouteTabNavBarView.java L234 desc=sprintf | 改用 rid 定位 |
| 2 | C | 高风险 | step1 L12 | 硬编码坐标 tap(540,1800) | - | 改为 screen.height*0.7 |
| 3 | F | 致命 | step5 L89 | sleep(10) 等待导航 | NavEntry.java异步渲染 | 改为轮询 wait_for_text |

### 总体评估
- 致命风险: 2 个
- 高风险: 1 个
- 稳定性评分: 30/100（不建议上线）
```

**B. CSV 追加行（可直接粘贴到 case_stability_analysis.csv）**
```
<模块>,<分组>,<case_id>,<成功次数>,<页面链>,<断言>,<不稳定因素>,强烈建议修改,<建议>,<author>,<优先级>
```

---

## 6. 快速参考

### 6.1 常见页面渲染方式速查

参见 `references/page-render-types.md`

### 6.2 源码分析指南

参见 `references/code-evidence-guide.md`

### 6.3 使用示例

**用户输入**：
```
review 这个 case 的稳定性：outputs/scripts/driving/case_driving_xxx.py
```

**执行流程**：
1. 读取 case.py → 提取页面链/定位策略/依赖项
2. 对每个关键页面 → 代码仓库服务 查源码(确认渲染方式/Apollo/控件属性)
3. 对每个关键页面 → 知识库 查已知问题
4. 对照 risk 框架输出报告 + CSV 行
```

### 6.4 GBAK 约束（与 `case_stability_analysis.csv` 对齐）

生成 CSV 行时，"不稳定因素" 列必须遵循以下格式：

```
【致命/高风险/中风险 - 类别】具体问题 → 失败表现 → 根因（附带源码证据）
```

**禁止**使用简短标签（如 `"1. A 驾车入口未找到"`），必须展开为完整因果描述。

---

## 7. 局限性声明

- 源码验证依赖 代码仓库服务/知识库 的索引覆盖度，部分新版本代码可能未同步
- 稳定性评分仅供相对比较，并非绝对指标
- 建议在设备上实际跑 3 轮以上后再做最终判断
