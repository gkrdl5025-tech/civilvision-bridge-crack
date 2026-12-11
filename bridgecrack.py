"""
교량 균열 자동 분석 (통합 실행기)

드론 사진 폴더 하나만 주면 끝까지 자동으로 진행한다.
  1 scan    사진 정보(EXIF/DJI XMP) 읽기, 카메라 확인
  2 gps     엉터리 GPS 자동 탐지·보간 -> geo.txt
  3 odm     OpenDroneMap 3D 모델링 (카메라 고정값, 보정 GPS)
  4 detect  YOLO 균열 탐지·길이·폭 측정 (사진 단위)
  5 project 3D 모델에 투영, 중복 통합, 면별 자동 번호
  6 photos  균열별 사진 조각 + 사진 링크가 들어간 GPKG / Excel
  7 depth   균열 깊이: 초음파 측정 입력 양식 생성, 적힌 값으로 깊이 계산 (crack_depth.py)
  8 viewer  웹 3D 뷰어
  9 qgis    QGIS 프로젝트(.qgz): 균열 레이어 + 위성 배경 + 클릭 시 사진, 위치도 그림
 10 report  요약.txt, 확인필요.txt, 결과 보고서 PPT

끝난 단계는 결과 파일이 있으면 건너뛴다(중간에 꺼져도 다시 실행하면 이어서 진행).
모르는 값(부재코드, 처음 보는 카메라의 센서 크기)은 추측하지 않고 물어본다. 답이 없거나 대화형 실행이
아니면 그대로 진행하되, 결과를 믿으려면 무엇이 더 필요한지 결과/확인필요.txt 에 남긴다.

3D(3단계)와 탐지(4단계)의 순서 --order (2026-11-28): 탐지는 3D 모델을 쓰지 않는다.
  3d-first     3D 를 다 만든 뒤 탐지 (기본, 예전 그대로)
  detect-first 탐지 먼저, 3D 는 그 뒤 (전체 시간은 같고 탐지 결과가 먼저 나옴)
  overlap      3D 의 CPU 단계(사진 읽기·특징점·SfM)를 낮은 우선순위로 뒤에서 돌리는 동안 탐지(그래픽카드)를 하고,
               그래픽카드를 쓰는 ODM 고밀도 점군(OpenMVS)·메쉬·텍스처는 탐지가 끝난 뒤 (--model3d sfm 은 3D 전체가 CPU 라 통째로 같이)

사용 예:
  python bridgecrack.py "<사진폴더>" --bridge HC
  python bridgecrack.py "<교량폴더(부재별 하위폴더)>" --bridge HC
  python bridgecrack.py "<사진폴더>" --bridge HC --redo project     # 5단계부터 다시
  python bridgecrack.py "<사진폴더>" --bridge HC --order overlap    # 3D 의 CPU 단계와 탐지를 같이
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from copy import copy
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from crack_pipeline import element_code, imread, load_current, read_meta  # noqa: E402

STAGES = ["scan", "gps", "odm", "detect", "project", "photos", "depth", "viewer", "qgis", "report"]
# 3D 모델(3 odm)과 사진 탐지(4 detect)의 순서 (--order, 11/28). 단계 번호(--until·--redo)는 순서와 상관없이 STAGES 그대로
ORDERS = ["3d-first", "detect-first", "overlap", "overlap-all"]
# overlap 에서 뒤에서 도는 3D(CPU) 작업의 우선순위: 앞의 탐지(보통 우선순위)가 CPU 를 먼저 쓰게 한다.
# Windows 는 낮은 우선순위를 자식 프로세스(OpenSfM 일꾼 8개, piece_align)도 물려받는다
LOW_PRIORITY = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
# overlap 메모리 지킴 (16 GB PC - 11/17 실측: 탐지 1.3~3.2 GB, SfM·잇기 3.1~5.5 GB, 둘이 겹치고 다른 창까지 있으면 꽉 참):
#  시작할 때 남은 메모리가 이보다 적으면 겹쳐 돌리지 않고 탐지 뒤에 3D (예전 순서와 같은 결과)
OVERLAP_MIN_START_MB = 3000
#  같이 도는 동안 남은 메모리가 앞 값 아래로 20초 이어지면 뒤의 3D 를 멈춰 두고(끊지 않음), 뒤 값을 넘거나 탐지가 끝나면 다시 돌림
OVERLAP_PAUSE_MB = (1000, 2500)
QGIS_EXTRA_TIMEOUT = 600  # 보고서 단계의 QGIS 입면도·3D 보기 그림 (보통 1~2분). 넘으면 그 그림만 실패로 남기고 계속 (11/18)
# 센서 가로 크기(mm). 여기 있는 기종은 ODM 에 카메라 값을 고정해서 넘긴다(평평한 교각에서 자가보정이 잘 깨짐)
SENSORS = {"ZenmuseP1": 35.9}
USER_SENSORS = HERE / "sensors.json"  # 실행 중에 사용자가 알려준 기종이 여기 쌓임
ASK = True  # --no-ask 면 묻지 않음
needs = []  # (항목, 왜 모르는지, 무엇이 있으면 되는지) - 부재마다 새로 모음
QGIS_PY = [Path(p) / "bin" / "python-qgis.bat" for p in sorted(Path("C:/Program Files").glob("QGIS*"), reverse=True)]
ODM_OPTS = ["--feature-quality", "medium", "--pc-quality", "medium", "--mesh-size", "300000",
            "--mesh-octree-depth", "11", "--max-concurrency", "8", "--skip-orthophoto", "--skip-report"]


def log(msg):
    print(f"{datetime.now():%H:%M:%S} {msg}", flush=True)


def sensors():
    s = dict(SENSORS)
    if USER_SENSORS.exists():
        s.update(json.load(open(USER_SENSORS, encoding="utf-8")))
    return s


def ask(question, default=None):
    """사용자에게 묻는다. 창에서 직접 실행한 게 아니면(또는 --no-ask) 묻지 않고 default."""
    if not ASK or not sys.stdin or not sys.stdin.isatty():
        return default
    a = input(f"  ? {question}" + (f" [Enter = {default}]" if default else " [모르면 Enter]") + ": ").strip()
    return a or default


def run(cmd, logfile, timeout=None, **kw):
    """하위 프로그램 실행, 출력은 로그 파일로. 실패하면 멈춤.
    timeout(초)을 주면 그 시간을 넘길 때 프로세스를 무리째 멈추고 실패로 친다 (11/18: 재부팅 뒤 QGIS 3D 보기 그림이 CPU 만 쓰며
    26분 넘게 끝나지 않았다 - 어제는 1분. QGIS 는 배치 파일 -> 파이썬으로 떠서 맨 위 프로세스만 죽이면 아래가 남으므로 taskkill /T)."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    with open(logfile, "w", encoding="utf-8", errors="replace") as f:
        p = subprocess.Popen([str(c) for c in cmd], stdout=f, stderr=subprocess.STDOUT, env=env, cwd=HERE, **kw)
        try:
            rc = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
            else:
                p.kill()
            p.wait()
            raise SystemExit(f"시간 넘음 ({timeout / 60:.0f}분) - 멈춤, 로그: {logfile}")
    if rc:
        raise SystemExit(f"실패 (exit {rc}) - 로그: {logfile}")


def free_mb():
    """남은 메모리(MB). 못 재면 None."""
    try:
        import psutil
        return psutil.virtual_memory().available / 2 ** 20
    except Exception:  # noqa: BLE001
        return None


class Background:
    """뒤에서 도는 3D(CPU) 작업 하나 (--order overlap, 11/28). run() 처럼 출력은 로그 파일로(logfile=None 이면 그대로 - ODM bat 은 스스로
    로그에 씀), 다만 기다리지 않고 낮은 우선순위로 띄운다.
    guard=(아래 MB, 위 MB[, 확인 간격 초]): 남은 메모리가 아래 값 밑으로 두 번 이어지면 무리째 멈춰 두고(suspend - 끊지 않아 이어서 하기에
    문제 없음), 위 값을 넘으면 다시 돌린다. wait() 는 멈춰 둔 것을 먼저 다시 돌린 뒤 기다린다 (11/17 손으로 하던 tools\\pause_until.ps1 과 같은 생각)."""

    def __init__(self, cmd, logfile=None, low=True, guard=None):
        import threading
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        self.f = open(logfile, "w", encoding="utf-8", errors="replace") if logfile else None
        self.t0, self.seconds, self.paused, self.pauses, self.t_end = time.time(), None, False, 0, None
        self._lock, self._stop = threading.Lock(), threading.Event()
        self.p = subprocess.Popen([str(c) for c in cmd], stdout=self.f, stderr=subprocess.STDOUT if self.f else None,
                                  env=env, cwd=HERE, creationflags=LOW_PRIORITY if low and os.name == "nt" else 0)
        if guard:
            threading.Thread(target=self._guard, args=tuple(guard), daemon=True).start()
        threading.Thread(target=self._watch_end, daemon=True).start()

    def _watch_end(self):
        """실제로 끝난 때 (seconds 가 기다리기 시작한 때가 아니라 끝난 때까지가 되게 - 11/28 r2 로그에 3분 걸린 CPU 단계가 '9분'으로 찍힘)."""
        while self.p.poll() is None:
            time.sleep(0.5)
        self.t_end = time.time()

    def running(self):
        return self.p.poll() is None

    def _set(self, pause):
        import psutil
        try:
            root = psutil.Process(self.p.pid)
            tree = [root] + root.children(recursive=True)
        except psutil.Error:
            tree = []
        for q in (tree if pause else reversed(tree)):
            try:
                q.suspend() if pause else q.resume()
            except psutil.Error:
                pass
        self.paused = pause

    def _guard(self, low_mb, high_mb, every=10.0):
        below = 0
        while not self._stop.wait(every) and self.running():
            avail = free_mb()
            if avail is None:
                continue
            with self._lock:
                if self._stop.is_set():
                    break
                if not self.paused:
                    below = below + 1 if avail < low_mb else 0
                    if below >= 2:
                        self._set(True)
                        self.pauses += 1
                        log(f"남은 메모리 {avail:.0f} MB - 같이 돌던 3D(CPU)를 잠시 멈춤 (끊지 않음, {high_mb} MB 를 넘거나 탐지가 끝나면 다시)")
                elif avail > high_mb:
                    self._set(False)
                    below = 0
                    log(f"남은 메모리 {avail:.0f} MB - 3D(CPU)를 다시 돌림")

    def wait(self):
        with self._lock:
            self._stop.set()
            if self.paused:
                self._set(False)
                log("멈춰 둔 3D(CPU)를 다시 돌림")
        rc = self.p.wait()
        if self.f and not self.f.closed:
            self.f.close()
        self.seconds = (self.t_end or time.time()) - self.t0
        return rc

    def kill(self):
        """무리째 멈춤 (Ctrl+C 로 실행기를 멈출 때만 - 뒤에 남아 다음 실행과 같은 3D 폴더를 같이 쓰지 않게)."""
        with self._lock:
            self._stop.set()
            if self.paused:
                self._set(False)
        if self.running():
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(self.p.pid), "/T", "/F"], capture_output=True)
            else:
                self.p.kill()
        return self.wait()


def stage_plan(stop, order="3d-first"):
    """돌릴 단계 이름을 돌릴 차례대로 (11/28). --until·--redo 의 단계 번호는 순서와 상관없이 STAGES 그대로라 탐지 먼저여도 --until detect 는
    3D 를 포함한다 (3D 를 빼고 탐지까지만 하려면 '3D_나중에.txt'). detect-first 는 odm 과 detect 의 자리만 바꾸고, overlap 은 차례를 그대로 두고
    odm 차례에서 탐지를 같이 돌린다 (analyse -> overlap_3d_detect)."""
    plan = list(STAGES[:stop + 1])
    if order == "detect-first" and "odm" in plan and "detect" in plan:
        a, b = plan.index("odm"), plan.index("detect")
        plan[a], plan[b] = plan[b], plan[a]
    return plan


def detect_cmd(folder, d2, elem, args):
    """4단계 탐지 명령 (crack_pipeline.py - 사진 한 장마다 저장하고 끊기면 이어서 함)."""
    return [sys.executable, HERE / "crack_pipeline.py", folder, "--model", args.model, "--conf", args.conf,
            "--verifier", args.verifier, "--out", d2, "--element", elem]


