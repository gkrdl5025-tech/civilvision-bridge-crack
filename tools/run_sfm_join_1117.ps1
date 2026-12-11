# 2026-11-17 나머지 부재의 '잇기': 세운 모델이 여러 덩어리로 갈린 부재를 세운 모델의 좌표계에서 다시 매칭·재구성해 <모델>_j 를 만든다
#   (sfm_only.py --join-pass). P2 상행이 6덩어리(433·363·211·181·140·36장)로 나와서 만듦 - README '덩어리별로 세우기'의 '잇기'.
# - 차례: P2 상행 -> S1 -> P2 교량. 덩어리가 하나뿐인 부재는 몇 초 만에 '필요 없음'으로 끝난다 (join_done.txt 만 남김)
# - 먼저 돌던 SfM 진행기(run_sfm_others_1117.ps1)가 끝난 뒤에 시작한다 (CPU·메모리를 나눠 쓰지 않게). 그 진행기가 아직 만들지 않은
#   부재(세운 모델이 없음)는 건너뛴다
# - 그래픽카드를 쓰지 않는다 (CPU 만). 낮은 우선순위, 남은 메모리가 800 MB 아래로 90초 이어지면 그 부재를 멈추고 20분 뒤 다시 (최대 8번,
#   sfm_only.py 는 끝난 단계를 건너뜀)
# - 끝나면(성공이든 실패든) C:\odm_projects\sfm\<부재>\join_done.txt 가 있다 - 부재별 3D 대기(run_3d_pick.ps1)가 이것을 기다린다
# - 띄우기: tools\start_followups_1117.ps1 (세션과 떨어진 프로세스). 기록: C:\odm_projects\sfm\sfm_join_1117.log
# - 부재 하나만 지금 바로: -Only hc_p2_nb -NoWait (다른 SfM 과 같이 돌게 됨 - 메모리 감시는 그대로. 11/17 08:15 에 P2 상행을 이렇게 먼저 돌림:
#   잇기가 실제로 되는지를 일찍 보려는 것. 전체 진행기는 그 부재에 join_done.txt 가 있으면 건너뛰고, 돌고 있으면 끝날 때까지 기다림)
#   -MinFree 1300 처럼 주면 남은 메모리 기준을 올린다 (다른 SfM 과 같이 돌 때 이쪽이 먼저 물러나게)
param([string]$Only = "", [switch]$NoWait, [int]$MinFree = 800)
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$DATA_CANDIDATES = @((Join-Path $PROG "데이터"), "C:\CivilVision\data")
$ROOT = "C:\odm_projects\sfm"
$LOG = Join-Path $ROOT "sfm_join_1117.log"
$MinFreeMB = $MinFree
$env:PYTHONIOENCODING = "utf-8"
$env:CUDA_VISIBLE_DEVICES = "-1"

