r"""
측량 좌표가 없는 성과품(.3sm, 임의 지역 좌표 'AnywhereXYZ')을 우리 모델 좌표에 맞춘다 (2026-11-30).
대상: 공모전\프로그램\Production_1.3sm (8/22 작업, 10/11 받음) - P2 교각 두 개(상행·하행)가 함께 든 모델. 11/23 에 받은 측량 좌표 모델에는
하행 P2 가 없어서, P2 교량부(HC-P2-BR)의 하행 쪽 절반과 P2 하행(HC-P2-SB)에 쓸 수 있는 성과품은 이것뿐.

  python tools\ref3d_register_local.py <임의 좌표 .3sm> runs_full\HC-P2-BR --anchor <측량 좌표 .3sm (같은 교각이 든 것)> [--out <json>]
  -> <work>\결과\ref3d\local_align.json : 임의 좌표 -> 우리 모델 좌표 닮음 변환 (4x4, 축척 포함) + 확인 숫자

방법 (모양만으로 - 카메라 자세·기준점이 없음):
 1) 축척: 교각 기둥 단면(가운데 높이에서 자른 네모)의 두 변을 측량 좌표 모델의 같은 기둥과 견줌
 2) 처음 자세: 임의 좌표의 연직(기둥 축, 교각 머리가 있는 쪽이 위)과 두 교각을 잇는 방향을 우리 좌표의 연직·두 교각 방향에 맞춤.
    두 교각이 거의 같은 모양이라 어느 쪽이 상행인지 두 가지(180° 돌린 것)를 모두 해 봄
 3) 다듬기: 축척까지 푸는 ICP (점-점, 거리 문턱을 줄여 가며). 맞출 곳 = 측량 좌표 모델(상행 교각·거더·바닥) + 우리 사진 모델(두 교각 머리).
    두 가지 가운데 잘 맞는 쪽을 고름 (맞은 점 비율·남은 거리)
 4) 확인: 맞춘 뒤 측량 좌표 모델 표면까지의 거리(겹치는 곳), 우리 균열 선에서 맞춘 표면까지의 거리 - ref3d_from_sm.py 가 다시 잰다.
.3sm 은 읽기 전용. 결과가 틀리면 균열 선이 엉뚱한 면에 얹히므로, 4) 의 숫자가 나쁘면 쓰지 말 것 (json 의 'ok').
"""
import argparse
import json
import sys
import time
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tools"))


def read_points(sm, depth, lo=None, hi=None, max_pts=None):
    """그 깊이의 노드(+ 더 얕은 잎) 점 전부. lo~hi 를 주면 그 상자 안만."""
    import sm_to_obj as SM
    con = SM.open_ro(sm)
    root, kids, node = SM.tree(con)
    out = []
    for nid in SM.cut(root, kids, node, depth):
        r = con.execute("select PointData from SMPoint where NodeId=?", (nid,)).fetchone()
        if r and r[0]:
            p = np.frombuffer(zlib.decompress(r[0]), "<f8").reshape(-1, 3)
            if lo is not None:
                p = p[np.all((p >= lo) & (p <= hi), axis=1)]
            if len(p):
                out.append(p)
    con.close()
    P = np.vstack(out)
    if max_pts and len(P) > max_pts:
        P = P[np.random.default_rng(0).choice(len(P), max_pts, replace=False)]
    return P


def rect(q):
    """점들의 가장 작은 네모: (가운데 xy, (짧은 변, 긴 변), 긴 변 방향 단위 벡터)."""
    import cv2
    # 기둥에 붙은 통로·받침·떠 있는 점 몇 개가 네모를 크게 늘린다 (11/30: 기둥 2.15 가 8.63 으로 나옴) -> 점을 격자에 뿌려
    # 점이 촘촘한 칸만 남기고, 그 가운데 가장 큰 이어진 덩어리(기둥 둘레)로 네모를 잰다
    q = q.astype(np.float32)
    lo, hi = np.percentile(q, 1, 0), np.percentile(q, 99, 0)
    cell = float(max(hi - lo)) / 120
    o = lo - 5 * cell
    n = int(np.ceil(float(max(hi - lo)) / cell)) + 11
    ij = np.floor((q - o) / cell).astype(int)
    ij = ij[(ij >= 0).all(1) & (ij < n).all(1)]
    img = np.zeros((n, n), np.float32)
    np.add.at(img, (ij[:, 1], ij[:, 0]), 1)
    occ = (img >= max(2.0, 0.2 * float(np.median(img[img > 0])))).astype(np.uint8)
    num, lab, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(occ, np.ones((3, 3), np.uint8)), connectivity=8)
    if num > 1:
        k = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        ys, xs = np.nonzero((lab == k) & (occ > 0))
        q = (np.column_stack([xs, ys]).astype(np.float32) + 0.5) * cell + o
    (cx, cy), (w, h), a = cv2.minAreaRect(q)
    ang = np.radians(a)
    u, v = np.array([np.cos(ang), np.sin(ang)]), np.array([-np.sin(ang), np.cos(ang)])  # w 방향, h 방향
    return np.array([cx, cy]), (min(w, h), max(w, h)), (u if w >= h else v)


