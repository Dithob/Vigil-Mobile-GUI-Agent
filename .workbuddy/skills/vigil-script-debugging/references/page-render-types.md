# 被测应用页面渲染方式速查

> 用于 Step 2 源码验证时快速判断定位策略可靠性。  
> 基于已知的源码结构和 Kuikly/Hippy 迁移现状。

## 渲染框架对照

| 渲染方式 | 特征 | XML 可用性 | OCR 可用性 | 定位策略建议 |
|---------|------|-----------|-----------|------------|
| **原生 Android View** | 标准 XML 布局 | ✅ rid/desc/text | ✅ | L1 rid 优先 → L1 desc → OCR 兜底 |
| **Kuikly** | Kotlin 跨平台 UI | ⚠️ content-desc 动态生成 | ✅ | L1 desc 需验证稳定性 → OCR 兜底 |
| **Hippy** | React Native 容器 | ❌ 无 XML 节点 | ✅ 仅 OCR | L2 OCR 为主 + wait_until_stable |
| **OpenGL/底图层** | 地图渲染引擎 | ❌ 无 XML | ❌ OCR 不可靠 | L4 模板匹配 + 坐标推算(基于 ViewGroup) |
| **H5/小程序** | WebView 内嵌 | ❌ 无 XML | ⚠️ 页面可滚动 | L2 OCR + 页面截图 |

## 常见页面渲染方式

### 首页相关

| 页面/组件 | 渲染方式 | 风险 | 备注 |
|----------|---------|------|------|
| 首页整体 | 原生 + Hippy | B | 金刚位/入口可热更新 |
| 天气组件 | Hippy | DAH | 依赖实时天气 API |
| 搜索框 | Kuikly | A | kuiklySug 独立仓库 |
| 定位按钮 | 原生 | A | rid=locate_button 稳定 |
| 路线入口 Tab | 原生 + Apollo | AB | Apollo 控制显示哪些 Tab |

### 搜索相关

| 页面/组件 | 渲染方式 | 风险 | 备注 |
|----------|---------|------|------|
| SUG 搜索建议 | Kuikly | A | kuiklySug 独立仓库，rid=search_edit 可能变 |
| 搜索结果列表 | Kuikly | A | 列表项 desc 动态生成 |
| POI 详情页 | 原生 + Hippy | AH | 头部原生，底部卡片 Hippy |
| 公交线路详情 | Hippy | DAH | 小页卡/全页卡均为 Hippy |
| 城市卡片 | Hippy | DH | 天气/距离实时计算 |
| 充电地图 | Hippy | DAH | 全 Hippy 渲染 |

### 路线规划页

| 页面/组件 | 渲染方式 | 风险 | 备注 |
|----------|---------|------|------|
| 路线规划整体 | Kuikly | A | kuiklyRoute 架构，支持整页热更新 |
| 驾车多方案 | Kuikly | A | content-desc 动态，方案标签可热更新 |
| 步行多方案 | Kuikly | A | 同上 |
| 货车多方案 | Kuikly | A | 同上 |
| Tab 切换栏 | 原生+Apollo | ABD | Tab 显示受 Apollo/画像控制 |
| 路线偏好 | Kuikly | A | 偏好选项 desc 动态生成 |
| 途径点 | Kuikly | AC | result list 无 XML |
| 工具箱 | Kuikly | AB | 面板弹出可能失败 |
| 沿途搜 | Kuikly | ADC | 沿途搜结果页完全 Kuikly，无 XML 元素 |

### 导航相关

| 页面/组件 | 渲染方式 | 风险 | 备注 |
|----------|---------|------|------|
| 导航诱导面板 | 原生 | A | 部分 rid 稳定 |
| 导航箭头(OpenGL) | OpenGL | AF | 无 XML，不能 OCR 定位 |
| ETA/距离面板 | 原生 | A | rid 稳定 |
| 退出按钮 | 原生 | AG | desc 可能变化 |
| 3D 车标 | OpenGL | AF | 无 XML，坐标变化 30-80px |
| 小结页 | Hippy | DFH | 完全 Hippy，无 XML 节点 |

### 探索/Tab 页

| 页面/组件 | 渲染方式 | 风险 | 备注 |
|----------|---------|------|------|
| 探索 Tab | Hippy | AH | Hippy 模块独立热更新 |
| AI 叮当 | Hippy + AI | BEH | 受 AB 实验控制 |
| 行程 Tab | Kuikly | A | kuikly 架构 |

### 打车/代驾

| 页面/组件 | 渲染方式 | 风险 | 备注 |
|----------|---------|------|------|
| 打车估值页 | Hippy | DBH | 底部栏 Hippy 折叠态 |
| 代驾底部栏 | Hippy | DBH | 同上，价格弹窗可能覆盖底部栏 |
| 车型选择 | Hippy | AH | 车型受 Apollo 控制 |

## Apollo 动态控制风险速查

以下功能入口受 Apollo 动态控制，测试用例需考虑"入口不存在时 skip"：

| 页面/功能 | Apollo Key | 影响 |
|----------|-----------|------|
| 驾车/新能源 Tab 切换 | `new_energy_tab` | 新能源替换驾车 |
| 步行/骑行 Tab | `walk_cycle_tab` | 步骑行合并或分开展示 |
| 首页路线入口 | `home_route_entrance` | 入口位置/可见性 |
| AI 问答入口 | `ai_qa_entry` | AB 实验控制 |
| 顺风车 Tab | `hitch_tab` | 地区性开关 |
| 货车 Tab | `truck_tab` | Apollo 控制 |
| 摩托车 Tab | `motor_tab` | Apollo 控制 |
| 充电地图入口 | `charge_map_entry` | 城市/版本控制 |
| 天气卡片 | `weather_card` | 展示策略 |
| 城市活动主题图 | `city_activity_theme` | 运营位，季节下线 |

## 已知源码问题速查

| 问题 | 影响页面 | 来源 |
|------|---------|------|
| PAGE_CHANGE 退出循环 bug | 驾车巡航 | CarCruiseNavExitReason.PAGE_CHANGE 保护条件遗漏 |
| 路线 Tab 非固定 | 路线规划页全部 | RouteTabNavBarView 动态决定默认 Tab |
| Kuikly desc 动态生成 | 多方案/SUG/沿途搜 | Kuikly 框架 contentDescription 由 kotlin 代码动态赋值 |
| 小结页距离门槛 ≥200m | 所有导航小结页 | 导航距离 < 200m 时不触发小结页 |
| Hippy 底部栏折叠态 | 打车/代驾 | 默认折叠，点击"全网比价"才展开 |
