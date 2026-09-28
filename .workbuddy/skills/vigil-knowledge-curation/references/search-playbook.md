# 检索命中效果验证手册（Search Eval Playbook）

> **目标**：用一套可重复的场景和指标，系统验证 `common_method_search` 的检索质量；  
> 在 vocab.yaml 修改前后对比命中效果，量化改动收益。

---

## 1. 快速健康检查（2 分钟）

每次修改 vocab.yaml 后必跑，确认没有退化：

```bash
cd /path/to/vigil
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-knowledge-curation/scripts/eval_batch.py
```

> 如果 `eval_search.sh` 不存在，用 §2 的手动命令逐条执行。

---

## 2. 标准测试场景集

以下 8 个场景覆盖「弹窗/等待/定位/搜索/切换/设备/全局方法/多 domain 隔离」，每个都有**预期 Top-1**。

### 运行方式

```bash
# 单场景验证
PYTHONPATH=. .venv/bin/python \
  .workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py \
  --keywords "<查询词>" --domain <domain> --top-k 3 --no-private 2>/dev/null

# 批量对比（输出精简表格）
PYTHONPATH=. .venv/bin/python \
  .workbuddy/skills/vigil-knowledge-curation/scripts/eval_batch.py
```

### 场景表

| # | 查询词 | domain | 预期 Top-1 | 期望 capability 排名 Top-1 | 验证重点 |
|---|--------|--------|-----------|--------------------------|----------|
| S1 | `dismiss,弹窗,close,popup` | walk | `is_popup_present [adopted]` | `popup.dismiss` | 全局 adopted 方法优先于候选 |
| S2 | `wait,route,算路,等待` | walk | `_probe_wait_route_loaded [green]` | `wait.route` | 等待类函数精准召回 |
| S3 | `locate,button,定位,按钮` | walk | 含 `locate` 的 helper | `button.locate` | 通用定位能力召回 |
| S4 | `search,poi,搜索` | walk | `_search_and_select_poi [green]` | `search.poi_first` | POI 搜索函数召回 |
| S5 | `dismiss,弹窗,popup` | taxi | taxi 专属弹窗函数 | `taxi.popup.dismiss` | domain 专属 capability 优先 |
| S6 | `wake,screen,唤醒,屏幕` | taxi | `taxi_device_wake` 相关 | `taxi.device.wake_if_needed` | 设备管理类函数 |
| S7 | `assert,logged,登录,校验` | walk | `assert_logged_in [adopted]` | `login.check` | 全局 adopted 方法（lifecycle）|
| S8 | `dismiss,弹窗` | daijia | daijia 专属弹窗函数 | `daijia.popup.dismiss` | domain 隔离（walk 函数不应排前） |

### 手动逐场景运行

```bash
# S1: 弹窗关闭
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py \
  --keywords "dismiss,弹窗,close,popup" --domain walk --top-k 3 --no-private 2>/dev/null

# S2: 等待算路
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py \
  --keywords "wait,route,算路,等待" --domain walk --top-k 3 --no-private 2>/dev/null

# S4: POI 搜索
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py \
  --keywords "search,poi,搜索" --domain walk --top-k 3 --no-private 2>/dev/null

# S5: taxi domain 弹窗（domain 隔离验证）
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py \
  --keywords "dismiss,弹窗,popup" --domain taxi --top-k 3 --no-private 2>/dev/null
```

---

## 3. vocab.yaml 改动前后对比验证

### 改动前：记录 baseline

```bash
# 1. 保存当前 capability 排名快照
PYTHONPATH=. .venv/bin/python -c "
import importlib.util, json
spec = importlib.util.spec_from_file_location('cms', '.workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py')
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

scenarios = [
    (['dismiss','弹窗','close','popup'], 'walk'),
    (['wait','route','算路','等待'], 'walk'),
    (['search','poi','搜索'], 'walk'),
    (['dismiss','弹窗','popup'], 'taxi'),
]
baseline = {}
for kws, dom in scenarios:
    r = mod.search(kws, domain=dom, top_k=3, include_private=False)
    key = f'{dom}:{','.join(kws[:2])}'
    baseline[key] = {
        'cap_scores': r['query']['cap_scores'],
        'top3': [(h['fn'], h['status'], h['score']) for h in r['public_hits']],
    }
    print(f'{key}: cap={[c[\"id\"] for c in r[\"query\"][\"cap_scores\"][:2]]}  top1={r[\"public_hits\"][0][\"fn\"] if r[\"public_hits\"] else \"-\"}')" 2>/dev/null \
  | tee /tmp/search_baseline.txt
```

