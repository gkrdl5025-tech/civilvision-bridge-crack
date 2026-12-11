"""
2단계: 사진 균열 -> 3D 교량 모델 투영, 사진별 실제 거리로 mm 환산, 중복 통합, 면별 최종 넘버링

입력
  - crack_pipeline.py 결과 JSON (사진 좌표 균열 중심선)
  - OpenDroneMap 프로젝트 (opensfm/reconstruction.json + odm_meshing/odm_mesh.ply)
출력 (<결과폴더>/3d/)
  - <부재>_3d_균열목록.xlsx : 통합된 최종 균열 목록 (면별 번호)
  - <부재>_cracks_3d.gpkg   : QGIS용 LineStringZ 레이어 (UTM)
  - <부재>_cracks_3d.json   : 3D 뷰어용 (메쉬 로컬 좌표)

사용 예:
  python project_to_3d.py results/HC-P2-SB/HC-P2-SB_cracks.json C:/odm_projects/hc_p2_sb
"""
import argparse
import json
import math
import os
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import open3d as o3d
from scipy.spatial import cKDTree

import crack_width as cw
import cracks_io
from crack_pipeline import COLUMNS, width_class, write_excel


# ---------------------------------------------------------------- ODM 결과 읽기
def load_odm(project):
    project = Path(project)
    rec = json.load(open(project / "opensfm" / "reconstruction.json"))[0]
    mesh = o3d.io.read_triangle_mesh(str(project / "odm_meshing" / "odm_mesh.ply"))
    mesh.compute_triangle_normals()
    offset = np.zeros(3)
    epsg = None
    coords = project / "odm_georeferencing" / "coords.txt"
    if coords.exists():
        lines = coords.read_text().split("\n")
        # 1행: "WGS84 UTM 52N", 2행: "<offset_x> <offset_y>"
        zone = lines[0].split()[-1]
        epsg = (32600 if zone.endswith("N") else 32700) + int(zone[:-1])
        offset[:2] = [float(v) for v in lines[1].split()[:2]]
    return rec, mesh, offset, epsg


def med_or_none(vals):
    vals = [v for v in vals if v is not None]
    return float(np.median(vals)) if vals else None


WIDTH_RULES = {
    "all": "균열을 본 모든 사진의 중앙값",
    "perp": "면에 수직에서 20° 안의 사진(3장 미만이면 가장 수직인 사진 + 10° 안)의 중앙값",
    "cos": "보는 각의 cos 를 무게로 한 중앙값 (수직에 가까운 사진일수록 무겁게)",
}


def pick_width(vals, view_deg, rule="all", lim=20.0, min_n=3, slack=10.0):
    """같은 균열을 여러 사진에서 잰 폭 -> 하나 (None 은 뺌). view_deg = 사진마다 면 법선과 보는 방향 사이 각 (0 = 정면).
    2026-11-17 교수님: '여러 사진의 중앙값보다 면에 수직으로 찍은 사진에서 잰 값이 정확하니 수직에서 크게 벗어나지 않은 사진을 우선'.
    전체 사진 네 부재로 재 보니 (README '균열 폭을 수직 사진 우선으로' 항목) 보는 각에 따른 치우침은 없고(정면 ↔ 60° 넘게 비스듬 1~4 % 안),
    비스듬할수록 한 장 값이 더 흩어지지만(±29 → ±41 %), 수직 20° 안만 쓰면 사진 수가 절반으로 줄어 균열 하나의 값이 오히려 13~51 % 더
    흔들렸다 (사진을 반으로 나눠 맞춰 보기). 그래서 기본은 'all' 그대로 두고 'perp'(교수님 방식)·'cos'(무게)를 고를 수 있게 함."""
    v = np.array([x for x in vals if x is not None], float)
    th = np.array([t for x, t in zip(vals, view_deg) if x is not None], float)
    if not len(v):
        return None
    if rule == "perp":
        near = th <= lim
        sel = near if near.sum() >= min_n else th <= th.min() + slack
        return float(np.median(v[sel]))
    if rule == "cos":
        w = np.cos(np.radians(np.clip(th, 0, 89.0)))
        o = np.argsort(v)
        c = np.cumsum(w[o])
        return float(v[o][np.searchsorted(c, 0.5 * c[-1])])
    return float(np.median(v))


def view_angle_deg(normal, cam_center, pts):
    """면 법선과 '검출 자리 -> 카메라' 방향 사이 각 (도, 0 = 면을 정면으로 봄). 법선 방향(앞뒤)은 따지지 않음."""
    v = np.asarray(cam_center, float) - np.asarray(pts, float).mean(0)
    n = np.asarray(normal, float)
    c = abs(float(n @ v)) / (np.linalg.norm(n) * np.linalg.norm(v) + 1e-12)
    return float(np.degrees(np.arccos(min(1.0, c))))


def rnd(v, n):
    return None if v is None else round(float(v), n)


class Shot:
    """OpenSfM 카메라 포즈 + 내부 파라미터 -> 픽셀을 3D 광선으로."""

    def __init__(self, shot, cam):
        self.R = cv2.Rodrigues(np.array(shot["rotation"], float))[0]
        self.t = np.array(shot["translation"], float)
        self.center = -self.R.T @ self.t
        w, h = cam["width"], cam["height"]
        s = max(w, h)
        fx = cam.get("focal_x", cam.get("focal")) * s
        fy = cam.get("focal_y", cam.get("focal")) * s
        cx = w / 2 - 0.5 + cam.get("c_x", 0) * s
        cy = h / 2 - 0.5 + cam.get("c_y", 0) * s
        self.K = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1]])
        self.dist = np.array([cam.get(k, 0.0) for k in ("k1", "k2", "p1", "p2", "k3")])
        self.size = (w, h)

    def rays(self, px):
        und = cv2.undistortPoints(px.reshape(-1, 1, 2).astype(np.float64), self.K, self.dist).reshape(-1, 2)
        d_cam = np.column_stack([und, np.ones(len(und))])
        d = d_cam @ self.R  # = (R^T d_cam^T)^T
        return d / np.linalg.norm(d, axis=1, keepdims=True)


def camera_center(rec):
    """정합된 사진들의 카메라 위치 평균 (ODM 이 사진 GPS 에 맞춘 위치). 지도 좌표 보정의 회전 중심."""
    return np.mean([-cv2.Rodrigues(np.array(s["rotation"], float))[0].T @ np.array(s["translation"], float)
                    for s in rec["shots"].values()], 0)


def map_points(pts, R, center):
    """모델 좌표 -> 지도용 좌표: 면 판정에 쓰는 회전 R(연직·방위 보정)을 카메라 중심을 축으로 적용.
    GPS 만으로 맞춘 모델은 기울어 있어서(후천교 P2 120°, S1 60°) 그대로 지도에 올리면 균열이 수~십여 m 퍼지고
    방향이 틀어짐. 카메라 중심은 그대로라 GPS 기준 위치(수 m 오차)는 유지된다."""
    return center + (np.asarray(pts, float) - center) @ R.T


def order_points(pts):
    """스켈레톤 픽셀(순서 없음)을 주축 방향으로 정렬 - 프로토타입용 단순 정렬."""
    c = pts - pts.mean(0)
    _, _, vt = np.linalg.svd(c, full_matrices=False)
    return pts[np.argsort(c @ vt[0])]


def same_surface(t, ok, jump=0.15):
    """검출 하나의 광선들이 닿은 깊이 t 가운데 '같은 면'에 닿은 점만 고른 마스크 (2026-11-17).
    깊이를 크기 순으로 놓고 jump(m) 넘게 벌어진 곳에서 나눈 뒤, 점이 가장 많은 묶음만 남긴다 (같으면 가까운 쪽).
    왜: 균열 하나의 중심선은 한 면 위에 있어야 하는데, 메쉬에 난 구멍으로 빠진 광선은 뒤쪽 면(교각 반대쪽, 거더)에 닿고 부재 윤곽에 걸친
    검출은 배경에 닿는다. 그 점들을 한 선으로 이으면 3D 선이 몇 m 씩 공중을 가로지르고(P2 하행 전체: 3D 균열의 5.8 % 가 0.3 m 넘게 뜀,
    선을 따라 잰 길이의 절반이 그런 가짜 구간), 깊이 중앙값이 틀어져 그 검출의 mm 환산(길이·폭)도 틀린다.
    이웃한 중심선 표본은 면 위에서 몇 mm 간격이라 같은 면이면 깊이가 0.15 m 씩 벌어지지 않는다. 점 차례와 무관하게 깊이만 본다.
    jump <= 0 이면 예전처럼 모두 둔다."""
    idx = np.flatnonzero(ok)
    if jump <= 0 or len(idx) < 3:
        return ok
    o = np.argsort(t[idx], kind="stable")
    cut = np.flatnonzero(np.diff(t[idx][o]) > jump)
    if not len(cut):
        return ok
    b = np.concatenate([[0], cut + 1, [len(idx)]])
    k = int(np.argmax(np.diff(b)))
    out = np.zeros_like(ok)
    out[idx[o[b[k]:b[k + 1]]]] = True
    return out


