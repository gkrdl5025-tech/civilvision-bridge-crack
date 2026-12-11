r"""측량 태그로 3D 모델 검사점 만들기 (2026-11-19, 인사팀 수습 평가 '정확도 예산' 제안 · 사용자 '진행해')

  python tools\qr_checkpoints.py runs_full\HC-P2-BR [--qr runs_full\_QR검출\HC-P2-BR_QR태그.csv] [--model C:\odm_projects\pieces\hc_p2_br]
  -> <작업 폴더>\검사점.json  (bridgecrack 보고서 단계가 읽어 요약·보고서에 '검사점'·'길이·폭 축척' 줄로 적음)

무엇을:
- 그 부재의 QR 검출(qr_gcp.py 결과) 가운데 글자를 못 읽은 것('?')은 네 모서리로 펴고 키워 다시 읽는다 (후천교 P2 교량: 10개 모두 읽힘).
  그래도 못 읽은 것은 뺀다 (자리로 짐작해 붙이지 않음).
- 읽은 글자(Br-n)를 대응표(docs\QR태그_Br번호_대응_1116.csv 의 T_사진기준)로 측량 태그(T01~T12)에 붙이고, 지금 세운 모델의 사진 광선으로
  태그마다 삼각측량해 측량 좌표와 견준다 (모델 좌표 = UTM 52N − piece_align.json offset, 높이는 측량 높이 - piece_align.py 와 같음).
- 모델을 맞추는 데 쓴 태그(piece_align.json 의 tags)는 '맞춤 잔차'(독립 검증 아님), 쓰지 않은 태그는 '검사점'(독립 확인).
  광선 사이 각도가 2° 미만이면 광선 방향(깊이) 오차는 믿을 수 없어 '광선에 수직인 두 방향만' 으로 표시한다.
- 검사점이 있으면 검사점과 다른 태그 사이 거리를 측량 거리와 견줘 축척을 따로 확인한다.
- 축척 교차 확인: QR 무늬 크기 기준(piece_align.json scale_tag_size), 드론 상대 고도 기준(지금 규칙 = piece_align.alt_slope, 촬영 시각이
  가까운 짝)을 지금 모델 축척과 견준다. 고도 변화가 2 m 미만이면 고도 기준은 참고만.
코드·모델은 바꾸지 않는다 (piece_align.triangulate·alt_slope, project_to_3d.Shot 을 불러 씀).
"""
import argparse
import ast
import csv
import json
import math
import sys
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from pyproj import Transformer

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import piece_align as PA  # noqa: E402
import project_to_3d as P3  # noqa: E402

SURVEY = HERE / "docs" / "QR태그_측량성과_T01-T12.csv"
MAPPING = HERE / "docs" / "QR태그_Br번호_대응_1116.csv"
# 측량 성과 자체의 정밀도 - 후천교 QRFID 태그 측량성과보고서 4장 (중복관측 6지점, 2026-08-12 (주)드론아이디)
SURVEY_RMSE_MM = {"수평": 36.8, "표고": 42.4, "출처": "측량성과보고서 중복관측 RMSE"}
WEAK_DEG = 2.0


