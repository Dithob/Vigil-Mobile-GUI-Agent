---
name: vigil-impact-selection
description: 被测应用基于代码 diff 的风险可解释用例筛选 skill。当用户需要从数据库/用例库中筛选需执行用例、根据 MR/commit/分支对比/git diff/测试包分支信息做精准回归、解释为什么选中/排除 case、输出"本次变更/影响链路/需执行用例/排除理由/残余风险"报告时，应使用本 skill。本 skill 引导 AI 联动 代码仓库服务、知识库、spec_query、spec_step_pack、case_index_search 与本地用例数据库生成证据链。
---

# vigil-impact-selection

## 目标

基于研发代码 diff，从数据库中 1000+ 条被测应用自动化用例里筛出"对本次 diff 有缺陷发现能力"的较小集合，并输出可审计证据链。

核心口径：不要承诺"被排除用例绝对不能发现 bug"；只证明"被排除用例与本次 diff 的影响链路无明确交集，缺乏发现本次 diff 引入缺陷的证据"。

## 触发场景

当用户提出以下需求时使用：
- 根据 MR / commit / git diff 筛选需执行用例
- 从数据库 1000+ 条用例里挑精准回归集合
- 解释为什么某些 case 要跑、某些 case 不跑
- 输出风险可解释报告、影响链路、残余风险
- 验证"筛选出来的是合理小集合"

## 必须遵守

1. 只做筛选与解释，不直接修改 `case.py`。
2. 读取用例数据库只做只读查询，不写表、不删表、不改生命周期。
3. 对 MCP 调用遵守项目规则：每次只调用一个 `vigil-device-bridge` 工具，等返回后再调用下一个。
4. 调用任何 MCP 前先获取对应工具描述。
5. 优先使用真实证据：代码 diff、代码仓库服务 源码、知识库 知识、spec 图谱、case 索引、数据库元数据。
6. 根据 diff 完整度决定输出级别：
   - **完整 diff**（MR/commit 精确 diff，或分支对比精确匹配）：继续 Phase 2-8，输出正式报告含 P0/P1/P2/Excluded/较小集合。
   - **部分 diff**（部分组件/仓库拿到文件级 diff，但存在未覆盖组件/近似基准分支/缺失 tag 等信息缺口）：可以做 Phase 2-5 初步推断，但只输出"初步风险推断"含影响面/候选 domain/残余风险，不出 P0/P1/P2/Excluded/较小集合结论，并标注证据等级和未覆盖范围。
   - **无 diff**：停止筛选，不输出测试范围、需执行用例、排除用例或较小集合结论。
7. 对证据不足的影响面标记为"需人工确认"或"建议扩大回归"，不要硬筛小集合。
8. 正式输出必须包含"本次变更、影响链路、需执行用例、可排除用例、残余风险"。初步风险推断必须包含"本次变更、影响面、候选 domain、残余风险、未覆盖范围"。
9. **防漏筛安全阀（禁止跳过 Phase 3/5 走近路）**：
   - Phase 3（spec_query/spec_step_pack）不可跳过，即使目标是小程序/Hippy/非 Android 页面也要尝试查询，查不到要在报告中明确标注"specs 缺口"，不能直接跳过不提。
   - Phase 5（case_index_search）不允许只做一次 `rebuild` 之后人工"眼扫"大段输出充数；必须针对本次 diff 抽取出的每个页面/组件/intent 关键词分别发起至少一次 `from_page`/`to_page`/`intent`/`anchors` 定向查询，且每个关键词要覆盖中文名、英文组件名、别名/近义词至少 2 种变体。
   - Phase 4 对数据库候选池的筛选必须是程序化过滤（`list_cases(domain=..., feature=...)` 等），不能只凭一次工具输出里的印象手动挑 case_id；筛选前后的候选数量要如实记录在"候选池收敛过程"表里。
   - **候选池过小预警**：若某次筛选后 P0+P1+P2 总数 < 10（或明显低于用户预期），必须先检查是否漏做了 Phase 3/5 的定向查询、是否关键词覆盖不足，重新扩大关键词或放宽 domain 过滤后再收敛，不能直接把"数量少"当作最终结论。
   - **目标组件无直接 UI 自动化覆盖时（如小程序/Hippy 独立模块）**：不能因为"现有用例库覆盖不到"就直接收窄到个位数关联用例；应输出该 domain/关联入口下的**完整候选集合**（而非凭感觉挑 3~5 条代表），并在"残余风险"中量化说明"目标页面无自动化覆盖"这一缺口，把是否扩大范围的决定权交给用户，而不是在筛选阶段就替用户砍掉。

