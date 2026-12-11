@echo off
rem ==== 교량 균열 자동분석 - 새 PC 설치 (한 번만 실행) ====
rem 1) Python 3.12  2) 전용 가상환경 + 라이브러리  3) OpenDroneMap(3D 모델)  을 차례로 설치합니다.
setlocal
cd /d "%~dp0"
set "VENV=%USERPROFILE%\.venvs\crack"
set "PY312=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"

echo [1/3] Python 3.12 확인
if exist "%VENV%\Scripts\python.exe" goto venv_ok
if not exist "%PY312%" (
  echo   Python 3.12 설치 중 ^(winget^)...
  winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
)
if not exist "%PY312%" (
  echo   Python 설치를 확인하지 못했습니다. https://www.python.org 에서 3.12 를 설치한 뒤 다시 실행하세요.
  pause & exit /b 1
)
echo [2/3] 가상환경과 라이브러리 설치 ^(10~20분^)
"%PY312%" -m venv "%VENV%" || (pause & exit /b 1)
:venv_ok
"%VENV%\Scripts\python.exe" -m pip install -q --upgrade pip
where nvidia-smi >nul 2>nul
if %errorlevel%==0 (
  echo   NVIDIA GPU 발견 - GPU 버전 PyTorch 설치
  "%VENV%\Scripts\python.exe" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126 || (pause & exit /b 1)
) else (
  echo   GPU 없음 - CPU 버전 PyTorch 설치 ^(균열 탐지가 많이 느립니다^)
  "%VENV%\Scripts\python.exe" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu || (pause & exit /b 1)
)
"%VENV%\Scripts\python.exe" -m pip install -r requirements.txt || (pause & exit /b 1)

echo [3/3] OpenDroneMap 확인
if exist "C:\ODM\run.py" (
  echo   이미 설치됨: C:\ODM
) else (
  echo   OpenDroneMap 3.6.2 내려받는 중 ^(약 240MB^)...
  curl -L -o "%TEMP%\ODM_Setup_3.6.2.exe" https://github.com/OpenDroneMap/ODM/releases/download/v3.6.2/ODM_Setup_3.6.2.exe || (pause & exit /b 1)
  echo   설치 중 ^(몇 분^)...
  "%TEMP%\ODM_Setup_3.6.2.exe" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER /DIR="C:\ODM"
)
if not exist "C:\ODM\run.py" (
  echo   OpenDroneMap 설치를 확인하지 못했습니다. C:\ODM 에 직접 설치해 주세요.
  pause & exit /b 1
)

echo.
echo 설치 완료. 선택: QGIS ^(https://qgis.org^) 를 설치하면 QGIS 프로젝트 파일^(.qgz^)도 자동으로 만들어집니다.
echo 이제 사진 폴더를 "균열분석_실행.bat" 위에 끌어다 놓으면 분석이 시작됩니다.
pause
