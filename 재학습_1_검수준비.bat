@echo off
rem 분석 결과 폴더(runs\부재코드)를 이 파일 위에 끌어다 놓으면, 사람이 판정할 후보 300개를 뽑습니다.
rem 모델이 가장 헷갈리는 후보 + 버린 후보 일부를 섞어서 뽑아, 같은 수고로 정확도가 가장 많이 오르게 합니다.
cd /d "%~dp0"
set "PY=%USERPROFILE%\.venvs\crack\Scripts\python.exe"
set "RES=%~1"
if "%RES%"=="" set /p "RES=분석 결과 폴더 (예: runs\HC-P2-SB): "
"%PY%" retrain\loop.py prepare "%RES%"
echo.
echo 다음: 재학습_2_검수하기.bat
pause