## 输入识别

从用户输入中提取以下信息：

| 字段 | 说明 |
|---|---|
| diff_source | MR 链接、commit id、代码库+分支名、分支对比、测试包分支/组件 tag、用户粘贴的 diff、或本地 `git diff` |
| target_scope | Android / iOS / Hippy / Kuikly / 后台配置等 |
| case_pool | 数据库全量 cases、指定 domain、指定 lifecycle、指定作者、指定 需求平台 |
| max_cases | 期望最大执行条数，未给出时不强行限制 |
| must_include | 用户指定必须执行的 case |
| must_exclude | 用户指定无需执行的 case |
| component_version_changes | Android gradle 中 `com.tencent.map:tencent-map-*` 等组件版本号变更清单（如 `tencent-map-route:tmpaas.71491.master` → `tmpaas.71513.master`） |

若用户提供代码库与分支名，先通过 `代码仓库服务.compare` 对比基准分支与目标分支来获取 diff，不应直接判定缺少 diff。若只有测试包截图/版本信息，先抽取 Branch 与组件 tag，并尝试映射到代码库后做分支或 tag 对比。只有在无法确认代码库、目标分支、基准分支，或对比结果无法得到文件级 diff 时，才停止并告知用户：未获取到完整对应的代码 diff，无法给出测试范围；请提供 MR 链接、commit id、代码库+分支名、基准分支或完整 diff。

## 工作流

### Phase 1：获取本次 diff 事实

按优先级获取 diff：

1. 用户提供 MR 时，优先使用 `代码仓库服务.get_merge_request_changes` 查询真实 diff。
2. 用户提供 commit 时，使用 `代码仓库服务.get_commit_diff` 或 `代码仓库服务.compare` 查询 commit diff。
3. 用户提供代码库 + 分支名时，使用 `代码仓库服务.compare` 对比基准分支与目标分支获取 diff。
4. 用户提供测试包截图/版本信息时，抽取 Branch 与组件 tag；能映射到代码库时，使用 `代码仓库服务.compare` 对比分支/tag 与基准分支。
5. **当 diff 仅包含 gradle 组件版本号升级（如 `com.tencent.map:tencent-map-route:tmpaas.71491.master` → `tmpaas.71513.master`）时，必须执行"Android 组件版本号升级反查策略"**：解析 artifactId → 映射到代码仓库服务仓库 → 拉取该仓库在版本跨度期间的 commits → 过滤噪声 commit → 获取真实 file-level diff。**不能因 gradle diff 无业务文件而直接判定为"无 diff"或"部分 diff"**。
6. 用户提供本地分支改动时，使用 `git diff --name-only`、`git diff` 获取变更。
6. 用户只描述变更但没有 MR / commit / 代码库+分支 / diff 时，不进入用例筛选；只说明缺少完整对应代码 diff，要求补充代码变更证据。

分支对比策略：

1. 已知 `project_id` 或仓库路径时，先调用 `代码仓库服务.get_project_detail` 确认仓库信息。
2. 目标分支不确定是否存在时，调用 `代码仓库服务.get_branch_list(search=<branch>)` 校验分支。
3. 基准分支优先级：用户显式指定的 base 分支 > 项目默认分支 > `master` > `main`。
4. 调用 `代码仓库服务.compare(project_id=<repo>, from=<base>, to=<target_branch>, diff_file_only=false)` 获取文件级 diff；先用 `diff_file_only=true` 获取文件列表也可以，但最终进入筛选前必须拿到足够解释变更的 diff 内容或变更符号。
5. 若 `master/main` 不是本次测试包真实基线，应在报告中声明"基准分支假设"，并将残余风险标为需要确认。

