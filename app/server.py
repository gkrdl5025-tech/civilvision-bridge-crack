"""
교량 균열 분석 관리 화면 (내 컴퓨터에서만 열리는 웹 화면)

  균열분석_관리화면.bat 더블클릭 -> 브라우저 http://localhost:8770

- 분석 결과: 부재별 요약, 면별 균열, 확인필요, 보고서·Excel·QGIS·3D 뷰어 열기
- 새 분석: 사진 폴더를 고르면 bridgecrack.py 를 돌리고 단계별 진행을 보여줌
- 정확도 올리기: retrain/loop.py (검수 묶음 만들기 -> 검수 -> 학습·평가)
작업은 GPU 가 하나라서 한 번에 하나씩 순서대로 돈다. 이 창을 닫아도 이미 시작한 작업은 끝까지 간다.
"""
import base64
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

APP = Path(__file__).resolve().parent
ROOT = APP.parent
# 결과 폴더 (11/18): runs = 예전 일부 사진 결과, runs_full = 11/17 전체 사진 결과. 화면 위쪽에서 골라 app/settings.json 에 기억한다.
# 처음에는 전체 사진 결과가 있으면 그것 (예전 S1 결과는 태그 보정이 틀려 길이가 약 24 % 크다 - README)
RUNS_ROOTS = {"runs_full": ROOT / "runs_full", "runs": ROOT / "runs"}
RUNS_LABEL = {"runs_full": "전체 사진 결과", "runs": "예전 일부 사진 결과"}
SETTINGS = APP / "settings.json"


def _pick_runs():
    try:
        key = json.load(open(SETTINGS, encoding="utf-8")).get("runs")
    except (OSError, ValueError):
        key = None
    if key in RUNS_ROOTS and RUNS_ROOTS[key].exists():
        return key
    return "runs_full" if RUNS_ROOTS["runs_full"].exists() else "runs"


RUNS_KEY = _pick_runs()
RUNS = RUNS_ROOTS[RUNS_KEY]
RETRAIN = ROOT / "retrain"
JOBS = APP / "jobs"
PORT = 8770
PY = sys.executable
NOWIN = 0x08000000  # CREATE_NO_WINDOW
STAGES = ["scan", "gps", "odm", "detect", "project", "photos", "depth", "viewer", "qgis", "report"]
LOCK = threading.Lock()


def jload(p, default=None):
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def alive(pid):
    """윈도우에서 프로세스가 아직 도는지 (서버를 다시 켜도 진행 중인 작업을 이어서 보여주려고)."""
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(h)
    return code.value == 259  # STILL_ACTIVE


def inside(p, base):
    try:
        Path(p).resolve().relative_to(Path(base).resolve())
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------- 분석 결과 읽기
def photo_dir(p):
    """report.json 에 적힌 사진 폴더 -> 지금 있는 위치 (데이터 폴더가 옮겨졌으면 따라감 - paths.py, 2026-11-17)."""
    if not p:
        return p
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import paths
    return str(paths.photo_dir(p))


def stage_done(work, elem):
    out, d2 = work / "결과", work / "2d"
    proj = Path((work / "odm_project.txt").read_text(encoding="utf-8").strip()) if (work / "odm_project.txt").exists() else None
    odm = bool(proj) and all((proj / f).exists() for f in (
        "opensfm/reconstruction.json", "odm_meshing/odm_mesh.ply", "odm_texturing/odm_textured_model_geo.obj"))
    return {
        "scan": (work / "photos.json").exists(), "gps": (work / "geo.txt").exists(), "odm": odm,
        "detect": (d2 / f"{elem}_cracks.json").exists(), "project": (d2 / "3d" / f"{elem}_cracks_3d.gpkg").exists(),
        "photos": (out / f"{elem}_균열.gpkg").exists(), "depth": (out / f"{elem}_균열깊이_입력.xlsx").exists(),
        "viewer": (out / "viewer" / "model.glb").exists(), "qgis": (out / f"{elem}_QGIS.qgz").exists(),
        "report": (out / f"{elem}_결과보고서.pptx").exists(),
    }


_C3 = {}  # 3D 균열 파일 요약 (11/27): 화면이 2.5초마다 묻는데 수십 MB 파일을 매번 읽어 응답이 6초 걸리던 것 -> 파일이 바뀔 때만 다시 읽음


def c3_summary(p):
    try:
        mt = p.stat().st_mtime
    except OSError:
        return None
    hit = _C3.get(str(p))
    if hit and hit[0] == mt:
        return hit[1]
    c3 = jload(p)
    if not c3:
        return None
    cr = c3["cracks"]
    faces = {}
    for c in cr:
        faces[c["face"]] = faces.get(c["face"], 0) + 1
    real = [c for c in cr if c["status"] == "균열"]
    d = dict(total=len(cr), real=len(real), review=len(cr) - len(real), faces=faces,
             length_m=round(sum(c["length_m"] for c in cr), 1), summary=c3.get("summary", {}),
             top=[{"id": c["id"], "face": c["face"], "length_m": c["length_m"], "width_max_mm": c["width_max_mm"],
                   "width_est_max_mm": c.get("width_est_max_mm"),
                   "status": c["status"], "photos": c.get("photos")}
                  for c in sorted(cr, key=lambda c: (-_wid(c), -c["length_m"]))[:60]])  # 폭 순 (12/1, 주요 균열은 폭이 기준)
    _C3[str(p)] = (mt, d)
    return d


