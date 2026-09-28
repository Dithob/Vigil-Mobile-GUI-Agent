# 源码分析指南

> 用于 Step 2：如何从 代码仓库服务 源码中提取稳定性相关的关键信息。

## 1. 源码查询的目标

对 case.py 中涉及的每个页面/组件，从源码中确认：

1. **渲染框架**：Kuikly / Hippy / 原生 Android View / OpenGL
2. **控件属性稳定性**：resource-id / content-desc / text 是否硬编码还是动态生成
3. **Apollo 动态控制**：入口/功能是否受 Apollo 开关或 AB 实验影响
4. **异步加载机制**：页面/数据是否异步加载（可能导致竞态条件）
5. **已知问题/近期变更**：是否有相关的 bug fix、重构、迁移

## 2. 代码仓库服务 代码查询策略

### 2.1 确定目标仓库

根据页面类型确定对应的代码仓库：

| 页面/模块 | Android 仓库（代码仓库服务） | 关键类名/关键词 |
|----------|------------------------|---------------|
| 首页 | map-android/MapAppLauncher | MapActivity, HomePage |
| 搜索/SUG | map-android/MapAppPoi | SearchActivity, SugPage |
| POI 详情 | map-android/MapAppPoi | PoiDetailPage |
| 路线规划 | map-android/MapAppRoute | RoutePlanPage, kuiklyRoute |
| 驾车/步行/货车Tab | map-android/MapAppRoute | RouteTabNavBarView |
| 导航 | map-android/TencentNav | NavActivity, WalkNavPage |
| 巡航 | map-android/TencentNav | CarCruiseNav |
| 驾车多方案 | map-android/MapBusiness | DriveRoutePage |
| Kuikly 页面 | git.internal/tencent-map-kuikly/KuiklyBusiness | BasePager |
| Hippy 模块 | map-h5/... | cross-* 仓库 |

### 2.2 查询渲染方式

使用 代码仓库服务 MCP `search_project_code`：

```
# 查询某个类是否使用 Kuikly
search: "BasePager" OR "KuiklyView" 文件路径含目标类名

# 查询是否使用 Hippy  
search: "HippyView" OR "ReactRootView" OR "hippy"

# 查询是原生View还是OpenGL
search: "GLSurfaceView" OR "MapSurfaceView" OR "OpenGL"
```

**KNOWLEDGE: 使用 知识库 语义检索更高效**（适合代码语义理解）：

```
knowledgebase_search(
  knowledge_uuid="<HEX>",
  query="<页面名> 渲染方式 Kuikly还是原生",
  keyword="<页面名>;Kuikly;渲染"
)
```

### 2.3 查询控件属性

```
# 查询 resource-id 是否是硬编码
search_blob: res/layout/ 目录下的 XML，确认 android:id="@+id/xxx"

# 查询 content-desc 是否动态
search: "setContentDescription" 在目标文件中 → 是否由代码拼接

# 查询 Kuikly 页面的 desc
search: "contentDescription" 在 Kotlin 文件中 → 是否动态赋值
```

**关键信号：**
- `android:id="@+id/xxx"` → 原生 rid，稳定可用
- `setContentDescription(getString(R.string.xxx))` → 相对稳定
- `setContentDescription(String.format(...))` → **动态拼接，不稳定**
- `contentDescription = "$label $suffix"` → **Kotlin 动态拼接，极不稳定**

### 2.4 查询 Apollo 动态控制

```
# 搜索 Apollo 开关
search: "Apollo" OR "ApolloPlatform" 在目标文件中

# 常见模式
ApolloPlatform.mapTeam().query("key", "module", "config").getBoolean("enable", default)
Apollo.getBoolean("walk_tab_display", true)
```

**风险判断：**
- 包含 `Apollo.getBoolean()` → 功能可能被关闭
- 包含 `ABTestManager` → 不同用户看到不同版本
- 默认值为 `false` → 新功能渐进开放

### 2.5 查询异步加载

```
# 搜索异步模式
search: "AsyncTask" OR "postDelayed" OR "Handler" OR "launch" 
search: "ViewTreeObserver" OR "addOnGlobalLayoutListener"
search: "addOnPageChangedListener" OR "addOnLayoutChangeListener"
```

**风险判断：**
- 页面加载使用 `postDelayed` → 固定延迟，可能不够
- 使用 `addOnGlobalLayoutListener` → 应等 layout 完成
- 无任何异步保护 → 竞态条件可能性极高

## 3. 知识库 知识库查询策略

### 3.1 查已知问题

```
knowledgebase_search(
  knowledge_uuid="<HEX>",
  query="<页面名或功能> 已知问题 稳定性 bug 崩溃",
  keyword="<功能名>;bug;崩溃;不稳定"
)
```

### 3.2 查近期变更

```
knowledgebase_search(
  knowledge_uuid="<HEX>",
  query="<页面名> 最近修改 重构 迁移",
  keyword="<页面名>;重构;迁移;变更;commit"
)
```

**高危信号：**
- 页面最近从原生迁移到 Kuikly → desc 策略需重新验证
- 最近有 Hippy 版本升级 → 原 OCR 锚点可能失效
- Apollo 配置最近被修改 → 功能可见性可能变化

## 4. 风险信号速查表

| 源码特征 | 风险 | 定位策略影响 |
|---------|------|------------|
| `extends BasePager` | A-致命 | content-desc 动态生成 |
| `extends HippyView` | A-致命 | 无 XML 节点 |
| `GLSurfaceView` 无子 View | A-致命 | 不可定位，需模板匹配 |
| `Apollo.getBoolean(..., false)` | B-高风险 | 功能可能不在线 |
| `ABTestManager.getTest(...)` | B-高风险 | 不同用户表现不同 |
| `setContentDescription(String.format(...))` | D-高风险 | desc 随版本变化 |
| `postDelayed(runnable, 500)` | F-致命 | 固定延迟不可靠 |
| `findViewById(R.id.dynamic_...)` | C-高风险 | 动态 ID |
| 无 try/catch 包裹 `findElement` | G-高风险 | 找不到时直接崩溃 |
| `SharedPreferences` 持久化 | H-中风险 | 污染后续 case |
| 网络请求无超时设置 | E-高风险 | 弱网下等不到结果 |

## 5. 并行查询建议

代码仓库服务 和 知识库 查询可以**并行执行**，提高效率：

```
并行1: 代码仓库服务 search_project_code(project_id="xxx", search="页面类名")
并行2: 知识库 knowledgebase_search(query="已知问题", keyword="页面名;bug")
并行3: 代码仓库服务 get_blob_content(file_path="关键布局文件")
```

## 6. 源码证据引用格式

从源码提取的证据按以下格式记录到报告中：

```
文件: RouteTabNavBarView.java:234
代码: desc = String.format("%s 已选中", tabTitle);
结论: content-desc 由 tabTitle 动态拼接 → L1 desc 策略不可靠
建议: 改用 rid=tab_container 定位 + OCR 兜底
```
