# Phase 1 准备阶段指南

Phase 1 只做**准备**，不写步骤代码（铁律②）。产物是脚本骨架 + `ui-index-predict.json`。

---

## 一、六步流程

```
1. 拆需求          → 识别 module / feature / pages，锁定 original_scenario
2. 数据注入        → 模糊描述 → 精确坐标/ID（见 data-injection-guide.md）
3. 定位符静态推理   → 产出 ui-index-predict.json（见 locator-inference.md）
4. 检索历史操作片段 → 查是否已有可复用的 @operation 片段
5. 生成骨架        → generate_case.py 生成 case.py 骨架
6. 起会话 + 启动 App → 建立设备会话，冷启动被测应用
```

---

## 二、拆需求与 original_scenario 锁定

识别 `module / feature / pages`，识别页面跳转链与断言点。

### 锁定机制（贯穿全程，不可修改）

把用户原始需求提取为结构化的 `original_scenario`，**写入 `CASE_META` 并全程不得修改**：

```python
CASE_META = {
    ...
    "original_scenario": {
        "given": ["手机定位为北京", "已登录账号"],
        "when":  ["使用深链跳转至驾车多方案页", "点击收藏按钮"],
        "then":  ["验证提示『收藏成功』"],
    },
}
```

### 为什么要锁

模型在遇到定位困难时，天然倾向于两条捷径：

1. **绕过**操作步骤（换一条更容易走通的路径）
2. **弱化**断言（「验证页面跳转」代替「验证提示文案」）

这两种偏离都会让用例「跑通」但**失去验证价值**。锁定后，Phase 2 末尾的 `case_audit` 会逐点比对实现与 `original_scenario`，发现偏离立即 block。

> ⚠️ 这是本体系最重要的一条设计。断言覆盖率、稳定性分数都可以补，但**用例意图被悄悄改掉**是不可逆的损失。

---

## 三、数据注入

模糊的地点/对象描述 → 精确的坐标或 ID。

| 来源 | 处理 |
| --- | --- |
| 固定数据表中的条目 | 直接查表 |
| 不在表中的新对象 | **必须**调用地图/业务查询 MCP 实时查询，**禁止凭记忆猜** |
| 用户直接给了坐标 | 校验格式与坐标系，不要假设顺序 |

### 坐标格式是高频坑

不同来源的经纬度顺序不同：

```
某些 schema 要 lat,lng
某些清单表格是 lng,lat
```

**注入前必须校验**：用已知地点反查验证顺序，不要靠肉眼判断。

---

## 四、定位符静态推理

产出 `ui-index-predict.json`，供脚本骨架的定位策略摘要直接消费。

核心约束见 `locator-inference.md`：

- 每个节点至少给一项定位依据（resourceId / accessibility / xpath / source_ref）
- 找不到对应控件时标 `note: [需运行时校准]` + `confidence: low`，**不要瞎填 resourceId**
- `confidence: low` 的条目在 Phase 2 通过实际感知回填

---

## 五、检索历史操作片段

在写任何新 helper 之前，先查已有资产：

```
1. 语义检索     search_common_methods(keywords=..., domain=...)  → 查公共方法
2. 精确匹配     全库搜索核心词                                      → 查是否有现成实现
```

两步都无命中才写新 helper。详见 `vigil-knowledge-curation`。

---

## 六、生成骨架并列设备会话

```bash
# 生成骨架
python .workbuddy/skills/vigil-script-authoring/scripts/generate_case.py \
  --id <case_id> --module <module> --feature <feature> --pages <pages>

# 建立设备会话（MCP）
# vigil-device-bridge: connect(serial=...)

# 冷启动被测应用
# vigil-device-bridge: launch_app(package=..., activity=...)
```

**连不上设备就停止**（铁律①）。没有设备会话时写出的脚本，等于盲写。

---

## 七、Phase 1 出口检查

```
□ original_scenario 已锁定并写入 CASE_META？
□ 数据注入的坐标/ID 来自真实查询而非猜测？
□ ui-index-predict.json 已产出，缺失项已标 low confidence？
□ 历史操作片段已检索（两步都做过）？
□ 脚本骨架已生成，且【不含任何步骤代码】？
□ 设备会话已建立，被测应用已启动？
```

全部通过才进入 Phase 2。
