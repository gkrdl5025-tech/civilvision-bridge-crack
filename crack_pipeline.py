"""
교량 균열 자동 탐지·측정·넘버링 파이프라인 (1단계: 사진 기반)

드론 사진 폴더 -> YOLO-seg 타일 추론 -> 균열 마스크 -> 스켈레톤 길이 / 거리변환 폭
-> 자동 번호 부여 -> 결과 이미지 + Excel + JSON(3D 투영용 중심선)

사용 예:
  python crack_pipeline.py "<사진폴더>" --model exp-6.pt --distance 5.0
"""
import argparse
import json
import math
import os
import re
import time
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from scipy import ndimage as ndi
from skimage.morphology import skeletonize
from ultralytics import YOLO

import crack_width as cw

HERE = Path(__file__).resolve().parent
# Zenmuse P1: 35.9 x 24.0 mm 센서, 8192 x 5460 px
SENSORS = {"ZenmuseP1": 35.9}


def load_current():
    """지금 기본으로 쓰는 탐지 모델·conf·검증기. 재학습 루프(retrain/loop.py train)가 더 나은 조합을 찾으면 갱신."""
    p = HERE / "retrain" / "runs" / "current.json"
    if not p.exists():
        return {"model": str(HERE / "retrain" / "runs" / "exp-6-ft.pt"), "conf": 0.1, "verifier": None}
    cur = json.load(open(p, encoding="utf-8"))
    for k in ("model", "verifier"):
        if cur.get(k):
            cur[k] = str((p.parent / cur[k]).resolve())
    return cur
from crack_width import WIDTH_BINS, width_class  # noqa: E402,F401 (예전 import 경로 유지)


# ---------------------------------------------------------------- 입출력 유틸
def imread(path):
    # cv2.imread 는 한글 경로를 못 읽음
    return cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)


def imwrite(path, img, quality=90):
    ok, buf = cv2.imencode(Path(path).suffix, img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    buf.tofile(str(path))


def read_meta(path):
    """EXIF/DJI XMP 에서 측정에 필요한 값만 추출."""
    head = open(path, "rb").read(80000).decode("latin1")

    def xmp(key):
        m = re.search(rf'drone-dji:{key}="([^"]*)"', head)
        return m.group(1) if m else None

    from PIL import Image
    with Image.open(path) as im:
        ex = im.getexif()
        model = ex.get(0x0110, "")
        focal = ex.get_ifd(0x8769).get(0x920A)
        w, h = im.size
    return {
        "model": str(model).strip("\x00 "),
        "focal_mm": float(focal) if focal else None,
        "width_px": w,
        "height_px": h,
        "cam_reverse": xmp("CamReverse") == "1",
        "lat": xmp("GpsLatitude"),
        "lon": xmp("GpsLongitude"),
        "rel_alt": xmp("RelativeAltitude"),
    }


def element_code(folder_name, bridge="HC"):
    """'hucheon p2 southbound lane N,E,W' -> 'HC-P2-SB', '○○교 A1 상행' -> 'OO-A1-NB'.
    부재: P(교각) S(경간) A(교대) G(거더) + 번호. 한글 '교각3'·'경간2'·'교대1' 도 인식."""
    s = folder_name.lower()
    m = re.search(r"(?<![a-z])([psag])\s?(\d+)(?!\d)", s)
    if m:
        part = f"{m.group(1).upper()}{m.group(2)}"
    else:
        k = re.search(r"(교각|경간|교대|거더)\s?(\d+)", s)
        part = f"{dict(교각='P', 경간='S', 교대='A', 거더='G')[k.group(1)]}{k.group(2)}" if k else "X"
    north, south = ("north" in s or "상행" in s), ("south" in s or "하행" in s)
    # 'p2 north,southbound lane bridge' 처럼 양방향을 함께 찍은 '교량' 폴더는 교각 폴더(NB/SB)와 섞이지 않게 BR (11/15:
    # 예전 규칙이면 HC-P2-NB 가 되어 'p2 northbound lane' 과 같은 부재로 합쳐졌다)
    lane = ("BR" if re.search(r"\bbridge\b", s) and north and south else
            "NB" if north and not south else "SB" if south and not north else
            "NSB" if north and south else "")
    return "-".join(x for x in (bridge, part, lane) if x)


# ---------------------------------------------------------------- 추론
def tiled_mask(model, img, tile, overlap, imgsz, conf, device, batch=16):
    """큰 사진을 tile 단위로 나눠 추론하고 마스크를 원본 해상도로 합침."""
    H, W = img.shape[:2]
    step = tile - overlap
    xs = list(range(0, max(W - tile, 0) + 1, step))
    ys = list(range(0, max(H - tile, 0) + 1, step))
    if xs[-1] + tile < W:
        xs.append(W - tile)
    if ys[-1] + tile < H:
        ys.append(H - tile)
    boxes = [(x, y) for y in ys for x in xs]

    full = np.zeros((H, W), np.uint8)
    confs = np.zeros((H, W), np.float32)
    for i in range(0, len(boxes), batch):
        chunk = boxes[i:i + batch]
        tiles = [img[y:y + tile, x:x + tile] for x, y in chunk]
        results = model.predict(tiles, imgsz=imgsz, conf=conf, device=device,
                                retina_masks=True, verbose=False)
        for (x, y), r in zip(chunk, results):
            # 마스크가 없거나 0개면 건너뜀 (12/1: 0개짜리 결과가 와서 amax 가 빈 축에서 멈췄음 - S1 하행 910번째 사진). 더할 것이 없으니 결과는 같다
            if r.masks is None or r.masks.data.shape[0] == 0:
                continue
            # 조각 마스크 합치기(합집합 + 픽셀별 최대 conf)는 GPU 에서 끝내고 결과 한 장만 CPU 로 옮김.
            # 조각마다 CPU 로 옮겨 하나씩 합치던 것과 결과가 똑같고 사진당 ~1.5 s 빠름 (11/10 시험)
            sel = r.masks.data > 0.5  # (n, tile, tile)
            full[y:y + tile, x:x + tile][sel.any(0).cpu().numpy()] = 1
            region = confs[y:y + tile, x:x + tile]
            np.maximum(region, (sel.float() * r.boxes.conf.float()[:, None, None]).amax(0).cpu().numpy(), out=region)
    return full, confs


def multi_mask(model, img, tile, overlap, scales, conf, device):
    """추론 크기 여러 개의 마스크를 합침. 640 = 원본 해상도 그대로, 1280 = 타일을 2배로 키워서 추론
    (1~2 px 폭의 가는 균열이 더 또렷해져 잡힘). 11/7 시험 타일: 640 만 재현율 0.70 -> 640+1280 0.82."""
    mask = confs = None
    for s in scales:
        m, c = tiled_mask(model, img, tile, overlap, s, conf, device)
        mask, confs = (m, c) if mask is None else (np.maximum(mask, m), np.maximum(confs, c))
    return mask, confs


# ---------------------------------------------------------------- 측정
def skeleton_length_px(skel):
    """스켈레톤 픽셀 연결 관계로 길이 계산(직교 1, 대각 √2)."""
    s = skel.astype(np.uint8)
    orth = np.sum(s[:, :-1] & s[:, 1:]) + np.sum(s[:-1, :] & s[1:, :])
    diag = np.sum(s[:-1, :-1] & s[1:, 1:]) + np.sum(s[:-1, 1:] & s[1:, :-1])
    return float(orth + diag * math.sqrt(2))


def orientation(ys, xs):
    """중심선 주축 각도(0=수평, 90=수직) -> 유형."""
    if len(xs) < 3:
        return 0.0, "점형"
    c = np.cov(np.vstack([xs, ys]))
    ev, evec = np.linalg.eigh(c)
    vx, vy = evec[:, -1]
    ang = abs(math.degrees(math.atan2(vy, vx))) % 180
    ang = 180 - ang if ang > 90 else ang
    linear = ev[-1] / (ev.sum() + 1e-9)
    if linear < 0.75:
        return ang, "망상/불규칙"
    if ang >= 60:
        return ang, "수직"
    if ang <= 30:
        return ang, "수평"
    return ang, "사선"


def sub_dilate(sub, r=3):
    return cv2.dilate(sub.astype(np.uint8), np.ones((2 * r + 1, 2 * r + 1), np.uint8))


def blackhat(gray, max_width_px):
    """블랙햇: 양쪽보다 어두운 가는 선에만 반응. 모서리 같은 단차는 거의 0."""
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max_width_px, max_width_px))
    return cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, k)


