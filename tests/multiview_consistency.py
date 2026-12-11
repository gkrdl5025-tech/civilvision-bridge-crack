r"""
같은 균열을 여러 사진에서 잰 폭이 얼마나 맞는가 (실제 후천교 사진, 정답 없이 일관성만):
    python tests\multiview_consistency.py [runs\HC-P2-SB runs\HC-S1-SB ...]

3D 단계(project_to_3d.py)는 여러 사진에 찍힌 같은 균열을 하나로 묶고, 사진마다 그 사진의 실제 픽셀 크기(촬영 거리 / 초점거리)로
폭을 잰다(member_widths). 같은 균열인데 가까이서 찍은 사진(픽셀이 작음)과 멀리서 찍은 사진(픽셀이 큼)이 다른 폭을 내면
그 측정은 촬영 거리에 휘둘리는 것이다.

- 기울기 beta: 균열마다 평균을 뺀 log(폭) 을 log(픽셀 크기) 에 맞춘 기울기 (균열별 고정효과 회귀).
  0 = 촬영 거리와 상관없이 같은 폭, 1 = 폭이 픽셀 크기에 비례 (픽셀 개수로 재는 방식이 1픽셀보다 가는 균열에서 보이는 모습).
- 흩어짐: 같은 균열 안에서 사진별 값 / 그 균열 중앙값 의 중간 50 % 범위.
결과: docs\폭추정_검증\여러사진_일치.md, .json, .png
주의: 정답(실측 폭)이 없는 일관성 검사다. 사진마다 균열의 다른 구간이 잡히기도 해서 흩어짐에는 그 차이도 섞여 있다.
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent.parent
OUT = HERE / "docs" / "폭추정_검증"


def load(run):
    run = Path(run)
    js = list((run / "2d" / "3d").glob("*_cracks_3d.json"))
    if not js:
        raise SystemExit(f"3D 결과 없음: {run}")
    d = json.load(open(js[0], encoding="utf-8"))
    cs = [c for c in d["cracks"] if c.get("member_widths")]
    if not cs:
        raise SystemExit(f"사진별 폭(member_widths)이 없음 - project_to_3d.py 를 다시 돌려야 함: {js[0]}")
    return d["summary"]["부재코드"], cs


def fixed_effect_slope(groups):
    """groups: [(log_gsd array, log_w array)] -> 균열별 평균을 뺀 뒤 최소제곱 기울기, 부트스트랩 95 % 범위."""
    xs = [g[0] - g[0].mean() for g in groups]
    ys = [g[1] - g[1].mean() for g in groups]
    ws = [np.full(len(g[0]), 1.0 / len(g[0])) for g in groups]  # 균열마다 같은 무게 (사진이 많은 균열 하나가 좌우하지 않게)

    def slope(idx):
        x = np.concatenate([xs[i] for i in idx]); y = np.concatenate([ys[i] for i in idx])
        w = np.concatenate([ws[i] for i in idx])
        return float((w * x * y).sum() / max((w * x * x).sum(), 1e-12))

    rng = np.random.default_rng(0)
    b = slope(range(len(groups)))
    boots = [slope(rng.integers(0, len(groups), len(groups))) for _ in range(2000)]
    return b, float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


MAX_MEMBERS = 50  # 사진 속 조각이 이보다 많이 묶인 3D 균열은 뺌 (여러 균열·이음이 한 덩어리로 이어진 것 - 11/10 P2 에서 18,200개짜리)


def analyze(cs, min_members=2, min_gsd_ratio=1.15):
    """추정 최대폭·추정 폭·픽셀 최대폭 각각: 기울기, 흩어짐."""
    out = {}
    for key, idx in (("est_max", 2), ("est_med", 1), ("pix_max", 3)):
        groups, ratios, used = [], [], 0
        for c in cs:
            mw = [m for m in c["member_widths"] if m[idx] is not None and m[idx] > 0 and m[0] > 0]
            if len(mw) < min_members or len(c["member_widths"]) > MAX_MEMBERS:
                continue
            g = np.array([m[0] for m in mw]); w = np.array([m[idx] for m in mw])
            ratios.extend((w / np.median(w)).tolist())
            if g.max() / g.min() >= min_gsd_ratio:
                groups.append((np.log(g), np.log(w)))
            used += 1
        r = np.array(ratios)
        b, lo, hi = fixed_effect_slope(groups) if len(groups) >= 5 else (None, None, None)
        out[key] = {"cracks": used, "cracks_for_slope": len(groups),
                    "slope": None if b is None else round(b, 3), "slope_lo": None if lo is None else round(lo, 3),
                    "slope_hi": None if hi is None else round(hi, 3),
                    "ratio_q25": round(float(np.percentile(r, 25)), 3) if len(r) else None,
                    "ratio_q75": round(float(np.percentile(r, 75)), 3) if len(r) else None,
                    "within_25pct": round(float(np.mean(np.abs(r - 1) <= 0.25)), 3) if len(r) else None}
    return out


def figure(per_elem, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = "Malgun Gothic"
    plt.rcParams["axes.unicode_minus"] = False
    fig, axes = plt.subplots(1, len(per_elem), figsize=(5.2 * len(per_elem), 4.6), dpi=130, squeeze=False)
    for ax, (elem, cs) in zip(axes[0], per_elem.items()):
        for idx, name, color in ((3, "픽셀 최대폭", "#cf222e"), (2, "추정 최대폭 (밝기)", "#1f6feb")):
            X, Y = [], []
            for c in cs:
                mw = [m for m in c["member_widths"] if m[idx] is not None and m[idx] > 0 and m[0] > 0]
                if len(mw) < 2 or len(c["member_widths"]) > MAX_MEMBERS:
                    continue
                g = np.array([m[0] for m in mw]); w = np.array([m[idx] for m in mw])
                if g.max() / g.min() < 1.15:
                    continue
                X.extend((g / np.median(g)).tolist()); Y.extend((w / np.median(w)).tolist())
            ax.scatter(X, Y, s=6, alpha=0.25, color=color, label=name)
            if X:
                lx = np.log(np.array(X)); ly = np.log(np.array(Y))
                b = float((lx * ly).sum() / max((lx * lx).sum(), 1e-12))
                xx = np.linspace(min(X), max(X), 20)
                ax.plot(xx, xx ** b, color=color, lw=2, label=f"{name} 기울기 {b:.2f}")
        ax.set_xscale("log"); ax.set_yscale("log")
        ax.set_xlabel("사진의 픽셀 크기 / 그 균열 사진들의 중앙값"); ax.set_ylabel("사진별 폭 / 그 균열 중앙값")
        ax.set_title(f"{elem}: 같은 균열, 다른 촬영 거리")
        ax.axhline(1, color="#888", lw=0.8); ax.grid(alpha=0.3, which="both")
        ax.set_ylim(0.2, 5)
        ax.legend(fontsize=8, loc="upper left")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main():
    runs = sys.argv[1:] or [str(HERE / "runs" / "HC-P2-SB"), str(HERE / "runs" / "HC-S1-SB")]
    per_elem, res = {}, {}
    for r in runs:
        elem, cs = load(r)
        per_elem[elem] = cs
        res[elem] = analyze(cs)
        gs = [m[0] for c in cs for m in c["member_widths"]]
        res[elem]["gsd_mm_q10_q90"] = [round(float(np.percentile(gs, 10)), 3), round(float(np.percentile(gs, 90)), 3)]
        res[elem]["multi_photo_cracks"] = sum(1 for c in cs if len(c["member_widths"]) >= 2)
        res[elem]["all_cracks"] = len(cs)
    OUT.mkdir(parents=True, exist_ok=True)
    json.dump(res, open(OUT / "여러사진_일치.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    figure(per_elem, OUT / "여러사진_일치.png")
    names = {"est_max": "추정 최대폭 (밝기)", "est_med": "추정 폭 (밝기, 대표)", "pix_max": "픽셀 최대폭 (예전 방식)"}
    md = ["# 같은 균열을 여러 사진에서 잰 폭의 일치 (실제 사진)", "",
          "- `python tests\\multiview_consistency.py` - 3D 단계가 같은 균열로 묶은 사진들의 사진별 폭(member_widths)을 비교",
          "- **기울기**: 균열마다 평균을 뺀 log(폭)을 log(사진의 픽셀 크기)에 맞춘 값. 0 = 촬영 거리와 무관, "
          "1 = 폭이 픽셀 크기에 비례 (픽셀 개수로 재면 1픽셀보다 가는 균열이 '1픽셀 폭'으로 나오는 모습). "
          "픽셀 크기가 15 % 넘게 다른 사진이 있는 균열로만 계산, 균열마다 같은 무게, 95 % 범위는 균열 단위 복원추출. "
          f"사진 속 조각이 {MAX_MEMBERS}개 넘게 묶인 3D 균열(여러 균열·이음이 한 덩어리로 이어진 것)은 뺌.",
          "- **흩어짐**: 사진별 값 / 그 균열 중앙값 의 중간 50 % 범위, ±25 % 안에 든 비율.",
          "- 주의: 정답(실측 폭)이 없는 일관성 검사다. 사진마다 균열의 다른 구간이 잡히기도 해서 흩어짐에는 그 차이도 섞여 있다.", ""]
    for elem, r in res.items():
        md += [f"## {elem}", "", f"- 3D 균열 {r['all_cracks']}개 중 2장 이상에서 잰 균열 {r['multi_photo_cracks']}개, "
               f"사진의 픽셀 크기 10~90 %: {r['gsd_mm_q10_q90'][0]}~{r['gsd_mm_q10_q90'][1]} mm", "",
               "| 측정 | 균열 수 (기울기용) | 기울기 (95 % 범위) | 사진별/중앙값 중간 50 % | ±25 % 안 |", "|---|---|---|---|---|"]
        for k in ("est_max", "est_med", "pix_max"):
            v = r[k]
            sl = "-" if v["slope"] is None else f"{v['slope']:+.2f} ({v['slope_lo']:+.2f}~{v['slope_hi']:+.2f})"
            md.append(f"| {names[k]} | {v['cracks']} ({v['cracks_for_slope']}) | {sl} | "
                      f"{v['ratio_q25']:.2f}~{v['ratio_q75']:.2f} | {v['within_25pct']:.0%} |")
        md.append("")
    md += ["![여러 사진 일치](여러사진_일치.png)", ""]
    (OUT / "여러사진_일치.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