def columns_local(P):
    """임의 좌표 모델에서: 연직 축(기둥 방향), 위쪽 부호, 두 기둥의 단면 네모. 기둥 = 가로 넓이가 가장 좁은 높이 구간."""
    # 연직 축 = 세 축 가운데, 층별 가로 넓이가 좁은 구간이 길게 이어지는 축 (기둥이 그 축을 따라 섬)
    best = None
    for ax in range(3):
        oth = [k for k in range(3) if k != ax]
        zs = np.linspace(P[:, ax].min(), P[:, ax].max(), 41)
        area = []
        for a, b in zip(zs[:-1], zs[1:]):
            p = P[(P[:, ax] >= a) & (P[:, ax] < b)]
            area.append(np.inf if len(p) < 200 else float(np.prod(np.percentile(p[:, oth], 98, 0) - np.percentile(p[:, oth], 2, 0))))
        area = np.array(area)
        # 좁은 층 = 넓은 층(위 10 %)의 0.3 배 아래. 가운데값과 견주면 기둥이 높이의 절반을 차지할 때 기준이 기둥 넓이로 내려가 못 찾는다
        # (11/30 8월 성과품: 가운데값 44 - 기둥 층 19, 넓은 층 100~190)
        thin = area < 0.3 * np.nanpercentile(area[np.isfinite(area)], 90)
        idx = np.nonzero(thin)[0]
        # 이어진 구간 (세 층까지 끊겨도 같은 구간 - 기둥에 붙은 통로·배관이 있는 층)
        groups = np.split(idx, np.nonzero(np.diff(idx) > 4)[0] + 1) if len(idx) else []
        g = max(groups, key=len) if groups else np.array([], int)
        # 모델 끝에 걸린 구간(점이 드문 가장자리)은 기둥이 아님
        inner = len(g) and g[0] > 0 and g[-1] < len(area) - 1
        run = len(g) if inner else 0
        if best is None or run > best[0]:
            best = (run, ax, zs, g)
    run, ax, zs, g = best
    if run < 4:
        raise SystemExit("기둥 구간을 찾지 못함 (세 축 어디에도 가로 넓이가 좁은 층이 이어지지 않음)")
    oth = [k for k in range(3) if k != ax]
    z0, z1 = zs[g[0]], zs[g[-1] + 1]
    # 단면은 좁은 층이 끊기지 않고 가장 길게 이어진 곳의 가운데에서 (통로가 붙은 층을 피함)
    solid = max(np.split(g, np.nonzero(np.diff(g) > 1)[0] + 1), key=len)
    zm, hw = (zs[solid[0]] + zs[solid[-1] + 1]) / 2, 0.25 * (zs[solid[-1] + 1] - zs[solid[0]])
    mid = P[(P[:, ax] > zm - hw) & (P[:, ax] < zm + hw)][:, oth]
    # 두 기둥으로 가름: 가장 길게 퍼진 방향의 가운데에서
    c = mid.mean(0)
    d = np.linalg.svd(mid - c, full_matrices=False)[2][0]
    side = (mid - c) @ d > 0
    ra, rb = rect(mid[~side]), rect(mid[side])
    # 위쪽: 기둥 구간 바깥에서 점이 훨씬 넓게 퍼진 쪽이 바닥(땅), 반대쪽이 교각 머리 -> 머리 쪽이 위
    below, above = P[P[:, ax] < z0][:, oth], P[P[:, ax] > z1][:, oth]
    spread = lambda q: 0.0 if len(q) < 100 else float(np.prod(np.percentile(q, 99, 0) - np.percentile(q, 1, 0))) * len(q)  # noqa: E731
    up = -1.0 if spread(above) > spread(below) else 1.0  # 점이 훨씬 많고 넓은 쪽 = 땅
    return ax, oth, up, (z0, z1), ra, rb


def similarity(s, R, t):
    T = np.eye(4)
    T[:3, :3] = s * R
    T[:3, 3] = t
    return T


