# 2026-11-17 의 자동 진행을 모두 다시 띄운다 - PC 를 껐다 켠 뒤나 무엇이 죽었을 때 (돌고 있는 것은 건드리지 않음, 끝난 것은 건너뜀)
#   powershell -File tools\start_all_1117.ps1
# 띄우는 것 (모두 Claude 세션·터미널과 떨어진 프로세스):
#   1) 탐지 대기열            tools\start_queue_1117.ps1      (P2 하행 -> S1 -> P2 상행 -> P2 교량, 끝난 사진은 건너뛰고 이어서)
#   2) P2 하행 3D 대기        tools\start_p2sb_3d.ps1         (결과보고서가 이미 있으면 안 띄움)
#   3) 나머지 부재 SfM        tools\run_sfm_others_1117.ps1   (세운 모델이 없는 부재가 있을 때만 - 끝난 단계는 건너뜀)
#   4) 잇기 + 부재별 3D 대기  tools\start_followups_1117.ps1
# 기록: runs_full\대기열_기록.log, C:\odm_projects\sfm\sfm_others_1117.log, C:\odm_projects\sfm\sfm_join_1117.log
$PROG = "C:\CivilVision\bridge-crack"
$WORK = Join-Path $PROG "runs_full"

function Start-Detached($cmd) {
    $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd; CurrentDirectory = $PROG }
    if ($r.ReturnValue -ne 0) { return "시작 실패 (WMI 반환값 $($r.ReturnValue))" }
    return "PID $($r.ProcessId)"
}

"--- 1) 탐지 대기열"
& (Join-Path $PROG "tools\start_queue_1117.ps1")

"--- 2) P2 하행 3D 대기"
$json = Join-Path $WORK "HC-P2-SB\2d\HC-P2-SB_cracks.json"
$rep = Join-Path $WORK "HC-P2-SB\결과\HC-P2-SB_결과보고서.pptx"
$busy = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'bridgecrack\.py' -and $_.CommandLine -match '--element HC-P2-SB\b' -and $_.CommandLine -match '--redo project' }
if ($busy) { "P2 하행 3D 단계가 이미 돌고 있음 (PID $($busy.ProcessId -join ', '))" }
elseif ((Test-Path -LiteralPath $rep) -and (Test-Path -LiteralPath $json) -and (Get-Item -LiteralPath $rep).LastWriteTime -gt (Get-Item -LiteralPath $json).LastWriteTime) { "P2 하행: 결과보고서가 이미 있어 띄우지 않음" }
else { & (Join-Path $PROG "tools\start_p2sb_3d.ps1") }

"--- 3) 나머지 부재 SfM"
$missing = @('hc_p2_nb', 'hc_s1_sb', 'hc_p2_br' | Where-Object { -not (Test-Path -LiteralPath "C:\odm_projects\pieces\$_\piece_align.json") })
$run = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'run_sfm_others_1117\.ps1' -and $_.ProcessId -ne $PID }
if ($run) { "이미 돌고 있음 (PID $($run.ProcessId -join ', '))" }
elseif (-not $missing) { "세운 모델이 모두 있어 띄우지 않음" }
else { "시작: " + (Start-Detached ("powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PROG\tools\run_sfm_others_1117.ps1`"")) + " (세운 모델이 없는 부재: $($missing -join ', '))" }
Start-Sleep -Seconds 5   # 잇기 진행기가 위 진행기를 보고 기다리도록 잠깐 둠

"--- 4) 잇기 + 부재별 3D 대기"
& (Join-Path $PROG "tools\start_followups_1117.ps1")
