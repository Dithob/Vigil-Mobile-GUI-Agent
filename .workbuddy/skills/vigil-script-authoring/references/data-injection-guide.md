# data-injection-guide.md

> 数据注入指南：当用例描述中的地点/POI/距离说明不清晰时，自动替换为确切坐标。**在 Phase 0 拆需求阶段首次应用**。

## 设计目的

UI 自动化用例中经常出现"从家导航到公司""搜索 5km 内的餐厅""当前位置""我的位置"等模糊描述。这些描述在自动化执行时不可用，必须在生成 `case.py` 前替换为精确坐标。

本指南提供**北京市**的常用 POI 坐标体系，覆盖从近距离到远距离的多档距离场景。

---

## 数据注入优先级

用例描述中出现地点时，按以下顺序确定坐标：

| 优先级 | 条件 | 注入策略 |
|--------|------|---------|
| 1 | 用例**已明确给出**具体坐标 (`lat,lng` 或 `citycode`) | 直接使用原用例坐标，不做替换 |
| 2 | 用例给出了**具体 POI 名称**（如"示例终点""悦茂购物中心""海坨山谷度假区"） | **优先使用 Tencent-Map-MCP 动态查询**（见下方「动态地点查询」章节）；若 MCP 不可用，则从下方 POI 坐标表中查找 |
| 3 | 用例只给出**距离/方位描述**（如"5km 左右""较近的"） | 根据距离档位选择对应 POI |
| 4 | 用例**完全没有**位置信息 | 使用默认值 |

> **⚠️ MCP 动态查询优先**：当用例中出现不在固定 POI 表中的地点名称时（如非北京地区、新开景点、外地城市等），**必须**优先使用 Tencent-Map-MCP 工具查询经纬度和 POI ID，而非凭记忆猜测或使用默认值。详见下方「动态地点查询（Tencent-Map-MCP）」章节。

---

## 动态地点查询（Tencent-Map-MCP）

> **核心场景**：用例只给了地点名称（如"海坨山谷度假区""杭州西湖""上海迪士尼"），但 schema URL 构造或 env lock 需要 `coord`(lat,lng)、`poiid`、`name`、`addr` 等精确数据时，通过 Tencent-Map-MCP 工具反查。

### 工具速查表

| 需求 | MCP 工具 | 输入 | 返回关键字段 | 典型场景 |
|------|---------|------|-------------|---------|
| **地点名 → 经纬度 + POI ID** | `placeSuggestion` | `keyword`(地点名), 可选 `region`(城市) | 名称、地址、**POI ID**、**经纬度**、省市区、分类 | 构造 schema URL 需要 `coord`+`uid`+`name`+`addr` |
| **完整地址 → 经纬度** | `geocoder` | `address`(含省市区完整地址) | 经纬度、省市区、adcode | 已知完整地址，只需坐标 |
| **经纬度 → 地址语义** | `reverseGeocoder` | `location`(lat,lng) | 语义化地址、省市区、商圈、地标 | 已有坐标，需反查地址描述 |
| **POI ID → 详情** | `placeDetail` | `id`(POI ID) | 名称、地址、经纬度、分类 | 已知 POI ID，需补全信息 |
| **周边搜索** | `placeSearchNearby` | `location`(lat,lng), `keyword` | 周边POI列表 | 验证某位置附近是否有目标POI |
| **路线规划** | `directionDriving/Walking/Bicycling/Transit` | `from`(lat,lng), `to`(lat,lng) | 路线距离、预估用时、路线ID | 验证导航路线距离/时间断言 |

### Phase 1 数据注入流程（MCP 增强版）

```
用例描述中出现地点名称
    │
    ├── 已明确给出坐标？ ──是──→ 直接使用
    │
    ├── 在固定 POI 表中？ ──是──→ 查表注入（北京常用 POI）
    │
    ├── 不在固定表中？ ──是──→ ⭐ 调用 MCP placeSuggestion 查询
    │                              │
    │                              ├── keyword = 地点名称
    │                              ├── region  = 城市（如知道则传入，提高精度）
    │                              │
    │                              └── 取第 1 条结果：
    │                                    name  → schema URL 的 name 参数
    │                                    POI ID → schema URL 的 uid/fromuid/touid 参数
    │                                    lat,lng → schema URL 的 coord/fromcoord/tocoord 参数
    │                                    address → schema URL 的 addr 参数
    │                                    adcode  → env lock 的 citycode
    │
    └── 只给距离描述？ ──是──→ 按距离档位选择固定 POI
```

