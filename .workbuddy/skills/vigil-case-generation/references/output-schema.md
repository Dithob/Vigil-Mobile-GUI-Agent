# 被测应用 — 常用 mapapp 协议（Schema）

> 从 `knowledge/app_schema/mapapp协议.md` 提取的最常用 Schema，覆盖 C1 测试最核心的页面跳转场景。

## 核心页面直达

### 首页
```
mapapp://map/maphome
```

### 路线规划
```
# 驾车（带起终点）
mapapp://map/routeplan?type=drive&from=示例起点&fromcoord=0.000000,0.000000&to=示例终点&tocoord=0.000000,0.000000

# 公交
mapapp://map/routeplan?type=bus&from=示例起点&fromcoord=0.000000,0.000000&to=示例终点&tocoord=0.000000,0.000000

# 步行
mapapp://map/routeplan?type=walk&from=示例起点&fromcoord=0.000000,0.000000&to=示例终点&tocoord=0.000000,0.000000

# 骑行
mapapp://map/routeplan?type=cycle&from=示例起点&fromcoord=0.000000,0.000000&to=示例终点&tocoord=0.000000,0.000000

# 无起点（我的位置）
mapapp://map/routeplan?type=drive&from=我的位置&to=目的地&tocoord=0.000000,0.000000

# 带途经点
mapapp://map/routeplan?keepui=1&type=drive&from=起点&fromcoord=lat,lng&to=终点&tocoord=lat,lng&passes=name:途经点;coord:lat,lng;|
```

参数说明：
- `type`: drive(驾车) / bus(公交) / walk(步行) / cycle(骑行) / taxi(打车) / truck(货车) / chauffeur(代驾)
- `forceType=1`: 强制使用指定出行方式（忽略用户偏好）
- `from`/`to`: 起终点名称
- `fromcoord`/`tocoord`: 起终点坐标
- `passes`: 途经点集合，格式 `name:xxx;coord:lat,lng;`

### 直跳导航
```
mapapp://map/navigation?type=drive&from=起点&fromcoord=lat,lng&to=终点&tocoord=lat,lng
```

### POI 搜索
```
# 关键词搜索
mapapp://map/search?keyword=美食&region=北京

# 展示搜索建议和历史
mapapp://map/search?showSug=1
```

### POI 详情
```
mapapp://map/detail?name=示例起点&addr=示例起点&coord=0.000000,0.000000&showDetail=1
```

参数说明：
- `name`: POI名称（必填）
- `uid`: POI唯一标识
- `coord`: 经纬度（必填）
- `showDetail=1`: 直接展示全屏详情
- `poitype=0`: 普通POI

### 个人中心
```
mapapp://map/personal
```

### 设置
```
mapapp://map/setting
```

## 车辆相关

### 车辆信息编辑
```
mapapp://map/carinfo?etcshow=1&etcopen=1&needreport=1
```

### 限行管理
```
mapapp://map/limitruledetail?cityname=北京
```

## Hippy 页面通用协议

所有 Hippy 页面可通过以下通用协议打开：
```
mapapp://map/mippy?moduleName={bundleName}&appName={pageName}&keepui=1&pageState=1
```

常用 Hippy 页面速查：

| 功能 | moduleName | appName |
|------|-----------|---------|
| 打车 | taxi | Index |
| 实时公交 | realtimebus | HomePage |
| 个人中心 | personalCenter | Index |
| 主题广场 | themeCenter | Index |
| 语音广场 | navigationVoice | Index |
| 我的钱包 | myWallet | WalletIndex |
| 积分商城(≥9.11) | personalPoints | Index |
| 意见反馈 | feedback | Index |
| 我的收藏 | fav | Index |
| 我的轨迹 | track | Index |
| 探索tab AI对话 | busTab | AiChat |
| 指南首页 | travelGuide | Index |
| 计划列表 | travelPlan | Index |
| 消息中心 | messageCenter | Index |
| 绑定手机号 | userPhoneBind | Index |
| 绿色出行二级页 | busTab | SubPage |

## 地图视野调整

```
mapapp://map/maphome?showPoiCard=0&animate=1&centerLat=31.244&centerLng=121.501&mapScale=17&skew=70&angle=22&tabIndex=4
```

参数：`mapScale`(比例尺)、`skew`(倾斜角)、`angle`(旋转角)、`centerLat/centerLng`(中心点)

## 全局通用参数

| 参数 | 描述 |
|------|------|
| referer | 跳转来源，inner=端内 |
| keepui=1 | 在当前页面栈push（不销毁当前页面） |
| pageState=1 | 部分Hippy页面需要此参数 |
| statusBar=light/dark | 状态栏颜色 |
| animationType=left/right | 页面动画方向 |

## 常用测试坐标

| 地点 | 经度 | 纬度 |
|------|------|------|
| 示例起点 | 0.000000 | 0.000000 |
| 示例终点(北京) | 0.000000 | 0.000000 |
| 天安门广场 | 0.000000 | 0.000000 |