**代码仓库服务 实例选择规则**：
- **Kuikly 组件**（kuiklyMultiTravel / kuiklyFramework / kuiklyPoi / kuiklySug 等以 kuikly/Kuikly 开头或属于 `tencent-map-kuikly` 命名空间的）→ 使用 `代码仓库服务-tencent`（接口域 `git.internal`）。
- **其他所有组件**（MapAppLauncher / MapAppRoute / MapAppBus / TencentNav / MapBusiness / MapAppFramework / Hippy 组件 / 后台配置等）→ 使用 `代码仓库服务`（接口域 `git.internal`）。

切换时注意两个 MCP 的工具名称可能不同（如 `代码仓库服务-tencent` 没有 `get_branch_list`），遇到缺失的工具用替代方式（如 `get_commits_list` 校验分支/标签是否存在）。

**CI 平台流水线聚合仓库查询策略（CRITICAL）**：

当输入来自CI 平台流水线构建，且 commit 列表中的仓库名为 `map-android/MapApp` 时，**这个仓库名在代码仓库服务中其实是真实存在的（id=17041）**，不要被它的"聚合"名字迷惑。直接用以下方式查询：

1. **首选**：直接用 `代码仓库服务.get_commit_diff(project_id="17041", sha=<commit_id>)` 或 `project_id="map-android/MapApp"` 拉每个 commit 的 diff。这是大多数被测应用CI 平台构建关联的 commit 实际所在仓库。

2. **如果 17041 查不到**：按下面子仓库优先级列表逐个尝试（这些是 `map-android/` group 下的子仓库，commit 可能因为模块划分而落在不同子仓）：

3. **子仓库优先级列表**（按 commit 命中概率排序）：
   | 仓库路径 | project_id | 典型变更特征 |
   |---|---|---|
   | `map-android/MapApp` | `17041` | **被测应用主仓库（CI 平台"tencent-map-android"流水线关联的主仓库）** |
   | `map-android/MapAppLauncher` | `80287` | 启动页、权限、首页、版本号、protect 分支 |
   | `map-android/MapAppFramework` | `80285` | 地图框架、公共组件 |
   | `map-android/MapBusiness` | `80286` | 违章、反馈、UGC、离线地图、收藏 |
   | `map-android/MapAppBus` | `511141` | 公交、乘车码 |
   | `map-android/MapAppRoute` | `28864` | 驾车、公交、步行、骑行路线 |
   | `map-android/TencentNav` | `22197` | 导航模块 |
   | `map-android/MapAppPoi` | `20065` | Poi 检索 |
   | `map-android/MapAppCore/MapAppCore` | `<ID>` | 核心模块 |
   | `map-android/MapApi` | `292639` | 地图各业务能力抽象 Api |
   | `map-android/HippyBundle` | `392323` | Hippy 离线 Bundle |

4. **逐仓查询 commit 策略**：
   - 对每个有意义的 commit，**按上表优先级逐个子仓库查询** `代码仓库服务.get_commit_diff(project_id=<子仓库>, sha=<commit_id>)`
   - 如果前 3 个子仓库都返回 "Commit not found"，用 `代码仓库服务.search_projects(search=<commit message 关键词>)` 定位正确的仓库
   - 如果某个仓库找到了该 commit，记录该仓库的 diff，并继续用该仓库查下一个 commit（同作者的连续 commit 大概率在同一仓库）

5. **时间约束**：最多尝试 5 个子仓库 × 前 10 个有意义 commit，总计不超过 50 次 代码仓库服务 调用。超出则取已获取的 diff 进入 Phase 2，并在报告中标注"未完整覆盖所有 commit 的子仓库 diff"。

6. **如果所有子仓库都查不到某个 commit**：标记该 commit 为"diff 无法获取"，在报告中列出未获取到 diff 的 commit 列表作为残余风险。只要拿到至少 1 个 commit 的 file-level diff 即进入 Phase 2，不再判定为"部分 diff"。

**Android 组件版本号升级反查策略（CRITICAL）**：

