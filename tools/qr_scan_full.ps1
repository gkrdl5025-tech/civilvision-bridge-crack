# 전체 사진 4묶음에서 QR 태그 찾기 (2026-11-15) -> runs_full\_QR검출\<부재>_QR태그.csv
# - QR 찾기(qr_gcp.py find)는 bridgecrack 단계에 없어서 전체 분석이 끝나도 자동으로 안 돈다. CPU 만 쓰므로 ODM(그래픽카드)과
#   같이 돌려도 되고, 우선순위를 낮춰(BelowNormal) ODM 을 방해하지 않게 한다. 4묶음을 동시에 (1묶음 1~2시간)
# - 결과는 태그 대응을 위치로 찾을 때(tag_georef.py --auto-map) 씀. 전체 분석 결과를 바꿔 넣을 때 runs\<부재>\결과\ 로 옮김
# - Claude 세션과 떨어지게 WMI 로 띄운다 (tools\start_queue.ps1 과 같은 이유)
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$DATA = "C:\CivilVision\bridge-crack\데이터"
$OUT = Join-Path $PROG "runs_full\_QR검출"
New-Item -ItemType Directory -Force $OUT | Out-Null
$LOG = Join-Path $OUT "QR검출_기록.log"
$env:PYTHONIOENCODING = "utf-8"
function Note($m) { Add-Content -Path $LOG -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm') $m" -Encoding utf8 }
$jobs = @(
    @("HC-P2-SB", "hucheon p2 southbound lane"),
    @("HC-S1-SB", "hucheon s1 southbound lane half"),
    @("HC-P2-NB", "hucheon p2 northbound lane"),
    @("HC-P2-BR", "hucheon p2 north,southbound lane bridge")
)
$procs = @()
foreach ($j in $jobs) {
    $elem, $folder = $j[0], (Join-Path $DATA $j[1])
    $csv = Join-Path $OUT "${elem}_QR태그.csv"
    $p = Start-Process -FilePath $PY -ArgumentList @("-X", "utf8", "-u", "`"$PROG\qr_gcp.py`"", "find", "`"$folder`"", "`"$csv`"") `
         -WorkingDirectory $PROG -RedirectStandardOutput (Join-Path $OUT "${elem}_진행.log") `
         -RedirectStandardError (Join-Path $OUT "${elem}_오류.log") -WindowStyle Hidden -PassThru
    $null = $p.Handle
    try { $p.PriorityClass = "BelowNormal" } catch {}
    Note "$elem 시작 (PID $($p.Id)) $folder"
    $procs += , @($elem, $p)
}
foreach ($e in $procs) {
    $e[1].WaitForExit()
    Note "$($e[0]) 끝 (종료 코드 $($e[1].ExitCode))"
}
Note "모두 끝"
