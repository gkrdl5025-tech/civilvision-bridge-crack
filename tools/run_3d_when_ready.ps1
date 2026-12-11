# 부재 하나: 탐지 결과와 덩어리별로 세운 모델이 둘 다 준비되면 3D 단계부터 끝까지 돌린다 (2026-11-17)
#   powershell -File tools\run_3d_when_ready.ps1 -Elem HC-P2-NB -Key hc_p2_nb -Folder "hucheon p2 northbound lane"
# - 기다리는 것: runs_full\<부재>\2d\<부재>_cracks.json (탐지 대기열이 만듦) 과 C:\odm_projects\pieces\<key>\piece_align.json (run_sfm_others_1117.ps1 이 만듦)
# - 다른 부재의 3D 단계가 돌고 있으면 끝날 때까지 기다린다 (메모리). 낮은 우선순위, 남은 메모리가 700 MB 아래로 2분 이어지면 3D 쪽을 멈춤
# - 그만두려면 runs_full\3D_취소.txt 를 만든다 (기다리는 중일 때만). 기록: runs_full\대기열_기록.log, runs_full\<부재>_3D_실행.log
# - P2 하행은 모델 후보를 고르는 전용 스크립트(p2sb_3d_after_detect.ps1)가 따로 있다
param([Parameter(Mandatory = $true)][string]$Elem, [Parameter(Mandatory = $true)][string]$Key, [Parameter(Mandatory = $true)][string]$Folder)
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$DATA_CANDIDATES = @((Join-Path $PROG "데이터"), "C:\CivilVision\data")
$WORK = Join-Path $PROG "runs_full"
$QLOG = Join-Path $WORK "대기열_기록.log"
$MODEL = "C:\odm_projects\pieces\$Key"
$JSON = Join-Path $WORK "$Elem\2d\${Elem}_cracks.json"
$CANCEL = Join-Path $WORK "3D_취소.txt"
$MinFreeMB = 700
$env:PYTHONIOENCODING = "utf-8"
$env:CUDA_VISIBLE_DEVICES = "-1"
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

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

Note "$Elem 3D 대기 시작 (PID $PID): 탐지 결과와 세운 모델($MODEL)이 준비되면 3D 단계부터"
while (-not ((Test-Path -LiteralPath $JSON) -and (Test-Path -LiteralPath (Join-Path $MODEL "piece_align.json")))) {
    if (Test-Path -LiteralPath $CANCEL) { Note "$Elem 3D 대기 취소 (3D_취소.txt)"; exit 0 }
    Start-Sleep -Seconds 120
}
Start-Sleep -Seconds 120   # 탐지 프로세스가 엑셀까지 쓰고 끝나도록 잠깐 둠
# 다른 부재의 3D 단계가 돌고 있으면 기다림
$said = $false
while (Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'bridgecrack\.py' -and $_.CommandLine -match '--redo project' }) {
    if (-not $said) { Note "$Elem 3D: 다른 부재의 3D 단계가 끝나기를 기다림"; $said = $true }
    Start-Sleep -Seconds 120
}
$photos = $null
foreach ($d in $DATA_CANDIDATES) { $p = Join-Path $d $Folder; if (Test-Path -LiteralPath $p) { $photos = $p; break } }
if (-not $photos) { Note "$Elem 3D: 사진 폴더를 찾지 못해 그만둠"; exit 1 }
$argList = @("-X", "utf8", "-u", "`"$PROG\bridgecrack.py`"", "`"$photos`"", "--bridge", "HC", "--element", $Elem,
             "--work", "`"$WORK`"", "--odm-project", $MODEL, "--redo", "project", "--no-ask")
$p = Start-Process -FilePath $PY -ArgumentList $argList -WorkingDirectory $PROG -WindowStyle Hidden -PassThru `
     -RedirectStandardOutput (Join-Path $WORK "${Elem}_3D_실행.log") -RedirectStandardError (Join-Path $WORK "${Elem}_3D_오류.log")
$null = $p.Handle
try { $p.PriorityClass = 'BelowNormal' } catch {}
Note "$Elem 3D 시작 (PID $($p.Id), 세운 모델 $MODEL, 탐지 결과 $([math]::Round((Get-Item -LiteralPath $JSON).Length / 1MB)) MB)"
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
        Note "$Elem 3D 멈춤: 남은 메모리 $freeMB MB < $MinFreeMB MB 가 2분 이어짐 - 탐지를 지키려고 3D 를 멈춤. 나중에 같은 명령으로 다시"
        & taskkill.exe /PID $p.Id /T /F | Out-Null
        exit 1
    }
}
Note "$Elem 3D 끝 (종료 코드 $($p.ExitCode), 메모리 최대 $([math]::Round($peak / 1GB, 1)) GB) - 결과 runs_full\$Elem\결과"
