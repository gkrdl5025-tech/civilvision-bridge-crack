r"""
덩어리별로 세운 3D 모델 만들기 (2026-11-16)

  python piece_align.py <OpenSfM 폴더> <사진 폴더> <만들 모델 폴더> [--qr <QR검출.csv>] [--map "Br-7=T12,Br-8=T11"] [--min-photos 30]

왜: 다리 밑 사진은 OpenSfM 이 한 덩어리로 잇지 못하고 부분 모델(덩어리)을 여러 개 만든다 - 교각의 반대쪽 면을 찍은 사진끼리는
  겹치는 곳이 없다 (후천교 P2 하행: 1,087장 + 446장, 두 묶음 사이에 맞은 점 0개). ODM 은 덩어리마다 사진 GPS(오차 수십 m)에
  3D 로 맞춰서 기울기·축척이 제각각인 '휜' 모델을 만든다 (odm_check.py, odm_scale_check.py).

무엇을: 덩어리마다 사진에서 직접 세운 뒤 한 좌표계(UTM)로 모은다.
  연직  = 사진 가로축들이 놓인 평면의 법선 (짐벌이 좌우 기울기 0 을 유지)          <- project_to_3d.orientation_fix
  방위  = 기록된 카메라 방위 (기체 기수 + 짐벌)                                    <- project_to_3d.orientation_fix
  축척  = 모델 속 카메라 높이와 드론 상대 고도(XMP RelativeAltitude)의 기울기. 같은 비행의 사진 짝만 써서 이륙점 차이를 피한다.
          측량 태그가 3개 이상이고 4 m 넘게 벌어져 있으면 태그 사이 거리로 구한 축척을 쓴다 (고도 기준은 비교용으로 남김)
  높이  = 상대 고도 + 비행별 이륙점 높이. 태그가 있는 덩어리에서 이륙점 높이를 구해 같은 비행의 다른 덩어리에도 쓴다 (없으면 GPS 고도)
  위치  = 측량 태그(있으면), 없으면 사진 GPS 와 모델 카메라 위치 차이의 중앙값
  메쉬  = 세운 SfM 점으로 만든다 (Poisson, 점에서 먼 면은 지움). 고밀도 점군·그래픽카드가 필요 없다.

결과: 기존 3D 단계가 그대로 읽는 ODM 프로젝트 모양
  opensfm/reconstruction.json (모든 덩어리의 사진 자세, 점은 뺌), opensfm/reports/ (덩어리 구성), odm_meshing/odm_mesh.ply,
  odm_texturing/odm_textured_model_geo.obj (뷰어용, 점 색), odm_georeferencing/coords.txt, images (원본 사진 폴더로 연결),
  piece_align.json (덩어리별 세움 기록), sparse_points.ply (세운 SfM 점)
  -> python bridgecrack.py <사진폴더> --bridge <약어> --element <부재> --odm-project <만든 모델 폴더>   (ODM 단계는 '이미 완료')

한계: 덩어리끼리는 사진으로 이어진 것이 아니라서 서로의 수평 위치는 태그나 GPS 만큼만 맞는다 (GPS 뿐이면 수 m).
  각 덩어리 안의 길이·폭·면 방향은 그것과 무관하다. 입력은 OpenSfM 이 만든 그대로의 reconstruction.json (덩어리별 목록) 이어야 한다
  - ODM 이 합쳐 버린 파일(목록 길이 1)이면 덩어리를 가를 수 없어 그대로 한 덩어리로 다룬다.
"""
import argparse
import ast
import csv
import json
import math
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
XMP = re.compile(r'drone-dji:(\w+)="([^"]*)"')
MIN_PAIR_M = 0.5          # 축척: 고도 차가 이보다 큰 사진 짝만
TAG_SCALE_MIN_M = 4.0     # 태그로 축척·방위를 풀 최소 벌어짐
MIN_ALT_RANGE_M = 2.0     # 상대 고도로 축척을 정하려면 덩어리 사진들의 고도가 이만큼은 달라야 함 (5~95 % 범위)
MAX_CAM_DIST_M = 12.0     # 메쉬: 가장 가까운 카메라에서 이보다 먼 SfM 점은 배경으로 보고 뺌 (3D 단계의 --max-depth 와 같음)


def log(msg):
    print(msg, flush=True)


def read_meta(path):
    try:
        d = dict(XMP.findall(open(path, "rb").read(150000).decode("latin1")))
    except OSError:
        d = {}
    g = lambda k: float(d[k]) if d.get(k) not in (None, "") else float("nan")
    lon = g("GpsLongitude")
    if math.isnan(lon):
        lon = g("GpsLongtitude")
    return {"rel": g("RelativeAltitude"), "abs": g("AbsoluteAltitude"), "lat": g("GpsLatitude"), "lon": lon,
            "rev": d.get("CamReverse") == "1"}


def _tsec(name):
    """사진 이름(DJI_<날짜시각>_<번호>)의 촬영 시각을 초로 (날짜 + 시각). 이름 모양이 다르면 0."""
    m = re.match(r".*?_(\d{8})(\d{2})(\d{2})(\d{2})_", name)
    return (int(m.group(1)) * 86400 + int(m.group(2)) * 3600 + int(m.group(3)) * 60 + int(m.group(4))) if m else 0


def flight_ids(names):
    """사진 이름(DJI_<날짜시각>_<번호>) -> 비행 번호. 시각순으로 놓고 번호가 줄어들면 새 비행 (이륙점이 달라 상대 고도 기준이 다름)."""
    def key(n):
        m = re.match(r".*?_(\d{14})_(\d+)", n)
        return (m.group(1), int(m.group(2))) if m else (n, 0)
    out, fid, last = {}, 0, -1
    for n in sorted(names, key=lambda n: key(n)[0]):
        k = key(n)[1]
        if k < last:
            fid += 1
        last = k
        out[n] = fid
    return out


LOCAL_PAIR_S = (60, 120, 300, 600)  # 고도 축척에 쓰는 사진 짝의 촬영 시각 차 한도(초): 짝이 MIN_LOCAL_PAIRS 개 이상 나오는 가장 짧은 것
MIN_LOCAL_PAIRS = 500


def alt_ratios(z, alt, fl, t, tmax=None, idx=None):
    """(모델 높이 차) / (상대 고도 차) - 같은 비행 안의 사진 짝, |고도 차| > MIN_PAIR_M, 촬영 시각 차가 tmax 초 안 (None = 제한 없음).
    idx 를 주면 그 사진들 안에서만. 비행이 다른 사진끼리는 짝짓지 않는다 (상대 고도의 기준인 이륙점이 다름)."""
    z, alt, fl, t = np.asarray(z, float), np.asarray(alt, float), np.asarray(fl), np.asarray(t, float)
    idx = np.arange(len(z)) if idx is None else np.asarray(idx)
    out = []
    for f in sorted(set(fl[idx].tolist())):
        k = idx[(fl[idx] == f) & np.isfinite(alt[idx])]
        if len(k) < 2:
            continue
        i, j = np.triu_indices(len(k), 1)
        da = alt[k[j]] - alt[k[i]]
        ok = np.abs(da) > MIN_PAIR_M
        if tmax is not None:
            ok &= np.abs(t[k[j]] - t[k[i]]) <= tmax
        out.append((z[k[j]] - z[k[i]])[ok] / da[ok])
    return np.concatenate(out) if out else np.zeros(0)