### schema 跳转与 MCP 查询的映射

> **⭐ 重要**：所有 schema 深链接跳转**必须**使用 `outputs/vigil_toolbox/schema_jump.py` 的封装方法（见 SKILL.md §4.8.1.1），**禁止手动拼接 `mapapp://` URL**。封装已自动处理 URL 编码、`referer=inner`、`wait_until_stable` 等细节。

mapapp 协议中大量需要 `coord`、`uid`、`name`、`addr` 参数，这些均可通过 MCP 查询自动填充，然后传给 `schema_jump` 方法：

| 跳转场景 | schema_jump 方法 | 需要的参数 | MCP 查询方式 |
|---------|-----------------|-----------|-------------|
| 路线规划 | `schema_jump.routeplan(ctx, type=..., from_name=..., to_name=..., from_coord=..., to_coord=...)` | `from_coord`, `to_coord`, `from_name`, `to_name` | 对起终点分别调 `placeSuggestion`，取 `location` 和 `name` |
| POI 详情 | `schema_jump.detail(ctx, name=..., coord=..., uid=...)` | `name`, `coord`, `uid` | 调 `placeSuggestion`，取 `name`/`location`/`POI ID` |
| 搜索 | `schema_jump.search(ctx, keyword=..., coord=...)` | `keyword`, `coord` | 调 `placeSuggestion` 取 `location` 作为 `coord` |
| 模拟导航 | `schema_jump.navigation_simulate(ctx, type=..., to_name=..., to_coord=...)` | `to_coord`, `to_name` | 调 `placeSuggestion`（导航场景优先 `navigation_simulate`，VIGIL-LINT-019） |
| env lock `current_location` | `ctx.env.lock(...)` | `lat`, `lng`, `citycode` | 调 `geocoder` 或 `placeSuggestion` 取 `location`+`adcode` |

### 实操示例

#### 示例 1：用例提到"海坨山谷度假区"，需要构造 POI 详情页跳转

```text
# Step 1: 调用 MCP 查询
placeSuggestion(keyword="海坨山谷度假区")

# Step 2: 取第 1 条结果
→ name: "海坨山谷国际旅游度假区"
→ POI ID: <ID>
→ lat: 0.000000, lng: 0.000000
→ address: 河北省张家口市赤城县闫家坪村101

# Step 3: 使用 schema_jump 跳转（禁止手动拼接 URL）
from outputs.vigil_toolbox import schema_jump
schema_jump.detail(ctx, name="海坨山谷国际旅游度假区", coord="0.000000,0.000000", uid="<ID>")
```

#### 示例 2：用例提到"从北京西站到上海虹桥站"驾车导航

```text
# Step 1: 分别查询起终点
placeSuggestion(keyword="北京西站", region="北京")
→ name: "北京西站", POI ID: xxx, lat: 0.000000, lng: 0.000000

placeSuggestion(keyword="上海虹桥站", region="上海")
→ name: "上海虹桥站", POI ID: yyy, lat: 0.000000, lng: 0.000000

# Step 2: 使用 schema_jump 跳转（禁止手动拼接 URL）
from outputs.vigil_toolbox import schema_jump
schema_jump.routeplan(
    ctx,
    type="drive",
    from_name="北京西站",
    to_name="上海虹桥站",
    from_coord="0.000000,0.000000",
    to_coord="0.000000,0.000000",
)
```

#### 示例 3：用例需要验证某地点周边餐厅搜索

```text
# Step 1: 查询中心点坐标
placeSuggestion(keyword="颐和园北宫门")
→ lat: 0.000000, lng: 0.000000

# Step 2: 使用 schema_jump 跳转（禁止手动拼接 URL）
from outputs.vigil_toolbox import schema_jump
schema_jump.search(ctx, keyword="餐厅", coord="0.000000,0.000000")
```

### MCP 查询结果注入 CASE_META

查询完成后，将结果注入到 `CASE_META.env` 或常量定义中：

