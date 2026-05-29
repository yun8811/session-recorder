#!/usr/bin/env bash
set -e

# =============================================
# Session Recorder - 一键安装脚本
# =============================================

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo ""
echo "============================================="
echo "  Session Recorder 安装脚本"
echo "============================================="
echo ""

# ---------- 1. 检查 Python ----------
echo -n "[1/4] 检查 Python ... "
if command -v python3 &>/dev/null; then
    PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
    PY_MAJOR=$(echo "$PY_VER" | cut -d. -f1)
    PY_MINOR=$(echo "$PY_VER" | cut -d. -f2)
    if [ "$PY_MAJOR" -ge 3 ] && [ "$PY_MINOR" -ge 8 ]; then
        echo -e "${GREEN}Python $PY_VER ✓${NC}"
    else
        echo -e "${RED}需要 Python 3.8+，当前 $PY_VER${NC}"
        exit 1
    fi
else
    echo -e "${RED}未找到 python3，请先安装 Python 3.8+${NC}"
    echo "  Debian/Ubuntu: apt install python3"
    echo "  CentOS/RHEL:   yum install python3"
    exit 1
fi

# ---------- 2. 找到 Nanobot workspace ----------
echo -n "[2/4] 定位 Nanobot workspace ... "

WS=""
if [ -n "$NANOBOT_WORKSPACE" ]; then
    WS="$NANOBOT_WORKSPACE"
elif [ -d "/root/.nanobot/workspace" ]; then
    WS="/root/.nanobot/workspace"
elif [ -d "$HOME/.nanobot/workspace" ]; then
    WS="$HOME/.nanobot/workspace"
fi

if [ -z "$WS" ]; then
    echo -e "${YELLOW}未自动检测到，使用默认路径${NC}"
    WS="$HOME/.nanobot/workspace"
    echo "  将使用: $WS"
else
    echo -e "${GREEN}$WS ✓${NC}"
fi

SKILL_DIR="$WS/skills/session-recorder"

# ---------- 3. 下载 ----------
echo -n "[3/4] 下载 Skill ... "

if [ -d "$SKILL_DIR" ]; then
    echo "已存在，正在更新..."
    cd "$SKILL_DIR"
    git pull --ff-only 2>/dev/null || {
        echo -e "${YELLOW}git pull 失败，重新克隆${NC}"
        cd "$WS/skills"
        rm -rf "$SKILL_DIR"
        git clone https://github.com/yun8811/session-recorder.git session-recorder
    }
else
    mkdir -p "$WS/skills"
    cd "$WS/skills"
    git clone https://github.com/yun8811/session-recorder.git session-recorder
fi

echo -e "${GREEN}完成 ✓${NC}"

# ---------- 4. 验证 ----------
echo -n "[4/4] 验证安装 ... "

if [ -f "$SKILL_DIR/SKILL.md" ] && [ -f "$SKILL_DIR/scripts/export_session_md.py" ]; then
    echo -e "${GREEN}通过 ✓${NC}"
else
    echo -e "${RED}文件缺失，安装可能不完整${NC}"
    exit 1
fi

# ---------- 完成 ----------
echo ""
echo -e "${GREEN}=============================================${NC}"
echo -e "${GREEN}  安装完成！${NC}"
echo ""
echo "  Skill 目录: $SKILL_DIR"
echo "  现在对你的 AI 助手说「列出记录」试试吧 🐈"
echo ""
echo "  如果还没安装 git:"
echo "    Debian/Ubuntu: apt install git"
echo "    CentOS/RHEL:   yum install git"
echo -e "${GREEN}=============================================${NC}"
echo ""