# ---------------------------------------------------------------- 1~2. 사진 정보, GPS
def exif_extra(path):
    """ODM 카메라 ID 와 GPS 보간에 필요한 값(제조사, 35mm 환산 초점거리, 고도, 촬영시각)."""
    from PIL import Image
    with Image.open(path) as im:
        ex = im.getexif()
        f35 = ex.get_ifd(0x8769).get(0xA405)
        make = str(ex.get(0x010F, "")).strip("\x00 ")
    head = open(path, "rb").read(80000).decode("latin1")

    def xmp(key):
        i = head.find(f'drone-dji:{key}="')
        return head[i + len(key) + 12:head.find('"', i + len(key) + 12)] if i >= 0 else None

    t = xmp("UTCAtExposure")
    std = [float(v) for v in (xmp("RtkStdLon"), xmp("RtkStdLat"), xmp("RtkStdHgt")) if v]
    return {"make": make, "focal35": float(f35) if f35 else None, "abs_alt": xmp("AbsoluteAltitude"),
            "time": datetime.fromisoformat(t).timestamp() if t else None,
            "rtk_flag": xmp("RtkFlag"), "gps_std_m": max(std) if std else None}


def tag_res_note(tagged):
    """'3D 위치' 줄 끝에 붙는 태그 잔차 설명. 태그가 하나뿐인 덩어리는 그 태그에 위치를 맞춘 것이라 잔차가 늘 0 -
    '잔차 0 cm' 라고 쓰면 맞았다는 뜻으로 읽히므로 (S1 전체 보고서, 11/17) 따로 적는다.
    11/19: '태그 잔차 최대 2 cm' 가 위치 정확도로 읽혀서 (인사팀 수습 평가 - 정확도 예산) '맞춤 잔차 … 맞춤에 쓴 태그라 독립 검사가 아님'으로.
    독립 확인은 검사점 줄 (checkpoint_lines)."""
    if not tagged:
        return ""
    res = [v for p in tagged if len(p["tags"]) >= 2 for v in (p.get("tag_res_cm") or [])]
    one = sum(len(p["tags"]) < 2 for p in tagged)
    parts = ([f"맞춤 잔차 최대 {max(res):.0f} cm - 맞춤에 쓴 태그라 독립 검사가 아님"] if res else []) + (
        [("태그가 1개뿐이라" if one == len(tagged) else f"덩어리 {one}개는 태그가 1개뿐이라") + " 그 태그에 위치만 맞춤 - 잔차로 확인할 수 없음"] if one else [])
    return f" ({', '.join(parts)})" if parts else ""


def alt_cmp_note(p, cp=None):
    """'축척: … = 측량 태그' 뒤에 붙는, 드론 상대 고도 기준 축척과의 차이. 고도 변화가 2 m 미만인 덩어리(piece_align 의 weak)는 고도 기준
    자체가 믿을 수 없어 견주지 않는다 - P2 교량(고도 변화 1.3 m)에서 '상대 고도 기준과 +16.8 % 차'라고 나와 태그 축척이 틀린 것처럼 읽혔다
    (태그 축척은 QR 무늬 크기 기준과 0.3 % 로 맞음, 11/17).
    11/19: 어떤 짝 규칙으로 잰 값인지 적음. 검사점 파일(cp, tools/qr_checkpoints.py)이 있으면 지금 규칙(촬영 시각이 가까운 짝)으로 다시 잰
    값을 쓰고, 없으면 piece_align.json 값 - 11/17 13시 전에 세운 모델은 전체 짝 값이라 'alt_pairs' 기록이 없다."""
    # 글의 % = (이 덩어리 축척 / 상대 고도 기준 축척 − 1) - 11/17 부터 쓰던 뜻 그대로 (+ 면 고도 기준이 더 작게 잼)
    sc = (cp or {}).get("scale_checks") or {}
    rng = sc.get("alt_range_m", p.get("alt_range_m"))
    if sc.get("alt_pct") is not None:  # 검사점 파일의 alt_pct = 고도 기준 / 이 축척 − 1 (%) -> 뒤집음
        pct = (1 / (1 + sc["alt_pct"] / 100) - 1) * 100
        how = f"상대 고도({sc['alt_pair_s']} 초 짝)" if sc.get("alt_pair_s") else "상대 고도(전체 짝)"
    else:
        alt = p.get("scale_altitude")
        if not alt:
            return ""
        within = (p.get("alt_pairs") or {}).get("within_s")
        pct = (p["scale"] / alt - 1) * 100
        how = f"상대 고도({within} 초 짝)" if within else "상대 고도(전체 짝)"
    if (p.get("scale_by_window") or {}).get("weak") or (rng is not None and rng < 2.0):
        return f" (상대 고도는 고도 변화가 {rng:.1f} m 뿐이라 견줄 기준이 못 됨)" if rng is not None else ""
    return f" ({how} 기준과 {pct:+.1f} % 차)"


def load_checkpoints(work, proj):
    """tools/qr_checkpoints.py 가 남긴 <작업 폴더>/검사점.json - 지금 3D 모델로 만든 것일 때만 (모델을 바꿨으면 버림, 11/19)."""
    if not work:
        return None
    try:
        cp = json.load(open(Path(work) / "검사점.json", encoding="utf-8"))
        return cp if Path(cp.get("model", "")).resolve() == Path(proj).resolve() else None
    except (OSError, ValueError, TypeError):
        return None


def load_external(work, proj):
    """다른 사람이 만든 3D 모델(교수님 iTwin)과 우리 결과를 견준 <작업 폴더>/외부모델_대조.json (11/23,
    docs\\교수님모델_비교_1123\\write_external_check.py 가 씀). 지금 3D 모델로 견준 것일 때만 (모델을 바꿨으면 버림 - load_checkpoints 와 같은 규칙)."""
    if not work:
        return None
    try:
        ex = json.load(open(Path(work) / "외부모델_대조.json", encoding="utf-8"))
        return ex if Path(ex.get("model", "")).resolve() == Path(proj).resolve() else None
    except (OSError, ValueError, TypeError):
        return None


def external_lines(ex):
    """외부 모델 대조 요약 줄 (11/23). 보고서 2쪽 상자는 값을 첫 ' (' 앞까지만 보여 주므로 결론(거리·축척)을 앞에."""
    if not ex:
        return []
    who, out = ex.get("who", "다른 3D 모델"), []
    surf = ex.get("surface") or []
    if surf:
        s0 = surf[0]
        big = f"우리 모델이 {abs(s0['scale_pct']):.1f} % " + ("큼" if s0["scale_pct"] < 0 else "작음")
        rest = "; ".join(f"{s['ref']} 모델과는 {s['dist_median_cm']:g} cm" + (f"({s['dist_note']})" if s.get("dist_note") else "")
                         + f"·축척 {abs(s['scale_pct']):.1f} %" for s in surf[1:])
        out.append(f"독립 대조: {who}과 균열 선 거리 가운데값 {s0['dist_median_cm']:g} cm, 축척 차 {abs(s0['scale_pct']):.1f} % "
                   f"({s0['ref']} 모델 - 10 cm 안 {s0['within10_pct']} %, 닮음 변환으로 맞추면 {big}·회전 {s0['rot_max_deg']:g}°·"
                   f"이동 {s0['shift_max_cm']:g} cm 안" + (f". {rest}" if rest else "")
                   + (f" - {ex['models_note']}" if ex.get("models_note") else "") + f". {ex.get('caveat', '')})")
    d = ex.get("depth")
    if d:
        ci = max(abs(v) for v in d["scale_ci_pct"])
        out.append(f"독립 대조: {who}과 거더 깊이 차 {d['diff_cm']:+.1f} cm ({d['ref']} 모델 - 95 % {d['diff_ci_cm'][0]:+.1f}~{d['diff_ci_cm'][1]:+.1f} cm, "
                   f"우리 깊이 {d['depth_m']:.2f} m 에 대해 축척 차 {abs(d['scale_pct']):.1f} % (95 % ±{ci:.1f} %). {d['coverage_note']}. "
                   f"우리 모델이 그 모델보다 약 {d['tilt_deg']:g}° 기울어 있음 - 경간 끝에서 수십 cm 위치 차가 날 수 있음 (길이·폭과는 무관). "
                   f"{ex.get('caveat', '')})")
    return out


def checkpoint_lines(cp, ex=None):
    """검사점 파일로 만든 요약 줄 (11/19, 인사팀 수습 평가 '정확도 예산'의 보고서 문구 제안): 측량 태그 좌표 자체의 정밀도,
    검사점(맞춤에 안 쓴 측량 태그 - 독립 확인), 길이·폭 축척 교차 확인. 맞춤 잔차만 적으면 '위치 정확도 2 cm' 로 읽혀서.
    11/23: ex(외부모델_대조.json)가 있으면 '독립 대조' 줄을 검사점 줄 바로 뒤에 두고, 높이 방향 축척을 확인한 부재(S1)는 '길이·폭 축척' 줄에 넣음."""
    if not cp:
        return external_lines(ex)
    import math
    # 보고서 2쪽 상자는 값을 첫 ' (' 앞까지만 보여 줌 (make_report.fit_facts) - 결론을 앞에, 근거는 괄호 안에
    lines = []
    rm = cp.get("survey_rmse_mm") or {}
    if rm.get("수평") and rm.get("표고"):
        lines.append(f"측량 태그 좌표 정밀도: 수평 {rm['수평']:.0f}·표고 {rm['표고']:.0f} mm ({rm.get('출처', '측량 성과')} - "
                     "맞춤 잔차가 이보다 작아도 위치가 그만큼 정확하다는 뜻은 아님)")
    chk = sorted((t for t in cp.get("tags", []) if not t.get("fit")), key=lambda t: t["qr"])
    if chk:
        lines.append("검사점: " + "·".join(f"{t['qr']} {t['err_cm']:.1f} cm" for t in chk) + " (맞춤에 안 쓴 측량 태그 - " + "; ".join(
            f"{t['qr']} 사진 {t['photos']}장, "
            + ("사진 위치가 거의 같아 광선에 수직인 두 방향만" if t.get("weak") else f"수평 {t['horiz_cm']:.1f}·높이 {t['height_cm']:+.1f} cm")
            for t in chk) + ")")
    elif cp.get("fit_tags"):
        lines.append("검사점: 없음 (사진에서 읽힌 측량 태그를 모두 맞춤에 써서 따로 확인할 태그가 없음 - 독립 검증 안 됨)" if not external_lines(ex)
                     else "검사점: 측량 태그로는 없음 (사진에서 읽힌 측량 태그를 모두 맞춤에 써서 따로 확인할 태그가 없음 - 대신 아래 '독립 대조' 줄)")
    lines += external_lines(ex)
    sc, src = cp.get("scale_checks") or {}, str(cp.get("scale_from") or "")
    alt, rng, ps = sc.get("alt_pct"), sc.get("alt_range_m"), sc.get("alt_pair_s")
    alt_name = f"상대 고도({ps} 초 짝)" if ps else "상대 고도(전체 짝)"
    if src.startswith("측량 태그"):
        parts, vals = [], []
        if sc.get("qr_size_pct") is not None:
            parts.append(f"QR 무늬 크기 기준과 {abs(sc['qr_size_pct']):.1f} % 차")
            vals.append(abs(sc["qr_size_pct"]))
        if alt is not None:
            if rng is not None and rng < 2.0:
                parts.append(f"{alt_name}는 고도 변화가 {rng:.1f} m 뿐이라 참고만 - {abs(alt):.1f} % 차")
            else:
                parts.append(f"{alt_name} 기준과 {abs(alt):.1f} % 차")
                vals.append(abs(alt))
        ds = [d["diff_pct"] for d in cp.get("distance_checks", [])]
        if ds:
            lo, hi = min(ds), max(ds)
            parts.append("검사점까지 거리가 측량보다 " + (f"{lo:.1f}~{hi:.1f} % 길게" if lo >= 0 else f"{-hi:.1f}~{-lo:.1f} % 짧게" if hi <= 0
                                                    else f"{lo:+.1f}~{hi:+.1f} % 다르게"))
            vals += [abs(v) for v in ds]
        if parts:
            b = max(1.0, math.ceil(max(vals or [0]) * 2) / 2)
            lines.append(f"길이·폭 축척: 태그 근처 ±{b:g} % 쯤 (측량 태그 기준. 교차 확인: {', '.join(parts)}. 태그에서 먼 곳은 확인 안 됨)")
    elif src.startswith("QR 무늬 크기"):
        d = (ex or {}).get("depth")
        tail = ("측량 태그가 1개뿐" + (f". {alt_name} 기준과 {abs(alt):.1f} % 차" if alt is not None else "")
                + ". 고도계 치우침까지 넣으면 6 %, 태그 인쇄 크기는 확인 전")
        if d:  # 11/23: 높이 방향은 외부 모델과 거더 깊이로 확인함 - 다리 축 방향만 QR 무늬 크기 기준 그대로
            ci = max(abs(v) for v in d["scale_ci_pct"])
            lines.append(f"길이·폭 축척: 높이 방향은 {ex.get('who', '다른 3D 모델')}과 {abs(d['scale_pct']):.1f} % 차 (95 % ±{ci:.1f} %, 거더 깊이 비교 - "
                         f"다리 축 방향은 확인 전이라 그쪽은 QR 무늬 크기 기준 ±3~5 % 쯤: {tail})")
        else:
            lines.append(f"길이·폭 축척: ±3~5 % 쯤 (QR 무늬 크기 기준 - {tail})")
    return lines


