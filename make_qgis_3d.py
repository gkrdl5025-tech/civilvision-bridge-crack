"""
QGIS 3D 보기: 부재 하나만 잘라 낸 3D 점군(ODM, 색 있음) 위에 균열 3D 선을 함께 띄운다.
위에서 내려다본 위성 지도로는 균열이 상판에 있는 것처럼 보이므로, 교각·거더 측면·하면의 균열을 3D 로 보여 주는 용도.

- 점군: ODM odm_georeferencing/odm_georeferenced_model.laz 를 균열과 같은 보정(모델 기울기 회전 R, 카메라 중심 축)으로
  돌리고, 균열 범위 ± 여유만 잘라 한국 TM(균열.gpkg 의 cracks_tm 과 같은 좌표계)으로 바꿔 <부재>_점군_tm.copc.laz 로 저장.
  (QGIS 에 들어 있는 PDAL 로 처리)
- 균열: 균열.gpkg 의 cracks_tm (Z 포함). 판정별 노랑·주황, 주요 균열은 빨강.
- 결과: <부재>_3D_QGIS.qgz (레이아웃 '<부재> 3D 보기' 또는 보기 > 새 3D 지도 보기), <부재>_3D보기.png (2방향)

QGIS 에 들어 있는 파이썬으로 실행 (make_qgis_project.py 로 cracks_tm 을 먼저 만들어 둘 것):
  "C:\\Program Files\\QGIS 4.2.0\\bin\\python-qgis.bat" make_qgis_3d.py runs\\<부재>
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from qgis.core import (Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsPointCloudLayer, QgsProject,
                       QgsRectangle, QgsReferencedRectangle, QgsVectorLayer)
from qgis.PyQt.QtGui import QColor, QFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "qgis_tools"))
import crack_ai_common as cc  # noqa: E402

PDAL = Path(sys.executable).resolve().parent / "pdal.exe"
MARGIN = 3.0  # 균열 범위 밖으로 남길 점군 (m)


def cut_points(work, elem, gpkg, out_laz):
    """ODM 점군을 균열과 같은 보정으로 돌리고 부재 범위만 잘라 TM 으로 저장 (PDAL)."""
    c3 = json.load(open(work / "2d" / "3d" / f"{elem}_cracks_3d.json", encoding="utf-8"))
    o = c3.get("orient") or {}
    if not o.get("R") or not o.get("map_center"):
        raise SystemExit("3D 결과에 보정 회전(orient.R, map_center)이 없습니다. 분석을 다시 돌리거나 georef_fix.py 를 먼저.")
    proj = Path((work / "odm_project.txt").read_text(encoding="utf-8").strip())
    geo = proj / "odm_georeferencing"
    lines = (geo / "coords.txt").read_text().split("\n")
    off = np.array([float(v) for v in lines[1].split()[:2]] + [0.0])
    utm = QgsVectorLayer(f"{gpkg}|layername=cracks", "c", "ogr")
    src_epsg = utm.crs().authid()
    # p' = C + R (p - C), C = 카메라 중심(지도 좌표). PDAL 행렬은 행 우선 4x4, 열벡터에 곱함
    R = np.array(o["R"], float)
    C = np.array(o["map_center"], float) + off
    t = C - R @ C
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = R, t
    if o.get("georef"):  # 측량 태그 보정 (project_to_3d 가 orient.georef 에 저장, 11/15): 균열 지도 좌표와 같은 보정
        sys.path.insert(0, str(HERE))
        import tag_georef
        M = tag_georef.georef_matrix(o["georef"]) @ M
    e = utm.extent()
    bounds = f"([{e.xMinimum() - MARGIN},{e.xMaximum() + MARGIN}],[{e.yMinimum() - MARGIN},{e.yMaximum() + MARGIN}])"
    del utm
    # PDAL 은 한글 경로를 못 다룸 -> 영문 경로의 임시 폴더에서 처리하고 결과만 옮김
    tmp = Path(tempfile.mkdtemp(prefix="crack3d_", dir=os.environ.get("PUBLIC", "C:/Users/Public")))
    pipe = [str(geo / "odm_georeferenced_model.laz"),
            {"type": "filters.transformation", "matrix": " ".join(f"{v:.10f}" for v in M.ravel())},
            {"type": "filters.crop", "bounds": bounds},
            {"type": "filters.reprojection", "in_srs": src_epsg, "out_srs": TM_EPSG},
            {"type": "writers.copc", "filename": str(tmp / "points.copc.laz"), "a_srs": TM_EPSG,
             "scale_x": 0.001, "scale_y": 0.001, "scale_z": 0.001}]
    pj = tmp / "pipe.json"
    pj.write_text(json.dumps(pipe), encoding="utf-8")
    r = subprocess.run([str(PDAL), "pipeline", str(pj)], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode != 0 or not (tmp / "points.copc.laz").exists():
        raise SystemExit(f"점군 자르기 실패: {r.stderr[-800:]}")
    shutil.move(str(tmp / "points.copc.laz"), str(out_laz))
    shutil.rmtree(tmp, ignore_errors=True)


def line3d(color, width, dz=0.0):
    """균열 3D 선 기호 (절대 높이, 단순 선). dz = 높이 방향으로 살짝 띄우는 거리(m): 균열 선이 점군 표면과 같은
    깊이에 있으면 점에 가려지므로, 보는 쪽으로 조금 내밀어 보이게 한다."""
    from qgis._3d import QgsLine3DSymbol, QgsSimpleLineMaterialSettings
    sym = QgsLine3DSymbol()
    sym.setRenderAsSimpleLines(True)
    sym.setWidth(width)
    sym.setAltitudeClamping(cc.enum(Qgis, "AltitudeClamping.Absolute"))
    if dz:
        sym.setOffset(dz)
    mat = QgsSimpleLineMaterialSettings()
    mat.setAmbient(QColor(color))
    sym.setMaterialSettings(mat)
    return sym


def one_chunk(renderer):
    """벡터 3D 렌더러를 한 덩어리로 불러오게 (조각으로 나눠 불러오면 레이아웃 그림이 다 불러오기 전에 찍혀
    일부 균열·태그가 빠짐)."""
    from qgis._3d import QgsVectorLayer3DTilingSettings
    t = QgsVectorLayer3DTilingSettings()
    t.setZoomLevelsCount(1)
    t.setMaximumChunkFeatures(1_000_000)
    renderer.setTilingSettings(t)
    return renderer


def style_tags_3d(tags):
    """QR 태그 측량점: 계층(하단·중단·상단)별 색 공 (반지름 0.3 m, 측량 Z 그대로)."""
    from qgis._3d import (QgsCategorized3DRenderer, Qgs3DRendererCategory, QgsPhongMaterialSettings,
                          QgsPoint3DSymbol)
    cats = []
    for tier, color in cc.TAG_TIERS:
        sym = QgsPoint3DSymbol()
        sym.setShape(cc.enum(Qgis, "Point3DShape.Sphere"))
        sym.setShapeProperties({"radius": 0.3})
        sym.setAltitudeClamping(cc.enum(Qgis, "AltitudeClamping.Absolute"))
        mat = QgsPhongMaterialSettings()
        mat.setAmbient(QColor(color))
        mat.setDiffuse(QColor(color))
        sym.setMaterialSettings(mat)
        cats.append(Qgs3DRendererCategory(tier, sym, True))
    tags.setRenderer3D(one_chunk(QgsCategorized3DRenderer("tier", cats)))


def style_3d(pc, cracks, main, dz=0.0):
    from qgis._3d import QgsCategorized3DRenderer, Qgs3DRendererCategory, QgsVectorLayer3DRenderer
    # 점군: RGB 색 3D 렌더러. RGB 3D 기호는 파이썬에서 직접 만들 수 없고 '2D 따라가기' 변환은 QGIS 앱에서만 되므로,
    # QGIS 가 프로젝트에 쓰는 것과 같은 XML 로 만든다.
    from qgis._3d import QgsPointCloudLayer3DRenderer
    from qgis.core import QgsReadWriteContext
    from qgis.PyQt.QtXml import QDomDocument
    doc = QDomDocument()
    doc.setContent(
        f'<renderer-3d type="pointcloud" layer="{pc.id()}" max-screen-error="1" point-budget="8000000" '
        'show-bounding-boxes="0"><symbol type="rgb" point-size="3" render-as-triangles="0" '
        'red="Red" green="Green" blue="Blue"/></renderer-3d>')
    r = QgsPointCloudLayer3DRenderer()
    r.readXml(doc.documentElement(), QgsReadWriteContext())
    r.setLayer(pc)
    pc.setRenderer3D(r)
    cats = [Qgs3DRendererCategory(v, line3d(c, 3.5, dz), True) for v, c in (("균열", "#ffd400"), ("검토필요", "#ff8c00"))]
    cracks.setRenderer3D(one_chunk(QgsCategorized3DRenderer("status", cats)))
    if main is not None:
        main.setRenderer3D(one_chunk(QgsVectorLayer3DRenderer(line3d("#ff1030", 6.0, dz))))


def layout_3d(proj, elem, layers, ext, zmid, n_main, png, below=False, tags=False):
    """3D 지도 두 칸(남서·북동 쪽에서 비스듬히 봄)을 담은 인쇄 레이아웃을 프로젝트에 넣고 그림으로 내보낸다.
    레이아웃은 .qgz 에 저장되므로 QGIS 에서 '프로젝트 > 레이아웃 > 3D 보기' 로 열어 각도를 바꿀 수 있다."""
    from qgis._3d import Qgs3DMapSettings, QgsCameraPose, QgsLayoutItem3DMap
    from qgis.core import (QgsLayoutExporter, QgsLayoutItemLabel, QgsLayoutPoint, QgsLayoutSize, QgsPrintLayout,
                           QgsVector3D)
    lay = QgsPrintLayout(proj)
    lay.initializeDefaults()
    lay.setName(f"{elem} 3D 보기")
    lay.pageCollection().page(0).setPageSize(QgsLayoutSize(297, 170))

    def text(t, x, y, w, h, size, bold=False, color="#1a1a1a"):
        lb = QgsLayoutItemLabel(lay)
        lb.setText(t)
        f = QFont("Malgun Gothic")
        f.setBold(bold)
        fmt = lb.textFormat()
        fmt.setFont(f)
        fmt.setSize(size)
        fmt.setColor(QColor(color))
        lb.setTextFormat(fmt)
        lay.addLayoutItem(lb)
        lb.attemptMove(QgsLayoutPoint(x, y))
        lb.attemptResize(QgsLayoutSize(w, h))

    text(f"{elem} 3D 보기 — 부재 점군 위의 균열 (교각·거더 측면·하면)", 8, 5, 281, 9, 15, True)
    tagged = cc.TAG_NOTE == cc.TAG_NOTE_TAG  # 측량 태그에 맞춘 결과인지 (main 에서 cc.set_notes)
    text(f"빨강 = 주요 균열 {n_main}개, 노랑·주황 = 균열·검토필요. 점군: 3D 모델(드론 사진), 균열과 같은 좌표. "
         "QGIS 에서 이 레이아웃을 열거나 '보기 > 3D 지도 보기' 로 돌려 볼 수 있습니다.", 8, 13.5, 281, 7, 8.5,
         color="#444444")
    if tags:
        text("● QR 태그 측량점(측량 좌표, 파랑 하단·초록 중단·자홍 상단, 이 범위 안의 것만). "
             + ("균열·점군도 측량 태그에 맞춘 좌표라 측량점이 부재 표면에 놓여 보여야 합니다 (태그가 없는 사진 덩어리는 드론 GPS 기준)."
                if tagged else "균열·점군은 드론 GPS 기준이라 5~10 m 어긋나 보이는 것이 정상 (태그 보정 적용 전)."),
             8, 163, 281, 6, 7.5, color="#7a1fa2")
    dist = max(ext.width(), ext.height()) * 1.15
    where = "아래" if below else "위"
    for i, (yaw, name) in enumerate(((225, f"남서쪽 {where}에서 봄"), (45, f"북동쪽 {where}에서 봄"))):
        ms = Qgs3DMapSettings()
        ms.setCrs(proj.crs())
        ms.setTransformContext(proj.transformContext())
        ms.setPathResolver(proj.pathResolver())
        ms.setMapThemeCollection(proj.mapThemeCollection())
        ms.setExtent(ext)
        ms.setOrigin(QgsVector3D(ext.center().x(), ext.center().y(), zmid))
        ms.setLayers(layers)
        ms.setBackgroundColor(QColor("#1e2228"))
        if hasattr(ms, "setTerrainRenderingEnabled"):
            ms.setTerrainRenderingEnabled(False)
        item = QgsLayoutItem3DMap(lay)
        lay.addLayoutItem(item)
        item.attemptMove(QgsLayoutPoint(8 + i * 142, 22))
        item.attemptResize(QgsLayoutSize(139, 140))
        item.setMapSettings(ms)
        pose = QgsCameraPose()
        pose.setCenterPoint(QgsVector3D(0, 0, 0))  # 원점 = 부재 가운데
        pose.setDistanceFromCenterPoint(dist)
        # 0 = 바로 위, 90 = 수평, 180 = 바로 아래. 측면 균열이 많으면 약간 위에서, 하면 균열이 많으면 아래에서 올려다봄
        pose.setPitchAngle(118 if below else 75)
        pose.setHeadingAngle(yaw)
        item.setCameraPose(pose)
        item.setFrameEnabled(True)
        text(name, 11 + i * 142, 154, 80, 6, 9, True, "#1a1a1a")
    proj.layoutManager().addLayout(lay)
    st = QgsLayoutExporter.ImageExportSettings()
    st.dpi = 150
    res = QgsLayoutExporter(lay).exportToImage(str(png), st)
    if res != cc.enum(QgsLayoutExporter, "ExportResult.Success", "Success"):
        raise SystemExit(f"3D 그림 저장 실패: {res}")


TM_EPSG = "EPSG:5187"


def main():
    global TM_EPSG
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    work = Path(sys.argv[1]).resolve()
    elem = work.name
    res = work / "결과"
    gpkg = res / f"{elem}_균열.gpkg"
    cc.set_notes(work)  # 측량 태그에 맞춘 결과면 안내문을 그에 맞게 (11/17)
    app = QgsApplication([], True)  # 3D 장면을 찍으려면 GUI 모드(창은 띄우지 않음)
    app.initQgis()
    from qgis._3d import Qgs3D
    Qgs3D.initialize()  # 3D 렌더러·재질 등록 (QGIS 앱은 켤 때 자동으로 함)

    tm = QgsVectorLayer(f"{gpkg}|layername=cracks_tm", "t", "ogr")
    if not tm.isValid():
        raise SystemExit(f"cracks_tm 이 없습니다 (make_qgis_project.py 를 먼저): {gpkg}")
    TM_EPSG = tm.crs().authid()
    del tm
    laz = res / f"{elem}_점군_tm.copc.laz"  # COPC: QGIS 가 따로 색인을 만들지 않고 바로 연다
    cut_points(work, elem, gpkg, laz)

    proj = QgsProject.instance()
    qgz = res / f"{elem}_3D_QGIS.qgz"
    proj.setFileName(str(qgz))
    proj.setCrs(QgsCoordinateReferenceSystem(TM_EPSG))
    pc = QgsPointCloudLayer(str(laz), "3D 점군 (ODM, 부재 부분만)", "copc")
    if not pc.isValid():
        raise SystemExit(f"점군을 열 수 없음: {laz}")
    cracks = QgsVectorLayer(f"{gpkg}|layername=cracks_tm", "균열 3D", "ogr")
    cc.style_status(cracks)
    j = res / f"{elem}_주요균열.json"
    ids = json.load(open(j, encoding="utf-8")).get("main", []) if j.exists() else []
    main_lyr = None
    if ids:
        main_lyr = QgsVectorLayer(f"{gpkg}|layername=cracks_tm", f"주요 균열 3D ({len(ids)}개)", "ogr")
        main_lyr.setSubsetString('"id" IN (' + ",".join("'" + i.replace("'", "''") + "'" for i in ids) + ")")
        cc.style_main(main_lyr)
    faces = [str(f["element"]).rsplit("-", 1)[-1] for f in cracks.getFeatures()]
    below = faces.count("B") > len(faces) - faces.count("B")  # 하면 균열이 측면보다 많은 부재(경간 등)
    style_3d(pc, cracks, main_lyr, -0.08 if below else 0.0)  # 아래에서 볼 때는 균열 선을 8 cm 아래로
    tags = cc.tag_layer()  # 교수님 측량 성과 CSV 가 있으면 (없으면 건너뜀)
    if tags is not None:
        cc.style_tags(tags)
        style_tags_3d(tags)
    layers = [lr for lr in (tags, main_lyr, cracks, pc) if lr is not None]
    for lr in reversed(layers):
        proj.addMapLayer(lr)
    ext = QgsRectangle(pc.extent())
    proj.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(ext, proj.crs()))
    zs = [v.z() for f in cracks.getFeatures() for v in f.geometry().vertices()]
    zmid = float(np.median(zs))
    png = res / f"{elem}_3D보기.png"
    layout_3d(proj, elem, layers, ext, zmid, len(ids), png, below, tags is not None)
    if not proj.write():
        raise SystemExit("3D 프로젝트 저장 실패")
    print(f"3D 저장: {qgz} (점 {pc.pointCount():,}개, 균열 {cracks.featureCount()}개)")
    print(f"3D 그림: {png}")
    app.exitQgis()


if __name__ == "__main__":
    main()
