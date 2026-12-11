r"""
측량한 QR 태그로 결과의 위치·축척(·방위)을 바로잡는 보정값 구하기 (2026-11-15)

  python tag_georef.py runs\HC-P2-SB --tags docs\QR태그_측량성과_T01-T12.csv --map "Br-7=T07,Br-9=T09"   (시험: 결과\태그보정_시험.json)
  python tag_georef.py runs\HC-P2-SB --tags ... --map ... --save    (적용: runs\HC-P2-SB\태그보정.json)
  python tag_georef.py runs\HC-P2-SB --auto-map [--with-unread] [--save]   (짝을 모를 때 위치로 찾기, 11/15)
  -> 그다음 bridgecrack.py ... --redo project (3D 단계가 태그보정.json 을 읽어 적용) -> post_reanalysis

- 사진 속 QR 태그 검출(`결과\<부재>_QR태그.csv`, qr_gcp.py find)을 그 사진의 광선으로 3D 메쉬에 찍고, project_to_3d 결과와 같은 변환
  (저장된 orient.R·map_center + ODM offset)으로 지도 좌표(UTM 52N)에 놓는다. 같은 자리(0.6 m 안) 검출은 묶어 중앙값.
- 측량 좌표(EPSG:5187)는 UTM 52N 으로 바꿔(pyproj) 짝지은 태그끼리 맞춘다:
    측량 ~ pivot + s · Rz(yaw) · (우리 - pivot) + shift,  pivot = 우리 태그 위치 평균
  태그 1개: 이동만. 2개: 이동 + 축척 (방위는 사진·나침반 기준을 믿고 고정, --yaw 로 풂). 3개 이상: 방위도 (수평 간격 3 m 이상일 때).
  연직은 사진 수평선으로 맞춘 것을 그대로 두고, 높이 기준 차이(GPS 고도 vs 표고)는 shift 의 z 가 흡수한다.
- 적용하면(3D 단계) 축척 s 는 사진별 픽셀 크기(촬영 거리)에 곱해져 길이·폭에, 방위·이동은 지도 좌표에 들어간다.
  3D 모델 안의 좌표(통합·판정 이어받기에 쓰는 것)는 그대로라 판정 이어받기에 영향이 없다.
- 태그 2개처럼 간격이 짧으면 축척이 거칠다 - 결과의 scale_sigma 를 보고 판단 (--no-scale 이면 이동·방위만).
- QR 무늬의 실제 크기를 알면 `--tag-size-mm 60` 처럼 주면 사진 속 태그 크기(가장 긴 변 px x 그 자리 픽셀 크기)로 축척을 구한다.
  태그 1개로도 되고 사진이 많아 안정적이라 위치 짝보다 우선 (위치 짝 축척은 비교용으로 함께 남김). --map 없이 돌리면
  검출 자리와 이 모델 축척으로 잰 태그 크기만 보여 준다.
- --auto-map (11/15): 측량 T 번호는 측량자가 교량 축을 따라 매긴 순번이라 사진 QR 글자(Br-n)와 같다는 보장이 없다.
  검출 자리끼리 거리의 비가 측량 태그끼리 거리의 비와 한 축척으로 맞고 위아래 순서가 같은 짝만 맞춰 보고(match_tags),
  1등이 뚜렷할 때(태그 3개 이상, 잔차 0.5 m 이하, 2등이 1등의 2배 넘고 0.3 m 넘게 나쁨)만 그 짝으로 보정한다.
  짝이 정해지면 축척이 측량에서 나오므로 QR 실제 크기(모델에서 잰 크기 x 축척)도 함께 나온다.
"""
import argparse
import csv
import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TM, UTM = "EPSG:5187", "EPSG:32652"
CLUSTER_M = 0.6      # 같은 태그로 묶는 3D 거리 (m)
MIN_YAW_BASE = 3.0   # 방위를 풀 최소 수평 간격 (m)
SIGMA_FLOOR = 0.05   # 태그 한 자리 위치 불확실성 하한 (m, 측량 재현성 약 4 cm)


# ---------------------------------------------------------------- 보정 행렬 (project_to_3d, make_qgis_3d, make_elevation 이 같이 씀)
def rot_z(deg):
    a = math.radians(deg)
    return np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])