def quality(photos, proj, orient="", georef_scale=None, work=None):
    """3D 모델 신뢰도 점검: 정합된 사진 비율, GPS 정밀도(RTK 고정해 50 이 아니면 수 m 오차), 면 판정 보정 여부.
    work 를 주면 그 작업 폴더의 검사점 파일(tools/qr_checkpoints.py)을 읽어 검사점·축척 교차 확인 줄을 더함 (11/19)."""
    cp = load_checkpoints(work, proj)
    ex = load_external(work, proj)  # 11/23: 교수님 iTwin 모델과 견준 숫자 (있을 때만)
    depth = (ex or {}).get("depth")
    shots = json.load(open(proj / "opensfm" / "reconstruction.json"))[0]["shots"]
    std = [p["gps_std_m"] for p in photos if p.get("gps_std_m")]
    fixed = sum(1 for p in photos if p.get("rtk_flag") == "50")
    reg = sum(1 for p in photos if p.get("name") in shots)  # 이 사진 폴더의 사진 가운데 3D 모델에 정합된 것 (모델에 다른 사진이 더 있을 수 있음)
    lines = [f"3D 정합 사진: {reg}/{len(photos)}장" + (f" (3D 모델 전체는 {len(shots)}장)" if len(shots) != reg else "")]
    import odm_check  # 11/15: 부분 모델을 GPS 로만 이어 붙인 '휜' 모델인지
    chk = odm_check.check(proj)
    lines.append(chk["note"])
    if not chk["ok"]:
        needs.append(("3D 모델", chk["note"].replace("3D 모델 점검: ", ""),
                      "덩어리별로 세운 모델을 만들어 3D 단계를 다시 (python piece_align.py - README '덩어리별로 세우기'), "
                      "또는 사진을 한 덩어리로 잇는 매칭으로 ODM 을 다시 만듦 - python odm_check.py <ODM 프로젝트> 로 확인"))
    needs.extend(chk.get("cautions", []))  # 덩어리별로 세운 모델: 태그 없이 사진 GPS 로 놓은 덩어리 (11/17)
    # 11/16: 모델 축척을 드론 상대 고도로 점검 (odm_scale_check - 태그·GPS 와 무관). georef_scale = 측량 태그 보정으로 이미 곱한 축척
    scale_needs = None
    try:
        import odm_scale_check
        if chk.get("aligned") is not None:
            # 덩어리별로 세운 모델 (11/17): 축척은 piece_align 이 덩어리마다 정했다 (측량 태그 > 상대 고도 > QR 무늬 크기). 무엇으로 정했는지와
            # 두 기준의 차이를 적는다. 태그 없이 고도·태그 크기로만 정한 덩어리는 그 기준의 오차만큼 틀릴 수 있어 확인필요로 남김
            scale_needs, parts = [], []
            for k, p in enumerate(chk["aligned"]):
                src = str(p.get("scale_from", "?")).split(" (")[0]
                alt = p.get("scale_altitude")
                # 검사점 파일은 가장 큰 덩어리(piece 0) 기준이라 첫 덩어리에만 씀
                parts.append(f"사진 {p.get('photos')}장 덩어리 = {src}"
                             + (alt_cmp_note(p, cp if k == 0 else None) if alt and src.startswith("측량 태그") else "")
                             + ((" (길이·폭 ±3~5 %, 나쁘면 6 %" + (f" - 높이 방향은 {ex.get('who', '다른 3D 모델')}과 "
                                                                  f"±{max(abs(v) for v in depth['scale_ci_pct']):.1f} % 안" if depth else "") + ")")
                                if src.startswith("QR 무늬 크기") else ""))
                if not src.startswith("측량 태그"):
                    # 11/17 13시: 고도계는 시간이 지나며 흘러서 piece_align 이 촬영 시각이 가까운 사진 짝만 쓴다 - 그래도 태그 기준보다 0.5~3 % 작게 읽음
                    # (후천교 세 모델). QR 무늬 크기 기준은 측량 태그와 0.3~1.2 % 로 맞았다. 둘을 견준 글이 있으면(scale_note) 그대로 보여 준다
                    if src.startswith("QR 무늬 크기"):
                        why = (f"측량 태그로 축척을 풀 수 없어(태그 3개 미만) QR 무늬 크기로 정함"
                               + (f" ({p['scale_note']})" if p.get("scale_note") else "")
                               + " -> 길이·폭에 ±3~5 % 쯤의 불확실성, 고도계 치우침까지 넣으면 6 % (태그 한 변을 68.5 mm 로 넣음 - 후천교 교각 태그는 측량 좌표로 잰 값이 68.3~69.3 mm, "
                                 "이 부재 태그의 실제 인쇄 크기는 확인 전. 고도계는 다른 부재에서 태그 기준보다 0.5~3 % 작게 읽었음)"
                               + (f". 11/23 {ex.get('who', '다른 3D 모델')}({depth['ref']})과 거더 깊이를 견주니 높이 방향 축척 차 "
                                  f"{abs(depth['scale_pct']):.1f} % (95 % ±{max(abs(v) for v in depth['scale_ci_pct']):.1f} %) - 3~5 % 오차는 아님, "
                                  "다리 축 방향은 아직 확인 전" if depth else ""))
                    else:
                        why = (f"측량 태그가 없어 축척을 {src} 로 정함 -> 그 기준의 오차만큼 길이·폭이 틀릴 수 있음 "
                               "(후천교에서 드론 고도계는 촬영 시각이 가까운 사진 짝만 써도 태그 기준보다 0.5~3 % 작게 읽음. "
                               "같은 부재에 태그 덩어리가 있으면 그 비율을 곱했고, 없으면 곱하지 않아 길이·폭이 그만큼 작게 나왔을 수 있음)"
                               + (f" - {p['scale_note']}" if p.get("scale_note") else ""))
                    scale_needs.append((f"축척({p.get('photos')}장 덩어리)", why,
                                        ("다리 축 방향 실측 치수 1개 (예: 받침 간격·경간 길이), 또는 그 부재가 담긴 교수님 모델, 또는 "
                                         "그 덩어리 사진에 찍힌 측량 태그 3개 이상, 또는 태그의 실제 인쇄 크기") if depth and src.startswith("QR 무늬 크기") else
                                        "그 덩어리 사진에 찍힌 측량 태그 3개 이상, 또는 실측 치수 1~2개 (예: 교각 폭, 받침 간격), 또는 태그의 실제 인쇄 크기"))
            lines.append("축척: " + "; ".join(parts))
            sc = None
        else:
            sc = odm_scale_check.check(proj)["pieces"]
        if sc:
            g = georef_scale or 1.0
            left = [p["scale"] / g for p in sc]  # 지금 결과의 길이에 더 곱해야 맞는 배수 (1 = 맞음)
            lines.append("축척 점검(드론 상대 고도 기준, 보정 축척): " + ", ".join(f"사진 {p['n']}장 덩어리 x{p['scale']:.3f}" for p in sc)
                         + (f" / 측량 태그 보정 x{g:.3f} 적용함" if georef_scale else "") + " -> 가장 큰 덩어리는 "
                         + ("맞음 (5 % 안)" if abs(left[0] - 1) <= 0.05 else f"길이가 실제의 {1 / left[0]:.2f}배로 나와 있음"))
            scale_needs = []
            if abs(left[0] - 1) > 0.05:
                scale_needs.append(("축척", f"드론 상대 고도로 보면 3D 모델이 실제의 {1 / left[0]:.2f}배 크기 -> 길이·폭·촬영 거리가 그만큼 틀림",
                                    f"축척 x{left[0]:.3f} 보정 - 측량 태그가 있으면 python tag_georef.py (README 'QR 태그'), 없으면 실측 치수 1~2개로 확인"))
            off = [(p, r) for p, r in zip(sc[1:], left[1:]) if abs(r - 1) > 0.05]
            if off:
                scale_needs.append(("축척(작은 덩어리)", "3D 모델의 작은 덩어리 " + ", ".join(f"사진 {p['n']}장(길이가 {1 / r:.2f}배로 나옴)" for p, r in off)
                                    + " 은 축척이 달라, 그 사진들에서 잰 균열 길이·폭은 믿기 어려움",
                                    "사진을 한 덩어리로 잇는 3D 모델을 다시 만들거나 덩어리별로 따로 분석 - python odm_scale_check.py <ODM 프로젝트> 로 확인"))
    except Exception as e:  # noqa: BLE001 - 점검을 못 해도 분석 결과는 그대로 둠
        lines.append(f"축척 점검을 못 함: {e}")
    if std:
        lines.append(f"GPS 정밀도(표준편차 중앙값): {np.median(std):.1f} m, RTK 고정해 {fixed}/{len(photos)}장")
    oriented = orient and not orient.startswith("보정 안 함")  # 설명 문장은 3D 요약(면 판정 방향)에 이미 있음
    aligned = chk.get("aligned")
    if aligned is not None:  # 덩어리별로 세운 모델 (11/17): 기울기·방위·축척은 사진으로 세웠고, 위치는 태그가 있는 덩어리만 측량 좌표
        tagged = [p for p in aligned if p.get("tags")]
        lines.append("3D 위치: " + (f"덩어리 {len(tagged)}/{len(aligned)}개는 측량 태그 좌표에 맞춤" if tagged else "측량 태그가 없어 사진 GPS 기준")
                     + tag_res_note(tagged))
        lines += checkpoint_lines(cp, ex)  # 11/19: 측량 태그 정밀도, 검사점, 길이·폭 축척 교차 확인 (11/23: + 외부 모델 독립 대조)
        if not tagged:
            needs.append(("3D 위치", "측량 태그가 없어 균열 좌표(절대 위치)는 드론 GPS 기준 - 수 m 틀릴 수 있음 (면 구분·길이·폭은 사진으로 세워 무관)",
                          "사진에 찍힌 측량 태그 3개 이상 (QR 검출 CSV 를 piece_align.py --qr 로), 또는 GCP 좌표"))
    elif not std or np.median(std) > 0.5:
        gps = "드론 GPS 오차 " + (f"약 {np.median(std):.1f} m" if std else "미상") + " (RTK 고정해 아님)"
        if oriented:
            lines.append("주의: GPS 만으로 맞춘 3D 모델은 크게 기울어 있음 -> 면 구분은 사진 수평선·짐벌 방위로 보정했지만 "
                         "좌표(절대 위치)는 여전히 GPS 오차. 개선: 지상기준점(GCP), 또는 하늘이 열린 비행이면 PPK 후처리")
            needs.append(("3D 위치", gps + " -> 균열 좌표(절대 위치)를 믿을 수 없음 (면 구분은 사진으로 보정함)",
                          "GCP 좌표 4개 이상 (교량 아래는 위성이 가려 PPK 고정해가 안 나올 수 있음) / 또는 PPK: 사진 폴더의 .MRK/.obs/.nav + 촬영 시각의 기준국(CORS) RINEX 자료"))
        else:
            lines.append("주의: GPS 오차가 커서 3D 모델의 방향·기울기가 실행마다 달라질 수 있음 -> 면(N/E/S/W/T/B) 구분과 "
                         "절대 위치는 참고용. 개선: 지상기준점(GCP), 또는 하늘이 열린 비행이면 PPK 후처리(.MRK/.obs 파일 + 기준국 자료)")
            needs.append(("3D 방향·위치", gps + " -> 면 구분(N/E/S/W/T/B)과 절대 위치를 믿을 수 없음",
                          "GCP 좌표 4개 이상 (교량 아래는 위성이 가려 PPK 고정해가 안 나올 수 있음) / 또는 PPK: 사진 폴더의 .MRK/.obs/.nav + 촬영 시각의 기준국(CORS) RINEX 자료"))
        if scale_needs is None:  # 축척 점검을 못 한 경우에만 예전 문구
            needs.append(("축척", "길이·폭 축척도 같은 GPS 기준이라 수 % 오차 가능 (상대 고도 기록이 없어 자동 점검을 못 함)",
                          "실측 치수 1~2개 (예: 교각 폭·높이, 받침 간격) -> 3D 모델에서 잰 값과 비교"))
    needs.extend(scale_needs or [])
    return lines