function Note($m) { Add-Content -Path $LOG -Value ("{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) -Encoding utf8 }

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

$jobs = @(
    @{ elem = "HC-P2-NB"; key = "hc_p2_nb"; folder = "hucheon p2 northbound lane" },
    @{ elem = "HC-S1-SB"; key = "hc_s1_sb"; folder = "hucheon s1 southbound lane half" },
    @{ elem = "HC-P2-BR"; key = "hc_p2_br"; folder = "hucheon p2 north,southbound lane bridge" }
)
if ($Only) { $jobs = @($jobs | Where-Object { $_.key -eq $Only }) }
Note "start (PID $PID): join pass for $(($jobs | ForEach-Object { $_.elem }) -join ' -> ') (sfm_only.py --join-pass)$(if ($NoWait) { ' - not waiting for the other SfM runner' })"
if (-not $NoWait) {
    $said = $false
    while (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'run_sfm_others_1117\.ps1' }) {
        if (-not $said) { Note "waiting for run_sfm_others_1117.ps1 (S1 / P2 bridge SfM) to finish"; $said = $true }
        Start-Sleep -Seconds 60
    }
}
foreach ($j in $jobs) {
    $out = Join-Path $ROOT $j.key
    $model = "C:\odm_projects\pieces\$($j.key)"
    $marker = Join-Path $out "join_done.txt"
    if (Test-Path -LiteralPath $marker) { Note "$($j.elem): join_done.txt already there - skipped"; continue }
    if (-not (Test-Path -LiteralPath (Join-Path $model "piece_align.json"))) { Note "$($j.elem): no aligned model ($model) - skipped (nothing to join)"; continue }
    $photos = $null
    foreach ($d in $DATA_CANDIDATES) { $p = Join-Path $d $j.folder; if (Test-Path -LiteralPath $p) { $photos = $p; break } }
    if (-not $photos) { Note "$($j.elem): photo folder not found - skipped"; continue }
    $ok = $false
    for ($try = 1; $try -le 8; $try++) {
        while (Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'sfm_only\.py' -and $_.CommandLine -match [regex]::Escape($j.key) }) { Start-Sleep -Seconds 60 }
        if (Test-Path -LiteralPath $marker) { $ok = $true; break }
        $extra = ""
        $optFile = Join-Path $ROOT "options.txt"
        if (Test-Path -LiteralPath $optFile) { $extra = (Get-Content -LiteralPath $optFile -TotalCount 1).Trim() }
        $qr = Join-Path $PROG "runs_full\_QR검출\$($j.elem)_QR태그.csv"
        $argLine = "-X utf8 -u `"$PROG\sfm_only.py`" `"$photos`" $out --model $model --qr `"$qr`" $extra --join-pass"
        $p = Start-Process -FilePath $PY -ArgumentList $argLine -WorkingDirectory $PROG -WindowStyle Hidden -PassThru `
             -RedirectStandardOutput (Join-Path $ROOT "$($j.key)_join_$try.log") -RedirectStandardError (Join-Path $ROOT "$($j.key)_join_err_$try.log")
        $null = $p.Handle
        try { $p.PriorityClass = 'BelowNormal' } catch {}
        Note "$($j.elem) join start (try $try): PID $($p.Id), options '$extra --join-pass'"
        $low = 0; $peakMB = 0; $killed = $false
        while (-not $p.HasExited) {
            Start-Sleep -Seconds 30
            $tree = Get-Tree $p.Id
            foreach ($t in $tree) { try { $gp = Get-Process -Id $t.ProcessId -ErrorAction Stop; if ($gp.PriorityClass -ne 'BelowNormal') { $gp.PriorityClass = 'BelowNormal' } } catch {} }
            $sum = ($tree | Measure-Object WorkingSetSize -Sum).Sum
            if ($null -eq $sum) { $sum = 0 }
            $wsMB = [math]::Round($sum / 1MB)
            if ($wsMB -gt $peakMB) { $peakMB = $wsMB }
            $freeMB = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024)
            if ($freeMB -lt $MinFreeMB) { $low++ } else { $low = 0 }
            if ($low -ge 3) {
                Note "$($j.elem) join STOP (try $try): free RAM $freeMB MB < $MinFreeMB MB for 90 s (RAM $wsMB MB) - killed; retry in 20 min"
                & taskkill.exe /PID $p.Id /T /F | Out-Null
                $killed = $true
                break
            }
        }
        if (-not $killed) {
            $done = Test-Path -LiteralPath $marker
            Note "$($j.elem) join end (try $try): exit code $($p.ExitCode), peak RAM $peakMB MB, join_done.txt: $done, joined model exists: $(Test-Path -LiteralPath ($model + '_j\piece_align.json'))"
            if ($done) { $ok = $true }
            break
        }
        Start-Sleep -Seconds 1200
    }
    if (-not $ok -and -not (Test-Path -LiteralPath $marker)) {
        # 실패해도 3D 대기가 끝없이 기다리지 않게 표시를 남김 (있는 모델로 진행하게 됨)
        Set-Content -LiteralPath $marker -Value ("{0} join failed or gave up - see {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $LOG) -Encoding utf8
        Note "$($j.elem): join failed - wrote join_done.txt so the 3D stage goes on with the existing model"
    }
}
Note "end$(if ($Only) { " ($Only only)" })"
