# 2026-11-17 아침: '잇기' 진행기와 부재별 3D 대기(더 나은 모델 고르기)를 Claude 세션·터미널과 떨어진 프로세스로 띄운다
#   powershell -File tools\start_followups_1117.ps1
# - 잇기 진행기 run_sfm_join_1117.ps1 (하나만)
# - 부재별 3D 대기 run_3d_pick.ps1 (P2 상행·S1·P2 교량 하나씩). 예전 대기(run_3d_when_ready.ps1)가 돌고 있으면 먼저 끝낸다
#   (기다리는 중인 것만 - 3D 를 이미 돌리고 있는 대기는 건드리지 않음)
# PC 를 껐다 켠 뒤에도 이 스크립트를 다시 실행하면 된다 (끝난 부재는 건너뜀). 탐지 대기열은 tools\start_queue_1117.ps1, P2 하행 3D 는 tools\start_p2sb_3d.ps1
$PROG = "C:\CivilVision\bridge-crack"

function Start-Detached($cmd) {
    $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd; CurrentDirectory = $PROG }
    if ($r.ReturnValue -ne 0) { return "시작 실패 (WMI 반환값 $($r.ReturnValue))" }
    return "PID $($r.ProcessId)"
}

# 1) 잇기 진행기
$join = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'run_sfm_join_1117\.ps1' -and $_.ProcessId -ne $PID }
if ($join) { "잇기 진행기: 이미 돌고 있음 (PID $($join.ProcessId -join ', '))" }
else { "잇기 진행기 시작: " + (Start-Detached ("powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PROG\tools\run_sfm_join_1117.ps1`"")) + " (기록 C:\odm_projects\sfm\sfm_join_1117.log)" }

# 2) 부재별 3D 대기
$elems = @(
    @{ elem = "HC-P2-NB"; key = "hc_p2_nb"; folder = "hucheon p2 northbound lane" },
    @{ elem = "HC-S1-SB"; key = "hc_s1_sb"; folder = "hucheon s1 southbound lane half" },
    @{ elem = "HC-P2-BR"; key = "hc_p2_br"; folder = "hucheon p2 north,southbound lane bridge" }
)
$all = Get-CimInstance Win32_Process
foreach ($e in $elems) {
    $busy = $all | Where-Object { $_.Name -eq 'python.exe' -and $_.CommandLine -match 'bridgecrack\.py' -and $_.CommandLine -match "--element $($e.elem)\b" -and $_.CommandLine -match '--redo project' }
    if ($busy) { "$($e.elem): 3D 단계가 이미 돌고 있어 그대로 둠"; continue }
    $new = $all | Where-Object { $_.CommandLine -match 'run_3d_pick\.ps1' -and $_.CommandLine -match "-Elem $($e.elem)\b" }
    if ($new) { "$($e.elem): 새 3D 대기가 이미 있음 (PID $($new.ProcessId -join ', '))"; continue }
    foreach ($o in @($all | Where-Object { $_.CommandLine -match 'run_3d_when_ready\.ps1' -and $_.CommandLine -match "-Elem $($e.elem)\b" })) {
        & taskkill.exe /PID $o.ProcessId /T /F | Out-Null
        "$($e.elem): 예전 3D 대기(PID $($o.ProcessId))를 끝냄"
    }
    $cmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PROG\tools\run_3d_pick.ps1`" -Elem $($e.elem) -Key $($e.key) -Folder `"$($e.folder)`""
    "$($e.elem): 새 3D 대기 시작 - " + (Start-Detached $cmd)
}
