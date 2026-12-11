# 2026-11-17 SfM 실험 e4: 2차 매칭 (세션과 떨어진 프로세스, 낮은 우선순위)
#   e2(번들 조정에 GPS 안 씀)로 세운 모델에서 사진마다 '바라본 지점'을 구해 그 지점이 가까운 사진끼리 다시 매칭 -> 트랙 -> 재구성
#   (tools\sfm_second_pass.py). 가까이서 같은 면을 봤어도 촬영 시각이 떨어진 사진 묶음이 서로 이어지지 않던 것을 고치려는 것.
# 끝나면 piece_align.py 로 세운 모델(C:\odm_projects\pieces\hc_p2_sb_e4)과 구간별 축척 표(p2sb_e4\scale_by_window.txt)를 만든다.
# 기록: C:\odm_projects\_exp\sfm_experiments_1117.log. 남은 메모리가 800 MB 아래로 90초 이어지면 스스로 멈춘다.
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$IMG = "C:\odm_projects\full\hc_p2_sb\images"
$QR = Join-Path $PROG "runs_full\_QR검출\HC-P2-SB_QR태그.csv"
$LOG = "C:\odm_projects\_exp\sfm_experiments_1117.log"
$SRC = "C:\odm_projects\_exp\p2sb_e1\opensfm"          # 특징점·exif 가 있는 곳
$MODEL = "C:\odm_projects\pieces\hc_p2_sb_e2"          # 바라본 지점을 구할 세운 모델
$DIR = "C:\odm_projects\_exp\p2sb_e4"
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

New-Item -ItemType Directory -Force -Path $DIR | Out-Null
Note "e4 start (PID $PID): second-pass matching by look-at points of $MODEL"
if (-not (Test-Path -LiteralPath "$DIR\opensfm\config.yaml")) {
    # (02:20 에 실제로 돌린 것은 인자 순서가 <src> <model> <out> 이던 첫 판. 02:30 에 도구의 인자를 지금 모양으로 바꿈 - 하는 일은 같음)
    $ok = Run-Guarded 'cmd.exe' "/c $PY -X utf8 $PROG\tools\sfm_second_pass.py $SRC $DIR\opensfm --model $MODEL > $DIR\prepare.log 2>&1" $PROG "e4 prepare"
}
if (-not (Test-Path -LiteralPath "$DIR\opensfm\config.yaml")) { Note "e4: prepare failed - see $DIR\prepare.log"; exit 1 }
if (-not (Test-Path -LiteralPath "$DIR\opensfm\reconstruction.json")) {
    $bat = @"
@echo off
rem 2026-11-17: experiment e4 - second-pass matching (neighbors by look-at points of the e2 model), then tracks + reconstruct
set ODM_NONINTERACTIVE=1
cd /d C:\ODM
call C:\ODM\win32env.bat
set PATH=%PATH%;C:\ODM\SuperBuild\install\bin
set PYTHONPATH=%PYTHONPATH%;C:\ODM\SuperBuild\install\lib\python3.12\dist-packages;C:\ODM\SuperBuild\install\lib\python3\dist-packages;C:\ODM\SuperBuild\install\bin\opensfm
set DS=$DIR\opensfm
echo === %date% %time% match_features
call C:\ODM\SuperBuild\install\bin\opensfm\bin\opensfm.bat match_features %DS%
if errorlevel 1 exit /b 1
echo === %date% %time% create_tracks
call C:\ODM\SuperBuild\install\bin\opensfm\bin\opensfm.bat create_tracks %DS%
if errorlevel 1 exit /b 1
echo === %date% %time% reconstruct
call C:\ODM\SuperBuild\install\bin\opensfm\bin\opensfm.bat reconstruct %DS%
echo === %date% %time% done (exit %errorlevel%)
"@
    [IO.File]::WriteAllText("$DIR\run_e4.bat", $bat, [Text.Encoding]::ASCII)
    $ok = Run-Guarded 'cmd.exe' "/c $DIR\run_e4.bat > $DIR\run_e4.log 2>&1" $DIR "e4 match+tracks+reconstruct"
}
if (-not (Test-Path -LiteralPath "$DIR\opensfm\reconstruction.json")) { Note "e4: no reconstruction.json"; exit 1 }
$out = "C:\odm_projects\pieces\hc_p2_sb_e4"
$ok = Run-Guarded 'cmd.exe' "/c $PY -X utf8 -u $PROG\piece_align.py $DIR\opensfm $IMG $out --qr $QR > $DIR\piece_align.log 2>&1" $PROG "e4 piece_align"
$ok = Run-Guarded 'cmd.exe' "/c $PY -X utf8 $PROG\tools\piece_scale_drift.py $out $IMG 100 > $DIR\scale_by_window.txt 2>&1" $PROG "e4 drift table"
Note "e4 : piece_align -> $out (log $DIR\piece_align.log), scale by window -> $DIR\scale_by_window.txt"
