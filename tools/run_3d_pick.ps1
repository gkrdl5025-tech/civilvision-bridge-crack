# 부재 하나: 탐지 결과와 세운 모델이 준비되면, 모델 후보 가운데 가장 나은 것으로 3D 단계부터 끝까지 돌린다 (2026-11-17, run_3d_when_ready.ps1 을 대신함)
#   powershell -File tools\run_3d_pick.ps1 -Elem HC-P2-NB -Key hc_p2_nb -Folder "hucheon p2 northbound lane" [-JoinWaitHours 12] [-DryRun]
# - 기다리는 것: runs_full\<부재>\2d\<부재>_cracks.json (탐지 대기열) 과 C:\odm_projects\pieces\<key>\piece_align.json (SfM 진행기)
# - 세운 모델이 여러 덩어리면(tools\model_needs_join.py) '잇기' 결과(C:\odm_projects\sfm\<key>\join_done.txt, run_sfm_join_1117.ps1 이 남김)를
#   최대 JoinWaitHours 시간 기다린다. 시간 안에 안 나오면 지금 있는 모델로 진행한다 (끝없이 기다리지 않음)
# - 모델 후보: C:\odm_projects\pieces\<key>_j (잇기 결과), C:\odm_projects\pieces\<key> - 둘 다 있으면 tools\pick_piece_model.py 로 고름
# - 다른 부재의 3D 단계가 돌고 있으면 끝날 때까지 기다린다 (메모리). 낮은 우선순위, 남은 메모리가 700 MB 아래로 2분 이어지면 3D 를 멈추고
#   30분 뒤 다시 시도 (최대 3번)
# - 이미 끝난 부재(결과보고서가 탐지 결과보다 새것)는 다시 돌리지 않는다
# - 그만두려면 runs_full\3D_취소.txt 를 만든다 (기다리는 중일 때만). 기록: runs_full\대기열_기록.log, runs_full\<부재>_3D_실행.log
# - P2 하행은 전용 스크립트(p2sb_3d_after_detect.ps1)가 따로 있다
# - (11/17 11시 보강) 3D 를 시작하기 전에 SfM·잇기(sfm_only.py)가 돌고 있지 않고 남은 메모리가 NeedFreeMB(기본 4,500 MB) 이상으로 3분 이어질
#   때까지 기다린다 (최대 MemWaitHours 시간, 그 뒤에는 그냥 진행). P2 상행 탐지가 메모리를 3 GB 쯤 써서(S1 은 1.3 GB), 잇기·탐지와 겹치면
#   3D 단계(최대 3 GB)까지 16 GB 가 꽉 차 메모리 감시가 잇기를 죽이기 때문.
#   여러 부재의 대기가 같은 순간에 시작하지 않게 부재마다 다르게 조금 기다린 뒤 다시 확인한다
param([Parameter(Mandatory = $true)][string]$Elem, [Parameter(Mandatory = $true)][string]$Key, [Parameter(Mandatory = $true)][string]$Folder,
      [double]$JoinWaitHours = 12, [int]$NeedFreeMB = 4500, [double]$MemWaitHours = 8, [switch]$DryRun)
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$DATA_CANDIDATES = @((Join-Path $PROG "데이터"), "C:\CivilVision\data")
$WORK = Join-Path $PROG "runs_full"
$QLOG = Join-Path $WORK "대기열_기록.log"
$BASE = "C:\odm_projects\pieces\$Key"
$JOINED = "${BASE}_j"
$MARKER = "C:\odm_projects\sfm\$Key\join_done.txt"
$JSON = Join-Path $WORK "$Elem\2d\${Elem}_cracks.json"
$REPORT = Join-Path $WORK "$Elem\결과\${Elem}_결과보고서.pptx"
$CANCEL = Join-Path $WORK "3D_취소.txt"
$MinFreeMB = 700
$env:PYTHONIOENCODING = "utf-8"
$env:CUDA_VISIBLE_DEVICES = "-1"
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

function Note($m) {
    if ($DryRun) { "[시험] $m" } else { Add-Content -Path $QLOG -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm') $m" -Encoding utf8 }
}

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

function Test-Other3D {
    return @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'bridgecrack\.py' -and $_.CommandLine -match '--redo project' }).Count -gt 0
}

function Test-Sfm {
    return @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'sfm_only\.py' }).Count -gt 0
}

