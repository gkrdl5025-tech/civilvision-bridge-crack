"""지도 좌표 보정 (이미 만든 결과용): 균열 GPKG 의 선 좌표에 모델 기울기 보정을 적용한다.
새로 분석하는 부재는 project_to_3d.py 가 처음부터 보정된 좌표로 쓰므로 필요 없다.

  python georef_fix.py runs\\<부재> [runs\\<부재> ...]

- 고치는 파일: 2d\\3d\\<부재>_cracks_3d.gpkg, 결과\\<부재>_균열.gpkg (선 좌표만. 속성·번호는 그대로)
- 원본은 runs\\_좌표보정전_백업\\<부재>\\ 에 한 번만 남기고, 이미 고친 파일(map_fixed 열)은 건너뛴다.
- 보정 = project_to_3d.map_points: 면 판정·외관조사망도에 쓰는 회전(사진 수평선 + 기체·짐벌 방위)을
  카메라 중심을 축으로 적용. 후천교: 균열 분포 방향 P2 150°·S1 161° -> 135°·137° (도로 방향 135°),
  P2 균열이 퍼진 길이 23 m -> 12 m.
"""
import json
import shutil
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
from shapely.geometry import LineString

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_elevation as me  # noqa: E402
import project_to_3d as p3  # noqa: E402


def fix(work):
    work = Path(work)
    elem, c3, proj, photos, rep = me.load(work)
    import paths
    R, _ = me.orientation(c3, proj, photos, paths.photo_dir(rep.get("folder") or c3["summary"].get("사진폴더")))
    rec = json.load(open(Path(proj) / "opensfm" / "reconstruction.json"))[0]
    lines = (Path(proj) / "odm_georeferencing" / "coords.txt").read_text().split("\n")
    offset = np.array([float(v) for v in lines[1].split()[:2]] + [0.0])
    center = p3.camera_center(rec)
    pts = {c["id"]: np.asarray(c["pts"], float) for c in c3["cracks"]}
    for g in (work / "2d" / "3d" / f"{elem}_cracks_3d.gpkg", work / "결과" / f"{elem}_균열.gpkg"):
        if not g.exists():
            continue
        gdf = gpd.read_file(g, layer="cracks")
        if "map_fixed" in gdf.columns:
            print(f"{g.name}: 이미 보정됨 - 건너뜀")
            continue
        bk = HERE / "runs" / "_좌표보정전_백업" / elem
        bk.mkdir(parents=True, exist_ok=True)
        if not (bk / g.name).exists():
            shutil.copy2(g, bk / g.name)
        before = gdf.geometry.centroid
        gdf["geometry"] = [LineString(p3.map_points(pts[i], R, center) + offset) if i in pts else geom
                           for i, geom in zip(gdf["id"], gdf.geometry)]
        gdf["map_fixed"] = 1
        moved = before.distance(gdf.geometry.centroid)
        gdf.to_file(g, layer="cracks", driver="GPKG")
        print(f"{g.name}: 균열 {len(gdf)}개 좌표 보정 (이동 거리 중앙값 {moved.median():.1f} m, 최대 {moved.max():.1f} m)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    for w in sys.argv[1:]:
        fix(w)
