# 提炼规则详解（v2）

## §3.1 用例类型识别（必做第一步）

| 类型 | 识别特征 | 提取重点 |
|---|---|---|
| **entry_test 入口型** | name 含"入口"/"进入"/"跳转"；steps 通常只有 1 条；expected_result 是"成功跳转/进入 XX 页面" | 主要贡献 feature_path；功能点可复用既有"XX 页面展示"功能点 |
| **feature_test 功能型** | steps 多条，每条验证不同分支；标题含"验证"/"展示"/"功能" | 主要贡献 feature_point 的 logic_*（正向/边界/异常） |
| **integration_test 跨端/串联型** | 标题或 steps 出现"车机端"+"手机端"、"同步"、"切换"等；多页面流转 | 主要贡献 cross 平台的 feature_point 和 trunk 路径 |
| **visual_test 视觉型** | expected_result 描述视觉细节（"3D 车标"、"灯光效果"、"皮肤切换"） | 提取为单独的 visual_check 验证点，标记标签 |

## §3.2 标题信息解构规则

老用例的 `name` 字段是浓缩的微型 PRD，必须先解构：

```
对每条用例的 name 字段，识别其中的：
  platform（端）   : 手机端 / carplay / 车机端 / cross
  page（页面）     : 首页 / 方案页 / 导航页 / 详情页 / ...
  mode（模式/场景）: 全屏 / 分屏 / 白天 / 黑夜 / 离线 / ...
  action（操作）   : 检索 / 规划 / 切换 / 进入 / 退出 / ...
  object（对象）   : 驾车路线 / 货车路线 / POI / 车标 / ...
  scenario（场景） : 首次 / 二次 / 异常 / ...
```

**当 mode 或 platform 出现多值时，必须拆成多个功能点变体，不要塞进一个。**

示例：

| 原 name | 解构结果 |
|---|---|
| `方案页-全屏/分屏：车机/手机端检索规划驾车路线` | page=方案页; mode=全屏+分屏; platform=carplay+mobile+cross; action=检索规划; object=驾车路线 |
| `首页巡航--手动进入--入口验证` | page=首页巡航; action=手动进入; scenario=入口验证; type=entry_test |

## §3.3 full_path 自动映射

`full_path` 是金矿，必须自动提取：

```
full_path: /被测应用合格性测试用例-202505/货车导航-王琳完成100%/货车路线规划/

自动解析为：
  归属树: 被测应用 → 货车导航 → 货车路线规划
  owner: 王琳            (从 "-王琳完成100%" 中提取)
  product_line: 被测应用（取根目录前缀）

负责人识别规则：
  正则匹配："-(.+?)(完成\d+%|$|/)"
  支持多人："-亚森&付建&婷斯" → owner: [亚森, 付建, 婷斯]
  忽略迭代标识：去掉 "-202505"、"(新)"、"完成 XX%" 等
```

## §3.4 预期结果多验证点拆分

```
对每条 step.expected_result：
  1. 按以下分隔符切分：句号、分号、换行、" 且 "、" 同时 "
  2. 逐句归类：
     - 状态/页面描述类           → logic_positive
     - 含数量/范围/边界数值      → logic_boundary
     - 含"不"/"无"/"消失"/"异常"  → logic_exception
     - 视觉细节（颜色/动画/3D）   → visual_check 标签
     - "下次进入"/"再次"          → logic_positive（加持久化备注）
  3. 同一条 logic 不重复
```

## §3.5 多端/跨端处理规则

功能点字段中强制加 `platform` 字段：

```yaml
platform 取值: mobile | carplay | android_auto | cross
```

跨端规则：
- 跨端联动是独立的功能点，不是 mobile + carplay 的简单组合
- cross 平台的功能点：env_deps 必须包含"已建立手车连接"
- 同一业务在不同端的功能点通过 `cross_platform_ref` 互相引用

## §3.6 env_deps 智能推断

不再让所有 env_deps 都标 `[需负责人补全]`，按上下文规则推断（**必须明确标 auto_inferred: true**）：

| 上下文特征 | 推断的 env_deps |
|---|---|
| 路径/标题含"导航"/"算路"/"规划" | 已定位 |
| 路径/标题含"账号"/"个人中心"/"收藏" | 已登录 |
| 路径含 "carplay" | 已连接 Carplay 车机 |
| 路径含"货车" | 已设置货车信息（除非显式标注"未设置"） |
| 路径含"离线"/"无网" | 离线模式 |
| 路径含"白天/黑夜" | 系统时间或主题模式 |
| pre_conditions 含 figma 链接 | 填入 design_refs，不算 env_deps |

推断结果格式：
```yaml
env_deps:
  - value: 已定位
    auto_inferred: true
    inferred_from: "标题含'导航'"
```

## §3.7 priority 自动映射主路径

```
is_primary 推荐规则（仍需负责人最终确认）：
  - priority = P0 → is_primary 推荐 true
  - name 含"主路径"/"主流程"/"核心" → is_primary 推荐 true
  - 同一功能点的多条路径中，挂载目录最浅的 → is_primary 推荐 true

priority 映射到 dau_weight：
  - P0 → high
  - P1 → medium
  - P2+ → low
```

## §3.8 不要发明信息

- 老用例里没写的边界值/异常分支：标记 `[需负责人补全]`
- 基于上下文推断的：标记 `auto_inferred: true` 并给出推断依据

## §3.9 功能点判定标准

只有同时满足以下条件，才能独立成功能点：
1. 可独立验证（能单独测出对/错）
2. 承载在具体页面
3. 有清晰的逻辑边界

反例：
- "进入登录页" → 路径动作，不是功能点
- "点击登录按钮" → 操作步骤，不是功能点
- "登录功能" → 粒度太粗，应拆为"密码登录/验证码登录/扫码登录"

## §3.10 一条老用例 → N 个功能点

老用例通常是"串行用例"，跨多个功能点，**不要 1:1 提取**。

例：老用例《方案页-全屏/分屏：车机/手机端检索规划驾车路线》
→ 拆成 3+ 个功能点：
  - 车机端检索（mobile/carplay 各一）
  - 路线规划方案展示（cross 平台）
  - 全屏/分屏切换（carplay）
  - 手车同步切换路线（cross）