### 修改 vocab.yaml 后：对比 diff

```bash
# 重新运行相同脚本，对比输出
# 如果 Top-1 函数名或 capability 排名发生变化，需要人工判断是改善还是退化
```

### 快速判断改动质量的标准

| 观测指标 | 改善 | 退化 | 中性 |
|----------|------|------|------|
| capability Top-1 更接近查询意图 | ✅ | — | — |
| adopted 函数排名提升 | ✅ | — | — |
| 预期函数从不命中→命中 | ✅ | — | — |
| 无关函数排名下降 | ✅ | — | — |
| 预期函数排名下降 | — | ❌ | — |
| 扩展词数量增加 | — | ❌（通常） | 取决于质量 |
| 分数分布更集中（区分度下降） | — | ❌ | — |

---

## 4. 调优参数实验

使用 CLI 参数快速实验，**不修改代码**：

### 实验 A：更精准模式（减少扩展词）

```bash
# 默认：cap_top_n=3（扩展 3 个 capability）
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py \
  --keywords "dismiss,弹窗,popup" --domain walk --top-k 5 --no-private 2>/dev/null

# 精准模式：只展开最匹配的 1 个 capability
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py \
  --keywords "dismiss,弹窗,popup" --domain walk --top-k 5 --no-private --cap-top-n 1 2>/dev/null
```

**观察**：扩展词数从 ~15 降到 ~10；Top-1 是否更精准；是否有正确函数因此漏出。

### 实验 B：更全面模式（增加扩展词）

```bash
# 全面模式：展开 5 个 capability，降低阈值
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py \
  --keywords "dismiss,弹窗,popup" --domain walk --top-k 5 --no-private \
  --cap-top-n 5 --cap-min-score 1.0 2>/dev/null
```

**观察**：是否召回了之前漏掉的相关函数；Top-5 内无关函数比例是否增加。

### 实验 C：原始词优先权调整

```bash
# 当前默认 orig_weight=2.0（原始词得分×2）
# 增加到 3.0，看是否更精准（减少扩展词干扰）
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py \
  --keywords "dismiss,弹窗,popup" --domain walk --top-k 3 --no-private \
  --orig-weight 3.0 2>/dev/null
```

### 实验记录表（每次调优填写）

```markdown
## 调优实验 YYYY-MM-DD

### 变更内容
- [ ] vocab.yaml 修改：___
- [ ] SearchConfig 参数调整：___

### 场景对比

| 场景 | baseline Top-1 | 调优后 Top-1 | 是否改善 |
|------|---------------|------------|--------|
| S1 dismiss/弹窗 | ... | ... | ✅/❌/— |
| S2 wait/route | ... | ... | ✅/❌/— |
| S4 search/poi | ... | ... | ✅/❌/— |
| S5 taxi/弹窗 | ... | ... | ✅/❌/— |

### 结论
- 改善：___
- 退化：___
- 决定：[ ] 保留 / [ ] 回滚 / [ ] 继续调整
```

---

## 5. 诊断工具箱

### 5.1 查看 capability 排名分数

```bash
# JSON 输出，查看 cap_scores 字段
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py \
  --keywords "YOUR_KEYWORDS" --domain YOUR_DOMAIN --format json 2>/dev/null \
  | python3 -c "import json,sys; d=json.load(sys.stdin); print(json.dumps(d['query']['cap_scores'], ensure_ascii=False, indent=2))"
```

### 5.2 查看函数在 BM25 索引中的 tokens

