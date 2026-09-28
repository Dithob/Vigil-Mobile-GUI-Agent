# Figma 截图上传指南

## 概述

将实际截图上传到 Figma 平台，与设计图配对完成走查对比。

> **⚠️ 核心铁律**：**必须使用 "3步走" 流程**。
> `image_path` 和 `image_data` 参数已知不可用或受限，禁止直接使用。

---

## "3步走" 上传流程（强制）

```
Step 1: get_upload_url → 获取预签名 COS PUT URL
           ↓
Step 2: curl PUT → 直传图片到 COS（内网）/ base64（外网备用）
           ↓
Step 3: upload(cos_url) → 完成落库 + 与 Figma 节点配对
```

---

## Step 1: 获取预签名 COS 上传 URL

### 工具调用

```json
{
  "serverName": "tencent-map-ai-test",
  "toolName": "figma_auto_test",
  "arguments": "{\"action\": \"get_upload_url\", \"workflow_id\": \"wf-e16172a1\", \"filename\": \"3965_3352_actual.png\"}"
}
```

### 参数说明

| 参数 | 类型 | 必选 | 说明 |
|------|------|------|------|
| `action` | string | ✅ | 固定值 `"get_upload_url"` |
| `workflow_id` | string | ✅ | workflow ID |
| `filename` | string | ✅ | 要上传的文件名（建议格式：`<node_id>_actual.png`）|

### 返回示例

```json
{
  "code": 0,
  "message": "获取成功",
  "data": {
    "put_url": "http://<bucket>.cos-internal.<region>.myqcloud.com/design-reviews/ui-test/wf-e16172a1/3965_3352_actual.png?q-sign-algorithm=sha1&...",
    "cos_url": "https://<bucket>.cos.<region>.myqcloud.com/design-reviews/ui-test/wf-e16172a1/3965_3352_actual.png",
    "key": "design-reviews/ui-test/wf-e16172a1/3965_3352_actual.png",
    "expires_in": 300
  }
}
```

### 关键字段说明

| 字段 | 说明 | 用途 |
|------|------|------|
| `put_url` | 预签名的 COS PUT URL（含签名参数）| 用于 Step 2 直传文件 |
| `cos_url` | 公网可访问的 COS URL | 用于 Step 3 落库 |
| `key` | COS 对象键 | 内部记录用 |
| `expires_in` | 签名有效期（秒）| 通常 300 秒（5 分钟），过期需重新获取 |

---

## Step 2: 直传 COS

### 方案 A: curl PUT（内网环境首选）

**适用场景**：
- CI/内网机器
- 办公网但能访问内网域名
- 图片较大（> 500KB）

**执行命令**：

```bash
curl -X PUT \
  --upload-file /tmp/wf-e16172a1-shots/3965_3352_actual.png \
  '<从 Step 1 返回的 put_url>' \
  -o /tmp/wf-e16172a1/upload_3965_3352.log \
  -w "\nHTTP_CODE:%{http_code}\nTIME_TOTAL:%{time_total}s\nSIZE_UPLOAD:%{size_upload}B\n" \
  2>&1
```

**判断标准**：

| HTTP Code | 含义 | 下一步 |
|-----------|------|--------|
| **200 OK** | 上传成功 | 继续 Step 3 |
| **403 Forbidden** | 外网限制或签名错误 | 切换方案 B 或检查网络环境 |
| **400 Bad Request** | 文件名不匹配或参数错误 | 检查 filename 是否一致 |

**验证命令**：

```bash
# 检查返回的 HTTP code
cat /tmp/wf-e16172a1/upload_3965_3352.log | grep HTTP_CODE
# 应输出: HTTP_CODE:200
```

### 方案 B: base64 上传（外网 办公网备用）

> **⚠️ 重要**：当 `put_url` 是 `cos-internal` 域名时，办公网直连会 403，必须走此方案。

**适用场景**：
- 办公网（无法访问 cos-internal 域名）
- 图片较小（< 500KB）
- 快速测试

**操作步骤**：