def reread(img_path, corners):
    """글자를 못 읽은 QR: 네 모서리로 펴고 키워(200·300·400 px) 다시 읽음. 못 읽으면 None."""
    img = cv2.imdecode(np.fromfile(str(img_path), np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    dets = [cv2.QRCodeDetectorAruco(), cv2.QRCodeDetector()]
    for S in (200, 300, 400):
        m = S // 5
        dst = np.float32([[S + m, S + m], [m, S + m], [m, m], [S + m, m]])
        H = cv2.getPerspectiveTransform(corners.astype(np.float32), dst)
        w = cv2.warpPerspective(img, H, (S + 2 * m, S + 2 * m), flags=cv2.INTER_CUBIC, borderValue=255)
        for g in (w, cv2.GaussianBlur(w, (0, 0), 1.0), cv2.adaptiveThreshold(w, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 5)):
            for rot in (None, cv2.ROTATE_180, cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE):
                gg = g if rot is None else cv2.rotate(g, rot)
                for d in dets:
                    try:
                        txt = d.detectAndDecode(gg)[0]
                    except cv2.error:
                        txt = ""
                    if txt:
                        return txt
    return None


def max_angle(dirs):
    best = 0.0
    for i in range(len(dirs)):
        for j in range(i + 1, len(dirs)):
            best = max(best, math.degrees(math.acos(max(-1.0, min(1.0, float(dirs[i] @ dirs[j]))))))
    return best


def run(work, qr=None, model=None):
    work = Path(work).resolve()
    elem = work.name
    model = Path(model) if model else Path((work / "odm_project.txt").read_text(encoding="utf-8-sig").strip())
    qr = Path(qr) if qr else work.parent / "_QR검출" / f"{elem}_QR태그.csv"
    pa = json.load(open(model / "piece_align.json", encoding="utf-8"))
    p0 = pa["pieces"][0]
    off = np.array(pa["offset"][:2], float)
    images = Path(pa["images"])
    fit = {v.get("survey") for v in (p0.get("tags") or {}).values()} if str(p0.get("scale_from", "")).startswith("측량 태그") \
        else set()  # 태그 1개로 위치만 맞춘 덩어리(S1)는 축척·방위를 태그로 안 풀었지만 위치 잔차는 0 이라 그 태그도 '맞춤'으로 둠
    if not fit:
        fit = {v.get("survey") for v in (p0.get("tags") or {}).values()}
    mapping = {r["qr"]: r["T_사진기준"] for r in csv.DictReader(open(MAPPING, encoding="utf-8-sig"))}
    tr = Transformer.from_crs("EPSG:5187", pa.get("crs", "EPSG:32652"), always_xy=True)
    surv = {}
    for t in csv.DictReader(open(SURVEY, encoding="utf-8-sig")):
        e, n = tr.transform(float(t["E"]), float(t["N"]))
        surv[t["tag"]] = np.array([e - off[0], n - off[1], float(t["Z"])])
    recs = json.load(open(model / "opensfm" / "reconstruction.json", encoding="utf-8"))
    shots = {k: P3.Shot(s, r["cameras"][s["camera"]]) for r in recs for k, s in r["shots"].items()}
    rays, unread, reread_ok, skipped = {}, 0, 0, 0
    for r in csv.DictReader(open(qr, encoding="utf-8-sig")):
        S = shots.get(r["photo"])
        if S is None:
            continue
        txt = r["tag"]
        if txt == "?":
            unread += 1
            txt = reread(images / r["photo"], np.array(ast.literal_eval(r["corners"]), float)) or "?"
            reread_ok += txt != "?"
        key = next((q for q in mapping if txt.strip().endswith(q.strip())), None) if txt != "?" else None
        if not key:
            skipped += 1
            continue
        T = mapping[key]
        rays.setdefault(T, []).append((S.center, S.rays(np.array([[float(r["x"]), float(r["y"])]]))[0], r["photo"], key))
    tags, X = [], {}
    for T, rr in sorted(rays.items()):
        if len(rr) < 2 or T not in surv:
            continue
        p, kept, miss = PA.triangulate([(c, d) for c, d, _, _ in rr])
        X[T] = p
        err = p - surv[T]
        dm = np.mean([d for _, d, _, _ in rr], axis=0)
        dm /= np.linalg.norm(dm)
        along = float(err @ dm)
        ang = max_angle([d for _, d, _, _ in rr])
        tags.append({"tag": T, "qr": rr[0][3], "fit": T in fit, "photos": len(rr), "rays_kept": kept,
                     "angle_deg": round(ang, 1), "baseline_m": round(max(float(np.linalg.norm(a[0] - b[0])) for a in rr for b in rr), 2),
                     "miss_cm": round(miss * 100, 2), "err_cm": round(float(np.linalg.norm(err)) * 100, 1),
                     "horiz_cm": round(float(np.linalg.norm(err[:2])) * 100, 1), "height_cm": round(float(err[2]) * 100, 1),
                     "perp_cm": round(float(np.linalg.norm(err - along * dm)) * 100, 1), "weak": ang < WEAK_DEG,
                     "photo_ids": sorted({x[2][-8:-4] for x in rr})})
    weak = {t["tag"] for t in tags if t["weak"]}
    dist = []
    for t in tags:
        if t["fit"]:
            continue
        for u in tags:
            if u["tag"] == t["tag"] or (not u["fit"] and u["tag"] < t["tag"]):
                continue
            a, b = t["tag"], u["tag"]
            dmod, dsur = float(np.linalg.norm(X[a] - X[b])), float(np.linalg.norm(surv[a] - surv[b]))
            dist.append({"a": a, "b": b, "model_m": round(dmod, 3), "survey_m": round(dsur, 3), "diff_pct": round((dmod / dsur - 1) * 100, 2),
                         "weak": a in weak or b in weak})
    # 축척 교차 확인
    scale = p0.get("scale")
    qr_pct = round((p0["scale_tag_size"] / scale - 1) * 100, 2) if p0.get("scale_tag_size") and scale and \
        str(p0.get("scale_from", "")).startswith("측량 태그") else None
    names = sorted(shots, key=lambda n: (PA._tsec(n), n))
    z = np.array([shots[n].center[2] for n in names])
    alt = np.array([PA.read_meta(images / n)["rel"] for n in names], float)
    fl_map = PA.flight_ids(names)
    fl = np.array([fl_map[n] for n in names])
    t = np.array([PA._tsec(n) for n in names], float)
    slope, n_pairs, tmax = PA.alt_slope(z, alt, fl, t)
    ok = np.isfinite(alt)
    alt_range = float(np.percentile(alt[ok], 95) - np.percentile(alt[ok], 5)) if ok.any() else None
    alt_pct = round((1 / slope - 1) * 100, 2) if n_pairs and np.isfinite(slope) and slope > 0 else None
    out = {"made": f"{datetime.now():%Y-%m-%d %H:%M}", "tool": "tools/qr_checkpoints.py", "model": str(model), "qr_csv": str(qr),
           "scale_from": p0.get("scale_from"), "fit_tags": sorted(fit), "tags": tags, "distance_checks": dist,
           "unread": unread, "reread": reread_ok, "skipped": skipped,
           "scale_checks": {"qr_size_pct": qr_pct, "alt_pct": alt_pct, "alt_pair_s": tmax, "alt_pairs": int(n_pairs),
                            "alt_range_m": None if alt_range is None else round(alt_range, 2)},
           "survey_rmse_mm": SURVEY_RMSE_MM}
    (work / "검사점.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{elem}: 모델 {model.name}, 맞춤 태그 {sorted(fit)}, 글자 못 읽은 QR {unread}개 중 다시 읽음 {reread_ok}, 뺀 것 {skipped}")
    for x in tags:
        print(f"  {x['tag']} ({x['qr']}) {'맞춤' if x['fit'] else '검사점'}: 사진 {x['photos']}, 각 {x['angle_deg']}°, 오차 {x['err_cm']} cm "
              f"(수평 {x['horiz_cm']} · 높이 {x['height_cm']}){' - 두 방향만' if x['weak'] else ''}")
    for d in dist:
        print(f"  거리 {d['a']}-{d['b']}: 모델 {d['model_m']} ↔ 측량 {d['survey_m']} m ({d['diff_pct']:+.2f} %){' (약함)' if d['weak'] else ''}")
    print(f"  축척 교차: QR 무늬 크기 {qr_pct} %, 상대 고도({tmax} 초 짝, 짝 {n_pairs}) {alt_pct} %, 고도 범위 {out['scale_checks']['alt_range_m']} m")
    print(f"  -> {work / '검사점.json'}")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--qr", default=None)
    ap.add_argument("--model", default=None)
    a = ap.parse_args()
    run(a.work, a.qr, a.model)
