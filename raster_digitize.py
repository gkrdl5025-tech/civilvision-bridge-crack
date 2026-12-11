"""영상(래스터) 한 장에서 균열을 찾아 중심선(폴리라인)을 픽셀 좌표로 돌려준다.
QGIS 의 'AI 균열 자동 디지타이징' 도구(qgis_ai_digitize.py)가 부른다. 사람이 영상 위에 선을 그리던
수동 디지타이징을 대신한다.

  python raster_digitize.py <영상> <출력.json> --gsd-mm 0.52 [--model ...] [--conf ...] [--verifier ...]

- 탐지·필터·판정은 crack_pipeline.py 의 함수와 기본값을 그대로 쓴다 (본 분석과 같은 모델·검증기·기준).
- 중심선은 스켈레톤을 끝점·분기점 사이 선분으로 나눠 잇고 1.5 px 로 단순화한다.
- 수평선 제외: 사진 기준 수평에서 --horiz-deg(기본 10°) 안이고 길쭉한(길이:폭 3:1 이상) 선은 시공 이음·거푸집
  자국일 때가 많아 '제외'(excluded = 수평선)로 돌린다. 사람 검수 r1~r6 에서 10° 미만을 빼면 '아님' 19% 감소,
  진짜 균열 6% 손실. 지우지 않고 horizontal=true 로 함께 내보내 QGIS 가 검토용 레이어로 따로 보여 준다.
  측면(정면) 사진에만 맞는 기준이라 하면을 올려다본 사진은 --horiz-deg 0 으로 끈다.
- 곧은 선 제외: 중심선을 직선 하나로 맞췄을 때 점들이 벗어난 RMS 거리가 --straight-px(기본 1.5 px) 미만인,
  자로 잰 듯 곧은 선은 '곧은 선(검토용)'으로 뺀다 (교수님: 균열은 한 방향으로 삐뚤빼뚤 나간다). 수평선을 뺀 측면
  검수 1,061건에서 1.5 px 미만을 빼면 '아님' 22% 감소, 진짜 균열 12% 손실. 1.5 px 는 0.51 mm/px 사진 기준
  약 0.8 mm 라, 해상도가 크게 바뀌면(50 mm 렌즈 근접 촬영 등) 다시 맞춰야 한다. 0 = 끄기.
- 좌표는 영상 픽셀 (x 오른쪽, y 아래, 픽셀 중심 = 정수 + 0.5). 지도 좌표로 바꾸는 일은 QGIS 쪽이
  래스터의 지오트랜스폼으로 한다. 폭은 mm (gsd 기준), 길이는 QGIS 가 지도 좌표에서 다시 잰다.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import crack_pipeline as cp  # noqa: E402

NB = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def trace(pixels):
    """스켈레톤 픽셀 [[x, y], ...] -> 선분 목록. 끝점·분기점(이웃 수 != 2)에서 끊는다. 고리는 한 바퀴를 한 선으로."""
    pts = {(int(x), int(y)) for x, y in pixels}
    nbrs = {p: [(p[0] + dx, p[1] + dy) for dx, dy in NB if (p[0] + dx, p[1] + dy) in pts] for p in pts}
    nodes = {p for p, n in nbrs.items() if len(n) != 2}
    seen, lines = set(), []

    def walk(a, b):
        path, prev, cur = [a, b], a, b
        seen.add(frozenset((a, b)))
        while cur not in nodes:
            nxt = [q for q in nbrs[cur] if q != prev and frozenset((cur, q)) not in seen]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
            seen.add(frozenset((prev, cur)))
            path.append(cur)
            if cur == a:
                break
        return path

    for a in nodes:
        for b in nbrs[a]:
            if frozenset((a, b)) not in seen:
                lines.append(walk(a, b))
    for a in pts:  # 끝점이 없는 고리
        for b in nbrs[a]:
            if frozenset((a, b)) not in seen:
                lines.append(walk(a, b))
    return [ln for ln in lines if len(ln) >= 2]


def horizontal(c, gsd_mm, max_deg, min_ratio=3.0):
    """스켈레톤 주축이 사진 수평에서 max_deg 안이고 길쭉하면 수평선 각도(°)를, 아니면 None.
    길쭉함 = 주축 방향 길이 / (가로지르는 폭 + 균열 평균 폭)."""
    if max_deg <= 0:
        return None
    p = np.asarray(c["skeleton_px"], float)
    if len(p) < 3:
        return None
    q = p - p.mean(axis=0)
    w, v = np.linalg.eigh(np.cov(q.T))
    u = v[:, np.argmax(w)]
    ang = abs(np.degrees(np.arctan2(u[1], u[0]))) % 180
    ang = min(ang, 180 - ang)  # 0 = 수평, 90 = 수직
    t, s = q @ u, q @ np.array([-u[1], u[0]])
    ratio = np.ptp(t) / (np.ptp(s) + c["width_avg_mm"] / gsd_mm + 1e-9)
    return round(float(ang), 1) if ang < max_deg and ratio >= min_ratio else None


def straight(c, max_rms):
    """중심선 점들이 맞춘 직선에서 벗어난 RMS 거리(px)가 max_rms 미만이면 그 값을, 아니면 None."""
    if max_rms <= 0:
        return None
    p = np.asarray(c["skeleton_px"], float)
    if len(p) < 3:
        return None
    q = p - p.mean(axis=0)
    w, v = np.linalg.eigh(np.cov(q.T))
    rms = float(np.sqrt(np.mean((q @ v[:, np.argmin(w)]) ** 2)))
    return round(rms, 2) if rms < max_rms else None


def simplify(line, tol=1.5):
    approx = cv2.approxPolyDP(np.array(line, np.float32).reshape(-1, 1, 2), tol, False).reshape(-1, 2)
    return (approx + 0.5).round(2).tolist()


def main():
    cur = cp.load_current()
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("out")
    ap.add_argument("--gsd-mm", type=float, required=True, help="영상 1픽셀의 실제 크기(mm)")
    ap.add_argument("--model", default=cur["model"])
    ap.add_argument("--conf", type=float, default=cur.get("conf", 0.1))
    ap.add_argument("--verifier", default=cur.get("verifier") or "none")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--fast", action="store_true", help="원본 해상도(640)로만 추론 (본 분석의 2배 확대 추론 생략, CPU 에서 4배쯤 빠름)")
    ap.add_argument("--all", action="store_true", help="필터·검증기가 뺀 후보도 '제외'로 함께 내보냄")
    ap.add_argument("--horiz-deg", type=float, default=10.0,
                    help="사진 수평에서 이 각도(°) 안의 길쭉한 선은 수평선(시공 이음 의심)으로 제외. 0 = 끄기")
    ap.add_argument("--straight-px", type=float, default=1.5,
                    help="중심선이 직선에서 벗어난 RMS 거리가 이 값(px) 미만인 곧은 선은 검토용으로 제외. 0 = 끄기")
    a = ap.parse_args()

    # 본 분석과 같은 기본값 (crack_pipeline.build_parser)
    args = cp.build_parser().parse_args(["_", "--model", a.model, "--conf", str(a.conf), "--verifier", a.verifier])
    device = cp.pick_device(a.device)
    t0 = time.time()
    img = cp.imread(a.image)
    if img is None:
        raise SystemExit(f"영상을 읽을 수 없습니다: {a.image}")
    model = cp.YOLO(args.model)
    verifier = cp.load_verifier(args.verifier, device)
    # 본 분석과 같은 추론 (current.json 의 scales: 원본 + 2배 확대로 가는 균열까지)
    scales = [args.imgsz] if a.fast else [int(s) for s in args.scales.split(",")]
    mask, confs = cp.multi_mask(model, img, args.tile, args.overlap, scales, args.conf, device)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    cracks = cp.measure(mask, confs, gray, a.gsd_mm, args.min_len_mm / a.gsd_mm, args.join_px,
                        args.bh_size, args.bh_thr, args.min_dark)
    kept, excluded = cp.filter_cracks(img, mask, cracks, a.gsd_mm, args, verifier)
    horiz = []
    for c in kept:
        ang = horizontal(c, a.gsd_mm, a.horiz_deg)
        if ang is not None:
            c["excluded"], c["horiz_deg"] = f"수평선({ang}°, 시공 이음 의심)", ang
            horiz.append(c)
    kept = [c for c in kept if "horiz_deg" not in c]
    straights = []
    for c in kept:
        rms = straight(c, a.straight_px)
        if rms is not None:
            c["excluded"], c["straight_rms"] = f"곧은 선(직선 벗어남 {rms} px)", rms
            straights.append(c)
    kept = [c for c in kept if "straight_rms" not in c]
    # 밝기 기반 추정 폭: 영상 1픽셀 크기를 알므로 바로 mm (crack_width.py, 픽셀보다 가는 폭까지)
    cp.add_widths(img, kept + horiz + straights + (excluded if a.all else []), a.gsd_mm)
    out = []
    for c in kept + horiz + straights + (excluded if a.all else []):
        lines = [simplify(ln) for ln in trace(c["skeleton_px"])]
        out.append({"status": c.get("status", "제외"), "excluded": c.get("excluded", ""),
                    "horizontal": "horiz_deg" in c, "horiz_deg": c.get("horiz_deg"),
                    "straight": "straight_rms" in c, "straight_rms": c.get("straight_rms"),
                    "width_max_mm": round(c["width_max_mm"], 2), "width_avg_mm": round(c["width_avg_mm"], 2),
                    "width_est_mm": None if c.get("width_est_mm") is None else round(c["width_est_mm"], 3),
                    "width_est_max_mm": None if c.get("width_est_max_mm") is None else round(c["width_est_max_mm"], 3),
                    "type": c["type"], "conf": round(c["conf"], 3), "p_crack": c.get("p_crack"),
                    "lines": [ln for ln in lines if len(ln) >= 2]})
    out.sort(key=lambda c: -sum(len(ln) for ln in c["lines"]))
    H, W = img.shape[:2]
    json.dump({"image": str(a.image), "size": [W, H], "gsd_mm": a.gsd_mm, "model": Path(args.model).name,
               "conf": args.conf, "scales": scales, "horiz_deg": a.horiz_deg, "straight_px": a.straight_px, "verifier": Path(args.verifier).name if verifier else None,
               "seconds": round(time.time() - t0, 1), "cracks": out},
              open(a.out, "w", encoding="utf-8"), ensure_ascii=False)
    ok = [c for c in out if not c["excluded"]]
    print(f"균열 {len(ok)}개 (균열 {sum(c['status'] == '균열' for c in ok)}, "
          f"검토필요 {sum(c['status'] == '검토필요' for c in ok)}), 수평선 제외 {len(horiz)}개 "
          f"(기준 {a.horiz_deg:g}°), 곧은 선 제외 {len(straights)}개 (기준 {a.straight_px:g} px), "
          f"제외 {len(excluded)}개, "
          f"{W}x{H}px, {time.time() - t0:.0f}s -> {a.out}", flush=True)


if __name__ == "__main__":
    main()
