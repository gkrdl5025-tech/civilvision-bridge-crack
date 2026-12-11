@echo off
rem 구글 드라이브에서 받은 압축 조각(zip)들이 있는 폴더를 이 파일에 끌어다 놓으면, 폴더별로 합쳐 공모전\데이터 에 풀고 빠진 사진을 확인
cd /d "%~dp0"
set "PY=%USERPROFILE%\.venvs\crack\Scripts\python.exe"
if not exist "%PY%" (
  echo 아직 설치되지 않았습니다. 먼저 "설치.bat" 을 실행하세요.
  pause & exit /b 1
)
set "SRC=%~1"
if "%SRC%"=="" set /p "SRC=zip 조각이 있는 폴더: "
"%PY%" import_drive.py "%SRC%"
pause