def pixel_mm(photos, dist_m, proj=None):
    """촬영거리에서 사진 1픽셀이 덮는 실제 크기(mm). 센서 크기를 모르면 None.
    11/19: 3D 모델(proj)의 보정 초점거리가 있으면 그것으로 (인사팀 수습 평가 - 공칭 35 mm 로 재면 후천교에서 2.8 % 크게 나옴.
    길이·폭 계산(project_to_3d)은 원래 보정값을 써서, 이 값은 요약의 '사진 1픽셀'과 '2픽셀 미만 N개' 에만 쓰임)."""
    if proj and dist_m:
        try:
            recs = json.load(open(Path(proj) / "opensfm" / "reconstruction.json"))
            f = [(c.get("focal_x") or c.get("focal")) * max(c["width"], c["height"]) for r in recs for c in r["cameras"].values()
                 if (c.get("focal_x") or c.get("focal")) and c.get("width") and c.get("height")]
            if f:
                return dist_m * 1000 / float(np.median(f))
        except (OSError, ValueError, KeyError, TypeError):
            pass
    p = photos[0]
    sw = sensors().get(p["model"])
    return dist_m * 1000 * sw / (p["focal_mm"] * p["width_px"]) if sw and p.get("focal_mm") else None


def detect_model_used(cracks2d, args):
    """(모델 경로, 모델 설명, 검증기) - 탐지 결과 파일 summary 에 적힌 것 = 그 결과를 실제로 만든 모델 (11/28).
    보고서 단계만 다시 돌리면 args.model 은 지금 기본(current.json)이라, 재학습으로 기본 조합이 바뀐 뒤에는 탐지에 쓰지 않은
    모델 이름이 요약·보고서에 찍혔다 (11/28 20:40 교체 뒤 runs_full 보고서 다시 만들기에서 발견). summary 를 못 읽으면 이번 실행 설정."""
    import re
    try:
        import cracks_io
        s = cracks_io.read_summary(cracks2d) if Path(cracks2d).exists() else {}
    except (OSError, ValueError):
        s = {}
    raw = str(s.get("모델") or "").strip()
    m = re.match(r"(.+?\.pt)(?=\s|$)", raw)
    if not m:
        return str(args.model), f"{args.model} (conf {args.conf})", (args.verifier if args.verifier != "none" else "없음")
    return m.group(1), raw, (s.get("검증기") or "없음")


