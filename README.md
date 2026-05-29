# Session Recorder

> 一个为 Nanobot / AI 助手设计的会话记录 Skill，实时导出对话为 Markdown 存档。

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.8%2B-green.svg)](https://www.python.org/)

基于 Python 实现，支持完整记录、部分记录、实时监听、滚动归档和关键词检索。用户只需一句自然中文即可触发记录，无需额外配置。

## 触发短语

用户说出以下任一中文短语时，AI 助手自动调用本 Skill：

- **完整记录** — 从当前 session 第一条消息开始导出全部对话
- **开始记录** — 从此刻开始记录，跳过之前内容
- **停止记录** — 结束当前记录并归档
- **列出记录** — 展示所有已归档记录
- **搜索记录 `<关键词>`** — 按关键词检索历史
- **调用记录 `<ID>`** — 查看某条记录的完整内容

## 功能

### 核心

- **实时监听**：对话进行中持续更新 Markdown，无需等待对话结束
- **自动归档**：新 session 开启时自动停止旧监听、按内容中心思想重命名
- **唯一文件名**：`YYYYMMDD-HHMMSS_{full|partial}_{central-idea}.md`，冲突自动加后缀
- **滚动检测**：基于首条真实消息指纹判断 session 切换，`mtime + size` 双重更新检测
- **密钥脱敏**：导出时自动过滤常见的 API Key / Token 模式

### 索引与检索

- **索引文件**：`index.jsonl` 维护所有归档元信息（ID、标题、时间、统计）
- **全文搜索**：按关键词检索归档内容，返回匹配片段
- **按频道过滤**：支持按 channel / chat_id 筛选记录

### 两种模式

| 模式 | 触发 | 范围 |
|------|------|------|
| 完整记录 | `完整记录` | Session 全部对话（含触发前消息） |
| 部分记录 | `开始记录` ~ `停止记录` | 仅标记之间的对话 |

## 安装

### 一键安装（推荐）

在 VPS 或本地终端直接粘贴运行：

```bash
bash <(curl -sL https://raw.githubusercontent.com/yun8811/session-recorder/master/install.sh)
```

脚本会自动完成：检查 Python → 定位 workspace → 下载 Skill → 验证安装。全程 10 秒搞定。

如果机器上没有 curl，换 wget：

```bash
wget -qO- https://raw.githubusercontent.com/yun8811/session-recorder/master/install.sh | bash
```

### 手动安装（适合想自己控制的用户）

```bash
# 1. 进入 skills 目录（没有就创建一个）
cd ~/.nanobot/workspace/skills

# 2. 克隆仓库
git clone https://github.com/yun8811/session-recorder.git

# 3. 确认装好了（能看到 SKILL.md 就对了）
ls session-recorder/SKILL.md
```

如果是 root 用户，把 `~/.nanobot/workspace` 换成 `/root/.nanobot/workspace`。

### 安装后验证

对 AI 助手说一句 **「列出记录」**，如果返回了记录列表（哪怕是空的），就说明装好了。

如果报错，先确认两件事：

```bash
python3 --version   # 需要 3.8 或以上
git --version       # 手动安装才需要
```

### 前置依赖

- Python 3.8+（标准库即可，不用 pip 装任何东西）
- git（手动安装需要；一键脚本不需要）

## 使用

AI 助手会在用户说出触发短语时自动执行对应命令。核心命令如下：

```bash
# 完整记录
python3 scripts/export_session_md.py export \
  --session $NANOBOT_WORKSPACE/sessions/telegram_7032071973.jsonl \
  --out-dir $NANOBOT_WORKSPACE/session-records \
  --watch --live-name --record-kind full \
  --stop-on-rollover --finalize-on-exit --interval 5

# 列出所有记录
python3 scripts/export_session_md.py list \
  --out-dir $NANOBOT_WORKSPACE/session-records

# 搜索记录
python3 scripts/export_session_md.py search "关键词" \
  --out-dir $NANOBOT_WORKSPACE/session-records

# 查看记录
python3 scripts/export_session_md.py show "记录ID" \
  --out-dir $NANOBOT_WORKSPACE/session-records --lines 120
```

完整命令参考见 [SKILL.md](SKILL.md)。

## 存储布局

```
$NANOBOT_WORKSPACE/session-records/
├── index.jsonl                              # 归档索引
├── telegram/                                # 按 channel 分目录
│   └── 7032071973/                          # 按 chat_id 分子目录
│       ├── 20260529-104330_full_保护我方大爷.md       # 已归档
│       ├── 20260529-114205_full_session-recorder合并.md
│       └── 20260529-120900_full-live.md              # 监听中
└── ...
```

## 文件结构

```
session-recorder/
├── SKILL.md                                 # Skill 定义（AI 助手加载入口）
└── scripts/
    └── export_session_md.py                 # 核心导出脚本
```

## 配置

本 Skill 使用环境变量定位路径，无需额外配置文件。

| 变量 | 说明 | 默认 |
|------|------|------|
| `NANOBOT_WORKSPACE` | Nanobot workspace 根目录 | `~/.nanobot/workspace` |
| Channel / Chat ID | 由运行时上下文自动获取 | — |

脚本参数：

| 参数 | 说明 |
|------|------|
| `--session` | Session JSONL 源文件路径 |
| `--out-dir` | 记录输出根目录 |
| `--watch` | 启用实时监听模式 |
| `--live-name` | 使用带时间戳的唯一 live 文件名 |
| `--record-kind full\|partial` | 记录类型 |
| `--stop-on-rollover` | 检测到 session 切换时自动停止 |
| `--finalize-on-exit` | 退出时自动归档并重命名 |
| `--after-marker` | 仅记录指定标记之后的内容（部分记录） |
| `--interval` | 监听轮询间隔（秒，默认 5） |

## 限制

- 数据来源为 AI 助手的 session 日志，无法记录日志之外的内容（已删除消息、附件、工具内部过程等）
- 仅支持 JSONL 格式的 session 日志
- 不宜多处同时写同一索引，避免竞态

## License

[MIT](LICENSE)

## 致谢

感谢所有使用过本 Skill 并提出改进建议的朋友 🐈
