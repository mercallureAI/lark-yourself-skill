# 飞书聊天记录导入指南

本指南介绍如何将飞书（Lark/Feishu）聊天记录导入 `yourself-skill`，作为生成自我 Skill 的原材料。

## 前置条件

1. 安装 lark-cli：
   ```bash
   npm install -g @larksuiteoapi/lark-cli
   ```

2. 完成授权：
   ```bash
   lark-cli auth login
   ```
   按提示在浏览器完成 OAuth 授权。

3. 安装 Python 依赖（如尚未安装）：
   ```bash
   pip install -r requirements.txt
   ```

---

## Step 1：获取你的 open_id

```bash
lark-cli auth status
```

输出中的 `userOpenId` 字段即为你的 `open_id`，格式为 `ou_xxxxxxxx`。

---

## Step 2：找到要导入的群聊 chat_id

```bash
lark-cli im +chat-search --member-ids "你的open_id" --page-size 20
```

输出示例：
```json
{
  "data": {
    "chats": [
      {
        "chat_id": "oc_736f0f5fe9e2e66b5928ebcd890b04ff",
        "name": "MercAll开发组"
      }
    ]
  }
}
```

记录你想导入的群聊的 `chat_id`。

---

## Step 3：创建配置文件

复制示例配置：
```bash
cp lark-import.example.json lark-import.json
```

编辑 `lark-import.json`：
```json
{
  "target_open_id": "ou_xxxxxxxx",
  "chats": [
    {"id": "oc_xxxxxxxx", "name": "工作群"},
    {"id": "oc_yyyyyyyy", "name": "朋友群"}
  ],
  "date_from": "2024-01-01",
  "date_to": "2026-04-04"
}
```

字段说明：
- `target_open_id`：你的 open_id（Step 1 获取）
- `chats`：要导入的群聊列表，可添加多个
- `date_from` / `date_to`：消息时间范围（ISO 8601 日期格式）

> `lark-import.json` 已加入 `.gitignore`，不会被提交到 git。

---

## Step 4：拉取消息

```bash
python tools/lark_parser.py \
  --action fetch \
  --config lark-import.json \
  --cache-dir /tmp/lark_cache
```

输出示例：
```
拉取 工作群 (oc_xxxxxxxx)... 共 2816 条，已缓存到 /tmp/lark_cache/oc_xxxxxxxx.json
拉取 朋友群 (oc_yyyyyyyy)... 共 543 条，已缓存到 /tmp/lark_cache/oc_yyyyyyyy.json
```

消息会分页全量拉取并缓存到本地，断网重跑会覆盖缓存。

---

## Step 5：分析消息

```bash
python tools/lark_parser.py \
  --action parse \
  --config lark-import.json \
  --cache-dir /tmp/lark_cache \
  --output /tmp/lark_analysis.txt
```

分析结果包含：
- 高频语气词
- 标点习惯
- 消息风格（短句连发 / 长段落）
- 消息样本（前 50 条）

---

## Step 6：在 /create-yourself 中使用

运行 `/create-yourself`，在 Step 2 选择 **[F] 飞书聊天记录**，按提示提供配置文件路径和缓存目录，Skill 会自动调用上述命令完成分析。

---

## 常见问题

**Q：`lark-cli` 命令找不到？**
Windows 用户确认 npm 全局目录在 PATH 中：`where lark-cli` 应返回路径。

**Q：拉取时提示权限不足？**
重新授权并确认包含 `im:message.group_msg:get_as_user` 权限：
```bash
lark-cli auth login
```

**Q：只想导入单聊（P2P）消息？**
将 `chats` 中的 `id` 替换为对方的 `open_id`，工具会自动识别为 P2P 会话。
