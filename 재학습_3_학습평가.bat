@echo off
rem 지금까지의 모든 판정으로 다시 학습하고, 시험 타일로 정확도를 재서 더 나으면 기본 모델을 바꿉니다 (10~20분).
rem 결과 기록: retrain\정확도_기록.md
cd /d "%~dp0"
"%USERPROFILE%\.venvs\crack\Scripts\python.exe" retrain\loop.py train
echo.
echo 정확도 기록: %~dp0retrain\정확도_기록.md
pause
