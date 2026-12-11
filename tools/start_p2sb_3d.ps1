# P2 하행 3D 대기(p2sb_3d_after_detect.ps1)를 Claude 세션·터미널과 떨어진 프로세스로 띄운다 (2026-11-17)
$PROG = "C:\CivilVision\bridge-crack"
$ps1 = Join-Path $PROG "tools\p2sb_3d_after_detect.ps1"
$running = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'p2sb_3d_after_detect\.ps1' -and $_.ProcessId -ne $PID }
if ($running) { "이미 도는 P2 하행 3D 대기: PID $($running.ProcessId -join ', ')"; exit 0 }
$cmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$ps1`""
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd; CurrentDirectory = $PROG }
if ($r.ReturnValue -ne 0) { "시작 실패 (WMI 반환값 $($r.ReturnValue))"; exit 1 }
"P2 하행 3D 대기 시작: PID $($r.ProcessId) (기록 runs_full\대기열_기록.log)"
