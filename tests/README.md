# 测试目录

测试**框架自身**的代码，与被测 App 无关。

```
tests/
├── unit/          # 不依赖设备、不依赖 LLM：解析器、去重、模板渲染、配置校验
└── integration/   # 需要真机或真实 LLM：端到端流水线冒烟
```

## 跑测试

```bash
pytest                          # 全量
pytest -m "not device and not llm"   # 只跑纯逻辑单测，CI 友好
pytest tests/unit -v            # 单测详细输出
```

## 标记约定

已在 `pyproject.toml` 注册两个 marker，**依赖外部资源的测试必须打标记**，否则 CI 上会随机挂：

| Marker | 含义 |
| --- | --- |
| `@pytest.mark.device` | 需要连接 Android 真机/模拟器 |
| `@pytest.mark.llm` | 需要有效的 LLM API Key，且会产生费用 |

## 设计原则

- **单测不许发网络请求**。LLM 调用一律 mock，`vigil.llm` 的抽象层就是为这个存在的。
- **模板渲染要有快照测试**。模板改一个字符可能让所有生成脚本语法错乱，用快照锁住。
