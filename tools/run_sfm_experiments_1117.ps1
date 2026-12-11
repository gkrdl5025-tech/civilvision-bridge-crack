# 2026-11-17 SfM 실험 e2 -> e3 을 차례로 (낮은 우선순위, 세션과 떨어진 프로세스로 띄움: WMI)
#   e2 = 사진 GPS 를 번들 조정에 쓰지 않음, e3 = e2 + 카메라 내부값 보정. 둘 다 e1 의 매칭·트랙으로 재구성만 다시 (각 1~1.5시간)
# 끝날 때마다: piece_align.py 로 세운 모델을 만들고(C:\odm_projects\pieces\hc_p2_sb_<실험>), 구간별 축척(드론 상대 고도 기준,
#   tools\piece_scale_drift.py)을 C:\odm_projects\_exp\p2sb_<실험>\scale_by_window.txt 에 적는다. 기록: C:\odm_projects\_exp\sfm_experiments_1117.log
# 준비(자료 폴더·실행 파일 만들기)는 2026-11-17 01:2x 에 한 번 함: e1 의 tracks.csv·카메라·exif 를 가져오고 config.yaml 두 줄만 바꿈
# - 남은 메모리가 800 MB 아래로 90초 이어지면 그 실험을 스스로 멈춘다 (탐지가 같이 돌고 있음)
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$IMG = "C:\odm_projects\full\hc_p2_sb\images"
$QR = Join-Path $PROG "runs_full\_QR검출\HC-P2-SB_QR태그.csv"
$LOG = "C:\odm_projects\_exp\sfm_experiments_1117.log"
$MinFreeMB = 800
$env:PYTHONIOENCODING = "utf-8"
$env:CUDA_VISIBLE_DEVICES = "-1"

function Note($m) { Add-Content -Path $LOG -Value ("{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) -Encoding utf8 }

function Get-Tree($rootId) {
    $all = Get-CimInstance Win32_Process | Select-Object ProcessId, ParentProcessId, Name, WorkingSetSize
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

function Run-Guarded($exe, $argLine, $dir, $name) {
    $p = Start-Process -FilePath $exe -ArgumentList $argLine -WorkingDirectory $dir -WindowStyle Hidden -PassThru
    $null = $p.Handle
    try { $p.PriorityClass = 'BelowNormal' } catch {}
    Note "$name start: PID $($p.Id)"
    $low = 0; $peakMB = 0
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
            Note "$name STOP: free RAM $freeMB MB < $MinFreeMB MB for 90 s (RAM $wsMB MB) - killed so detection keeps running"
            & taskkill.exe /PID $p.Id /T /F | Out-Null
            Start-Sleep -Seconds 3
            return $false
        }
    }
    Note "$name end: exit code $($p.ExitCode), peak RAM $peakMB MB"
    return ($p.ExitCode -eq 0)
}

Note "SfM experiments start (PID $PID): e2 (no GPS in bundle) -> e3 (no GPS + camera self-calibration)"
foreach ($x in 'e2', 'e3') {
    $dir = "C:\odm_projects\_exp\p2sb_$x"
    $rec = "$dir\opensfm\reconstruction.json"
    if (-not (Test-Path -LiteralPath $rec)) {
        $ok = Run-Guarded 'cmd.exe' "/c $dir\run_${x}_reconstruct.bat > $dir\run_${x}_reconstruct.log 2>&1" $dir "$x reconstruct"
        if (-not (Test-Path -LiteralPath $rec)) { Note "$x : no reconstruction.json - skipped"; continue }
    }
    $out = "C:\odm_projects\pieces\hc_p2_sb_$x"
    # 경로에 공백이 없어 따옴표 없이 넘김 (cmd /c 안의 따옴표 처리 문제를 피함)
    $ok = Run-Guarded 'cmd.exe' "/c $PY -X utf8 -u $PROG\piece_align.py $dir\opensfm $IMG $out --qr $QR > $dir\piece_align.log 2>&1" $PROG "$x piece_align"
    $ok = Run-Guarded 'cmd.exe' "/c $PY -X utf8 $PROG\tools\piece_scale_drift.py $out $IMG 100 > $dir\scale_by_window.txt 2>&1" $PROG "$x drift table"
    Note "$x : piece_align -> $out (log $dir\piece_align.log), scale by window -> $dir\scale_by_window.txt"
}
Note "SfM experiments end"
