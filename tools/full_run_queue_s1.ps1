# S1 하행 절반 전체 사진(1,261장) 다시 분석을 P2 하행 전체 분석이 끝난 뒤에 자동으로 시작 (2026-11-15)
# - P2 실행 PID 는 runs_full\HC-P2-SB_전체사진_PID.txt. 그 프로세스가 끝나면 S1 을 runs_full\HC-S1-SB 에 (지금 결과 runs\HC-S1-SB 는 그대로)
# - 3D 모델은 새 ODM 프로젝트 C:\odm_projects\full\hc_s1_sb
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$PHOTOS = "C:\CivilVision\bridge-crack\데이터\hucheon s1 southbound lane half"
$WORK = Join-Path $PROG "runs_full"
$p2 = [int]((Get-Content (Join-Path $WORK "HC-P2-SB_전체사진_PID.txt") -Encoding utf8).Trim().Split(" ")[0])
while (Get-Process -Id $p2 -ErrorAction SilentlyContinue) { Start-Sleep -Seconds 60 }
$log = Join-Path $WORK "HC-S1-SB_전체사진_실행.log"
$err = Join-Path $WORK "HC-S1-SB_전체사진_오류.log"
$argList = @("-X", "utf8", "-u", "`"$PROG\bridgecrack.py`"", "`"$PHOTOS`"", "--bridge", "HC", "--element", "HC-S1-SB",
             "--work", "`"$WORK`"", "--odm-project", "C:\odm_projects\full\hc_s1_sb", "--no-ask")
$env:PYTHONIOENCODING = "utf-8"
$p = Start-Process -FilePath $PY -ArgumentList $argList -WorkingDirectory $PROG -RedirectStandardOutput $log `
     -RedirectStandardError $err -WindowStyle Hidden -PassThru
Set-Content -Path (Join-Path $WORK "HC-S1-SB_전체사진_PID.txt") -Value "$($p.Id) $(Get-Date -Format 'yyyy-MM-dd HH:mm')" -Encoding utf8