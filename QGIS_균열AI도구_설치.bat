@echo off
chcp 65001 >nul
rem QGIS 처리 도구상자에 '균열 AI' 도구 3개를 설치합니다. 프로그램 폴더를 옮긴 뒤에도 다시 실행하세요.
"%USERPROFILE%\.venvs\crack\Scripts\python.exe" -X utf8 "%~dp0install_qgis_tools.py" %*
pause
