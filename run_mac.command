#!/bin/bash
cd "$(dirname "$0")"
if command -v python3 >/dev/null 2>&1; then
    python3 lotto.py
else
    echo ""
    echo "Python이 설치되어 있지 않습니다."
    echo "https://www.python.org/downloads/ 에서 설치한 뒤 다시 실행하세요."
fi
echo ""
read -n 1 -s -r -p "아무 키나 누르면 창이 닫힙니다..."
