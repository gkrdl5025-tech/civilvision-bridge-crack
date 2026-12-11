# P2 하행 전체 사진(1,546장) 다시 분석 (2026-11-15)
# - 지금 결과(runs\HC-P2-SB)는 그대로 두고 runs_full\HC-P2-SB 에 새로 만든다 (비교 후 바꿔 넣기)
# - 3D 모델도 새 ODM 프로젝트(C:\odm_projects\full\hc_p2_sb)에 - 예전 모델(C:\odm_projects\auto\hc_p2_sb 등)은 그대로
# - 창을 닫거나 Claude 세션이 끝나도 계속 돌도록 Start-Process 로 따로 띄운다. 중간에 멈추면 같은 명령으로 이어서 됨
#   (bridgecrack 는 결과 파일이 있는 단계를 건너뜀)
$ErrorActionPreference = "Stop"
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$PHOTOS = "C:\CivilVision\bridge-crack\데이터\hucheon p2 southbound lane"
$WORK = Join-Path $PROG "runs_full"
New-Item -ItemType Directory -Force $WORK | Out-Null
New-Item -ItemType Directory -Force "C:\odm_projects\full" | Out-Null
$log = Join-Path $WORK "HC-P2-SB_전체사진_실행.log"
$err = Join-Path $WORK "HC-P2-SB_전체사진_오류.log"
$argList = @("-X", "utf8", "-u", "`"$PROG\bridgecrack.py`"", "`"$PHOTOS`"", "--bridge", "HC", "--element", "HC-P2-SB",
             "--work", "`"$WORK`"", "--odm-project", "C:\odm_projects\full\hc_p2_sb", "--no-ask")
$env:PYTHONIOENCODING = "utf-8"
$p = Start-Process -FilePath $PY -ArgumentList $argList -WorkingDirectory $PROG -RedirectStandardOutput $log `
     -RedirectStandardError $err -WindowStyle Hidden -PassThru
"시작: PID $($p.Id), 로그 $log"
Set-Content -Path (Join-Path $WORK "HC-P2-SB_전체사진_PID.txt") -Value "$($p.Id) $(Get-Date -Format 'yyyy-MM-dd HH:mm')" -Encoding utf8