当 diff 仅包含 `app/build.gradle`、`build.gradle`、`gradle.properties` 等构建配置文件中形如 `com.tencent.map:tencent-map-<module>:tmpaas.<old>.master` → `com.tencent.map:tencent-map-<module>:tmpaas.<new>.master` 的版本号变更时，**不能把这种变更当作"无业务代码变更"或纯配置变更**。必须按以下步骤反查对应组件仓库的真实代码 diff：

1. **解析组件变更清单**：从 gradle diff 中提取所有变更的组件坐标，包括 artifactId、旧版本号、新版本号。常见组件如：
   - `tencent-map-route` / `tencent-map-routesearcher`
   - `tencent-map-navisdk` / `tencent-map-navi`
   - `tencent-map-vehicleroad`
   - `tencent-map-qqmusic`
   - `tencent-map-framework`
   - `kuikly-*` / `kuiklyhost-*` 等 Kuikly 组件

2. **组件到代码仓库服务仓库映射**（按 artifactId 前缀匹配）：
   | 组件 artifactId 前缀 | 代码仓库服务仓库路径 | project_id | 代码仓库服务 实例 |
   |---|---|---|---|
   | `tencent-map-route*` / `tencent-map-routesearcher*` | `map-android/MapAppRoute` | 28864 | 代码仓库服务 |
   | `tencent-map-navisdk*` / `tencent-map-navi*` | `map-android/TencentNav` | 22197 | 代码仓库服务 |
   | `tencent-map-vehicleroad*` | `map-android/MapAppRoute`（优先）/ `map-android/TencentNav` | 28864 / 22197 | 代码仓库服务 |
   | `tencent-map-qqmusic*` | 需用 `代码仓库服务.search_projects` 定位 | - | 代码仓库服务 |
   | `tencent-map-framework*` | `map-android/MapAppFramework` | 80285 | 代码仓库服务 |
   | `kuikly-*` / `kuiklyhost*` / `Kuikly*` | `tencent-map-kuikly/<具体仓库>` | - | 代码仓库服务-tencent |

3. **反查 commit 范围**：
   - 根据版本号中的构建号跨度，估算对应的时间窗口（构建号越大通常越新；可通过 `代码仓库服务.get_commits_list` 反向校准）。
   - 对每个组件仓库调用 `代码仓库服务.get_commits_list(project_id=<repo>, ref_name=master, since=<估算开始时间>, until=<now>, per_page=100)` 拉取版本跨度期间的 commits。
   - **过滤噪声 commit**：排除标题为 `docs: AI CodeReview report for MR!xxxx`、纯版本号文档更新、merge 报告等无业务代码变更的 commit。
   - 对剩余真实代码 commit 调用 `代码仓库服务.get_commit_diff(project_id=<repo>, sha=<commit_id>)` 获取 file-level diff。

4. **证据合并与标注**：
   - 将各组件仓库反查到的真实代码 diff 与原始 gradle 配置 diff 合并为本次完整变更集合。
   - 在报告中明确区分"构建配置变更（仅版本号升级）"和"组件真实代码变更"，并列出每个组件对应的新旧版本号、仓库路径、真实 commit 列表。

5. **反查失败时的降级**：
   - 若某组件在版本跨度内子仓库无任何真实业务代码 commit，则记为"该组件仅 CI 重新构建，无代码变更"。
   - 若无法定位组件对应仓库、无法确认版本号对应时间窗口、或子仓库 commit 无法获取，则该组件降级为"部分 diff"，并在"未覆盖范围"中列明。
   - 只要至少一个组件反查到了真实 file-level diff，即视为满足完整 diff 条件，可进入 Phase 2-8；其余未覆盖组件在残余风险中说明。

Diff 获取门禁（三级）：

