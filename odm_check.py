r"""
ODM 3D 모델 점검 (2026-11-15): 부분 모델을 GPS 로만 이어 붙였는지, 사진 가로축이 한 연직에 맞는지

  python odm_check.py <ODM 프로젝트 폴더> [...]

- OpenSfM 이 사진을 한 덩어리로 잇지 못하면 부분 모델을 여러 개 만들고, ODM 은 그것들을 서로 맞춰 보지 않고 각자 GPS 로
  정렬된 채 하나로 합친다 (opendm/osfm.py check_merge_partial_reconstructions). 다리 밑처럼 GPS 가 나쁘면 덩어리마다
  다르게 틀어진 '휜' 모델이 된다. 후천교 P2 하행 전체 사진(11/15): 부분 모델 8개(937·397·93·37…장)를 합쳐,
  사진 가로축이 덩어리마다 −21°~+74° 로 어긋남 (예전 297장 모델은 한 덩어리, 1.1°).
- 드론 짐벌은 좌우 기울기(roll)를 0 으로 유지하므로, 제대로 된 모델이면 모든 사진의 가로축이 한 평면(연직에 수직)에 놓인다.
  그 평면에서 벗어난 각도의 중앙값이 크면 모델 안이 틀어진 것 (project_to_3d.orientation_fix 는 5° 넘으면 보정을 포기).
- 이 점검이 나쁘면 3D 단계 결과(면 구분, 지도 위치, 여러 사진에서 같은 균열 묶기, 촬영 거리로 잰 길이·폭)를 믿을 수 없다.
- 덩어리별로 세운 모델(piece_align.py 가 만든 폴더 - piece_align.json 이 있음)은 덩어리가 여럿이어도 나쁨으로 보지 않는다 (11/17):
  덩어리마다 사진으로 연직·방위·축척을 세웠으므로 가로축 잔차만 본다. 대신 측량 태그 없이 사진 GPS 로 놓은 덩어리가 있으면
  cautions 에 남긴다 (그 덩어리의 수평 위치는 수 m 틀릴 수 있음 - 길이·폭·면 방향과는 무관).
"""
import json
import re
import sys
from pathlib import Path

import numpy as np

MAX_XAXIS_DEG = 3.0  # 사진 가로축 잔차 중앙값 허용 (정상 모델: 후천교 P2 297장 1.1°, S1 1.3°)
# 덩어리 안 구간별 축척 차 허용 (드론 상대 고도 기준). 고도계 자체가 구간마다 ±5 % 쯤 흔들린다: 후천교 P2 하행 e3 는 태그를 촬영 시각
# 묶음별로 삼각측량하면 0.1~2.3 cm 안에서 같은 굳은 모델인데도 구간별 비가 0.95~1.07 (차 13 %) 로 나온다. 그래서 15 % 넘을 때만
# 모델이 틀어진 것으로 본다 (틀어진 e1: 0.83~1.09 = 31 %, 그때 태그 한 묶음이 95 cm 어긋났음).
MAX_SCALE_SPAN = 0.15


