# 代码生成模板

Jinja2 模板，把结构化用例渲染成可执行脚本。

```
templates/
├── uiautomator2/   # 设备操作层：控件定位、交互、等待
└── pytest/         # 测试组织层：fixture、参数化、断言、取证
```

## 两层分离的原因

uiautomator2 是**设备操作**，pytest 是**测试组织**，两者变更频率完全不同：

- 控件定位策略调整 → 只动 `uiautomator2/`
- 测试结构、fixture、报告方式调整 → 只动 `pytest/`

混在一个模板里，任何一侧的改动都会污染另一侧。

## 模板约束

模板产出的脚本必须满足（对应 `cases-to-script` Skill 的约束）：

- 禁止硬编码坐标，除非确实无控件可定位
- 显式等待取自 `configs/device.yaml → timeouts`，禁止凭感觉写 `sleep(3)`
- 失败时自动截图 + dump 控件树到 `outputs/reports/`
- 每个用例函数可**单独执行**，不依赖执行顺序

## 快照测试

模板改一个字符可能让所有生成脚本语法错乱。`tests/unit/` 下应对每个模板建快照测试，改动后 diff 可见。