```python
# case.py 顶部常量（MCP 查询结果注入）
# ── MCP 查询: placeSuggestion(keyword="海坨山谷度假区") ──
# name=海坨山谷国际旅游度假区, poiid=<ID>, lat=0.000000, lng=0.000000
HAITUO_POI = {
    "name": "海坨山谷国际旅游度假区",
    "poiid": "<ID>",
    "lat": 0.000000,
    "lng": 0.000000,
    "addr": "河北省张家口市赤城县闫家坪村101",
}

# 跳转时使用 schema_jump 封装（禁止手动拼接 URL）：
# from outputs.vigil_toolbox import schema_jump
# schema_jump.detail(ctx, name=HAITUO_POI['name'],
#                    coord=f"{HAITUO_POI['lat']},{HAITUO_POI['lng']}",
#                    uid=HAITUO_POI['poiid'])
```

### 使用规范

1. **优先级**：MCP 查询 > 固定 POI 表 > 默认值。当地点不在固定表中时，**必须**调 MCP 查询
2. **取第 1 条结果**：`placeSuggestion` 返回多条时，取第 1 条（最匹配项）；如需精确可传 `region` 限定城市
3. **注释标注**：在 case.py 中使用 MCP 查询结果时，**必须**在常量定义处加注释标注查询来源（如 `# ── MCP 查询: placeSuggestion(keyword="xxx") ──`），便于后续追溯
4. **坐标格式**：MCP 返回的经纬度为 GCJ-02 坐标系，与 mapapp 协议默认的 `coord_type=2`(GCJ-02) 一致，无需转换
5. **查询失败处理**：若 MCP 查询无结果，尝试缩短关键词重试（如"海坨山谷度假区"→"海坨山谷"）；仍无结果则降级到固定表或默认值，并在 case.py 中标注 `# ⚠️ MCP 查询无结果，使用默认值`

### 当前位置（我的位置 / current_location）

> `0.000000,0.000000|110105`

示例起点南门，作为所有用例的默认"当前位置"。

### 家（home / 家的位置）

> `0.000000,0.000000` — 示例终点

### 公司（company / 公司的位置）

> `0.000000,0.000000` — 示例起点南门

### 默认起点（用例未指定起点时）

> `0.000000,0.000000` — 示例起点南门

### 默认导航终点（步行/骑行/驾车需要实际导航时）

> `0.000000,0.000000` — 示例终点（靠近起点，方便快速导航结束）

### 特殊 x km 距离场景

当用例要求"x km 左右"且未指定具体 POI 时，可参考下方 POI 距离表选择合适的点。若无法确定距离档位，优先使用：

> `0.000000,0.000000` — 西小口地铁站

---

## 北京市 POI 坐标体系

### 起点基准

| 名称 | 坐标 | CityCode |
|------|------|----------|
| 示例起点南门 | `0.000000,0.000000` | `110105` |

### 较近 POI（< 2 km）

| 名称 | 坐标 | 备注 |
|------|------|------|
| 示例终点-东门 | `0.000000,0.000000` | 默认导航终点 |
| 国奥村东区-南门 | `0.000000,0.000000` | |
| 示例终点 | `0.000000,0.000000` | 默认"家"位置 |

### 5 km 左右 POI

| 名称 | 坐标 | 备注 |
|------|------|------|
| 悦茂购物中心 | `0.000000,0.000000` | **5km 左右首选** |
| 永泰西里社区12号楼 | `0.000000,0.000000` | |
| 示例终点北京综合教学楼 | `0.000000,0.000000` | |

### 10 km 左右 POI

| 名称 | 坐标 | 备注 |
|------|------|------|
| 回龙观东大街地铁站-C东南口 | `0.000000,0.000000` | **10km 左右首选** |

### 20 km 左右 POI

| 名称 | 坐标 | 备注 |
|------|------|------|
| 颐和园-北宫门 | `0.000000,0.000000` | **20km 左右首选** |

### 50+ km 走高速

| 名称 | 坐标 | 备注 |
|------|------|------|
| 雁栖湖西山步道-3号口 | `0.000000,0.000000` | **50+km 走高速首选** |

### 特殊场景用 POI

| 名称 | 坐标 | 用途 |
|------|------|------|
| 西小口地铁站 | `0.000000,0.000000` | x km 距离兜底 |

---

## 数据注入决策表

### 导航类用例（驾车/步行/骑行/公交路线规划）

| 用例描述 | 注入后起点 | 注入后终点 |
|----------|-----------|-----------|
| "从我的位置导航到商场" | 示例起点南门 `0.000000,0.000000` | 按 POI 名查找；无名称则示例终点 `0.000000,0.000000` |
| "从家到公司的步行导航" | 示例终点 `0.000000,0.000000` | 示例起点南门 `0.000000,0.000000` |
| "规划 x km 左右的路线" | 示例起点南门 | 按距离档位选择对应 POI |
| 起终点都未指定 | 示例起点南门 | 示例终点 `0.000000,0.000000` |

