# account-pool-guide.md

> 账号池补充流程指南：当用例需要 `set_up` 引入接口准备数据 / `lifecycle` 的 `data_inject` 等方法时，必须先在 `account_pool.yaml` 中配置当前设备的有效 `user_id` 和 `login_ssid`。**本指南说明如何通过 CLS 日志反查这两个凭证并完成配置**。

---

## 1. 适用场景

本流程在以下场景**必须**使用：

| 场景 | 触发条件 | 关联方法 |
|------|----------|----------|
| **接口数据注入** | 用例需要预置收藏/出行计划/家地址/公司地址/路线收藏等数据，通过 HTTP API 写入而非 UI 操作 | `lifecycle.setup` + `data_inject.seed_favorites` / `seed_plan` / `seed_home_company` / `seed_route_favorites` 等 |
| **登录态依赖** | `CASE_META.preconditions` 含「已登录被测应用账号」，且用例需要带登录态调用后端接口 | `lifecycle.assert_logged_in` + `data_inject._get_login_ssid_for_ctx` |
| **新设备接入** | 新设备首次跑需要 data_inject 的用例，`account_pool.yaml` 中尚无该设备的账号条目 | 手动补充 yaml 条目 |
| **凭证过期刷新** | 已有设备的 `login_ssid` 过期（接口注入返回 401/未登录），需重新获取有效 ssid | 替换 yaml 中对应条目的 ssid |

> **核心判断**：用例 `run()` 中出现 `from outputs.orchestration.fixtures.data_inject import ...` 或 `seed_xxx(ctx, ...)` 调用时，**必然**依赖 `account_pool.yaml` 中当前设备的 `user_id` + `login_ssid`。若缺失或过期，data_inject 会抛 `RuntimeError`。

---

## 2. account_pool.yaml 结构

**文件位置**：`outputs/orchestration/account_pool.yaml`（明文，含 ssid 凭证，**不入库**，已加 `.gitignore`）

### 2.1 字段说明

| 字段 | 必填 | 说明 |
|------|------|------|
| `device_id` | 二选一 | adb serial（`adb devices` 输出的序列号），如 `cej7tsvkucwoy9pj` |
| `deviceid36` | 二选一 | 设备唯一标识 DEVICE36（与 device_id 等价，用于区分设备） |
| `cloud_device_id` | 否 | 云真机 环境纯数字设备 ID（如 `30983`）；云真机 下 adb serial 为 `127.0.0.1:xxxx`，无法直接匹配，需用此字段 |
| `deviceid` | 否 | 设备唯一标识 DEVICE（补充指纹信息） |
| `user_id` | **是** | 被测应用账号 user_id（用于 API 注入） |
| `login_ssid` | **是** | 登录态 ssid（API 签名用；同时也是 UI 登录成功后持久化的 session 标识） |
| `display_name` | 否 | 备注，便于人工识别 |
| `mock_location_city` | 否 | 该设备默认模拟定位城市（默认「北京」） |
| `status` | 否 | 账号状态（`active`=可用 / `offline`=下线），默认 `active` |

### 2.2 设备匹配优先级

`data_inject._get_account_for_ctx(ctx)` 按以下顺序匹配账号：

```
1. driver.stable_device_id (云真机 环境纯数字 ID)
   → 按 yaml 中 cloud_device_id 字段匹配 (get_account_by_cloud_device_id)
2. driver.serial / driver.device_id
   → 按 yaml 中 device_id 字段匹配 (get_account)
3. 环境变量 VIGIL_ACCOUNT_<DEVICE_ID>=user_id:ssid（最高优先级覆盖）
```

> **云真机 环境注意**：云真机 下 adb serial 为 `127.0.0.1:xxxx`，无法匹配 yaml 中的 `device_id="云真机:android:30983"`。必须通过 `run_case --static-device-id 30983` 传入 cloud_device_id，data_inject 才能正确匹配。

### 2.3 YAML 条目示例

```yaml
accounts:
  # 本地真机
  - device_id: "cej7tsvkucwoy9pj"
    user_id: "<ID>"
    login_ssid: "<HEX>"
    display_name: "redmi-k50 主力机"
    mock_location_city: "北京"
    status: "active"

  # 云真机（云真机）
  - device_id: "云真机:android:30983"
    cloud_device_id: "30983"
    deviceid36: "<HEX>"
    user_id: "<ID>"
    login_ssid: "<HEX>"
    display_name: "云真机:android:30983 vivo S9"
    status: "active"

  # 仅用 deviceid36 标识（无 adb serial）
  - deviceid36: "<HEX>"
    user_id: "<ID>"
    login_ssid: "<HEX>"
    display_name: "DEV-<ID>"
    status: "active"
```

