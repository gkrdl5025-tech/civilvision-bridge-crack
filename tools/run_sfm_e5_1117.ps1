# 2026-11-17 SfM 실험 e5: 2차 매칭(e4 의 매칭·트랙) + 카메라 내부값 보정 (세션과 떨어진 프로세스, 낮은 우선순위)
#   e3 에서 카메라 내부값을 사진으로 보정하자 같은 벽이 두 겹으로 놓이던 문제가 크게 줄었다 (막히는 관측 광선 18 % -> 2 %).
#   e4 는 공칭 카메라로 2차 매칭만 한 것이라 재구성 도중에 멈추고, 그 트랙에 보정을 켠 e5 로 바꿨다.
#   카메라 출발값은 camera_calibration.json (e3 에서 얻은 focal 1.00191, k1 -0.036 ...), optimize_camera_parameters: true.
# 끝나면 piece_align.py 로 세운 모델(C:\odm_projects\pieces\hc_p2_sb_e5)과 구간별 축척 표(p2sb_e5\scale_by_window.txt)를 만든다.
# 기록: C:\odm_projects\_exp\sfm_experiments_1117.log. 남은 메모리가 800 MB 아래로 90초 이어지면 스스로 멈춘다.
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$IMG = "C:\odm_projects\full\hc_p2_sb\images"
$QR = Join-Path $PROG "runs_full\_QR검출\HC-P2-SB_QR태그.csv"
$LOG = "C:\odm_projects\_exp\sfm_experiments_1117.log"
$SRC = "C:\odm_projects\_exp\p2sb_e4\opensfm"          # 2차 매칭 결과(트랙)가 있는 곳
$DIR = "C:\odm_projects\_exp\p2sb_e5"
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

$ds = "$DIR\opensfm"
New-Item -ItemType Directory -Force -Path $ds | Out-Null
Note "e5 start (PID $PID): e4 tracks (second-pass matching) + camera self-calibration from camera_calibration.json"
foreach ($f in 'image_list.txt', 'reference_lla.json', 'tracks.csv') { if (-not (Test-Path -LiteralPath "$ds\$f")) { Copy-Item -LiteralPath "$SRC\$f" -Destination "$ds\$f" } }
if (-not (Test-Path -LiteralPath "$ds\exif")) { cmd /c mklink /J "$ds\exif" "$SRC\exif" | Out-Null }
# 카메라: camera_calibration.json 의 값을 출발값(= 사전값)으로
$cal = (Get-Content -LiteralPath (Join-Path $PROG "camera_calibration.json") -Encoding UTF8 -Raw | ConvertFrom-Json).ZenmuseP1
$cam = [ordered]@{ projection_type = "brown"; width = 8192; height = 5460 }
foreach ($k in 'focal_x', 'focal_y', 'c_x', 'c_y', 'k1', 'k2', 'p1', 'p2', 'k3') { $cam[$k] = [double]$cal.$k }
$key = "v2 dji zenmusep1 8192 5460 brown 0.9722"
[IO.File]::WriteAllText("$ds\camera_models.json", (@{ $key = $cam } | ConvertTo-Json -Depth 4), (New-Object Text.UTF8Encoding($false)))
$camP = [ordered]@{}; foreach ($k in $cam.Keys) { $camP[$k] = $cam[$k] }
foreach ($k in 'focal_x', 'focal_y', 'c_x', 'c_y', 'k1', 'k2', 'p1', 'p2', 'k3') { $camP["${k}_prior"] = [double]$cal.$k }
[IO.File]::WriteAllText("$ds\camera_models_overrides.json", (@{ $key = $camP } | ConvertTo-Json -Depth 4), (New-Object Text.UTF8Encoding($false)))
$cfg = Get-Content -LiteralPath "$SRC\config.yaml" | Where-Object { $_ -notmatch '^optimize_camera_parameters:' }
$cfg += "optimize_camera_parameters: true"
[IO.File]::WriteAllLines("$ds\config.yaml", $cfg, (New-Object Text.UTF8Encoding($false)))
if (-not (Test-Path -LiteralPath "$ds\reconstruction.json")) {
    $bat = @"
@echo off
rem 2026-11-17: experiment e5 - reconstruct with the e4 tracks (second-pass matching) and camera self-calibration
set ODM_NONINTERACTIVE=1
cd /d C:\ODM
call C:\ODM\win32env.bat
set PATH=%PATH%;C:\ODM\SuperBuild\install\bin
set PYTHONPATH=%PYTHONPATH%;C:\ODM\SuperBuild\install\lib\python3.12\dist-packages;C:\ODM\SuperBuild\install\lib\python3\dist-packages;C:\ODM\SuperBuild\install\bin\opensfm
set DS=$ds
echo === %date% %time% reconstruct
call C:\ODM\SuperBuild\install\bin\opensfm\bin\opensfm.bat reconstruct %DS%
echo === %date% %time% done (exit %errorlevel%)
"@
    [IO.File]::WriteAllText("$DIR\run_e5.bat", $bat, [Text.Encoding]::ASCII)
    $ok = Run-Guarded 'cmd.exe' "/c $DIR\run_e5.bat > $DIR\run_e5.log 2>&1" $DIR "e5 reconstruct"
}
if (-not (Test-Path -LiteralPath "$ds\reconstruction.json")) { Note "e5: no reconstruction.json"; exit 1 }
$out = "C:\odm_projects\pieces\hc_p2_sb_e5"
$ok = Run-Guarded 'cmd.exe' "/c $PY -X utf8 -u $PROG\piece_align.py $ds $IMG $out --qr $QR > $DIR\piece_align.log 2>&1" $PROG "e5 piece_align"
$ok = Run-Guarded 'cmd.exe' "/c $PY -X utf8 $PROG\tools\piece_scale_drift.py $out $IMG 100 > $DIR\scale_by_window.txt 2>&1" $PROG "e5 drift table"
Note "e5 : piece_align -> $out (log $DIR\piece_align.log), scale by window -> $DIR\scale_by_window.txt"