**完整 diff 条件**（同时满足）：
1. 拿到文件级 diff。
2. diff 来源可精确对应本次测试包/MR/需求。
3. 基准分支/tag 与目标分支/tag 确认无误。
4. 所有组件均能映射到代码库且拿到 diff。
5. **聚合仓库例外**：如果 commit 来自CI 平台流水线的聚合仓库（如 `map-android/MapApp`），只要通过子仓库查询策略（见上文"CI 平台流水线聚合仓库查询策略"）获取到至少 1 个 commit 的 file-level diff，即可视为满足条件 4，进入完整 diff 流程。未获取到 diff 的 commit 需在残余风险中列明。
6. **组件版本号升级例外**：如果原始 diff 仅为 gradle 组件版本号变更（如 `com.tencent.map:tencent-map-route:tmpaas.71491.master` → `tmpaas.71513.master`），只要通过"Android 组件版本号升级反查策略"在至少一个组件仓库拿到了真实 file-level diff，即可视为满足条件 4，进入完整 diff 流程。未反查到的组件在残余风险中列明。
满足则进入 Phase 2-8，输出完整报告。

**部分 diff 条件**：
1. 部分组件/仓库拿到文件级 diff，但存在以下至少一项信息缺口：组件 tag 未映射到 git 引用 / 基准分支是近似值 / 未覆盖全部组件 / Hippy 或 Kuikly 子仓库未完全覆盖。
2. 能从文件路径/提交信息/变更符号中提取至少一个业务域关键词。
满足则进入 Phase 2-5，输出"初步风险推断"。

**无 diff 条件**：
1. 完全没有文件级 diff。
2. 仅有 Branch、版本号、组件 tag、用户口述或测试包截图无法反查到任何文件级 diff。

抽取以下结构：

```yaml
changed_files: []
changed_symbols: []
changed_configs: []
changed_ui_components: []
changed_pages: []
changed_business_domains: []
change_type: feature|bugfix|refactor|config|unknown
blast_radius: page|module|cross_module|global|unknown
```

### Phase 2：用研发侧工具解释影响面

根据组件类型选择 代码仓库服务 实例（见分支对比策略中的"代码仓库服务 实例选择规则"）：

**代码仓库服务 (git.internal)** — 用于 MapAppLauncher / MapAppRoute / MapAppBus / TencentNav / Hippy / Framework 等：

```text
代码仓库服务.search_projects：不知道 repo 时先找项目
代码仓库服务.get_project_detail：确认项目 full_path、默认分支等信息
代码仓库服务.get_branch_list：校验目标分支或搜索候选分支
代码仓库服务.compare：对比 base 分支/tag 与目标分支/tag，获取文件级 diff
代码仓库服务.get_merge_request_changes / get_commit_diff：从 MR / commit 获取 diff
代码仓库服务.search_project_code：搜索变更类名、方法名、配置 key、页面名、组件名
```

**代码仓库服务-tencent (git.internal)** — 用于 kuiklyMultiTravel / KuiklyFrameWork 等 Kuikly 子仓库：

```text
代码仓库服务-tencent.search_projects：搜索 Kuikly 组件代码库
代码仓库服务-tencent.get_project_detail：确认项目信息与默认分支
代码仓库服务-tencent.compare：对比 base 分支/tag 与目标分支/tag，获取文件级 diff
代码仓库服务-tencent.get_commits_list：校验分支/tag 是否存在（替代缺失的 get_branch_list）
```

在以下情况使用 `知识库` 辅助：

1. 需要解释代码所属业务模块、技术栈、页面归属。
2. 需要查设计文档、模块说明、配置含义、复用范围。
3. `代码仓库服务` 命中片段太碎，无法判断业务语义。

记录证据：

```yaml
source: 代码仓库服务|代码仓库服务-tencent|知识库|git_diff
query: 查询词
finding: 发现
confidence: high|medium|low
```

用户口述只能作为背景信息，不能作为启动筛选、输出测试范围或排除用例的唯一依据。

影响面判定规则：

| 情况 | 影响半径 |
|---|---|
| 单页面私有 View / 单页面逻辑 | page |
| 某业务域组件 / domain 内公共 helper | module |
| 多业务复用组件 / Hippy / Kuikly 动态模块 | cross_module |
| 登录、网络、定位、地图画布、schema、Apollo 全局配置 | global |
| 无法确认复用范围 | unknown，必须进入残余风险 |

### Phase 3：用 UI specs MCP 建立页面/组件证据

对 Phase 2 得到的页面、组件、业务关键词逐个查询：

