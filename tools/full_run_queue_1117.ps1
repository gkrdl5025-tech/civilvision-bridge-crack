# 전체 사진 분석 대기열 (2026-11-17 다시 만듦): 재학습이 끝나기를 기다린 뒤 차례대로 균열 탐지까지
#   P2 하행 -> S1 하행 절반 -> P2 상행 -> P2 교량(양방향)
# 예전 대기열(full_run_queue_rest.ps1)과 다른 점
# - 사진 폴더를 실행할 때마다 찾는다: 공모전\데이터 가 없으면 교량균열_자동분석\데이터 (11/17 00:00:57 에 데이터 폴더가
#   교량균열_자동분석 안으로 옮겨져, P2 하행 탐지가 827/1,546장에서 '사진 없음'으로 멈췄다. 예전 대기열은 사진 위치를 글자로 박아 두었음)
# - 탐지는 사진 한 장마다 저장하고 끊기면 이어서 하므로(crack_pipeline.py '중간 저장'), 실패하면 2분 뒤 같은 명령으로 2번까지 다시 한다
# - 3D 는 여기서 하지 않는다: P2 하행은 --until detect, 나머지는 runs_full\3D_나중에.txt 가 있어 탐지까지만.
#   3D 는 덩어리별로 세운 모델(piece_align.py)로 따로 돌린다 (README '덩어리별로 세우기')
# - runs_full\탐지_잠깐_멈춤.txt 가 있으면 그 파일이 없어질 때까지 다음 분석을 시작하지 않는다 (코드를 고치는 동안 잠깐 세워 두는 용도,
#   대기열이 시작하고 90분이 지나면 파일이 있어도 진행)
# - 한 번에 하나만 돌려 그래픽카드를 나눠 쓰지 않는다. 띄우기: tools\start_queue_1117.ps1 (WMI 로 세션과 떨어진 프로세스)
# - 기록: runs_full\대기열_기록.log, 분석마다 runs_full\<부재>_전체사진_PID.txt · _실행.log · _오류.log
# ※ 분석이 도는 동안 사진 폴더(데이터)나 프로그램 폴더를 옮기거나 이름을 바꾸면 그 분석이 멈춘다 (이어서 하기는 되지만 다시 띄워야 함)
$PROG = "C:\CivilVision\bridge-crack"
$PY = "C:\CivilVision\venv\Scripts\python.exe"
$DATA_CANDIDATES = @("C:\CivilVision\data", (Join-Path $PROG "데이터"))
$WORK = Join-Path $PROG "runs_full"
$QLOG = Join-Path $WORK "대기열_기록.log"
$HOLD = Join-Path $WORK "탐지_잠깐_멈춤.txt"
$MIN_FREE_GB = 30
$START = Get-Date
$env:PYTHONIOENCODING = "utf-8"

function Note($m) { Add-Content -Path $QLOG -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm') $m" -Encoding utf8 }

function Find-Photos($name) {
    foreach ($d in $DATA_CANDIDATES) {
        $p = Join-Path $d $name
        if (Test-Path -LiteralPath $p) { return $p }
    }
    return $null
}

function Wait-Disk {
    while ($true) {
        $free = (Get-PSDrive C).Free / 1GB
        if ($free -ge $MIN_FREE_GB) { return }
        Note ("C: 남은 공간 {0:N0} GB < {1} GB - 10분 뒤 다시 봄" -f $free, $MIN_FREE_GB)
        Start-Sleep -Seconds 600
    }
}

function Wait-Hold {
    $said = $false
    while ((Test-Path -LiteralPath $HOLD) -and ((Get-Date) - $START).TotalMinutes -lt 90) {
        if (-not $said) { Note "탐지_잠깐_멈춤.txt 가 있어 기다림 (없어지면 진행, 대기열 시작 90분 뒤에는 그냥 진행)"; $said = $true }
        Start-Sleep -Seconds 20
    }
}

function Wait-Retrain {
    # 예전 대기열이 띄운 재학습(retrain\loop.py train)이 그래픽카드를 쓰고 있으면 끝날 때까지 기다림
    $said = $false
    while ($true) {
        $r = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'retrain\\loop\.py' }
        if (-not $r) { break }
        if (-not $said) { Note "재학습(PID $(($r.ProcessId | Sort-Object) -join ', '))이 끝나기를 기다림"; $said = $true }
        Start-Sleep -Seconds 30
    }
    if ($said) { Note "재학습 끝 (프로세스가 사라짐 - 결과는 runs_full\재학습_실행.log · retrain\정확도_기록.md)" }
}

function Run-Elem($elem, $folderName, $odm, $extra) {
    for ($try = 1; $try -le 3; $try++) {
        Wait-Hold
        Wait-Disk
        $photos = $null
        for ($k = 0; $k -lt 6 -and -not $photos; $k++) {
            $photos = Find-Photos $folderName
            if (-not $photos) { Note "$elem 사진 폴더 '$folderName' 를 찾지 못함 ($($DATA_CANDIDATES -join ' / ')) - 10분 뒤 다시 봄"; Start-Sleep -Seconds 600 }
        }
        if (-not $photos) { Note "$elem 건너뜀: 사진 폴더를 1시간 동안 찾지 못함"; return }
        $argList = @("-X", "utf8", "-u", "`"$PROG\bridgecrack.py`"", "`"$photos`"", "--bridge", "HC", "--element", $elem,
                     "--work", "`"$WORK`"", "--odm-project", $odm, "--no-ask") + $extra
        $p = Start-Process -FilePath $PY -ArgumentList $argList -WorkingDirectory $PROG -WindowStyle Hidden -PassThru `
             -RedirectStandardOutput (Join-Path $WORK "${elem}_전체사진_실행.log") -RedirectStandardError (Join-Path $WORK "${elem}_전체사진_오류.log")
        $null = $p.Handle  # 끝난 뒤 종료 코드를 읽으려면 미리 잡아 둬야 함
        Set-Content -Path (Join-Path $WORK "${elem}_전체사진_PID.txt") -Value "$($p.Id) $(Get-Date -Format 'yyyy-MM-dd HH:mm')" -Encoding utf8
        Note "$elem 시작 (PID $($p.Id), $try 번째, 사진 $photos)"
        $p.WaitForExit()
        Note "$elem 끝 (종료 코드 $($p.ExitCode))"
        if ($p.ExitCode -eq 0) { return }
        if ($try -lt 3) { Note "$elem 실패 - 2분 뒤 같은 명령으로 다시 (탐지는 끝난 사진을 건너뛰고 이어서 함)"; Start-Sleep -Seconds 120 }
    }
    Note "$elem 3번 실패 - 다음으로 넘어감 (runs_full\$elem\결과\logs 확인)"
}

Note "대기열 시작 (PID $PID, full_run_queue_1117): [재학습 기다림] -> HC-P2-SB(탐지까지) -> HC-S1-SB -> HC-P2-NB -> HC-P2-BR (모두 탐지까지, 3D 는 따로)"
Wait-Retrain
Run-Elem "HC-P2-SB" "hucheon p2 southbound lane" "C:\odm_projects\full\hc_p2_sb" @("--until", "detect")
Run-Elem "HC-S1-SB" "hucheon s1 southbound lane half" "C:\odm_projects\full\hc_s1_sb" @()
Run-Elem "HC-P2-NB" "hucheon p2 northbound lane" "C:\odm_projects\full\hc_p2_nb" @()
Run-Elem "HC-P2-BR" "hucheon p2 north,southbound lane bridge" "C:\odm_projects\full\hc_p2_br" @()
Note "대기열 끝"