def main():
    ap = argparse.ArgumentParser(description="임의 좌표 성과품(.3sm)을 우리 모델 좌표에 맞춤")
    ap.add_argument("sm")
    ap.add_argument("work")
    ap.add_argument("--anchor", required=True, help="같은 교각이 든 측량 좌표 .3sm")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    import open3d as o3d
    import trimesh
    import ref3d_from_sm as R3
    t0 = time.time()
    work = Path(a.work).resolve()
    out = Path(a.out) if a.out else work / "결과" / "ref3d" / "local_align.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    s_m, R_m, t_m, _, B = R3.fit_model_to_tm(work)  # 우리 모델 -> EPSG:5187

    # 맞출 곳 (우리 모델 좌표): 측량 좌표 모델의 이 부재 둘레 + 우리 사진 모델
    lo, hi = np.percentile(B, 1, 0) - 8, np.percentile(B, 99, 0) + 8
    lo[2], hi[2] = -1e9, 1e9
    A = ((read_points(a.anchor, 5, lo, hi) - t_m) @ R_m) / s_m
    own = trimesh.load(work / "결과" / "viewer" / "model.glb", process=False)
    own = trimesh.util.concatenate(list(own.geometry.values())) if isinstance(own, trimesh.Scene) else own
    O = np.asarray(own.vertices, float)
    print(f"맞출 곳: 측량 좌표 모델 {len(A):,}점, 우리 사진 모델 {len(O):,}점", flush=True)

    # 측량 좌표 모델의 기둥 (우리 좌표): 가운데 높이 단면
    zc = np.percentile(A[:, 2], 2) + 0.35 * (np.percentile(O[:, 2], 2) - np.percentile(A[:, 2], 2)) + 2.0
    sl = A[np.abs(A[:, 2] - zc) < 0.4]
    c0 = np.median(sl[:, :2], 0)
    sl = sl[np.linalg.norm(sl[:, :2] - c0, axis=1) < 3.5]
    ca, (wa, ha), da = rect(sl[:, :2])
    # 임의 좌표 모델
    P = read_points(a.sm, 5)
    ax, oth, up, (z0, z1), ra, rb = columns_local(P)
    s0 = float(np.mean([wa / np.mean([ra[1][0], rb[1][0]]), ha / np.mean([ra[1][1], rb[1][1]])]))
    print(f"임의 좌표: 연직 축 {'xyz'[ax]} ({'+' if up > 0 else '-'} 가 위), 기둥 구간 {z0:.2f}~{z1:.2f}, 기둥 단면 {ra[1]} · {rb[1]}", flush=True)
    print(f"측량 좌표 기둥 단면 ({wa:.2f}, {ha:.2f}) m -> 처음 축척 {s0:.4f} (변마다 {wa / np.mean([ra[1][0], rb[1][0]]):.4f}, "
          f"{ha / np.mean([ra[1][1], rb[1][1]]):.4f})", flush=True)

    # 임의 좌표의 세 축 -> (가로1, 가로2, 연직) 순서로 놓고 위가 + 가 되게 (오른손 좌표 유지)
    perm = np.zeros((3, 3))
    perm[0, oth[0]], perm[1, oth[1]], perm[2, ax] = 1, 1, up
    if np.linalg.det(perm) < 0:
        perm[0] *= -1
    Pl = P @ perm.T
    fix = lambda r: (r[0] * np.array([perm[0, oth[0]], 1.0]), r[1], r[2] * np.array([perm[0, oth[0]], 1.0]))  # noqa: E731
    ra, rb = fix(ra), fix(rb)
    pair = rb[0] - ra[0]
    pair_len = float(np.linalg.norm(pair))
    top_l = (z1 if up > 0 else -z0)  # 기둥 꼭대기(머리 시작)의 연직 값, 위가 + 인 좌표에서
    # 우리 좌표에서 기둥 꼭대기: 단면 넓이가 커지기 시작하는 높이
    zs = np.arange(zc, np.percentile(A[:, 2], 99), 0.25)
    wid = [np.ptp(A[(np.abs(A[:, 2] - z) < 0.15) & (np.linalg.norm(A[:, :2] - ca, axis=1) < 6)][:, :2] @ da) if
           ((np.abs(A[:, 2] - z) < 0.15) & (np.linalg.norm(A[:, :2] - ca, axis=1) < 6)).sum() > 50 else np.nan for z in zs]
    wid = np.array(wid)
    grow = np.nonzero(wid > 1.15 * np.nanmedian(wid[:6]))[0]
    top_m = float(zs[grow[0]]) if len(grow) else float(np.percentile(O[:, 2], 5))
    print(f"두 교각 사이 {pair_len:.3f} (임의) = {pair_len * s0:.2f} m, 기둥 꼭대기: 임의 {top_l:.2f} / 우리 좌표 {top_m:.2f} m", flush=True)

    tgt = np.vstack([A, O])
    pc_t = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(tgt)).voxel_down_sample(0.05)
    pc_a = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(A)).voxel_down_sample(0.05)
    src = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(Pl)).voxel_down_sample(0.05 / s0)
    est = o3d.pipelines.registration.TransformationEstimationPointToPoint(with_scaling=True)
    tries = []
    for name, anchor_rect, sign in (("임의 좌표의 첫째 기둥 = 측량 좌표 기둥", ra, 1.0), ("둘째 기둥 = 측량 좌표 기둥", rb, -1.0)):
        for long_dir in (da, -da):  # 두 교각을 잇는 방향 = 기둥 긴 변 방향의 어느 쪽인지도 두 가지
            d_l = sign * pair / pair_len  # 임의 좌표에서 '맞춘 기둥 -> 다른 기둥'
            d_m = long_dir
            th = np.arctan2(d_m[1], d_m[0]) - np.arctan2(d_l[1], d_l[0])
            Rz = np.array([[np.cos(th), -np.sin(th), 0], [np.sin(th), np.cos(th), 0], [0, 0, 1.0]])
            t = np.array([*ca, top_m]) - s0 * Rz @ np.array([*anchor_rect[0], top_l])
            T = similarity(s0, Rz, t)
            for dist in (1.0, 0.4, 0.15, 0.06):
                r = o3d.pipelines.registration.registration_icp(src, pc_t, dist, T, est,
                                                                o3d.pipelines.registration.ICPConvergenceCriteria(max_iteration=60))
                T = r.transformation
            ev = o3d.pipelines.registration.evaluate_registration(src, pc_t, 0.06, T)
            ev_a = o3d.pipelines.registration.evaluate_registration(pc_a, src.__copy__().transform(T), 0.06, np.eye(4))
            sc = float(np.cbrt(np.linalg.det(T[:3, :3])))
            tries.append({"name": name, "dir": "긴 변 +" if long_dir is da else "긴 변 -", "T": T, "fit": float(ev.fitness),
                          "rmse": float(ev.inlier_rmse), "anchor_fit": float(ev_a.fitness), "anchor_rmse": float(ev_a.inlier_rmse), "scale": sc})
            print(f"  {name} · {tries[-1]['dir']}: 맞은 점 {ev.fitness * 100:.1f} % (남은 거리 {ev.inlier_rmse * 100:.1f} cm), "
                  f"측량 좌표 모델 쪽에서 {ev_a.fitness * 100:.1f} % ({ev_a.inlier_rmse * 100:.1f} cm), 축척 {sc:.4f}", flush=True)
    tries.sort(key=lambda r: -(r["fit"] + r["anchor_fit"]))
    best, second = tries[0], tries[1]
    T = best["T"] @ np.vstack([np.hstack([perm, np.zeros((3, 1))]), [0, 0, 0, 1]])  # 원래 임의 좌표 -> 우리 모델 좌표
    ok = best["anchor_fit"] > 0.5 and (best["fit"] + best["anchor_fit"]) - (second["fit"] + second["anchor_fit"]) > 0.05
    res = {"made": time.strftime("%Y-%m-%d %H:%M"), "made_by": "tools/ref3d_register_local.py", "source": Path(a.sm).name,
           "anchor": Path(a.anchor).name, "to": "우리 모델 좌표 (viewer\\cracks.json 과 같음)", "T": T.tolist(),
           "scale": best["scale"], "scale_from_column": s0, "chosen": f"{best['name']} · {best['dir']}", "ok": bool(ok),
           "fit_pct": round(best["fit"] * 100, 1), "rmse_cm": round(best["rmse"] * 100, 2),
           "anchor_fit_pct": round(best["anchor_fit"] * 100, 1), "anchor_rmse_cm": round(best["anchor_rmse"] * 100, 2),
           "tries": [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items() if k != "T"} for r in tries],
           "note": "맞은 점 = 6 cm 안에 짝이 있는 점의 비율. anchor = 측량 좌표 모델의 점 가운데 맞춘 모델 6 cm 안에 있는 비율 (겹치는 교각이 잘 맞는지)",
           "seconds": round(time.time() - t0, 1)}
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"고름: {res['chosen']} · 축척 {res['scale']:.4f} · 믿을 만함 {ok} -> {out}", flush=True)


if __name__ == "__main__":
    main()
