# 转换问题速查表（被测应用业务专属）

> 遇到现象 → 查根因 → 套解法。未覆盖的现象转 `pitfalls.md` 沉淀。
>
> 本文件由 skill **始终全量加载**。

## 元信息

- 版本：v2.0（搬迁自 `knowledge/被测应用/experience/quick-lookup.md`）
- 最后更新：2026-05-26

---

| 问题现象 | 根因 | 解法 |
|---------|------|------|
| 步骤编号和预期编号对不上 | 人工编写不规范 | 按语义关联匹配，一个 When 可对应一个或多个编号；无对应时自行按语义拆分 |
| 源用例含 `<div>` `<p>` 等 HTML 标签 | xlsx 导出携带富文本 | 提取纯文本后再转换 |
| 多个 Scenario 共享前置条件 | 人工合写 | 拆分后每个 Scenario 各自保留完整 Given |
| "不崩溃"类模糊断言 | 人工经验描述 | 转为 `验证页面是否显示正常` |
| 前置条件里有"定位在 xxx" | 环境依赖 | 直接写到 Given：`Given：手机定位为<城市>、已登录被测应用账号`（详见 conversion_rules.md §7） |
| 前置条件含"需模拟导航/离线地图/特殊车牌"等 | 执行调度元信息 | 写到 Given 句首加方括号标签：`Given：[需模拟导航] 手机定位为北京、已登录被测应用账号、已安装debug包并开启模拟导航`（详见 conversion_rules.md §7.5） |
| 用例标题带 `/` 或 `、` | 多场景合写 | 拆分为多个 Scenario，再按共用前置重组为 3-5 验证点组 |
| 端到端长 Scenario（7+ 个 When-Then） | 旧规则遗留 | **必须拆分**：目标 3~5 个验证点，偶发最多 6，禁止 7+；按主题切成多组小 Scenario，组间共用 Given + 分组标签相邻执行 |
| 某控件在画像中找不到 | 画像未覆盖或已更新 | 标记 `⚠️<控件名>`，回顾阶段建议 knowledge-gen 补充 |
| 步骤含 "进入 xxx 方案页" | 高阶描述 | 优先 schema 直跳；否则查 `templates/T01-路线规划.md` 展开 |
| 步骤含 "规划 A 到 B 路线" | 高阶描述 | 优先 schema 直跳（替换 from/to/fromcoord/tocoord 为北京 POI）；否则查 `templates/T01-路线规划.md` |
| 步骤含 "进入 xx 设置项 / 切换 xx 开关" | 高阶描述 | 查 `templates/T02-设置项开关.md` 展开 |
| 预期结果为"选中" | 状态变化 | 查交互图谱"操作后效果"列，具体化为"xxx 是否处于选中态（颜色高亮/卡片置顶）" |
| Given 里写了操作指令 | 误用 | 移到第一个 When-Then；Given 只承载状态描述 |
| Then 里写了点击/输入/选择/返回/分享/复制等操作 | 把源预期中的动作和结果混在一起 | 动作迁移到对应 When 的「大致操作」；Then 只保留可观察事实，如 `验证是否成功进入xxx`、`验证xxx是否显示` |
| 整页面知识缺失 | knowledge-gen 未覆盖该页 | **直接基于已有知识 + 源用例原文推导**控件名/断言（已废弃 `knowledge_gaps` 标记）；缺失页面仅在回顾摘要中提示，后续 knowledge-gen 模式 C 按需补齐 |
| 目标页面支持 schema 直跳 | metadata.json 有登记 | 定向验证类用例必须 schema 直跳，见 conversion_rules.md §3.3.1 |
| 单页 schema 被追加 from/to | 错误拼装 | 删除追加的参数，照搬 metadata.json 模板（conversion_rules.md §3.3.2） |
| schema 中 from 与 fromcoord 不匹配 | POI 替换不同步 | 名称-坐标同步替换（conversion_rules.md §3.3.3 标准坐标对照表） |
| POI 残留大连/武汉等非北京地名 | POI 北京化遗漏 | grep 校验 + 替换为北京等价 POI（conversion_rules.md §6） |
| 出现"蚯蚓线"/"页卡"等业务黑话 | 被测应用专有术语 | 查 `terminology.md` |
| 车型 schema type 用了 `bicycle`/`moto`/`motorcycle`/`car` 等 | 错误取值 | 查 conversion_rules.md §9 权威表 |
