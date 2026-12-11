# 전체 사진 분석 대기열(full_run_queue_1117.ps1)을 Claude 세션·터미널과 떨어진 프로세스로 띄운다 (2026-11-17)
# - Start-Process 로 띄운 실행은 띄운 세션이 끝날 때 같이 사라질 수 있어(11/15 15:54 P2 ODM 중단), WMI 로 만든다
# - 이미 대기열(예전 것 포함)이 돌고 있으면 새로 띄우지 않는다
$PROG = "C:\CivilVision\bridge-crack"
$WORK = Join-Path $PROG "runs_full"
$ps1 = Join-Path $PROG "tools\full_run_queue_1117.ps1"
$running = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'full_run_queue_(rest|1117)\.ps1' -and $_.ProcessId -ne $PID }
if ($running) { "이미 도는 대기열: PID $($running.ProcessId -join ', ')"; exit 0 }
$cmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$ps1`""
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd; CurrentDirectory = $PROG }
if ($r.ReturnValue -ne 0) { "대기열 시작 실패 (WMI 반환값 $($r.ReturnValue))"; exit 1 }
Set-Content -Path (Join-Path $WORK "대기열_PID.txt") -Value "$($r.ProcessId) $(Get-Date -Format 'yyyy-MM-dd HH:mm')" -Encoding utf8
"대기열 시작: PID $($r.ProcessId) (기록 runs_full\대기열_기록.log)"