```python
import base64

# 读取图片并编码为 base64
with open("/tmp/wf-e16172a1-shots/3965_3352_actual.png", "rb") as f:
    image_data = base64.b64encode(f.read()).decode()

# 调用 MCP 工具（服务端走内网上传 + 落库一步完成）
figma_auto_test(
    action="upload",
    workflow_id="wf-e16172a1",
    screenshots=[{
        "image_data": image_data,       # base64 编码的图片数据
        "filename": "3965_3352_actual.png",
        "node_id": "3965:3352"
    }]
)
# ⚠️ 方案 B 成功后直接结束，不需要再执行 Step 3
```

**注意事项**：
- base64 编码后体积会增大约 33%，2MB 图片 → 约 2.7MB 字符串
- MCP 工具可能有请求体大小限制，超大图片建议用方案 A
- 方案 B 的 `upload` 调用会同时完成上传和落库

---

## Step 3: 落库（仅方案 A 需要）

> **仅当方案 A（curl PUT）返回 HTTP 200 时才需要此步**。

### 工具调用

```json
{
  "serverName": "tencent-map-ai-test",
  "toolName": "figma_auto_test",
  "arguments": "{\"action\": \"upload\", \"workflow_id\": \"wf-e16172a1\", \"screenshots\": [{\"url\": \"https://<bucket>.cos.<region>.myqcloud.com/design-reviews/ui-test/wf-e16172a1/3965_3352_actual.png\", \"filename\": \"3965_3352_actual.png\", \"node_id\": \"3965:3352\"}]}"
}
```

### 参数说明

| 参数 | 类型 | 必选 | 说明 |
|------|------|------|------|
| `action` | string | ✅ | 固定值 `"upload"` |
| `workflow_id` | string | ✅ | workflow ID |
| `screenshots` | array | ✅ | 要上传的截图列表（支持批量）|

#### screenshots[] 数组元素字段

| 字段 | 类型 | 必选 | 说明 |
|------|------|------|------|
| `url` | string | ✅ | **Step 2 上传后的公网 COS URL**（来自 Step 1 的 `cos_url`）|
| `filename` | string | ✅ | 文件名 |
| `node_id` | string | ✅ | 配对的 Figma 节点 ID（来自下载时的解析）|

### 返回示例

```json
{
  "code": 0,
  "message": "截图上传完成，尚未启动 AI 走查",
  "data": {
    "uploaded_count": 1,
    "total_count": 1,
    "status": "pending"
  }
}
```

---

## 批量上传流程

当有多张截图需要上传时，可以批量处理：

### 方式 1: 逐张上传（推荐，可控性高）

```python
screenshots_to_upload = [
    {"path": "/tmp/wf-e16172a1-shots/3965_3352_actual.png", "node_id": "3965:3352"},
    {"path": "/tmp/wf-e16172a1-shots/3975_13184_actual.png", "node_id": "3975:13184"},
    # ... 更多截图
]

success_count = 0
fail_count = 0

for item in screenshots_to_upload:
    try:
        # Step 1: 获取预签名 URL
        url_result = figma_auto_test(
            action="get_upload_url",
            workflow_id="wf-e16172a1",
            filename=f"{item['node_id'].replace(':', '_')}_actual.png"
        )
        
        # Step 2: curl PUT 上传
        execute_command(
            f"curl -X PUT --upload-file {item['path']} '{url_result['data']['put_url']}' "
            f"-w 'HTTP_CODE:%{{http_code}}'"
        )
        
        # Step 3: 落库
        figma_auto_test(
            action="upload",
            workflow_id="wf-e16172a1",
            screenshots=[{
                "url": url_result["data"]["cos_url"],
                "filename": f"{item['node_id'].replace(':', '_')}_actual.png",
                "node_id": item["node_id"]
            }]
        )
        
        success_count += 1
        print(f"✓ {item['node_id']} 上传成功")
    
    except Exception as e:
        fail_count += 1
        print(f"✗ {item['node_id']} 上传失败: {e}")

print(f"\n上传完成: 成功 {success_count}, 失败 {fail_count}")
```

### 方式 2: 批量落库（减少 MCP 调用次数）

如果所有图片都已通过 Step 2 上传到 COS，可以在一次 `upload` 调用中批量落库：