def check(proj):
    """dict: partials(OpenSfM 이 만든 부분 모델 수), sizes, merged(ODM 이 합쳤는지), shots, xaxis_median_deg,
    xaxis_p90_deg, ok, note, aligned(덩어리별로 세운 모델이면 piece_align.json 의 pieces), cautions[(제목, 까닭, 필요한 것)]."""
    import cv2
    proj = Path(proj)
    osfm = proj / "opensfm"
    out = {"partials": None, "sizes": [], "merged": False, "shots": 0, "xaxis_median_deg": None, "xaxis_p90_deg": None,
           "aligned": None, "cautions": []}
    pa = proj / "piece_align.json"
    if pa.exists():
        out["aligned"] = json.load(open(pa, encoding="utf-8")).get("pieces", [])
    rep = osfm / "reports" / "reconstruction.json"
    if rep.exists():
        recs = json.load(open(rep, encoding="utf-8")).get("reconstructions", [])
        sizes = [len([im for s in r.get("grow", {}).get("steps", []) for im in s.get("images", [])]) + 2
                 for r in recs if r.get("bootstrap", {}).get("decision") == "Success"]
        out["partials"], out["sizes"] = len(sizes), sorted(sizes, reverse=True)
    log = proj.parent / f"{proj.name}_odm.log"
    if log.exists():
        out["merged"] = "Multiple reconstructions detected" in log.read_text(encoding="utf-8", errors="ignore")
    recf = osfm / "reconstruction.json"
    if recf.exists():
        rec = json.load(open(recf))[0]
        X = np.array([cv2.Rodrigues(np.array(s["rotation"], float))[0][0] for s in rec["shots"].values()])
        out["shots"] = len(X)
        if len(X) >= 10:
            up = np.linalg.svd(X, full_matrices=False)[2][2]
            a = np.degrees(np.arcsin(np.clip(np.abs(X @ up), 0, 1)))
            out["xaxis_median_deg"], out["xaxis_p90_deg"] = round(float(np.median(a)), 2), round(float(np.quantile(a, 0.9)), 2)
    bad = []
    if out["aligned"] is None and (out["merged"] or (out["partials"] or 0) > 1):
        bad.append(f"부분 모델 {out['partials']}개({', '.join(map(str, out['sizes'][:5]))}장…)를 GPS 로만 이어 붙임")
    if out["xaxis_median_deg"] is not None and out["xaxis_median_deg"] > MAX_XAXIS_DEG:
        bad.append(f"사진 가로축이 한 연직에 안 맞음 (잔차 중앙값 {out['xaxis_median_deg']:.1f}°, 90 % {out['xaxis_p90_deg']:.0f}°)")
    out["ok"] = not bad
    xa = "" if out["xaxis_median_deg"] is None else f", 사진 가로축 잔차 중앙값 {out['xaxis_median_deg']:.1f}°"
    if bad:
        out["note"] = ("3D 모델 점검: " + "; ".join(bad)
                       + " -> 모델 안이 틀어져 3D 단계 결과(면 구분·지도 위치·같은 균열 묶기·길이·폭)를 믿을 수 없음")
    elif out["aligned"] is not None:
        ps = out["aligned"]
        gps = [p for p in ps if not p.get("tags")]  # 측량 태그 없이 사진 GPS 로 놓은 덩어리
        out["note"] = ((f"3D 모델 점검: 한 덩어리({ps[0].get('photos')}장)를 사진으로 세운 모델 " if len(ps) == 1 else
                        f"3D 모델 점검: 덩어리 {len(ps)}개({', '.join(str(p.get('photos')) for p in ps[:5])}장)를 각각 사진으로 세운 모델 ")
                       + f"(piece_align: 연직·방위 = 사진, 축척 = {' / '.join(dict.fromkeys(str(p.get('scale_from', '?')).split(' x ')[0] for p in ps))}{xa})")
        if gps and len(ps) > 1:
            why = ("덩어리 " + ", ".join(f"{p.get('photos')}장(" + ("GPS 도 없어 임의 위치" if p.get("gps_spread_m") is None and "gps_spread_m" in p
                                                                 else f"사진 GPS 흩어짐 {p.get('gps_spread_m', '?')} m") + ")" for p in gps)
                   + " 은 측량 태그가 없어 수평 위치를 사진 GPS 로(없으면 임의로) 놓음 -> 다른 덩어리와 수 m 어긋날 수 있음 "
                     "(그 덩어리 안의 길이·폭·면 방향은 무관, 지도 위치와 덩어리 경계의 같은 균열 묶기에만 영향)")
            out["cautions"].append(("덩어리 위치", why, "그 덩어리 사진에 찍힌 측량 태그 3개 이상(QR 검출 CSV 를 piece_align.py --qr 로), "
                                    "또는 두 덩어리에 함께 찍힌 곳의 실측 좌표"))
            out["note"] += f"; 주의: 태그 없는 덩어리 {len(gps)}개는 수평 위치가 사진 GPS 기준"
        # 태그 시각 묶음별 일치 (piece_align, 11/17): 같은 태그가 촬영 시각 묶음마다 5 cm 넘게 다른 자리에 놓이면 시간대 사이에서 모델이 어긋난 것
        late = [(p.get("photos"), p["tag_time_off_cm"]) for p in ps if (p.get("tag_time_off_cm") or 0) > 5]
        if late:
            out["cautions"].append(("시간대 사이 어긋남", "같은 측량 태그가 촬영 시각 묶음마다 다른 자리에 놓임: "
                                    + ", ".join(f"{n}장 덩어리 최대 {v:.0f} cm" for n, v in late)
                                    + " -> 같은 면이 사진 묶음마다 다른 깊이로 놓였을 수 있음 (촬영 거리·길이·폭, 같은 균열 묶기에 영향)",
                                    "카메라 내부값을 보정해 SfM 을 다시 (sfm_only.py --optimize-cameras, camera_calibration.json) - 후천교 P2 하행은 "
                                    "공칭 카메라 값일 때 13~95 cm, 보정하면 2 cm"))
            out["note"] += f"; 주의: 태그가 시간대마다 최대 {max(v for _, v in late):.0f} cm 어긋남"
        # 덩어리 안 구간별 축척 (piece_align.scale_windows, 드론 상대 고도 기준): 15 % 넘게 다르면 모델이 틀어졌을 수 있음
        soft = []
        for p in ps:
            sw = p.get("scale_by_window") or {}
            lo, hi = sw.get("ratio_min"), sw.get("ratio_max")
            if lo and hi and hi / lo - 1 > MAX_SCALE_SPAN and not sw.get("weak"):  # weak = 고도 범위가 좁아 판단 못 함 (piece_align, 11/17)
                worst = sorted((w for w in sw.get("windows", []) if w[2] is not None and w[3] >= 200), key=lambda w: -abs(w[2] - 1))[:3]
                soft.append(f"{p.get('photos')}장 덩어리 {lo:.2f}~{hi:.2f}배 (가장 벗어난 구간 " + ", ".join(f"{w[0]}~{w[1]} {w[2]:.2f}배" for w in worst) + ")")
        if soft:
            out["cautions"].append(("구간별 축척", "덩어리 안에서 촬영 구간마다 축척이 크게 다름 (드론 상대 고도 기준, 15 % 넘음): " + "; ".join(soft)
                                    + " -> 모델이 틀어졌을 수 있고, 그렇다면 그 구간 사진에서 잰 길이·폭·촬영 거리가 그만큼 틀림 "
                                      "(고도계 자체도 구간마다 ±5 % 쯤 흔들리고, 이륙 직후 몇 분은 더 빨리 흘러 그 구간만 10 % 넘게 벗어나기도 함 - "
                                      "그 안의 차이는 모델 탓이라 단정할 수 없음)",
                                    "SfM 을 굳게 다시 만들기 (사진 GPS 를 번들 조정에서 빼기·카메라 보정 - README '덩어리별로 세우기'), "
                                    "또는 그 구간에 실측 치수·측량 태그 - python tools\\piece_scale_drift.py <모델> <사진 폴더> 로 확인"))
            out["note"] += f"; 주의: 덩어리 안 구간별 축척 차 ({'; '.join(s.split(' (')[0] for s in soft)})"
    else:
        out["note"] = f"3D 모델 점검: 이상 없음 (한 덩어리{xa})"
    return out


if __name__ == "__main__":
    for p in sys.argv[1:]:
        r = check(p)
        print(f"{p}: {r['note']} (정합 사진 {r['shots']}장)")
