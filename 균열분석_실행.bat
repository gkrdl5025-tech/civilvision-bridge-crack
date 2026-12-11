@echo off
rem 사진 폴더(또는 부재별 하위 폴더가 든 교량 폴더)를 이 파일 위에 끌어다 놓으면 분석 시작
cd /d "%~dp0"
set "PY=%USERPROFILE%\.venvs\crack\Scripts\python.exe"
if not exist "%PY%" (
  echo 아직 설치되지 않았습니다. 먼저 "설치.bat" 을 실행하세요.
  pause & exit /b 1
)
set "PHOTOS=%~1"
if "%PHOTOS%"=="" set /p "PHOTOS=사진 폴더 경로: "
:ask
set "BRIDGE="
set /p "BRIDGE=교량 약어 (예: 후천교=HC): "
if "%BRIDGE%"=="" goto ask
"%PY%" bridgecrack.py "%PHOTOS%" --bridge %BRIDGE%
echo.
echo 결과: %~dp0runs\(부재코드)\결과
pause