def georef_matrix(g):
    """지도 좌표(UTM) -> 태그에 맞춘 지도 좌표 4x4: p' = pivot + s Rz(yaw) (p - pivot) + shift. g 가 없으면 단위 행렬.
    yaw 는 동-북 평면에서 반시계 방향 + (도)."""
    M = np.eye(4)
    if not g:
        return M
    s, Rz = float(g.get("scale", 1.0)), rot_z(float(g.get("yaw_deg", 0.0)))
    P, T = np.asarray(g["pivot_utm"], float), np.asarray(g.get("shift", [0, 0, 0]), float)
    M[:3, :3] = s * Rz
    M[:3, 3] = P + T - s * Rz @ P
    return M


def apply(M, pts):
    pts = np.asarray(pts, float)
    return pts @ M[:3, :3].T + M[:3, 3]


def load(path):
    """태그보정.json -> dict (없으면 None)."""
    p = Path(path) if path else None
    return json.load(open(p, encoding="utf-8")) if p and p.exists() else None


# ---------------------------------------------------------------- 맞추기
def fit(P, Q, yaw=False, scale=True, fixed_scale=None):
    """Q ~ pivot + s Rz(yaw) (P - pivot) + shift (pivot = P 평균). P·Q = (n, 3). 반환 dict (residual 은 Q - 맞춘 값).
    fixed_scale 을 주면 축척은 그 값(예: 태그 실제 크기에서 구한 것)으로 두고 방위·이동만 맞춘다."""
    P, Q = np.asarray(P, float), np.asarray(Q, float)
    pc, qc = P.mean(0), Q.mean(0)
    p, q = P - pc, Q - qc
    a = 0.0
    if yaw and len(P) >= 2 and np.hypot(*np.ptp(P[:, :2], 0)) >= MIN_YAW_BASE:
        a = math.degrees(math.atan2((p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]).sum(), (p[:, 0] * q[:, 0] + p[:, 1] * q[:, 1]).sum()))
    rp = p @ rot_z(a).T
    if fixed_scale is not None:
        s = float(fixed_scale)
    else:
        s = float((rp * q).sum() / (rp * rp).sum()) if scale and len(P) >= 2 and (rp * rp).sum() > 1e-9 else 1.0
    g = {"scale": s, "yaw_deg": a, "pivot_utm": pc.tolist(), "shift": (qc - pc).tolist()}
    res = Q - apply(georef_matrix(g), P)
    g["residual"] = res.tolist()
    g["rms_m"] = float(np.sqrt((res ** 2).sum(1).mean()))
    g["spread_m"] = float(np.sqrt((p ** 2).sum(1).sum())) if len(P) >= 2 else 0.0  # sqrt(sum |p - 평균|^2): 축척 정밀도의 분모
    return g


# ---------------------------------------------------------------- 태그 대응을 모를 때 위치로 찾기 (11/15)
S_RANGE = (0.2, 5.0)  # 모델 축척이 틀릴 수 있는 범위 (S1 은 2배 넘게 클 수 있다고 봄)
RATIO_TOL = 1.35      # 짝마다 구한 거리 비(측량/모델)가 서로 이만큼 안에 있어야 한 축척으로 봄
Z_ORDER_M = 0.8       # 모델에서 높이 차가 이보다 크면 측량에서도 같은 쪽이 높아야 함 (모델 연직은 사진 수평선으로 맞춤)
CLEAR_RATIO = 2.0     # 1등 잔차의 이 배 안에 2등이 있으면 가려내지 못한 것으로 봄
CLEAR_GAP_M = 0.3     # 2등과 1등 잔차 차이가 이보다 작아도 가려내지 못한 것
MAX_RMS_M = 0.5       # 1등 잔차가 이보다 크면 맞는 짝이 없는 것으로 봄 (측량 재현성 4 cm, 메쉬 깊이 오차 수십 cm)