### 搜索类用例（POI 搜索、周边搜、沿途搜）

| 用例描述 | 注入后当前位置 | 注入后搜索词 |
|----------|---------------|-------------|
| "搜索附近的餐厅" | 示例起点南门 | 原样保留 |
| "搜索 xx km 外的加油站" | 示例起点南门 | 原样保留（可用对应距离 POI 做终点参考） |

### 其他场景

| 场景 | 注入策略 |
|------|---------|
| 实时公交（无明确起终点） | 不需要坐标，使用 schema 跳转 |
| 地图画布操作 | 不需要坐标，操作地图控件即可 |
| 榜单/POI 详情页 | 如无位置要求则不影响；有则按上述规则 |

---

## 在 Phase 0 中的应用

在 Phase 0 "拆需求"步骤中，按以下流程完成数据注入：

```
用例描述
    │
    ├── 有明确坐标？ ──是──→ 直接使用，不注入
    │
    ├── 有具体 POI 名？ ──是──→ 在固定 POI 表中？ ──是──→ 查表注入坐标
    │                                              │
    │                                              └──否──→ ⭐ 调 MCP placeSuggestion 查询 → 注入坐标+POI ID
    │
    ├── 有距离描述（x km）？ ──是──→ 按距离档位选择 POI 注入
    │
    └── 完全无位置？ ──是──→ 注入默认值（起点/家/公司按需选择）
```

注入完成后，将**确定后的坐标注入到 `CASE_META.env` 或 schema URL 构建逻辑中**。

---

## ⚠️ 强制规范: 起终点坐标必须通过 API 查询并填入 YAML

### 规则

> **所有路线 YAML 中的 `coord` 字段必须通过被测应用 WebService API 查询后填入真实坐标值。**
> 禁止凭记忆/猜测/从其他来源复制坐标。流程：**先调 API → 拿到结果 → 填入 YAML → 采集器 run() 时二次校验**。

### 设计理由

1. **数据准确性**: 硬编码或凭记忆填写的坐标可能因地图数据更新而漂移，API 查询始终返回最新位置
2. **可追溯性**: YAML 中记录 `coord_source` + `updated_at`，evidence 中记录 API 返回完整信息（title/address/adcode），便于问题复现
3. **统一入口**: 所有起终点坐标来源一致（被测应用 WebService API），避免多源不一致

### 实现模式

#### 1) 路线 YAML 格式 (`routes/*.yaml`)

```yaml
# ✅ 正确: coord 填入 API 查询到的真实值, 附带查询时间戳和来源标注
coord_source: "被测应用WebService API (ws/place/v1/suggestion)"
updated_at: "2026-07-13"           # API 查询日期, 定期刷新

origin:
  name: "示例起点"
  keyword: "示例起点"          # API 搜索关键词 (用于采集器二次校验)
  city: "北京"                      # 限定城市
  addr: "朝阳区天辰东路1号院"      # ✅ 以 API 返回的 address 为准
  coord: "0.000000,0.000000"    # GCJ02, 从 API 返回值填写!

# ❌ 错误: coord 留空 (缺失基准值)
# ❌ 错误: 凭记忆硬编码 (未经验证)
# ❌ 错误: address 与 API 返回不一致
```

#### 2) 坐标查询操作步骤

```bash
# 在项目根目录执行 Python 调用 helper 方法:
PYTHONPATH=. .venv/bin/python -c "
from outputs.test_cases.driving_nav._common.helpers import search_location_by_keyword
import json

# 查询起点
results = search_location_by_keyword('示例起点', city='北京', limit=3)
for r in results:
    print(f\"{r['title']} | {r['address']} | {r['location']['lat']},{r['location']['lng']}\")
"
```

将输出中的 **第一条结果**（最匹配项）的 `address` 和 `location` 填入 YAML。

#### 3) 采集器 case.py 的 run() 入口（二次校验）

> ⚠️ 采集器同样遵循 VIGIL-LINT-021 结构：`run()` 为 try/finally 编排
> （`case_setup` → 步骤 → `finally case_teardown`），以下仅展示 try 块内的关键逻辑：

