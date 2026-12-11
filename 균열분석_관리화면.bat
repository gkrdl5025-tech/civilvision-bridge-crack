@echo off
rem 균열 분석 관리 화면: 분석 결과 보기, 새 분석, 정확도 올리기(검수·학습)를 브라우저에서
cd /d "%~dp0"
title 균열 분석 관리 화면 (이 창을 닫으면 화면만 꺼지고 돌던 작업은 계속됨)
"%USERPROFILE%\.venvs\crack\Scripts\python.exe" app\server.py
if errorlevel 1 pause
