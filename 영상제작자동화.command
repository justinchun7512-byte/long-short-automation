#!/bin/bash
# 영상 제작 자동화 — macOS 더블클릭 실행 스크립트
# 이 파일을 더블클릭하면 앱이 자동으로 실행됩니다.

cd "$(dirname "$0")"

echo "========================================="
echo "  영상 제작 자동화 앱 시작"
echo "========================================="
echo ""

# Python3 확인
if ! command -v python3 &> /dev/null; then
    echo "[오류] Python3이 설치되어 있지 않습니다."
    echo "https://www.python.org/downloads/ 에서 설치해주세요."
    echo ""
    read -p "아무 키나 눌러 종료..."
    exit 1
fi

echo "[1/3] 기본 패키지 설치 확인 중..."
pip3 install -r requirements.txt --quiet 2>&1

echo "[2/3] 네이티브 윈도우(pywebview) 설치 시도 중..."
echo "      (실패해도 브라우저로 자동 실행됩니다)"
pip3 install pywebview --quiet 2>&1 && echo "      pywebview 설치 완료!" || echo "      pywebview 설치 생략 — 브라우저 모드로 실행합니다."

echo "[3/3] 앱 실행 중..."
echo ""
python3 desktop_app.py

echo ""
echo "앱이 종료되었습니다."
read -p "아무 키나 눌러 창을 닫으세요..."
