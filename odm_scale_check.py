r"""
ODM 3D 모델의 축척 점검 (2026-11-16): 태그도 GPS 도 쓰지 않고, 드론이 기록한 상대 고도로 본다

  python odm_scale_check.py <ODM 프로젝트 폴더> [...]

- ODM 은 모델의 크기(축척)를 사진 GPS 위치에 맞춰 정한다. 다리 밑처럼 GPS 가 나쁘면 축척이 크게 틀릴 수 있다
  (후천교 S1 예전 모델: 약 1.9배 크게 잡혀 길이·폭·촬영 거리가 그만큼 크게 나왔음).
- 드론 사진에는 이륙점 기준 상대 고도(XMP RelativeAltitude, 기압·관성 기반이라 GPS 와 무관)가 적혀 있다.
  모델 속 카메라 높이(모델의 연직 방향 좌표)와 이 고도를 견준 기울기 = 모델 길이 / 실제 길이, 보정 축척 = 1 / 기울기.
  - 모델의 연직: 짐벌이 좌우 기울기 0 을 유지하므로 사진 가로축들이 놓인 평면의 법선 (project_to_3d.orientation_fix 와 같은 생각)
  - 기울기: 고도 차 0.5 m 이상인 사진 짝의 (높이 차 / 고도 차) 중앙값 (튀는 값에 강함). 비행마다 이륙점이 달라도 차이만 쓰므로 상관없음
- OpenSfM 이 사진을 한 덩어리로 잇지 못해 부분 모델이 여럿이면(odm_check.py) 덩어리마다 축척이 다를 수 있어 따로 잰다.
- 확인 (11/16): 후천교 P2 예전 모델 x1.02 (태그 크기로 잰 x1.03 과 같음), S1 예전 모델 큰 덩어리(163장) x0.526 · 둘째 덩어리(50장) x0.441.
- 한계: 사진들의 고도 범위가 1.5 m 보다 좁으면 못 잰다. 고도계 눈금 오차(수 %)만큼은 틀릴 수 있다.
"""
import json
import re
import sys
from pathlib import Path

import numpy as np

XMP = re.compile(r'drone-dji:(\w+)="([^"]*)"')
MIN_PHOTOS, MIN_RANGE_M, MIN_PAIR_M = 12, 1.5, 0.5


def rel_alt(path):
    try:
        d = dict(XMP.findall(open(path, "rb").read(150000).decode("latin1")))
        return float(d["RelativeAltitude"])
    except (OSError, KeyError, ValueError):
        return float("nan")


def pieces_from_report(osfm):
    """OpenSfM 보고서에서 부분 모델별 사진 이름 묶음 (큰 것부터). 보고서가 없으면 []."""
    rep = osfm / "reports" / "reconstruction.json"
    if not rep.exists():
        return []
    out = []
    for r in json.load(open(rep, encoding="utf-8")).get("reconstructions", []):
        b = r.get("bootstrap", {})
        if b.get("decision") != "Success":
            continue
        ims = set(im for s in r.get("grow", {}).get("steps", []) for im in s.get("images", []))
        ims |= set(b.get("image_pair") or [])
        out.append(ims)
    return sorted(out, key=len, reverse=True)


def piece_scale(names, shots, img_dir):
    """사진 묶음 하나의 (보정 축척, 흩어짐 m, 고도 범위, 사진 수) - 못 재면 None."""
    import cv2
    R = [cv2.Rodrigues(np.array(shots[n]["rotation"], float))[0] for n in names]
    C = np.array([-r.T @ np.array(shots[n]["translation"], float) for r, n in zip(R, names)])
    X = np.array([r.T[:, 0] for r in R])
    up = np.linalg.svd(X, full_matrices=False)[2][-1]
    h = C @ up
    alt = np.array([rel_alt(img_dir / n) for n in names])
    m = np.isfinite(alt)
    if m.sum() < MIN_PHOTOS or np.ptp(alt[m]) < MIN_RANGE_M:
        return None
    h, alt = h[m], alt[m]
    i, j = np.triu_indices(len(h), 1)
    ok = np.abs(alt[j] - alt[i]) > MIN_PAIR_M
    slope = float(np.median((h[j] - h[i])[ok] / (alt[j] - alt[i])[ok]))
    if slope < 0:
        slope, h = -slope, -h
    res = h - slope * alt
    spread = float(np.median(np.abs(res - np.median(res)))) / slope
    xres = float(np.median(np.degrees(np.arcsin(np.clip(np.abs(X @ up), 0, 1)))))
    return {"scale": 1 / slope, "spread_m": spread, "alt": (float(alt.min()), float(alt.max())), "n": int(m.sum()), "xaxis_deg": xres}


def check(proj):
    """dict: pieces = [{n, scale, spread_m, alt, xaxis_deg} ...] (큰 덩어리부터), note = 한 줄 설명."""
    proj = Path(proj)
    osfm = proj / "opensfm"
    recs = json.load(open(osfm / "reconstruction.json", encoding="utf-8"))
    shots = {n: s for r in recs for n, s in r["shots"].items()}
    groups = [sorted(p & set(shots)) for p in pieces_from_report(osfm)] or [sorted(shots)]
    out = []
    for g in groups:
        if len(g) < MIN_PHOTOS:
            continue
        r = piece_scale(g, shots, proj / "images")
        if r:
            out.append(r)
    if not out:
        note = "축척 점검: 잴 수 없음 (사진의 상대 고도 범위가 좁거나 기록이 없음)"
    else:
        txt = ", ".join(f"x{p['scale']:.3f} ({p['n']}장, 고도 {p['alt'][0]:.1f}~{p['alt'][1]:.1f} m, 흩어짐 {p['spread_m']:.2f} m)" for p in out)
        off = [p for p in out if abs(p["scale"] - 1) > 0.05]
        if not off:
            verdict = " -> 5 % 안에서 맞음"
        elif off[0] is out[0]:
            verdict = " -> 가장 큰 덩어리의 축척이 5 % 넘게 틀림: 길이·폭·촬영 거리에 이 배수를 곱해야 함"
        else:
            verdict = (f" -> 가장 큰 덩어리는 5 % 안에서 맞지만 작은 덩어리({', '.join(str(p['n']) + '장' for p in off)})는 축척이 다름: "
                       "그 사진들에서 잰 길이·폭은 믿을 수 없음")
        note = f"축척 점검(드론 상대 고도 기준, 덩어리별 보정 축척): {txt}{verdict}"
    return {"pieces": out, "note": note}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    for a in sys.argv[1:]:
        print(f"{a}: {check(a)['note']}")