# ---------------------------------------------------------------- 사진이 실제로 본 SfM 점으로 메쉬 구멍 확인 (2026-11-17)
# 왜: 메쉬는 SfM 점만으로 만든 것이라 구멍이 있다. 검출 하나가 통째로 구멍으로 빠지면 광선이 뒤쪽 면에 닿아 엉뚱한 자리의 균열이 되고
#     (P2 하행 전체: 검출의 0.47 %, 닿은 곳이 중앙값 1.1 m 뒤), same_surface 로는 못 잡는다 (검출 안에서는 깊이가 고르니까).
#     그 사진이 검출 근처에서 '실제로 본' SfM 점들이 닿은 곳보다 훨씬 앞에 있으면 구멍이다. 점들이 검출을 사방에서 둘러싸면
#     (면 한가운데의 구멍) 그 점들로 평면을 세워 거기에 놓고, 한쪽에만 있으면 (부재 윤곽·다른 면과의 경계) 자리는 그대로 두고
#     윤곽·모서리 의심으로만 표시한다 - 틈 사이로 보이는 뒤쪽 면의 진짜 균열을 앞쪽 면으로 끌어오지 않으려고.
def _center(shot):
    return -cv2.Rodrigues(np.array(shot["rotation"], float))[0].T @ np.array(shot["translation"], float)


def load_observations(project, rec):
    """세운 모델(piece_align.py)이 가리키는 SfM 폴더에서 '사진이 실제로 본 SfM 점'을 사진별로 읽는다.
    반환 ({사진 이름: (px (N,2) 원본 사진 픽셀, depth (N,) 카메라에서 점까지 거리 m)} 또는 None, 설명 글).
    깊이는 SfM 좌표에서 재고, 세운 모델과 SfM 의 카메라 사이 거리 비(덩어리별 축척)를 곱해 m 로 바꾼다."""
    project = Path(project)
    try:
        sfm = Path(json.load(open(project / "piece_align.json", encoding="utf-8"))["sfm"])
    except (OSError, KeyError, ValueError):
        return None, "덩어리별로 세운 모델이 아니라 관측 목록이 없음"
    if not (sfm / "observations.npz").exists() or not (sfm / "reconstruction.json").exists():
        return None, f"SfM 폴더에 관측 목록(observations.npz)이 없음: {sfm}"
    obs = np.load(sfm / "observations.npz", allow_pickle=False)
    if obs["track"].dtype.kind not in "iu":
        return None, "관측 목록의 점 번호가 숫자가 아님"
    o_names, o_shot, o_track, o_xy = obs["shots"].tolist(), obs["shot"], obs["track"], obs["xy"]
    shot_idx = {n: k for k, n in enumerate(o_names)}
    depth = np.full(len(o_shot), np.nan, np.float32)
    rng = np.random.default_rng(0)
    for r in json.load(open(sfm / "reconstruction.json")):
        names = [n for n in r["shots"] if n in rec["shots"] and n in shot_idx]
        if len(names) < 2 or not r.get("points"):
            continue
        try:
            pid = np.array([int(t) for t in r["points"]], np.int64)
        except ValueError:
            continue
        Cs = np.array([_center(r["shots"][n]) for n in names])
        Ca = np.array([_center(rec["shots"][n]) for n in names])
        i, j = rng.integers(0, len(names), 600), rng.integers(0, len(names), 600)
        ds, da = np.linalg.norm(Cs[i] - Cs[j], axis=1), np.linalg.norm(Ca[i] - Ca[j], axis=1)
        m = ds > 0.5 * np.median(ds)
        if not m.any() or not np.median(ds) > 0:
            continue
        scale = float(np.median(da[m] / ds[m]))  # 세운 모델은 덩어리마다 닮음 변환이라 모든 짝에서 같은 값
        P = np.array([v["coordinates"] for v in r["points"].values()], float)
        order = np.argsort(pid)
        pid_s = pid[order]
        C = np.full((len(o_names), 3), np.nan)
        C[[shot_idx[n] for n in names]] = Cs
        pos = np.searchsorted(pid_s, o_track)
        pos[pos >= len(pid_s)] = 0
        hit = (pid_s[pos] == o_track) & np.isfinite(C[o_shot, 0])
        depth[hit] = np.linalg.norm(P[order[pos[hit]]] - C[o_shot[hit]], axis=1) * scale
    valid = np.flatnonzero(np.isfinite(depth))
    valid = valid[np.argsort(o_shot[valid], kind="stable")]
    bounds = np.searchsorted(o_shot[valid], np.arange(len(o_names) + 1))
    out = {}
    for n, k in shot_idx.items():
        sl = valid[bounds[k]:bounds[k + 1]]
        if not len(sl) or n not in rec["shots"]:
            continue
        cam = rec["cameras"][rec["shots"][n]["camera"]]
        w, h = cam["width"], cam["height"]
        s = max(w, h)
        out[n] = (np.column_stack([o_xy[sl, 0] * s + w / 2 - 0.5, o_xy[sl, 1] * s + h / 2 - 0.5]).astype(float), depth[sl].astype(float))
    if not out:
        return None, f"관측 목록과 세운 모델의 사진이 하나도 안 맞음: {sfm}"
    return out, f"사진 {len(out)}장, 관측 {sum(len(v[1]) for v in out.values()):,}개 ({sfm})"


def nearest_obs(tree, px, radius, k):
    """검출 중심선 표본 px 에 가까운 관측 번호를 가까운 순으로 (radius px 안, 최대 k 개)."""
    d, i = tree.query(px, k=min(3, tree.n), distance_upper_bound=radius)
    d, i = d.reshape(len(px), -1), i.reshape(len(px), -1)
    m = np.isfinite(d)
    if not m.any():
        return np.zeros(0, int)
    idx, inv = np.unique(i[m], return_inverse=True)
    best = np.full(len(idx), np.inf)
    np.minimum.at(best, inv.ravel(), d[m])
    return idx[np.argsort(best, kind="stable")][:k]


def surrounded(px, opx, radius, max_gap_deg=190.0, max_samples=24):
    """중심선 표본 가운데 '점들에 둘러싸인' 것의 비율 (0~1). 표본에서 radius px 안의 점들을 본 방향을 돌아가며 놓았을 때 max_gap_deg 넘게
    빈 각도가 없으면 둘러싸인 것. 면 한가운데(구멍)는 사방에 점이 있고, 부재 윤곽·다른 면과의 경계에서는 한쪽 반평면에만 있다.
    점이 3개 안 되는 표본은 둘러싸이지 않은 것으로 센다. 중심선 점의 차례와 무관."""
    if len(opx) < 3 or len(px) == 0:
        return 0.0
    q = px[np.linspace(0, len(px) - 1, min(max_samples, len(px))).astype(int)]
    good = 0
    for c, idx in zip(q, cKDTree(opx).query_ball_point(q, radius)):
        if len(idx) < 3:
            continue
        v = opx[idx] - c
        a = np.sort(np.arctan2(v[:, 1], v[:, 0]))
        good += bool(np.diff(np.concatenate([a, [a[0] + 2 * np.pi]])).max() < np.radians(max_gap_deg))
    return good / len(q)


def place_on_obs(S, px, opx, odep, tree, near, radius, max_depth, tol=0.03, min_pts=4):
    """사진이 본 SfM 점으로 면(평면)을 세워 검출 중심선 px 를 그 위에 놓는다 (메쉬에 구멍이 난 곳).
    near = 중심선에 가까운 관측 번호 (nearest_obs). 그 가운데 깊이가 이어지는 가장 큰 묶음에서 시작해, 중심선에서 radius px 안의 점 가운데
    평면에서 tol(m) 안에 드는 점으로 평면을 다시 맞추기를 세 번. 평면에서 2 cm 넘게 흩어지거나 점이 한 줄로 늘어서 있으면 못 세운 것.
    중심선 표본은 '평면을 받친 점이 radius px 안에 있는' 것만 놓는다 (점이 없는 쪽으로 평면을 멀리 늘려 쓰지 않음).
    반환 None 또는 {"valid": 놓은 표본 마스크, "t": 광선 거리, "normal": 카메라 쪽 법선, "support": 평면을 받친 관측 번호, "rms": 평면 잔차 m}."""
    near = np.asarray(near, int)
    seed = near[same_surface(odep[near], np.ones(len(near), bool))]
    if len(seed) < min_pts:
        return None
    cand = np.unique(np.concatenate([np.asarray(v, int) for v in tree.query_ball_point(px, radius)] + [seed]))
    X = S.center + S.rays(opx[cand]) * odep[cand, None]
    def plane(Y):
        c = Y.mean(0)
        _, sv, vt = np.linalg.svd(Y - c, full_matrices=False)
        return c, vt[2], sv / math.sqrt(len(Y))  # 중심, 법선, 주축별 표준편차(m)

    inl = np.isin(cand, seed)
    for _ in range(3):
        if inl.sum() < min_pts:
            return None
        c, n, sd = plane(X[inl])
        inl = np.abs((X - c) @ n) <= tol
    if inl.sum() < min_pts:
        return None
    c, n, sd = plane(X[inl])
    if sd[2] > 0.02 or sd[1] < 0.02:
        return None
    d = S.rays(px)
    den = d @ n
    with np.errstate(divide="ignore", invalid="ignore"):
        t = ((c - S.center) @ n) / den
    med = float(np.median(odep[cand[inl]]))
    held = np.isfinite(cKDTree(opx[cand[inl]]).query(px, distance_upper_bound=radius)[0])
    valid = held & (np.abs(den) >= 0.15) & np.isfinite(t) & (t > 0) & (t < max_depth) & (np.abs(t - med) <= max(0.5, 0.25 * med))
    if valid.sum() < 2:
        return None
    return {"valid": valid, "t": t, "normal": -n if np.dot(n, S.center - c) < 0 else n, "support": cand[inl], "rms": float(sd[2])}


