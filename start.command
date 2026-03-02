#!/bin/bash
# ═══════════════════════════════════════════════════════
#  영상 제작 자동화 — 설치 및 실행
#  이 파일을 더블클릭하면 필요한 프로그램을 확인/설치하고
#  앱을 실행합니다.
# ═══════════════════════════════════════════════════════

set -e

# 스크립트가 있는 디렉토리로 이동
cd "$(dirname "$0")"

# ── 색상 ──────────────────────────────────────────────
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
BOLD='\033[1m'
NC='\033[0m'

clear
echo ""
echo -e "${BOLD}═══════════════════════════════════════════════${NC}"
echo -e "${BOLD}     영상 제작 자동화 — 설치 및 실행            ${NC}"
echo -e "${BOLD}═══════════════════════════════════════════════${NC}"
echo ""

# ── 사용자 동의 함수 ──────────────────────────────────
ask_install() {
    local name="$1"
    local desc="$2"
    echo ""
    echo -e "${YELLOW}⚠  ${name} 이(가) 설치되어 있지 않습니다.${NC}"
    echo -e "   ${desc}"
    echo ""
    read -p "   설치하시겠습니까? (Y/n): " answer
    case "$answer" in
        [nN]) return 1 ;;
        *) return 0 ;;
    esac
}

# ── 단계 표시 함수 ────────────────────────────────────
STEP=0
step() {
    STEP=$((STEP + 1))
    echo ""
    echo -e "${BLUE}[${STEP}/6] $1${NC}"
    echo -e "${BLUE}──────────────────────────────────────────${NC}"
}

# ═══════════════════════════════════════════════════════
# 1. Xcode Command Line Tools
# ═══════════════════════════════════════════════════════
step "Xcode Command Line Tools 확인"
if xcode-select -p &>/dev/null; then
    echo -e "   ${GREEN}✓ 이미 설치됨${NC}"
else
    if ask_install "Xcode Command Line Tools" "macOS 개발 도구입니다. (기본 빌드 도구 포함)"; then
        echo "   설치 팝업이 나타나면 '설치'를 클릭하세요."
        xcode-select --install 2>/dev/null || true
        echo ""
        echo -e "   ${YELLOW}설치가 완료된 후 이 스크립트를 다시 실행하세요.${NC}"
        echo ""
        read -p "   Enter를 눌러 종료..."
        exit 0
    else
        echo -e "   ${YELLOW}건너뜁니다. (일부 패키지 설치가 실패할 수 있습니다)${NC}"
    fi
fi

# ═══════════════════════════════════════════════════════
# 2. Homebrew
# ═══════════════════════════════════════════════════════
step "Homebrew 확인 (macOS 패키지 관리자)"

# PATH에 Homebrew 추가 (이미 설치된 경우를 위해)
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if command -v brew &>/dev/null; then
    echo -e "   ${GREEN}✓ 이미 설치됨 ($(brew --version | head -1))${NC}"
else
    if ask_install "Homebrew" "Node.js, Python 등을 쉽게 설치할 수 있는 패키지 관리자입니다."; then
        echo "   Homebrew 설치 중... (관리자 비밀번호가 필요할 수 있습니다)"
        /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
        # 설치 후 PATH 갱신
        eval "$(/opt/homebrew/bin/brew shellenv 2>/dev/null)" || \
        eval "$(/usr/local/bin/brew shellenv 2>/dev/null)" || true
        echo -e "   ${GREEN}✓ 설치 완료${NC}"
    else
        echo -e "   ${RED}Homebrew 없이는 Node.js/Python 자동 설치가 불가능합니다.${NC}"
        echo -e "   ${RED}이미 Node.js와 Python 3가 설치되어 있다면 계속 진행합니다.${NC}"
    fi
fi

# ═══════════════════════════════════════════════════════
# 3. Node.js
# ═══════════════════════════════════════════════════════
step "Node.js 확인 (Electron 실행에 필요)"
if command -v node &>/dev/null; then
    echo -e "   ${GREEN}✓ 이미 설치됨 ($(node --version))${NC}"