# 다른 부재의 3D 단계가 없고, SfM·잇기(sfm_only.py)가 돌고 있지 않고, 남은 메모리가 NeedFreeMB 이상으로 3분 이어질 때까지 기다린다
# (MemWaitHours 가 지나면 3D 가 없기만 하면 진행). SfM·잇기와 겹치지 않게 한 까닭: 탐지 3 GB + 잇기 4 GB + 3D 3 GB 면 16 GB 가 꽉 차
# 메모리 감시가 잇기를 죽인다 (11/17 10~11시에 두 번 아슬아슬했음)
function Wait-Turn {
    $t0 = Get-Date; $okCount = 0; $said3d = $false; $saidMem = $false; $saidSfm = $false
    $stagger = (@{ "HC-S1-SB" = 0; "HC-P2-NB" = 45; "HC-P2-BR" = 90 })[$Elem]
    if ($null -eq $stagger) { $stagger = 20 }
    while ($true) {
        if (Test-Path -LiteralPath $CANCEL) { Note "$Elem 3D 대기 취소 (3D_취소.txt)"; exit 0 }
        if (Test-Other3D) {
            if (-not $said3d) { Note "$Elem 3D: 다른 부재의 3D 단계가 끝나기를 기다림"; $said3d = $true }
            $okCount = 0; Start-Sleep -Seconds 120; continue
        }
        $freeMB = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024)
        $late = ((Get-Date) - $t0).TotalHours -ge $MemWaitHours
        $sfm = Test-Sfm
        if (($freeMB -ge $NeedFreeMB -and -not $sfm) -or $late) { $okCount++ }
        else {
            if ($sfm -and -not $saidSfm) { Note "$Elem 3D: SfM·잇기(sfm_only.py)가 끝나기를 기다림 (최대 $MemWaitHours 시간)"; $saidSfm = $true }
            elseif (-not $sfm -and -not $saidMem) { Note "$Elem 3D: 남은 메모리가 $NeedFreeMB MB 이상이 되기를 기다림 (지금 $freeMB MB, 최대 $MemWaitHours 시간)"; $saidMem = $true }
            $okCount = 0
        }
        if ($okCount -ge 3) {
            Start-Sleep -Seconds $stagger
            if (-not (Test-Other3D)) {
                if ($late) { Note "$Elem 3D: 메모리가 $MemWaitHours 시간 동안 나지 않았지만 진행 (남은 메모리 $freeMB MB)" }
                return
            }
            $okCount = 0
        }
        Start-Sleep -Seconds 60
    }
}

