# P2 하행 전체 사진: 탐지가 끝나면 덩어리별로 세운 모델로 3D 단계부터 끝까지 돌린다 (2026-11-17)
# - 탐지 대기열(full_run_queue_1117.ps1)은 탐지까지만 하고 다음 부재로 넘어간다. 이 스크립트는 그 옆에서 기다리다가
#   runs_full\HC-P2-SB\2d\HC-P2-SB_cracks.json 이 생기면(= P2 하행 탐지 끝) 3D 투영 -> 균열 사진 -> 뷰어 -> QGIS -> 보고서를 돌린다.
# - 세운 모델은 후보(C:\odm_projects\pieces\hc_p2_sb_e4, _e3, _e2, hc_p2_sb) 가운데 가장 굳은 것을 고른다 (tools\pick_piece_model.py:
#   덩어리 안 구간별 축척 차가 가장 작은 것). SfM 실험(run_sfm_experiments_1117.ps1, run_sfm_e4_1117.ps1)이 아직 돌고 있으면 최대 3시간 기다린다.
#   ※ 11/17 01시 기준 e1 모델(hc_p2_sb)은 큰 덩어리의 구간별 축척이 0.83~1.09배라 길이·폭을 그대로 믿으면 안 된다 (README '덩어리별로 세우기').
#     어느 모델을 썼는지와 그 모델의 주의 사항은 결과\요약.txt · 확인필요.txt 에 남는다.
# - 3D 단계는 그래픽카드를 쓰지 않는다 (CPU). 다음 부재 탐지와 같이 돌므로 낮은 우선순위로 띄우고,
#   남은 메모리가 700 MB 아래로 2분 이어지면 3D 쪽을 멈춘다 (탐지를 지킴 - 같은 명령으로 나중에 다시 하면 됨).
# - 띄우기: tools\start_p2sb_3d.ps1 (WMI 로 세션과 떨어진 프로세스). 그만두려면 runs_full\P2하행_3D_취소.txt 를 만든다 (기다리는 중일 때만).
# - 기록: runs_full\대기열_기록.log, runs_full\HC-P2-SB_3D_실행.log · _3D_오류.log
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$DATA_CANDIDATES = @("C:\CivilVision\data", (Join-Path $PROG "데이터"))
$WORK = Join-Path $PROG "runs_full"
$QLOG = Join-Path $WORK "대기열_기록.log"
$ELEM = "HC-P2-SB"
$MODELS = @("C:\odm_projects\pieces\hc_p2_sb_e5", "C:\odm_projects\pieces\hc_p2_sb_e3", "C:\odm_projects\pieces\hc_p2_sb_e2", "C:\odm_projects\pieces\hc_p2_sb")
$JSON = Join-Path $WORK "$ELEM\2d\${ELEM}_cracks.json"
$CANCEL = Join-Path $WORK "P2하행_3D_취소.txt"
$MinFreeMB = 700
$env:PYTHONIOENCODING = "utf-8"
$env:CUDA_VISIBLE_DEVICES = "-1"   # 3D 단계는 CPU 만 (그래픽카드는 탐지가 씀)
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}   # 파이썬이 내놓는 한글(UTF-8)을 그대로 받음