def check_with_obs(S, px, t, ok, opx, odep, otree, radius=400.0, gap=0.3, min_pts=4, k=8, max_depth=12.0):
    """검출 하나(중심선 표본 px, 메쉬에 닿은 거리 t, 쓸 표본 ok)를 그 사진이 실제로 본 SfM 점(opx 픽셀, odep 거리, otree)과 견준다.
    반환 (판정, 다시 놓을 자리 또는 None). 자리를 바꾸는 것은 "구멍"·"안닿음" 뿐이고 나머지는 메쉬에 닿은 대로 둔다:
      None    근처에 점이 min_pts 개 안 돼 못 견줌
      "맞음"   메쉬에 닿은 곳이 근처 점들과 어긋나지 않음 (가까운 점들의 깊이로 먼저 거르고, 비스듬한 면은 점들의 평면으로 다시 확인)
      "구멍"   메쉬에 닿은 곳이 점들의 평면보다 gap(m) 넘게 뒤이고 점들이 검출을 둘러싸고 있음 (면 한가운데의 구멍) -> 평면에 다시 놓음
      "안닿음" 메쉬에 안 닿았는데 가까운 점들은 max_depth 안에 있고 검출을 둘러싸고 있음 (구멍) -> 평면에 놓음
      "경계"   메쉬에 닿은 곳이 평면보다 훨씬 뒤지만 점들이 한쪽에만 있음 - 앞쪽 면의 끝 너머로 보이는 뒤쪽 면이거나 부재 윤곽 (윤곽은
              양옆 광선 검사가 따로 가려냄)
      "모름"   가까운 점들은 훨씬 앞에 있는데 평면을 못 세워 (굽은 면, 점이 한 줄) 판정하지 못함
      "배경"   메쉬에 안 닿았고 놓을 면도 없음 (먼 배경, 윤곽 밖)"""
    hit = ok.sum() >= 2
    sel = px[ok] if hit else px
    near = nearest_obs(otree, sel, radius, max(k, len(sel) // 8))
    if len(near) < min_pts:
        return None, None
    dl = odep[near]
    if hit and np.mean(dl < np.median(t[ok]) - gap) < 0.75:
        return "맞음", None
    if not hit and np.mean(dl < max_depth) < 0.75:
        return "배경", None
    res = place_on_obs(S, px, opx, odep, otree, near, radius, max_depth, min_pts=min_pts)
    if res is None:
        return ("모름" if hit else "배경"), None
    if hit:
        both = ok & res["valid"]
        diff = float(np.median(t[both] - res["t"][both])) if both.any() else float(np.median(t[ok]) - np.median(res["t"][res["valid"]]))
        if diff <= gap:
            return "맞음", None  # 비스듬한 면: 옆의 점들은 앞에 있어도 그 평면은 검출 자리에서 메쉬와 맞음
    if surrounded(px[res["valid"]], opx[res["support"]], radius) >= 0.5:
        return ("구멍" if hit else "안닿음"), res
    return ("경계" if hit else "배경"), None


def piece_scenes(mesh, tri_normals, pieces):
    """덩어리가 여럿인 세운 모델: 덩어리마다 그 덩어리의 메쉬만 담은 광선 장면 {덩어리 번호: (scene, 그 삼각형들의 법선)} (2026-11-17).
    한 덩어리이거나 삼각형 수가 기록과 안 맞으면 {} (예전처럼 합친 메쉬 하나에 쏨).
    왜: 태그가 없는 덩어리는 사진 GPS 로 놓여 다른 덩어리와 수 m 어긋난 채 겹친다 (S1: 같은 바닥판이 덩어리마다 다른 높이에 놓임).
    합친 메쉬에 쏘면 광선이 남의 덩어리 면에 먼저 닿는다 (S1 잇기 전 모델: 관측 점까지 거리와 최대 9 m 차). 사진은 자기 덩어리의 면에만 쏴야 한다.
    합친 메쉬는 덩어리 차례로 이어 붙인 것이라(piece_align: merged += mesh) 삼각형이 덩어리별로 연속 구간이고, 구간 길이는
    piece_align.json 의 pieces[i].mesh.triangles 다. 덩어리 번호는 사진(shot)의 "piece" 와 같은 번호."""
    counts = [int((p.get("mesh") or {}).get("triangles") or 0) for p in pieces]
    if len(pieces) < 2 or min(counts) <= 0 or sum(counts) != len(mesh.triangles):
        return {}
    V, T = np.asarray(mesh.vertices), np.asarray(mesh.triangles)
    out, a = {}, 0
    for p, n in zip(pieces, counts):
        sub = o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(V), o3d.utility.Vector3iVector(T[a:a + n]))
        sc = o3d.t.geometry.RaycastingScene()
        sc.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(sub))
        out[int(p["piece"])] = (sc, tri_normals[a:a + n])
        a += n
    return out


def obs_summary(obs_all, note, stat, groups, dets, args):
    """요약에 적을 글: 사진이 본 점으로 메쉬 구멍을 확인한 결과. 다시 놓은 검출이 '메쉬에 놓인 다른 사진의 검출'과 같은 균열로 묶였으면
    그 자리가 다른 사진으로도 확인된 것이다 (묶이지 않은 것은 그 균열을 본 사진이 그것뿐이거나 자리가 어긋난 것)."""
    if not obs_all:
        return note if note.startswith("안 함") else f"안 함 - {note}"
    moved = stat["구멍"] + stat["안닿음"]
    joined = sum(1 for g in groups for i in g if dets[i]["by_obs"] and any(not dets[j]["by_obs"] for j in g))
    return (f"검출 {stat['확인']}개를 그 사진이 실제로 본 SfM 점(중심선에서 {args.obs_radius:g}px 안)과 견줌 - 메쉬 구멍으로 빠져 점들의 면보다 "
            f"{args.obs_gap:g} m 넘게 뒤에 닿은 {stat['구멍']}개와 메쉬에 닿지 않은 {stat['안닿음']}개를 사진이 본 점들의 면(평면)에 다시 놓음 "
            f"(그 가운데 {joined}/{moved}개가 메쉬에 놓인 다른 사진의 검출과 같은 균열로 묶임). 그대로 둔 것: 맞음 {stat['맞음']}개, "
            f"앞쪽 면 끝 너머로 보이는 뒤쪽 면·윤곽 {stat['경계']}개, 면을 못 세워 판정 못 함 {stat['모름']}개, 메쉬에 안 닿은 배경 {stat['배경']}개")


def dji_yaw(path):
    """카메라 방위(도, 0=북, 시계방향) = 기체 기수방향(FlightYaw) + 기체 기준 짐벌 방위(GimbalYaw). 없으면 None.
    후천교 P2: GimbalYaw 는 늘 0.2° 라 혼자서는 방위가 아님. 합친 값이 3D 모델의 사진 방향과 중앙값 2~6° 로 일치."""
    try:
        head = open(path, "rb").read(80000).decode("latin1")
    except OSError:
        return None
    vals = []
    for key in ("FlightYawDegree", "GimbalYawDegree"):
        i = head.find(f'drone-dji:{key}="')
        if i < 0:
            return None
        vals.append(float(head[i + len(key) + 12:head.find('"', i + len(key) + 12)]))
    return sum(vals)


def orientation_fix(rec, photo_dir, reverse, yaw_offset):
    """GPS 만으로 맞춘 ODM 모델은 기울거나 뒤집혀 있을 수 있음 -> 면(N/E/S/W/T/B) 판정용 회전을 사진에서 구한다.
    1) 연직: 짐벌이 수평(roll≈0)을 유지하므로 모든 사진의 가로축과 수직인 방향이 실제 연직.
       뒤집혀 장착된 카메라는 원본 사진의 '아래'가 실제 위.
    2) 방위: 수평으로 돌린 뒤 각 사진 광축 방위와 기록된 카메라 방위(+yaw_offset)의 원형 평균 차이만큼 돌림.
    후천교 P2: 두 ODM 실행 모두 연직이 GPS 기준 Z 축과 120° 넘게 어긋나 있었음(사진 기준 거의 뒤집힘).
    반환: (회전행렬 또는 None, 설명)"""
    R = {n: cv2.Rodrigues(np.array(s["rotation"], float))[0] for n, s in rec["shots"].items()}
    X = np.array([r[0] for r in R.values()])
    up = np.linalg.svd(X, full_matrices=False)[2][2]
    resid = float(np.median(np.degrees(np.arcsin(np.clip(np.abs(X @ up), 0, 1)))))
    if resid > 5:
        return None, f"보정 안 함: 사진 가로축이 한 연직과 맞지 않음 (중앙값 {resid:.1f}°)"
    if ((np.array([r[1] for r in R.values()]) @ up).mean() > 0) != reverse:
        up = -up
    v, c = np.cross(up, [0, 0, 1.0]), up[2]
    if np.linalg.norm(v) < 1e-9:
        Rl = np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
    else:
        Vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
        Rl = np.eye(3) + Vx + Vx @ Vx / (1 + c)
    tilt = math.degrees(math.acos(max(-1.0, min(1.0, c))))
    diffs = []
    for n, r in R.items():
        y = dji_yaw(Path(photo_dir) / n) if photo_dir else None
        z = Rl @ r[2]
        if y is not None and abs(z[2]) < 0.8:
            diffs.append(math.radians(y + yaw_offset - math.degrees(math.atan2(z[0], z[1]))))
    note = f"연직 보정 {tilt:.0f}° (사진 수평선 잔차 {resid:.1f}°)"
    if len(diffs) < 10:
        return Rl, note + ", 방위는 짐벌 정보가 없어 GPS 그대로"
    s, co = float(np.mean(np.sin(diffs))), float(np.mean(np.cos(diffs)))
    m = math.atan2(s, co)
    res = float(np.median(np.degrees(np.abs((np.array(diffs) - m + np.pi) % (2 * np.pi) - np.pi))))
    if res > 15:
        return Rl, note + f", 방위는 기록된 카메라 방위와 맞지 않아(잔차 중앙값 {res:.0f}°) GPS 그대로"
    a = -m
    Rz = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    off = f", 방위 오프셋 {yaw_offset:+.0f}°" if yaw_offset else ""
    return Rz @ Rl, note + f", 방위 보정 {math.degrees(m):+.0f}° (기체 기수+짐벌 방위 기준, 사진별 잔차 중앙값 {res:.1f}°{off})"