1. `spec_query action=find`：按关键词找 page/component/operation。
2. `spec_query action=neighbors`：查页面与组件、跳转、operation 的邻接。
3. `spec_query action=path`：当存在起点/终点页面时查路径链。
4. `spec_step_pack`：对每个核心页面拉取 components、pitfalls、assets、operations、出入跳转。

每次 MCP 结果都转成证据项：

```yaml
page: SearchResultPage
component: BusinessHourView
relation: HAS_COMPONENT|TRANSITION|COVERS|USES
source_tool: spec_query|spec_step_pack
evidence: 命中的节点、边、operation 或 pitfall
```

### Phase 4：读取数据库中的候选用例池

优先从数据库读取候选用例。使用项目虚拟环境执行只读 Python 片段：

```bash
PYTHONPATH=. .venv/bin/python - <<'PY'
from scripts.db.models import list_cases
cases = list_cases(limit=5000, offset=0)
print(len(cases))
for c in cases:
    print(c.get('case_id'), c.get('domain'), c.get('title'), c.get('feature'), c.get('lifecycle'), c.get('case_path'))
PY
```

如果需要按范围筛选，使用 `list_cases(domain=..., lifecycle=..., updated_after=..., updated_before=..., limit=5000)`。

候选用例字段至少保留：

```yaml
case_id:
domain:
title:
feature:
lifecycle:
priority:
tier:
case_path:
description:
```

若数据库不可用，降级扫描 `outputs/scripts/**/case.py`（解析 `CASE_META` 字典），并在报告中声明证据降级。

### Phase 5：用 case_index_search 找历史操作证据

对影响页面、组件、业务动作、断言关键词调用 `case_index_search`：

```text
from_page / to_page：用于路径命中
intent：用于业务动作命中
anchors：用于页面文案、组件、断言关键词命中
```

将命中的 `case_file + 行号 + anchors` 与数据库候选用例合并。

没有命中的 case 不等于一定排除；仍需用 `case_id/title/feature/domain/description/case_path` 做弱匹配。

**Phase 5 最低查询覆盖要求（禁止只做一次 rebuild 就收尾）**：

1. 先从 Phase 1/2 抽取出的 `changed_pages`、`changed_ui_components`、`changed_business_domains` 中列出关键词清单，每类至少列 3~5 个词（中文页面名、英文组件名/类名、业务动作词）。
2. 对清单中每个关键词，至少发起一次定向查询（`intent=<关键词>` 或 `anchors=<关键词>`），不能只依赖一次全量 `rebuild` 输出后人工扫读。
3. 对起点/终点页面明确的场景，补充 `from_page`/`to_page` 查询以获取路径链证据。
4. 记录每次查询的命中数量；若某关键词 0 命中，尝试同义词/英文名/缩写再查一次，仍 0 命中才记为"specs/case_index 缺口"写入残余风险，不能直接跳过。

### Phase 6：打分与分层

按 `references/scoring-rubric.md` 给每个 case 计算风险分与证据等级。

分层规则：

| 分层 | 条件 | 处理 |
|---|---|---|
| P0 必跑 | 直接命中变更页面/组件/断言，或 global/cross_module 高风险 | 必须执行 |
| P1 建议跑 | 命中同域、相邻路径、弱断言、历史相关 | 建议执行 |
| P2 人工确认 | 证据冲突、动态配置、复用范围不明 | 人工确认或小规模抽样 |
| Excluded 可排除 | 与 diff 影响链路无页面/组件/业务/断言交集 | 排除并写理由 |

小集合策略：

1. 先保留所有 P0。
2. P1 按分数、稳定性、优先级、执行时长排序，选择代表性 case。
3. P2 不默认全跑，除非影响半径是 global/unknown。
4. 如果 P0+P1 数量仍过大，按页面/组件/断言点聚类，每类至少保留 1 条代表 case。
5. 如果影响半径是 global 或 unknown，不强行压缩，输出"无法证明小集合充分"。

### Phase 7：排除理由生成

每个排除 case 至少给出一种理由：

