r"""
폭 추정 검증 - 폭을 아는 합성 균열로:  python tests\width_validation.py [--n 10] [--detector] [--quick]

실제 콘크리트 사진(사람이 '균열 아님'으로 판정한 타일 - 거푸집 이음·얼룩·결이 그대로 있음)에 폭과 밝기를 아는
굽은 균열을 그려 넣고(retrain/synth_cracks.py: 빛의 양으로 그림, 렌즈 흐림, 둘레 얼룩 띠, JPEG), 실제 분석과
같은 코드로 잰다.

  1 측정만 (기본): 정답 중심선 자리를 탐지 결과로 주고 cp.measure -> cp.add_widths. 탐지 오차를 뺀 폭 측정 정확도.
  2 --detector: 지금 기본 탐지 모델(1배+2배)로 찾고, 정답 중심선과 맞는 조각의 폭을 비교. 폭별로 찾은 비율도.

조건: 픽셀 크기 P2 0.51 / S1 1.07 mm, 정답 폭 0.1~2.0 mm, 폭이 일정한 균열과 길이 방향으로 ±30 % 변하는 균열,
균열 속 밝기 비 rho = 0.25 (프로그램이 가정한 값과 같음) 와 0.1~0.5 무작위 (실제처럼 모름) 두 가지.

결과: docs\폭추정_검증\ (검증_결과.json, 검증_결과.md, 폭추정_검증.png)
주의: 합성 균열은 실제 균열을 흉내 낸 것이다. 균열 게이지로 잰 실제 폭과의 비교가 아니다.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / "retrain"))
import crack_pipeline as cp  # noqa: E402
import crack_width as cw  # noqa: E402
import synth_cracks as S  # noqa: E402

OUT = HERE / "docs" / "폭추정_검증"
GSDS = {"P2": 0.51, "S1": 1.07}
W_MM = (0.1, 0.15, 0.2, 0.3, 0.4, 0.6, 0.8, 1.0, 1.5, 2.0)


def backgrounds(n=80, seed=0):
    import loop as L
    rng = np.random.default_rng(seed)
    tiles = [t for t in L.load_tiles() if t["label"] == "no" and t.get("kind") != "draw"]
    out = []
    for i in rng.permutation(len(tiles)):
        t = tiles[int(i)]
        img = L.read_img(t["img"])
        if img is None or img.shape[:2] != (640, 640) or not S.is_concrete_bg(img):
            continue
        other = L.read_mask(t["other"])
        if other is not None and other.any():
            img = cv2.inpaint(img, cv2.dilate(other.astype(np.uint8), np.ones((7, 7), np.uint8)) * 255, 5, cv2.INPAINT_TELEA)
        out.append(img)
        if len(out) >= n:
            break
    return out


def centerline(rng, size=640, length=520):
    c = rng.uniform(0.35, 0.65, 2) * size
    th = rng.uniform(0, np.pi)
    a = S._walk(rng, c, th, length / 2)
    b = S._walk(rng, c, th + np.pi, length / 2)
    pts = np.vstack([b[::-1], a[1:]])
    inside = (pts >= 8).all(1) & (pts <= size - 9).all(1)
    return pts[inside] if inside.sum() > 50 else pts


def width_profile(rng, n, w_px, shape):
    if shape == "const":
        return np.full(n, w_px)
    s = np.arange(n) * 2.0  # 점 간격 2 px
    period = rng.uniform(150, 300)
    return w_px * (1 + 0.3 * np.sin(2 * np.pi * s / period + rng.uniform(0, 2 * np.pi)))


def truth(w_px, gsd):
    """정답: 대표 폭 = 중앙값, 최대폭 = 상위 90 % (프로그램의 최대폭 정의와 같음; 변화 주기가 10 mm 보다 훨씬 길어 평균 효과 무시)."""
    return float(np.median(w_px)) * gsd, float(np.percentile(w_px, 90)) * gsd


def ideal_mask(pts, size=640):
    m = np.zeros((size, size), np.uint8)
    q = np.round(pts).astype(np.int32)
    cv2.polylines(m, [q.reshape(-1, 1, 2)], False, 1, 1, cv2.LINE_8)
    return cv2.dilate(m, np.ones((3, 3), np.uint8))


def measure_one(img, mask, gsd, args, min_dark=0.0):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    cr = cp.measure(mask, mask.astype(np.float32), gray, gsd, args.min_len_mm / gsd, args.join_px,
                    args.bh_size, args.bh_thr, min_dark)
    if not cr:
        return None
    c = max(cr, key=lambda c: c["length_px"])
    cp.add_widths(img, [c], gsd)
    return c


def run_measure(bgs, args, n, rho_mode, seed):
    rng = np.random.default_rng(seed)
    rows = []
    for site, gsd in GSDS.items():
        for w_mm in W_MM:
            for shape in ("const", "vary"):
                for k in range(n):
                    bg = bgs[int(rng.integers(len(bgs)))]
                    pts = centerline(rng)
                    w = width_profile(rng, len(pts), w_mm / gsd, shape)
                    rho = 0.25 if rho_mode == "matched" else float(rng.uniform(0.1, 0.5))
                    psf = float(rng.uniform(0.5, 0.9))
                    halo = (float(rng.uniform(2, 6)), float(rng.uniform(0.01, 0.04))) if rng.random() < 0.6 else 0
                    img, _ = S.render(bg, [(pts, w)], rng, rho=rho, psf=psf, halo=halo, jpeg=int(rng.uniform(85, 95)))
                    t_med, t_max = truth(w, gsd)
                    c = measure_one(img, ideal_mask(pts), gsd, args)
                    rows.append({"site": site, "gsd": gsd, "w_mm": w_mm, "shape": shape, "rho": round(rho, 3),
                                 "psf": round(psf, 2), "halo": bool(halo), "true_med": round(t_med, 4), "true_max": round(t_max, 4),
                                 "est_med": None if c is None or c.get("width_est_mm") is None else round(c["width_est_mm"], 4),
                                 "est_max": None if c is None or c.get("width_est_max_mm") is None else round(c["width_est_max_mm"], 4),
                                 "pix_max": None if c is None else round(c["width_max_mm"], 4),
                                 "pix_avg": None if c is None else round(c["width_avg_mm"], 4)})
    return rows


def run_detector(bgs, args, n, seed):
    """지금 기본 탐지 모델로 처음부터: 찾은 비율(정답 중심선 길이 중 탐지 마스크 5 px 안) + 맞는 조각의 폭."""
    import loop as L
    cur = L.current()
    from ultralytics import YOLO
    model = YOLO(cur["model"])
    ver = cp.load_verifier(cur["verifier"], args.device)
    a2 = argparse.Namespace(**vars(args))
    if cur.get("min_dark") is not None:
        a2.min_dark = cur["min_dark"]
    rng = np.random.default_rng(seed)
    rows = []
    for site, gsd in GSDS.items():
        for w_mm in W_MM:
            for k in range(n):
                bg = bgs[int(rng.integers(len(bgs)))]
                pts = centerline(rng)
                w = width_profile(rng, len(pts), w_mm / gsd, "const")
                img, _ = S.render(bg, [(pts, w)], rng)  # 학습용과 같은 무작위 조건 (rho 0.1~0.5, 흐림, 얼룩 띠, JPEG)
                t_med, t_max = truth(w, gsd)
                mask, confs = cp.multi_mask(model, img, 640, 128, cur.get("scales") or [640], cur["conf"], args.device)
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                cr = cp.measure(mask, confs, gray, gsd, a2.min_len_mm / gsd, a2.join_px, a2.bh_size, a2.bh_thr, a2.min_dark)
                kept, _ = cp.filter_cracks(img, mask, cr, gsd, a2, ver)
                line = ideal_mask(pts) > 0
                near_true = cv2.dilate(line.astype(np.uint8), np.ones((11, 11), np.uint8)) > 0
                det = np.zeros_like(line)
                best, best_len = None, 0
                for c in kept:
                    sk = np.array(c["skeleton_px"])
                    on = near_true[sk[:, 1], sk[:, 0]].mean()
                    if on >= 0.5:
                        x, y, ww, hh = c["bbox"]
                        det[y:y + hh, x:x + ww] |= mask[y:y + hh, x:x + ww] > 0
                        if c["length_px"] > best_len:
                            best, best_len = c, c["length_px"]
                found = (cv2.dilate(det.astype(np.uint8), np.ones((11, 11), np.uint8)) > 0) & line
                if best is not None:
                    cp.add_widths(img, [best], gsd)
                rows.append({"site": site, "gsd": gsd, "w_mm": w_mm, "true_med": round(t_med, 4), "true_max": round(t_max, 4),
                             "found_frac": round(float(found.sum() / max(line.sum(), 1)), 3),
                             "found_sure": bool(best is not None and best.get("status") == "균열"),
                             "est_max": None if best is None or best.get("width_est_max_mm") is None else round(best["width_est_max_mm"], 4),
                             "pix_max": None if best is None else round(best["width_max_mm"], 4)})
    return rows


def summarize(rows, key_est, key_true):
    out = []
    for site in GSDS:
        for w_mm in W_MM:
            rs = [r for r in rows if r["site"] == site and r["w_mm"] == w_mm]
            if not rs:
                continue
            got = [r for r in rs if r[key_est] is not None]
            if not got:
                out.append({"site": site, "w_mm": w_mm, "n": len(rs), "measured": 0})
                continue
            e = np.array([r[key_est] for r in got]); t = np.array([r[key_true] for r in got])
            err = e - t
            out.append({"site": site, "w_mm": w_mm, "n": len(rs), "measured": len(got),
                        "med_est": round(float(np.median(e)), 3), "q25": round(float(np.percentile(e, 25)), 3),
                        "q75": round(float(np.percentile(e, 75)), 3),
                        "bias_mm": round(float(np.median(err)), 3), "mae_mm": round(float(np.mean(np.abs(err))), 3),
                        "rel_med": round(float(np.median(err / t)), 3),
                        "within_0.1mm": round(float(np.mean(np.abs(err) <= 0.1)), 2),
                        "within_20pct": round(float(np.mean(np.abs(err) <= 0.2 * t)), 2)})
    return out


def table_md(title, summ, show_pix=None):
    lines = [f"### {title}", "", "| 현장 (mm/px) | 정답 폭 (mm) | 잰 수 | 추정 (중앙값) | 중간 50 % 범위 | 치우침 (mm) | ±0.1 mm 안 | ±20 % 안 |"
             + (" 픽셀 방식 (중앙값) |" if show_pix else ""), "|---|---|---|---|---|---|---|---|" + ("---|" if show_pix else "")]
    pix = {(s["site"], s["w_mm"]): s for s in (show_pix or [])}
    for s in summ:
        if not s.get("measured"):
            lines.append(f"| {s['site']} ({GSDS[s['site']]}) | {s['w_mm']} | 0/{s['n']} | - | - | - | - | - |" + (" - |" if show_pix else ""))
            continue
        p = pix.get((s["site"], s["w_mm"]))
        lines.append(f"| {s['site']} ({GSDS[s['site']]}) | {s['w_mm']} | {s['measured']}/{s['n']} | {s['med_est']:.2f} | "
                     f"{s['q25']:.2f}~{s['q75']:.2f} | {s['bias_mm']:+.2f} | {s['within_0.1mm']:.0%} | {s['within_20pct']:.0%} |"
                     + (f" {p['med_est']:.2f} |" if show_pix and p and p.get("measured") else (" - |" if show_pix else "")))
    return lines + [""]


def figure(summ_sets, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = "Malgun Gothic"
    plt.rcParams["axes.unicode_minus"] = False
    fig, axes = plt.subplots(1, 2, figsize=(11, 5), dpi=130)
    styles = {"추정 최대폭 (rho 맞음)": ("#1f6feb", "o"), "추정 최대폭 (rho 모름 0.1~0.5)": ("#8250df", "s"), "픽셀 방식 최대폭": ("#cf222e", "^")}
    for ax, site in zip(axes, GSDS):
        ax.plot([0, 2.1], [0, 2.1], color="#888", lw=1, ls="--", label="정답 = 측정")
        top = max([2.2] + [x["q75"] for summ in summ_sets.values() for x in summ if x["site"] == site and x.get("measured")])
        for name, summ in summ_sets.items():
            s = [x for x in summ if x["site"] == site and x.get("measured")]
            if not s:
                continue
            c, m = styles[name]
            x = np.array([v["w_mm"] for v in s]); y = np.array([v["med_est"] for v in s])
            lo = y - np.array([v["q25"] for v in s]); hi = np.array([v["q75"] for v in s]) - y
            ax.errorbar(x, y, yerr=[lo, hi], color=c, marker=m, ms=5, lw=1.2, capsize=3, label=name)
        ax.set_title(f"{site} (1픽셀 {GSDS[site]} mm)")
        ax.set_xlabel("정답 최대폭 (mm)"); ax.set_ylabel("측정 최대폭 (mm)")
        ax.set_xlim(0, 2.1); ax.set_ylim(0, top * 1.08); ax.grid(alpha=0.3)
        ax.axvline(0.3, color="#2da44e", lw=0.8, ls=":")
    axes[0].legend(fontsize=8, loc="upper left")
    fig.suptitle("폭을 아는 합성 균열(실제 콘크리트 배경)로 잰 폭 - 점: 중앙값, 막대: 중간 50 %", fontsize=11)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10, help="조건마다 균열 수")
    ap.add_argument("--detector", action="store_true", help="탐지 모델로 처음부터 끝까지도 (GPU 권장)")
    ap.add_argument("--quick", action="store_true", help="빠른 확인 (조건마다 2개)")
    a = ap.parse_args()
    n = 2 if a.quick else a.n
    args = cp.build_parser().parse_args(["x"])
    args.device = cp.pick_device("auto")
    t0 = time.time()
    bgs = backgrounds()
    print(f"배경 타일 {len(bgs)}장")
    rows_m = run_measure(bgs, args, n, "matched", seed=1)
    rows_r = run_measure(bgs, args, n, "random", seed=2)
    print(f"측정만 {len(rows_m) + len(rows_r)}개 ({time.time() - t0:.0f} s)")
    res = {"date": time.strftime("%Y-%m-%d %H:%M"), "n_per_cell": n, "n_backgrounds": len(bgs), "rho_assumed": cw.RHO,
           "a_mm": cw.A_MM,
           "measure_matched": {"max": summarize(rows_m, "est_max", "true_max"), "med": summarize(rows_m, "est_med", "true_med"),
                               "pix_max": summarize(rows_m, "pix_max", "true_max")},
           "measure_random": {"max": summarize(rows_r, "est_max", "true_max"), "med": summarize(rows_r, "est_med", "true_med"),
                              "pix_max": summarize(rows_r, "pix_max", "true_max")},
           "rows_matched": rows_m, "rows_random": rows_r}
    if a.detector:
        rows_d = run_detector(bgs, args, n, seed=3)
        det = []
        for site in GSDS:
            for w_mm in W_MM:
                rs = [r for r in rows_d if r["site"] == site and r["w_mm"] == w_mm]
                det.append({"site": site, "w_mm": w_mm, "n": len(rs),
                            "found_frac_med": round(float(np.median([r["found_frac"] for r in rs])), 2),
                            "found_any": round(float(np.mean([r["found_frac"] >= 0.5 for r in rs])), 2),
                            "found_sure": round(float(np.mean([r["found_sure"] for r in rs])), 2)})
        res.update({"detector": det, "detector_max": summarize(rows_d, "est_max", "true_max"),
                    "detector_pix_max": summarize(rows_d, "pix_max", "true_max"), "rows_detector": rows_d})
        print(f"탐지까지 {len(rows_d)}개 ({time.time() - t0:.0f} s)")
    OUT.mkdir(parents=True, exist_ok=True)
    json.dump(res, open(OUT / "검증_결과.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    figure({"추정 최대폭 (rho 맞음)": res["measure_matched"]["max"], "추정 최대폭 (rho 모름 0.1~0.5)": res["measure_random"]["max"],
            "픽셀 방식 최대폭": res["measure_matched"]["pix_max"]}, OUT / "폭추정_검증.png")
    md = ["# 폭 추정 검증 (합성 균열)", "",
          f"- {res['date']}, `python tests\\width_validation.py --n {n}{' --detector' if a.detector else ''}`",
          f"- 실제 콘크리트 타일 {len(bgs)}장(사람이 '균열 아님'으로 판정)에 폭을 아는 굽은 균열을 그려 넣고 실제 분석 코드로 잼. "
          f"조건마다 {n}개 (폭 일정 {n} + 길이 방향 ±30 % 변화 {n}). 렌즈 흐림 0.5~0.9 px, 60 %는 둘레 얼룩 띠, JPEG 85~95.",
          f"- 프로그램이 가정하는 균열 속 밝기 비 RHO = {cw.RHO}, 창 ±{cw.A_MM} mm.",
          "- **주의: 합성 균열이다. 균열 게이지로 잰 실제 폭과의 비교가 아니다.** 실제 균열 속 밝기 비를 모르는 만큼(아래 두 번째 표) 폭이 "
          "비례해서 틀린다: 실제 rho 가 0.1 이면 1.2배, 0.5 이면 0.67배.", ""]
    md += table_md("1. 측정만, rho = 0.25 (가정과 같음) - 추정 최대폭", res["measure_matched"]["max"], res["measure_matched"]["pix_max"])
    md += table_md("1-2. 측정만, rho = 0.25 - 추정 폭(대표, 중앙값)", res["measure_matched"]["med"])
    md += table_md("2. 측정만, rho 0.1~0.5 무작위 (실제처럼 모름) - 추정 최대폭", res["measure_random"]["max"], res["measure_random"]["pix_max"])
    if a.detector:
        md += ["### 3. 탐지 모델로 처음부터 (지금 기본 모델 1배+2배, rho 무작위)", "",
               "| 현장 | 정답 폭 (mm) | 균열 수 | 절반 넘게 찾음 | '균열'(확정)로 찾음 | 찾은 길이 비율 (중앙값) |", "|---|---|---|---|---|---|"]
        for d in res["detector"]:
            md.append(f"| {d['site']} | {d['w_mm']} | {d['n']} | {d['found_any']:.0%} | {d['found_sure']:.0%} | {d['found_frac_med']:.2f} |")
        md += [""] + table_md("3-2. 찾은 균열의 추정 최대폭", res["detector_max"], res["detector_pix_max"])
    md += ["![폭 추정 검증](폭추정_검증.png)", ""]
    (OUT / "검증_결과.md").write_text("\n".join(md), encoding="utf-8")
    print(f"-> {OUT}  ({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