FACES = ["N", "NE", "E", "SE", "S", "SW", "W", "NW", "T", "B"]


def wall_axis(normals):
    """사각 교각은 벽 방향이 90° 마다 반복 -> 수평 법선 방위의 4배각 평균으로 벽 방향(라디안)을 구함.
    반환 (기준 방위, 집중도 0~1). 집중도가 낮으면 원형 교각 등 -> 8방위 칸으로만 나눔."""
    h = np.array([n for n in normals if abs(n[2]) < 0.7])
    if len(h) < 10:
        return None, 0.0
    az = np.arctan2(h[:, 0], h[:, 1])
    s, c = np.sin(4 * az).mean(), np.cos(4 * az).mean()
    return math.atan2(s, c) / 4, float(math.hypot(s, c))


def face_of(normal, axis=None):
    """면 이름. 벽은 교각의 네 벽 방향 중 가장 가까운 것을 고른 뒤 그 벽이 향한 8방위로 이름 붙임
    (교량이 대각선이면 벽이 북동·남서처럼 4방위 경계를 향해서, 4칸으로 나누면 몇 도 차이로 이름이 뒤바뀜)."""
    nx, ny, nz = normal
    if nz > 0.7:
        return "T"   # 상면
    if nz < -0.7:
        return "B"   # 하면
    az = math.atan2(nx, ny)  # 0=북, 90°=동
    if axis is not None:
        az = axis + round((az - axis) / (math.pi / 2)) * (math.pi / 2)
    return FACES[int(((math.degrees(az) + 360 + 22.5) % 360) // 45)]


# ---------------------------------------------------------------- 중복 통합
class UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, a):
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def local_dirs(p, k=9):
    """3D 점마다 그 자리의 균열 방향 (가까운 k 점의 주성분, 점 순서와 무관). 점이 3개 미만이면 NaN (방향 모름)."""
    p = np.asarray(p, float)
    if len(p) < 3:
        return np.full((len(p), 3), np.nan)
    _, idx = cKDTree(p).query(p, k=min(k, len(p)))
    c = p[idx] - p[idx].mean(1, keepdims=True)
    return np.linalg.eigh(np.einsum("nki,nkj->nij", c, c))[1][:, :, -1]


def overlap_fractions(dets, tols, max_angle=30.0, threads=0, chunk=400):
    """거리 tol 마다 (rowptr, cols, vals) (tols 순서대로 목록): 검출 i 와 겹치는 다른 사진 검출은 cols[rowptr[i]:rowptr[i+1]]
    (번호 오름차순), vals 의 같은 자리가 'i 의 점 중 그 검출과 겹치는 비율'.
    겹침 = j 의 점이 tol 안에 있고 두 자리의 균열 방향이 max_angle 안에서 같음 (방향을 모르는 아주 짧은 검출은 방향을
    따지지 않음). max_angle >= 90 이면 방향을 안 봄 (11/10 전 방식). 가장 큰 tol 로 한 번 찾고 거리로 나눔.
    2026-11-17: 예전에는 {(i, j): 비율} 사전이었는데 짝 하나에 약 200 바이트라, P2 하행 전체(검출 13만 개 넘음)에서는
    짝이 수천만 개가 되어 메모리가 모자랄 수 있었다 -> 배열(짝 하나에 12 바이트)로 바꿈. 값·차례는 예전과 같다.
    같은 날 속도: 검출 하나에 이웃 점이 평균 9만 개라 13만 개에 70분이 걸렸다 -> 이웃을 파이썬 목록 대신 배열로 바로 받고
    (sparse_distance_matrix), 검출들을 스레드 여러 개(threads, 0 = 논리 프로세서의 절반·최대 6)로 나눠 센다. 검출 하나의 결과는
    다른 검출과 무관하고 번호 차례로 모으므로 스레드 수와 상관없이 값이 같다. 긴 검출은 점을 chunk 개씩 나눠 찾는다 (메모리)."""
    tols = [float(t) for t in tols]
    pts = np.vstack([d["pts3d"] for d in dets]).astype(float)
    n_det = len(dets)
    owner = np.concatenate([np.full(len(d["pts3d"]), i) for i, d in enumerate(dets)])
    use_dir = max_angle < 90
    tan = np.vstack([local_dirs(d["pts3d"]) for d in dets]) if use_dir else None
    pid = {p: k for k, p in enumerate(sorted({d["photo"] for d in dets}))}
    photo = np.array([pid[d["photo"]] for d in dets])
    start = np.r_[0, np.cumsum([len(d["pts3d"]) for d in dets])]
    tree = cKDTree(pts)
    cmin = math.cos(math.radians(max_angle))
    rmax = max(tols)
    chunk = max(1, int(chunk))

    def one(i):
        """검출 i 하나: tol 마다 (겹치는 검출 번호 오름차순, 겹치는 비율) 또는 None (겹치는 것이 없음)."""
        a0, a1 = int(start[i]), int(start[i + 1])
        parts = [[] for _ in tols]
        for b0 in range(a0, a1, chunk):
            # 이 점들에서 rmax 안에 있는 모든 점 (줄 = 이 검출 안의 점 번호, 칸 = 전체 점 번호) - 예전의 query_ball_point 와 같은 짝
            m = cKDTree(pts[b0:min(b0 + chunk, a1)]).sparse_distance_matrix(tree, rmax, output_type="ndarray")
            rows = m["i"].astype(np.int64) + (b0 - a0)
            cols = m["j"].astype(np.int64)
            j = owner[cols]
            keep = photo[j] != photo[i]  # 같은 사진 안의 검출끼리는 묶지 않음
            if use_dir:
                cos = np.abs(np.einsum("ij,ij->i", tan[a0 + rows], tan[cols]))
                keep &= np.isnan(cos) | (cos >= cmin)
            rows, cols, j = rows[keep], cols[keep], j[keep]
            dist = np.linalg.norm(pts[a0 + rows] - pts[cols], axis=1)
            for k, t in enumerate(tols):
                key = np.unique(rows[dist <= t] * n_det + j[dist <= t])
                if len(key):
                    parts[k].append(np.unique(key % n_det, return_counts=True))
        res = []
        for pk in parts:
            if not pk:
                res.append(None)
                continue
            jj, cnt = pk[0]
            if len(pk) > 1:  # 나눠 찾은 조각마다 센 '겹치는 점 수'를 검출별로 더함 (점이 조각끼리 겹치지 않으므로 한꺼번에 센 값과 같음)
                jj, inv = np.unique(np.concatenate([p[0] for p in pk]), return_inverse=True)
                cnt = np.zeros(len(jj), np.int64)
                np.add.at(cnt, inv.ravel(), np.concatenate([p[1] for p in pk]))
            res.append((jj.astype(np.int32), cnt / (a1 - a0)))  # 예전의 c / n 과 같은 값 (정수 / 정수 -> 배정밀도)
        return res

    workers = int(threads) if threads and int(threads) > 0 else max(1, min(6, (os.cpu_count() or 2) // 2))
    blocks = [range(b, min(b + 64, n_det)) for b in range(0, n_det, 64)]
    cols_l, vals_l = [[] for _ in tols], [[] for _ in tols]
    n_row = np.zeros((len(tols), n_det), np.int64)
    t0, done, mark = time.time(), 0, 0.1
    with ThreadPoolExecutor(workers) as ex:
        for block, res in zip(blocks, ex.map(lambda b: [one(i) for i in b], blocks)):  # map 은 넣은 차례대로 돌려줌
            for i, r in zip(block, res):
                for k, rk in enumerate(r):
                    if rk is not None:
                        cols_l[k].append(rk[0])
                        vals_l[k].append(rk[1])
                        n_row[k, i] = len(rk[0])
            done += len(block)
            if n_det >= 20000 and done >= mark * n_det:  # 큰 실행만 진행을 알림 (전체 크기에서는 몇십 분)
                print(f"  같은 균열 묶기: 겹침 세기 {done:,}/{n_det:,}개 ({time.time() - t0:.0f}초, 스레드 {workers}개)", flush=True)
                mark += 0.1
    out = []
    for k in range(len(tols)):
        rowptr = np.concatenate([[0], np.cumsum(n_row[k])])
        out.append((rowptr, np.concatenate(cols_l[k]) if cols_l[k] else np.zeros(0, np.int32),
                    np.concatenate(vals_l[k]) if vals_l[k] else np.zeros(0)))
        cols_l[k], vals_l[k] = None, None  # 이어 붙인 뒤 조각은 바로 버림
    return out


def linearity(p):
    """점들이 한 줄로 놓인 정도: 첫 주성분이 차지하는 분산 비율 (곧은 선 1, 판처럼 퍼지면 0.5 안팎)."""
    p = np.asarray(p, float)
    if len(p) < 3:
        return 1.0
    c = p[:: max(1, len(p) // 5000)] - p.mean(0)
    s = np.linalg.svd(c, full_matrices=False)[1] ** 2
    return float(s[0] / max(s.sum(), 1e-12))


def merge_duplicates(dets, tol_m, min_overlap, max_angle=30.0, min_mutual=0.5, attach_tol=0.05, attach=0.5, attach_lin=0.8,
                     dedup=0.3, threads=0):
    """다른 사진에서 같은 균열을 하나로 묶음 (세 단계, 3 은 dedup_by_rep).
    1 같은 균열: 검출 i 의 min_overlap 이상이 다른 사진 검출 j 와 tol_m 안에서 같은 방향으로 겹치고, j 쪽에서도 min_mutual
      이상이 i 와 겹치면 묶음 (overlap_fractions).
    2 일부만 찍힌 균열 붙이기 (attach > 0): 1의 무리 G 의 점 중 attach 이상을 다른 무리 H 하나가 attach_tol 안에서 같은 방향으로
      덮고, H 가 G 보다 길고 선 모양(linearity >= attach_lin)이면 G 를 H 에 붙임. 붙는 쪽은 한 곳에만 붙고 다리가 되지 않아서
      무리끼리 줄줄이 이어지지 않는다. 판처럼 퍼진 무리(여러 균열·이음이 이어진 그물 모양 검출)에는 붙이지 않는다.
    11/10 전에는 방향·양쪽 조건 없이 i 쪽 겹침(5 cm 안 30 %)만 봐서, 짧은 균열이 거푸집 이음선에 닿기만 해도 묶였다
    -> P2 에서 사진 속 조각 18,200개(P2 검출의 79 %)가 3D 균열 하나(길이 14.8 m)로 이어졌음.
    예전 방식: tol_m=0.05, min_overlap=0.3, max_angle=90, min_mutual=0, attach=0, dedup=0."""
    fr = overlap_fractions(dets, [tol_m, attach_tol] if attach > 0 else [tol_m], max_angle, threads)
    # 1 묶는 조건에 걸릴 수 있는 짝만 사전으로 (비율이 두 기준 중 작은 쪽 이상인 것 - 나머지는 조건을 못 채우므로 결과가 같음)
    rowptr, cols, vals = fr[0]
    thr = min(min_overlap, min_mutual) if min_mutual > 0 else min_overlap
    at = np.flatnonzero(vals >= thr)
    ri = np.searchsorted(rowptr, at, side="right") - 1  # 그 짝이 속한 검출 i
    frac = dict(zip(zip(ri.tolist(), cols[at].tolist()), vals[at].tolist()))
    uf = UF(len(dets))
    for (i, j), f in frac.items():
        if f >= min_overlap and (min_mutual <= 0 or frac.get((j, i), 0.0) >= min_mutual):
            uf.union(i, j)
    del frac, at, ri
    core = defaultdict(list)
    for i in range(len(dets)):
        core[uf.find(i)].append(i)
    core = list(core.values())
    if attach > 0:
        lptr, lcols, lvals = fr[1]
        gid = np.empty(len(dets), int)
        for k, g in enumerate(core):
            gid[g] = k
        n_pts = np.array([len(d["pts3d"]) for d in dets])
        L = np.array([d["length_m"] for d in dets])
        glen = np.array([L[g].max() for g in core])
        glin = np.array([linearity(np.vstack([dets[i]["pts3d"] for i in g])) for g in core])
        # 검출 i 마다 {다른 무리: 그 무리 검출 하나가 i 를 덮는 최대 비율} 을 구해 무리끼리의 덮는 양으로 더함
        # (검출 번호 오름차순으로 더함 - 예전 사전 방식과 더하는 차례가 같아 값이 글자까지 같음)
        cov = defaultdict(lambda: defaultdict(float))
        for i in range(len(dets)):
            a, b = lptr[i], lptr[i + 1]
            if a == b:
                continue
            gj = gid[lcols[a:b]]
            other = gj != gid[i]
            if not other.any():
                continue
            ug, inv = np.unique(gj[other], return_inverse=True)
            top = np.zeros(len(ug))
            np.maximum.at(top, inv, lvals[a:b][other])
            row = cov[gid[i]]
            for h, f in zip(ug.tolist(), top.tolist()):
                row[h] += n_pts[i] * f
        guf = UF(len(core))
        for g, d in cov.items():
            cands = [(c, h) for h, c in d.items() if glin[h] >= attach_lin and glen[h] > glen[g]]
            if cands:
                c, h = max(cands)
                if c / n_pts[core[g]].sum() >= attach:
                    guf.union(g, h)
        merged = defaultdict(list)
        for k, g in enumerate(core):
            merged[guf.find(k)].extend(g)
        core = list(merged.values())
    if dedup > 0:
        core = dedup_by_rep(dets, core, tol_m, max_angle, dedup, attach_lin)
    return core


def dedup_by_rep(dets, groups, tol_m, max_angle, share, min_lin):
    """3 같은 균열이 둘로 남은 것 정리: 무리마다 대표 선(가장 긴 검출의 3D 점)을 보고, 짧은 쪽 대표 선의 share 이상이 더 긴
    선 모양(linearity >= min_lin) 대표 선과 tol_m 안에서 같은 방향으로 겹치면 긴 쪽에 붙임 (짧은 쪽 -> 긴 쪽 한 곳, 다리 없음)."""
    reps = [max(g, key=lambda i: dets[i]["length_m"]) for g in groups]
    rp = [np.asarray(dets[r]["pts3d"], float) for r in reps]
    rl = np.array([dets[r]["length_m"] for r in reps])
    rd = [local_dirs(p) for p in rp]
    rlin = np.array([linearity(p) for p in rp])
    allp, alld = np.vstack(rp), np.vstack(rd)
    own = np.concatenate([np.full(len(p), k) for k, p in enumerate(rp)])
    tree = cKDTree(allp)
    cmin = math.cos(math.radians(max_angle)) if max_angle < 90 else -1.0
    uf = UF(len(groups))
    for g in range(len(groups)):
        hits = tree.query_ball_point(rp[g], tol_m)
        lens = np.fromiter(map(len, hits), int, count=len(hits))
        if not lens.sum():
            continue
        cols = np.concatenate([np.asarray(h, np.int64) for h in hits])
        rows = np.repeat(np.arange(len(rp[g])), lens)
        k = own[cols]
        keep = (k != g) & (rl[k] > rl[g]) & (rlin[k] >= min_lin)
        cos = np.abs(np.einsum("ij,ij->i", rd[g][rows], alld[cols]))
        keep &= np.isnan(cos) | (cos >= cmin)
        if not keep.any():
            continue
        key = np.unique(rows[keep] * len(groups) + k[keep])
        kk, cnt = np.unique(key % len(groups), return_counts=True)
        best = int(np.argmax(cnt))
        if cnt[best] / len(rp[g]) >= share:
            uf.union(g, int(kk[best]))
    out = defaultdict(list)
    for k, g in enumerate(groups):
        out[uf.find(k)].extend(g)
    return list(out.values())


# ---------------------------------------------------------------- 메인
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cracks_json")
    ap.add_argument("odm_project")
    ap.add_argument("--step", type=int, default=6, help="스켈레톤 픽셀 샘플 간격")
    ap.add_argument("--max-depth", type=float, default=12.0, help="이보다 먼 교차점은 무시(m) - 구조물 뒤 지형/배경 차단")
    ap.add_argument("--depth-jump", type=float, default=0.15,
                    help="검출 하나 안에서 깊이가 이만큼(m) 넘게 벌어지면 다른 면으로 보고 점이 많은 쪽만 씀 (0 = 예전처럼 모두 씀)")
    ap.add_argument("--no-obs-check", action="store_true",
                    help="사진이 실제로 본 SfM 점으로 메쉬 구멍을 확인하지 않음 (11/17 10시 전 방식). 덩어리별로 세운 모델에서만 됨")
    ap.add_argument("--obs-radius", type=float, default=400, help="사진이 본 점 확인: 검출 근처로 보는 거리(px)")
    ap.add_argument("--obs-gap", type=float, default=0.3,
                    help="사진이 본 점 확인: 메쉬에 닿은 곳이 근처 점들보다 이만큼(m) 넘게 뒤면 구멍으로 빠진 것으로 봄")
    ap.add_argument("--obs-min", type=int, default=4, help="사진이 본 점 확인: 근처 점이 이만큼은 있어야 판정")
    ap.add_argument("--obs-k", type=int, default=8, help="사진이 본 점 확인: 판정에 쓰는 가장 가까운 점 수 (긴 검출은 표본 8개에 하나씩 더)")
    # 11/10 바꾼 기본값 (예전 방식: --merge-tol 0.05 --merge-overlap 0.3 --merge-angle 90 --merge-mutual 0 --merge-attach 0).
    # 같은 균열의 사진끼리 3D 거리는 중앙값 0.8 cm, 75 % 1.9 cm (P2 실측). 사람 판정(검수 4회 515개)으로 견줘 보면
    # 같은 검수 회차의 '균열'과 '아님'이 한 3D 균열에 함께 붙는 곳 P2 2 -> 0, S1 2 -> 1, '균열' 판정은 모두 이어짐,
    # 판정 하나가 3D 균열 여러 개로 나뉘는 비율 P2 3 -> 8 %, S1 8 -> 11 %. 가장 큰 3D 균열 P2 18,200 -> 546 조각.
    # 시험 스크립트: %TEMP%\claude_crit_test\merge_compare10.py, merge_compare11.py, merge_eval_human.py (README '3D 통합')
    ap.add_argument("--merge-tol", type=float, default=0.03, help="같은 균열로 묶는 거리(m)")
    ap.add_argument("--merge-overlap", type=float, default=0.5, help="같은 균열로 묶는 겹침 비율")
    ap.add_argument("--merge-angle", type=float, default=30.0,
                    help="겹치는 자리의 균열 방향이 이 각도(도) 안에서 같아야 겹침으로 셈 (90 = 방향 안 봄, 11/10 전 방식)")
    ap.add_argument("--merge-mutual", type=float, default=0.5,
                    help="상대 검출 쪽에서도 이 비율 이상 겹쳐야 묶음 (0 = 한쪽만 봄, 11/10 전 방식)")
    ap.add_argument("--merge-attach", type=float, default=0.5,
                    help="일부만 찍힌 균열: 무리의 이 비율 이상을 더 긴 선 모양 균열 하나가 덮으면 거기에 붙임 (0 = 안 붙임)")
    ap.add_argument("--merge-attach-tol", type=float, default=0.05, help="붙일 때 덮는지 보는 거리(m)")
    ap.add_argument("--merge-attach-lin", type=float, default=0.8,
                    help="붙는 곳이 될 수 있는 선 모양 정도 (첫 주성분 분산 비율, 판처럼 퍼진 그물에는 안 붙임)")
    ap.add_argument("--merge-dedup", type=float, default=0.3,
                    help="마지막 정리: 짧은 균열의 대표 선이 이 비율 이상 더 긴 선 모양 균열과 겹치면 붙임 (0 = 안 함)")
    ap.add_argument("--merge-threads", type=int, default=0,
                    help="같은 균열 묶기에 쓸 스레드 수 (0 = 논리 프로세서의 절반, 최대 6). 몇 개를 쓰든 결과는 같음")
    ap.add_argument("--width-rule", choices=list(WIDTH_RULES), default="all",
                    help="여러 사진의 추정 폭을 하나로: all = 모든 사진 중앙값 (기본), perp = 수직 20° 안 사진 우선 (11/17 교수님 제안), "
                         "cos = 수직에 가까울수록 무겁게. 전체 사진 네 부재에서 perp 는 값이 13~51 %, cos 는 3~8 % 더 흔들렸다 (README)")
    ap.add_argument("--side-px", type=float, default=25, help="윤곽·모서리 검사: 중심선 양옆 몇 px 지점을 볼지")
    ap.add_argument("--edge-jump", type=float, default=0.3, help="윤곽·모서리 검사: 양옆 깊이가 이만큼(m) 튀면 경계")
    ap.add_argument("--no-orient", action="store_true", help="면 판정에 사진 기반 연직·방위 보정을 쓰지 않음 (예전 방식)")
    ap.add_argument("--yaw-offset", type=float, default=0,
                    help="기록된 카메라 방위에 더할 각도 (현장 확인 결과 동서남북이 반대면 180)")
    ap.add_argument("--georef", default="auto",
                    help="측량 태그 보정 파일 (tag_georef.py --save 가 만든 runs\\<부재>\\태그보정.json). auto = 있으면 적용, none = 안 함")
    ap.add_argument("--photos", default=None,
                    help="사진 폴더 (기본: 탐지 결과에 적힌 폴더). 탐지 뒤에 사진 폴더를 옮겼으면 지금 위치 - 면 방위(짐벌 기록)를 사진에서 읽음")
    args = ap.parse_args()

    # 탐지 결과는 사진 한 장씩 읽는다 (cracks_io): 사진 1,500장이면 1.5 GB 라 통째로 읽으면 메모리 약 29 GB (2026-11-17)
    data = cracks_io.load(args.cracks_json)
    elem = data["summary"]["부재코드"]
    import paths
    photo_dir = args.photos or paths.photo_dir(data["summary"].get("사진폴더"))  # 데이터 폴더가 옮겨졌으면 지금 위치
    if photo_dir and not Path(photo_dir).is_dir():
        print(f"주의: 사진 폴더가 없습니다 ({photo_dir}) - 면 방위를 사진의 짐벌 기록으로 맞추지 못합니다. --photos 로 지금 위치를 주세요")
    out = Path(args.cracks_json).parent / "3d"
    out.mkdir(exist_ok=True)
    # 측량 태그 보정 (2026-11-15): 축척은 사진별 픽셀 크기(길이·폭)에, 방위·이동은 지도 좌표에. 3D 모델 안 좌표는 그대로
    import tag_georef
    gpath = None if args.georef == "none" else \
        (Path(args.cracks_json).resolve().parent.parent / "태그보정.json" if args.georef == "auto" else Path(args.georef))
    georef = tag_georef.load(gpath)
    gscale = float(georef["scale"]) if georef else 1.0
    if georef:
        print(f"측량 태그 보정 적용: {gpath} (축척 x{gscale:.4f}, 방위 {georef.get('yaw_deg', 0):+.2f}°, "
              f"이동 {np.round(georef['shift'], 2).tolist()} m)")

    rec, mesh, offset, epsg = load_odm(args.odm_project)
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
    tri_normals = np.asarray(mesh.triangle_normals)
    cams = rec["cameras"]
    print(f"정합된 사진 {len(rec['shots'])}장, 메쉬 삼각형 {len(mesh.triangles):,}개, EPSG {epsg}")
    reverse = bool(data["photos"] and data["photos"][0].get("rotated_180"))
    aligned_model = None
    if (Path(args.odm_project) / "piece_align.json").exists():
        # 덩어리별로 세운 모델 (piece_align.py, 2026-11-17): 덩어리마다 연직·방위(·측량 태그)에 이미 맞춰 한 좌표계로 모은 것이라
        # 여기서 모델 전체를 다시 돌리지 않는다 (전체를 한 번에 돌리면 태그에 맞춘 덩어리의 지도 위치가 수십 cm 어긋남)
        pa = json.load(open(Path(args.odm_project) / "piece_align.json", encoding="utf-8"))
        aligned_model = pa.get("pieces", [])
        Rf, orient_note = np.eye(3), ("덩어리별로 세운 모델 - 연직·방위 보정을 덩어리마다 이미 적용 (piece_align: 덩어리 "
                                      + ", ".join(f"{p.get('photos')}장" + (" 태그" if p.get("tags") else " 나침반") for p in pa.get("pieces", [])) + ")")
        if args.yaw_offset:
            print(f"주의: 덩어리별로 세운 모델에는 --yaw-offset {args.yaw_offset:g} 을 쓰지 않습니다 (방위는 piece_align 이 정함)")
    else:
        Rf, orient_note = (None, "보정 안 함 (--no-orient)") if args.no_orient else \
            orientation_fix(rec, photo_dir, reverse, args.yaw_offset)
    print("면 판정 방향:", orient_note)
    Rf = np.eye(3) if Rf is None else Rf
    # 덩어리가 여럿인 세운 모델: 사진마다 그 사진이 속한 덩어리의 메쉬에만 광선을 쏨 (piece_scenes 의 설명). 한 덩어리 모델은 {} 라 예전 그대로
    scenes = piece_scenes(mesh, tri_normals, aligned_model) if aligned_model else {}
    if scenes:
        print(f"덩어리가 {len(scenes)}개인 모델: 사진마다 자기 덩어리의 메쉬에만 광선을 쏨 (덩어리끼리 어긋나 겹친 곳에서 남의 덩어리 면에 닿지 않게)")

    # 사진이 실제로 본 SfM 점 (덩어리별로 세운 모델만): 메쉬 구멍으로 빠진 검출을 가려냄 (load_observations 위의 설명)
    obs_all, obs_note = (None, "안 함 (--no-obs-check)") if args.no_obs_check else load_observations(args.odm_project, rec)
    print("사진이 본 SfM 점으로 메쉬 구멍 확인:", obs_note)
    obs_stat = {"확인": 0, "맞음": 0, "구멍": 0, "안닿음": 0, "경계": 0, "모름": 0, "배경": 0}

    dets, missing = [], 0
    off_surface = [0, 0]  # 다른 면에 닿은 점을 뺀 검출 수, 뺀 점 수
    for ph in data["photos"]:
        shot = rec["shots"].get(ph["photo"])
        if shot is None:
            missing += 1
            continue
        S = Shot(shot, cams[shot["camera"]])
        W, H = S.size
        sc_ph, tn_ph = scenes.get(shot.get("piece"), (scene, tri_normals))  # 이 사진의 덩어리 메쉬 (덩어리가 하나면 전체 메쉬)
        opx, odep = obs_all.get(ph["photo"], (None, None)) if obs_all else (None, None)
        otree = cKDTree(opx) if opx is not None and len(opx) >= args.obs_min else None
        for c in ph["cracks"]:
            px = order_points(np.array(c["skeleton_px"], float))[::args.step]
            if len(px) < 2:
                continue
            if ph["rotated_180"]:  # 측정은 180° 돌린 사진 기준, ODM 은 원본 기준
                px = np.column_stack([W - 1 - px[:, 0], H - 1 - px[:, 1]])
            d = S.rays(px)
            r = np.hstack([np.repeat(S.center[None], len(d), 0), d]).astype(np.float32)
            ans = sc_ph.cast_rays(o3d.core.Tensor(r))
            t = ans["t_hit"].numpy()
            ok = np.isfinite(t) & (t < args.max_depth)
            if ok.sum() < 2 and otree is None:
                continue
            n_hit = int(ok.sum())
            if n_hit >= 2:
                ok = same_surface(t, ok, args.depth_jump)  # 다른 면(메쉬 구멍 뒤·배경)에 닿은 점은 뺌
                if ok.sum() < n_hit:
                    off_surface[0] += 1
                    off_surface[1] += n_hit - int(ok.sum())
            hit = ok.sum() >= 2  # 메쉬에 놓을 수 있음
            placed = None
            if otree is not None:
                kind, placed = check_with_obs(S, px, t, ok, opx, odep, otree, args.obs_radius, args.obs_gap, args.obs_min, args.obs_k,
                                              args.max_depth)
                if kind is not None:
                    obs_stat["확인"] += 1
                    obs_stat[kind] += 1
            if placed is not None:
                ok = placed["valid"]
                t = placed["t"]
                p3 = S.center + d[ok] * t[ok, None]
                edge = False
                n_mean = placed["normal"]
            elif not hit:
                continue
            else:
                p3 = S.center + d[ok] * t[ok, None]
                # 윤곽·모서리 검사: 중심선 양옆 side_px 지점으로도 광선을 쏴서, 한쪽이 메쉬를 빗나가거나(하늘·배경)
                # 깊이가 크게 튀면(다른 면) 구조물 경계를 균열로 잡은 것으로 봄
                q = np.flatnonzero(ok)[np.linspace(0, ok.sum() - 1, min(8, int(ok.sum()))).astype(int)]
                tang = np.gradient(px, axis=0)[q]
                nrm = np.column_stack([-tang[:, 1], tang[:, 0]]) / (np.linalg.norm(tang, axis=1, keepdims=True) + 1e-9)
                side = np.vstack([px[q] + args.side_px * nrm, px[q] - args.side_px * nrm])
                ds = S.rays(side)
                ts = sc_ph.cast_rays(o3d.core.Tensor(np.hstack([np.repeat(S.center[None], len(ds), 0), ds]).astype(np.float32)))["t_hit"].numpy()
                jump = ~np.isfinite(ts) | (np.abs(ts - np.tile(t[q], 2)) > args.edge_jump)
                edge = bool((jump[:len(q)] | jump[len(q):]).mean() > 0.5)
                n = tn_ph[ans["primitive_ids"].numpy()[ok]]
                n_mean = n.mean(0)
                # 법선이 카메라 쪽을 보도록
                if np.dot(n_mean, S.center - p3.mean(0)) < 0:
                    n_mean = -n_mean
            depth = float(np.median(t[ok])) * gscale  # 측량 태그 보정 축척 (없으면 1)
            gsd = depth * 1000 / S.K[0, 0]  # mm/px = 거리(mm) / 보정된 초점거리(px)
            k = gsd / ph["gsd_mm"]  # 1단계(5m 가정) 대비 환산 배율
            # 밝기 기반 추정 폭: 이 사진의 실제 픽셀 크기로 단면 창(±2 mm)을 골라 mm 로 (crack_width.py)
            west, west_max = cw.est_mm(c.get("wcurve"), gsd, c["width_max_mm"] / ph["gsd_mm"])
            dets.append({
                "photo": ph["photo"], "src_id": c["id"], "status": c["status"],
                "pts3d": p3, "normal": n_mean / (np.linalg.norm(n_mean) + 1e-9),
                "depth_m": depth, "gsd_mm": gsd,
                "length_m": c["length_px"] * gsd / 1000,
                "width_max_mm": c["width_max_mm"] * k, "width_avg_mm": c["width_avg_mm"] * k,
                "width_est_mm": west, "width_est_max_mm": west_max,
                "type": c["type"], "conf": c["conf"], "dark_ratio": c["dark_ratio"], "edge": edge,
                "p_crack": c.get("p_crack"), "by_obs": placed is not None,
                "view_deg": view_angle_deg(n_mean, S.center, p3),  # 이 사진이 면을 얼마나 비스듬히 봤나 (폭 고르기 --width-rule)
            })
    print(f"3D 투영 성공 {len(dets)}개 (정합 안 된 사진 {missing}장)")
    if obs_all:
        print(f"   사진이 본 점과 견준 검출 {obs_stat['확인']}개: 구멍으로 빠져 뒤쪽 면에 닿은 {obs_stat['구멍']}개와 메쉬에 안 닿은 {obs_stat['안닿음']}개를 "
              f"사진이 본 점들의 면에 다시 놓음 (그대로 둔 것: 맞음 {obs_stat['맞음']}, 앞쪽 면 끝 너머 {obs_stat['경계']}, 판정 못 함 {obs_stat['모름']}, "
              f"메쉬에 안 닿은 배경 {obs_stat['배경']})")

    groups = merge_duplicates(dets, args.merge_tol, args.merge_overlap, args.merge_angle, args.merge_mutual,
                              args.merge_attach_tol, args.merge_attach, args.merge_attach_lin, args.merge_dedup, args.merge_threads)
    big = max(groups, key=len) if groups else []
    print(f"3D 통합: 무리 {len(groups)}개, 가장 큰 무리 사진 속 조각 {len(big)}개")
    axis, conc = wall_axis([Rf @ d["normal"] for d in dets])
    if axis is not None and conc >= 0.5:
        walls = sorted(f"{face_of(np.array([math.sin(axis + k * math.pi / 2), math.cos(axis + k * math.pi / 2), 0]))}"
                       f"({(math.degrees(axis) + k * 90) % 360:.0f}°)" for k in range(4))
        orient_note += f", 벽 방향 {', '.join(walls)}"
    else:
        axis = None
        orient_note += f", 벽 방향을 못 찾아 8방위 칸으로 나눔 (집중도 {conc:.2f})"
    print("면 이름:", orient_note)
    finals = []
    for g in groups:
        mem = [dets[i] for i in g]
        rep = max(mem, key=lambda m: m["length_m"])  # 가장 길게 잡힌 것을 대표로
        normal = np.mean([m["normal"] for m in mem], 0)
        edge = np.mean([m["edge"] for m in mem]) >= 0.5  # 여러 사진에서 대부분 경계로 보이면
        finals.append({
            "rep": rep, "members": mem, "face": face_of(Rf @ normal, axis), "edge": bool(edge),
            "status": "균열" if any(m["status"] == "균열" for m in mem) and not edge else "검토필요",
            "width_max_mm": float(np.median([m["width_max_mm"] for m in mem])),
            "width_avg_mm": float(np.median([m["width_avg_mm"] for m in mem])),
            # 추정 폭은 사진 한 장 값이 ±25~30 % 흩어져서 이 균열을 본 사진들의 중앙값 (--width-rule 로 수직 사진 우선을 고를 수 있음)
            "width_est_mm": pick_width([m["width_est_mm"] for m in mem], [m["view_deg"] for m in mem], args.width_rule),
            "width_est_max_mm": pick_width([m["width_est_max_mm"] for m in mem], [m["view_deg"] for m in mem], args.width_rule),
            "zc": float((rep["pts3d"] @ Rf.T)[:, 2].mean()),  # 번호 순서(위->아래)도 보정된 연직 기준
        })

    # 면별, 위에서 아래로, 왼쪽에서 오른쪽으로 번호
    finals.sort(key=lambda f: (FACES.index(f["face"]), -f["zc"], f["rep"]["pts3d"][:, 0].mean()))
    counter = defaultdict(int)
    rows, geoms, viewer = [], [], []
    center = camera_center(rec)
    gmat = tag_georef.georef_matrix(georef)  # 지도 좌표(UTM) 태그 보정 (없으면 단위 행렬)
    for f in finals:
        counter[f["face"]] += 1
        fid = f"{elem}-{f['face']}-C{counter[f['face']]:03d}"
        r = f["rep"]
        photos = sorted({m["photo"][-8:-4] for m in f["members"]})
        rows.append({
            "id": fid, "status": f["status"], "element": f"{elem}-{f['face']}", "photo": r["photo"],
            "src_id": r["src_id"], "length_m": r["length_m"], "width_max_mm": f["width_max_mm"], "width_avg_mm": f["width_avg_mm"],
            "width_est_mm": f["width_est_mm"], "width_est_max_mm": f["width_est_max_mm"],
            "width_class": width_class(f["width_est_max_mm"] if f["width_est_max_mm"] is not None else f["width_max_mm"]),
            "type": r["type"], "angle_deg": "",
            "conf": max(m["conf"] for m in f["members"]), "dark_ratio": r["dark_ratio"],
            "p_crack": max((m["p_crack"] for m in f["members"] if m.get("p_crack") is not None), default=None),
            "gsd_mm": r["gsd_mm"],
            "bbox_str": f"{len(photos)}장: " + ", ".join(photos),
        })
        geoms.append(tag_georef.apply(gmat, map_points(r["pts3d"], Rf, center) + offset))
        viewer.append({"id": fid, "status": f["status"], "face": f["face"], "length_m": round(r["length_m"], 3),
                       "width_max_mm": round(f["width_max_mm"], 2), "photos": len(photos),
                       "width_est_mm": None if f["width_est_mm"] is None else round(f["width_est_mm"], 3),
                       "width_est_max_mm": None if f["width_est_max_mm"] is None else round(f["width_est_max_mm"], 3),
                       "photo": r["photo"], "src_id": r["src_id"],
                       "pts": np.round(r["pts3d"], 4).tolist(),
                       # 묶인 사진별 2D 균열: 다시 분석해도 사람 판정을 사진 위치로 이어받게 (critical.human)
                       "members": [[m["photo"], m["src_id"]] for m in f["members"]],
                       # 사진별로 잰 폭 (members 와 같은 순서): [그 사진의 실제 픽셀 크기 mm, 추정 폭, 추정 최대폭, 픽셀 최대폭]
                       # - 같은 균열을 사진마다 잰 값이 얼마나 맞는지 확인용 (tests/multiview_consistency.py)
                       "member_widths": [[round(m["gsd_mm"], 4), rnd(m["width_est_mm"], 4), rnd(m["width_est_max_mm"], 4),
                                          round(m["width_max_mm"], 3)] for m in f["members"]],
                       # 사진별 보는 각 (도, 0 = 면을 정면으로, members 와 같은 순서) - 폭을 수직 사진 우선으로 다시 고를 때 (11/17)
                       "member_view_deg": [round(m["view_deg"], 1) for m in f["members"]]})

    cols = [c if c[1] != "bbox_str" else ("검출 사진", "bbox_str", 40) for c in COLUMNS if c[1] != "angle_deg"]
    cols = [c if c[1] != "photo" else ("대표 사진", "photo", 30) for c in cols]
    import crack_pipeline
    crack_pipeline.COLUMNS = cols
    summary = {
        "부재코드": elem,
        "사진 탐지 수(중복 포함)": len(dets),
        "3D 통합 균열 수": len(finals),
        "3D 통합 기준": f"다른 사진 검출의 {args.merge_overlap:g} 이상이 {args.merge_tol * 100:g} cm 안에서 겹치고"
                     + (f" 방향이 {args.merge_angle:g}° 안에서 같으며" if args.merge_angle < 90 else "")
                     + (f" 상대 쪽도 {args.merge_mutual:g} 이상 겹칠 때 묶음" if args.merge_mutual > 0 else " 묶음 (한쪽만 봄)")
                     + (f", 그 무리의 {args.merge_attach:g} 이상을 더 긴 선 모양 균열 하나가 {args.merge_attach_tol * 100:g} cm 안에서"
                        f" 같은 방향으로 덮으면 거기에 붙임" if args.merge_attach > 0 else "")
                     + (f", 대표 선이 {args.merge_dedup:g} 이상 더 긴 선 모양 균열과 겹치면 붙임" if args.merge_dedup > 0 else "")
                     + f" (가장 큰 균열 = 사진 속 조각 {max((len(f['members']) for f in finals), default=0)}개)",
        "  - 균열": sum(1 for f in finals if f["status"] == "균열"),
        "  - 검토필요": sum(1 for f in finals if f["status"] != "균열"),
        "면별 개수": ", ".join(f"{k}:{v}" for k, v in counter.items()),
        "총 균열 길이(m)": round(sum(r["length_m"] for r in rows), 2),
        "추정 폭을 잰 균열": f"{sum(1 for r in rows if r['width_est_mm'] is not None)}/{len(rows)}",
        "추정 최대폭(mm, 가장 큰 값)": round(max((r["width_est_max_mm"] for r in rows if r["width_est_max_mm"] is not None),
                                         default=0), 2),
        "추정 폭": f"밝기 기반(픽셀보다 가는 폭까지, crack_width.py): 사진마다 실제 거리로 ±{cw.A_MM:g} mm 단면을 재고 "
                f"{WIDTH_RULES[args.width_rule]}. 균열 속 밝기를 주변의 {cw.RHO:g} 로 가정 - 가는 균열은 실제가 약간 더 가늘 수 있음",
        "촬영거리(중앙값, m)": round(float(np.median([d["depth_m"] for d in dets])), 2) if dets else None,
        "면 판정 방향": orient_note,
        "윤곽·모서리 의심(검토필요로)": sum(1 for f in finals if f["edge"]),
        "다른 면에 닿은 점을 뺀 검출": (f"{off_surface[0]}개 (뺀 점 {off_surface[1]}개) - 한 검출 안에서 깊이가 {args.depth_jump:g} m 넘게 벌어지면 "
                              "점이 많은 쪽 면만 씀 (메쉬 구멍 뒤·배경에 닿은 광선)") if args.depth_jump > 0 else "안 함 (--depth-jump 0)",
        "사진이 본 점으로 메쉬 구멍 확인": obs_summary(obs_all, obs_note, obs_stat, groups, dets, args),
        **({"덩어리별 메쉬": f"덩어리가 {len(scenes)}개인 모델이라 사진마다 자기 덩어리의 메쉬에만 광선을 쏨 (덩어리끼리 수 m 어긋나 겹친 곳에서 "
                         "남의 덩어리 면에 닿지 않게). 같은 균열이 두 덩어리 사진에 찍혔으면 하나로 묶이지 않고 따로 나올 수 있음"} if scenes else {}),
        "주의": "프로토타입 근사값. 축척은 드론 GPS(단독측위) 기준이라 수 % 오차 가능. 지도 좌표는 모델 기울기를 "
                "바로잡았지만 위치 자체는 드론 GPS 기준이라 수 m 오차 (GCP·PPK 로 개선).",
    }
    if georef:
        summary["측량 태그 보정"] = (f"축척 x{gscale:.4f}" + (f" (±{georef['scale_sigma'] * 100:.0f} %)" if georef.get("scale_sigma") else "")
                               + f", 방위 {georef.get('yaw_deg', 0):+.2f}°, 이동 {np.round(georef['shift'], 2).tolist()} m, "
                               f"태그 {len(georef.get('tags', []))}개 ({', '.join(t['survey'] for t in georef.get('tags', []))}), "
                               f"잔차 RMS {georef.get('rms_m', 0):.3f} m")
        summary["주의"] = ("프로토타입 근사값. 축척·위치는 측량한 QR 태그에 맞춤(태그보정.json) - 태그가 적으면 축척은 거친 값.")
    if aligned_model:
        # 덩어리별로 세운 모델 (11/17): 축척·위치를 덩어리마다 무엇으로 정했는지 (자세한 것은 확인필요.txt 의 [덩어리 위치]·[축척(...)])
        summary["덩어리별 세움"] = "; ".join(
            f"사진 {p.get('photos')}장: 축척 = {str(p.get('scale_from', '?')).split(' (')[0]}, "
            f"위치 = {('측량 태그' + (' 1개' if len(p['tags']) == 1 else '')) if p.get('tags') else '사진 GPS(없으면 임의)'}"
            for p in aligned_model)
        # (11/17 15시) 예전 문장은 '태그가 있는 덩어리는 축척·위치가 측량 좌표 기준'이라고 했는데, 태그가 1개뿐이면 축척은 QR 무늬 크기나
        # 상대 고도로 정한 것이라 틀린 말이 된다 (S1 전체) - 근거가 덩어리마다 다르다는 것과 근거별 정확도만 적는다
        summary["주의"] = ("프로토타입 근사값. 3D 모델은 덩어리별로 세운 것(piece_align.py)이라 축척·위치의 근거가 덩어리마다 다름 ('덩어리별 세움' 줄): "
                         "축척은 측량 태그(2개 이상) > QR 무늬 크기(±3~5 %) > 드론 상대 고도(±5 % 쯤), 위치는 측량 태그 또는 사진 GPS(수 m).")
    write_excel(rows, out / f"{elem}_3d_균열목록.xlsx", summary)
    # 면 판정에 쓴 회전(메쉬 좌표 -> 연직·북 기준)과 벽 방향: 외관조사망도(make_elevation.py)가 같은 기준으로 펼치도록 저장
    orient = {"R": np.round(Rf, 8).tolist(), "wall_axis_deg": None if axis is None else round(math.degrees(axis) % 90, 2),
              "yaw_offset": args.yaw_offset, "map_center": np.round(center, 4).tolist(), "map_fixed": True}
    if georef:  # 지도 좌표·외관조사망도·3D 보기가 같은 보정을 쓰게 (tag_georef.georef_matrix)
        orient["georef"] = {k: georef[k] for k in ("scale", "yaw_deg", "pivot_utm", "shift", "rms_m", "scale_sigma", "scale_source", "made")
                            if k in georef}
    json.dump({"summary": summary, "cracks": viewer, "orient": orient},
              open(out / f"{elem}_cracks_3d.json", "w", encoding="utf-8"), ensure_ascii=False)

    try:
        import geopandas as gpd
        from shapely.geometry import LineString
        gdf = gpd.GeoDataFrame(
            [{k: v for k, v in r.items() if k != "bbox_str"} | {"dup_photos": r["bbox_str"]} for r in rows],
            geometry=[LineString(g) for g in geoms], crs=f"EPSG:{epsg}" if epsg else None)
        gdf.to_file(out / f"{elem}_cracks_3d.gpkg", layer="cracks", driver="GPKG")
    except Exception as e:  # GPKG 는 부가 출력
        print("GPKG 저장 실패:", e)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
