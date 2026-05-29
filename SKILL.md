---
name: session-recorder
description: 实时完整记录当前 session 对话，导出为 Markdown 文件保存，支持列表/搜索/调用历史记录。当用户说「开始记录」「停止记录」「完整记录」「列出记录」「搜索记录」「调用记录」等词时使用此 skill。
---

# Session Recorder（会话记录器）

实时记录 Nanobot/AI 助手对话并导出为 Markdown 文件，方便随时调用回顾。

## 触发时机

用户使用以下任一自然中文短语时触发：

- `完整记录` / `完整记录这个 session` / `把这个 session 全部记录下来` / `全程记录当前对话`
- `开始记录` / `从现在开始记录` / `帮我开始记录这段对话` / `接下来这段帮我记录`
- `停止记录` / `先停掉记录` / `这段记录到这里` / `停止保存这段对话`
- `停止完整记录` / `关闭完整记录` / `不用再完整记录了`
- `列出记录` / `有哪些对话记录`
- `搜索记录 <关键词>`
- `调用记录 <ID或关键词>`

## 快速参考：命令映射

| 用户短语 | 内部操作 |
|---------|---------|
| 完整记录 | 启动完整 live watch，从 session 第一条消息开始导出，新 session 开启时自动停止归档 |
| 开始记录 | 启动部分 live watch，`--after-marker "开始记录"`，排除之前内容 |
| 停止记录 | 停止部分记录 watcher，finalize-latest 重命名归档，对话照常继续 |
| 停止完整记录 | 停止完整记录 watcher，finalize-latest 重命名归档 |
| 列出记录 | 运行 list 命令，展示归档列表 |
| 搜索记录 关键词 | 运行 search，返回匹配的归档 ID 和摘要 |
| 调用记录 ID或名称 | 运行 show，展示指定归档内容 |

## 前置条件

使用本 skill 前，需确认以下路径可用。若当前环境为 nanobot：

- 工作区根目录：`$NANOBOT_WORKSPACE`（通常为 `/root/.nanobot/workspace` 或 `~/.nanobot/workspace`）
- Session 日志目录：`${NANOBOT_WORKSPACE}/sessions/`
- 记录输出目录：`${NANOBOT_WORKSPACE}/session-records/`

当前 session 的 channel 和 chat_id 可从运行时上下文获取（如 `telegram` 和 `7032071973`）。

## 工具和文件路径

- 记录脚本：本 skill 目录下的 `scripts/export_session_md.py`
- 记录根目录：`${NANOBOT_WORKSPACE}/session-records/`
- 索引文件：`${NANOBOT_WORKSPACE}/session-records/index.jsonl`
- Session 源日志：`${NANOBOT_WORKSPACE}/sessions/{channel}_{chat_id}.jsonl`

以下命令中，`$SKILL_DIR` 指向本 skill 的根目录（SKILL.md 所在目录），`$WS` = `$NANOBOT_WORKSPACE`，`$CH` = channel，`$CID` = chat_id。执行时将变量替换为实际值。

导出前请确认 session JSONL 存在。若不确定，列出 `${NANOBOT_WORKSPACE}/sessions/` 并选择匹配或最近更新的 session 日志。

## 详细命令

### 开始记录（部分记录）

```bash
mkdir -p ${NANOBOT_WORKSPACE}/tmp ${NANOBOT_WORKSPACE}/session-records/${CH}/${CID}
nohup python3 ${SKILL_DIR}/scripts/export_session_md.py export \
  --session ${NANOBOT_WORKSPACE}/sessions/${CH}_${CID}.jsonl \
  --out-dir ${NANOBOT_WORKSPACE}/session-records \
  --title "开始记录后的对话" \
  --after-marker "开始记录" \
  --watch --live-name --record-kind partial --interval 5 \
  > ${NANOBOT_WORKSPACE}/tmp/session-recorder-${CH}_${CID}-partial.log 2>&1 &
echo $! > ${NANOBOT_WORKSPACE}/tmp/session-recorder-${CH}_${CID}-partial.pid
```

### 停止记录

```bash
pidfile=${NANOBOT_WORKSPACE}/tmp/session-recorder-${CH}_${CID}-partial.pid
if [ -f "$pidfile" ]; then
  pid=$(cat "$pidfile")
  kill "$pid" 2>/dev/null || true
  rm -f "$pidfile"
fi
python3 ${SKILL_DIR}/scripts/export_session_md.py finalize-latest \
  --out-dir ${NANOBOT_WORKSPACE}/session-records \
  --record-kind partial \
  --channel ${CH} \
  --chat-id ${CID}
```

### 完整记录

行为：记录当前 session 的**全部**对话，从第一条消息开始，包括命令之前和之后的所有对话，直至开启新 session 时自动停止并归档。

不使用固定文件名。每次完整记录使用唯一的 live 文件名，记录结束时根据内容中心思想重命名。**不使用 `--full-from-marker`。**

