# One-shot 完整示例（基于真实被测应用用例）

## 输入（用例管理平台 MCP 拉取）

```json
{
  "uid": "<ID>",
  "name": "方案页-全屏/分屏：车机/手机端检索规划驾车路线",
  "priority": "P0",
  "full_path": "/被测应用合格性测试用例-202505/驾车(新)-亚森&付建&婷斯/驾车导航-亚森&付建&婷斯/ios carplay（新）-亚森完成100%/驾车方案页/",
  "pre_conditions": "",
  "steps": [
    {"content": "车机端泛检索，结果列表页点击任意POI", "expected_result": "能够发起算路进入到路线多方案页"},
    {"content": "查看车机上规划的方案路线", "expected_result": "与手机端保持一致"},
    {"content": "点击切换路线方案", "expected_result": "手机端也跟随切换"},
    {"content": "方案页手机端移动底图时", "expected_result": "车机端全屏/分屏页面不同步移动底图"},
    {"content": "规划路线成功后，手机端/车机端点开始导航", "expected_result": "可同步进入导航中"}
  ],
  "automated_state": "未自动化"
}
```

## 预处理结果

```yaml
case_type: integration_test  # 跨端串联型
title_decomposition:
  page: 方案页
  mode: [全屏, 分屏]
  platform: [carplay, mobile, cross]
  action: 检索规划
  object: 驾车路线
ownership_tree: [被测应用, 驾车导航, ios carplay, 驾车方案页]
owner: [亚森, 付建, 婷斯]
priority_推荐: { is_primary: true, dau_weight: high }
```

## 拆出的功能点

```yaml
- id: fp_carplay_search_to_route
  name: Carplay 检索发起算路
  ownership_path: [被测应用, 驾车导航, ios carplay, 驾车方案页]
  owner: [亚森]
  platform: [carplay]
  priority: P0
  pages: [carplay_search_result, carplay_route_solution]
  logic_positive:
    - 车机端检索结果点击 POI → 发起算路 → 进入路线多方案页
  env_deps:
    - { value: 已连接 Carplay 车机, auto_inferred: true, inferred_from: "full_path 含 carplay" }
    - { value: 已定位, auto_inferred: true, inferred_from: "涉及算路" }
  auto_feasibility: pending
  dau_weight: high
  source_legacy_cases:
    - { case_id: <ID>, priority: P0 }

- id: fp_cross_route_sync
  name: 手车路线方案同步显示
  platform: [cross]
  priority: P0
  pages: [carplay_route_solution, mobile_route_solution]
  logic_positive:
    - 车机端规划的方案路线与手机端保持一致
  env_deps:
    - { value: 已建立手车连接, auto_inferred: true, inferred_from: "platform=cross" }
  cross_platform_ref: [fp_mobile_route_solution, fp_carplay_route_solution]
  dau_weight: high

- id: fp_cross_route_switch
  name: 手车路线方案切换同步
  platform: [cross]
  priority: P0
  logic_positive:
    - 一端切换路线方案 → 另一端跟随切换
  dau_weight: high

- id: fp_carplay_map_no_sync
  name: 方案页底图移动不跨端同步
  platform: [carplay, cross]
  priority: P0
  logic_exception:
    - 手机端移动底图时，车机端全屏/分屏页面不同步移动

- id: fp_cross_start_navigation
  name: 手车同步进入导航
  platform: [cross]
  priority: P0
  logic_positive:
    - 任一端点击"开始导航" → 双端同步进入导航中
  dau_weight: high
```

## 拆出的路径

```yaml
- id: path_001
  feature_id: fp_carplay_search_to_route
  from_page: carplay_home
  action_steps:
    - action: 泛检索
    - tap: 结果列表 POI
  is_primary: true
  is_primary_reason: "P0 优先级 + carplay 主入口"
  platform: carplay
  next_path_id: path_002

- id: path_002
  feature_id: fp_cross_route_sync
  from_page: carplay_route_solution
  action_steps:
    - observe: 车机方案展示
    - observe: 手机方案展示
  is_primary: true
  is_primary_reason: "P0 跨端核心链路"
  platform: cross
```

## 复核清单（节选）

```markdown
【auto_inferred 待确认】
- fp_carplay_search_to_route.env_deps: 推断"已定位"是否正确？
- fp_cross_route_sync.env_deps: 是否还需要"双端版本兼容"？

【拆分确认】
- 是否需要进一步拆出"全屏模式"和"分屏模式"两个变体功能点？
- "方案页底图移动不跨端同步"是 logic_exception 还是独立功能点？
  建议：独立功能点（这是设计意图，不是异常）
```