def match_tags(P, survey, top=5):
    """사진 QR 글자와 측량 태그 이름의 대응을 모를 때 위치로 찾는다.
    측량 T 번호는 측량자가 교량 축을 따라 남동->북서로 매긴 순번이라(측량성과보고서 3.2) 사진 QR 글자 'Br-n' 과 같다는 보장이 없다.
    P = (k, 3) 검출 자리(UTM), survey = {측량 태그: (3,) UTM·표고}. 서로 다른 측량 태그 k 개에 짝짓는 경우 중
    (1) 짝마다 구한 거리 비(측량/모델)가 S_RANGE 안이고 서로 RATIO_TOL 안 (= 한 축척), (2) 위아래 순서가 같은 것만 남겨
    fit(방위까지)으로 맞추고 잔차 RMS 순으로 [(측량 태그 튜플, g)] 를 돌려준다. 순서대로 짝을 넓히며 조건에 어긋나면 바로 버린다."""
    names = sorted(survey)
    Q = {n: np.asarray(survey[n], float) for n in names}
    P = np.asarray(P, float)
    k, out = len(P), []

    def pair_ok(i, a, j, b, lo, hi):
        dp, dq = float(np.linalg.norm(P[i] - P[j])), float(np.linalg.norm(Q[a] - Q[b]))
        if dp > 0.3:
            if dq < 0.1:
                return None
            r = dq / dp
            if not S_RANGE[0] <= r <= S_RANGE[1]:
                return None
            lo, hi = min(lo, r), max(hi, r)
            if hi / lo > RATIO_TOL:
                return None
        dz = P[i, 2] - P[j, 2]
        if abs(dz) > Z_ORDER_M and np.sign(dz) != np.sign(Q[a][2] - Q[b][2]):
            return None
        return lo, hi

    def grow(assign, lo, hi):
        i = len(assign)
        if i == k:
            g = fit(P, np.array([Q[n] for n in assign]), yaw=True)
            # 거리 비는 맞아도 방향이 엇갈리면 최소제곱 축척이 터무니없이 작아짐 (11/15 P2: T04·T03 짝이 x0.007) - 그런 짝은 버림
            if k < 2 or S_RANGE[0] <= g["scale"] <= S_RANGE[1]:
                out.append((tuple(assign), g))
            return
        for a in names:
            if a in assign:
                continue
            cur = (lo, hi)
            for j, b in enumerate(assign):
                cur = pair_ok(i, a, j, b, *cur)
                if cur is None:
                    break
            if cur is not None:
                grow(assign + [a], *cur)

    if k:
        grow([], math.inf, 0.0)
    out.sort(key=lambda x: x[1]["rms_m"])
    return out[:top] if top else out


def match_verdict(cands, k):
    """match_tags 결과로 짝을 정할 수 있는지: (1등 또는 None, 이유). 태그 2개 이하는 늘 못 정함
    (2개면 축척만 다른 짝이 여럿 맞고, 같은 기둥 위아래 태그면 두 기둥 중 어느 것인지도 모름)."""
    if k < 3:
        return None, f"태그 {k}개 - 3개 이상이어야 위치로 짝을 정할 수 있음"
    if not cands:
        return None, "같은 축척·위아래 순서로 맞는 짝이 없음"
    best = cands[0][1]["rms_m"]
    if best > MAX_RMS_M:
        return None, f"가장 잘 맞는 짝도 잔차 {best:.2f} m (> {MAX_RMS_M} m)"
    if len(cands) > 1:
        sec = cands[1][1]["rms_m"]
        if sec < max(CLEAR_RATIO * best, best + CLEAR_GAP_M):
            return None, f"2등 짝도 비슷하게 맞음 (잔차 1등 {best:.2f} m, 2등 {sec:.2f} m)"
    return cands[0], "확정"


def tm_to_utm(N, E):
    from pyproj import Transformer
    t = Transformer.from_crs(TM, UTM, always_xy=True)
    x, y = t.transform(E, N)
    return float(x), float(y)