def alt_slope(z, alt, fl, t):
    """고도계 기준 기울기 = (모델 높이 차) / (상대 고도 차) 의 중앙값 -> (기울기, 쓴 짝 수, 시각 차 한도 초 또는 None = 전체 짝).
    2026-11-17: 드론 고도계는 시간이 지나며 흐른다 (후천교 S1: 30분에 1.3 m, P2 교량: 20분에 0.2 m). 고도 범위가 좁은 부재에서는 그 흐름이
    고도 차와 비슷해서, 모든 짝을 쓰면 축척이 크게 틀린다 - S1 은 24 % 크게(x4.20 ↔ 가까운 짝 x3.38, QR 무늬 크기 x3.28), P2 교량은 14 % 작게
    (x3.66 ↔ 가까운 짝 x4.13, 측량 태그 x4.27). 촬영 시각이 가까운 짝만 쓰면 측량 태그 기준과 P2 하행 0.5 %·P2 상행 1 %·P2 교량 3 % 차.
    그래서 짝이 MIN_LOCAL_PAIRS 개 이상 나오는 가장 짧은 시각 차 한도(LOCAL_PAIR_S)를 쓴다. 사진 이름에 시각이 없으면(_tsec = 0) 전체 짝과 같다."""
    for tmax in LOCAL_PAIR_S:
        r = alt_ratios(z, alt, fl, t, tmax)
        if len(r) >= MIN_LOCAL_PAIRS:
            return float(np.median(r)), len(r), tmax
    r = alt_ratios(z, alt, fl, t)
    return (float(np.median(r)) if len(r) else float("nan")), len(r), None