function Note($m) { Add-Content -Path $QLOG -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm') $m" -Encoding utf8 }

function Get-Tree($rootId) {
    $all = Get-CimInstance Win32_Process | Select-Object ProcessId, ParentProcessId, WorkingSetSize
    $ids = New-Object System.Collections.Generic.List[int]
    $ids.Add([int]$rootId)
    $i = 0
    while ($i -lt $ids.Count) {
        $cur = $ids[$i]; $i++
        foreach ($c in $all) {
            if ([int]$c.ParentProcessId -eq $cur -and -not $ids.Contains([int]$c.ProcessId)) { $ids.Add([int]$c.ProcessId) }
        }
    }
    return @($all | Where-Object { $ids.Contains([int]$_.ProcessId) })
}

Note "P2 하행 3D 대기 시작 (PID $PID): 탐지 결과가 생기면 세운 모델 후보 중 가장 굳은 것으로 3D 단계부터"
while (-not (Test-Path -LiteralPath $JSON)) {
    if (Test-Path -LiteralPath $CANCEL) { Note "P2 하행 3D 대기 취소 (P2하행_3D_취소.txt)"; exit 0 }
    Start-Sleep -Seconds 60
}
Start-Sleep -Seconds 120   # 탐지 프로세스가 엑셀까지 쓰고 끝나도록 잠깐 둠
# SfM 실험이 아직 돌고 있으면 기다림 (최대 3시간)
$t0 = Get-Date; $said = $false
while (((Get-Date) - $t0).TotalHours -lt 3) {
    $exp = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'run_sfm_(experiments|e\d+)_1117\.ps1' }
    if (-not $exp) { break }
    if (-not $said) { Note "P2 하행 3D: SfM 실험(e2·e3)이 끝나기를 기다림 (최대 3시간)"; $said = $true }
    Start-Sleep -Seconds 120
}
$photos = $null
foreach ($d in $DATA_CANDIDATES) { $p = Join-Path $d "hucheon p2 southbound lane"; if (Test-Path -LiteralPath $p) { $photos = $p; break } }
if (-not $photos) { Note "P2 하행 3D: 사진 폴더를 찾지 못해 그만둠 ($($DATA_CANDIDATES -join ' / '))"; exit 1 }
$have = @($MODELS | Where-Object { Test-Path -LiteralPath (Join-Path $_ "piece_align.json") })
if (-not $have) { Note "P2 하행 3D: 세운 모델이 없어 그만둠"; exit 1 }
$pickOut = & $PY -X utf8 (Join-Path $PROG "tools\pick_piece_model.py") @have 2>$null
$MODEL = @($pickOut)[-1]
foreach ($line in @($pickOut | Select-Object -SkipLast 1)) { Note "P2 하행 3D 모델 후보: $line" }
if (-not $MODEL -or -not (Test-Path -LiteralPath (Join-Path "$MODEL" "piece_align.json"))) { $MODEL = $have[-1]; Note "P2 하행 3D: 모델 고르기를 못 해 $MODEL 을 씀" }
$argList = @("-X", "utf8", "-u", "`"$PROG\bridgecrack.py`"", "`"$photos`"", "--bridge", "HC", "--element", $ELEM,
             "--work", "`"$WORK`"", "--odm-project", $MODEL, "--redo", "project", "--no-ask")
$p = Start-Process -FilePath $PY -ArgumentList $argList -WorkingDirectory $PROG -WindowStyle Hidden -PassThru `
     -RedirectStandardOutput (Join-Path $WORK "${ELEM}_3D_실행.log") -RedirectStandardError (Join-Path $WORK "${ELEM}_3D_오류.log")
$null = $p.Handle
try { $p.PriorityClass = 'BelowNormal' } catch {}
Note "P2 하행 3D 시작 (PID $($p.Id), 세운 모델 $MODEL, 탐지 결과 $([math]::Round((Get-Item -LiteralPath $JSON).Length / 1MB)) MB, 사진 $photos)"
$peak = 0; $low = 0
while (-not $p.HasExited) {
    Start-Sleep -Seconds 20
    $tree = Get-Tree $p.Id
    foreach ($t in $tree) { try { $gp = Get-Process -Id $t.ProcessId -ErrorAction Stop; if ($gp.PriorityClass -eq 'Normal') { $gp.PriorityClass = 'BelowNormal' } } catch {} }
    $ws = ($tree | Measure-Object WorkingSetSize -Sum).Sum
    if ($null -eq $ws) { $ws = 0 }
    if ($ws -gt $peak) { $peak = $ws }
    $freeMB = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024)
    if ($freeMB -lt $MinFreeMB) { $low++ } else { $low = 0 }
    if ($low -ge 6) {
        Note "P2 하행 3D 멈춤: 남은 메모리 $freeMB MB < $MinFreeMB MB 가 2분 이어짐 (3D 쪽 $([math]::Round($ws / 1GB, 1)) GB) - 탐지를 지키려고 3D 를 멈춤. 탐지가 모두 끝난 뒤 같은 명령으로 다시"
        & taskkill.exe /PID $p.Id /T /F | Out-Null
        exit 1
    }
}
Note "P2 하행 3D 끝 (종료 코드 $($p.ExitCode), 메모리 최대 $([math]::Round($peak / 1GB, 1)) GB) - 결과 runs_full\$ELEM\결과"