```bash
# 确认某个函数是否被正确索引，以及它的 token 集合
PYTHONPATH=. .venv/bin/python -c "
import json
domain = 'walk'
fn_name = '_clear_history_if_present'
idx = json.load(open(f'outputs/scripts/{domain}/_common/_bm25_index.json'))
for d in idx['docs']:
    if fn_name in d.get('fn',''):
        print('fn:', d['fn'])
        print('status:', d.get('status'))
        print('tokens:', d['tokens'])
        print('capability:', d.get('capability'))
        print('intent:', d.get('intent',''))
"
```

### 5.3 计算查询词与函数的 token 交集

```bash
PYTHONPATH=. .venv/bin/python -c "
import importlib.util
spec = importlib.util.spec_from_file_location('cms', '.workbuddy/skills/vigil-script-authoring/scripts/common_method_search.py')
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

kws = ['dismiss', '弹窗', 'popup']
domain = 'walk'
vocab = mod._load_vocab()
expanded, caps = mod.expand_aliases(kws, vocab, domain=domain)
q_tokens = set(mod._tok.tokenize(' '.join(expanded)))

# 检查特定函数的交集
fn_tokens = set(['dismiss', 'popup', '历史', '记录', '删除', '清空', 'present', 'wait'])
print('查询 tokens:', sorted(q_tokens)[:20], '...')
print('交集:', sorted(q_tokens & fn_tokens))
print('交集占函数比例:', len(q_tokens & fn_tokens) / max(len(fn_tokens), 1))
" 2>/dev/null
```

### 5.4 检查 vocab.yaml 的 capability 覆盖

```bash
# 列出所有 capability 及其 canonical_terms 词数
PYTHONPATH=. .venv/bin/python -c "
import yaml
vocab = yaml.safe_load(open('outputs/scripts/_common/vocab.yaml'))
caps = vocab.get('capabilities', [])
print(f'总 capability 数: {len(caps)}')
print()
print(f'{'ID':<40} {'canonical_terms数':>15} {'aliases数':>10}')
for c in caps:
    cid = c.get('id','')
    ct = c.get('canonical_terms') or []
    al = c.get('aliases') or []
    print(f'{cid:<40} {len(ct):>15} {len(al):>10}')
" 2>/dev/null | head -30
```

### 5.5 强制重建索引（vocab.yaml 改动后必跑）

```bash
# 重建指定 domain 的 BM25 索引
PYTHONPATH=. .venv/bin/python \
  .workbuddy/skills/vigil-script-authoring/scripts/scan_common_candidates.py \
  build-index --domain walk

# 全量重建
PYTHONPATH=. .venv/bin/python \
  .workbuddy/skills/vigil-script-authoring/scripts/scan_common_candidates.py \
  build-index
```

> 注：`common_method_search` 每次调用时会检测源文件 mtime 并自动重建，  
> 但 vocab.yaml 变更后手动重建可以立即看到效果，无需等待下次检索触发。

---

## 6. 已知限制与注意事项

### 6.1 capability 标注质量比 vocab 词条更重要

如果函数的 `capability` 字段标注了错误的能力（如删除地址的函数标了 `popup.dismiss`），vocab.yaml 无论怎么调都无法消除这个噪声。优先修正函数的 capability 字段。

**发现标注错误的方法**：
```bash
# 查看某 capability 下的所有函数，检查是否有语义不符的
PYTHONPATH=. .venv/bin/python -c "
import json
domain = 'walk'
cap_id = 'popup.dismiss'
idx = json.load(open(f'outputs/scripts/{domain}/_common/_bm25_index.json'))
for d in idx['docs']:
    if d.get('capability') == cap_id:
        print(d['fn'], '|', d.get('intent','')[:60])
" 2>/dev/null
```

### 6.2 vocab.yaml 改动是全局的

修改 vocab.yaml 的 aliases 会影响**所有 domain 的检索**，因为通用 capability 在所有 domain 都会展开。在多 domain 场景中，alias 的增加可能改善一个 domain 的效果，同时影响另一个。

**最佳实践**：每次修改都对 §2 的所有 8 个场景做完整验证，不只验证自己关心的场景。

### 6.3 stopwords 的双刃剑效应

添加 stopword 会在**所有查询**中都压低这个词的权重。如果一个词在某些场景中是有效的区分信号（如 `wait` 在「等待算路」场景中），不应该加入 stopwords，即使它的 df 超过 30%。