```bash
mkdir -p ${NANOBOT_WORKSPACE}/tmp ${NANOBOT_WORKSPACE}/session-records/${CH}/${CID}
pidfile=${NANOBOT_WORKSPACE}/tmp/session-recorder-${CH}_${CID}-full.pid
logfile=${NANOBOT_WORKSPACE}/tmp/session-recorder-${CH}_${CID}-full.log
if [ -f "$pidfile" ] && kill -0 "$(cat "$pidfile")" 2>/dev/null; then
  echo "already_running pid=$(cat "$pidfile")"
else
  nohup python3 ${SKILL_DIR}/scripts/export_session_md.py export \
    --session ${NANOBOT_WORKSPACE}/sessions/${CH}_${CID}.jsonl \
    --out-dir ${NANOBOT_WORKSPACE}/session-records \
    --title "完整记录：当前Session" \
    --watch --live-name --record-kind full --stop-on-rollover --finalize-on-exit --interval 5 > "$logfile" 2>&1 &
  echo $! > "$pidfile"
fi
```

### 停止完整记录

```bash
pidfile=${NANOBOT_WORKSPACE}/tmp/session-recorder-${CH}_${CID}-full.pid
if [ -f "$pidfile" ]; then
  kill $(cat "$pidfile") 2>/dev/null || true
  rm -f "$pidfile"
fi
python3 ${SKILL_DIR}/scripts/export_session_md.py finalize-latest \
  --out-dir ${NANOBOT_WORKSPACE}/session-records \
  --record-kind full \
  --channel ${CH} \
  --chat-id ${CID}
```

### 列表 / 搜索 / 调用记录

```bash
# 列出所有记录
python3 ${SKILL_DIR}/scripts/export_session_md.py list --out-dir ${NANOBOT_WORKSPACE}/session-records

# 按频道过滤
python3 ${SKILL_DIR}/scripts/export_session_md.py list --channel ${CH} --chat-id ${CID}

# 搜索
python3 ${SKILL_DIR}/scripts/export_session_md.py search "关键词" --out-dir ${NANOBOT_WORKSPACE}/session-records

# 显示记录内容
python3 ${SKILL_DIR}/scripts/export_session_md.py show "记录ID或路径" --out-dir ${NANOBOT_WORKSPACE}/session-records --lines 120
```

## 安全规则

1. 识别当前活跃的 Nanobot session JSONL（通常为 Telegram session log）。
2. 始终使用 `session-recorder` 脚本，不要手动生成 Markdown。
3. **绝不使用固定 live 文件名**（如 `full-session-live.md`）；唯一文件名防止覆盖和隐藏旧记录。
4. 完整记录使用 `--watch --live-name --record-kind full --stop-on-rollover --finalize-on-exit`。
5. 部分记录从 `"开始记录"` 标记开始，在 `"停止记录"` 时停止 watcher。
6. 记录完成后使用 `finalize` 或 `finalize-latest` 按内容中心思想重命名并更新 `index.jsonl`。
7. 最终文件名格式：`YYYYMMDD-HHMMSS_{full|partial}_{central-idea}.md`，冲突时加数字后缀。
8. 通过脚本命令保持 `index.jsonl` 一致，不要手动编辑索引条目。
9. 脚本使用稳定的首条真实消息指纹进行 rollover 检测，以及 `mtime_ns + size` 更新检测；文件大小缩小本身不应停止 watcher。
10. 只告诉用户有用的结果：归档路径/ID、最终标题或搜索结果。

## 归档收尾

Live 归档完成后，根据记录内容推断简洁的中心思想。使用简短的中文或英文 slug/标题，便于日后查找。

如果用户指定了标题则使用用户标题，否则选择中性、事实性的标题并告知用户。

## 输出格式

记录创建成功时：
- `已记录：<归档 ID 或文件名>`
- `主题：<中心思想>`
- `位置：<路径>`

列表/搜索时：
- 每条结果一行，包含 ID、日期、标题和可选的摘要片段。

有歧义时：
- 提出一个简短的澄清问题，包含前几个候选结果。

## 功能概述

- 将当前 session 的 JSONL 日志导出为 Markdown 归档。
- 支持多次保存，不互相覆盖。
- 维护 index.jsonl 索引文件用于列表/搜索。
- 支持通过 ID、文件名、路径、关键词、日期或标题检索归档。
- 支持实时监听模式（--watch），对话进行中持续更新 Markdown。
- 支持部分记录（开始/停止标记）和完整记录模式。

## 重要限制

- 数据来源为 AI 助手的可用日志，通常位于 `${NANOBOT_WORKSPACE}/sessions/`。
- 不声称可以捕获日志之外的内容（附件、已删除消息、工具内部过程、失败的瞬时轮次等可能不包含在内）。
- 导出脚本默认进行基本的密钥脱敏。如果记录可能包含敏感内容，分享前请提醒用户。

## 存储布局

归档根目录：`${NANOBOT_WORKSPACE}/session-records/`

Live 文件（记录进行中）：
`${NANOBOT_WORKSPACE}/session-records/{channel}/{chat_id}/{YYYYMMDD-HHMMSS}_{full|partial}-live.md`

Final 文件（记录结束后）：
`${NANOBOT_WORKSPACE}/session-records/{channel}/{chat_id}/{YYYYMMDD-HHMMSS}_{full|partial}_{central-idea}.md`

索引文件：
`${NANOBOT_WORKSPACE}/session-records/index.jsonl`

## 示例

用户：`完整记录`

助手操作：
1. 运行完整 live watch：`--watch --live-name --record-kind full --stop-on-rollover --finalize-on-exit`
2. 退出时 finalize 最新归档，中心思想如 `session-recorder-merge`
3. 回复：

```
已记录：20260529-120900_full_session-recorder-merge.md
主题：session recorder merge
位置：${NANOBOT_WORKSPACE}/session-records/telegram/7032071973/
```
