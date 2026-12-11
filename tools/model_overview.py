"""세운 모델을 한 장의 그림으로 본다 (2026-11-17): 카메라 위치(촬영 순서로 색)와 SfM 점을 위·옆에서 본 모습.

덩어리를 이은 모델이 멀쩡한지 (같은 면이 두 겹으로 나오거나, 카메라 길이 갑자기 뛰거나, 한쪽이 기울지 않았는지) 눈으로 보려는 것.
  python tools\\model_overview.py <세운 모델 폴더> <out.png> [--title 글]
세운 모델 폴더 = piece_align.py 가 만든 것 (opensfm\\reconstruction.json, sparse_points.ply, piece_align.json).
"""
import argparse
import json
import re
import sys
from pathlib import Path

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import open3d as o3d  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def shot_key(name):
    m = re.match(r".*?_(\d{14})_(\d+)", name)
    return (m.group(1), int(m.group(2))) if m else (name, 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("out")
    ap.add_argument("--title", default=None)
    ap.add_argument("--max-points", type=int, default=120000)
    args = ap.parse_args()
    model = Path(args.model)
    rec = json.load(open(model / "opensfm" / "reconstruction.json"))[0]
    names = sorted(rec["shots"], key=shot_key)
    C, D = [], []
    for n in names:
        s = rec["shots"][n]
        R = cv2.Rodrigues(np.array(s["rotation"], float))[0]
        C.append(-R.T @ np.array(s["translation"], float))
        D.append(R.T @ np.array([0, 0, 1.0]))
    C, D = np.array(C), np.array(D)
    pts = np.zeros((0, 3))
    ply = model / "sparse_points.ply"
    if ply.exists():
        pts = np.asarray(o3d.io.read_point_cloud(str(ply)).points)
        if len(pts) > args.max_points:
            pts = pts[np.random.default_rng(0).choice(len(pts), args.max_points, replace=False)]
    pa = {}
    if (model / "piece_align.json").exists():
        pa = json.load(open(model / "piece_align.json", encoding="utf-8"))
    sizes = [p.get("photos") for p in pa.get("pieces", [])]

    try:
        plt.rcParams["font.family"] = "Malgun Gothic"
        plt.rcParams["axes.unicode_minus"] = False
    except Exception:
        pass
    fig, axes = plt.subplots(1, 3, figsize=(24, 9), dpi=90)
    order = np.arange(len(names))
    step = np.linalg.norm(np.diff(C, axis=0), axis=1) if len(C) > 1 else np.zeros(0)
    views = [(0, 1, "위에서 (동 →, 북 ↑)"), (0, 2, "남쪽에서 (동 →, 높이 ↑)"), (1, 2, "동쪽에서 (북 →, 높이 ↑)")]
    for ax, (a, b, name) in zip(axes, views):
        if len(pts):
            ax.scatter(pts[:, a], pts[:, b], s=0.15, c="0.55", alpha=0.35, linewidths=0, rasterized=True)
        ax.plot(C[:, a], C[:, b], "-", color="0.25", lw=0.3, alpha=0.5)
        sc = ax.scatter(C[:, a], C[:, b], s=7, c=order, cmap="turbo", linewidths=0)
        L = 0.35  # 보는 방향 (m)
        ax.quiver(C[::4, a], C[::4, b], D[::4, a] * L, D[::4, b] * L, angles="xy", scale_units="xy", scale=1, width=0.0012, color="k", alpha=0.45)
        ax.set_aspect("equal")
        ax.set_title(name)
        ax.grid(True, lw=0.3, alpha=0.4)
    fig.colorbar(sc, ax=axes, fraction=0.012, pad=0.01, label="촬영 순서")
    big = int((step > 3.0).sum())
    fig.suptitle((args.title or model.name) + f" - 사진 {len(names)}장, 덩어리 {sizes if sizes else '?'}, SfM 점 {len(pts):,}개(그린 것), "
                 f"이웃한 사진 사이 3 m 넘게 뛴 곳 {big}곳 (단위 m, 모델 좌표)", fontsize=13)
    fig.savefig(args.out, bbox_inches="tight")
    span = C.max(0) - C.min(0)
    print(f"{model.name}: 사진 {len(names)}장, 덩어리 {sizes}, 카메라 범위 동서 {span[0]:.1f} m · 남북 {span[1]:.1f} m · 높이 {span[2]:.1f} m, "
          f"이웃한 사진 사이 거리 중앙값 {np.median(step):.2f} m · 3 m 넘게 뛴 곳 {big}곳 -> {args.out}")


if __name__ == "__main__":
    main()