```python
def run(ctx):
    try:
        case_setup(ctx)
        # ===== Step 0: 强制通过 API 查询起终点坐标 =====
        origin_info = helpers.get_first_location("示例起点", city="北京")
        dest_info = helpers.get_first_location("北辰洲际酒店", city="北京")

        ctx.expect(origin_info is not None and origin_info.get("location"),
                   f"起点API查询成功: {origin_info}", label="起点坐标查询")
        ctx.expect(dest_info is not None and dest_info.get("location"),
                   f"终点API查询成功: {dest_info}", label="终点坐标查询")

        # 注入坐标到 route 对象
        route.origin_coord = f"{origin_info['location']['lat']},{origin_info['location']['lng']}"
        route.dest_coord = f"{dest_info['location']['lat']},{dest_info['location']['lng']}"

        # 记录到 evidence 便于追溯
        ctx.evidence.case_meta["collection_result"]["origin_api_source"] = {
            "title": origin_info.get("title"), "address": origin_info.get("address"),
            "coord": route.origin_coord, "adcode": origin_info.get("adcode"),
        }
        # ... 采集步骤 ...
    finally:
        case_teardown(ctx)
```

#### 3) 可用的 Helper 方法

| 方法 | 用途 | 返回值 |
|------|------|--------|
| `helpers.search_location_by_keyword(keyword, city, limit)` | 关键词搜索地点 | `List[Dict]` (含 location/title/address/adcode) |
| `helpers.get_first_location(keyword, city)` | 获取第一个匹配结果 | 单条 `Dict` 或 None |
| `helpers.resolve_route_endpoints(origin_kw, dest_kw, ...)` | 同时解析起终点 | `(origin_dict, dest_dict)` 元组 |

### 兼容说明

- **已存在的旧路线 YAML** (route_001~003 等): coord 字段保留但标记为 `deprecated`, 后续迭代迁移为 keyword 模式
- **新增路线**: 必须遵循上述规范, coord 留空 + keyword+city 声明

---

## ⚠️ 行中场景规范: 采集器与分析用例职责分离

> **⚠️ 本规范仅适用于 `driving_nav` (驾车行中/Navigation态) 模块的用例.**
> 其他模块(如 driving/路线规划/入口检查等)仍采用传统单 case 自包含模式, 不受此规范约束.

### 核心原则

> **仅限 driving_nav 模块: 采集器 (collector) 执行所有设备操作; 分析用例 (case) 只做离线验证, 绝不操作设备.**

| 维度 | 采集器 (Phase 1) | 分析用例 (Phase 2) |
|------|------------------|--------------------|
| **执行动作** | ✅ 进入导航 / 点击 / 滑动 / 截图 / 录音等所有操作 | ❌ **禁止**任何 `d.xxx()` / `ctx.tap()` 等设备操作 |
| **数据产出** | 截图(PNG) + 语音日志(manifest.json), 关键截图带 tag 标记 | 仅读取 + OCR断言, 输出验证结果 |
| **设备依赖** | 需要连接真机/模拟器 | 可离线运行 (仅需截图文件) |
| **典型操作** | schema跳转 → 导航 → 高频截图 → **检测到目标UI→点击交互** → 继续截图 → 保存manifest | 加载截图 → 按 tag/OCR 筛选 → 文本/特征断言 |
| **失败影响** | 操作失败 = 无数据 = 分析用例 SKIP | 断言 FAIL = 功能缺陷 |

### 设计理由

1. **数据复用**: 一份采集数据可被多个分析用例共享, 避免重复导航
2. **可追溯性**: 所有操作都在采集器中记录, evidence 完整
3. **稳定性隔离**: 设备操作的不稳定性集中在采集器, 分析用例纯计算不超时
4. **并行效率**: 多个分析用例可同时跑, 不抢设备资源

### 采集器的交互式采集模式

当需要验证 UI 交互行为(如: 点击卡片展开/长按弹出菜单/滑动切换)时,
**采集器负责执行完整交互流程**, 并在每个关键节点打 tag 截图:

```python
# collectors/collect_route_004_dest_parking/case.py (示例)

def run(ctx):
    # ... API查询坐标, 进入导航 ...
    session = ScreenshotSession(...)

    # 高频截图循环
    while session.elapsed < max_seconds:
        entry = session.capture_and_save(ctx)

        # OCR实时检测停车卡片
        if PARKING_CARD_RE.search(entry["ocr_text"]):
            # ① 标记: 卡片出现态
            entry["tag"] = "parking_card_appeared"

            # ② 执行交互: 点击卡片
            _adb_tap(ctx, TAP_X, TAP_Y)
            time.sleep(1.0)
            # ③ 标记: 点击后状态
            after_tap = _capture_tagged(session, ctx, "after_tap")

            # ④ 等待展开
            time.sleep(2.0)
            # ⑤ 标记: 展开态
            expanded = _capture_tagged(session, ctx, "expanded")

            # ⑥ 等待自动退出
            time.sleep(8.0)
            # ⑦ 标记: 退出后
            exited = _capture_tagged(session, ctx, "auto_exited")
```

