@echo off
chcp 65001 > nul
set PYTHONUTF8=1
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py lotto.py
    goto end
)
where python >nul 2>nul
if %errorlevel%==0 (
    python lotto.py
    goto end
)
echo.
echo Python이 설치되어 있지 않습니다.
echo https://www.python.org/downloads/ 에서 설치한 뒤 다시 실행하세요.
echo 설치할 때 "Add python.exe to PATH" 에 꼭 체크하세요.
:end
echo.
pause