---

## 3. 通过 CLS 日志反查 user_id 和 login_ssid

### 3.1 原理

被测应用 App 请求网关（`mmapgw.map.qq.com` / `mmapgwh.map.qq.com`）时，HTTP Header 中携带登录态凭证：

- `X-App-Userid`：用户 ID
- `X-App-Ssid`：登录态 session ID

这些 Header 记录在网关的 CLS 日志（`atta_cls_topic_*_mmapgwserver`）的 `audit_req_headers` 字段中。通过设备的 `deviceid36` 可以检索到该设备的请求日志，从而提取登录凭证。

### 3.2 前置条件

1. 设备已安装被测应用 App 并**已登录**账号
2. 设备已联网并**产生过网关请求**（打开 App 搜索/导航/查公交等操作即可触发）
3. 知道设备的 `deviceid36`（见 §3.3 获取方式）

### 3.3 获取设备的 deviceid36

**方式一：从已有 account_pool.yaml 查找**

若设备已在 yaml 中注册（可能 user_id/login_ssid 过期或为空），直接读取其 `deviceid36` 字段。

**方式二：从 App 内部日志/缓存获取**

```bash
# 通过 adb 读取设备上的 deviceid36（需设备已连接）
adb shell "cat /sdcard/Android/data/com.tencent.map/files/deviceid/deviceid6" 2>/dev/null
# 或从 logcat 过滤
adb logcat -d | grep -i "deviceid36" | head -5
```

**方式三：从历史 CLS 日志反查**

若不确定 deviceid36，可通过设备 IP、机型等其他维度在 CLS 日志中检索，找到对应的 deviceid36。

### 3.4 CLS 日志查询流程（MCP mars_log）

#### Step 1：调用 CLS 日志搜索

使用 `mars_log` MCP 工具的 `cls_log_search_duration_plugin` 或 `cls_log_search_normal_plugin`：

```text
# MCP 工具参数
toolName: cls_log_search_duration_plugin
arguments:
  topicId: "e9d250c3-85f2-4751-b195-fccf71dac224"   # mmapgwserver 日志主题
  region: "ap-guangzhou"                              # 日志地域
  duration: 10080                                     # 7天（单位分钟）
  query: 'deviceid36:"<设备deviceid36>" AND NOT path:"/"'   # 检索该设备的非首页请求
```

**查询语句说明**：

| 参数 | 值 | 说明 |
|------|-----|------|
| `topicId` | `e9d250c3-85f2-4751-b195-fccf71dac224` | 网关日志主题 ID |
| `region` | `ap-guangzhou` | 日志所在地域 |
| `duration` | `10080`（7天） | 搜索近 7 天日志 |
| `query` | `deviceid36:"xxx" AND NOT path:"/"` | 按设备 deviceid36 过滤，排除 `path="/"` 的上报类请求（如 `CMD_REPORT_LOCATION`，走 mapsso/JCE 协议，audit_req_headers 中不含登录 Header） |

> **为什么排除 `path="/"`**：`path="/"` 的请求是 JCE 协议的位置上报（`CMD_REPORT_LOCATION`），走 `mapsso` 协议，其 `audit_req_headers` 中**不含** `X-App-Ssid` 和 `X-App-Userid`。只有 `path` 非 `/` 的 `fasthttp` 请求才携带完整登录 Header。

#### Step 2：从返回结果中提取凭证

日志返回的 `LogJson` 字段中包含 `audit_req_headers`（JSON 字符串），解析后提取以下两个字段：

```python
# audit_req_headers 结构（JSON 字符串，需解析）
{
    "X-App-Ssid": "<HEX>",   # ← 提取此值
    "X-App-Userid": "<ID>",                            # ← 提取此值
    "X-App-Deviceid36": "<HEX>",
    "X-App-Channel": "TencentMobileMapAndroid",
    "X-App-Version": "11.4.1.9998",
    ...
}
```