def scale_windows(names, z, alt, fl, win=100):
    """덩어리 안에서 축척이 구간마다 같은지 (2026-11-17): 촬영 순서로 win 장씩(절반씩 겹쳐) 창을 옮기며 모델 속 카메라 높이 차 /
    드론 상대 고도 차의 중앙값을 내고, 덩어리 전체 값(alt_slope)에 대한 비로 돌려준다. 굳은 모델이면 모든 창이 1 근처.
    names 촬영 순서로 정렬된 사진 이름, z 모델 높이(연직 좌표), alt 상대 고도, fl 비행 번호.
    짝은 덩어리 전체 값과 같은 규칙으로 고른다: 같은 비행 안, 촬영 시각 차가 한도 안 (고도계의 느린 흐름과, 비행이 바뀔 때의 이륙점 차이가
    끼어들지 않게 - 11/17 13시 전에는 창 안의 모든 짝을 써서 S1 에서 비행이 바뀌는 창이 1.95 배로 나왔다).
    반환 {slope, pair_s, ratio_min, ratio_max, windows: [{t0, t1, flights, ratio, pairs, spread}]} (spread = 창 안 높이 흩어짐 중앙값, z 단위)"""
    z, alt, fl = np.asarray(z, float), np.asarray(alt, float), np.asarray(fl)
    t = np.array([_tsec(n) for n in names], float)

    def clock(n):
        m = re.match(r".*?_\d{8}(\d{4})\d{2}_\d+", n)
        return m.group(1) if m else n[-12:-4]

    tot, n_tot, tmax = alt_slope(z, alt, fl, t)
    if not (n_tot >= 20 and np.isfinite(tot) and tot != 0):
        return {"slope": None, "pair_s": tmax, "ratio_min": None, "ratio_max": None, "windows": []}
    wins = []
    for a in range(0, max(len(names) - win // 2, 1), win // 2):
        idx = np.arange(a, min(a + win, len(names)))
        idx = idx[np.isfinite(alt[idx])]
        if len(idx) < 20:
            continue
        rr = alt_ratios(z, alt, fl, t, tmax, idx)
        s, n = (float(np.median(rr)), len(rr)) if len(rr) >= 20 else (float("nan"), len(rr))
        r = z[idx] - (s if np.isfinite(s) else tot) * alt[idx]
        wins.append({"t0": clock(names[idx[0]]), "t1": clock(names[idx[-1]]), "flights": sorted({int(f) for f in fl[idx]}),
                     "ratio": None if not np.isfinite(s) else round(s / tot, 4), "pairs": n,
                     "spread": round(float(np.median(np.abs(r - np.median(r)))), 4)})
    good = [w["ratio"] for w in wins if w["ratio"] is not None and w["pairs"] >= 200]
    return {"slope": tot, "pair_s": tmax, "ratio_min": min(good, default=None), "ratio_max": max(good, default=None), "windows": wins}


def triangulate(rays):
    """[(카메라 위치, 방향)] -> (가장 가까운 점, 남은 광선 수, 광선에서 벗어난 거리 중앙값). 튀는 광선은 뺀다."""
    keep = list(range(len(rays)))
    X, dist = None, np.zeros(1)
    for _ in range(4):
        A, b = np.zeros((3, 3)), np.zeros(3)
        for q in keep:
            c, d = rays[q]
            M = np.eye(3) - np.outer(d, d)
            A += M
            b += M @ c
        X = np.linalg.solve(A, b)
        dist = np.array([np.linalg.norm((X - rays[q][0]) - ((X - rays[q][0]) @ rays[q][1]) * rays[q][1]) for q in keep])
        lim = max(3 * np.median(dist), 1e-6)
        if (dist <= lim).all() or len(keep) <= 3:
            break
        keep = [q for q, dd in zip(keep, dist) if dd <= lim]
    return X, len(keep), float(np.median(dist))


def fit_tags(O, Q):
    """세운 좌표(동·북·위, 모델 축척) O 와 측량 좌표 Q 사이: 연직은 그대로 두고 축척 k, 연직축 회전 th(rad), 잔차."""
    o, q = O - O.mean(0), Q - Q.mean(0)
    ho, hq = o[:, 0] + 1j * o[:, 1], q[:, 0] + 1j * q[:, 1]
    A = (np.conj(ho) * hq).sum()
    B, D = float((o[:, 2] * q[:, 2]).sum()), float((np.abs(ho) ** 2 + o[:, 2] ** 2).sum())
    k, th = (abs(A) + B) / D, math.atan2(A.imag, A.real)
    h = k * np.exp(1j * th) * ho
    res = np.linalg.norm(np.column_stack([h.real, h.imag, k * o[:, 2]]) - q, axis=1)
    return float(k), float(th), res


def rot_z(th):
    return np.array([[math.cos(th), -math.sin(th), 0], [math.sin(th), math.cos(th), 0], [0, 0, 1.0]])


def reference_lonlat(lons, lats, tag_ll, has_qr):
    """세움의 기준 위치(경도, 위도)를 고른다 -> (lon0, lat0, 사진 GPS 를 버릴지, 적어 둘 글 또는 None). UTM 구역이 이 위치로 정해진다.
    보통은 사진 GPS 의 중앙값. 사진 GPS 를 못 믿는 경우 (11/17, 후천교 P2 교량): 611장 가운데 GPS 가 적힌 3장의 값이 위도 18°·경도 61° 였다.
    그대로 쓰면 UTM 41 구역이 잡히고, 그 구역으로 옮긴 측량 좌표는 길이가 1.4배쯤 늘어나 태그 잔차가 530 cm 로 나온다 (모델은 멀쩡했음 -
    태그 사이 9.34 m 가 0.03 % 로 맞았다). 그래서 이 부재 사진에서 측량 태그를 찾았는데(has_qr) 사진 GPS 가 태그 자리(tag_ll)에서 0.5° 넘게
    떨어져 있거나 GPS 가 적힌 사진이 몇 장뿐(5장·2 % 미만)이면 측량 태그 파일의 가운데를 쓴다. 멀리 떨어진 GPS 는 아예 버리게 한다."""
    lons, lats = np.asarray(lons, float), np.asarray(lats, float)
    good = np.isfinite(lons) & (np.abs(lons) > 1) & (np.abs(lats) > 1)
    if good.any():
        lon0, lat0 = float(np.median(lons[good])), float(np.median(lats[good]))
        few = int(good.sum()) < max(5, 0.02 * len(good))
        far = tag_ll is not None and max(abs(lon0 - tag_ll[0]), abs(lat0 - tag_ll[1])) > 0.5
        if tag_ll is not None and has_qr and (far or few):
            return (float(tag_ll[0]), float(tag_ll[1]), bool(far),
                    f"사진 GPS(적힌 사진 {int(good.sum())}/{len(good)}장, 중앙값 {lat0:.5f}, {lon0:.5f})를 믿을 수 없어 "
                    f"({'측량 태그 자리와 0.5° 넘게 다름' if far else '적힌 사진이 너무 적음'}) 측량 태그 파일의 가운데"
                    f"({tag_ll[1]:.6f}, {tag_ll[0]:.6f})를 기준 위치로 씀")
        return lon0, lat0, False, None
    if tag_ll is not None:  # GPS 가 하나도 없는 사진 묶음(다리 밑)
        return float(tag_ll[0]), float(tag_ll[1]), False, f"사진에 GPS 가 없어 측량 태그 파일의 가운데({tag_ll[1]:.6f}, {tag_ll[0]:.6f})를 기준 위치로 씀"
    return 0.0, 0.0, False, "사진에 GPS 가 없고 측량 태그 파일도 없어 지도 위치는 임의 (0, 0) - 길이·폭·면 방향과는 무관"


def pick_scale_source(s_alt, s_size, alt_range):
    """측량 태그로 축척을 못 푼 덩어리의 축척 근거를 고른다 -> ("alt" 또는 "size", 적어 둘 글 또는 None) (2026-11-17 13시).
    - 상대 고도만 있으면 고도, QR 무늬 크기만 있으면 크기. 고도 범위가 MIN_ALT_RANGE_M 보다 좁으면 크기 (고도 차가 고도계 잡음과 비슷함).
    - 둘 다 있고 고도 범위도 충분하면: 5 % 안에서 맞을 때 QR 무늬 크기를 쓴다. 고도계는 가까운 짝만 써도 측량 태그 기준보다 0.5~3 % 작게 읽고
      (후천교 세 모델), QR 무늬 크기 기준은 측량 태그와 0.3~1.2 % 로 맞았기 때문. 5 % 넘게 다르면 넣어 준 태그 크기가 틀렸거나 모델이 틀어진
      것이라 고도를 쓰고 그 사실을 적는다 (S1 의 Br-6 는 인쇄 크기를 확인받지 못해 교각 태그와 같은 68.5 mm 로 가정 - 고도 기준과 3 % 차로 맞음)."""
    if s_alt is None or s_size is None:
        return ("alt" if s_alt is not None else "size"), None
    if alt_range < MIN_ALT_RANGE_M:
        return "size", None
    d = s_size / s_alt - 1
    if abs(d) <= 0.05:
        return "size", f"상대 고도 기준과 {d * 100:+.1f} % 차"
    return "alt", f"QR 무늬 크기 기준(x{s_size:.4f})은 상대 고도 기준과 {d * 100:+.1f} % 달라 쓰지 않음 - 넣어 준 태그 크기가 틀렸거나 모델이 틀어졌을 수 있음"


def two_tag_check(kf, s_size, s_alt, alt_range):
    """측량 태그 2개로 푼 축척 kf 를 써도 되는지 -> (쓸지, 적어 둘 글) (11/17, 후천교 P2 교량).
    태그 2개는 축척·방위가 딱 풀려 남는 것이 없으니, 대응이 틀려도(태그 번호가 바뀌었어도) 잔차로는 모른다. 그래서 다른 근거로 구한 축척
    (QR 무늬 크기 s_size, 고도 범위가 충분할 때의 상대 고도 s_alt)과 5 % 안에서 맞을 때만 쓴다.
    P2 교량: 태그 사이 9.34 m 가 QR 무늬 크기 기준 축척과 수평 0.03 %·전체 0.3 % 차, 나침반 방위와는 2° 차."""
    others = [("QR 무늬 크기", s_size), ("상대 고도", s_alt if alt_range >= MIN_ALT_RANGE_M else None)]
    agree = [(nm, kf / v - 1) for nm, v in others if v and abs(kf / v - 1) < 0.05]
    if agree:
        return True, "; ".join(f"{nm} 기준과 {d * 100:+.1f} % 차" for nm, d in agree)
    return False, ("다른 근거(QR 무늬 크기·상대 고도)의 축척과 5 % 안에서 맞지 않아 쓰지 않음: "
                   + ", ".join(f"{nm} " + ("없음" if not v else f"{(kf / v - 1) * 100:+.1f} %") for nm, v in others))


def sparse_mesh(P, colors, cams, depth, max_gap):
    """세운 SfM 점 -> 메쉬. 법선은 가장 가까운 카메라 쪽을 보게 하고, Poisson 으로 면을 만든 뒤 점에서 max_gap 보다 먼 면은 지운다."""
    import open3d as o3d
    from scipy.spatial import cKDTree
    ct = cKDTree(cams)
    d, _ = ct.query(P)
    keep = d < MAX_CAM_DIST_M
    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(P[keep])
    pcd.colors = o3d.utility.Vector3dVector(np.clip(colors[keep], 0, 255) / 255.0)
    pcd, _ = pcd.remove_statistical_outlier(nb_neighbors=20, std_ratio=2.5)
    pts = np.asarray(pcd.points)
    pcd.estimate_normals(o3d.geometry.KDTreeSearchParamHybrid(radius=0.3, max_nn=30))
    n = np.asarray(pcd.normals)
    _, i = ct.query(pts)
    flip = np.einsum("ij,ij->i", n, cams[i] - pts) < 0
    n[flip] *= -1
    pcd.normals = o3d.utility.Vector3dVector(n)
    mesh, _ = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(pcd, depth=depth, scale=1.1, linear_fit=False)
    pt = cKDTree(pts)
    dv, iv = pt.query(np.asarray(mesh.vertices))
    mesh.vertex_colors = o3d.utility.Vector3dVector(np.asarray(pcd.colors)[iv])
    mesh.remove_vertices_by_mask(dv > max_gap)
    mesh.remove_degenerate_triangles()
    mesh.remove_unreferenced_vertices()
    mesh.compute_vertex_normals()
    return mesh, pcd


def observations(sfm, odm=r"C:\ODM"):
    """SfM 폴더의 관측 목록 (어느 사진이 어느 점을 실제로 봤는지): {shots, shot, track, xy} (npz). 없으면 ODM 의 파이썬으로
    tracks.csv(이진 형식)에서 뽑아 <sfm>\\observations.npz 로 만들어 둔다 (tools\\dump_tracks.py). 못 만들면 None."""
    sfm = Path(sfm)
    out, tracks = sfm / "observations.npz", sfm / "tracks.csv"
    if not tracks.exists():
        return None
    if not out.exists() or out.stat().st_mtime < tracks.stat().st_mtime:
        # 한글 경로를 피하려고 스크립트를 SfM 폴더에 복사해서 실행 (ODM 환경 설정은 opensfm 실행 때와 같음)
        (sfm / "_dump_tracks.py").write_text((HERE / "tools" / "dump_tracks.py").read_text(encoding="utf-8"), encoding="utf-8")
        bat = sfm / "_dump_tracks.bat"
        bat.write_text("@echo off\r\nset ODM_NONINTERACTIVE=1\r\n"
                       f"call {odm}\\win32env.bat\r\n"
                       f"set PATH=%PATH%;{odm}\\SuperBuild\\install\\bin\r\n"
                       f"set PYTHONPATH=%PYTHONPATH%;{odm}\\SuperBuild\\install\\lib\\python3.12\\dist-packages;"
                       f"{odm}\\SuperBuild\\install\\lib\\python3\\dist-packages;{odm}\\SuperBuild\\install\\bin\\opensfm\r\n"
                       'python "%~dp0_dump_tracks.py" "%~dp0tracks.csv" "%~dp0observations.npz"\r\n', encoding="ascii")
        r = subprocess.run(["cmd", "/c", str(bat)], capture_output=True, text=True, errors="replace")
        if not out.exists():
            log(f"관측 목록을 못 만듦 (메쉬를 관측으로 깎지 않음): {(r.stdout + r.stderr).strip()[-300:]}")
            return None
    return np.load(out, allow_pickle=False)


def observation_rays(obs, point_ids, names):
    """관측 목록에서 이 덩어리의 (점 번호, 카메라 번호) 짝: point_ids = 덩어리의 점 id 차례, names = 덩어리의 사진 이름 차례."""
    if obs is None or obs["track"].dtype.kind not in "iu":
        return np.zeros(0, int), np.zeros(0, int)
    try:
        pid = np.array([int(t) for t in point_ids], np.int64)
    except ValueError:
        return np.zeros(0, int), np.zeros(0, int)
    cam_of = np.full(len(obs["shots"]), -1, int)
    idx = {n: k for k, n in enumerate(names)}
    for k, n in enumerate(obs["shots"].tolist()):
        cam_of[k] = idx.get(n, -1)
    order = np.argsort(pid)
    pos = np.searchsorted(pid[order], obs["track"])
    pos[pos >= len(pid)] = 0
    hit = (pid[order][pos] == obs["track"]) & (cam_of[obs["shot"]] >= 0)
    return order[pos[hit]], cam_of[obs["shot"][hit]]


def ray_errors(mesh, P, C, ray_pt, ray_cam):
    """관측 광선(카메라 -> 그 카메라가 본 점)이 메쉬에 처음 닿는 거리 - 점까지 거리 (m), 닿은 삼각형 번호. 안 닿으면 inf / -1."""
    import open3d as o3d
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
    v = P[ray_pt] - C[ray_cam]
    d = np.linalg.norm(v, axis=1)
    ans = scene.cast_rays(o3d.core.Tensor(np.hstack([C[ray_cam], v / d[:, None]]).astype(np.float32)))
    t = ans["t_hit"].numpy().astype(float)
    tri = ans["primitive_ids"].numpy().astype(np.int64)
    tri[~np.isfinite(t)] = -1
    return t - d, tri, d


def carve(mesh, P, C, ray_pt, ray_cam, tol_m=0.10, tol_rel=0.03, rounds=4, vox=0.10, min_block=3, ratio=2.0, min_piece=300):
    """관측으로 깎기 (2026-11-17): 카메라가 어떤 점을 실제로 봤다면 그 광선은 점에 닿기 전에 면에 막히면 안 된다.
    광선이 점보다 앞에서(허용 = 10 cm 와 거리의 3 % 중 큰 값) 면에 막히면 그 자리에 '막음' 표, 점 자리에서 닿으면 '받침' 표를 준다.
    표는 삼각형 하나가 아니라 10 cm 칸(vox)으로 모은다 - 삼각형은 작아서 하나에 광선이 한두 개뿐이라 잘못된 점 몇 개에 참 면이 깎일 수 있다.
    참 면의 칸에는 받침이 많고(그 면의 점들), 뜬 조각의 칸에는 막음이 많다(뒤에 있는 참 면으로 가는 광선들).
    막음이 min_block 표 이상이고 받침의 ratio 배보다 많은 칸의 삼각형을 지운다. 지우면 뒤의 뜬 면이 드러나므로 몇 번 되풀이하고,
    끝에 떨어져 남은 작은 조각(삼각형 min_piece 개 미만)도 지운다.
    SfM 점 메쉬에는 잘못 삼각측량된 점들이 만든 뜬 조각이 있다 (후천교 P2 하행: 태그 Br-7 로 가는 광선의 33 % 가 앞 78 cm 까지에서 막힘).
    반환: (지운 삼각형 수, 마지막 오차 통계 dict)"""
    def key(x):
        q = np.floor(x / vox).astype(np.int64)
        return (q[:, 0] + (1 << 20)) | ((q[:, 1] + (1 << 20)) << 21) | ((q[:, 2] + (1 << 20)) << 42)

    n0 = len(mesh.triangles)
    stat = {}
    for k in range(rounds + 1):
        err, tri, d = ray_errors(mesh, P, C, ray_pt, ray_cam)
        tol = np.maximum(tol_m, tol_rel * d)
        hit = tri >= 0
        block = hit & (err < -tol)
        stat = {"rays": int(len(err)), "hit": round(float(hit.mean()), 4) if len(err) else 0.0,
                "blocked": round(float(block.mean()), 4) if len(err) else 0.0,
                "err_med_cm": round(float(np.median(np.abs(err[hit])) * 100), 2) if hit.any() else None,
                "err_p90_cm": round(float(np.percentile(np.abs(err[hit]), 90) * 100), 2) if hit.any() else None,
                "over10cm": round(float(np.mean(np.abs(err[hit]) > 0.10)), 4) if hit.any() else None}
        if k == rounds or not block.any():
            break
        v = P[ray_pt] - C[ray_cam]
        X = C[ray_cam] + v * (np.where(hit, err + d, 0.0) / d)[:, None]   # 광선이 면에 닿은 자리 (닿은 광선만 의미 있음)
        kb, nb = np.unique(key(X[block]), return_counts=True)
        sup = hit & (np.abs(err) <= tol)
        ks, ns = np.unique(key(X[sup]), return_counts=True)
        pos = np.searchsorted(ks, kb)
        pos[pos >= len(ks)] = 0
        ns_b = np.where(ks[pos] == kb, ns[pos], 0) if len(ks) else np.zeros(len(kb), int)
        bad_keys = kb[(nb >= min_block) & (nb > ratio * ns_b)]
        if not len(bad_keys):
            break
        V, T = np.asarray(mesh.vertices), np.asarray(mesh.triangles)
        bad = np.isin(key(V[T].mean(1)), bad_keys)
        if not bad.any():
            break
        mesh.remove_triangles_by_mask(bad)
        mesh.remove_unreferenced_vertices()
    if min_piece and len(mesh.triangles):
        cl, cnt, _ = mesh.cluster_connected_triangles()
        small = np.asarray(cnt)[np.asarray(cl)] < min_piece
        if small.any():
            mesh.remove_triangles_by_mask(small)
            mesh.remove_unreferenced_vertices()
    return n0 - len(mesh.triangles), stat


def write_laz(mesh, offset, epsg, out, odm=r"C:\ODM", n=2_000_000):
    """지도 좌표 점군 (QGIS 3D 보기 make_qgis_3d.py 가 읽는 odm_georeferencing\\odm_georeferenced_model.laz): 메쉬에서 점을 고르게 뽑아
    UTM 좌표로 저장. ODM 에 들어 있는 PDAL 로 PLY -> LAZ (색은 16비트로). 한글 경로를 피하려고 만들 폴더 안에서 처리."""
    import open3d as o3d
    geo = Path(out) / "odm_georeferencing"
    pc = mesh.sample_points_uniformly(number_of_points=n)
    pc.points = o3d.utility.Vector3dVector(np.asarray(pc.points) + np.asarray(offset, float))
    ply, pj, bat, laz = geo / "_points_utm.ply", geo / "_to_laz.json", geo / "_to_laz.bat", geo / "odm_georeferenced_model.laz"
    o3d.io.write_point_cloud(str(ply), pc)
    json.dump([{"type": "readers.ply", "filename": str(ply)},
               {"type": "filters.assign", "value": ["Red = Red * 256", "Green = Green * 256", "Blue = Blue * 256"]},
               {"type": "writers.las", "filename": str(laz), "a_srs": str(epsg), "compression": "laszip", "minor_version": 4, "dataformat_id": 7,
                "scale_x": 0.001, "scale_y": 0.001, "scale_z": 0.001, "offset_x": "auto", "offset_y": "auto", "offset_z": "auto"}], open(pj, "w"))
    bat.write_text("@echo off\r\nset ODM_NONINTERACTIVE=1\r\n" f"call {odm}\\win32env.bat\r\n"
                   f"set PATH=%PATH%;{odm}\\SuperBuild\\install\\bin\r\n" 'pdal pipeline "%~dp0_to_laz.json"\r\n', encoding="ascii")
    r = subprocess.run(["cmd", "/c", str(bat)], capture_output=True, text=True, errors="replace")
    ok = laz.exists() and laz.stat().st_size > 1000
    for f in (ply, pj, bat):
        f.unlink(missing_ok=True)
    if not ok:
        raise RuntimeError((r.stdout + r.stderr).strip()[-300:] or "PDAL 이 LAZ 를 만들지 못함")
    return laz


def mesh_check(mesh, pts, cams, n=20000, seed=0):
    """SfM 점으로 가는 광선이 메쉬에 닿는 거리와 실제 점까지 거리의 차이 (메쉬가 점들을 얼마나 잘 따르는지)."""
    import open3d as o3d
    from scipy.spatial import cKDTree
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(pts), min(n, len(pts)), replace=False)
    p = pts[idx]
    _, i = cKDTree(cams).query(p)
    c = cams[i]
    v = p - c
    r = np.linalg.norm(v, axis=1)
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
    t = scene.cast_rays(o3d.core.Tensor(np.hstack([c, v / r[:, None]]).astype(np.float32)))["t_hit"].numpy()
    hit = np.isfinite(t)
    err = np.abs(t[hit] - r[hit])
    return {"hit": float(hit.mean()), "err_med_cm": float(np.median(err) * 100) if hit.any() else None,
            "err_p90_cm": float(np.percentile(err, 90) * 100) if hit.any() else None}


def main():
    ap = argparse.ArgumentParser(description="덩어리별로 세운 3D 모델 만들기 (기존 3D 단계가 읽는 ODM 프로젝트 모양)")
    ap.add_argument("sfm", type=Path, help="OpenSfM 폴더 (reconstruction.json 이 덩어리별 목록으로 들어 있는 곳)")
    ap.add_argument("images", type=Path, help="사진 폴더 (XMP 의 상대 고도·방위·GPS 를 읽음)")
    ap.add_argument("out", type=Path, help="만들 모델 폴더 (한글·공백 없는 경로 권장, 예: C:\\odm_projects\\pieces\\hc_p2_sb)")
    ap.add_argument("--qr", type=Path, default=None, help="QR 검출 CSV (qr_gcp.py find 결과) - 주면 측량 태그로 위치(·축척)를 맞춤")
    ap.add_argument("--tags", type=Path, default=HERE / "docs" / "QR태그_측량성과_T01-T12.csv", help="측량 좌표 CSV (tag,N,E,Z - EPSG:5187)")
    ap.add_argument("--map", default="", help='QR 글자 -> 측량 태그 (예: "Br-7=T12,Br-8=T11,Br-9=T10"). 없으면 --map-file')
    ap.add_argument("--map-file", type=Path, default=HERE / "docs" / "QR태그_Br번호_대응_1116.csv", help="대응표 CSV (열 qr, T_사진기준)")
    ap.add_argument("--tags-epsg", default="EPSG:5187")
    ap.add_argument("--min-photos", type=int, default=30, help="이보다 작은 덩어리는 버림")
    ap.add_argument("--tag-size-mm", default="", help='QR 무늬 한 변 길이 (예: "68.5" 또는 "Br-6=87,default=68.5") - 주면 상대 고도로 축척을 못 정하는 '
                    "덩어리(일정한 높이로만 찍음)의 축척을 태그 크기로 정함. 후천교 교각 태그는 측량 좌표 기준 68~69 mm (11/17)")
    ap.add_argument("--poisson-depth", type=int, default=10)
    ap.add_argument("--max-gap", type=float, default=0.2, help="메쉬: SfM 점에서 이보다 먼 면은 지움 (m)")
    ap.add_argument("--no-mesh", action="store_true", help="세움 기록만 계산 (파일을 만들지 않음)")
    ap.add_argument("--no-carve", action="store_true", help="메쉬를 관측으로 깎지 않음 (11/17 전 방식)")
    ap.add_argument("--odm", default=r"C:\ODM", help="OpenDroneMap 설치 폴더 (관측 목록을 뽑을 때 그 안의 OpenSfM 을 씀)")
    a = ap.parse_args()

    sys.path.insert(0, str(HERE))
    import project_to_3d as P3
    from pyproj import Transformer

    recs = sorted(json.load(open(a.sfm / "reconstruction.json", encoding="utf-8")), key=lambda r: -len(r["shots"]))
    log(f"덩어리 {len(recs)}개: 사진 {[len(r['shots']) for r in recs]}장")
    all_names = sorted(p.name for p in a.images.iterdir() if p.suffix.lower() in (".jpg", ".jpeg"))
    flights = flight_ids(all_names)
    meta = {n: read_meta(a.images / n) for r in recs for n in r["shots"]}
    lons = np.array([m["lon"] for m in meta.values()])
    lats = np.array([m["lat"] for m in meta.values()])
    tag_ll = None  # 측량 태그 파일의 가운데 (경도, 위도)
    if a.tags.exists():
        rows = list(csv.DictReader(open(a.tags, encoding="utf-8-sig")))
        tag_ll = Transformer.from_crs(a.tags_epsg, "EPSG:4326", always_xy=True).transform(
            float(np.mean([float(r["E"]) for r in rows])), float(np.mean([float(r["N"]) for r in rows])))
    lon0, lat0, drop_gps, why = reference_lonlat(lons, lats, tag_ll, bool(a.qr))
    if why:
        log(why)
    if drop_gps:  # 멀리 떨어진(엉터리) 사진 GPS 는 덩어리 위치를 정하는 데도 쓰지 않음
        for m in meta.values():
            m["lon"] = m["lat"] = float("nan")
    zone = int((lon0 + 180) // 6) + 1
    utm = f"EPSG:{(32600 if lat0 >= 0 else 32700) + zone}"
    to_utm = Transformer.from_crs("EPSG:4326", utm, always_xy=True)

    # 측량 태그와 대응
    mapping = dict(kv.split("=") for kv in a.map.split(",") if "=" in kv)
    if not mapping and a.qr and a.map_file.exists():
        mapping = {r["qr"]: r["T_사진기준"] for r in csv.DictReader(open(a.map_file, encoding="utf-8-sig"))}
    survey = {}
    if a.qr and a.tags.exists():
        tr = Transformer.from_crs(a.tags_epsg, utm, always_xy=True)
        for r in csv.DictReader(open(a.tags, encoding="utf-8-sig")):
            e, n = tr.transform(float(r["E"]), float(r["N"]))
            survey[r["tag"]] = np.array([e, n, float(r["Z"])])
    qr_rows = [r for r in csv.DictReader(open(a.qr, encoding="utf-8-sig")) if r["tag"] != "?"] if a.qr else []
    sizes = {}  # QR 무늬 한 변 길이(mm): 태그 이름별 또는 default
    for kv in str(a.tag_size_mm).split(","):
        if "=" in kv:
            sizes[kv.split("=")[0].strip()] = float(kv.split("=")[1])
        elif kv.strip():
            sizes["default"] = float(kv)

    pieces = []
    for k, rec in enumerate(recs):
        names = sorted(rec["shots"])
        if len(names) < a.min_photos:
            log(f"덩어리 {k}: 사진 {len(names)}장 - {a.min_photos}장보다 적어 버림")
            continue
        reverse = sum(meta[n]["rev"] for n in names) > len(names) / 2
        R, note = P3.orientation_fix(rec, a.images, reverse, 0.0)
        if R is None:
            log(f"덩어리 {k}: 사진 {len(names)}장 - 세울 수 없어 버림 ({note})")
            continue
        shots = {n: P3.Shot(rec["shots"][n], rec["cameras"][rec["shots"][n]["camera"]]) for n in names}
        C = np.array([shots[n].center for n in names])
        O = C @ R.T
        alt = np.array([meta[n]["rel"] for n in names])
        fl = np.array([flights.get(n, 0) for n in names])
        # 고도계 기준 축척: 촬영 시각이 가까운 사진 짝으로 (alt_slope 의 설명 - 고도계가 시간이 지나며 흐르기 때문)
        slope_alt, n_pairs, pair_s = alt_slope(O[:, 2], alt, fl, [_tsec(n) for n in names])
        s_alt = float(1 / slope_alt) if n_pairs >= 30 and slope_alt > 0 else None
        fin = alt[np.isfinite(alt)]
        alt_range = float(np.percentile(fin, 95) - np.percentile(fin, 5)) if len(fin) else 0.0
        # QR 무늬 크기로 구한 축척 (--tag-size-mm, 11/17): 태그의 네 모서리를 이 덩어리 사진의 광선으로 삼각측량해 변 길이(모델 단위)를 잼.
        # 일정한 높이로만 찍어 상대 고도로 축척을 정할 수 없는 덩어리(후천교 P2 교량: 고도 11.8~13.2 m)에 쓴다
        s_size, size_tags = None, {}
        if sizes:
            cor = {}
            for r in qr_rows:
                if r["photo"] in shots and r.get("corners"):
                    cor.setdefault(r["tag"].strip().split()[-1], []).append(r)
            for tag, rr in sorted(cor.items()):
                mm = sizes.get(tag, sizes.get("default"))
                if mm and len(rr) >= 3:
                    cs = [np.array(ast.literal_eval(r["corners"]), float) for r in rr]
                    X4 = [triangulate([(shots[r["photo"]].center, shots[r["photo"]].rays(c[q][None])[0]) for r, c in zip(rr, cs)])[0] for q in range(4)]
                    side = float(np.mean([np.linalg.norm(X4[q] - X4[(q + 1) % 4]) for q in range(4)]))
                    if side > 0:
                        size_tags[tag] = {"photos": len(rr), "size_mm": mm, "scale": mm / 1000 / side}
            if size_tags:
                s_size = float(np.average([v["scale"] for v in size_tags.values()], weights=[v["photos"] for v in size_tags.values()]))
        if s_alt is None and s_size is None:
            log(f"덩어리 {k}: 사진 {len(names)}장 - 축척을 정할 수 없어 버림 (상대 고도 짝 {n_pairs}개"
                + (f", 기울기 {slope_alt:.3f}" if n_pairs else "") + f", 고도 범위 {alt_range:.1f} m; QR 무늬 크기로도 못 구함)")
            continue
        src, size_note = pick_scale_source(s_alt, s_size, alt_range)
        p = {"k": k, "names": names, "rec": rec, "R": R, "note": note, "s_alt": s_alt, "s_size": s_size, "size_tags": size_tags,
             "s": s_alt if src == "alt" else s_size, "src": src, "alt_range_m": alt_range, "yaw_fix": 0.0, "fl": fl, "alt": alt,
             "C": C, "tags": {}, "tag_fit": None, "size_note": size_note, "alt_pairs": (n_pairs, pair_s)}
        # 측량 태그: 이 덩어리 사진의 광선으로 삼각측량
        rays = {}
        for r in qr_rows:
            if r["photo"] in shots:
                key = next((q for q in mapping if r["tag"].strip().endswith(q.strip())), None)
                if key and mapping[key] in survey:
                    S = shots[r["photo"]]
                    rays.setdefault(key, []).append((S.center, S.rays(np.array([[float(r["x"]), float(r["y"])]]))[0], r["photo"]))
        for key, rr in sorted(rays.items()):
            if len(rr) >= 3:
                X, used, miss = triangulate([(c, d) for c, d, _ in rr])
                # 시각 묶음별 일치 (11/17): 촬영 시각이 4분 넘게 떨어진 사진 묶음마다 따로 삼각측량한 점이 전체 점에서 얼마나 떨어지는지.
                # 모델이 시간대 사이에서 틀어져 있으면 같은 태그가 묶음마다 다른 자리에 놓인다 (고도계와 무관한 확인 - 후천교 P2 하행:
                # 공칭 카메라 e1 95 cm · e2 13 cm, 카메라를 보정한 e3 2.3 cm)
                rr = sorted(rr, key=lambda v: v[2])
                groups, cur = [], [rr[0]]
                for v in rr[1:]:
                    if _tsec(v[2]) - _tsec(cur[-1][2]) > 240:
                        groups.append(cur)
                        cur = []
                    cur.append(v)
                groups.append(cur)
                offs = [float(np.linalg.norm(triangulate([(c, d) for c, d, _ in g])[0] - X)) for g in groups if len(g) >= 3]
                p["tags"][key] = {"X": X, "rays": used, "miss": miss, "survey": mapping[key],
                                  "time_groups": len(groups), "time_off": max(offs) if len(offs) >= 2 else None}
        if len(p["tags"]) >= 2:
            keys = sorted(p["tags"])
            Ot = np.array([p["tags"][t]["X"] for t in keys]) @ R.T
            Q = np.array([survey[mapping[t]] for t in keys])
            spread = max(np.linalg.norm(Q[i] - Q[j]) for i in range(len(Q)) for j in range(i))
            kf, th, res = fit_tags(Ot, Q)
            p["tag_fit"] = {"scale": kf, "yaw_deg": math.degrees(th), "spread_m": float(spread), "res_cm": [float(v * 100) for v in res], "tags": keys}
            use = spread >= TAG_SCALE_MIN_M and kf > 0 and max(res) < 0.5
            if use and len(keys) == 2:
                use, p["tag_fit"]["two_tag_check"] = two_tag_check(kf, s_size, s_alt, alt_range)
            if use:
                p["s"], p["yaw_fix"], p["src"] = kf, th, "tags"
        pieces.append(p)
    if not pieces:
        raise SystemExit("세울 수 있는 덩어리가 없습니다")

    # 고도계 눈금 보정: 태그로 축척을 구한 덩어리에서 (태그 축척 / 고도 축척) 을 구해 태그가 없는 덩어리의 고도 축척에도 곱한다
    # (기압 고도의 눈금 오차는 같은 날·같은 기체면 같다고 봄. 후천교 P2 하행: e1 1.033, e2 1.055 - SfM 이 틀어지면 달라지는 값이라 확인 전)
    cal = [p["s"] / p["s_alt"] for p in pieces if p["src"] == "tags" and p["s_alt"]]
    alt_cal = float(np.median(cal)) if cal else 1.0
    for p in pieces:
        if p["src"] == "tags":
            two = (p.get("tag_fit") or {}).get("two_tag_check")
            p["scale_from"] = "측량 태그" + (f" (태그 2개 - {two})" if two else "")
        elif p["src"] == "size":
            p["scale_from"] = ("QR 무늬 크기 (" + ", ".join(f"{t} {v['size_mm']:g} mm·사진 {v['photos']}장" for t, v in p["size_tags"].items())
                               + (f"; {p['size_note']}" if p.get("size_note") else "") + ")")
        else:
            p["s"] = p["s_alt"] * alt_cal
            p["scale_from"] = "드론 상대 고도" + (f" x 고도계 눈금 보정 {alt_cal:.3f}" if cal else "")
        p["alt"] = p["alt"] * alt_cal
    # 덩어리마다: 세운 좌표 M (동·북·위, m), 비행별 (모델 높이 - 상대 고도), 수평·수직 이동
    H = {}  # 비행 -> 이륙점 높이 [(값, 무게)]
    for p in pieces:
        p["A"] = rot_z(p["yaw_fix"]) @ p["R"]
        p["M"] = p["s"] * (p["C"] @ p["A"].T)
        p["c_f"] = {int(f): float(np.median(p["M"][p["fl"] == f, 2] - p["alt"][p["fl"] == f])) for f in sorted(set(p["fl"]))
                    if np.isfinite(p["alt"][p["fl"] == f]).sum() >= 5}
        res = np.concatenate([p["M"][p["fl"] == f, 2] - p["alt"][p["fl"] == f] - c for f, c in p["c_f"].items()]) if p["c_f"] else np.zeros(1)
        p["alt_spread_m"] = float(np.nanmedian(np.abs(res)))
        G = np.array([to_utm.transform(meta[n]["lon"], meta[n]["lat"]) if abs(meta[n]["lon"]) > 1 and abs(meta[n]["lat"]) > 1
                      else (np.nan, np.nan) for n in p["names"]])
        d = G - p["M"][:, :2]
        ok = np.isfinite(d).all(1)
        if ok.any():
            ok &= np.linalg.norm(G - np.nanmedian(G[ok], 0), axis=1) < 300
        p["gps_n"] = int(ok.sum())
        if p["gps_n"] >= 3:
            p["t_gps"] = np.median(d[ok], 0)
            p["gps_spread_m"] = float(np.median(np.linalg.norm(d[ok] - p["t_gps"], axis=1)))
        else:  # 이 덩어리 사진에는 GPS 가 없음 (다리 밑)
            p["t_gps"], p["gps_spread_m"] = None, None
        if p["tags"]:
            keys = sorted(p["tags"])
            Mt = p["s"] * (np.array([p["tags"][t]["X"] for t in keys]) @ p["A"].T)
            Q = np.array([survey[mapping[t]] for t in keys])
            p["T"] = (Q - Mt).mean(0)
            p["pos_from"] = f"측량 태그 {len(keys)}개 ({', '.join(f'{t}={mapping[t]}' for t in keys)})"
            p["tag_res_cm"] = [float(v * 100) for v in np.linalg.norm(Mt + p["T"] - Q, axis=1)]
            for f, c in p["c_f"].items():
                H.setdefault(f, []).append((p["T"][2] + c, int((p["fl"] == f).sum())))
    Hf = {f: float(np.average([v for v, _ in vs], weights=[w for _, w in vs])) for f, vs in H.items()}
    for p in pieces:
        if "T" in p:
            continue
        known = [(Hf[f] - c, int((p["fl"] == f).sum())) for f, c in p["c_f"].items() if f in Hf]
        if known:
            dz = float(np.average([v for v, _ in known], weights=[w for _, w in known]))
            zfrom = "같은 비행의 태그 덩어리에서 구한 이륙점 높이"
        else:
            ab = np.array([meta[n]["abs"] for n in p["names"]]) - p["M"][:, 2]
            dz = float(np.nanmedian(ab)) if np.isfinite(ab).any() else 0.0
            zfrom = "사진에 기록된 절대 고도 중앙값" if np.isfinite(ab).any() else "기준 없음 (0)"
        if p["t_gps"] is not None:
            p["T"] = np.array([p["t_gps"][0], p["t_gps"][1], dz])
            p["pos_from"] = f"수평: 사진 GPS 와의 차이 중앙값 ({p['gps_n']}장, 흩어짐 {p['gps_spread_m']:.1f} m) / 높이: {zfrom}"
        else:  # GPS 도 태그도 없는 덩어리: 카메라들의 가운데를 기준 위치에 놓음 (지도 위치는 임의 - 길이·폭·면 방향과는 무관)
            ref = np.array(to_utm.transform(lon0, lat0))
            p["T"] = np.array([*(ref - np.median(p["M"][:, :2], 0)), dz])
            p["pos_from"] = f"수평: 기준 없음 (GPS·태그 없음) - 기준 위치에 임의로 놓음 / 높이: {zfrom}"

    # 한 좌표계로: 지역 좌표 = UTM - offset (ODM 과 같은 방식)
    big = pieces[0]
    off = np.floor((big["M"][:, :2] + big["T"][:2]).mean(0))
    offset = np.array([off[0], off[1], 0.0])
    shots_out, cams_out, report = {}, {}, []
    P_all, col_all, cam_all, piece_pts = [], [], [], []
    for p in pieces:
        rec, A, s = p["rec"], p["A"], p["s"]
        Tl = p["T"] - offset
        cams_out.update(rec["cameras"])
        for n in p["names"]:
            sh = dict(rec["shots"][n])
            Rs = cv2.Rodrigues(np.array(sh["rotation"], float))[0]
            c = -Rs.T @ np.array(sh["translation"], float)
            R2 = Rs @ A.T
            c2 = s * (A @ c) + Tl
            sh["rotation"] = cv2.Rodrigues(R2)[0].ravel().tolist()
            sh["translation"] = (-R2 @ c2).tolist()
            sh["piece"] = p["k"]
            shots_out[n] = sh
        pts = np.array([q["coordinates"] for q in rec["points"].values()], float)
        col = np.array([q.get("color", [128, 128, 128]) for q in rec["points"].values()], float)
        P2 = s * (pts @ A.T) + Tl
        Cl = p["M"] + Tl
        piece_pts.append((P2, col, Cl))
        gps_vs = f"사진 GPS 기준 위치와 {np.linalg.norm(p['T'][:2] - p['t_gps']):.1f} m 차이" if p["tags"] and p["t_gps"] is not None else ""
        r = {"piece": p["k"], "photos": len(p["names"]), "orient": p["note"], "scale": round(s, 4),
             "scale_altitude": None if p["s_alt"] is None else round(p["s_alt"], 4),
             "scale_tag_size": None if p["s_size"] is None else round(p["s_size"], 4),
             "scale_from": p["scale_from"], "altimeter_cal": round(alt_cal, 4), "yaw_fix_deg": round(math.degrees(p["yaw_fix"]), 2),
             "alt_spread_m": round(p["alt_spread_m"], 3), "flights": {str(f): int((p["fl"] == f).sum()) for f in sorted(set(p["fl"]))},
             "position_from": p["pos_from"], "gps_spread_m": None if p["gps_spread_m"] is None else round(p["gps_spread_m"], 2),
             "alt_range_m": round(p["alt_range_m"], 2),
             # 고도 기준 축척에 쓴 사진 짝: 개수와 촬영 시각 차 한도(초, None = 전체 짝) - alt_slope. size_note = QR 무늬 크기와 고도 기준을 견준 글
             "alt_pairs": {"n": int(p["alt_pairs"][0]), "within_s": p["alt_pairs"][1]}, "scale_note": p.get("size_note"),
             "shift_utm": [round(float(v), 3) for v in p["T"]], "tag_fit": p["tag_fit"], "tag_res_cm": p.get("tag_res_cm"),
             "tags": {t: {"survey": v["survey"], "rays": v["rays"], "miss_cm": round(v["miss"] * s * 100, 2), "time_groups": v.get("time_groups"),
                          "time_off_cm": None if v.get("time_off") is None else round(v["time_off"] * s * 100, 1)} for t, v in p["tags"].items()}}
        toff = [v["time_off"] * s * 100 for v in p["tags"].values() if v.get("time_off") is not None]
        r["tag_time_off_cm"] = round(max(toff), 1) if toff else None
        # 덩어리 안 구간별 축척 (11/17): SfM 덩어리는 가로축 잔차가 작아도 구간마다 축척이 다를 수 있다 (후천교 P2 하행 e1 큰 덩어리 0.83~1.09)
        order = sorted(range(len(p["names"])), key=lambda i: p["names"][i])
        sw = scale_windows([p["names"][i] for i in order], p["M"][order, 2], p["alt"][order] / alt_cal, p["fl"][order])
        # weak (11/17): 덩어리 사진들의 고도 범위가 MIN_ALT_RANGE_M 보다 좁으면 고도 차가 고도계 잡음(±0.1 m)과 비슷해 이 비로는 판단할 수 없다
        # (후천교 P2 교량: 고도 범위 1.3 m 에서 0.84~0.99 가 나왔지만 측량 태그 사이 9.34 m 는 0.03 % 로 맞았다). odm_check 는 weak 면 주의로 올리지 않는다
        weak = bool(p["alt_range_m"] < MIN_ALT_RANGE_M)
        r["scale_by_window"] = {"ratio_min": sw["ratio_min"], "ratio_max": sw["ratio_max"], "weak": weak,
                                "windows": [[w["t0"], w["t1"], w["ratio"], w["pairs"]] for w in sw["windows"]]}
        report.append(r)
        log(f"덩어리 {p['k']}: 사진 {len(p['names'])}장 | {p['note']}")
        log(f"   축척 x{s:.4f} ({r['scale_from']}; 상대 고도 기준 " + ("없음" if p["s_alt"] is None else f"x{p['s_alt']:.4f}")
            + (f", QR 무늬 크기 기준 x{p['s_size']:.4f}" if p["s_size"] is not None else "")
            + f", 고도 범위 {p['alt_range_m']:.1f} m, 고도 맞춘 뒤 흩어짐 {p['alt_spread_m']:.2f} m"
            + (f", 고도 기준은 촬영 시각 차 {p['alt_pairs'][1]}초 안의 사진 짝 {p['alt_pairs'][0]:,}개" if p["alt_pairs"][1] else f", 고도 기준은 전체 짝 {p['alt_pairs'][0]:,}개") + ")"
            + (f", 방위 수정 {math.degrees(p['yaw_fix']):+.1f}°" if p["yaw_fix"] else ""))
        if p["src"] == "alt" and p.get("size_note"):
            log(f"   {p['size_note']}")
        if p["src"] != "tags" and (p.get("tag_fit") or {}).get("two_tag_check"):
            log(f"   측량 태그 2개로 구한 축척 x{p['tag_fit']['scale']:.4f}·방위 {p['tag_fit']['yaw_deg']:+.1f}° 는 {p['tag_fit']['two_tag_check']}")
        if sw["ratio_min"] is not None:
            span = sw["ratio_max"] / sw["ratio_min"] - 1
            log(f"   구간별 축척(촬영 순서 100장 창, 덩어리 전체에 대한 비, 드론 상대 고도 기준): {sw['ratio_min']:.3f}~{sw['ratio_max']:.3f}"
                + (f" - 고도 범위가 {p['alt_range_m']:.1f} m 뿐이라 이 비로는 판단할 수 없음 (고도 차가 고도계 잡음과 비슷함)" if weak else
                   " - 고르다" if span <= 0.05 else
                   f" - 차 {span * 100:.0f} % (고도계 자체가 구간마다 ±5 % 쯤 흔들려 이 정도는 모델 탓이라 단정 못 함)" if span <= 0.15 else
                   f" - 주의: 차 {span * 100:.0f} % - 모델이 틀어졌을 수 있음 (그 구간 사진의 길이·폭이 그만큼 틀림, tools\\piece_scale_drift.py)"))
        log(f"   위치: {p['pos_from']}" + (f" - 태그 잔차 {', '.join(f'{v:.0f} cm' for v in p['tag_res_cm'])}, {gps_vs}" if p["tags"] else ""))
        if r["tag_time_off_cm"] is not None:
            log(f"   태그 시각 묶음별 일치: 같은 태그를 촬영 시각 묶음마다 따로 삼각측량한 점이 최대 {r['tag_time_off_cm']:.1f} cm 떨어짐"
                + (" - 시간대 사이에서도 굳은 모델" if r["tag_time_off_cm"] <= 5 else " - 주의: 시간대 사이에서 모델이 어긋나 있음 (같은 면이 겹으로 놓였을 수 있음)"))
    takeoff = {str(f): round(v, 2) for f, v in Hf.items()}
    if takeoff:
        log(f"비행별 이륙점 높이(태그 기준 표고): {takeoff}")
    if a.no_mesh:
        return

    import open3d as o3d
    out = a.out
    for d in ("opensfm/reports", "odm_meshing", "odm_texturing", "odm_georeferencing"):
        (out / d).mkdir(parents=True, exist_ok=True)
    merged = o3d.geometry.TriangleMesh()
    pcd_all = o3d.geometry.PointCloud()
    obs = None if a.no_carve else observations(a.sfm, a.odm)
    for p, r, (P2, col, Cl) in zip(pieces, report, piece_pts):
        mesh, pcd = sparse_mesh(P2, col, Cl, a.poisson_depth, a.max_gap)
        chk = mesh_check(mesh, np.asarray(pcd.points), Cl)
        r["mesh"] = {"triangles": len(mesh.triangles), "points_used": len(pcd.points), "points_all": len(P2), **{k: round(v, 3) for k, v in chk.items() if v is not None}}
        log(f"   덩어리 {p['k']} 메쉬: 삼각형 {len(mesh.triangles):,}개 (SfM 점 {len(pcd.points):,}/{len(P2):,}개), 점으로 가는 광선이 닿는 비율 {chk['hit'] * 100:.0f} %, "
            f"거리 차 중앙값 {chk['err_med_cm']:.1f} cm · 90 % {chk['err_p90_cm']:.1f} cm")
        # 관측으로 깎기 (11/17): 카메라가 실제로 본 점으로 가는 광선을 막는 뜬 조각을 지움. 못 하면(관측 목록 없음 등) 그대로 둠
        try:
            ray_pt, ray_cam = observation_rays(obs, list(p["rec"]["points"].keys()), p["names"])
            if len(ray_pt):
                err0, tri0, d0 = ray_errors(mesh, P2, Cl, ray_pt, ray_cam)
                before = float(np.mean((tri0 >= 0) & (err0 < -np.maximum(0.10, 0.03 * d0))))
                removed, st = carve(mesh, P2, Cl, ray_pt, ray_cam)
                r["mesh"]["carved"] = {"removed": removed, "blocked_before": round(before, 4), **st}
                r["mesh"]["triangles"] = len(mesh.triangles)
                log(f"   덩어리 {p['k']} 관측으로 깎기: 삼각형 {removed:,}개 지움 (관측 광선 {st['rays']:,}개 중 점보다 앞에서 막히는 비율 {before * 100:.1f} % -> {st['blocked'] * 100:.1f} %, "
                    f"닿은 거리 차 중앙값 {st['err_med_cm']} cm · 90 % {st['err_p90_cm']} cm)")
        except Exception as e:  # noqa: BLE001 - 깎기는 부가 단계
            log(f"   덩어리 {p['k']} 관측으로 깎기를 못 함 (메쉬는 그대로): {e}")
        merged += mesh
        pcd_all += pcd
    merged.compute_vertex_normals()
    o3d.io.write_triangle_mesh(str(out / "odm_meshing" / "odm_mesh.ply"), merged)
    o3d.io.write_triangle_mesh(str(out / "odm_texturing" / "odm_textured_model_geo.obj"), merged, write_vertex_colors=True, write_triangle_uvs=False)
    o3d.io.write_point_cloud(str(out / "sparse_points.ply"), pcd_all)
    json.dump([{"cameras": cams_out, "shots": shots_out, "points": {}}], open(out / "opensfm" / "reconstruction.json", "w"))
    rep = a.sfm / "reports" / "reconstruction.json"
    if rep.exists():
        (out / "opensfm" / "reports" / "reconstruction.json").write_bytes(rep.read_bytes())
    zone_txt = f"WGS84 UTM {zone}{'N' if lat0 >= 0 else 'S'}"
    (out / "odm_georeferencing" / "coords.txt").write_text(f"{zone_txt}\n{int(offset[0])} {int(offset[1])}\n", encoding="ascii")
    try:  # QGIS 3D 보기용 지도 좌표 점군 (없어도 분석은 됨)
        laz = write_laz(merged, offset, utm, out, a.odm)
        log(f"   지도 좌표 점군: {laz.name} ({laz.stat().st_size / 1e6:.0f} MB, 메쉬에서 뽑은 점 200만 개)")
    except Exception as e:  # noqa: BLE001
        log(f"   지도 좌표 점군을 못 만듦 (QGIS 3D 보기만 생략됨): {e}")
    if not (out / "images").exists():  # 원본 사진 폴더로 연결 (용량을 더 쓰지 않음)
        subprocess.run(["cmd", "/c", "mklink", "/J", str(out / "images"), str(a.images)], capture_output=True)
    json.dump({"made": f"{datetime.now():%Y-%m-%d %H:%M}", "tool": "piece_align.py", "sfm": str(a.sfm), "images": str(a.images), "crs": utm,
               "offset": [int(offset[0]), int(offset[1])], "takeoff_height": takeoff, "pieces": report,
               "note": "덩어리마다 연직(사진 가로축)·방위(나침반)·축척(상대 고도 또는 태그)을 맞춰 한 좌표계로 모음. 덩어리끼리의 수평 위치는 태그나 GPS 만큼만 맞음"},
              open(out / "piece_align.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log(f"-> {out} (사진 {len(shots_out)}장, 메쉬 삼각형 {len(merged.triangles):,}개, 좌표 {utm} - offset {int(offset[0])} {int(offset[1])})")


if __name__ == "__main__":
    main()
