# P2 하행 전체 3D 를 고친 코드로 다시 돌린다 - 메모리가 날 때까지 기다렸다가 (2026-11-17)
#   왜: 08:41 에 나온 1차 결과에서 3D 균열 선의 5.8 % 가 다른 면으로 튀는 것을 찾아 고쳤다 (project_to_3d.same_surface, --depth-jump).
#       결과를 고친 코드로 다시 만들어야 하는데, P2 상행 잇기·S1 SfM 과 같이 돌리면 메모리(16 GB)가 모자란다.
#   기다리는 것: ① P2 상행 잇기(sfm_only.py ... hc_p2_nb ... --join-pass)가 끝남 ② 남은 메모리가 5.5 GB 이상으로 3분 이어짐
#               ③ 다른 부재의 3D 단계가 돌고 있지 않음. 그 뒤 tools\start_p2sb_3d.ps1 (모델 고르기 -> 3D 단계부터 보고서까지, 약 80분)
#   1차 결과의 사본은 runs_full\_P2하행_전체_1차_0841 에 있다 (균열 사진은 뺌). 그만두려면 runs_full\P2하행_다시_취소.txt 를 만든다
#   띄우기: 세션과 떨어진 프로세스 (WMI). 기록: runs_full\대기열_기록.log
$PROG = "C:\CivilVision\bridge-crack"
$WORK = Join-Path $PROG "runs_full"
$QLOG = Join-Path $WORK "대기열_기록.log"
$CANCEL = Join-Path $WORK "P2하행_다시_취소.txt"
$NeedFreeMB = 5500

function Note($m) { Add-Content -Path $QLOG -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm') $m" -Encoding utf8 }

Note "P2 하행 3D 다시 돌리기 대기 시작 (PID $PID): SfM·잇기가 모두 끝나고 다른 3D 단계가 없고 남은 메모리가 $NeedFreeMB MB 이상이면 고친 코드(다른 면에 닿은 점 빼기 + 사진이 본 점으로 메쉬 구멍 확인)로 3D 단계부터"
$t0 = Get-Date; $okCount = 0
while ($true) {
    if (Test-Path -LiteralPath $CANCEL) { Note "P2 하행 3D 다시 돌리기 취소 (P2하행_다시_취소.txt)"; exit 0 }
    if (((Get-Date) - $t0).TotalHours -gt 24) { Note "P2 하행 3D 다시 돌리기: 24시간 동안 메모리가 나지 않아 그만둠"; exit 1 }
    $all = Get-CimInstance Win32_Process -Filter "Name='python.exe'"
    # 11/17 11:35: P2 상행 잇기만이 아니라 SfM·잇기(sfm_only.py) 어느 것이든 돌고 있으면 기다림 (탐지 3 GB + 잇기 4 GB + 3D 3 GB 면 메모리가 꽉 참)
    $join = $all | Where-Object { $_.CommandLine -match 'sfm_only\.py' }
    $other3d = $all | Where-Object { $_.CommandLine -match 'bridgecrack\.py' -and $_.CommandLine -match '--redo project' }
    $freeMB = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024)
    if (-not $join -and -not $other3d -and $freeMB -ge $NeedFreeMB) { $okCount++ } else { $okCount = 0 }
    if ($okCount -ge 3) { break }
    Start-Sleep -Seconds 60
}
Note "P2 하행 3D 다시 돌리기: 조건이 맞아 시작함 (남은 메모리 $freeMB MB) - tools\start_p2sb_3d.ps1"
& (Join-Path $PROG "tools\start_p2sb_3d.ps1") | ForEach-Object { Note "P2 하행 3D 다시 돌리기: $_" }