> **一致性校验**：同一设备在近 7 天的非 `/` 请求中，`X-App-Ssid` 和 `X-App-Userid` 应**完全一致**（同一登录态）。若发现不一致，说明设备期间切换过账号，取**最近一次**请求的值。

#### Step 3：写入 account_pool.yaml

```yaml
accounts:
  - deviceid36: "<HEX>"
    user_id: "<ID>"                                    # ← X-App-Userid
    login_ssid: "<HEX>"            # ← X-App-Ssid
    display_name: "新设备-<ID>"
    status: "active"
```

### 3.5 完整实操示例

以 `deviceid36=<HEX>` 为例：

```
Step 1: 调用 CLS 搜索
  cls_log_search_duration_plugin(
    topicId="e9d250c3-85f2-4751-b195-fccf71dac224",
    region="ap-guangzhou",
    duration=10080,
    query='deviceid36:"<HEX>" AND NOT path:"/"'
  )

Step 2: 返回 5 条日志，其中 4 条 path 非 "/"：
  ┌─────────────────────┬──────────────────────────────────┬──────────────────────┐
  │ 时间                │ path                             │ X-App-Ssid      │
  ├─────────────────────┼──────────────────────────────────┼──────────────────────┤
  │ 2026-07-21 22:34:30 │ /basemap/mobile/unimap_rtt/...   │ 57aa3748...a12369    │
  │ 2026-07-21 22:34:06 │ /basemap/mobile/unimap_tile/...  │ 57aa3748...a12369    │
  │ 2026-07-21 22:34:06 │ /basemap/mobile/unimap_tile/...  │ 57aa3748...a12369    │
  │ 2026-07-21 22:33:30 │ /basemap/mobile/unimap_rtt/...   │ 57aa3748...a12369    │
  └─────────────────────┴──────────────────────────────────┴──────────────────────┘
  所有非 "/" 请求的 X-App-Ssid 一致 → X-App-Userid=<ID>

Step 3: 写入 account_pool.yaml
  - deviceid36: "<HEX>"
    user_id: "<ID>"
    login_ssid: "<HEX>"
    display_name: "新设备-<ID>"
    status: "active"
```

---

## 4. 与 data_inject / lifecycle 的联动

### 4.1 data_inject 如何消费 account_pool

```
case.py run()
  │
  ├─ lifecycle.setup(ctx, LOCATOR_STRATEGY_SUMMARY)
  │
  ├─ seed_favorites(ctx, count=5)
  │     │
  │     └─ data_inject._get_account_for_ctx(ctx)
  │           │
  │           ├─ driver.stable_device_id? → get_account_by_cloud_device_id()
  │           └─ driver.serial            → get_account()
  │                                         │
  │                                         └─ account_pool.yaml 查找
  │                                              ├─ user_id     → API 请求体
  │                                              └─ login_ssid  → API 签名 Header
  │
  └─ cleanup_user_data(ctx, domains=["favorites"])  ← finally 中清理
```

### 4.2 模式 B 用例模板（需注入前置数据）

当用例需要 data_inject 时，`run()` 必须采用**模式 B**（见 SKILL.md §4.6.2，⚠️ VIGIL-LINT-021 强制 try/finally 结构）：

```python
from outputs.test_cases._common import lifecycle
from outputs.orchestration.fixtures.data_inject import (
    seed_favorites, cleanup_user_data,
    seed_home_company, delete_home_company,
    seed_route_favorites, cleanup_route_favorites,
)

def case_setup(ctx):
    """用例前置: 注入数据（依赖 account_pool.yaml 中的 user_id + login_ssid）."""
    lifecycle.setup(ctx, LOCATOR_STRATEGY_SUMMARY)
    seed_favorites(ctx, count=5)
    seed_home_company(
        ctx,
        home_poi={"lat": 39.994, "lng": 116.317, "name": "家", "addr": "xxx", "uid": ""},
        company_poi={"lat": 39.909, "lng": 116.461, "name": "公司", "addr": "xxx", "uid": ""},
        restart_app=True,
    )

def case_teardown(ctx):
    """用例清理: 数据清理 + 状态归位（finally 确保必定执行）."""
    cleanup_user_data(ctx, domains=["favorites"])
    delete_home_company(ctx, home=True, company=True)
    lifecycle.teardown(ctx, back_to_home=True)

def run(ctx):
    try:
        case_setup(ctx)
        _step1_xxx(ctx)
        _step2_xxx(ctx)
    finally:
        case_teardown(ctx)
```