- 业务域不同，且无共享组件/配置证据。
- 页面路径不经过变更页面。
- 操作 intent 与变更动作无关。
- 断言目标不依赖变更组件/逻辑。
- case_index 未命中影响页面/组件/anchors。
- 数据库 feature/title/description 与影响关键词无交集。

禁止使用"没搜到所以排除"作为唯一理由；必须组合至少两个弱证据，或一个强证据。

### Phase 8：输出报告

按 diff 完整度选择输出模板：

- **完整 diff**：按 `references/output-template.md` 的"完整报告模板"输出 Markdown 报告，并额外生成一份 JSON 用例列表文件。
- **部分 diff**：按 `references/output-template.md` 的"部分 diff 初步风险推断模板"输出，包含影响面、候选 domain、残余风险、未覆盖范围、需要补充的信息。不输出 P0/P1/P2/Excluded 分层和较小集合合理性说明，也不生成 JSON 用例列表（候选 domain 尚不构成可执行用例集合）。
- **无 diff**：输出终止说明，不输出"需执行用例""可排除用例""测试范围""较小集合合理性说明"，不生成 JSON。

**完整 diff 必须同步产出 JSON 用例列表**（不能只有 Markdown 表格）：

1. 使用 `write_to_file` 将结构化用例列表写入工作区文件，默认路径 `evidence/diff_case_selection_<日期或需求标识>.json`（若用户指定路径则用用户路径）。
2. JSON 结构固定为：

```json
{
  "generated_at": "2026-07-15T14:30:00",
  "diff_source": "需求平台 story <ID> / commit xxx / MR xxx",
  "diff_completeness": "full",
  "blast_radius": "module",
  "total_candidate_pool": 1203,
  "selected_count": 12,
  "cases": [
    {
      "priority": "P0",
      "case_id": "case_trip_verify_sample_plan",
      "domain": "trip",
      "case_path": "outputs/scripts/trip/case_trip_verify_sample_plan",
      "score": 85,
      "reason": "验证行程tab示例计划展示，直接涉及一起去入口",
      "evidence_levels": ["A", "D"]
    }
  ],
  "excluded_domains_summary": [
    {"domain": "driving", "count": 100, "reason": "业务域不同，无共享组件/配置证据"}
  ],
  "residual_risks": ["..."]
}
```

3. `cases` 数组必须包含全部 P0 + P1 + （若纳入）P2，字段与 Markdown 报告中的"需执行用例"表格一一对应，不能只挑 Markdown 里展示的子集。
4. 生成 JSON 后，在回复正文中明确告知文件路径，供用户直接消费或喂给执行脚本（如 `run_case.py` 批量入口）。
5. 若本次候选池经过大幅压缩（如从 1000+ 收敛到 <10），JSON 中 `residual_risks` 必须显式包含"目标页面/组件缺乏直接自动化覆盖"或"候选池可能过窄，建议人工复核"等提示，不能只在 Markdown 里提一句就算了。

完整报告必须包含：

```markdown
## 本次变更
## 影响链路
## 证据链
## 需执行用例
## 可排除用例
## 较小集合合理性说明
## 残余风险
## 执行建议
```

初步风险推断必须包含：

```markdown
## 本次变更
## 影响面
## 候选 domain
## 残余风险
## 未覆盖范围
## 需要补充的信息
```

对用户给出的示例风格，输出形态应类似：

```markdown
本次 diff 修改：搜索结果页商户卡片营业时间展示逻辑

影响链路：
SearchResultCard -> BusinessHourView -> 搜索结果页商户卡片 -> 营业时间展示断言

残余风险：
若营业时间组件被其他卡片复用但未体现在代码调用链中，可能存在遗漏。当前未发现调用关系。
```

## 证据等级

| 等级 | 说明 |
|---|---|
| A | 代码仓库服务 / 代码仓库服务-tencent 源码 diff / 调用链直接证明 |
| B | spec_query / spec_step_pack 图谱直接命中页面或组件 |
| C | case_index_search 命中历史 operation / anchors |
| D | 数据库 title/feature/domain/description 弱匹配 |
| E | 用户口述或经验判断 |

