@echo off
rem 검수 화면을 엽니다. 키보드 1=균열, 2=아님, 3=모르겠음 (자동 저장, 중간에 닫아도 이어서 가능)
rem 전부 판정하면 이 창에서 자동으로 학습·평가가 시작됩니다 (3~20분). 결과: retrain\정확도_기록.md
cd /d "%~dp0"
"%USERPROFILE%\.venvs\crack\Scripts\python.exe" retrain\loop.py label --train-when-done
pause