def write_summary(folder, photos, proj, d3, elem, out, args):
    """요약.txt, 확인필요.txt, 보고서용 report.json."""
    data = json.load(open(d3 / f"{elem}_cracks_3d.json", encoding="utf-8"))
    s, cracks = data["summary"], data["cracks"]
    import re
    from collections import Counter
    gs = re.search(r"축척 x([\d.]+)", str(s.get("측량 태그 보정", "")))  # 3D 단계가 태그 보정으로 이미 곱한 축척 (없으면 None)
    q = quality(photos, proj, s.get("면 판정 방향", ""), float(gs.group(1)) if gs else None, work=out.parent)
    for line in q:
        log(line)
    # 폴더 이름에 찍은 면이 적혀 있으면(예: "... N,E,W") 드론 방위로 정한 면과 맞는지 확인
    tok = re.search(r"\b([NESW](?:\s*,\s*[NESW])+)\b", folder.name.upper())
    orient = s.get("면 판정 방향", "")
    if "방위 보정" in orient:
        # 면 이름은 드론 나침반(기수+짐벌 방위) 기준. 기록 자체가 180° 틀렸는지는 데이터로 가릴 수 없어 늘 한 번 확인 요청
        cnt = Counter(c["face"] for c in cracks if c["face"] not in ("T", "B"))
        got = [f for f, k in cnt.most_common() if k >= 0.1 * max(sum(cnt.values()), 1)]
        walls = orient.split("벽 방향 ")[-1] if "벽 방향 " in orient else ", ".join(got)
        # 덩어리별로 세운 모델 (11/17): 방위를 측량 태그로 맞춘 덩어리(축척 근거가 '측량 태그')는 나침반이 아니라 측량 좌표 기준이다.
        # 사진의 90 % 이상이 그런 덩어리에 있으면 현장 확인을 요청하지 않는다 (P2 하행 전체 결과에 나침반 기준 문구가 그대로 나와 있었음)
        try:
            pa_pieces = json.load(open(Path(proj) / "piece_align.json", encoding="utf-8")).get("pieces", [])
        except (OSError, ValueError):
            pa_pieces = []
        n_tag = sum(p.get("photos", 0) for p in pa_pieces if str(p.get("scale_from", "")).startswith("측량 태그"))
        if not (pa_pieces and n_tag >= 0.9 * sum(p.get("photos", 0) for p in pa_pieces)):
            why = f"사진 수평선·드론 나침반으로 판정 (벽 방향 {walls})"
            if tok:
                want = set(tok.group(1).replace(" ", "").split(","))
                ok_ = all(set(f) & want for f in got)  # 벽 이름(예: SW)에 폴더 이름의 방위 글자가 있는지
                why += f". 폴더 이름 '{tok.group(1)}' 와 " + ("대략 일치" if ok_ else "맞지 않음")
            needs.append(("면 이름", why, "현장 확인 1회: 첫 사진이 교각의 어느 면인지. "
                          + ("다르면 측량 태그 3개 이상이나 실측 방위로 다시 세움 (piece_align.py - 세운 모델에는 --yaw-offset 을 쓰지 않음)" if pa_pieces
                             else "동서남북이 반대면 --yaw-offset 180 으로 다시 실행")))
    jline = []
    try:  # 곧은 가로·세로 이음선 (11/26 교수님 피드백, joint_lines.py): 주요 균열·보고서·망도에서 빠지는 수를 요약에도 적음
        import critical
        import joint_lines
        # 3D 모양이 이음선 같은 선만 사진 속 중심선의 울퉁불퉁함을 잼 (탐지 결과를 한 번 훑음, 부재당 1~5분, 결과는 저장해 두고 다시 씀).
        # 울퉁불퉁하면 진짜 균열로 남긴다 (사용자 11/26: '울퉁불퉁하게 난 직선은 균열, 곧은 이음선만')
        cand3d = joint_lines.find(cracks, (data.get("orient") or {}).get("wall_axis_deg") or 0.0, critical.rules())
        if cand3d and joint_lines.saved_rough(out.parent) is None:
            log(f"곧은 이음선 후보 {len(cand3d)}개의 사진 속 매끈함을 잼")
            joint_lines.photo_rough(out.parent, ids=list(cand3d), log=log)
        jr = critical.pick(out.parent)
        if jr.get("joint"):
            jline = [f"곧은 가로·세로 이음선으로 뺀 선: {len(jr['joint'])}개 · {jr['joint_m']} m (시공·거푸집 이음 추정 - "
                     f"{elem}_주요균열.xlsx '곧은 이음선으로 뺀 것' 시트)"]
        if jr.get("joint_human_yes"):
            needs.append(("곧은 선·전문가 균열", f"{len(jr['joint_human_yes'])}개는 길고 곧은 가로·세로 선이지만 전문가가 '균열'로 판정해 남김 "
                          "(교수님 기준 11/17·11/26: 곧은 시공·거푸집 이음은 균열 아님)",
                          f"한 번 더 확인: {elem}_주요균열.xlsx '곧은 선·전문가 균열' 시트의 사진 - 이음이면 검수에서 '아님'(4번)으로"))
    except Exception as e:  # noqa: BLE001 - 요약은 계속 만든다
        log(f"곧은 이음선을 세지 못함 (요약은 그대로): {e}")
    px = pixel_mm(photos, float(s.get("촬영거리(중앙값, m)") or 0), proj)
    model_path, model_desc, ver = detect_model_used(d3.parent / f"{elem}_cracks.json", args)
    review = sum(1 for c in cracks if c["status"] != "균열")
    if review:
        needs.append(("검토필요 균열", f"{review}/{len(cracks)}개는 모델이 확신하지 못함 (철제 통로·거푸집 이음·모서리 오탐이 많음)",
                      "전문가 확인: 결과/photos 사진으로 보거나, 재학습_1_검수준비.bat -> 재학습_2_검수하기.bat 으로 판정 "
                      "-> 재학습_3_학습평가.bat (판정할수록 모델이 좋아짐)"))
    if px:
        weak = sum(1 for c in cracks if c["width_max_mm"] < 2 * px)
        needs.append(("균열 폭", f"사진 1픽셀 ≈ {px:.2f} mm -> 폭 약 {2 * px:.1f} mm(2픽셀) 미만은 측정값을 믿기 어려움 "
                      f"({weak}개 해당, 0.3 mm 급 판정 불가)", "정밀 폭이 필요한 균열은 1~2 m 근접 촬영 또는 균열폭 게이지 실측값"))
    tpl = out / f"{elem}_균열깊이_입력.xlsx"
    depths = {}
    if tpl.exists():
        import crack_depth
        depths = crack_depth.read_depths(tpl)
    now = {c["id"] for c in cracks}
    ok = {k: v for k, v in depths.items() if v[0] is not None and k in now}
    if not ok:
        needs.append(("균열 깊이", "사진·3D 모델은 표면만 보여서 균열 깊이는 알 수 없음",
                      f"현장 초음파 측정값 (Tc-To법·BS법 - 옛 BS 1881-203 방식) -> {tpl.name} 의 '계획' 시트 차례대로 재서 "
                      "'측정값' 시트에 적고 다시 실행하면 자동 계산"))
    if len(depths) > len(ok):
        needs.append(("깊이 입력값", f"{len(depths) - len(ok)}개 행의 초음파 값이 계산식에 맞지 않거나 번호가 지금 결과에 없음",
                      f"{tpl.name} 의 해당 행 확인 (Tc > To, t2 > t1 / 3D 투영을 다시 했다면 번호 확인)"))
    (out / "요약.txt").write_text("\n".join(
        [f"{k}: {v}" for k, v in s.items()] + jline + [""] + q + ([f"사진 1픽셀 ≈ {px:.2f} mm"] if px else [])
        + ["", f"사진 폴더: {folder}", f"모델: {model_desc}",
           f"검증기: {ver}", f"3D 모델(ODM): {proj}",
           f"생성: {datetime.now():%Y-%m-%d %H:%M}"]), encoding="utf-8")
    (out / "확인필요.txt").write_text(
        "이 결과를 믿으려면 아래 정보가 더 필요합니다 (프로그램이 모르는 것)\n\n" + "\n\n".join(
            f"{i}. [{k}] {why}\n   필요한 것: {how}" for i, (k, why, how) in enumerate(needs, 1)) + "\n", encoding="utf-8")
    json.dump({"elem": elem, "folder": str(folder), "n_photos": len(photos), "summary": s, "quality": q,
               "pixel_mm": px, "needs": needs, "model": model_path, "date": f"{datetime.now():%Y-%m-%d}",
               "depths": {k: [round(v[0], 1), v[1]] for k, v in ok.items()}},
              open(out / "report.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log(f"확인 필요 {len(needs)}건 -> {out / '확인필요.txt'}")
    return s


def scan(folder, work):
    photos = []
    for p in sorted(q for q in folder.iterdir() if q.suffix.lower() in (".jpg", ".jpeg")):
        m = read_meta(p) | exif_extra(p)
        m["name"] = p.name
        for k in ("lat", "lon", "abs_alt"):
            m[k] = float(m[k]) if m[k] not in (None, "") else None
        photos.append(m)
    if not photos:
        raise SystemExit(f"사진(JPG)이 없습니다: {folder}")
    models = sorted({p["model"] for p in photos})
    json.dump(photos, open(work / "photos.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    log(f"사진 {len(photos)}장, 카메라 {models}")
    return photos


def fix_gps(photos, work, max_dist_m=1000):
    """중앙값에서 max_dist_m 넘게 떨어진(또는 0,0 근처) GPS 를 촬영시각 기준으로 앞뒤 정상값에서 보간."""
    def has(p):
        return p["lat"] is not None and p["lon"] is not None and abs(p["lat"]) > 1 and abs(p["lon"]) > 1

    lat0 = np.median([p["lat"] for p in photos if has(p)])
    lon0 = np.median([p["lon"] for p in photos if has(p)])

    def dist(p):
        dy = (p["lat"] - lat0) * 111320
        dx = (p["lon"] - lon0) * 111320 * np.cos(np.radians(lat0))
        return float(np.hypot(dx, dy))

    ok = [has(p) and dist(p) < max_dist_m for p in photos]
    good = [p for p, g in zip(photos, ok) if g]
    if len(good) < 0.7 * len(photos):
        needs.append(("GPS", f"사진 {len(photos) - len(good)}/{len(photos)}장의 GPS 가 엉터리라 보간값으로 3D 모델을 만듦",
                      "지상기준점(GCP) 좌표 4개 이상, 또는 PPK 후처리한 위치"))
    t = np.array([p["time"] if p["time"] is not None else i for i, p in enumerate(photos)], float)
    tg = t[np.array(ok)]
    order = np.argsort(tg)
    lines, bad = ["EPSG:4326"], []
    for p, g, ti in zip(photos, ok, t):
        if g:
            lat, lon, alt = p["lat"], p["lon"], p["abs_alt"]
        else:
            bad.append(p["name"])
            # np.interp: 범위 밖이면 가장 가까운 끝값
            lat, lon, alt = (float(np.interp(ti, tg[order], np.array([q[k] for q in good])[order]))
                             for k in ("lat", "lon", "abs_alt"))
        lines.append(f"{p['name']} {lon:.9f} {lat:.9f} {alt:.3f}")
    (work / "geo.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    log(f"GPS 이상 {len(bad)}장 보간" + (f": {', '.join(n[-8:-4] for n in bad)}" if bad else ""))


# ---------------------------------------------------------------- 3. ODM
def odm_done(proj):
    return all((proj / f).exists() for f in ("opensfm/reconstruction.json", "odm_meshing/odm_mesh.ply",
                                              "odm_texturing/odm_textured_model_geo.obj"))


def sfm_base_model(proj):
    """--model3d sfm 에서 sfm_only.py 에 넘길 '세운 모델' 폴더: 잇기 결과(<모델>_j)를 골라 odm_project.txt 에 적어 둔 뒤 다시 실행해도
    잇기 전 모델 이름으로 돌려준다 (sfm_only 는 그 이름 뒤에 _j 를 붙여 잇기 결과를 만든다)."""
    proj = Path(proj)
    plain = proj.with_name(proj.name[:-2])
    return plain if proj.name.endswith("_j") and (plain / "piece_align.json").exists() else proj


def pick_sfm_model(base):
    """--model3d sfm: 잇기 결과(<모델>_j)가 있으면 잇기 전 모델과 견줘 더 굳은 것을 고른다 (tools\\pick_piece_model.py 의 점수 -
    막히는 관측 광선·구간별 축척 차·태그에 못 맞춘 사진. 전체 사진 네 부재에서 쓴 것과 같은 규칙, 11/17)."""
    base = Path(base)
    joined = base.with_name(base.name + "_j")
    if not (joined / "piece_align.json").exists() or not odm_done(joined):
        return base
    try:
        sys.path.insert(0, str(HERE / "tools"))
        import pick_piece_model
        best, cands = pick_piece_model.pick([joined, base])
        for c in cands:
            log(f"3D 모델 후보 {Path(c['model']).name}: 정합 사진 {c['photos']}장, 막히는 관측 광선 {c['blocked'] * 100:.1f} %, "
                f"구간 축척 차 {c['span'] * 100:.1f} %, 점수 {c['score']:.3f} (작을수록 좋음)")
        if best:
            log(f"3D 모델: {Path(best['model']).name} 을 씀")
            return Path(best["model"])
    except Exception as e:  # noqa: BLE001 - 고르지 못하면 이은 모델로 (덩어리가 적은 쪽)
        log(f"3D 모델 후보를 견주지 못해 잇기 결과를 씀: {e}")
    return joined


def camera_json(photos, out):
    """OpenSfM 카메라 ID 규칙(opensfm/exif.py camera_id_) 그대로 키를 만들고 공칭 초점거리·무왜곡으로 고정."""
    cams = {}
    known = sensors()
    # 보정된 카메라 내부값 (camera_calibration.json, 11/17): 있으면 공칭 초점거리·무왜곡 대신 그 값을 쓴다.
    # 후천교의 Zenmuse P1 35 mm 는 SfM 자가보정으로 focal 1.00191 (공칭 0.97493 보다 2.8 % 큼), k1 -0.036 - 공칭값으로 고정하면 같은 벽이
    # 사진 묶음마다 다른 깊이로 놓였다 (README '덩어리별로 세우기' e3)
    cal_file = HERE / "camera_calibration.json"
    calib = json.load(open(cal_file, encoding="utf-8")) if cal_file.exists() else {}
    for p in photos:
        sw = known.get(p["model"])
        if not sw or not p["focal_mm"]:
            continue
        f35 = p["focal35"] or 36.0 * p["focal_mm"] / sw
        model = p["model"].replace(p["make"], "") if p["make"] else p["model"]
        key = " ".join([p["make"].strip(), model.strip(), str(p["width_px"]), str(p["height_px"]), "brown",
                        str(float(f35 / 36.0))[:6]]).lower()
        f = p["focal_mm"] / sw
        cams[key] = {"projection_type": "brown", "width": p["width_px"], "height": p["height_px"],
                     "focal_x": f, "focal_y": f, "c_x": 0.0, "c_y": 0.0,
                     "k1": 0.0, "k2": 0.0, "p1": 0.0, "p2": 0.0, "k3": 0.0}
        c = calib.get(p["model"])
        if c:
            cams[key].update({k: float(c[k]) for k in ("focal_x", "focal_y", "c_x", "c_y", "k1", "k2", "p1", "p2", "k3") if k in c})
        # ODM 은 실행할 때 이 값들에 '_prior' 짝을 더하고(opendm/camera.py get_opensfm_camera_models - 짝이 없을 때만) 그 결과를 options.json 에
        # 남긴다. 그러면 같은 프로젝트로 ODM 을 다시 부를 때 'cameras 가 바뀜'으로 보고 처음(dataset)부터 다시 한다 - 11/28 --order overlap 실측에서
        # 탐지와 같이 끝낸 CPU 단계를 그래픽카드 단계 앞에서 한 번 더 함 (ODM 로그 'Rerunning from: dataset', 'cameras: ... [changed]').
        # 짝을 미리 같은 값으로 넣어 두면 ODM 이 더할 것이 없어 다음 실행과 같아진다 (ODM 이 넣는 값과 같아 결과는 그대로, sfm_only.py 도 같은 짝을 씀)
        cams[key].update({k + "_prior": cams[key][k] for k in ("focal_x", "focal_y", "c_x", "c_y", "k1", "k2", "p1", "p2", "k3")})
    if cams:
        json.dump(cams, open(out, "w"), indent=2)
    return bool(cams)


def odm_cpu_done(proj):
    """ODM 의 CPU 단계(--end-with opensfm: 사진 읽기·특징점·매칭·SfM·사진 펴기)가 끝났는지 (--order overlap, 11/28)."""
    return (Path(proj) / "opensfm" / "reconstruction.json").exists()


def odm_densify_gpu(odm_dir):
    """ODM 고밀도 점군(OpenMVS DensifyPointCloud)이 그래픽카드를 쓸 수 있는 설치인지 (--order overlap-all, 11/28 밤).
    이 PC 의 ODM 3.6.2 는 SuperBuild\\install\\bin 에 CUDA 드라이버의 '대역' nvcuda.dll(약 20 KB, 진짜는 System32 의 약 4 MB)이 같이 있어
    DensifyPointCloud 가 같은 폴더의 그것을 먼저 읽고 CPU 로 돈다 - 11/28 사진 60장 실측: 고밀도 점군 5분 내내 그래픽카드 메모리 그대로·사용률 0 %
    (ODM 로그에는 'CUDA drivers detected', --cuda-device -1 인데도). 대역이 없으면(지웠거나 다른 설치) 쓸 수 있다고 본다 (안전한 쪽)."""
    stub = Path(odm_dir) / "SuperBuild" / "install" / "bin" / "nvcuda.dll"
    try:
        return not (stub.exists() and stub.stat().st_size < 1_000_000)
    except OSError:
        return True


def odm_prepare(folder, photos, work, proj):
    """ODM 프로젝트 준비 (run_odm 앞부분): 사진 연결, geo.txt, 처음 보는 카메라의 센서 크기 묻기.
    겹쳐 돌리면 ODM 을 두 번(CPU 단계, 그래픽카드 단계) 부르므로 이것은 한 번만 한다 (확인필요가 두 번 쌓이지 않게, 11/28)."""
    img_dir = proj / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    for p in photos:  # 원본은 건드리지 않음: 같은 드라이브면 하드링크, 아니면 복사
        dst = img_dir / p["name"]
        if not dst.exists():
            try:
                os.link(folder / p["name"], dst)
            except OSError:
                shutil.copy2(folder / p["name"], dst)
    shutil.copy(work / "geo.txt", proj / "geo.txt")
    for model in sorted({p["model"] for p in photos} - set(sensors())):
        a = ask(f"카메라 '{model}' 의 센서 가로 크기(mm)를 모릅니다. 제조사 사양값 입력")
        if a:
            user = json.load(open(USER_SENSORS, encoding="utf-8")) if USER_SENSORS.exists() else {}
            user[model] = float(a)
            json.dump(user, open(USER_SENSORS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        else:
            needs.append(("카메라", f"'{model}' 센서 크기를 몰라 ODM 자가보정 사용 -> 평평한 면에서 3D 모델이 휘거나 깨질 수 있음",
                          f"센서 가로 크기(mm) (제조사 사양표). 알려주면 sensors.json 에 저장해 다음부터 자동"))


def odm_script(photos, proj, odm_dir, rebuild=False, end_with=None, append=False):
    """ODM 실행 bat 을 쓰고 (bat, 로그) 를 돌려준다. 기본 인자면 예전 run_odm 과 같은 bat.
    end_with='opensfm': CPU 단계까지만 (탐지와 겹쳐 돌릴 때 - 이어서 같은 옵션으로 다시 부르면 ODM 이 끝난 단계를 건너뛰고 고밀도 점군부터 함.
    --end-with·--rerun-all 은 ODM 이 '옵션이 바뀌어 다시 함'으로 보지 않는 옵션). append: 로그를 덮지 않고 이어 붙임 (11/28)."""
    opts = list(ODM_OPTS) + ["--geo", proj / "geo.txt"]
    if rebuild:  # --redo: ODM 은 결과가 있는 단계를 건너뛰므로 예전 결과를 지우고 처음부터 (사진이 늘었을 수 있음)
        opts.append("--rerun-all")
    if camera_json(photos, proj / "fixed_cameras.json"):
        opts += ["--cameras", proj / "fixed_cameras.json", "--use-fixed-camera-params"]
    elif not append:
        log("등록되지 않은 카메라 - ODM 자가보정 사용 (bridgecrack.py SENSORS 에 추가 권장)")
    if end_with:
        opts += ["--end-with", end_with]
    odm_log = proj.parent / f"{proj.name}_odm.log"
    bat = proj.parent / (f"run_{proj.name}_{end_with}.bat" if end_with else f"run_{proj.name}.bat")
    bat.write_text("\r\n".join([
        "@echo off", "set ODM_NONINTERACTIVE=1", f"cd /d {odm_dir}", f"call {odm_dir}\\win32env.bat",
        f"python -X utf8 {odm_dir}\\run.py --project-path {proj.parent} {proj.name} "
        + " ".join(str(o) for o in opts) + f" {'>>' if append else '>'} {odm_log} 2>&1", "exit /b %ERRORLEVEL%", ""]), encoding="ascii")
    return bat, odm_log


def odm_run_bat(bat):
    """ODM bat 을 실행하고 기다림 -> 종료 코드 (끝났는지는 부르는 쪽이 결과 파일로 판단)."""
    return subprocess.run(["cmd", "/c", str(bat)]).returncode


def run_odm(folder, photos, work, proj, odm_dir, rebuild=False):
    odm_prepare(folder, photos, work, proj)
    bat, odm_log = odm_script(photos, proj, odm_dir, rebuild)
    log(f"ODM {'처음부터 다시 ' if rebuild else ''}시작 (로그: {odm_log}) - 사진 {len(photos)}장: "
        f"약 {0.5 * len(photos) / 250:.1f}~{2 * len(photos) / 250:.1f}시간 (후천교 250장에 0.5~2시간)")
    t0 = time.time()
    rc = odm_run_bat(bat)
    if not odm_done(proj):
        raise SystemExit(f"ODM 실패 (exit {rc}) - 로그: {odm_log}")
    log(f"ODM 완료 ({(time.time() - t0) / 60:.0f}분)")


def sfm_cmd(folder, work, base, args, elem):
    """--model3d sfm 의 3D 명령 (sfm_only.py, 11/17 15시에 전체 사진 네 부재를 돌린 방식 그대로) -> (명령, sfm 폴더)."""
    sfm_dir = Path(args.odm_root) / "sfm" / elem.lower().replace("-", "_")
    cmd = [sys.executable, "-X", "utf8", "-u", HERE / "sfm_only.py", folder, sfm_dir, "--model", base, "--geo", work / "geo.txt",
           "--second-pass", "--optimize-cameras", "--join-pass", "--odm", args.odm]
    if getattr(args, "qr", None):
        cmd += ["--qr", args.qr]
    if getattr(args, "tag_size_mm", ""):
        cmd += ["--tag-size-mm", args.tag_size_mm]
    return cmd, sfm_dir


def sfm_finish(base, out, saved):
    """sfm_only.py 가 끝난 뒤: 세운 모델 확인, 잇기 결과가 있으면 둘 중 더 굳은 것을 골라 odm_project.txt 에 적음 -> 쓸 3D 모델."""
    if not odm_done(base):
        raise SystemExit(f"세운 모델을 만들지 못했습니다 - 로그: {out / 'logs' / 'sfm.log'}")
    proj = pick_sfm_model(base)  # 잇기 결과가 있으면 둘 중 더 굳은 것
    saved.write_text(str(proj), encoding="utf-8")  # 다음에 이어서 실행할 때도 같은 모델을 쓰도록
    return proj


def overlap_3d_detect(folder, photos, work, proj, saved, elem, d2, out, args, rebuild=False, whole=False):
    """--order overlap (11/28): 3D 모델의 CPU 단계를 뒤에서 낮은 우선순위로 돌리는 동안 탐지(그래픽카드)를 앞에서 돌리고, 둘 다 끝나면
    3D 의 그래픽카드 단계(ODM 고밀도 점군 OpenMVS, 이어서 메쉬·텍스처)를 돌린다 - 그래픽카드(6 GB)는 늘 한 작업만 쓴다.
    --model3d sfm 은 3D 전체(sfm_only.py)가 CPU 라 통째로 뒤에서 돈다. 돌려주는 값: 쓸 3D 모델 폴더.
    탐지가 실패하면 뒤의 3D 가 끝나기를 기다린 뒤 멈춘다 (ODM 은 특징점 도중에 끊으면 다음 실행이 '이미 함'으로 보고 넘어가서).
    끝난 단계 건너뛰기는 그대로: 탐지는 사진 한 장마다 저장, ODM·sfm_only 는 끝난 단계를 건너뜀.
    whole (--order overlap-all, 11/28 밤): ODM 전체(고밀도 점군·메쉬·텍스처까지)를 뒤에서 - 고밀도 점군이 그래픽카드를 쓰지 않는 설치일 때만
    (odm_densify_gpu). 쓸 수 있는 설치면 overlap 과 같이 CPU 단계만 (그래픽카드는 늘 한 작업만)."""
    n = len(STAGES)
    i4 = STAGES.index("detect") + 1
    sfm = getattr(args, "model3d", "odm") == "sfm"
    bg = None
    avail = free_mb()
    roomy = avail is None or avail >= OVERLAP_MIN_START_MB
    low_note = (f"남은 메모리가 {avail or 0:.0f} MB 뿐이라 (겹쳐 돌리려면 {OVERLAP_MIN_START_MB} MB) 겹쳐 돌리지 않고 탐지 뒤에 3D - "
                "결과는 같고 시간만 예전 순서만큼")
    if whole and not sfm and odm_densify_gpu(args.odm):
        log("ODM 고밀도 점군이 그래픽카드를 쓸 수 있는 설치라(ODM 폴더에 CUDA 대역 nvcuda.dll 이 없음) 3D 전체가 아니라 CPU 단계만 탐지와 같이 "
            "(--order overlap 과 같음 - 그래픽카드는 늘 한 작업만)")
        whole = False
    if sfm:
        base = sfm_base_model(proj)
        cmd, sfm_dir = sfm_cmd(folder, work, base, args, elem)
        bg_log = out / "logs" / "sfm.log"
        if roomy:
            log(f"SfM 만 돌려 덩어리별로 세운 모델을 탐지와 같이 만듭니다 ({sfm_dir} -> {base}, 낮은 우선순위) - 사진 1,500장에 따로 돌리면 2~4시간 "
                "(여러 덩어리로 갈려 잇기까지 하면 3시간쯤 더), 그래픽카드는 쓰지 않음")
            bg = Background(cmd, bg_log, guard=OVERLAP_PAUSE_MB)
        else:
            log(low_note)
    else:
        odm_prepare(folder, photos, work, proj)
        if not whole and not rebuild and odm_cpu_done(proj):  # 지난번에 CPU 단계까지 끝냄 (예: 탐지가 실패해 멈춘 뒤 다시 실행)
            log("ODM CPU 단계(SfM)는 지난번에 끝나 있음 - 탐지 뒤에 고밀도 점군(그래픽카드)부터")
        elif roomy and whole:
            bat, bg_log = odm_script(photos, proj, args.odm, rebuild)
            log(f"ODM {'처음부터 다시 ' if rebuild else ''}전체를 탐지와 같이 시작 (낮은 우선순위, 로그: {bg_log}) - 이 설치의 고밀도 점군은 "
                "그래픽카드를 쓰지 않아(CPU) 탐지와 겹쳐도 그래픽카드를 나눠 쓰지 않음")
            bg = Background(["cmd", "/c", bat], guard=OVERLAP_PAUSE_MB)
        elif roomy:
            bat, bg_log = odm_script(photos, proj, args.odm, rebuild, end_with="opensfm")
            log(f"ODM {'처음부터 다시 ' if rebuild else ''}CPU 단계(사진 읽기·특징점·SfM)를 탐지와 같이 시작 (낮은 우선순위, 로그: {bg_log}) - "
                "고밀도 점군(그래픽카드)은 탐지가 끝난 뒤")
            bg = Background(["cmd", "/c", bat], guard=OVERLAP_PAUSE_MB)
        else:
            log(low_note)
    log(f"[{i4}/{n} detect] 시작" + ((" (3D 전체와 같이)" if whole else " (3D 의 CPU 단계와 같이)") if bg else ""))
    t0 = time.time()
    try:
        run(detect_cmd(folder, d2, elem, args), out / "logs" / "detect.log")
    except KeyboardInterrupt:
        if bg:
            bg.kill()
        raise
    except BaseException as e:
        if bg and bg.running():
            log(f"탐지 실패 ({e}) - 같이 돌던 3D(CPU) 작업이 끝나기를 기다린 뒤 멈춥니다 (중간에 끊으면 다음에 이어서 하기 어려움)")
        if bg:
            bg.wait()
        raise
    log(f"[{i4}/{n} detect] 완료 ({time.time() - t0:.0f}s)")
    # 관리 화면(app/server.py job_progress)은 마지막 '시작' 줄을 '지금 단계'로 보여 줌 -> 탐지 뒤에는 3D 로 (그대로 두면 '탐지'로 남음)
    log(f"[{STAGES.index('odm') + 1}/{n} odm] 시작 (이어서 - 탐지가 끝나 3D 만 남음)")
    if bg:
        if bg.running():
            log("3D 모델(ODM 전체)이 아직 도는 중 - 끝나기를 기다립니다" if whole else "3D 모델의 CPU 단계가 아직 도는 중 - 끝나기를 기다립니다")
        rc = bg.wait()
        paused = f", 메모리가 모자라 {bg.pauses}번 멈췄다 다시 돎" if bg.pauses else ""
        if sfm:
            if rc:
                raise SystemExit(f"실패 (exit {rc}) - 로그: {bg_log}")
            log(f"SfM·세우기 끝 ({bg.seconds / 60:.0f}분, 탐지와 같이 돎{paused})")
        elif whole:
            if rc or not odm_done(proj):
                raise SystemExit(f"ODM 실패 (exit {rc}) - 로그: {bg_log}")
            log(f"ODM 완료 ({bg.seconds / 60:.0f}분, 탐지와 같이 돎{paused})")
            return proj
        elif rc or not odm_cpu_done(proj):
            raise SystemExit(f"ODM CPU 단계 실패 (exit {rc}) - 로그: {bg_log}")
        else:
            log(f"ODM CPU 단계 끝 ({bg.seconds / 60:.0f}분, 탐지와 같이 돎{paused}) - 이어서 고밀도 점군(그래픽카드)·메쉬·텍스처")
    elif sfm:  # 메모리가 모자라 겹쳐 돌리지 않음 -> 예전처럼 탐지 뒤에
        run(cmd, bg_log)
    if sfm:
        return sfm_finish(base, out, saved)
    # 그래픽카드 단계 (CPU 단계를 겹쳐 돌리지 못했으면 ODM 전체 - --redo odm 이면 그때 처음부터)
    bat, odm_log = odm_script(photos, proj, args.odm, rebuild=rebuild and bg is None, append=True)
    t1 = time.time()
    rc = odm_run_bat(bat)
    if not odm_done(proj):
        raise SystemExit(f"ODM 실패 (exit {rc}) - 로그: {odm_log}")
    log(f"ODM 고밀도 점군·메쉬·텍스처 완료 ({(time.time() - t1) / 60:.0f}분)")
    return proj


# ---------------------------------------------------------------- 6. 균열별 사진, GPKG/Excel 링크
def crack_photos(folder, d2, d3, elem, out):
    import cv2
    import geopandas as gpd
    from openpyxl import load_workbook
    from PIL import Image, ImageDraw, ImageFont

    # 2D 균열마다 (180° 돌려 잰 사진인지, bbox) 만 - 사진 한 장씩 읽고 중심선은 버림 (전체 사진 결과 1.5 GB 를 통째로 읽으면 메모리 약 29 GB)
    import cracks_io
    src = {c["id"]: (bool(ph["rotated_180"]), c["bbox"])
           for ph in cracks_io.iter_photos(d2 / f"{elem}_cracks.json", keep_skeleton=False) for c in ph["cracks"]}
    gdf = gpd.read_file(d3 / f"{elem}_cracks_3d.gpkg", layer="cracks")
    (out / "photos").mkdir(parents=True, exist_ok=True)
    for old in (out / "photos").glob("*.jpg"):  # 3D 투영을 다시 하면 번호가 바뀜 -> 예전 번호 사진이 섞이지 않게
        old.unlink()
    font = ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 22)
    for photo, sub in gdf.groupby("photo"):
        img = full = None
        for _, r in sub.iterrows():
            rotated, bbox = src[r["src_id"]]
            if img is None:
                img = imread(folder / photo)
                if rotated:  # 측정 좌표는 180° 돌린 사진 기준
                    img = cv2.rotate(img, cv2.ROTATE_180)
                mp = d2 / "masks" / f"{Path(photo).stem}_mask.png"  # 마스크도 측정 좌표(돌린 사진) 기준
                full = cv2.imdecode(np.fromfile(str(mp), np.uint8), 0) if mp.exists() else None
            H, W = img.shape[:2]
            x, y, w, h = bbox
            half = int(max(w, h) * 0.65 + 150)
            cx, cy = x + w // 2, y + h // 2
            X0, Y0 = max(cx - half, 0), max(cy - half, 0)
            X1, Y1 = min(cx + half, W), min(cy + half, H)
            crop = img[Y0:Y1, X0:X1].copy()
            s = min(1.0, 900 / max(crop.shape[:2]))
            if full is not None:  # 균열 위를 칠하지 않고 균열 모양을 따라 조금 떨어진 테두리 (사람이 균열을 그대로 봄)
                tgt = np.zeros(crop.shape[:2], np.uint8)
                tgt[y - Y0:y - Y0 + h, x - X0:x - X0 + w] = full[y:y + h, x:x + w] > 0
                gap, width = max(6, round(9 / s)), max(3, round(3.5 / s))
                inner = cv2.dilate(tgt, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * gap + 1,) * 2))
                outer = cv2.dilate(tgt, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * (gap + width) + 1,) * 2))
                crop[(outer > 0) & (inner == 0)] = (40, 40, 255)
            else:
                cv2.rectangle(crop, (x - X0 - 12, y - Y0 - 12), (x - X0 + w + 12, y - Y0 + h + 12), (40, 40, 255), 4)
            crop = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            pil = Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
            dr = ImageDraw.Draw(pil)
            # 폭은 목록·보고서와 같은 추정 최대폭(밝기 기반)으로 적는다 (11/17 전에는 픽셀 폭이라 표의 값과 달랐다: 예 2.03 ↔ 0.94 mm).
            # 추정 폭을 못 잰 균열만 픽셀 폭을 'W(px)' 로 적음
            west = r.get("width_est_max_mm")
            wtxt = f"W {west:.2f} mm" if west is not None and west == west else f"W(px) {r['width_max_mm']:.2f} mm"
            text = f"{r['id']}  {r['status']}  L {r['length_m']:.2f} m  {wtxt}  ({photo[-8:-4]})"
            dr.rectangle((0, 0, pil.width, 34), fill=(0, 0, 0))
            dr.text((8, 4), text, font=font, fill=(255, 212, 0) if r["status"] == "균열" else (255, 150, 30))
            pil.save(out / "photos" / f"{r['id']}.jpg", quality=85)
    gdf["photo_file"] = "photos/" + gdf["id"] + ".jpg"
    gdf.drop(columns=["src_id"]).to_file(out / f"{elem}_균열.gpkg", layer="cracks", driver="GPKG")

    # Excel: 3D 목록 + 사진 링크 열
    wb = load_workbook(d3 / f"{elem}_3d_균열목록.xlsx")
    ws = wb["균열목록"]
    col = ws.max_column + 1
    ws.cell(1, col, "사진").font = copy(ws.cell(1, 1).font)
    ws.cell(1, col).fill = copy(ws.cell(1, 1).fill)
    for i in range(2, ws.max_row + 1):
        cid = ws.cell(i, 1).value
        cell = ws.cell(i, col, "보기")
        cell.hyperlink = f"photos/{cid}.jpg"
        cell.style = "Hyperlink"
    wb.save(out / f"{elem}_균열목록.xlsx")
    log(f"균열 사진 {len(gdf)}장")


# ---------------------------------------------------------------- 7. 뷰어
def build_viewer(proj, d3, elem, out):
    v = out / "viewer"
    v.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "viewer" / "index.html", v / "index.html")
    shutil.copy(d3 / f"{elem}_cracks_3d.json", v / "cracks.json")
    json.dump({"model": "model.glb", "cracks": {"result": "cracks.json"}, "photos": "../photos"},
              open(v / "config.json", "w", encoding="utf-8"))
    run([sys.executable, HERE / "make_viewer_model.py", proj, v / "cracks.json", v / "model.glb"],
        out / "logs" / "viewer.log")
    # 더블클릭으로 여는 실행 파일 (cmd 는 bat 를 시스템 코드페이지로 읽음)
    (out / "뷰어_열기.bat").write_bytes("\r\n".join([
        "@echo off", 'cd /d "%~dp0"',
        f'start "균열 뷰어 서버 (닫으면 뷰어 종료)" "{sys.executable}" -m http.server 8765',
        "timeout /t 2 >nul", "start \"\" http://localhost:8765/viewer/", ""]).encode("mbcs"))


# ---------------------------------------------------------------- 메인
def group_folders(codes, root):
    """[(폴더, 부재코드, 확인필요)] -> 부재마다 하나. 같은 부재 코드가 나오는 폴더가 여럿이면 (예: 'p2 southbound lane' 과
    'p2 southbound lane N,E,W' = 같은 교각의 다른 면) 사진을 <교량폴더>/_부재별_사진/<부재> 에 하드링크로 모아
    (용량을 더 쓰지 않고 원본은 그대로) 한 부재로 분석한다. 따로 돌리면 둘째 폴더는 첫째 결과가 있어 '이미 완료'로
    건너뛰어지거나 결과를 덮는다 (11/10)."""
    by = {}
    for f, elem, need in codes:
        by.setdefault(elem, []).append((f, need))
    out = []
    for elem, items in by.items():
        ns = [n for _, n in items if n]
        if len(items) == 1:
            out.append((items[0][0], elem, ns))
            continue
        dst = root / "_부재별_사진" / elem
        dst.mkdir(parents=True, exist_ok=True)
        new, clash = 0, []
        for f, _ in items:
            for p in sorted(q for q in f.iterdir() if q.suffix.lower() in (".jpg", ".jpeg")):
                q = dst / p.name
                if q.exists():
                    if q.stat().st_size != p.stat().st_size:
                        clash.append(f"{f.name}/{p.name}")
                    continue
                try:
                    os.link(p, q)
                except OSError:
                    shutil.copy2(p, q)
                new += 1
        (dst / "원본_폴더.txt").write_text("\n".join(str(f) for f, _ in items) + "\n", encoding="utf-8")
        n = sum(1 for q in dst.iterdir() if q.suffix.lower() in (".jpg", ".jpeg"))
        log(f"{elem}: 폴더 {len(items)}개({', '.join(f.name for f, _ in items)})를 한 부재로 묶음 -> {dst} "
            f"(사진 {n}장, 이번에 새로 연결 {new}장)")
        if clash:
            ns.append(("사진 이름 겹침", f"이름이 같고 크기가 다른 사진 {len(clash)}장 - 먼저 나온 폴더 것만 씀 ({', '.join(clash[:3])})",
                       "두 폴더에 같은 이름의 다른 사진이 있는지 확인"))
        out.append((dst, elem, ns))
    return out


def analyse(folder, elem, args):
    work = Path(args.work) / elem if args.work else HERE / "runs" / elem
    out = work / "결과"
    d2 = work / "2d"
    d3 = d2 / "3d"
    # 이어서 실행할 때 처음 쓴 3D 모델을 다시 쓰도록 경로를 작업 폴더에 기록
    saved = work / "odm_project.txt"
    if args.odm_project:
        proj = Path(args.odm_project)
    elif saved.exists():
        # utf-8-sig: 이 파일을 손으로 고치며 BOM 이 붙어도(PowerShell 5.1 의 Set-Content -Encoding utf8, 옛 메모장) 경로 앞에 보이지 않는
        # 글자가 붙어 '없는 폴더'가 되지 않게 (11/17 통합 경로 시험에서 겪음). 바로 아래에서 BOM 없이 다시 써 두므로 다른 도구는 그대로 읽는다
        proj = Path(saved.read_text(encoding="utf-8-sig").strip().strip('"'))
    elif getattr(args, "model3d", "odm") == "sfm":  # SfM 만 + 덩어리별로 세운 모델 (11/17)
        proj = Path(args.odm_root) / "pieces" / elem.lower().replace("-", "_")
    else:
        proj = Path(args.odm_root) / elem.lower().replace("-", "_")
    for d in (work, out / "logs"):
        d.mkdir(parents=True, exist_ok=True)
    saved.write_text(str(proj), encoding="utf-8")
    redo = STAGES.index(args.redo) if args.redo else len(STAGES)
    stop = STAGES.index(args.until) if args.until else len(STAGES) - 1
    done = {
        "scan": (work / "photos.json").exists(),
        "gps": (work / "geo.txt").exists(),
        "odm": odm_done(proj),
        "detect": (d2 / f"{elem}_cracks.json").exists(),
        "project": (d3 / f"{elem}_cracks_3d.gpkg").exists(),
        "photos": (out / f"{elem}_균열.gpkg").exists(),
        "viewer": (out / "viewer" / "model.glb").exists(),
        "qgis": (out / f"{elem}_QGIS.qgz").exists(),
        "depth": False,  # 점검자가 입력 양식에 값을 넣었을 수 있으니 매번 다시 읽음
        "report": False,  # 요약·확인필요·보고서는 몇 초라 매번 새로 만듦
    }
    log(f"=== {elem}: {folder}")
    log(f"작업 폴더 {work} / ODM {proj}")
    # '3D_나중에.txt' 가 작업 폴더나 그 위 폴더에 있으면, 3D 모델(ODM)이 아직 없는 부재는 탐지까지만 한다 (2026-11-16).
    # 다리 밑 사진은 ODM 모델이 여러 덩어리로 갈려 3D 단계를 믿을 수 없는 경우가 있어(odm_check), 오래 걸리는 탐지(사진별, 3D 와 무관)부터
    # 끝내 두려는 것. 파일을 지우고 같은 명령을 다시 실행하면 3D 모델부터 이어서 한다 (탐지는 '이미 완료'로 건너뜀).
    later = next((p for p in (work / "3D_나중에.txt", work.parent / "3D_나중에.txt") if p.exists()), None)
    skip_odm = later is not None and not done["odm"]
    if skip_odm:
        stop = min(stop, STAGES.index("detect"))
        log(f"{later} 가 있어 3D 모델(ODM)은 나중으로 미루고 탐지까지만 합니다")
    photos = None
    n = len(STAGES)
    order = getattr(args, "order", "3d-first")
    plan = stage_plan(stop, order)
    with_3d = set()  # overlap: 3D 단계와 같이 이미 끝낸 단계 (탐지)
    if order != "3d-first" and "odm" in plan and "detect" in plan and not skip_odm:
        log("순서: " + {"detect-first": "탐지 먼저, 3D 모델은 그 뒤",
                        "overlap-all": "3D 전체를 탐지와 같이 (고밀도 점군이 그래픽카드를 쓰지 않는 설치일 때 - 아니면 overlap 과 같음)"}.get(
            order, "3D 의 CPU 단계를 탐지와 같이 돌리고, 그래픽카드를 쓰는 3D 단계는 탐지 뒤") + f" (--order {order})")
    for st in plan:
        i = STAGES.index(st)
        if st in with_3d:
            continue
        if st == "odm" and skip_odm:
            log(f"[{i + 1}/{n} {st}] 나중에 - 건너뜀")
            continue
        if done[st] and i < redo:
            log(f"[{i + 1}/{n} {st}] 이미 완료 - 건너뜀")
            continue
        log(f"[{i + 1}/{n} {st}] 시작")
        t0 = time.time()
        if st in ("scan", "gps", "odm", "report") and photos is None:
            photos = scan(folder, work) if st == "scan" or not done["scan"] \
                else json.load(open(work / "photos.json", encoding="utf-8"))
            if "gps_std_m" not in photos[0]:  # 예전 버전 scan 결과면 다시 읽음
                photos = scan(folder, work)
        if st == "gps":
            fix_gps(photos, work)
        elif st == "odm":
            if order in ("overlap", "overlap-all") and "detect" in plan and not (done["detect"] and STAGES.index("detect") < redo):
                # (나) 3D 의 CPU 단계를 뒤에서, 탐지를 앞에서 같이 -> 그다음 3D 의 그래픽카드 단계 (11/28)
                # overlap-all: 고밀도 점군이 그래픽카드를 쓰지 않는 설치면 ODM 전체를 뒤에서 (11/28 밤 실측으로 더함)
                proj = overlap_3d_detect(folder, photos, work, proj, saved, elem, d2, out, args, rebuild=i >= redo,
                                         whole=order == "overlap-all")
                with_3d.add("detect")
            elif getattr(args, "model3d", "odm") == "sfm":
                # SfM 만 돌려 덩어리별로 세운 모델 (sfm_only.py, 11/17): 고밀도 점군 없이 CPU 만, 다리 밑처럼 덩어리가 갈리는 사진용
                # (11/17 15시) 전체 사진 네 부재를 돌려 확인한 방식 그대로: 2차 매칭 + 카메라 내부값 보정(없으면 모델 안에서 축척이 구간마다
                # 달라짐 - 실험 e2 ↔ e3) + 잇기(여러 덩어리로 갈리면 세운 모델의 좌표계에서 다시 매칭해 <모델>_j, 덩어리가 하나면 몇 초 만에 끝남)
                base = sfm_base_model(proj)
                cmd, sfm_dir = sfm_cmd(folder, work, base, args, elem)
                log(f"SfM 만 돌려 덩어리별로 세운 모델을 만듭니다 ({sfm_dir} -> {base}) - 사진 1,500장에 2~4시간 (여러 덩어리로 갈려 잇기까지 하면 "
                    "3시간쯤 더), 그래픽카드는 쓰지 않음")
                run(cmd, out / "logs" / "sfm.log")
                proj = sfm_finish(base, out, saved)
            else:
                run_odm(folder, photos, work, proj, args.odm, rebuild=i >= redo)
            import odm_check
            log(odm_check.check(proj)["note"])  # 휜 모델이면 바로 로그에 (결과 보고서·확인필요에도 quality 가 남김)
        elif st == "detect":
            run(detect_cmd(folder, d2, elem, args), out / "logs" / "detect.log")
        elif st == "project":
            run([sys.executable, HERE / "project_to_3d.py", d2 / f"{elem}_cracks.json", proj,
                 "--yaw-offset", str(args.yaw_offset), "--photos", folder]
                + (["--width-rule", args.width_rule] if getattr(args, "width_rule", "all") != "all" else []),
                out / "logs" / "project.log")
        elif st == "photos":
            crack_photos(folder, d2, d3, elem, out)
        elif st == "depth":
            import crack_depth
            cr = json.load(open(d3 / f"{elem}_cracks_3d.json", encoding="utf-8"))["cracks"]
            m, k, tpl, _ = crack_depth.apply(out, elem, cr)
            log(f"균열 깊이: 측정값 {m}개 반영" + (f", 입력값 확인 필요 {k - m}개" if k > m else "") + f" (양식: {tpl.name})")
        elif st == "viewer":
            build_viewer(proj, d3, elem, out)
        elif st == "qgis":
            qgis = next((q for q in QGIS_PY if q.exists()), None)
            if qgis is None:
                log("QGIS 가 설치되어 있지 않아 .qgz 생략 (GPKG 는 그대로 QGIS 에서 열 수 있음)")
                continue
            try:  # QGIS 가 주요 균열을 따로 칠하도록 지금 결과로 목록부터 (보고서 단계 전이라 옛 목록이 남아 있을 수 있음)
                import critical
                critical.write_json(critical.pick(work), out / f"{elem}_주요균열.json")
            except Exception as e:  # noqa: BLE001
                log(f"주요 균열 목록을 못 만듦 (QGIS 강조 없이 계속): {e}")
            run([qgis, HERE / "make_qgis_project.py", out / f"{elem}_균열.gpkg", out / f"{elem}_QGIS.qgz",
                 out / f"{elem}_위치도.png"], out / "logs" / "qgis.log")
        elif st == "report":
            s = write_summary(folder, photos, proj, d3, elem, out, args)
            # 펜 (11/19): 주요 균열을 세부지침 기준표(pen\criteria.md)에 대조한 등급 초안 + 보고서 초안. 몇 초 (Claude 를 쓰면 1~2분).
            # 11/23: 결과보고서에 '상태평가 등급 초안' 쪽이 생겨서 보고서(make_report)보다 먼저 돈다 (예전에는 이 단계 맨 끝).
            # 실패해도 분석 결과는 그대로 둔다 (보고서는 그 쪽만 빼고 만듦)
            try:
                import agent_pen
                pd = agent_pen.run(work, getattr(args, "pen_llm", "none"))
                log("펜(등급 초안): " + (", ".join(f"{m['member']} {m['grade'] or '없음'}({m['status']})" for m in pd["members"])
                                       or "등급 없음") + f" · 부재 형식 확인 전 면 {len(pd['unknown_faces'])}개 · {pd['llm']['cost']}"
                    + (f" · Claude 쪽 오류: {pd['error']}" if pd["error"] else ""))
            except Exception as e:  # noqa: BLE001
                log(f"펜(등급 초안) 실패 (분석 결과는 그대로): {e}")
            run([sys.executable, HERE / "make_report.py", out / "report.json", d3 / f"{elem}_cracks_3d.json",
                 out / f"{elem}_결과보고서.pptx"], out / "logs" / "report.log")
            # QGIS 입면도: 외관조사망도.gpkg 는 위 보고서(make_elevation)에서 새로 만들어지므로 qgis 단계가 아니라 여기서
            qgis = next((q for q in QGIS_PY if q.exists()), None)
            gpkg = out / f"{elem}_외관조사망도.gpkg"
            if qgis and gpkg.exists() and (HERE / "make_qgis_elevation.py").exists():
                try:
                    run([qgis, HERE / "make_qgis_elevation.py", gpkg], out / "logs" / "qgis_elevation.log", timeout=QGIS_EXTRA_TIMEOUT)
                except SystemExit as e:  # 입면도가 안 만들어져도 분석 결과는 그대로 둠
                    log(f"QGIS 입면도 실패: {e}")
            # QGIS 3D 보기 (부재 점군 + 균열 3D 선, 1~2분): qgis 단계의 cracks_tm 이 있어야 해서 그 뒤인 여기서
            if qgis and (out / f"{elem}_균열.gpkg").exists() and (HERE / "make_qgis_3d.py").exists():
                try:
                    run([qgis, HERE / "make_qgis_3d.py", work], out / "logs" / "qgis_3d.log", timeout=QGIS_EXTRA_TIMEOUT)
                except SystemExit as e:
                    log(f"QGIS 3D 보기 실패: {e}")
            log(f"=== {elem} 끝: 통합 균열 {s['3D 통합 균열 수']}개 -> {out}")
        log(f"[{i + 1}/{n} {st}] 완료 ({time.time() - t0:.0f}s)")


def main():
    ap = argparse.ArgumentParser(description="교량 드론 사진 -> 3D 모델 -> 균열 자동 디지타이징·측정·넘버링")
    ap.add_argument("folder", help="사진 폴더, 또는 부재별 사진 폴더들이 들어 있는 교량 폴더")
    ap.add_argument("--bridge", required=True, help="교량 코드 (예: HC = 후천교)")
    ap.add_argument("--element", default=None, help="부재코드 직접 지정 (사진 폴더 하나일 때)")
    ap.add_argument("--model", default=None, help="탐지 모델 (기본: 재학습 루프가 고른 retrain/runs/current.json)")
    ap.add_argument("--conf", default=None)
    ap.add_argument("--verifier", default=None, help="2단계 검증기 json (기본: current.json, none = 끔)")
    ap.add_argument("--work", default=None, help="작업 폴더 (기본: ./runs)")
    ap.add_argument("--odm", default=r"C:\ODM", help="OpenDroneMap 설치 폴더")
    ap.add_argument("--odm-root", default=r"C:\odm_projects", help="ODM 프로젝트 폴더 (한글/공백 없는 경로)")
    ap.add_argument("--odm-project", default=None, help="이미 만든 ODM 프로젝트 재사용")
    ap.add_argument("--model3d", choices=["odm", "sfm"], default="odm",
                    help="3D 모델 만드는 방법: odm = OpenDroneMap 전체(고밀도 점군·메쉬, 기본) / sfm = SfM 만 돌려 덩어리별로 세운 모델 "
                         "(sfm_only.py + piece_align.py - 다리 밑처럼 사진이 여러 덩어리로 갈릴 때, 그래픽카드 없이 2~4시간. "
                         "2차 매칭·카메라 보정을 하고, 여러 덩어리로 갈리면 다시 이어 더 굳은 모델을 고름)")
    ap.add_argument("--qr", default=None, help="--model3d sfm: QR 검출 CSV (qr_gcp.py find 결과) - 측량 태그로 위치·축척을 맞춤")
    ap.add_argument("--tag-size-mm", default="", help='--model3d sfm: QR 무늬 한 변 길이 (예: "68.5") - 상대 고도로 축척을 못 정하는 덩어리용')
    ap.add_argument("--order", choices=ORDERS, default="3d-first",
                    help="3D 모델(3단계)과 사진 탐지(4단계)의 순서 - 탐지는 3D 를 쓰지 않음 (11/28): 3d-first = 3D 를 다 만든 뒤 탐지 (기본, 예전 그대로) / "
                         "detect-first = 탐지 먼저, 3D 는 그 뒤 (전체 시간은 같고 탐지 결과가 먼저 나옴) / "
                         "overlap = 3D 의 CPU 단계(사진 읽기·특징점·SfM)를 낮은 우선순위로 탐지(그래픽카드)와 같이 돌리고, 그래픽카드를 쓰는 "
                         "고밀도 점군(OpenMVS)·메쉬·텍스처는 탐지가 끝난 뒤 (--model3d sfm 은 3D 전체가 CPU 라 통째로 같이) / "
                         "overlap-all = ODM 전체를 탐지와 같이 - 이 PC 의 ODM 은 고밀도 점군도 그래픽카드를 쓰지 않아서 (11/28 실측, ODM 폴더의 "
                         "CUDA 대역 nvcuda.dll 때문). 그 대역이 없는 설치면 overlap 과 같음. "
                         "단계 번호(--until·--redo)는 순서와 상관없이 그대로")
    ap.add_argument("--redo", choices=STAGES, default=None, help="이 단계부터 결과가 있어도 다시 실행")
    ap.add_argument("--until", choices=STAGES, default=None, help="이 단계까지만 실행 (단계 번호 기준 - 탐지 먼저여도 --until detect 는 3D 포함)")
    ap.add_argument("--no-ask", action="store_true", help="모르는 값을 묻지 않고 기본값으로 진행 (확인필요.txt 에는 남김)")
    ap.add_argument("--yaw-offset", type=float, default=0, help="면 방향: 기록된 카메라 방위에 더할 각도 (현장 확인으로 반대면 180)")
    ap.add_argument("--width-rule", choices=["all", "perp", "cos"], default="all",
                    help="여러 사진의 추정 폭을 하나로: all = 모든 사진 중앙값 (기본), perp = 면에 수직 20° 안 사진 우선 (11/17 교수님 제안), "
                         "cos = 수직에 가까울수록 무겁게 - project_to_3d.py --width-rule 로 넘김 (바꾸면 --redo project)")
    ap.add_argument("--pen-llm", choices=["none", "api", "cli"], default="none",
                    help="보고서 단계 끝의 펜(agent_pen.py, 기준표 대조 등급 초안): none = Claude 없이 문장틀 (기본), "
                         "api = Claude API (ANTHROPIC_API_KEY), cli = 이 PC 의 Claude Code (로그인 필요)")
    args = ap.parse_args()
    cur = load_current()
    args.model = args.model or cur["model"]
    args.conf = str(args.conf or cur.get("conf", 0.1))
    args.verifier = args.verifier or cur.get("verifier") or "none"
    global ASK
    ASK = not args.no_ask

    root = Path(args.folder)
    has_jpg = any(p.suffix.lower() in (".jpg", ".jpeg") for p in root.iterdir())
    folders = [root] if has_jpg else sorted(
        d for d in root.iterdir() if d.is_dir() and any(p.suffix.lower() in (".jpg", ".jpeg") for p in d.iterdir()))
    if not folders:
        raise SystemExit(f"사진 폴더를 찾지 못했습니다: {root}")
    if not args.odm_project and not Path(args.odm, "run.py").exists():
        raise SystemExit(f"OpenDroneMap 을 찾지 못했습니다: {args.odm}\n"
                         "설치.bat 으로 설치하거나 --odm <설치 폴더> 로 위치를 알려주세요.")
    failed, codes = [], []
    for k, f in enumerate(folders, 1):
        elem, need = args.element if args.element and len(folders) == 1 else element_code(f.name, args.bridge), None
        if elem.split("-")[1:2] in (["X"], []):  # 폴더 이름에서 부재(p2, s1 ...)를 못 찾음
            default = f"{args.bridge}-E{k:02d}"
            elem = ask(f"'{f.name}' 폴더 이름에서 부재(P2, S1 ...)를 못 찾았습니다. 부재코드 입력 "
                       f"(예: {args.bridge}-P2-SB)", default).upper()
            if elem == default:
                need = ("부재코드", f"폴더 이름에서 부재를 알 수 없어 임시 코드 {default} 사용",
                        "부재 이름 (예: P2 남측) -> --element 로 지정하거나 폴더 이름에 p2, s1 등을 넣기")
        codes.append((f, elem, need))
    groups = group_folders(codes, root)
    for f, elem, ns in groups:
        needs.clear()
        needs.extend(ns)
        try:
            analyse(f, elem, args)
        except (SystemExit, Exception) as e:  # 한 부재가 실패해도 나머지 부재는 계속
            if len(groups) == 1:
                raise
            log(f"!!! {elem} 실패: {e} -> 다음 부재로 넘어감")
            failed.append((elem, str(e)))
    if failed:
        log(f"실패한 부재 {len(failed)}개 (같은 명령을 다시 실행하면 끝난 단계는 건너뛰고 이어서 함):")
        for elem, e in failed:
            log(f"  {elem}: {e}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