最终入选 P0/P1 用例应尽量具备 A/B/C 中至少两类证据。仅 D/E 证据不得作为强入选依据。

## 失败与降级

- 组件 tag 在 git 仓库中找不到：先尝试 `get_commits_list(ref_name=<tag>)` 确认是否存在（Kuikly 组件用 `代码仓库服务-tencent`，其他用 `代码仓库服务`）；不存在则标注"tag 未映射到 git 引用"，尝试用近似 release 分支做对比。仍无 diff 时降级为部分 diff。
- **gradle 组件版本号无法反查真实代码 diff**：若已解析出 `com.tencent.map:tencent-map-*:tmpaas.<old>.master` → `tmpaas.<new>.master` 但无法映射到代码仓库服务仓库、无法确认版本跨度时间窗口、或子仓库 commit 全为噪声（AI CodeReview 报告等），则降级为部分 diff。在"未覆盖范围"中列明每个未反查成功的组件及原因。
- 仅拿到部分组件的文件级 diff：标注已覆盖/未覆盖组件，降级为部分 diff 输出初步风险推断。
- **聚合仓库降级规则**：如果 commit 来自CI 平台流水线的聚合仓库（如 `map-android/MapApp`），且按子仓库查询策略遍历了 5 个子仓库后仍获取不到任何 commit 的 file-level diff，降级为部分 diff。此时必须在"未覆盖范围"中列出所有尝试过的子仓库及失败原因。
- 仅有测试包截图/Branch/组件 tag：先根据组件名选择正确的 代码仓库服务 实例（Kuikly → 代码仓库服务-tencent，其他 → 代码仓库服务），映射代码库并反查 diff；完全反查不到则停止（无 diff）。
- 已知代码库+分支但未指定 base：按"用户指定 base > 默认分支 > master > main"的顺序尝试比较，并在报告中声明基准分支假设。
- `代码仓库服务` 或 `代码仓库服务-tencent` 不可用但本地已有完整 diff：使用本地 `git diff` + `知识库` + specs + case index，并标记"源码调用链证据不足"。
- 两个 代码仓库服务 实例均不可用且没有本地完整 diff：停止筛选（无 diff）。
- `知识库` 不可用：只使用 代码仓库服务 源码事实，不影响核心判断。
- `spec_query` 无命中：尝试缩短关键词、换英文/页面名/组件名；仍无命中则标记 specs 缺口。
- `case_index_search` 无命中：回退数据库字段弱匹配与本地 `case.py` 关键词检索。
- 数据库不可用：回退本地 case 扫描，并标记候选池可能不完整。

## 质量门禁

输出前自检：

1. diff 完整度判定是否正确：完整 diff / 部分 diff / 无 diff。
2. 部分 diff 时是否标注了已覆盖组件和未覆盖组件。
3. 部分 diff 时是否输出了候选 domain，而不是正式 P0/P1/P2/Excluded。
4. 是否明确区分"本次 diff 可发现缺陷"与"任意历史 bug"。
5. 是否给每个入选 case / 候选 domain 写了命中原因。
6. 是否给排除集合写了排除准则与代表样例。
7. 是否说明小集合如何从 1000+ 条收敛。
8. 是否列出证据不足处和残余风险。
9. 是否在 global/unknown 影响面下拒绝过度压缩。
10. Phase 5 是否针对每个关键词分别查询，而不是只做一次 rebuild 后人工扫读大段输出。
11. Phase 4 候选池筛选是否有程序化过滤记录（筛选前后数量），而不是凭印象手动挑 case_id。
12. 若最终 P0+P1+P2 数量明显偏少（如 <10 或远低于用户预期），是否已重新扩大关键词/放宽 domain 后复核，并在残余风险中说明"候选池可能过窄"。
13. 目标页面/组件若无直接 UI 自动化覆盖（如小程序/Hippy 独立模块），是否输出了该 domain 下的完整候选集合，而不是直接收窄到个位数关联用例。
14. 完整 diff 场景是否已生成 JSON 用例列表文件并在回复中告知路径，JSON `cases` 是否与 Markdown 报告中的 P0/P1/(P2) 完全对应。
