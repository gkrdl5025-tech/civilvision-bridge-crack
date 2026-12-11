r"""
같은 균열의 '같은 구간'을 거리가 다른 여러 사진에서 잰 폭 비교 (실제 후천교 사진, 정답 없이 일관성만, 11/11):
    python tests\multiview_same_segment.py [runs\HC-P2-SB runs\HC-S1-SB ...] [--windows 1,2,3,4]

tests\multiview_consistency.py 는 사진 조각마다 저장된 폭(그 조각 전체 구간)을 비교해서, 사진마다 균열의 다른 구간을 잡으면
(먼 사진은 가는 부분을 못 잡는 등) 방법과 상관없는 차이가 섞인다. 여기서는
1. 같은 3D 균열로 묶인 사진 조각마다 중심선 지점별 추정 폭을 사진에서 다시 재고 (crack_width 와 같은 계산, 창 ±A_MM, 그 사진의
   실제 픽셀 크기 = project_to_3d 의 member_widths[0]),
2. 지점을 그 사진의 광선으로 3D 메쉬에 투영해,
3. 픽셀 크기가 15 % 넘게 다른 두 사진이 함께 잡은 구간(3D TOL 안)만으로 폭 중앙값을 비교한다.
기울기 = log(먼 사진 폭 / 가까운 사진 폭) 을 log(픽셀 크기 비) 에 맞춘 값 (원점 지남, 균열마다 같은 무게, 95 % 는 균열 단위 복원추출).
0 = 촬영 거리와 무관. 결과: docs\폭추정_검증\여러사진_같은구간.json, .md
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HERE), str(HERE / "tests")]
OUT = HERE / "docs" / "폭추정_검증"
TOL = 0.02  # 같은 지점으로 보는 3D 거리 (m)


def slope(pairs, key, n_boot=1000):
    by = defaultdict(list)
    for c, x, ys in pairs:
        if ys.get(key) is not None and np.isfinite(ys[key]):
            by[c].append((x, ys[key]))
    cr = list(by)
    if len(cr) < 5:
        return None

    def b(idx):
        num = den = 0.0
        for i in idx:
            v = by[cr[i]]
            num += sum(x * y for x, y in v) / len(v)
            den += sum(x * x for x, _ in v) / len(v)
        return num / max(den, 1e-12)
    rng = np.random.default_rng(0)
    bs = [b(rng.integers(0, len(cr), len(cr))) for _ in range(n_boot)]
    return {"slope": round(b(range(len(cr))), 3), "lo": round(float(np.percentile(bs, 2.5)), 3),
            "hi": round(float(np.percentile(bs, 97.5)), 3), "cracks": len(cr)}


def run(work, windows):
    import open3d as o3d
    from scipy.spatial import cKDTree
    import crack_pipeline as cp
    import crack_width as cw
    import multiview_consistency as MV
    import project_to_3d as P3
    work = Path(work)
    elem, cs = MV.load(work)
    odm = Path((work / "odm_project.txt").read_text(encoding="utf-8").strip())
    rec, mesh, _, _ = P3.load_odm(odm)
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
    sel = [c for c in cs if 2 <= len(c["member_widths"]) <= MV.MAX_MEMBERS
           and len(g := [m[0] for m in c["member_widths"] if m[0]]) >= 2 and max(g) / min(g) >= 1.15]
    need = {s for c in sel for _, s in c["members"]}

    def hook(d):  # 필요한 조각만 중심선을 남김 (2D 결과 전체는 메모리 수 GB)
        if "skeleton_px" in d:
            return {"id": d["id"], "sk": np.asarray(d["skeleton_px"], float), "wmax": d["width_max_mm"]} \
                if d.get("id") in need else {"id": d.get("id")}
        return d
    d2 = json.load(open(work / "2d" / f"{elem}_cracks.json", encoding="utf-8"), object_hook=hook)
    import paths
    folder = Path(paths.photo_dir(d2["summary"]["사진폴더"]))  # 데이터 폴더가 옮겨졌으면 지금 위치 (2026-11-17)
    by_photo = {ph["photo"]: ph for ph in d2["photos"]}
    jobs = defaultdict(list)
    for c in sel:
        for (photo, sid), m in zip(c["members"], c["member_widths"]):
            if m[0]:
                jobs[photo].append((c["id"], sid, m[0]))
    meas = {}
    for k, (photo, items) in enumerate(jobs.items(), 1):
        ph, shot = by_photo.get(photo), rec["shots"].get(photo)
        if ph is None or shot is None:
            continue
        S = P3.Shot(shot, rec["cameras"][shot["camera"]])
        img = cp.imread(folder / photo)
        if ph.get("rotated_180"):
            img = cv2.rotate(img, cv2.ROTATE_180)
        lin = cw.linear_gray(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
        H, W = lin.shape
        crk = {c["id"]: c for c in ph["cracks"] if "sk" in c}
        for cid, sid, g in items:
            c2 = crk.get(sid)
            if c2 is None:
                continue
            wins = {"지금(±A_MM)": cw.window_px(g, c2["wmax"] / ph["gsd_mm"])}
            wins.update({f"±{a:g} mm": max(1.5, a / g) for a in windows})
            amax = max(wins.values())
            pts, s, prof = cw._profiles(lin, c2["sk"], amax + max(2.0, cw.BG_RATIO * amax) + 1.0, every=1, max_pts=600)
            if prof is None:
                continue
            vals, good = {}, None
            for name, a in wins.items():
                ok, wpx = cw._deficit(s, prof, a, max(2.0, cw.BG_RATIO * a))
                if not len(ok):
                    break
                vals[name] = wpx * g / (1 - cw.RHO)
                good = ok if good is None else good & ok
            if good is None or len(vals) < len(wins) or good.sum() < 5:
                continue
            px = pts[good]
            if ph.get("rotated_180"):  # 측정은 180° 돌린 사진 기준, ODM 은 원본 기준
                px = np.column_stack([W - 1 - px[:, 0], H - 1 - px[:, 1]])
            d = S.rays(px)
            t = scene.cast_rays(o3d.core.Tensor(np.hstack([np.repeat(S.center[None], len(d), 0), d]).astype(np.float32)))["t_hit"].numpy()
            hit = np.isfinite(t)
            if hit.sum() < 5:
                continue
            meas[(cid, photo, sid)] = (S.center + d[hit] * t[hit, None], {n: v[good][hit] for n, v in vals.items()}, g)
        if k % 50 == 0:
            print(f"  {elem} 사진 {k}/{len(jobs)}", flush=True)
    per = defaultdict(list)
    for (cid, _, _), v in meas.items():
        per[cid].append(v)
    names = list(next(iter(meas.values()))[1]) if meas else []
    pairs, pairs_all, cover = [], [], []
    for cid, ms in per.items():
        for i in range(len(ms)):
            for j in range(len(ms)):
                (Pi, vi, gi), (Pj, vj, gj) = ms[i], ms[j]
                if not gj / gi >= 1.15:  # i = 가까운(픽셀이 작은) 사진
                    continue
                x = float(np.log(gj / gi))
                key = names[0]
                mi, mj = np.median(vi[key]), np.median(vj[key])
                if mi > 0 and mj > 0:
                    pairs_all.append((cid, x, {key: float(np.log(mj / mi))}))
                ci = np.isfinite(cKDTree(Pj).query(Pi, distance_upper_bound=TOL)[0])
                cj = np.isfinite(cKDTree(Pi).query(Pj, distance_upper_bound=TOL)[0])
                if ci.sum() < 5 or cj.sum() < 5:
                    continue
                ys = {}
                for n in names:
                    a_, b_ = np.median(vi[n][ci]), np.median(vj[n][cj])
                    ys[n] = float(np.log(b_ / a_)) if a_ > 0 and b_ > 0 else None
                pairs.append((cid, x, ys))
                if (~ci).sum() >= 5:
                    cover.append((float(ci.mean()), float(np.median(vi[key][ci])), float(np.median(vi[key][~ci]))))
    cv = np.array(cover) if cover else np.zeros((0, 3))
    return elem, {
        "pieces": len(meas), "cracks": len(per), "pairs_same": len(pairs),
        "slope_whole_piece": slope(pairs_all, names[0]) if names else None,
        "slope_same_segment": {n: slope(pairs, n) for n in names},
        "near_points_seen_by_far": round(float(np.median(cv[:, 0])), 3) if len(cv) else None,
        "near_width_seen_vs_unseen_mm": [round(float(np.median(cv[:, 1])), 3), round(float(np.median(cv[:, 2])), 3)] if len(cv) else None,
        "width_level_mm": {n: round(float(np.median([np.median(v[1][n]) for v in meas.values()])), 3) for n in names},
    }


def main():
    ap = argparse.ArgumentParser(description="같은 구간 여러 사진 폭 비교")
    ap.add_argument("runs", nargs="*", default=[str(HERE / "runs" / "HC-P2-SB"), str(HERE / "runs" / "HC-S1-SB")])
    ap.add_argument("--windows", default="1,2,3,4", help="함께 비교할 창 반폭 (mm)")
    a = ap.parse_args()
    windows = [float(v) for v in a.windows.split(",") if v]
    res = {}
    for r in a.runs:
        elem, res_e = run(r, windows)
        res[elem] = res_e
        print(json.dumps({elem: res_e}, ensure_ascii=False, indent=1))
    OUT.mkdir(parents=True, exist_ok=True)
    json.dump(res, open(OUT / "여러사진_같은구간.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    fmt = lambda s: "-" if not s else f"{s['slope']:+.2f} ({s['lo']:+.2f}~{s['hi']:+.2f}), 균열 {s['cracks']}"  # noqa: E731
    md = ["# 같은 균열의 같은 구간을 여러 사진에서 잰 폭 (실제 사진)", "",
          "- `python tests\\multiview_same_segment.py` - 사진 조각마다 지점별 추정 폭을 다시 재고 3D 로 투영해, 두 사진이 함께 잡은 "
          f"구간({TOL * 100:g} cm 안)만 비교. 기울기 0 = 촬영 거리와 무관 (원점 지나는 기울기, 균열마다 같은 무게, 95 % 는 균열 단위 복원추출).",
          "- 조각 전체 구간 비교(`multiview_consistency.py`)는 사진마다 잡은 구간이 달라 방법과 상관없는 차이가 섞인다.", ""]
    for elem, r in res.items():
        md += [f"## {elem}", "",
               f"- 사진 조각 {r['pieces']}개, 3D 균열 {r['cracks']}개, 같은 구간 짝 {r['pairs_same']}개",
               f"- 조각 전체 구간 중앙값 기울기: {fmt(r['slope_whole_piece'])}",
               f"- 가까운 사진 지점 중 먼 사진도 잡은 비율 중앙값 {r['near_points_seen_by_far']}, 그 폭 중앙값 "
               f"(먼 사진도 잡은 지점 / 못 잡은 지점) {r['near_width_seen_vs_unseen_mm']} mm", "",
               "| 창 | 같은 구간 기울기 (95 %) | 조각 폭 중앙값 (mm) |", "|---|---|---|"]
        md += [f"| {n} | {fmt(s)} | {r['width_level_mm'][n]} |" for n, s in r["slope_same_segment"].items()]
        md.append("")
    (OUT / "여러사진_같은구간.md").write_text("\n".join(md), encoding="utf-8")
    print(f"-> {OUT / '여러사진_같은구간.md'}")


if __name__ == "__main__":
    main()