def surface_features(hsv, bh, sx, sy, pad=40):
    """균열 주변 띠(6~30px)의 표면 특성: 채도, 밝기, 잡무늬(작은 어두운 점) 밀도(%).
    수풀=채도 높음, 하늘=밝기 높음, 철망·잎=잡무늬 많음 / 콘크리트=셋 다 낮음."""
    H, W = hsv.shape[:2]
    X0, Y0 = max(sx.min() - pad, 0), max(sy.min() - pad, 0)
    X1, Y1 = min(sx.max() + pad + 1, W), min(sy.max() + pad + 1, H)
    m = np.zeros((Y1 - Y0, X1 - X0), np.uint8)
    m[sy - Y0, sx - X0] = 1
    band = (cv2.dilate(m, np.ones((61, 61), np.uint8)) > 0) & ~(cv2.dilate(m, np.ones((13, 13), np.uint8)) > 0)
    if not band.any():
        return 0.0, 0.0, 0.0
    sub = hsv[Y0:Y1, X0:X1]
    return (float(sub[..., 1][band].mean()), float(sub[..., 2][band].mean()),
            float((bh[Y0:Y1, X0:X1][band] > 20).mean() * 100))


def step_asymmetry(gray_blur, sk, every=3, r_nb=20, near=(4, 10)):
    """중심선 양옆(4~9px) 밝기 차이의 중간값.
    균열 = 양쪽보다 어두운 골짜기(양쪽 밝기 비슷), 모서리·이음·통로 가장자리 = 한쪽만 어두운 단차.
    검수 타일 298장에서 균열 중앙값 3.0 / 아님 6.2 (AUC 0.74)."""
    from scipy.spatial import cKDTree
    P = np.asarray(sk, float)
    if len(P) < 15:
        return 0.0
    tree = cKDTree(P)
    H, W = gray_blur.shape
    ks = np.arange(*near)[:, None]
    diffs = []
    for i in range(0, len(P), every):
        idx = tree.query_ball_point(P[i], r_nb)
        if len(idx) < 8:
            continue
        Q = P[idx] - P[idx].mean(0)
        n = np.linalg.svd(Q, full_matrices=False)[2][1]  # 국소 법선
        pts = np.vstack([P[i] - ks * n, P[i] + ks * n]).round().astype(int)
        if (pts < 0).any() or (pts[:, 0] >= W).any() or (pts[:, 1] >= H).any():
            continue
        v = gray_blur[pts[:, 1], pts[:, 0]].astype(float)
        diffs.append(abs(v[:len(ks)].mean() - v[len(ks):].mean()))
    return float(np.median(diffs)) if len(diffs) >= 5 else 0.0


def is_concrete(feat, max_sat, max_val, max_clutter):
    s, v, clutter = feat
    if s > max_sat:
        return "수풀/유색"
    if v > max_val:
        return "하늘/과노출"
    if clutter > max_clutter:
        return "잡무늬(철망 등)"
    return None