def model_frame(work, odm=None):
    """(rec, mesh, offset, R, C, 설명) - 모델 좌표를 지도 좌표로: map_points(p, R, C) + offset.
    3D 단계 결과(cracks_3d 의 orient)가 있으면 그것을 쓰고, 없으면 ODM 모델과 사진에서 3D 단계와 같은 방법
    (project_to_3d.orientation_fix: 사진 가로축으로 연직, 기체 기수+짐벌 방위로 방위, 방위 오프셋 0, 중심 = 카메라 위치 평균)으로
    직접 구한다 (11/15 - 전체 사진 분석이 탐지 단계(사진 1,500장 약 4시간) 중이어도 ODM 이 끝나면 바로 태그를 볼 수 있게).
    ODM 이 GPS 만으로 맞춘 좌표 그대로는 크게 기울어 있을 수 있어(후천교 P2 120°) 보정 없이 쓰면 안 된다."""
    import project_to_3d as P3
    work = Path(work)
    elem = work.name
    if odm is None:
        odm = (work / "odm_project.txt").read_text(encoding="utf-8").strip()
    odm = Path(odm)
    rec, mesh, offset, _ = P3.load_odm(odm)
    c3p = work / "2d" / "3d" / f"{elem}_cracks_3d.json"
    if c3p.exists():
        o = json.load(open(c3p, encoding="utf-8")).get("orient") or {}
        if o.get("R") and o.get("map_center"):
            return rec, mesh, offset, np.array(o["R"], float), np.array(o["map_center"], float), "3D 단계 결과의 방향"
    from crack_pipeline import read_meta
    img = odm / "images"
    first = next((img / n for n in rec["shots"] if (img / n).exists()), None)
    reverse = bool(first and read_meta(first)["cam_reverse"])
    R, note = P3.orientation_fix(rec, img, reverse, 0.0)
    return rec, mesh, offset, (np.eye(3) if R is None else R), P3.camera_center(rec), f"ODM 모델에서 직접 구한 방향 ({note})"


def tag_points(work, odm=None, qr=None):
    """QR 검출 -> 3D 모델 -> 지도 좌표(UTM). [{'texts', 'utm', 'n', 'photos', 'sigma'}] (같은 자리끼리 묶음).
    odm·qr 을 주면 그 ODM 프로젝트·QR 검출 CSV 를 쓴다 (기본: work\\odm_project.txt, work\\결과\\<부재>_QR태그.csv)."""
    import open3d as o3d
    import project_to_3d as P3
    work = Path(work)
    elem = work.name
    rec, mesh, offset, R, C, how = model_frame(work, odm)
    print(f"{elem}: 지도 좌표 방향 - {how}")
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
    qr = Path(qr) if qr else work / "결과" / f"{elem}_QR태그.csv"
    if not qr.exists():
        raise SystemExit(f"QR 검출 결과가 없습니다: {qr} (python qr_gcp.py find <사진폴더> {qr})")
    pts = []
    for r in csv.DictReader(open(qr, encoding="utf-8-sig")):
        shot = rec["shots"].get(r["photo"])
        if shot is None:
            continue
        S = P3.Shot(shot, rec["cameras"][shot["camera"]])
        d = S.rays(np.array([[float(r["x"]), float(r["y"])]]))  # QR 위치는 원본 사진 픽셀 (ODM 과 같은 방향)
        t = scene.cast_rays(o3d.core.Tensor(np.hstack([S.center[None], d]).astype(np.float32)))["t_hit"].numpy()
        if np.isfinite(t[0]):
            p = S.center + d[0] * t[0]
            # QR 무늬 한 변 크기(mm, 이 모델 축척 기준) = 가장 긴 변(px, 비스듬하면 짧아지는 쪽 제외) x 그 자리 픽셀 크기
            cn = np.array(json.loads(r["corners"]), float) if r.get("corners") else None
            side = float(max(np.linalg.norm(cn - np.roll(cn, 1, 0), axis=1))) if cn is not None and len(cn) == 4 else None
            size = side * t[0] * 1000 / S.K[0, 0] if side else None
            pts.append((r["tag"].split(":")[-1].strip() if r["tag"] != "?" else "?", r["photo"],
                        P3.map_points(p[None], R, C)[0] + offset, size))
    if not pts:
        return []
    U = np.array([p for _, _, p, _ in pts])
    lab, k = -np.ones(len(U), int), 0
    for i in range(len(U)):
        if lab[i] < 0:
            lab[(np.linalg.norm(U - U[i], axis=1) < CLUSTER_M) & (lab < 0)] = k
            k += 1
    out = []
    for c in range(k):
        m = np.flatnonzero(lab == c)
        X = U[m]
        sd = float(np.sqrt(((X - np.median(X, 0)) ** 2).sum(1).mean())) if len(m) >= 2 else None
        sizes = [pts[i][3] for i in m if pts[i][3]]
        out.append({"texts": sorted({pts[i][0] for i in m} - {"?"}), "utm": np.median(X, 0).tolist(), "n": int(len(m)),
                    "photos": [pts[i][1][-8:-4] for i in m], "spread_m": sd,
                    "size_mm": float(np.median(sizes)) if sizes else None, "sizes_mm": [round(v, 1) for v in sizes]})
    return out