def element_info(work):
    elem = work.name
    out = work / "결과"
    info = {"elem": elem, "stages": stage_done(work, elem), "files": {}, "needs": [], "quality": []}
    # 이 화면 밖에서 시작한 3D 모델 작업도 '진행 중'으로 보이게 (ODM 로그가 최근 15분 안에 바뀌었으면)
    pt = work / "odm_project.txt"
    if pt.exists() and not info["stages"]["odm"]:
        proj = Path(pt.read_text(encoding="utf-8").strip())
        lg = proj.parent / f"{proj.name}_odm.log"
        if lg.exists() and time.time() - lg.stat().st_mtime < 900:
            info["live"] = "odm"
    photos = jload(work / "photos.json", [])
    info["n_photos"] = len(photos)
    rep = jload(out / "report.json")
    if rep:
        info.update(needs=rep.get("needs", []), quality=rep.get("quality", []), date=rep.get("date"),
                    pixel_mm=rep.get("pixel_mm"), photo_folder=photo_dir(rep.get("folder")), depths=len(rep.get("depths") or {}))
    # 사진 폴더에 사진이 늘거나 줄었으면 (구글 드라이브 나머지 압축을 풀어 넣은 경우 등) 알림
    if info.get("photo_folder") and Path(info["photo_folder"]).is_dir() and photos:
        now = sum(1 for f in Path(info["photo_folder"]).iterdir() if f.suffix.lower() in (".jpg", ".jpeg"))
        if now != len(photos):
            info["photos_changed"] = [len(photos), now]
    d3 = c3_summary(work / "2d" / "3d" / f"{elem}_cracks_3d.json")
    if d3:
        info.update(d3)
    for key, name in (("report", f"{elem}_결과보고서.pptx"), ("pen", f"{elem}_펜_보고서초안.html"),
                      ("excel", f"{elem}_균열목록.xlsx"), ("qgis", f"{elem}_QGIS.qgz"),
                      ("depth", f"{elem}_균열깊이_입력.xlsx"), ("needs", "확인필요.txt"), ("summary", "요약.txt"),
                      ("map", f"{elem}_위치도.png"), ("elev_pdf", f"{elem}_외관조사망도.pdf"),
                      ("elev_dxf", f"{elem}_외관조사망도.dxf"), ("elev_png", f"{elem}_외관조사망도.png"),
                      ("crit_xlsx", f"{elem}_주요균열.xlsx"), ("crit_pdf", f"{elem}_외관조사망도_주요균열.pdf"),
                      ("crit_dxf", f"{elem}_외관조사망도_주요균열.dxf"), ("crit_png", f"{elem}_외관조사망도_주요균열.png")):
        if (out / name).exists():
            info["files"][key] = name
    info["viewer"] = (out / "viewer" / "index.html").exists()
    info["ref3d"] = (out / "ref3d" / "model.glb").exists()  # 3D 성과품(iTwin)을 이 부재 자리에 맞춘 것 (tools/ref3d_from_sm.py, 12/1)
    info["mtime"] = max((p.stat().st_mtime for p in out.glob("*") if p.is_file()), default=work.stat().st_mtime)
    # 상태평가 등급 초안 ('펜', critical/pen) - 첫 화면 게이지 줄과 부재 화면에 보여 줌 (11/27 화면 새 디자인)
    pen = jload(out / f"{elem}_펜_등급초안.json")
    if pen:
        pm = (pen.get("members") or [{}])[0] or {}
        info["grade"] = {**{k: pm.get(k) for k in ("grade", "status", "by", "value", "if_all", "n_main", "n_human", "n_hold")},
                         "created": pen.get("created")}
    return info


# ---------------------------------------------------------------- 새 디자인 화면용 (11/27): 펼친 면, 사진 썸네일
CACHE = APP / "cache"
FACES_VER = 2  # 2 = 12/1 폭 기준 (폭이 주요 균열 폭 이상이면 짧아도 선을 보냄)


def _wid(c):
    """보고용 최대폭 (crack_width.best_width 와 같음: 추정 최대폭이 있으면 그것, 없으면 픽셀 폭)."""
    v = c.get("width_est_max_mm")
    return float(v if v is not None else c.get("width_max_mm") or 0.0)
