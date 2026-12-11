# 2026-11-17 나머지 부재의 SfM 만 돌려 덩어리별로 세운 모델까지 (sfm_only.py) - P2 상행 -> S1 하행 절반 -> P2 교량
# - 그래픽카드를 쓰지 않는다 (CPU 만) - 탐지 대기열과 같이 돈다. 낮은 우선순위, 남은 메모리가 800 MB 아래로 90초 이어지면 그 부재를 멈춤
#   (sfm_only.py 는 끝난 단계를 건너뛰므로 나중에 같은 명령으로 이어서 하면 됨)
# - SfM 실험(run_sfm_experiments_1117.ps1)이 돌고 있으면 끝날 때까지 기다린다 (CPU·메모리를 나눠 쓰지 않게)
# - 추가 옵션은 C:\odm_projects\sfm\options.txt 한 줄 (예: --optimize-cameras) - 실험 e2·e3 결과로 정함. 없으면 기본 (번들 조정에 GPS 안 씀)
# - 결과: C:\odm_projects\sfm\<부재>\ (OpenSfM), C:\odm_projects\pieces\<부재>\ (세운 모델), 기록: C:\odm_projects\sfm\sfm_others_1117.log
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$DATA_CANDIDATES = @((Join-Path $PROG "데이터"), "C:\CivilVision\data")
$ROOT = "C:\odm_projects\sfm"
$LOG = Join-Path $ROOT "sfm_others_1117.log"
$MinFreeMB = 800
$env:PYTHONIOENCODING = "utf-8"
$env:CUDA_VISIBLE_DEVICES = "-1"
New-Item -ItemType Directory -Force -Path $ROOT | Out-Null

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

Note "start (PID $PID): HC-P2-NB -> HC-S1-SB -> HC-P2-BR (SfM only + piece_align)"
$said = $false
while (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'run_sfm_(experiments|e\d+)_1117\.ps1' }) {
    if (-not $said) { Note "waiting for the SfM experiments (e2/e3) to finish"; $said = $true }
    Start-Sleep -Seconds 60
}
$jobs = @(
    @{ elem = "HC-P2-NB"; key = "hc_p2_nb"; folder = "hucheon p2 northbound lane" },
    @{ elem = "HC-S1-SB"; key = "hc_s1_sb"; folder = "hucheon s1 southbound lane half" },
    @{ elem = "HC-P2-BR"; key = "hc_p2_br"; folder = "hucheon p2 north,southbound lane bridge" }
)
foreach ($j in $jobs) {
    $photos = $null
    foreach ($d in $DATA_CANDIDATES) { $p = Join-Path $d $j.folder; if (Test-Path -LiteralPath $p) { $photos = $p; break } }
    if (-not $photos) { Note "$($j.elem): photo folder not found - skipped"; continue }
    $out = Join-Path $ROOT $j.key
    $model = "C:\odm_projects\pieces\$($j.key)"
    if (Test-Path -LiteralPath (Join-Path $model "piece_align.json")) { Note "$($j.elem): model already exists ($model) - skipped"; continue }
    # 메모리가 모자라 멈춘 경우에는 20분 뒤 같은 부재를 다시 시도한다 (sfm_only.py 는 끝난 단계를 건너뜀). 최대 8번
    for ($try = 1; $try -le 8; $try++) {
        # 이미 같은 부재의 sfm_only 가 돌고 있으면 (다른 진행기가 띄운 것) 끝날 때까지 기다림 - 같은 폴더를 둘이 건드리지 않게
        while (Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'sfm_only\.py' -and $_.CommandLine -match [regex]::Escape($j.key) }) { Start-Sleep -Seconds 60 }
        if (Test-Path -LiteralPath (Join-Path $model "piece_align.json")) { break }
        $extra = ""
        $optFile = Join-Path $ROOT "options.txt"
        if (Test-Path -LiteralPath $optFile) { $extra = (Get-Content -LiteralPath $optFile -TotalCount 1).Trim() }
        $qr = Join-Path $PROG "runs_full\_QR검출\$($j.elem)_QR태그.csv"
        $argLine = "-X utf8 -u `"$PROG\sfm_only.py`" `"$photos`" $out --model $model --qr `"$qr`" $extra"
        $p = Start-Process -FilePath $PY -ArgumentList $argLine -WorkingDirectory $PROG -WindowStyle Hidden -PassThru `
             -RedirectStandardOutput (Join-Path $ROOT "$($j.key)_run_$try.log") -RedirectStandardError (Join-Path $ROOT "$($j.key)_run_err_$try.log")
        $null = $p.Handle
        try { $p.PriorityClass = 'BelowNormal' } catch {}
        Note "$($j.elem) start (try $try): PID $($p.Id), options '$extra'"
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
                Note "$($j.elem) STOP (try $try): free RAM $freeMB MB < $MinFreeMB MB for 90 s (RAM $wsMB MB) - killed so detection keeps running; retry in 20 min"
                & taskkill.exe /PID $p.Id /T /F | Out-Null
                $killed = $true
                break
            }
        }
        if (-not $killed) {
            Note "$($j.elem) end (try $try): exit code $($p.ExitCode), peak RAM $peakMB MB, model exists: $(Test-Path -LiteralPath (Join-Path $model 'piece_align.json'))"
            break
        }
        Start-Sleep -Seconds 1200
    }
}
Note "end"