> **⚠️ 前提检查**：若 `account_pool.yaml` 中当前设备的 `user_id` 或 `login_ssid` 为空/过期，`seed_xxx()` 会抛 `RuntimeError`，用例直接 FAIL。**编写 data_inject 类用例前，必须先确认 account_pool.yaml 已正确配置。**

### 4.3 data_inject 全量 Hook 速查（与 account_pool 联动）

| Hook | 作用 | 依赖的 account_pool 字段 | 对应 cleanup |
|------|------|--------------------------|-------------|
| `seed_favorites(ctx, count=5)` | 注入 N 个收藏地点 | `user_id` + `login_ssid` | `cleanup_user_data(ctx, domains=["favorites"])` |
| `seed_plan(ctx, plan_name=None)` | 创建出行计划 | `user_id` + `login_ssid` | `cleanup_plans(ctx)` |
| `query_plans_for_ctx(ctx)` | 查询计划列表 | `user_id` + `login_ssid` | — |
| `seed_home_company(ctx, home_poi=..., restart_app=False)` | 注入家/公司地址 | `user_id` + `login_ssid` | `delete_home_company(ctx, home=True, company=True)` |
| `get_home(ctx)` / `get_company(ctx)` | 查询家/公司地址 | `user_id` + `login_ssid` | — |
| `seed_route_favorites(ctx, mode="car", count=3)` | 注入路线收藏（云同步 /206） | `user_id` + `login_ssid` | `cleanup_route_favorites(ctx)` |
| `seed_route_favorite_flow(ctx, start=..., dest=...)` | 端到端注入路线收藏 | `user_id` + `login_ssid` | `cleanup_route_favorite_flow(ctx)` |
| `calc_route(ctx, start=..., dest=...)` | 仅算路，结果存 ctx | `user_id` + `login_ssid` | — |

---

## 5. 常见问题排查

### 5.1 data_inject 抛 "未找到 device_id 的账号配置"

```
RuntimeError: account_pool: 未找到 device_id='cej7tsvkucwoy9pj' 的账号配置。
```

**原因**：`account_pool.yaml` 中没有该 `device_id` 的条目。

**解决**：
1. 确认设备的 `deviceid36`（见 §3.3）
2. 按 §3.4 流程通过 CLS 日志获取 `user_id` + `login_ssid`
3. 在 `account_pool.yaml` 的 `accounts:` 下追加条目

### 5.2 data_inject 注入接口返回 401/未登录

**原因**：`login_ssid` 已过期（登录态有效期有限，通常数天~数周）。

**解决**：
1. 确保设备上被测应用 App **仍处于登录状态**（若已退出需重新登录）
2. App 打开后操作一下（搜索/导航）触发新的网关请求
3. 按 §3.4 重新查询 CLS 日志获取**最新**的 `X-App-Ssid`
4. 更新 `account_pool.yaml` 中对应条目的 `login_ssid`

### 5.3 云真机 环境匹配失败

```
RuntimeError: account_pool: 未找到 device_id='127.0.0.1:12345' 的账号配置。
```

**原因**：云真机 下 adb serial 为 `127.0.0.1:xxxx`，与 yaml 中的 `device_id="云真机:android:30983"` 不匹配。

**解决**：
- 方式一：`run_case.py` 传入 `--static-device-id 30983`（纯数字 cloud_device_id），data_inject 按 `cloud_device_id` 字段匹配
- 方式二：在 yaml 条目中确保 `cloud_device_id` 字段已填写

### 5.4 CLS 查询返回的日志中无 X-App-Ssid

**原因**：可能只查到了 `path="/"` 的请求（JCE 协议上报，不含登录 Header）。

**解决**：确认查询语句中包含 `AND NOT path:"/"`，过滤掉 JCE 上报类请求。

---

## 6. 安全注意事项

1. **`account_pool.yaml` 不入库**：文件含 `login_ssid` 凭证，已加入 `.gitignore`，禁止提交到代码仓库
2. **凭证时效性**：`login_ssid` 有有效期，长期不用的设备需重新获取
3. **生产环境**：可改用环境变量覆盖（`VIGIL_ACCOUNT_<DEVICE_ID>=user_id:login_ssid`）或七彩石配置中心管理凭证
4. **CLS 日志权限**：查询 CLS 日志需有 `mars_log` MCP 工具的访问权限