OLD_PAGE = APP / "이전화면_20261127.html"  # 디자인 합치기 전 관리 화면 그대로 (/old 로 엶, 11/27 사용자 요청으로 남김, 같은 API 를 씀)
NEW_PAGE = APP / "새화면_합친디자인_20261127.html"  # 합친 디자인 (/new, 사용자가 '전부 이상하다'고 해서 기본 / 에서 내림)
V2_PAGE = APP / "시안2_종이판_20261127.html"  # 2차 시안 2 '점검 보고서'를 실제 화면에 입힌 것 (/v2, 11/27 저녁 '종이 문서 같은 틀이 이상하다'고 해서 기본에서 내림)
V3_PAGE = APP / "애플형_20261127.html"  # 애플처럼 (/v3, 11/27 밤 사용자 '공학도 이미지와 멀다, 애플은 엄청 좋잖아' - 써 보고 고르면 기본으로)
V4_PAGE = APP / "관제실형_20261129.html"  # 관제실형 (/v4, 11/29 사용자 '대학생이 만든 것 같다, SF 느낌의 전문 프로그램' - 써 보고 고르면 기본으로)
# 12/1 사용자 '하얀바탕 저 애플형 좋아. 3d모델링 분석할땐 검은색으로 뜨는 게 좋아. 저걸 합쳐봐':
# 기본 / = 흰 애플형(요약·부재·보고서·새 분석·정확도), 3D 분석으로 들어가면 /console = 검은 관제실형 (V4_PAGE 그대로)
MERGED_PAGE = APP / "통합형_20261201.html"