def filter_cracks(img, mask, cracks, gsd, args, verifier=None):
    """표면 필터 -> 2단계 검증기 -> 판정(균열/검토필요). 실제 분석과 재학습 평가가 같은 함수를 쓴다.
    돌려주는 값: (남은 후보, 제외된 후보). 제외된 것은 c["excluded"] 에 사유."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    bh = blackhat(gray, args.bh_size)
    gblur = cv2.GaussianBlur(gray, (3, 3), 0) if args.max_step or args.review_step else None
    kept, excluded = [], []
    for c in cracks:
        sk = np.array(c["skeleton_px"])
        c["surface"] = [round(v, 1) for v in surface_features(hsv, bh, sk[:, 0], sk[:, 1])]
        why = is_concrete(c["surface"], args.max_sat, args.max_val, args.max_clutter)
        if not why and gblur is not None:
            c["step"] = round(step_asymmetry(gblur, sk), 1)
            if args.max_step and c["step"] > args.max_step:
                why = "단차(모서리·이음)"
        if why:
            c["excluded"] = why
            excluded.append(c)
        else:
            kept.append(c)
    if verifier is not None and (kept or excluded):
        # 표면 필터에 걸린 후보도 검증기가 '확정' 수준으로 확신하면 살린다 (1차 검수에서 표면 필터 제외의 13%가 진짜 균열).
        # --surface-review (11/27 실험 -> 같은 날 사용자 결정 '켜는 쪽으로'로 기본 켬, --no-surface-review 로 끔):
        # 검증기가 '균열 아님'으로 버리지 않는 것(t_lo 이상)까지 살려 '검토필요'로 -
        # 전문가 판정 398장 재현율 86.8 -> 89.1 %, 오탐률 56.1 -> 61.0 %, 점수 그대로 (docs/교수님피드백_1126/표면거름_개선실험.md)
        rescue = excluded if getattr(args, "rescue", True) else []
        t_save = verifier.t_lo if getattr(args, "surface_review", True) else verifier.t_hi
        ps = verifier.score(img, mask, kept + rescue, gsd)
        rest, still = [], []
        for c, p in zip(kept, ps[:len(kept)]):
            c["p_crack"] = round(float(p), 3)
            if p < verifier.t_lo:
                c["excluded"] = "검증기(균열 아님)"
                still.append(c)
            else:
                rest.append(c)
        for c, p in zip(rescue, ps[len(kept):]):
            c["p_crack"] = round(float(p), 3)
            if p >= t_save:
                c["rescued"] = c.pop("excluded")
                rest.append(c)
            else:
                still.append(c)
        kept = rest
        excluded = [c for c in excluded if c not in rescue] + still
    for c in kept:
        if verifier is not None:
            c["status"] = "균열" if c["p_crack"] >= verifier.t_hi and "rescued" not in c else "검토필요"
        else:
            c["status"] = "검토필요" if c["dark_ratio"] < args.review_dark or (
                args.review_step and c.get("step", 0) > args.review_step) else "균열"
    return kept, excluded


def load_confirmed(elem):
    """사람이 '균열'로 확인한 자리 (주요 균열 검수 묶음 retrain/data/*_critical_*/geom.json + labels.json): 사진 -> 중심선들.
    다시 분석할 때 표면 필터·검증기가 이 자리의 후보를 버리지 않게 한다 (사람 판정이 모델보다 먼저). 최종 판정은 critical.py.
    11/28: 다시 보기 타일(tiles.json 의 replaces)이 균열/아님으로 판정한 예전 타일은 뺀다 (retrain/loop.load_tiles 와 같은 규칙) - r14 담당의
    '균열' 225장 중 208장을 팀장이 다시 보기(r17~r19)에서 '아님'으로 바꿨는데 예전 '균열' 타일이 남아 다시 탐지 때 그 자리를 살릴 뻔했다.
    다시 보기 타일(whole = 균열 전체 보기)은 선 전체를 본 판정이라 보였던 부분을 따지지 않는다 (critical._Target.match 와 같게)."""
    data = HERE / "retrain" / "data"
    jl = lambda p, d=None: json.load(open(p, encoding="utf-8")) if p.exists() else d  # noqa: E731
    replaced = set()
    for d in (sorted(p for p in data.iterdir() if (p / "tiles.json").exists()) if data.exists() else []):
        labels = jl(d / "labels.json", {})
        for t in jl(d / "tiles.json", []):
            if t.get("replaces") and labels.get(t["id"]) in ("yes", "no"):
                replaced.update(t["replaces"])
    out = {}
    for d in sorted(data.glob("*_critical_*")):
        if not ((d / "labels.json").exists() and (d / "geom.json").exists()):
            continue
        labels = json.load(open(d / "labels.json", encoding="utf-8"))
        info = {t["id"]: t for t in jl(d / "tiles.json", [])}
        for tid, g in json.load(open(d / "geom.json", encoding="utf-8")).items():
            if f"{d.name}/{tid}" in replaced:
                continue
            if g.get("elem") == elem and labels.get(tid) == "yes" and g.get("skel"):
                s = np.asarray(g["skel"], float)
                vis = None
                t = info.get(tid, {})
                if t.get("origin") and not t.get("whole"):  # 선의 점마다 검수 타일(640 px)에 보였는지 (그물에서 나눈 조각은 이 부분 기준, critical.line_hits)
                    X0, Y0 = t["origin"]
                    v = (s[:, 0] >= X0) & (s[:, 0] < X0 + 640) & (s[:, 1] >= Y0) & (s[:, 1] < Y0 + 640)
                    vis = v if v.any() else None
                out.setdefault(g["photo"], []).append((s, vis))
    return out


def rescue_confirmed(kept, excluded, skels, tol=10):
    """제외된 후보 중 사람이 '균열'로 확인한 선을 이어받을 것을 '검토필요'로 살림 (최종 판정은 critical.py 의 이어받기).
    skels = load_confirmed 의 [(선, 점마다 검수 타일에 보였는지 또는 None)].
    11/8: 모델을 바꿔 다시 분석했더니 검증기가 사람이 확인한 균열 4곳을 '균열 아님'으로 버렸다.
    11/10: 그물에서 나눈 조각(split_from)은 사람이 검수 타일에서 본 부분과 겹칠 때만 - 한 덩어리로 확인한 그물의 타일 밖
    조각(본 적 없는 이음선 등)까지 살리지 않게.
    11/11: 맞추는 규칙을 3D 단계 이어받기와 같은 critical.line_hits 로 바꿈. 예전 규칙(선의 50 % 를 덮거나 후보의 80 % 가 선 위,
    나눈 조각은 둘 다 보였던 부분 기준)은 보였던 부분이 작은 조각 여럿으로 나뉘고 그 조각들이 타일 밖으로도 이어지면, 이어받기로는
    '균열'을 받을 조각을 살리지 못했다 (그 시점 후천교 결과에서는 해당 0). 남은 후보도 함께 넣어 '합쳐서 30 %' 를 센다
    (3D 단계에서 같은 선에 함께 맞춰 보는 후보 = 남은 후보)."""
    if not excluded or not skels:
        return
    import critical
    cands = [(id(c), sk, bool(c.get("split_from"))) for c in kept + excluded
             if len(sk := np.asarray(c["skeleton_px"][::2], float))]
    save = set()
    for s, vis in skels:
        lo, hi = s.min(0) - tol, s.max(0) + tol
        near = [x for x in cands if not ((x[1].max(0) < lo).any() or (x[1].min(0) > hi).any())]
        save.update(critical.line_hits(s, near, "yes", tol, vis)[0])
    for c in [c for c in excluded if id(c) in save]:
        c["rescued"] = f"사람 확인 자리 ({c.pop('excluded')})"
        c["status"] = "검토필요"
        excluded.remove(c)
        kept.append(c)


def add_widths(img, cracks, gsd):
    """밝기 기반 추정 폭 (crack_width.py): 픽셀보다 가는 폭까지. 창 크기별 값(wcurve)은 3D 단계가 사진마다 실제 픽셀 크기로
    mm 로 바꾸고, 여기 mm 값(width_est_*)은 이 단계의 가정 픽셀 크기(--distance) 기준 임시값. 폭 구간은 추정 최대폭으로."""
    if not cracks:
        return
    lin = cw.linear_gray(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    for c in cracks:
        c["wcurve"] = cw.width_curve(lin, c["skeleton_px"])
        c["width_est_mm"], c["width_est_max_mm"] = cw.est_mm(c["wcurve"], gsd, c["width_max_mm"] / gsd)
        c["width_class"] = width_class(c["width_est_max_mm"] if c["width_est_max_mm"] is not None else c["width_max_mm"])


def load_verifier(path, device):
    if not path or str(path).lower() == "none" or not Path(path).exists():
        return None
    import sys
    sys.path.insert(0, str(HERE / "retrain"))
    from verifier import Verifier
    return Verifier(path, device)


def _measure_one(sub, skel, x, y, gray_shape, bh, bh_peak, gsd_mm, bh_thr, conf, min_dark=None, pad=30):
    """균열 하나(연결요소, 또는 갈림점에서 나눈 조각) 측정. sub·skel = 사진의 (x, y) 에서 시작하는 상자 안 배열.
    min_dark 가 있으면 선명도가 그보다 낮을 때 None (모서리/단차/그림자/질감 오탐)."""
    h, w = sub.shape
    L = skeleton_length_px(skel)
    sy, sx = np.nonzero(skel)
    # 주변 띠(중심선에서 6~25px) 질감 대비
    X0, Y0 = max(x - pad, 0), max(y - pad, 0)
    X1, Y1 = min(x + w + pad, gray_shape[1]), min(y + h + pad, gray_shape[0])
    sk = np.zeros((Y1 - Y0, X1 - X0), np.uint8)
    sk[sy + y - Y0, sx + x - X0] = 1
    inner = cv2.dilate(sk, np.ones((13, 13), np.uint8))
    outer = cv2.dilate(sk, np.ones((51, 51), np.uint8))
    band = bh[Y0:Y1, X0:X1][(outer > 0) & (inner == 0)]
    line = bh_peak[Y0:Y1, X0:X1][sk > 0]
    bg = float(np.median(band)) if band.size else 0.0
    contrast = float(np.median(line)) / (bg + 1.0)
    if min_dark is not None and contrast < min_dark:
        return None
    # 균열 픽셀 = 주변 질감 상위 2%보다 어두운 픽셀 (중심선 근처만)
    thr = max(bh_thr, float(np.percentile(band, 98)) if band.size else bh_thr)
    crack_px = (bh[Y0:Y1, X0:X1] > thr) & (inner > 0)
    edt = ndi.distance_transform_edt(crack_px)
    dy, dx = np.nonzero(skeletonize(crack_px))
    if len(dy) == 0:
        return None
    # 폭 = 2 * (중심에서 경계까지 거리) - 1 (픽셀 중심 보정), 최소 1px
    widths = np.clip(2 * edt[dy, dx] - 1, 1, None)
    ang, kind = orientation(sy, sx)
    wmax = float(np.percentile(widths, 95)) * gsd_mm  # 단일 픽셀 튐 방지
    wavg = float(widths.mean()) * gsd_mm
    return {
        "bbox": [int(x), int(y), int(w), int(h)],
        "length_px": L,
        "length_m": L * gsd_mm / 1000,
        "width_max_mm": wmax,
        "width_avg_mm": wavg,
        "area_px": int(sub.sum()),
        "angle_deg": round(ang, 1),
        "type": kind,
        "width_class": width_class(wmax),
        "conf": conf,
        "dark_ratio": round(contrast, 2),
        "skeleton_px": np.column_stack([sx + x, sy + y]).tolist(),
    }


def measure(mask, confs, gray, gsd_mm, min_len_px, join_px, bh_size, bh_thr, min_dark, split=True, conf_of=None):
    """연결요소별 균열 측정. 끊긴 조각은 join_px 만큼 닫아서 하나로 묶음.
    길이는 모델 마스크 중심선, 폭은 그 주변의 실제 어두운 픽셀(블랙햇)로 잰다.
    선명도 = 중심선 블랙햇 / 주변 띠 블랙햇 (주변 질감보다 몇 배 어두운 선인가).
    split (11/10): 여러 균열·이음선이 이어진 덩어리는 중심선 갈림점에서 조각으로 나눠 따로 잰다 (crack_split.py).
      선명도 하한은 덩어리 전체로 거르고 (예전과 같음), 조각마다 선명도·폭·방향을 따로 남긴다. 조각에는 나눈 덩어리의
      상자(split_from). split=False 면 11/10 이전과 똑같은 결과.
    confs 가 None 이면 (저장된 마스크로 다시 잴 때) 신뢰도는 conf_of {덩어리 상자 (x, y, w, h): 신뢰도} 에서."""
    import crack_split
    if join_px > 0:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (join_px, join_px))
        groups = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k)
    else:
        groups = mask
    n, labels, stats, _ = cv2.connectedComponentsWithStats(groups, connectivity=8)
    bh = blackhat(gray, bh_size).astype(np.float32)
    bh_peak = cv2.dilate(bh, np.ones((5, 5), np.uint8))  # 중심선이 1~2px 빗나가도 잡히게

    cracks = []
    for i in range(1, n):
        x, y, w, h, _ = stats[i]
        comp = labels[y:y + h, x:x + w] == i
        sub = comp & (mask[y:y + h, x:x + w] > 0)
        if sub.sum() == 0:
            continue
        skel = skeletonize(sub)
        L = skeleton_length_px(skel)
        if L < min_len_px:
            continue
        box = (int(x), int(y), int(w), int(h))
        conf = float(confs[y:y + h, x:x + w][sub].max()) if confs is not None else float((conf_of or {}).get(box, 0.0))
        c = _measure_one(sub, skel, x, y, gray.shape, bh, bh_peak, gsd_mm, bh_thr, conf, min_dark)
        if c is None:
            continue
        parts = None
        if split:
            lab, K = crack_split.split_skeleton(skeletonize(comp), min_len_px)
            if K > 1:
                parts = crack_split.assign(sub, skel, lab, K, min_len_px)
        if not parts or len(parts) == 1:
            cracks.append(c)
            continue
        for psub, pskel, ox, oy in parts:
            if not pskel.any():
                continue
            ph_, pw_ = psub.shape
            pc = float(confs[y + oy:y + oy + ph_, x + ox:x + ox + pw_][psub].max()) if confs is not None else conf
            p = _measure_one(psub, pskel, x + ox, y + oy, gray.shape, bh, bh_peak, gsd_mm, bh_thr, pc)
            if p is not None:
                p["split_from"] = list(box)
                cracks.append(p)
    cracks.sort(key=lambda c: (c["bbox"][1], c["bbox"][0]))
    return cracks


# ---------------------------------------------------------------- 시각화
def draw(img, mask, cracks, max_side=2400):
    vis = img.copy()
    overlay = vis.copy()
    keep = np.zeros_like(mask)  # 남은 균열의 마스크만 칠함
    for c in cracks:
        x, y, w, h = c["bbox"]
        keep[y:y + h, x:x + w] = mask[y:y + h, x:x + w]
    overlay[keep > 0] = (0, 0, 255)
    vis = cv2.addWeighted(overlay, 0.55, vis, 0.45, 0)
    s = max_side / max(vis.shape[:2])
    vis = cv2.resize(vis, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    for c in cracks:
        x, y, w, h = (int(v * s) for v in c["bbox"])
        color = (0, 255, 255) if c["status"] == "균열" else (0, 165, 255)  # 노랑=균열, 주황=검토필요
        cv2.rectangle(vis, (x, y), (x + w, y + h), color, 2)
        label = f'{c["id"].split("-")[-1]} L{c["length_m"]:.2f}m W{c["width_max_mm"]:.2f}mm'
        if c["status"] != "균열":
            label += " ?"
        ty = y - 8 if y > 30 else y + h + 24
        cv2.putText(vis, label, (x, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(vis, label, (x, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2, cv2.LINE_AA)
    return vis


# ---------------------------------------------------------------- 리포트
COLUMNS = [("균열ID", "id", 20), ("판정", "status", 10), ("균열확률", "p_crack", 9), ("부재", "element", 12),
           ("사진", "photo", 30),
           ("길이(m)", "length_m", 9), ("추정 최대폭(mm)", "width_est_max_mm", 14), ("추정 폭(mm)", "width_est_mm", 11),
           ("폭구간(추정, mm)", "width_class", 14), ("픽셀 최대폭(mm)", "width_max_mm", 14), ("픽셀 평균폭(mm)", "width_avg_mm", 14),
           ("유형", "type", 11), ("각도(°)", "angle_deg", 8),
           ("신뢰도", "conf", 8), ("선명도", "dark_ratio", 8),("GSD(mm/px)", "gsd_mm", 11), ("bbox x,y,w,h(px)", "bbox_str", 24)]


def write_excel(rows, path, summary):
    wb = Workbook()
    ws = wb.active
    ws.title = "균열목록"
    head_fill = PatternFill("solid", fgColor="DDE4EE")
    for j, (name, _, width) in enumerate(COLUMNS, 1):
        cell = ws.cell(1, j, name)
        cell.font = Font(bold=True)
        cell.fill = head_fill
        cell.alignment = Alignment(horizontal="center")
        ws.column_dimensions[cell.column_letter].width = width
    for i, r in enumerate(rows, 2):
        for j, (_, key, _) in enumerate(COLUMNS, 1):
            v = r.get(key, "")
            if isinstance(v, float):
                v = round(v, 3)
            ws.cell(i, j, v)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    ws2 = wb.create_sheet("요약")
    for i, (k, v) in enumerate(summary.items(), 1):
        ws2.cell(i, 1, k).font = Font(bold=True)
        ws2.cell(i, 2, v)
    ws2.column_dimensions["A"].width = 24
    ws2.column_dimensions["B"].width = 60
    wb.save(path)


# ---------------------------------------------------------------- 메인
def build_parser():
    cur = load_current()
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--model", default=cur["model"], help="탐지 모델 (기본: retrain/runs/current.json)")
    ap.add_argument("--verifier", default=cur.get("verifier") or "none",
                    help="2단계 검증기 json (기본: current.json, none = 끔)")
    ap.add_argument("--no-rescue", dest="rescue", action="store_false",
                    help="표면 필터에 걸린 후보를 검증기가 확신해도 살리지 않음")
    ap.add_argument("--surface-review", dest="surface_review", action="store_true", default=True,
                    help="표면 필터(수풀·하늘·잡무늬)에 걸린 후보도 검증기가 '균열 아님'으로 버리지 않으면(확률 t_lo 이상) "
                         "버리지 않고 '검토필요'로 남김 - 기본 켬 (11/27 실험 뒤 사용자 결정)")
    ap.add_argument("--no-surface-review", dest="surface_review", action="store_false",
                    help="표면 필터에 걸린 후보는 예전처럼 검증기 확률이 확정 기준 t_hi 이상일 때만 살림 (11/27 전 방식)")
    ap.add_argument("--out", default=None, help="결과 폴더 (기본: ./results/<부재코드>)")
    ap.add_argument("--distance", type=float, default=5.0, help="촬영거리(m) - 픽셀->mm 환산용")
    ap.add_argument("--tile", type=int, default=640, help="타일 크기(px). 학습 크기 640과 같으면 원본 해상도 그대로 추론")
    ap.add_argument("--overlap", type=int, default=128)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--scales", default=",".join(str(s) for s in cur.get("scales", [640])),
                    help="추론 크기들 (쉼표, 기본: current.json). 640 = 원본 해상도, 1280 = 2배로 키워 가는 균열까지. 여럿이면 합침")
    ap.add_argument("--conf", type=float, default=cur.get("conf", 0.1))
    ap.add_argument("--min-len-mm", type=float, default=50, help="이보다 짧은 균열은 버림")
    ap.add_argument("--join-px", type=int, default=25, help="끊긴 조각을 묶는 거리(px)")
    ap.add_argument("--bh-size", type=int, default=15, help="블랙햇 커널(px): 이보다 넓은 어두운 영역은 균열로 안 봄")
    ap.add_argument("--bh-thr", type=int, default=8, help="주변보다 이만큼(밝기) 어두워야 균열 픽셀")
    ap.add_argument("--min-dark", type=float, default=cur.get("min_dark", 2.0), help="선명도(주변 질감 대비) 하한 - 이하 버림")
    ap.add_argument("--review-dark", type=float, default=3.5, help="선명도가 이보다 낮으면 '검토필요' 표시")
    ap.add_argument("--max-sat", type=float, default=50, help="주변 채도가 이보다 높으면 제외(수풀 등)")
    ap.add_argument("--max-val", type=float, default=200, help="주변 밝기가 이보다 높으면 제외(하늘 등)")
    ap.add_argument("--max-clutter", type=float, default=10, help="주변 잡무늬 밀도(%%)가 이보다 높으면 제외(철망 등)")
    ap.add_argument("--max-step", type=float, default=0, help="양옆 밝기 차(단차)가 이보다 크면 제외 - 모서리·이음 (0=끔)")
    ap.add_argument("--review-step", type=float, default=0, help="단차가 이보다 크면 '검토필요' (0=끔)")
    ap.add_argument("--refilter", action="store_true", help="추론 없이 기존 결과에 필터만 다시 적용")
    ap.add_argument("--remeasure", action="store_true",
                    help="추론 없이 저장된 마스크로 균열을 다시 재고(갈림점 나누기 포함) 필터·검증기·추정 폭까지 (11/10)")
    ap.add_argument("--no-split", dest="split", action="store_false",
                    help="여러 균열이 이어진 덩어리를 갈림점에서 나누지 않음 (11/10 이전 방식)")
    ap.add_argument("--widths-only", action="store_true",
                    help="추론·필터 없이 기존 결과의 균열에 밝기 기반 추정 폭만 더함 (11/10 이전 결과용, 번호·판정 그대로)")
    ap.add_argument("--limit", type=int, default=0, help="앞에서 N장만 (테스트용)")
    ap.add_argument("--only", nargs="*", default=None, help="특정 사진 번호만 (예: 0143 0176)")
    ap.add_argument("--bridge", default="HC")
    ap.add_argument("--element", default=None, help="부재코드 직접 지정 (기본: 폴더 이름에서 추정)")
    ap.add_argument("--device", default="auto", help="0 = 첫 GPU, cpu = CPU, auto = GPU 가 있으면 GPU")
    return ap


def pick_device(device):
    if device != "auto":
        return device
    import torch
    if torch.cuda.is_available():
        return "0"
    print("GPU 를 찾지 못해 CPU 로 추론합니다 (사진 250장 기준 수 시간 걸릴 수 있음)", flush=True)
    return "cpu"


# ---------------------------------------------------------------- 중간 저장 (2026-11-17)
# 사진 한 장이 끝날 때마다 그 사진의 결과를 <부재>_cracks.partial.jsonl 에 한 줄로 붙여 쓴다 (첫 줄은 설정).
# - 끊겨도(전원, 사진 폴더 옮김, 강제 종료) 같은 명령을 다시 실행하면 끝난 사진은 건너뛰고 이어서 한다.
#   11/15 는 PC 종료로, 11/17 은 탐지 중에 사진 폴더가 옮겨져 P2 하행 2시간 51분(827/1,546장)이 그대로 사라졌다 - 그때는 끝에만 저장했음.
# - 메모리: 예전에는 모든 사진의 균열 중심선([x, y] 목록)을 끝까지 들고 있어 사진 한 장에 약 19 MB 씩 늘었다 (P2 하행 1,546장이면 약 29 GB).
#   이제는 엑셀·요약에 쓰는 값만 들고 있고, 마지막에 이 파일을 이어 붙여 <부재>_cracks.json 을 만든다 (내용·글자 순서는 예전과 같음).
PART_VERSION = 1
OMIT_WHEN_OFF = ("surface_review",)  # 11/27 추가: 꺼져 있으면 중간 저장 설정 열쇠에 안 넣음 (part_key) - 끈 결과는 넣기 전과 같으므로
ROW_KEYS = [key for _, key, _ in COLUMNS if key not in ("element", "photo", "gsd_mm", "bbox_str")]


def part_key(args):
    """이어서 해도 되는지 가리는 설정 (결과를 바꾸는 것만: 사진 폴더 위치·장치·사진 고르기는 달라도 됨)."""
    def stamp(p):
        q = Path(str(p))
        return [q.name, q.stat().st_size] if q.is_file() else [str(p), None]
    skip = ("folder", "out", "limit", "only", "device", "element", "bridge", "refilter", "remeasure", "widths_only", "model", "verifier")
    key = {k: v for k, v in sorted(vars(args).items()) if k not in skip}
    for k in OMIT_WHEN_OFF:  # 나중에 넣은 옵션은 꺼져 있으면 열쇠에 안 넣음 - 넣기 전에 끊긴 실행도 끄고 돌리면 그대로 이어서 하게
        if not key.get(k):
            key.pop(k, None)
    key["model"], key["verifier"] = stamp(args.model), stamp(args.verifier)
    return json.loads(json.dumps(key))


def new_tally():
    return {"rows": [], "removed": defaultdict(int), "seq": 0, "with": 0, "photos": 0}


def tally(st, rec, elem):
    """사진 한 장 결과(rec)에서 엑셀·요약에 쓰는 값만 모음 (중심선·폭 곡선은 들고 있지 않음)."""
    for c in rec["excluded"]:
        st["removed"][c["excluded"]] += 1
    for c in rec["cracks"]:
        st["rows"].append({k: c[k] for k in ROW_KEYS if k in c}
                          | {"element": elem, "photo": rec["photo"], "gsd_mm": rec["gsd_mm"], "bbox_str": ",".join(map(str, c["bbox"]))})
    st["seq"] += len(rec["cracks"])
    st["with"] += bool(rec["cracks"])
    st["photos"] += 1


def read_partial(path, key, names, elem):
    """끊긴 실행의 중간 저장을 읽어 (모은 값, 끝난 사진 수). 쓸 수 없으면 (None, 까닭).
    쓸 수 있는 조건: 설정이 같고, 끝난 사진이 이번 사진 목록의 앞부분과 차례까지 같음. 쓰다 만 마지막 줄은 잘라 냄."""
    if not path.exists():
        return None, ""
    st, good = new_tally(), 0
    with open(path, "rb") as f:
        head = f.readline()
        try:
            h = json.loads(head)
        except ValueError:
            h = {}
        if not head.endswith(b"\n") or h.get("partial") != PART_VERSION:
            return None, "중간 저장 파일의 첫 줄을 읽을 수 없음"
        if h.get("key") != key:
            diff = sorted(k for k in set(h.get("key", {})) | set(key) if h.get("key", {}).get(k) != key.get(k))
            return None, f"설정이 다름 ({', '.join(diff)})"
        good = len(head)
        for raw in f:
            if not raw.endswith(b"\n"):
                break
            try:
                rec = json.loads(raw)
            except ValueError:
                break
            if st["photos"] >= len(names) or rec.get("photo") != names[st["photos"]]:
                return None, f"사진 차례가 다름 ({st['photos'] + 1}번째: 저장된 것 {rec.get('photo')})"
            tally(st, rec, elem)
            good += len(raw)
    if good < path.stat().st_size:  # 쓰다 만 줄
        with open(path, "r+b") as f:
            f.truncate(good)
    return st, ""


def assemble(part, final, summary):
    """중간 저장을 이어 붙여 결과 JSON 을 만듦: json.dump({"summary": ..., "photos": [...]}) 와 글자까지 같은 파일. 다 쓴 뒤에 이름을 바꿈."""
    tmp = final.with_name(final.name + ".tmp")
    with open(part, encoding="utf-8", newline="\n") as g, open(tmp, "w", encoding="utf-8", newline="") as f:
        g.readline()  # 첫 줄 = 설정
        f.write('{"summary": ' + json.dumps(summary, ensure_ascii=False) + ', "photos": [')
        for i, line in enumerate(g):
            f.write((", " if i else "") + line.rstrip("\n"))
        f.write("]}")
    os.replace(tmp, final)


def main():
    args = build_parser().parse_args()
    args.device = pick_device(args.device)
    verifier = load_verifier(args.verifier, args.device)

    folder = Path(args.folder)
    elem = args.element or element_code(folder.name, args.bridge)
    out = Path(args.out or Path.cwd() / "results" / elem)
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "masks").mkdir(exist_ok=True)

    photos = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".jpg", ".jpeg"))
    if args.only:
        photos = [p for p in photos if any(p.stem.endswith(o) for o in args.only)]
    if args.limit:
        photos = photos[:args.limit]

    t0 = time.time()
    confirmed = load_confirmed(elem)
    # 중간 저장 (위 '중간 저장' 설명): 추론하는 실행은 끊긴 자리부터 이어서, 필터만 다시 하는 실행(--refilter, --remeasure)은 늘 처음부터
    infer = not (args.refilter or args.remeasure or args.widths_only)
    part = out / (f"{elem}_cracks.partial.jsonl" if infer else f"{elem}_cracks.refilter.jsonl")
    key = part_key(args)
    st, why = read_partial(part, key, [p.name for p in photos], elem) if infer else (None, "")
    if st is None:
        if why:
            print(f"중간 저장({part.name})은 이어서 쓸 수 없어 처음부터 합니다: {why} (예전 것은 {part.name}.old 로 둠)", flush=True)
            os.replace(part, part.with_name(part.name + ".old"))
        st = new_tally()
        if not args.widths_only:
            with open(part, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"partial": PART_VERSION, "elem": elem, "key": key,
                                    "started": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False) + "\n")
    elif st["photos"]:
        print(f"이어서 합니다: 끝난 사진 {st['photos']}장(균열 {st['seq']}개)은 건너뜀 ({part.name})", flush=True)
    resume = st["photos"]
    rows, removed = st["rows"], st["removed"]

    def finish_photo(name, meta, gsd, img, mask, cracks):
        """표면 필터·검증기 -> 번호 -> 결과 이미지/마스크 저장 -> 중간 저장에 한 줄. 제외된 후보도 남김(재학습 검수용)."""
        for c in cracks:
            for k in ("excluded", "p_crack", "status", "rescued"):
                c.pop(k, None)
        kept, excluded = filter_cracks(img, mask, cracks, gsd, args, verifier)
        if confirmed.get(name):
            rescue_confirmed(kept, excluded, confirmed[name])
        add_widths(img, kept, gsd)
        for i, c in enumerate(kept, st["seq"] + 1):
            c["id"] = f"{elem}-C{i:04d}"
        stem = Path(name).stem
        for old in (out / "images" / f"{stem}_crack.jpg",):
            old.unlink(missing_ok=True)
        if kept:
            imwrite(out / "images" / f"{stem}_crack.jpg", draw(img, mask, kept))
        # 그림까지 저장한 뒤에 기록 (기록된 사진 = 그림·마스크까지 끝난 사진). 한 줄 = 결과 JSON 의 photos 항목 하나
        line = json.dumps({"photo": name, "meta": meta, "gsd_mm": gsd, "rotated_180": meta["cam_reverse"],
                           "cracks": kept, "excluded": excluded}, ensure_ascii=False)
        with open(part, "a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())
        tally(st, json.loads(line), elem)  # 이어서 할 때와 같은 길(저장된 줄)로 모음
        return kept

    if args.widths_only:
        # 추론·필터는 그대로 두고 남은 균열에 추정 폭만 더함 (번호·판정·중심선 그대로 -> 사람 판정도 그대로 이어짐)
        prev = json.load(open(out / f"{elem}_cracks.json", encoding="utf-8"))
        for k, ph in enumerate(prev["photos"], 1):
            if ph["cracks"]:
                img = imread(folder / ph["photo"])
                if ph["rotated_180"]:
                    img = cv2.rotate(img, cv2.ROTATE_180)
                add_widths(img, ph["cracks"], ph["gsd_mm"])
            print(f"[{k}/{len(prev['photos'])}] {ph['photo']}: 균열 {len(ph['cracks'])}개 추정 폭", flush=True)
        rows = [{**c, "element": elem, "photo": ph["photo"], "gsd_mm": ph["gsd_mm"], "bbox_str": ",".join(map(str, c["bbox"]))}
                for ph in prev["photos"] for c in ph["cracks"]]
        est = [r["width_est_max_mm"] for r in rows if r.get("width_est_max_mm") is not None]
        prev["summary"]["추정 최대폭(mm)"] = round(max(est, default=0), 2)
        write_excel(rows, out / f"{elem}_균열목록.xlsx", prev["summary"])
        with open(out / f"{elem}_cracks.json", "w", encoding="utf-8") as f:
            json.dump(prev, f, ensure_ascii=False)
        print(f"추정 폭 {len(est)}/{len(rows)}개")
        return

    if args.refilter or args.remeasure:
        # 추론은 다시 안 하고, 저장된 결과(JSON+마스크)에 표면 필터만 다시 적용 (--remeasure: 마스크로 균열부터 다시 잼)
        # --remeasure 는 예전 균열의 중심선·폭 곡선이 필요 없어서 읽으면서 버림 (P2 결과를 다 읽으면 메모리 4 GB 넘음)
        # 12/2: 사진 한 장씩 읽음 (cracks_io.Photos) - 예전에는 결과 JSON 을 통째로 읽어 P2 하행(965 MB)이면 메모리 16 GB 를 넘길 수 있었다.
        # --remeasure 는 중심선·폭 곡선을 읽지 않음 (예전 drop 과 같음)
        import cracks_io
        prev = {"photos": cracks_io.Photos(out / f"{elem}_cracks.json", keep_skeleton=not args.remeasure)}
        for k, ph in enumerate(prev["photos"], 1):
            img = imread(folder / ph["photo"])
            if ph["rotated_180"]:
                img = cv2.rotate(img, cv2.ROTATE_180)
            mp = out / "masks" / f"{Path(ph['photo']).stem}_mask.png"
            mask = (cv2.imdecode(np.fromfile(str(mp), np.uint8), 0) > 0).astype(np.uint8) if mp.exists() \
                else np.zeros(img.shape[:2], np.uint8)
            cand = ph["cracks"] + ph.get("excluded", [])
            for c in cand:  # cracks_io 는 중심선을 numpy 배열로 줌 - 결과 JSON 은 예전처럼 목록으로 (12/2)
                if isinstance(c.get("skeleton_px"), np.ndarray):
                    c["skeleton_px"] = c["skeleton_px"].tolist()
            ph["cracks"] = ph["excluded"] = None  # 다 쓴 예전 결과는 놓아 줌 (P2 결과 JSON 221 MB 가 메모리에서 4 GB 넘게 차지)
            if args.remeasure:  # 신뢰도(모델 확률 최댓값)는 저장 안 된 확률 지도 대신 같은 덩어리의 예전 값
                conf_of = {tuple(c.get("split_from") or c["bbox"]): c["conf"] for c in cand}
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                cand = measure(mask, None, gray, ph["gsd_mm"], args.min_len_mm / ph["gsd_mm"], args.join_px,
                               args.bh_size, args.bh_thr, args.min_dark, args.split, conf_of)
            kept = finish_photo(ph["photo"], ph["meta"], ph["gsd_mm"], img, mask, cand)
            print(f"[{k}/{len(prev['photos'])}] {ph['photo']}: 후보 {len(cand)} -> {len(kept)}개", flush=True)
        n_photos = len(prev["photos"])
    else:
        from concurrent.futures import ThreadPoolExecutor
        model = YOLO(args.model)
        scales = [int(s) for s in args.scales.split(",")]

        def load(p):
            meta = read_meta(p)
            img = imread(p)
            if meta["cam_reverse"]:
                img = cv2.rotate(img, cv2.ROTATE_180)
            return meta, img

        def post(k, p, meta, img, mask, confs):
            sensor_w = SENSORS.get(meta["model"], 35.9)
            gsd = args.distance * 1000 * (sensor_w / meta["width_px"]) / (meta["focal_mm"] or 35.0)
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            cracks = measure(mask, confs, gray, gsd, args.min_len_mm / gsd, args.join_px,
                             args.bh_size, args.bh_thr, args.min_dark, args.split)
            mp = out / "masks" / f"{p.stem}_mask.png"
            if cracks:
                cv2.imencode(".png", mask * 255)[1].tofile(str(mp))
            else:
                mp.unlink(missing_ok=True)  # 끊긴 예전 실행이 남긴 마스크가 있으면 지움 (이번에는 후보가 없는 사진)
            kept = finish_photo(p.name, meta, gsd, img, mask, cracks)
            print(f"[{k}/{len(photos)}] {p.name}: 균열 {len(kept)}개  ({time.time() - t0:.0f}s)", flush=True)

        # GPU 추론(이번 사진)과 CPU 후처리(앞 사진의 측정·필터·검증기·그림 저장)를 겹쳐 돌리고, 다음 사진은 미리 읽음.
        # 후처리는 스레드 하나가 사진 순서대로 하므로 번호·결과는 한 장씩 돌릴 때와 같음.
        # 메모리: 사진 3장 분량(약 1 GB)까지만 들고 있음.
        with ThreadPoolExecutor(1) as reader, ThreadPoolExecutor(1) as worker:
            nxt = reader.submit(load, photos[resume]) if resume < len(photos) else None
            pending = None
            for k, p in enumerate(photos[resume:], resume + 1):  # 끊긴 실행에서 끝난 사진은 건너뜀 (중간 저장)
                meta, img = nxt.result()
                nxt = reader.submit(load, photos[k]) if k < len(photos) else None
                mask, confs = multi_mask(model, img, args.tile, args.overlap, scales, args.conf, args.device)
                if pending is not None:
                    pending.result()
                pending = worker.submit(post, k, p, meta, img, mask, confs)
            if pending is not None:
                pending.result()
        n_photos = len(photos)

    summary = {
        "부재코드": elem,
        "사진폴더": str(folder),
        "처리 사진 수": n_photos,
        "균열 사진 수": st["with"],
        "검출 균열 수": len(rows),
        "  - 균열": sum(1 for r in rows if r["status"] == "균열"),
        "  - 검토필요": sum(1 for r in rows if r["status"] != "균열"),
        "필터·검증기로 제외": ", ".join(f"{k} {v}" for k, v in removed.items()) or "없음",
        "총 균열 길이(m)": round(sum(r["length_m"] for r in rows), 2),
        "최대 균열폭(mm)": round(max((r["width_max_mm"] for r in rows), default=0), 2),
        "추정 최대폭(mm)": round(max((r["width_est_max_mm"] for r in rows if r.get("width_est_max_mm") is not None), default=0), 2),
        "촬영거리 가정(m)": args.distance,
        "모델": f"{args.model} (conf {args.conf}, 추론 크기 {args.scales}, 선명도 하한 {args.min_dark})",
        "검출 단위": "이어진 덩어리를 중심선 갈림점에서 나눈 조각 (crack_split.py)" if args.split else "이어진 덩어리 하나 (나누지 않음)",
        "검증기": str(args.verifier) if verifier is not None else "없음 (선명도로 판정)",
        **({"표면 필터": "걸려도 검증기 확률 t_lo 이상이면 검토필요로 남김 (기본, --no-surface-review 로 끔)"}
           if getattr(args, "surface_review", True) else {}),
        "주의": "같은 균열이 겹치는 여러 사진에 중복 검출될 수 있음(3D 정합 단계에서 통합 예정). "
               "픽셀 폭은 GSD(픽셀크기)보다 작게 나올 수 없음 -> 추정 폭(밝기 기반, crack_width.py)은 픽셀보다 가는 폭까지 재며, "
               "여기 mm 값은 촬영거리 가정 기준이고 3D 단계에서 사진마다 실제 거리로 다시 계산.",
    }
    # 결과 JSON 부터 (다음 단계가 읽는 것). 엑셀이 끝난 뒤에 중간 저장을 지움 - 엑셀에서 끊기면 다시 실행해 엑셀만 다시 만들 수 있게
    assemble(part, out / f"{elem}_cracks.json", summary)
    write_excel(rows, out / f"{elem}_균열목록.xlsx", summary)
    part.unlink()
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
