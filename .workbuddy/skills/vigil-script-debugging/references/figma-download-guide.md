# Figma 设计图下载指南

## 概述

从 Figma 平台下载指定 workflow 的设计截图，用于后续与实际截图对比。

> **⚠️ 核心铁律**：**必须使用 `via_curl=true` 模式**。`save_dir` 参数已知不可用，禁止尝试。

---

## 工具调用参数

### 必选参数

| 参数 | 类型 | 说明 | 示例 |
|------|------|------|------|
| `action` | string | 固定值 `"download"` | `"download"` |
| `workflow_id` | string | 用户输入的 workflow ID（wf- 开头）| `"wf-e16172a1"` |
| `via_curl` | bool | **⚠️ 强制为 `true`**，不要省略 | `true` |

### 可选参数

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `offset` | int | 0 | 分页偏移量（用于 has_more 时翻页）|
| `max_images` | int | 50 | 每次请求最大返回图片数 |

---

## 标准调用流程（3 步）

### Step 1: 调用 figma_auto_test 工具（via_curl=true 是唯一正确方式）

```json
{
  "serverName": "tencent-map-ai-test",
  "toolName": "figma_auto_test",
  "arguments": "{\"action\": \"download\", \"workflow_id\": \"wf-e16172a1\", \"via_curl\": true, \"max_images\": 50}"
}
```

### Step 2: 将返回的 curl_script 写入脚本文件

工具返回示例：

```json
{
  "code": 0,
  "message": "获取成功",
  "data": {
    "images": [
      {
        "filename": "3980_20312.png",
        "node_id": "3980:20312",
        "description": "首页热状态组",
        "type": "page"
      },
      // ... 更多图片
    ],
    "curl_script": "#!/bin/bash\ncurl -sS -o '3980_20312.png' 'https://...'\n...",
    "has_more": false,
    "total_count": 19,
    "suggested_script_filename": "figma_download_wf-e16172a1_0.sh"
  }
}
```

**操作**：将 `curl_script` 原样写入文件（建议用 `/tmp/figma_download_<wf-id>_N.sh`）：

```python
write_to_file(
    filePath="/tmp/figma_download_wf-e16172a1_0.sh",
    content="<返回的 curl_script 原样写入>"
)
```

### Step 3: 创建目标目录并执行脚本

```bash
# 创建保存目录
mkdir -p /tmp/wf-e16172a1

# 执行 curl 脚本下载所有图片到该目录
cd /tmp/wf-e16172a1 && bash /tmp/figma_download_wf-e16172a1_0.sh

# 验证下载结果
ls -la /tmp/wf-e16172a1/*.png
```

---

## 分页处理（has_more=true）

当返回的 `has_more=true` 时，说明还有更多图片未拉取。需要循环执行：

```text
第 1 次：offset=0   → 返回 images[0..49] + next_offset=50 + has_more=true
第 2 次：offset=50  → 返回 images[50..99] + next_offset=100 + has_more=false
...
直到 has_more=false 为止
```

**伪代码**：

```python
offset = 0
batch_index = 0
all_images = []

while True:
    # 调用工具
    result = figma_auto_test(
        action="download",
        workflow_id="wf-e16172a1",
        via_curl=True,
        offset=offset,
        max_images=50
    )
    
    data = result["data"]
    all_images.extend(data["images"])
    
    # 写入并执行 curl 脚本
    script_path = f"/tmp/figma_download_wf-e16172a1_{batch_index}.sh"
    write_to_file(filePath=script_path, content=data["curl_script"])
    execute_command(f"mkdir -p /tmp/wf-e16172a1 && cd /tmp/wf-e16172a1 && bash {script_path}")
    
    if not data["has_more"]:
        break
    
    offset = data["next_offset"]
    batch_index += 1

print(f"共下载 {len(all_images)} 张图片")
```

---

## 返回字段说明

### images[] 数组中每张图片的字段

| 字段 | 类型 | 说明 | 示例 |
|------|------|------|------|
| `filename` | string | 图片文件名（含 node_id）| `"3980_20312.png"` |
| `node_id` | string | **Figma 节点 ID**（上传时必须配对）| `"3980:20312"` |
| `description` | string | 图片描述（来自 Figma）| `"首页热状态组"` |
| `type` | string | 图片类型：`"page"` 或 `"component"` | `"page"` |

### 其他顶层字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `curl_script` | string | 完整的 shell 脚本内容（可直接写入文件执行）|
| `has_more` | bool | 是否有更多图片需要分页拉取 |
| `next_offset` | int | 下一批的 offset 值（仅 has_more=true 时有效）|
| `total_count` | int | 该 workflow 下总图片数 |
| `suggested_script_filename` | string | 推荐的脚本文件名 |

---

## node_id 解析规则

**重要**：上传截图时必须配对正确的 `node_id`，否则无法与 Figma 设计图关联。

**解析方法**：
- 从 `filename` 中提取：`3980_20312.png` → node_id = `3980:20312`
- 规则：取文件名中第一个 `_` 之前的部分作为前缀，第二个 `_` 之后的部分作为后缀，中间用 `:` 连接

```python
def parse_node_id_from_filename(filename):
    """从文件名解析 node_id.
    
    示例:
        3980_20312.png → 3980:20312
        3965_3352_xxx.png → 3965:3352
    """
    parts = filename.replace(".png", "").split("_")
    return f"{parts[0]}:{parts[1]}"
```

---

## 常见问题

### Q1: 为什么不能直接传 save_dir 参数？

**A**: 这是 MCP 工具的已知限制。`save_dir` 参数在当前版本不可用，会报错。**必须**使用 `via_curl=true` 模式。

### Q2: curl 脚本执行失败怎么办？

**A**: 可能原因：
1. **网络问题**：检查是否能访问 COS 域名（`<bucket>.cos.<region>.myqcloud.com`）
2. **签名过期**：curl_script 中的签名有时效性（通常 5 分钟内），过期需重新调用工具获取新脚本
3. **权限不足**：确保目录可写（建议使用 `/tmp/` 目录）

### Q3: 下载的图片格式是什么？

**A**: PNG 格式，分辨率通常为手机屏幕尺寸（如 1080x2340）。

### Q4: 如何判断一张图片是页面还是组件？

**A**: 参考主文档 §2.3.1 的判断依据：
- **页面**：接近全屏比例、包含完整 UI 结构
- **组件**：局部区域、仅显示某个区块或特定状态

---

*最后更新：2026-08-25*