**关键截图 tag 命名约定**:

| tag 含义 | 命名格式 | 示例 | 说明 |
|---------|---------|------|------|
| 目标UI首次出现 | `<feature>_appeared` | `parking_card_appeared` | 触发交互的起始点 |
| 点击/操作后 | `after_<action>` | `after_tap` / `after_longpress` | 操作立即响应 |
| 动画完成态 | `<state>` | `expanded` / `collapsed` / `scrolled` | 交互最终状态 |
| 自动退出/消失 | `auto_<event>` | `auto_exited` / `auto_dismissed` | 超时自动行为结束 |

### 分析用例编写规范

分析用例**只做以下事情**, 不做其他:

```python
# case_dest_parking_card_show/case.py (示例 - 纯离线验证)

CASE_META = {
    "phase": "analysis",                    # ⬅ 必填: 标识为分析阶段
    "depends_on_collection": "route_xxx",   # ⬅ 必填: 数据来源
    "collector_case": "collectors/collect_xxx",
}

def run(ctx):
    try:
        case_setup(ctx)                     # ✅ 锁环境（VIGIL-LINT-021 结构必需）
        _step0_ensure_data_fresh(ctx)       # ✅ 时效检查(可能触发采集)
        screenshots = _step1_load_screenshots(ctx)  # ✅ 加载截图
        shot = _step2_find_by_tag(ctx, screenshots, "parking_card_appeared")  # ✅ 筛选
        _step3_verify_ocr(ctx, shot)        # ✅ 纯OCR断言
        # ❌ 绝不调用 d.tap() / d.click() / adb shell input 等
    finally:
        case_teardown(ctx)                  # 结构必需（无清理需求时为 pass）
```

**分析用例禁止清单**:

| 禁止操作 | 原因 | 正确做法 |
|---------|------|---------|
| `d.click()` / `d.tap()` | 设备操作属于采集器职责 | 读采集器产出的 tag=after_tap 截图 |
| `ctx.launch_app()` / schema跳转 | 进入页面是采集器职责 | depends_on_collection 声明数据源 |
| `d.swipe()` / `d.scroll()` | 手势操作由采集器完成 | 验证 tag=expanded 截图中包含预期内容 |
| `time.sleep()` > 1s | 等待动画是采集器职责 | 分析用例直接读已等待完成的截图 |
| 直接操作 ADB 命令 | 同上 | — |

### 采集器-分析用例协作时序

```
时间线 ──────────────────────────────────────────────────────►

采集器 (Phase 1):  │ nav start │ screenshot loop │🎯detect!│tap│wait│expand│ wait8s│exit│ save │
                    │            │ 10s 10s 10s      │  [tag]  │   │ 2s │[tag] │       │[tag] │ manif│

                    产物输出: screenshots/route_004/{N张png含tag + manifest.json}
                           ────┬──────────────────────────────────────┤
                               │ 共享给多个分析用例                       │
                    ┌──────────┼──────────┬───────────┐                 ▼
                    ▼          ▼          ▼           ▼     分析用例 (Phase 2, 并行):
               case_show   case_tap   case_exit    ...     │ load │find tag│OCR assert │result│
                         parking_card_appeared  after_tap+expanded  auto_exited
```

---

## 坐标格式规范

在 `case.py` 中引用坐标时，统一使用以下格式：

### schema URL 中的坐标

```python
# 格式: lat,lng  或  lat,lng|citycode
FROM_COORD = "0.000000,0.000000|110105"
TO_COORD = "0.000000,0.000000"
```

### env lock 中的坐标

```python
CASE_META = {
    "env": {
        "city": "北京",
        "current_location": {"lat": 0.000000, "lng": 0.000000, "citycode": "110105"},
        "home_poi": {"lat": 0.000000, "lng": 0.000000, "name": "示例终点"},
        "company_poi": {"lat": 0.000000, "lng": 0.000000, "name": "示例起点"},
        # ...
    }
}
```