else
    if command -v brew &>/dev/null; then
        if ask_install "Node.js" "데스크톱 앱(Electron) 실행에 필요합니다."; then
            echo "   Node.js 설치 중..."
            brew install node
            echo -e "   ${GREEN}✓ 설치 완료 ($(node --version))${NC}"
        else
            echo -e "   ${RED}Node.js 없이는 앱을 실행할 수 없습니다.${NC}"
            read -p "   Enter를 눌러 종료..."
            exit 1
        fi
    else
        echo -e "   ${RED}Node.js가 설치되어 있지 않고, Homebrew도 없어 자동 설치가 불가능합니다.${NC}"
        echo -e "   ${RED}https://nodejs.org 에서 직접 설치 후 다시 실행하세요.${NC}"
        read -p "   Enter를 눌러 종료..."
        exit 1
    fi
fi

# ═══════════════════════════════════════════════════════
# 4. Python 3
# ═══════════════════════════════════════════════════════
step "Python 3 확인 (AI 파이프라인에 필요)"
if command -v python3 &>/dev/null; then
    echo -e "   ${GREEN}✓ 이미 설치됨 ($(python3 --version))${NC}"
else
    if command -v brew &>/dev/null; then
        if ask_install "Python 3" "AI 대본 생성, TTS, 이미지 생성 등에 필요합니다."; then
            echo "   Python 3 설치 중..."
            brew install python@3
            echo -e "   ${GREEN}✓ 설치 완료 ($(python3 --version))${NC}"
        else
            echo -e "   ${RED}Python 3 없이는 앱을 실행할 수 없습니다.${NC}"
            read -p "   Enter를 눌러 종료..."
            exit 1
        fi
    else
        echo -e "   ${RED}Python 3가 설치되어 있지 않고, Homebrew도 없어 자동 설치가 불가능합니다.${NC}"
        echo -e "   ${RED}https://python.org 에서 직접 설치 후 다시 실행하세요.${NC}"
        read -p "   Enter를 눌러 종료..."
        exit 1
    fi
fi

# ═══════════════════════════════════════════════════════
# 5. Electron 패키지 (npm)
# ═══════════════════════════════════════════════════════
step "Electron 패키지 확인"
if [ -d "electron/node_modules/electron" ]; then
    echo -e "   ${GREEN}✓ 이미 설치됨${NC}"
else
    echo "   Electron 패키지 설치 중... (처음 실행 시 1~2분 소요)"
    cd electron && npm install 2>&1 | tail -3
    cd ..
    echo -e "   ${GREEN}✓ 설치 완료${NC}"
fi

# ═══════════════════════════════════════════════════════
# 6. Python 패키지 (pip)
# ═══════════════════════════════════════════════════════
step "Python 패키지 확인"

# Flask import 가능 여부로 빠르게 확인
if python3 -c "import flask" &>/dev/null; then
    echo -e "   ${GREEN}✓ 이미 설치됨${NC}"
else
    echo "   Python 패키지 설치 중... (처음 실행 시 1~2분 소요)"
    python3 -m pip install -r requirements.txt 2>&1 | grep -E "^(Installing|Successfully|Requirement)" | head -10
    echo -e "   ${GREEN}✓ 설치 완료${NC}"
fi

# ═══════════════════════════════════════════════════════
# 앱 실행
# ═══════════════════════════════════════════════════════
echo ""
echo -e "${BOLD}═══════════════════════════════════════════════${NC}"
echo -e "${GREEN}  모든 준비가 완료되었습니다!${NC}"
echo -e "${GREEN}  앱을 시작합니다...${NC}"
echo -e "${BOLD}═══════════════════════════════════════════════${NC}"
echo ""
echo "  (이 터미널 창을 닫으면 앱도 종료됩니다)"
echo ""

cd electron && npm start