def survey_utm(survey):
    """측량 CSV 행들 {태그: 행} -> {태그: (동, 북, 표고) UTM 52N}."""
    out = {}
    for t, s in survey.items():
        x, y = tm_to_utm(float(s["N"]), float(s["E"]))
        out[t] = np.array([x, y, float(s["Z"])])
    return out


def auto_pairs(work, clusters, survey, with_unread=False, top=5):
    """--auto-map: 검출 자리들을 측량 태그에 위치로 짝짓기 (match_tags). 1등이 뚜렷하면 pairs [(cluster, 측량 태그, 우리, 측량)],
    아니면 []. 후보·판단은 결과\\태그대응_후보.json 에 남긴다. 같은 글자가 여러 자리면 사진이 가장 많은 자리를 쓴다."""
    import re
    by_text = {}
    for c in clusters:
        if c["texts"]:
            t = "/".join(c["texts"])
            if t not in by_text or c["n"] > by_text[t]["n"]:
                by_text[t] = c
    det = sorted(by_text.items())
    if with_unread:
        det += [(f"?{i + 1}", c) for i, c in enumerate(c for c in clusters if not c["texts"] and c["n"] >= 2)]
    Q = survey_utm(survey)
    P = np.array([c["utm"] for _, c in det]) if det else np.zeros((0, 3))
    cands = match_tags(P, Q, top=0)
    chosen, why = match_verdict(cands, len(det))

    def size_of(g):
        sizes = [v for _, c in det for v in (c.get("sizes_mm") or [])]
        return round(float(np.median(sizes)) * g["scale"], 1) if sizes else None

    def row(names, g):
        return {"map": {lab: n for (lab, _), n in zip(det, names)}, "rms_m": round(g["rms_m"], 3), "scale": round(g["scale"], 4),
                "yaw_deg": round(g["yaw_deg"], 2), "shift": [round(v, 2) for v in g["shift"]], "qr_size_mm": size_of(g)}

    labs = [lab for lab, _ in det]
    print(f"위치로 짝 찾기: 태그 {len(det)}개 ({', '.join(labs) or '-'}), 같은 축척·위아래 순서로 맞는 짝 {len(cands)}가지")
    for r, (names, g) in enumerate(cands[:top], 1):
        x = row(names, g)
        print(f"  {r}. " + ", ".join(f"{k.split(' ')[-1]}={v}" for k, v in x["map"].items())
              + f": 잔차 {x['rms_m']:.2f} m, 축척 x{x['scale']:.3f}, 방위 {x['yaw_deg']:+.1f}°, 이동 동 {x['shift'][0]:+.1f} "
              f"북 {x['shift'][1]:+.1f} 높이 {x['shift'][2]:+.1f} m" + (f", QR 실제 크기 약 {x['qr_size_mm']:.0f} mm" if x["qr_size_mm"] else ""))
    ident = None  # 'Br-n = Tn' (글자 번호 = 측량 순번) 이라면
    nums = [re.search(r"Br-(\d+)$", lab) for lab in labs]
    if labs and all(nums) and all(f"T{int(m.group(1)):02d}" in Q for m in nums):
        names = tuple(f"T{int(m.group(1)):02d}" for m in nums)
        rank = next((r for r, (nm, _) in enumerate(cands, 1) if nm == names), None)
        g = fit(P, np.array([Q[n] for n in names]), yaw=True)
        ident = {**row(names, g), "rank": rank}
        print(f"  'Br-n = Tn' 그대로라면: " + (f"{rank}등" if rank else "같은 축척·위아래 순서 조건에 안 맞음")
              + f" (잔차 {g['rms_m']:.2f} m, 축척 x{g['scale']:.3f})")
    print(f"판단: {why}")
    rec = {"made": f"{datetime.now():%Y-%m-%d %H:%M}", "elem": Path(work).name, "tags": labs,
           "rule": {"S_RANGE": S_RANGE, "RATIO_TOL": RATIO_TOL, "Z_ORDER_M": Z_ORDER_M, "CLEAR_RATIO": CLEAR_RATIO,
                    "CLEAR_GAP_M": CLEAR_GAP_M, "MAX_RMS_M": MAX_RMS_M},
           "candidates": [row(n, g) for n, g in cands[:20]], "n_candidates": len(cands), "identity": ident,
           "verdict": why, "chosen": row(*chosen) if chosen else None}
    json.dump(rec, open(Path(work) / "결과" / "태그대응_후보.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not chosen:
        return []
    return [(c, t, np.array(c["utm"]), Q[t]) for (_, c), t in zip(det, chosen[0])]


def main():
    ap = argparse.ArgumentParser(description="측량한 QR 태그로 위치·축척 보정값 구하기")
    ap.add_argument("work", type=Path, help=r"runs\<부재코드>")
    ap.add_argument("--tags", type=Path, default=HERE / "docs" / "QR태그_측량성과_T01-T12.csv", help="측량 좌표 CSV (tag,N,E,Z, EPSG:5187)")
    ap.add_argument("--map", default="", help='사진 QR 글자 -> 측량 태그 (예: "Br-7=T07,Br-9=T09", 글자 끝부분만 써도 됨). '
                                             '없으면 검출 자리·태그 크기만 보여 줌')
    ap.add_argument("--tag-size-mm", type=float, default=None,
                    help="QR 무늬 한 변의 실제 크기(mm). 주면 사진 속 태그 크기로 축척을 구함 (태그 1개로도 됨, 위치 짝보다 우선)")
    ap.add_argument("--yaw", action="store_true", help="태그 2개여도 방위를 풂 (기본: 3개 이상이고 수평 간격 3 m 이상일 때만)")
    ap.add_argument("--no-scale", action="store_true", help="축척은 그대로 두고 이동(·방위)만")
    ap.add_argument("--save", action="store_true", help=r"runs\<부재>\태그보정.json 으로 저장 (3D 단계가 읽어 적용). 없으면 시험 파일만")
    ap.add_argument("--auto-map", action="store_true",
                    help="--map 없이 태그 대응을 위치로 찾기 (태그 3개 이상, 1등이 뚜렷할 때만 그 짝으로 보정). 후보는 결과\\태그대응_후보.json")
    ap.add_argument("--with-unread", action="store_true", help="--auto-map 에 글자를 못 읽은 QR 자리(사진 2장 이상)도 넣음")
    ap.add_argument("--odm", type=Path, default=None, help=r"ODM 프로젝트 (기본: <work>\odm_project.txt)")
    ap.add_argument("--qr", type=Path, default=None, help=r"QR 검출 CSV (기본: <work>\결과\<부재>_QR태그.csv, 예: runs_full\_QR검출\...)")
    a = ap.parse_args()
    work = a.work.resolve()
    survey = {r["tag"]: r for r in csv.DictReader(open(a.tags, encoding="utf-8-sig"))}
    mapping = dict(kv.split("=") for kv in a.map.split(",") if "=" in kv)
    clusters = tag_points(work, a.odm, a.qr)
    print(f"{work.name}: QR 검출 자리 {len(clusters)}곳")
    pairs = []
    if a.auto_map:
        pairs = auto_pairs(work, clusters, survey, a.with_unread)
        if not pairs:
            return
    for c in clusters if not a.auto_map else []:
        hit = [(q, t) for q, t in mapping.items() for txt in c["texts"] if txt.endswith(q.strip())]
        sd = f", 사진별 퍼짐 {c['spread_m']:.2f} m" if c["spread_m"] is not None else ""
        sz = f", 태그 한 변 {c['size_mm']:.1f} mm (이 모델 축척, 사진별 {c['sizes_mm'][:6]})" if c.get("size_mm") else ""
        print(f"  {c['texts'] or ['(글자 못 읽음)']} 사진 {c['n']}장{sd}{sz} -> {hit[0][1] if hit else '짝 없음'}")
        if hit:
            t = hit[0][1].strip()
            if t not in survey:
                raise SystemExit(f"측량 파일에 {t} 가 없습니다")
            s = survey[t]
            x, y = tm_to_utm(float(s["N"]), float(s["E"]))
            pairs.append((c, t, np.array(c["utm"]), np.array([x, y, float(s["Z"])])))
    # 태그 실제 크기로 축척: 읽은 태그(글자 있음)들의 사진별 크기 중앙값과 비교 (태그가 모두 같은 크기라고 봄)
    size_scale = None
    if a.tag_size_mm:
        sizes = [v for c in clusters if c["texts"] for v in c["sizes_mm"]]
        if sizes:
            size_scale = a.tag_size_mm / float(np.median(sizes))
            print(f"태그 크기로 본 축척: 실제 {a.tag_size_mm:g} mm / 모델 {np.median(sizes):.1f} mm (사진 {len(sizes)}장) = x{size_scale:.4f}")
    if not pairs:
        if not mapping:
            print("(--map 이 없어 보정값은 계산하지 않음)")
            return
        raise SystemExit("짝지은 태그가 없습니다 (--map 확인)")
    P, Q = np.array([p[2] for p in pairs]), np.array([p[3] for p in pairs])
    yaw = len(pairs) >= 3 or a.yaw
    if size_scale is not None and not a.no_scale:
        g_pos = fit(P, Q, yaw=yaw)  # 비교용: 위치 짝만으로 구한 축척
        g = fit(P, Q, yaw=yaw, fixed_scale=size_scale)
        g["scale_source"] = f"태그 실제 크기 {a.tag_size_mm:g} mm"
        g["scale_from_positions"] = g_pos["scale"] if len(pairs) >= 2 else None
        g["scale_sigma"] = None
    else:
        g = fit(P, Q, yaw=yaw, scale=not a.no_scale)
        g["scale_source"] = "태그 위치 짝" if len(pairs) >= 2 and not a.no_scale else "없음 (그대로)"
        sig = max([SIGMA_FLOOR] + [(c["spread_m"] or 0.3) / math.sqrt(c["n"]) for c, *_ in pairs])
        g["scale_sigma"] = float(math.sqrt(2) * sig / g["spread_m"]) if g["spread_m"] > 0 and not a.no_scale else None
    notes = []
    if g.get("scale_from_positions"):
        notes.append(f"위치 짝만으로 구한 축척은 x{g['scale_from_positions']:.4f} (태그 크기 기준과 비교용)")
    if len(pairs) == 1 and size_scale is None:
        notes.append("태그 1개: 이동만 보정 (축척·방위는 그대로)")
    elif not yaw or g["yaw_deg"] == 0.0:
        notes.append(f"방위는 고정 (태그 {len(pairs)}개" + (", 수평 간격이 짧음" if yaw else "") + ")")
    if g.get("scale_sigma") and g["scale_sigma"] > 0.03:
        notes.append(f"축척 불확실 ±{g['scale_sigma'] * 100:.0f} % (태그 간격 {g['spread_m']:.1f} m) - 적용은 신중히")
    g.update({"elem": work.name, "made": f"{datetime.now():%Y-%m-%d %H:%M}", "crs_map": UTM, "survey": str(a.tags), "notes": notes,
              "tags": [{"qr": c["texts"], "survey": t, "photos": c["n"], "ours_utm": np.round(p, 3).tolist(),
                        "survey_utm": np.round(q, 3).tolist()} for (c, t, p, q) in pairs]})
    print(f"보정: 축척 x{g['scale']:.4f} ({g['scale_source']})" + (f" (±{g['scale_sigma'] * 100:.1f} %)" if g.get("scale_sigma") else "")
          + f", 방위 {g['yaw_deg']:+.2f}°, 이동 동 {g['shift'][0]:+.2f} 북 {g['shift'][1]:+.2f} 높이 {g['shift'][2]:+.2f} m, "
          f"맞춘 뒤 잔차 RMS {g['rms_m']:.3f} m")
    for (c, t, _, _), r in zip(pairs, g["residual"]):
        print(f"  {t}: 잔차 동 {r[0]:+.3f} 북 {r[1]:+.3f} 높이 {r[2]:+.3f} m")
    for n in notes:
        print("  주의:", n)
    path = work / "태그보정.json" if a.save else work / "결과" / "태그보정_시험.json"
    json.dump(g, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"-> {path}" + ("" if a.save else "  (시험: 적용하려면 --save 후 3D 단계 다시)"))


if __name__ == "__main__":
    main()