def simplify_line(uv, tol=0.01, max_pts=80):
    """면 좌표 선(m)을 tol(1 cm) 안에서 점을 줄임 (Ramer-Douglas-Peucker). 화면 그리기용 - 측정값은 바꾸지 않음."""
    import numpy as np
    uv = np.asarray(uv, float)
    if len(uv) <= 2:
        return uv
    keep = np.zeros(len(uv), bool)
    keep[[0, -1]] = True
    stack = [(0, len(uv) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        p, q = uv[a], uv[b]
        d = q - p
        n = float(np.hypot(*d))
        seg = uv[a + 1:b] - p
        dist = np.abs(seg[:, 0] * d[1] - seg[:, 1] * d[0]) / n if n > 1e-9 else np.hypot(seg[:, 0], seg[:, 1])
        i = int(np.argmax(dist))
        if dist[i] > tol:
            keep[a + 1 + i] = True
            stack += [(a, a + 1 + i), (a + 1 + i, b)]
    out = uv[keep]
    if len(out) > max_pts:
        out = out[np.linspace(0, len(out) - 1, max_pts).round().astype(int)]
    return out


def faces_data(elem):
    """부재 화면 '펼친 면': 면마다 정면에서 본 좌표(m)로 옮긴 균열선. 외관조사망도(make_elevation)와 같은 면 좌표계·회전·축척.
    주요 균열·확인 후보·곧은 이음선이 될 수 있는 길이(저장된 기준 중 가장 짧은 것) 이상만 보냄 - 화면이 어느 선을 어떤 색으로
    그릴지는 주요 균열 탭과 같은 규칙(classify)으로 정함. 결과 파일이 바뀌면 다시 계산 (app/cache)."""
    p3 = RUNS / elem / "2d" / "3d" / f"{elem}_cracks_3d.json"
    if not p3.exists():
        return None
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import critical
    r = critical.rules()
    # 12/1 주요 균열 기준이 폭(0.2 mm)으로 바뀌어 길이 조건이 0 이 됨 - 그래도 모든 선을 보내지 않고
    # (길이가 예전 선 기준 이상) 또는 (폭이 주요 균열 폭 이상)인 것만 보냄
    lens = [float(r.get(k, d)) for k, d in (("min_length_m", 0.5), ("review_min_length_m", 1.0), ("joint_min_len_m", 1.0))]
    cut = round(min([v for v in lens if v > 0] or [0.5]), 3)
    wcut = float(r.get("min_width_mm", 0.2))
    cache = CACHE / RUNS_KEY / f"{elem}_faces.json"
    key = [FACES_VER, p3.stat().st_mtime, cut, wcut]
    old = jload(cache)
    if old and old.get("key") == key:
        return old
    import numpy as np
    import make_elevation as ME
    c3 = jload(p3)
    o = c3.get("orient") or {}
    R = np.array(o["R"], float) if o.get("R") else np.eye(3)  # 예전 결과(회전 저장 전)는 모델 좌표 그대로
    gs = float((o.get("georef") or {}).get("scale", 1.0))      # 측량 태그 보정 축척 (망도와 같음)
    cracks = [{**c, "pts": (np.asarray(c["pts"], float) * gs).tolist()} for c in c3["cracks"]] if gs != 1.0 else c3["cracks"]
    frs = ME.frames(cracks, R, o.get("wall_axis_deg"))
    c2d, lines = {f: [] for f in frs}, {}
    for c in cracks:
        f = c["face"]
        if f not in frs:
            continue
        uv = ME.to2d(np.asarray(c["pts"], float) @ R.T, frs[f])
        c2d[f].append(uv)
        if c["length_m"] >= cut or _wid(c) >= wcut:
            lines[c["id"]] = [f, np.round(simplify_line(uv), 2).tolist()]
    c2d = {f: v for f, v in c2d.items() if v}
    frs = {f: v for f, v in frs.items() if f in c2d}
    box, _ = ME.boxes(frs, c2d)   # 균열 점의 2~98 % + 여유 (망도와 같은 면 범위)
    walls, _ = ME.layout(frs, box)  # 벽은 교각을 돌며 이웃한 순서 (망도와 같음)
    res = {"key": key, "cut": cut, "scale": gs, "order": walls + [f for f in ("B", "T") if f in frs],
           "faces": {f: {"kind": frs[f]["kind"], "az": frs[f].get("az"),
                         "box": [round(float(v), 2) for v in (*box[f][0], *box[f][1])]} for f in frs},
           "lines": lines}
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(".tmp")
    json.dump(res, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, cache)
    return res


def thumb_path(elem, cid, size=360):
    """균열 사진 썸네일 (사진 벽): 위 검은 띠(번호·길이 글자, bridgecrack 이 34 px 로 그림)를 빼고 가운데 정사각형.
    원본(결과\\photos)은 그대로 두고 app/cache 에 만듦. 원본이 더 새로우면 다시 만듦."""
    src = RUNS / elem / "결과" / "photos" / f"{cid}.jpg"
    if not src.is_file():
        return None
    dst = CACHE / RUNS_KEY / "thumbs" / elem / f"{cid}_{size}.jpg"
    if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
        return dst
    from PIL import Image
    im = Image.open(src).convert("RGB")
    if im.height > 120:
        im = im.crop((0, 34, im.width, im.height))
    s = min(im.size)
    x0, y0 = (im.width - s) // 2, (im.height - s) // 2
    im = im.crop((x0, y0, x0 + s, y0 + s)).resize((size, size), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.stem + f"_{threading.get_ident()}.tmp")
    im.save(tmp, "JPEG", quality=82)
    os.replace(tmp, dst)
    return dst


def count_elems(root):
    return sum(1 for d in root.iterdir() if d.is_dir() and not d.name.startswith("_")
               and ((d / "photos.json").exists() or (d / "2d").exists())) if root.exists() else 0


def elements():
    if not RUNS.exists():
        return []
    res = []
    for d in RUNS.iterdir():
        # '_' 로 시작하는 폴더는 백업·시험 (예: runs_full\_P2하행_전체_1차_0841) - 부재 목록에서 뺌
        if d.is_dir() and not d.name.startswith("_") and ((d / "photos.json").exists() or (d / "2d").exists()):
            try:
                res.append(element_info(d))
            except Exception as e:  # 한 부재가 깨져도 화면은 뜨게
                res.append({"elem": d.name, "error": str(e), "stages": {}, "files": {}, "needs": []})
    return sorted(res, key=lambda e: -e.get("mtime", 0))


def learning():
    data = RETRAIN / "data"
    sets = []
    if data.exists():
        for d in sorted(p for p in data.iterdir() if (p / "tiles.json").exists()):
            lab = jload(d / "labels.json", {}) or {}
            tiles = jload(d / "tiles.json", []) or []
            sets.append({"name": d.name, "total": len(tiles), "done": len(lab),
                         "yes": sum(v == "yes" for v in lab.values()), "no": sum(v == "no" for v in lab.values()),
                         "made": (jload(d / "set.json", {}) or {}).get("made")})
    hist = jload(RETRAIN / "history.json", []) or []
    last = hist[-1] if hist else None
    return {"sets": sets, "current": jload(RETRAIN / "runs" / "current.json"), "last": last, "n_rounds": len(hist)}


_GPU = {"t": 0.0, "v": None}


def gpu_load():
    """(메모리 MB, 사용률 %) - 5초마다 nvidia-smi. 못 읽으면 None."""
    if time.time() - _GPU["t"] > 5:
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=5, creationflags=NOWIN).stdout
            _GPU["v"] = tuple(int(x) for x in out.strip().splitlines()[0].split(","))
        except Exception:
            _GPU["v"] = None
        _GPU["t"] = time.time()
    return _GPU["v"]


def port_open(port):
    import socket
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def bridgecrack_label(c):
    """화면 밖 bridgecrack 실행의 이름과 GPU 사용 여부 (명령 줄 c 에서).
    사진 폴더 이름 = bridgecrack.py 바로 뒤 인자의 마지막 조각 (\\ 와 / 둘 다. 12/1 - python -c 로 감싼 실행에서 명령 전체가 이름으로 나오던 것).
    3D 모델만(--until odm)이나 3D 뷰어·QGIS·보고서만 다시 만드는 실행(--redo viewer|qgis|report)은 GPU 를 안 씀
    (12/1 - 폭 기준 보고서 다시 만들기가 GPU 작업으로 보여 이 화면의 대기열을 멈추던 것)."""
    m = re.search(r"bridgecrack\.py\"?\s+\"?(.+?)\"?\s+--bridge", c)
    name = re.split(r"[\\/]", m.group(1).rstrip("\\/"))[-1] if m else ""
    odm_only = "--until odm" in c
    cpu_only = odm_only or bool(re.search(r"--redo\s+(viewer|qgis|report)\b", c))
    return f"분석: {name}" + (" (3D 모델만, CPU)" if odm_only else " (보고서 단계, CPU)" if cpu_only else ""), not cpu_only


def outside_work():
    """이 화면 밖에서 돌고 있는 분석·학습 (다른 Claude 창, 직접 실행한 명령).
    GPU 를 쓰는 것이 있으면 이 화면의 대기열을 멈춘다 (GPU 6GB 하나라서 둘이 같이 돌면 느려지거나 메모리 부족)."""
    import psutil
    mine = set()
    pids = {p.pid for p in JOBS_.procs.values()} | {j["pid"] for j in JOBS_.items if j["status"] == "running" and j.get("pid")}
    for pid in pids:  # 이 화면이 시작한 작업과 그 자식 (화면을 다시 켜도 기록의 pid 로 알아봄)
        try:
            pp = psutil.Process(pid)
            mine.add(pp.pid)
            mine.update(c.pid for c in pp.children(recursive=True))
        except psutil.Error:
            pass
    found = {}
    for p in psutil.process_iter(["pid", "cmdline"]):
        if p.info["pid"] in mine:
            continue
        c = " ".join(p.info["cmdline"] or [])
        if "bridgecrack.py" in c:
            what, gpu = bridgecrack_label(c)
        elif "loop.py" in c and (" prepare" in c or " train" in c):
            what, gpu = "학습 루프: " + ("검수 묶음 만들기" if " prepare" in c else "학습·평가"), True
        elif "crack_pipeline.py" in c and "bridgecrack" not in c:
            what, gpu = "균열 탐지", True
        else:
            continue
        found[what] = gpu  # 가상환경 python 은 같은 명령의 자식 프로세스를 하나 더 띄우므로 이름으로 합침
    res = [{"what": w, "gpu": g} for w, g in found.items()]
    # 명령 이름으로 안 잡히는 GPU 작업 (예: 검수를 다 하면 같은 프로세스가 바로 학습을 시작하는 'label --train-when-done')
    mine_running = any(j["status"] == "running" and j["kind"] != "label" for j in JOBS_.items)
    load = gpu_load()
    if not mine_running and not any(r["gpu"] for r in res) and load and (load[0] > 2600 or load[1] > 40):
        res.append({"what": f"GPU 사용 중 (메모리 {load[0] / 1024:.1f} GB, {load[1]}%)", "gpu": True})
    return res


# ---------------------------------------------------------------- 작업 (한 번에 하나씩)
STAGE_RE = re.compile(r"\[(\d+)/(\d+) (\w+)\] (시작|완료|이미 완료)")


def job_progress(log):
    """bridgecrack 로그 -> 부재별 단계 상태."""
    elems, cur = [], None
    for line in log.splitlines():
        m = re.search(r"=== (\S+): ", line)
        if m and "끝:" not in line:
            cur = {"elem": m.group(1), "stages": {}, "done": False}
            elems.append(cur)
            continue
        m = STAGE_RE.search(line)
        if m and cur is not None:
            st, what = m.group(3), m.group(4)
            cur["stages"][st] = "running" if what == "시작" else ("skip" if what == "이미 완료" else "done")
            cur["now"] = st if what == "시작" else cur.get("now")
        if cur is not None and " 끝:" in line:
            cur["done"] = True
        if cur is not None and ("실패" in line or "!!!" in line):
            cur["error"] = line.split(" ", 1)[-1]
    return elems


class Jobs:
    def __init__(self):
        JOBS.mkdir(exist_ok=True)
        self.procs = {}
        self.items = []
        for p in sorted(JOBS.glob("*.json")):
            j = jload(p)
            if not j:
                continue
            if j["status"] == "running" and not (j.get("pid") and alive(j["pid"])):
                j["status"] = "ended"  # 서버가 꺼져 있던 동안 끝남 (성공 여부는 로그로)
                self.save(j)
            self.items.append(j)
        threading.Thread(target=self.worker, daemon=True).start()

    def save(self, j):
        json.dump(j, open(JOBS / f"{j['id']}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    def add(self, kind, title, cmd, immediate=False):
        with LOCK:
            base = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
            jid, k = base, 1
            while any(x["id"] == jid for x in self.items):  # 같은 시각에 둘을 넣으면 번호가 겹쳐 로그·기록을 서로 덮어씀
                jid, k = f"{base}_{k}", k + 1
            j = {"id": jid, "kind": kind, "title": title,
                 "cmd": [str(c) for c in cmd], "status": "queued", "created": time.time()}
            self.items.append(j)
            self.save(j)
        if immediate:
            self.start(j)
        return j

    def start(self, j):
        logf = open(JOBS / f"{j['id']}.log", "w", encoding="utf-8", errors="replace")
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        p = subprocess.Popen(j["cmd"], cwd=ROOT, stdout=logf, stderr=subprocess.STDOUT, env=env, creationflags=NOWIN)
        self.procs[j["id"]] = p
        j.update(status="running", pid=p.pid, started=time.time())
        self.save(j)

    def worker(self):
        while True:
            with LOCK:
                for j in self.items:
                    p = self.procs.get(j["id"])
                    if j["status"] == "running" and p is not None and p.poll() is not None:
                        j.update(status="ok" if p.returncode == 0 else "failed", code=p.returncode, ended=time.time())
                        self.save(j)
                    elif j["status"] == "running" and p is None and not alive(j.get("pid", 0)):
                        j.update(status="ended", ended=time.time())
                        self.save(j)
                busy = any(j["status"] == "running" and j["kind"] != "label" for j in self.items)
                nxt = next((j for j in self.items if j["status"] == "queued"), None)
            if nxt and not busy and not any(o["gpu"] for o in outside_work()):
                self.start(nxt)
            time.sleep(1.5)

    def stop(self, jid):
        for j in self.items:
            if j["id"] == jid:
                if j["status"] == "queued":
                    j["status"] = "cancelled"
                elif j["status"] == "running" and j.get("pid"):
                    subprocess.run(["taskkill", "/PID", str(j["pid"]), "/T", "/F"], capture_output=True)
                    j["status"] = "stopped"
                j["ended"] = time.time()
                self.save(j)
                return True
        return False

    def view(self, limit=30):
        out = []
        for j in sorted(self.items, key=lambda j: -j["created"])[:limit]:
            log = ""
            lp = JOBS / f"{j['id']}.log"
            if lp.exists():
                log = lp.read_text(encoding="utf-8", errors="replace")
            v = {k: j.get(k) for k in ("id", "kind", "title", "status", "created", "started", "ended", "code")}
            v["tail"] = "\n".join(log.splitlines()[-40:])
            if j["kind"] == "analyse":
                v["progress"] = job_progress(log)
            out.append(v)
        return out


# ---------------------------------------------------------------- 도우미
def peek(folder):
    p = Path(folder)
    if not p.is_dir():
        return {"ok": False, "msg": "폴더가 없습니다"}
    jpg = [f for f in p.iterdir() if f.suffix.lower() in (".jpg", ".jpeg")]
    subs = [d for d in p.iterdir() if d.is_dir() and any(f.suffix.lower() in (".jpg", ".jpeg") for f in d.iterdir())]
    if not jpg and len(subs) == 1:  # 구글 드라이브 압축 풀면 한 단계 안에 들어 있음
        return peek(subs[0])
    sys.path.insert(0, str(ROOT))
    from crack_pipeline import element_code  # 이름 규칙은 프로그램과 똑같이
    elems = [{"name": d.name, "photos": sum(1 for f in d.iterdir() if f.suffix.lower() in (".jpg", ".jpeg")),
              "elem": element_code(d.name, "HC")} for d in ([p] if jpg else subs)]
    return {"ok": bool(elems and any(e["photos"] for e in elems)), "path": str(p), "elements": elems,
            "minutes": round(sum(e["photos"] for e in elems) * 0.55 + 10)}


def pick_folder():
    code = ("import tkinter as tk; from tkinter import filedialog; r = tk.Tk(); r.withdraw(); "
            "r.attributes('-topmost', True); "
            "print(filedialog.askdirectory(title='드론 사진 폴더를 고르세요', initialdir=r'%s') or '')"
            % (Path.home() / "Desktop"))
    r = subprocess.run([PY, "-c", code], capture_output=True, text=True, encoding="utf-8")
    return r.stdout.strip().replace("/", "\\")


# ---------------------------------------------------------------- HTTP
class H(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, p, max_age=None):
        p = Path(p)
        if not p.is_file():
            self.send_error(404)
            return
        ctype = self.guess_type(str(p))
        if p.suffix.lower() == ".svg":
            ctype = "image/svg+xml"
        data = p.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if max_age:
            self.send_header("Cache-Control", f"max-age={max_age}")
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        u = urlparse(self.path)
        path = unquote(u.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if path == "/":  # 기본 = 흰 애플형 + 3D 는 검은 관제실형 (12/1 밤 '합쳐봐'. 그 전 12/1 낮에는 관제실형이 기본)
            return self.send_file(MERGED_PAGE)
        if path in ("/console", "/console/"):  # 3D 분석 (검은 관제실형, 흰 화면에서 '3D 분석'을 누르면 옴)
            return self.send_file(V4_PAGE)
        if path in ("/classic", "/classic/", "/index.html"):  # 12/1 까지의 기본 화면 (새 분석·검수 시작은 아직 여기서)
            return self.send_file(APP / "index.html")
        if path in ("/old", "/old/"):  # 이전 관리 화면 (11/27 디자인 합치기 전)
            return self.send_file(OLD_PAGE)
        if path in ("/new", "/new/"):  # 합친 디자인 (11/27, 기본에서 내림)
            return self.send_file(NEW_PAGE)
        if path in ("/v2", "/v2/"):  # 시안 2 점검 보고서 판 (11/27 저녁, 기본에서 내림)
            return self.send_file(V2_PAGE)
        if path in ("/v3", "/v3/"):  # 애플형 (11/27 밤, 써 보고 고르기 전)
            return self.send_file(V3_PAGE)
        if path in ("/v4", "/v4/"):  # 관제실형 (11/29, 써 보고 고르기 전)
            return self.send_file(V4_PAGE)
        if path == "/api/state":
            return self.send_json({"elements": elements(), "jobs": JOBS_.view(), "learning": learning(),
                                   "outside": outside_work(), "now": time.time(), "runs": RUNS_KEY,
                                   "runs_roots": [{"key": k, "label": RUNS_LABEL[k], "n": count_elems(p)}
                                                  for k, p in RUNS_ROOTS.items() if p.exists()]})
        if path == "/api/peek":
            return self.send_json(peek(q.get("path", "")))
        m = re.match(r"^/api/cracks/([^/]+)$", path)  # 주요 균열 탭이 기준을 바꿔 가며 바로 세어 보도록 (가벼운 목록)
        if m:
            sys.path.insert(0, str(ROOT))
            import critical
            d3 = jload(RUNS / m.group(1) / "2d" / "3d" / f"{m.group(1)}_cracks_3d.json", {}) or {}
            cs = d3.get("cracks", [])
            # 주요 균열 검수 판정 ('아님'은 빠짐). 결과 폴더를 꼭 넘긴다 - 안 넘기면 critical 이 늘 runs\<부재> 기준으로 이어받아
            # 전체 사진 결과(runs_full)에 예전 결과의 판정이 엉뚱한 번호로 붙었다 (11/18, 화면 주요 균열 P2 하행 381 ↔ 보고서 297)
            hv = critical.human(m.group(1), cs, RUNS / m.group(1))
            # 곧은 가로·세로 이음선 (11/26): 화면도 보고서와 같게 세도록 표시만 붙임 (사람이 '균열'로 본 것은 화면에서도 남김)
            jl = critical.joint_lines.find(cs, (d3.get("orient") or {}).get("wall_axis_deg") or 0.0, critical.rules(),
                                           critical.joint_lines.saved_rough(RUNS / m.group(1)))
            return self.send_json([{**{k: c.get(k) for k in ("id", "face", "status", "length_m", "width_max_mm", "width_est_max_mm", "photos")},
                                    "human": hv.get(c["id"]), "joint": critical.joint_lines.KIND_KO.get(jl.get(c["id"]))} for c in cs])
        if path == "/api/criteria":
            sys.path.insert(0, str(ROOT))
            import critical
            return self.send_json(critical.rules())
        if path == "/api/history":
            md = RETRAIN / "정확도_기록.md"
            return self.send_json({"md": md.read_text(encoding="utf-8") if md.exists() else ""})
        m = re.match(r"^/assets/([A-Za-z0-9_.\-]+)$", path)  # 로고 등 화면 파일 (app/assets)
        if m:
            return self.send_file(APP / "assets" / m.group(1), max_age=3600)
        m = re.match(r"^/api/faces/([A-Za-z0-9\-]+)$", path)  # 펼친 면 (부재 화면, 11/27)
        if m:
            try:
                d = faces_data(m.group(1))
            except Exception as e:  # 한 부재가 깨져도 화면은 뜨게
                return self.send_json({"error": f"펼친 면을 만들지 못했습니다: {e}"}, 500)
            return self.send_json(d) if d else self.send_json({"error": "3D 결과가 없는 부재입니다"}, 404)
        m = re.match(r"^/thumb/([A-Za-z0-9\-]+)/([A-Za-z0-9\-]+)\.jpg$", path)  # 균열 사진 썸네일 (사진 벽, 11/27)
        if m:
            try:
                t = thumb_path(m.group(1), m.group(2))
            except Exception:
                t = None
            return self.send_file(t, max_age=600) if t else self.send_error(404)
        m = re.match(r"^/r/([^/]+)/(.*)$", path)  # 결과 파일 (위치도, 사진, 3D 뷰어)
        if m:
            base = RUNS / m.group(1) / "결과"
            f = base / (m.group(2) or "index.html")
            if f.is_dir():
                f = f / "index.html"
            if inside(f, base):
                return self.send_file(f)
        self.send_error(404)

    def do_POST(self):
        global RUNS, RUNS_KEY
        path = urlparse(self.path).path
        b = self.body()
        if path == "/api/pick-folder":
            return self.send_json({"path": pick_folder()})
        if path == "/api/poster":  # 3D 분석 화면이 찍은 그림을 흰 첫 화면용으로 저장 (결과\<부재>_3D분석.jpg, 12/1)
            elem, img = str(b.get("elem") or ""), str(b.get("img") or "")
            out = RUNS / elem / "결과"
            if not re.fullmatch(r"[A-Za-z0-9\-]{1,40}", elem) or not out.is_dir():
                return self.send_json({"error": "부재를 찾을 수 없습니다"}, 400)
            m = re.fullmatch(r"data:image/jpeg;base64,([A-Za-z0-9+/=]+)", img)
            data = base64.b64decode(m.group(1)) if m and len(img) < 12_000_000 else b""
            if data[:3] != b"\xff\xd8\xff":
                return self.send_json({"error": "JPEG 그림이 아닙니다"}, 400)
            dst = out / f"{elem}_3D분석.jpg"
            tmp = dst.with_suffix(".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, dst)
            return self.send_json({"path": str(dst), "kb": round(len(data) / 1024)})
        if path == "/api/runs":  # 보여 줄 결과 폴더 바꾸기 (11/18)
            key = b.get("runs")
            if key not in RUNS_ROOTS or not RUNS_ROOTS[key].exists():
                return self.send_json({"error": "그 결과 폴더가 없습니다"}, 400)
            RUNS_KEY, RUNS = key, RUNS_ROOTS[key]
            st = jload(SETTINGS, {}) or {}
            st["runs"] = key
            json.dump(st, open(SETTINGS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            return self.send_json({"runs": RUNS_KEY})
        if path == "/api/run":
            folder = b.get("folder", "")
            if not Path(folder).is_dir():
                return self.send_json({"error": "사진 폴더를 찾을 수 없습니다"}, 400)
            bridge = re.sub(r"[^A-Za-z0-9]", "", b.get("bridge") or "HC").upper() or "HC"
            # 새 분석도 지금 보고 있는 결과 폴더에 (11/18 - 예전에는 늘 runs)
            cmd = [PY, "-X", "utf8", ROOT / "bridgecrack.py", folder, "--bridge", bridge, "--no-ask", "--work", RUNS]
            if b.get("element"):
                cmd += ["--element", re.sub(r"[^A-Za-z0-9\-]", "", b["element"]).upper()]
            if b.get("yaw180"):
                cmd += ["--yaw-offset", "180"]
            if b.get("redo") in STAGES:
                cmd += ["--redo", b["redo"]]
            return self.send_json(JOBS_.add("analyse", f"분석: {Path(folder).name}", cmd))
        if path == "/api/learn":
            c = b.get("cmd")
            loop = [PY, "-X", "utf8", RETRAIN / "loop.py"]
            if c == "prepare":
                src = Path(b.get("source", ""))
                src = src if src.is_absolute() else ROOT / src  # "runs\<부재>" 처럼 상대 경로로 올 수 있음
                if not b.get("source") or not src.exists():
                    return self.send_json({"error": "결과 폴더나 사진 폴더를 찾을 수 없습니다"}, 400)
                cmd = loop + ["prepare", src, "--bridge", b.get("bridge") or "HC", "--n", str(int(b.get("n") or 300))]
                return self.send_json(JOBS_.add("prepare", f"검수 묶음 만들기: {Path(src).name}", cmd))
            if c == "label":
                if port_open(8766):  # 검수 화면이 이미 떠 있으면 (다른 창이 띄운 것 포함) 새로 띄우지 않고 그 화면을 연다
                    webbrowser.open("http://localhost:8766/label.html")
                    return self.send_json({"opened": True})
                cmd = loop + ["label"] + ([b["set"]] if b.get("set") else [])
                return self.send_json(JOBS_.add("label", f"검수 화면: {b.get('set') or '최근 묶음'}", cmd, immediate=True))
            if c == "train":
                return self.send_json(JOBS_.add("train", "학습·평가 (더 나으면 기본 모델 교체)", loop + ["train"]))
            return self.send_json({"error": "알 수 없는 명령"}, 400)
        if path == "/api/criteria":  # 주요 균열 기준 저장 (보고서·망도·검수 묶음이 모두 이 기준을 씀)
            sys.path.insert(0, str(ROOT))
            import critical
            r = critical.rules()
            for k in critical.DEFAULT:
                if k in b and k != "status":
                    r[k] = float(b[k]) if "photos" not in k else int(b[k])
            r["status"] = "균열" if b.get("status", r["status"]) == "균열" else "무관"
            critical.save_rules(r)
            return self.send_json(r)
        if path == "/api/critical":  # 주요 균열 목록(Excel)과 주요 균열만 그린 망도 다시 만들기
            elem = re.sub(r"[^A-Za-z0-9\-]", "", b.get("elem", ""))
            if not (RUNS / elem / "2d" / "3d" / f"{elem}_cracks_3d.json").exists():
                return self.send_json({"error": "3D 결과가 없는 부재입니다"}, 400)
            return self.send_json(JOBS_.add("critical", f"주요 균열 다시 집계: {elem}",
                                            [PY, "-X", "utf8", ROOT / "critical.py", RUNS / elem, "--drawing"]))
        if path == "/api/critical-review":  # 주요 균열 전수 검수 묶음
            elems = [re.sub(r"[^A-Za-z0-9\-]", "", e) for e in b.get("elems", [])]
            elems = [e for e in elems if (RUNS / e / "결과" / "report.json").exists()]
            if not elems:
                return self.send_json({"error": "보고서까지 끝난 부재를 고르세요"}, 400)
            return self.send_json(JOBS_.add("critical", f"주요 균열 검수 묶음: {', '.join(elems)}",
                                            [PY, "-X", "utf8", ROOT / "critical_review.py"] + [RUNS / e for e in elems]))
        if path == "/api/stop":
            return self.send_json({"ok": JOBS_.stop(b.get("id"))})
        if path == "/api/open":  # 결과 파일·폴더를 윈도우 기본 프로그램으로 (이 프로그램 폴더 안만)
            p = Path(b.get("path", ""))
            if not p.is_absolute():
                p = RUNS / b.get("elem", "") / "결과" / p
            if p.exists() and (inside(p, ROOT) or b.get("photo_folder")):
                os.startfile(str(p))
                return self.send_json({"ok": True})
            return self.send_json({"error": "열 수 없는 경로"}, 400)
        self.send_error(404)


class Server(ThreadingHTTPServer):
    # 사진 수십 장을 한꺼번에 부르면 기본 대기열(5)이 넘쳐 Windows 가 연결을 거부했다 - 화면에서 사진 일부가 빈칸 (11/27, 사진 벽)
    request_queue_size = 128


def main():
    global JOBS_
    try:
        srv = Server(("127.0.0.1", PORT), H)
    except OSError:  # 이미 켜져 있으면 브라우저만 엶
        webbrowser.open(f"http://localhost:{PORT}")
        return
    JOBS_ = Jobs()
    print(f"균열 분석 관리 화면: http://localhost:{PORT}  (이 창을 닫으면 화면만 꺼지고, 돌던 작업은 계속됩니다)", flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(f"http://localhost:{PORT}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