```json
{
  "action": "upload",
  "workflow_id": "wf-e16172a1",
  "screenshots": [
    {"url": "<cos_url_1>", "filename": "3965_3352_actual.png", "node_id": "3965:3352"},
    {"url": "<cos_url_2>", "filename": "3975_13184_actual.png", "node_id": "3975:13184"},
    // ... 更多
  ]
}
```

---

## node_id 配对规则

**核心原则**：每张实际截图必须与一张 Figma 设计图通过 `node_id` 配对。

### 解析方法

从 Phase 1 下载时的 `images[].node_id` 字段获取：

```python
# 下载时保存的映射关系
node_id_map = {
    "3965_3352_actual.png": "3965:3352",   # 来自 images[0].node_id
    "3975_13184_actual.png": "3975:13184",   # 来自 images[1].node_id
    # ...
}

# 上传时使用
for actual_path in glob.glob("/tmp/wf-e16172a1-shots/*_actual.png"):
    filename = os.path.basename(actual_path)
    prefix = filename.split("_actual")[0]
    node_id = node_id_map.get(filename, parse_node_id_from_filename(prefix))
```

### 错误配对的后果

| 错误类型 | 后果 |
|---------|------|
| node_id 不存在 | 上传失败，报错 "node not found" |
| node_id 与设计图不匹配 | 截图会关联到错误的设计节点，导致走查对比混乱 |
| 缺少 node_id | 无法完成配对，截图无法在 Figma 中展示 |

---

## 上传决策速查表

| 场景 | 推荐方案 | 步骤数 | 适用条件 |
|------|---------|--------|---------|
| **CI / 内网环境** | 方案 A（curl PUT） | 3 步 | 能访问 cos-internal 域名 |
| **办公网（外网）** | 方案 B（base64） | 1 步（合并 Step 2+3）| 无法访问 cos-internal |
| **图片 < 500KB** | 均可 | - | 方案 B 更简单快捷 |
| **图片 > 2MB** | 方案 A（curl PUT） | 3 步 | 避免 base64 内存溢出 |
| **批量上传 >10 张** | 方案 A + 批量落库 | 3 步 + 减少 MCP 调用 | 效率更高 |

---

## 常见问题

### Q1: 为什么不能直接传 image_path 或 image_data？

**A**: 这是 MCP 工具的已知限制：
- `image_path` 参数不可用（工具不支持本地路径直传）
- `image_data` 参数受请求体大小限制（通常 < 5MB），且 base64 编码后体积增大 33%

**必须**使用 "3步走" 流程绕过这些限制。

### Q2: curl PUT 返回 403 怎么办？

**A**: 可能原因及解决方案：

| 原因 | 解决方案 |
|------|----------|
| 使用了 cos-internal 域名但在外网 | 切换方案 B（base64）|
| 签名已过期（超过 300 秒）| 重新调用 Step 1 获取新签名 |
| filename 不匹配 | 确保 Step 1 和 Step 2 的 filename 一致 |
| COS 权限不足 | 联系运维确认 bucket 写权限 |

### Q3: 如何判断应该用方案 A 还是方案 B？

**A**: 简单判断方法：

```bash
# 测试是否能访问 cos-internal 域名
curl -I http://<bucket>.cos-internal.<region>.myqcloud.com/

# 如果返回 403 → 使用方案 B
# 如果能连接 → 使用方案 A
```

### Q4: 上传后如何验证是否成功？

**A**: 
1. **Step 3 返回值**：检查 `uploaded_count` 是否等于预期数量
2. **COS URL 可访问性**：浏览器打开 `cos_url` 确认图片可查看
3. **Figma 平台**：登录 Figma 查看 workflow 页面是否显示对比视图

### Q5: 可以重复上传同一张图片吗？

**A**: 可以。后续上传会覆盖前一次的同名文件（基于 node_id 配对）。适用于修正截图后重新上传。

### Q6: 上传的图片有大小限制吗？

**A**: 
- **COS 单文件限制**：通常 5GB（远超手机截图需求）
- **base64 方案限制**：MCP 请求体建议 < 5MB（对应原图约 3.7MB）
- **建议**：手机截图通常 1-3MB，两种方案均可正常工作

---

*最后更新：2026-08-25*
