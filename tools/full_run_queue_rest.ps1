# 전체 사진 분석 대기열 (2026-11-15): 차례대로
#   P2 하행(이어서) -> 재학습(학습·평가, 최종 결정·다시 보기 판정 반영) -> S1 하행 절반 -> P2 상행 -> P2 교량(양방향)
# - 11/15 첫 P2 실행(14:02)은 15:54 ODM 고밀도 점군(깊이맵 371장) 중에 대기 중이던 S1 대기와 함께 오류 기록 없이 사라졌다.
#   Claude 세션이 사용 한도로 멈춘 때와 겹쳐, 세션에서 띄운 프로세스가 세션과 함께 정리된 것으로 보인다.
#   그래서 이 대기열은 WMI(Win32_Process.Create)로 세션과 떨어진 프로세스로 띄운다 (tools\start_queue.ps1).
#   bridgecrack 은 --redo 없이 다시 돌리면 ODM 이 결과가 있는 단계를 건너뛰어 고밀도 점군부터 이어서 한다.
# - 한 번에 하나만 돌려 그래픽카드를 나눠 쓰지 않는다. ODM 고밀도 점군, 균열 탐지, 재학습이 모두 GPU(6 GB)를 써서
#   같이 돌면 메모리가 모자라 한쪽이 멈출 수 있다 (11/15 P2 고밀도 점군 중에 재학습을 같이 돌려 2.5 GB 를 더 써서 멈춤)
# - 분석마다 시작 전 C: 남은 공간이 $MIN_FREE_GB 보다 적으면 10분마다 다시 보며 기다린다 (사진 1,500장 ODM 이 약 50 GB)
# - 기록: runs_full\대기열_기록.log, 분석마다 runs_full\<부재>_전체사진_PID.txt · _실행.log · _오류.log
# - 지금 결과(runs\)는 그대로 두고 runs_full\ 에 만든다 (비교 후 바꿔 넣기). 예전 S1 대기(full_run_queue_s1.ps1)를 이것으로 바꿈
# - 중간에 멈추면 같은 bridgecrack 명령으로 이어서 됨 (결과 파일이 있는 단계는 건너뜀)
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$DATA = "C:\CivilVision\bridge-crack\데이터"
$WORK = Join-Path $PROG "runs_full"
$QLOG = Join-Path $WORK "대기열_기록.log"
$MIN_FREE_GB = 70
$env:PYTHONIOENCODING = "utf-8"

function Note($m) { Add-Content -Path $QLOG -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm') $m" -Encoding utf8 }

function Wait-Pid($id) { while (Get-Process -Id $id -ErrorAction SilentlyContinue) { Start-Sleep -Seconds 60 } }

function Wait-Disk {
    while ($true) {
        $free = (Get-PSDrive C).Free / 1GB
        if ($free -ge $MIN_FREE_GB) { return }
        Note ("C: 남은 공간 {0:N0} GB < {1} GB - 10분 뒤 다시 봄" -f $free, $MIN_FREE_GB)
        Start-Sleep -Seconds 600
    }
}

function Run-Py($name, $argList, $log, $err, $pidFile) {
    $p = Start-Process -FilePath $PY -ArgumentList $argList -WorkingDirectory $PROG -RedirectStandardOutput $log `
         -RedirectStandardError $err -WindowStyle Hidden -PassThru
    $null = $p.Handle  # 끝난 뒤 종료 코드를 읽으려면 미리 잡아 둬야 함
    if ($pidFile) { Set-Content -Path $pidFile -Value "$($p.Id) $(Get-Date -Format 'yyyy-MM-dd HH:mm')" -Encoding utf8 }
    Note "$name 시작 (PID $($p.Id))"
    $p.WaitForExit()
    Note "$name 끝 (종료 코드 $($p.ExitCode))"
}

function Run-Elem($elem, $photos, $odm) {
    Wait-Disk
    $argList = @("-X", "utf8", "-u", "`"$PROG\bridgecrack.py`"", "`"$photos`"", "--bridge", "HC", "--element", $elem,
                 "--work", "`"$WORK`"", "--odm-project", $odm, "--no-ask")
    Run-Py $elem $argList (Join-Path $WORK "${elem}_전체사진_실행.log") (Join-Path $WORK "${elem}_전체사진_오류.log") `
        (Join-Path $WORK "${elem}_전체사진_PID.txt")
}

Note "대기열 시작 (PID $PID): HC-P2-SB(이어서) -> 재학습 -> HC-S1-SB -> HC-P2-NB -> HC-P2-BR"
Run-Elem "HC-P2-SB" (Join-Path $DATA "hucheon p2 southbound lane") "C:\odm_projects\full\hc_p2_sb"
Run-Py "재학습" @("-X", "utf8", "-u", "`"$PROG\retrain\loop.py`"", "train") (Join-Path $WORK "재학습_실행.log") `
    (Join-Path $WORK "재학습_오류.log") $null
Run-Elem "HC-S1-SB" (Join-Path $DATA "hucheon s1 southbound lane half") "C:\odm_projects\full\hc_s1_sb"
Run-Elem "HC-P2-NB" (Join-Path $DATA "hucheon p2 northbound lane") "C:\odm_projects\full\hc_p2_nb"
Run-Elem "HC-P2-BR" (Join-Path $DATA "hucheon p2 north,southbound lane bridge") "C:\odm_projects\full\hc_p2_br"
Note "대기열 끝"