Note "$Elem 3D 대기 시작 (PID $PID): 탐지 결과와 세운 모델($BASE, 잇기 결과가 있으면 ${Key}_j)이 준비되면 3D 단계부터"
while (-not ((Test-Path -LiteralPath $JSON) -and (Test-Path -LiteralPath (Join-Path $BASE "piece_align.json")))) {
    if (Test-Path -LiteralPath $CANCEL) { Note "$Elem 3D 대기 취소 (3D_취소.txt)"; exit 0 }
    if ($DryRun) { Note "${Elem}:탐지 결과나 세운 모델이 아직 없음 (탐지 결과 $(Test-Path -LiteralPath $JSON), 모델 $(Test-Path -LiteralPath (Join-Path $BASE 'piece_align.json'))) - 실제로는 여기서 기다림"; exit 0 }
    Start-Sleep -Seconds 120
}
if ((Test-Path -LiteralPath $REPORT) -and (Get-Item -LiteralPath $REPORT).LastWriteTime -gt (Get-Item -LiteralPath $JSON).LastWriteTime) {
    Note "$Elem 3D: 결과보고서가 이미 있어(탐지 결과보다 새것) 다시 돌리지 않음"
    exit 0
}
if (-not $DryRun) { Start-Sleep -Seconds 120 }   # 탐지 프로세스가 엑셀까지 쓰고 끝나도록 잠깐 둠
# 세운 모델이 여러 덩어리면 '잇기' 결과를 기다림
$nj = @(& $PY -X utf8 (Join-Path $PROG "tools\model_needs_join.py") $BASE 2>$null)
if ($nj.Count -ge 1 -and "$($nj[0])".Trim() -eq 'yes') {
    if (-not (Test-Path -LiteralPath $MARKER)) {
        Note "$Elem 3D: 세운 모델이 여러 덩어리라 잇기 결과(join_done.txt)를 기다림 - 최대 $JoinWaitHours 시간 ($($nj[1]))"
        $t0 = Get-Date
        while (-not (Test-Path -LiteralPath $MARKER) -and ((Get-Date) - $t0).TotalHours -lt $JoinWaitHours) {
            if (Test-Path -LiteralPath $CANCEL) { Note "$Elem 3D 대기 취소 (3D_취소.txt)"; exit 0 }
            if ($DryRun) { Note "${Elem}:실제로는 여기서 잇기 결과를 기다림"; break }
            Start-Sleep -Seconds 120
        }
        if (-not (Test-Path -LiteralPath $MARKER)) { Note "$Elem 3D: 잇기 결과가 $JoinWaitHours 시간 안에 나오지 않아 지금 있는 모델로 진행" }
    }
    if (Test-Path -LiteralPath $MARKER) { Note "$Elem 3D: 잇기 기록 - $((Get-Content -LiteralPath $MARKER -Encoding UTF8 -TotalCount 1))" }
}
# 모델 후보 고르기
$have = @(@($JOINED, $BASE) | Where-Object { Test-Path -LiteralPath (Join-Path $_ "piece_align.json") })
$MODEL = $BASE
if ($have.Count -gt 1) {
    $pickOut = @(& $PY -X utf8 (Join-Path $PROG "tools\pick_piece_model.py") @have 2>$null)
    foreach ($line in @($pickOut | Select-Object -SkipLast 1)) { Note "$Elem 3D 모델 후보: $line" }
    $last = if ($pickOut.Count) { "$($pickOut[-1])".Trim() } else { "" }
    if ($last -and (Test-Path -LiteralPath (Join-Path $last "piece_align.json"))) { $MODEL = $last }
    else { $MODEL = $have[0]; Note "$Elem 3D: 모델 고르기를 못 해 $MODEL 을 씀" }
}
# 다른 부재의 3D 단계가 돌고 있거나 메모리가 모자라면 기다림
if ($DryRun) {
    Note "${Elem}:실제로는 여기서 차례를 기다림 - 다른 부재의 3D 단계 $(if (Test-Other3D) { '도는 중' } else { '없음' }), SfM·잇기 $(if (Test-Sfm) { '도는 중' } else { '없음' }), 남은 메모리 $([math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024)) MB (필요 $NeedFreeMB MB)"
}
else { Wait-Turn }
$photos = $null
foreach ($d in $DATA_CANDIDATES) { $p = Join-Path $d $Folder; if (Test-Path -LiteralPath $p) { $photos = $p; break } }
if (-not $photos) { Note "$Elem 3D: 사진 폴더를 찾지 못해 그만둠"; exit 1 }
$argList = @("-X", "utf8", "-u", "`"$PROG\bridgecrack.py`"", "`"$photos`"", "--bridge", "HC", "--element", $Elem,
             "--work", "`"$WORK`"", "--odm-project", $MODEL, "--redo", "project", "--no-ask")
if ($DryRun) { Note "${Elem}:실제로는 이 명령을 돌림 - $PY $($argList -join ' ')"; exit 0 }
for ($try = 1; $try -le 3; $try++) {
    $p = Start-Process -FilePath $PY -ArgumentList $argList -WorkingDirectory $PROG -WindowStyle Hidden -PassThru `
         -RedirectStandardOutput (Join-Path $WORK "${Elem}_3D_실행.log") -RedirectStandardError (Join-Path $WORK "${Elem}_3D_오류.log")
    $null = $p.Handle
    try { $p.PriorityClass = 'BelowNormal' } catch {}
    Note "$Elem 3D 시작 ($try 번째, PID $($p.Id), 세운 모델 $MODEL, 탐지 결과 $([math]::Round((Get-Item -LiteralPath $JSON).Length / 1MB)) MB)"
    $peak = 0; $low = 0; $killed = $false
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
            Note "$Elem 3D 멈춤 ($try 번째): 남은 메모리 $freeMB MB < $MinFreeMB MB 가 2분 이어짐 (3D 쪽 $([math]::Round($ws / 1GB, 1)) GB) - 30분 뒤 다시 시도 (최대 3번)"
            & taskkill.exe /PID $p.Id /T /F | Out-Null
            $killed = $true
            break
        }
    }
    if (-not $killed) {
        Note "$Elem 3D 끝 (종료 코드 $($p.ExitCode), 메모리 최대 $([math]::Round($peak / 1GB, 1)) GB) - 결과 runs_full\$Elem\결과"
        exit 0
    }
    Start-Sleep -Seconds 1800
    if ($try -lt 3) { Wait-Turn }
}
Note "$Elem 3D: 메모리 부족으로 3번 멈춰 그만둠 - 다른 작업이 끝난 뒤 같은 명령으로 다시"
exit 1
