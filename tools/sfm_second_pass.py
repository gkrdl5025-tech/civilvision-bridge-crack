r"""
SfM 2차 매칭 준비 (2026-11-17): 첫 SfM 에서 사진마다 '바라본 지점'을 구해, 그것을 GPS 자리에 넣은 새 OpenSfM 자료 폴더를 만든다

  python tools\sfm_second_pass.py <첫 SfM 의 opensfm 폴더> <만들 opensfm 폴더> [--model <세운 모델 폴더>] [--neighbors 60] [--order 20]
  -> 만든 폴더에서 match_features -> create_tracks -> reconstruct 를 돌린다 (특징점은 첫 SfM 것을 그대로 씀). sfm_only.py --second-pass 가 부른다

왜: 다리 밑에서는 사진 GPS 가 수 m~수십 m 틀리거나 아예 없어서 'GPS 가 가까운 사진끼리 매칭'이 엉뚱한 짝을 고른다. 게다가 OpenSfM 은 exif 에
  방위각(opk)이 있으면 '광축이 땅에 닿는 점'으로 이웃을 고르는데, 옆을 보는 사진에서는 그 점이 사실상 무한히 먼 곳이 된다. 그 결과 가까이서
  같은 면을 봤어도 촬영 시각이 떨어진 사진 묶음끼리는 직접 이어지지 않는다 (후천교 P2 하행 e2: 위치 3 m 안·방향 30° 안인 짝 가운데 시각 차
  15~30분인 짝의 34 % 가 공통 특징점 0개). 그러면 묶음끼리의 상대 위치·축척이 약하게만 정해져 같은 벽이 두 겹으로 놓이고 구간마다 축척이 달라진다.
무엇을: 첫 SfM 의 카메라 자세는 가까운 사진끼리는 대체로 맞으므로, 사진마다 '바라본 지점'을 구해 그 지점이 가까운 사진끼리 매칭 후보가 되게 한다.
  - 기본: 그 사진이 실제로 본 SfM 점들(트랙)의 가운데(중앙값). 덩어리마다 좌표계가 다르므로 덩어리별로 연직(사진 가로축)을 세우고
    카메라 간격으로 크기를 맞춘 뒤 서로 5 km 씩 떨어뜨려 놓는다 (다른 덩어리끼리는 거리로 짝이 되지 않고 촬영 순서 이웃으로만 이어짐)
  - --model 을 주면: 세운 모델의 메쉬에 광선을 쏴 닿은 곳들의 가운데 (실험 e4 가 이 방식 - 여러 덩어리가 한 좌표계에 있음)
  OpenSfM 은 위도·경도만으로(높이 0) 이웃을 고르므로, 벽(연직면)의 위아래가 한 점이 되지 않게 높이를 북쪽으로 밀어 넣은 값(y + z)을 적는다.
  opk 는 지운다. 번들 조정에는 GPS 를 쓰지 않는 설정이라(bundle_use_gps: false) 이 값은 매칭 후보 고르기에만 쓰인다.
  사진 원본·XMP 는 건드리지 않는다 (piece_align.py 는 XMP 의 GPS·고도를 읽으므로 영향 없음).
  첫 SfM 에 정합되지 않은 사진은 촬영 순서로 가장 가까운 정합된 사진의 지점을 빌려 준다 - OpenSfM 은 위치가 없는 사진이 하나라도 있으면
  거리 기준 짝을 하나도 내지 않는다 (pairs_selection.match_candidates_by_distance).
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))


def lookat_from_mesh(model, grid=5):
    """세운 모델의 사진마다 바라본 지점 (지역 좌표, m). 사진 안 grid x grid 자리로 광선을 쏴 메쉬에 닿은 곳들의 중앙값.
    닿지 않는 사진은 그 덩어리의 닿은 거리 중앙값만큼 광축 방향으로 간 곳."""
    import open3d as o3d
    import project_to_3d as P3
    rec, mesh, _, _ = P3.load_odm(model)
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
    out, dist, miss = {}, {}, []
    for n, s in rec["shots"].items():
        S = P3.Shot(s, rec["cameras"][s["camera"]])
        W, H = S.size
        gx, gy = np.meshgrid(np.linspace(0.15 * W, 0.85 * W, grid), np.linspace(0.15 * H, 0.85 * H, grid))
        d = S.rays(np.column_stack([gx.ravel(), gy.ravel()]))
        t = scene.cast_rays(o3d.core.Tensor(np.hstack([np.repeat(S.center[None], len(d), 0), d]).astype(np.float32)))["t_hit"].numpy()
        ok = np.isfinite(t) & (t < 15)
        pc = s.get("piece", 0)
        if ok.sum() >= 3:
            out[n] = np.median(S.center + d[ok] * t[ok, None], 0)
            dist.setdefault(pc, []).append(float(np.median(t[ok])))
        else:
            miss.append((n, S.center, S.R[2], pc))
    for n, c, z, pc in miss:
        out[n] = c + z * (float(np.median(dist[pc])) if dist.get(pc) else 4.0)
    return out


def lookat_from_points(sfm, min_photos=5, apart=5000.0):
    """첫 SfM(합치지 않은 덩어리 목록)의 사진마다 바라본 지점 = 그 사진이 실제로 본 점들의 중앙값.
    덩어리별로 연직을 세우고(사진 가로축들이 놓인 평면의 법선) 카메라 간격의 중앙값이 1 이 되게 크기를 맞춘 뒤 apart 씩 떨어뜨려 놓는다."""
    from scipy.spatial import cKDTree
    import piece_align as PA
    recs = sorted(json.load(open(Path(sfm) / "reconstruction.json", encoding="utf-8")), key=lambda r: -len(r["shots"]))
    obs = PA.observations(sfm)
    out = {}
    for k, rec in enumerate(recs):
        names = sorted(rec["shots"])
        if len(names) < min_photos or not rec["points"]:
            continue
        R = [cv2.Rodrigues(np.array(rec["shots"][n]["rotation"], float))[0] for n in names]
        C = np.array([-r.T @ np.array(rec["shots"][n]["translation"], float) for r, n in zip(R, names)])
        up = np.linalg.svd(np.array([r[0] for r in R]), full_matrices=False)[2][2]
        v, c = np.cross(up, [0, 0, 1.0]), up[2]
        if np.linalg.norm(v) < 1e-9:
            Rl = np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
        else:
            Vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
            Rl = np.eye(3) + Vx + Vx @ Vx / (1 + c)
        P = np.array([q["coordinates"] for q in rec["points"].values()], float) @ Rl.T
        Cl = C @ Rl.T
        ray_pt, ray_cam = PA.observation_rays(obs, list(rec["points"].keys()), names)
        gap = float(np.median(cKDTree(Cl).query(Cl, k=2)[0][:, 1])) or 1.0  # 가장 가까운 이웃 카메라까지 거리의 중앙값
        order = np.argsort(ray_cam, kind="stable")
        bounds = np.searchsorted(ray_cam[order], np.arange(len(names) + 1))
        ctr = Cl.mean(0)
        for i, n in enumerate(names):
            idx = ray_pt[order[bounds[i]:bounds[i + 1]]]
            look = np.median(P[idx], 0) if len(idx) >= 5 else Cl[i] + (Rl @ R[i][2]) * 4 * gap
            out[n] = (look - ctr) / gap + [apart * k, 0.0, 0.0]
    return out


def main():
    ap = argparse.ArgumentParser(description="SfM 2차 매칭 준비: 바라본 지점을 GPS 자리에 넣은 OpenSfM 자료 폴더 만들기")
    ap.add_argument("src", type=Path, help="첫 SfM 의 opensfm 폴더 (reconstruction.json 이 덩어리별 목록)")
    ap.add_argument("out", type=Path, help="만들 opensfm 폴더")
    ap.add_argument("--model", type=Path, default=None, help="세운 모델 폴더 (주면 메쉬에 광선을 쏴서 구함, 안 주면 사진이 본 SfM 점들의 가운데)")
    ap.add_argument("--features", type=Path, default=None, help="특징점 폴더 (기본: <첫 SfM>\\features)")
    ap.add_argument("--neighbors", type=int, default=60, help="매칭: 바라본 지점이 가까운 이웃 수")
    ap.add_argument("--order", type=int, default=20, help="매칭: 촬영 순서 이웃 수")
    a = ap.parse_args()
    from pyproj import Transformer

    pts = lookat_from_mesh(a.model) if a.model else lookat_from_points(a.src)
    n_reg = len(pts)
    ref = json.load(open(a.src / "reference_lla.json")) if (a.src / "reference_lla.json").exists() else {}
    lat0, lon0 = float(ref.get("latitude", 0.0)), float(ref.get("longitude", 0.0))
    if abs(lat0) < 1 and abs(lon0) < 1:  # GPS 가 하나도 없던 자료: 아무 데나 (이웃 고르기에만 쓰는 값)
        lat0, lon0 = 38.0, 128.0
    zone = int((lon0 + 180) // 6) + 1
    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{(32600 if lat0 >= 0 else 32700) + zone}", always_xy=True)
    to_ll = Transformer.from_crs(f"EPSG:{(32600 if lat0 >= 0 else 32700) + zone}", "EPSG:4326", always_xy=True)
    e0, n0 = to_utm.transform(lon0, lat0)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "exif").mkdir(exist_ok=True)
    for f in ("camera_models.json", "camera_models_overrides.json", "image_list.txt", "reference_lla.json"):
        if (a.src / f).exists():
            shutil.copy(a.src / f, a.out / f)
    feats = (a.features or a.src / "features").resolve()
    if not (a.out / "features").exists():  # 특징점은 그대로 씀 (읽기만 함) - 용량을 더 쓰지 않게 폴더 연결
        subprocess.run(["cmd", "/c", "mklink", "/J", str(a.out / "features"), str(feats)], capture_output=True)
    files = sorted((a.src / "exif").iterdir(), key=lambda f: f.name)
    stems = [f.name[:-5] if f.name.endswith(".exif") else f.name for f in files]
    reg = np.array([i for i, s in enumerate(stems) if s in pts])
    if not len(reg):
        raise SystemExit("첫 SfM 에 정합된 사진이 없어 바라본 지점을 구할 수 없습니다")
    for i, s in enumerate(stems):  # 정합되지 않은 사진: 촬영 순서로 가장 가까운 정합된 사진의 지점을 빌림
        if s not in pts:
            pts[s] = pts[stems[int(reg[np.argmin(np.abs(reg - i))])]] + np.array([0.01 * ((i % 7) - 3), 0.01 * ((i % 5) - 2), 0.0])
    ctr = np.median(np.array([pts[s] for s in stems])[reg], 0)
    for f, s in zip(files, stems):
        d = json.load(open(f, encoding="utf-8"))
        d.pop("opk", None)
        x, y, z = pts[s] - ctr
        lon, lat = to_ll.transform(e0 + x, n0 + y + z)  # 높이를 북쪽으로 밀어 넣음 (평면 위에서도 위아래가 떨어지게)
        d["gps"] = {"latitude": float(lat), "longitude": float(lon), "altitude": 0.0, "dop": 5.0}
        json.dump(d, open(a.out / "exif" / f.name, "w", encoding="utf-8"), indent=4)
    cfg = [ln for ln in (a.src / "config.yaml").read_text(encoding="utf-8").splitlines()
           if ln.strip() and not ln.startswith(("matching_gps_neighbors:", "matching_order_neighbors:", "matching_gps_distance:", "bundle_use_gps:",
                                                "matching_graph_rounds:"))]
    cfg += [f"matching_gps_neighbors: {a.neighbors}", f"matching_order_neighbors: {a.order}", "matching_gps_distance: 0", "bundle_use_gps: false",
            "matching_graph_rounds: 0"]
    (a.out / "config.yaml").write_text("\n".join(cfg) + "\n", encoding="ascii")
    print(f"2차 매칭 자료: {a.out} - 사진 {len(stems)}장 (바라본 지점을 구한 사진 {n_reg}장, 이웃 사진의 지점을 빌린 사진 {len(stems) - n_reg}장), "
          f"방식 {'세운 모델의 메쉬' if a.model else '사진이 본 SfM 점들의 가운데'}, 이웃 {a.neighbors} + 순서 {a.order}")


if __name__ == "__main__":
    main()
