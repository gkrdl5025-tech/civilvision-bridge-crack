"""
QGIS 프로젝트(.qgz) 만들기: 위성영상 위에 부재·면 위치(면별 균열 수) + 균열 레이어(기본 숨김, 클릭 시 사진).
균열은 교각·거더의 측면·하면에 있어서 위성영상(위에서 본 평면)에 그대로 그리면 상판에 있는 것처럼 보인다.
그래서 위성 지도에는 '어느 부재의 어느 면'인지만 표시하고, 균열 모양은 면별로 펼친 입면도 프로젝트
(make_qgis_elevation.py, <부재>_입면도_QGIS.qgz)에서 본다.
좌표계는 한국 TM(경도에 맞는 원점, 후천교는 동부원점 EPSG:5187). GPKG 에 TM 으로 바꾼 레이어 cracks_tm 과
부재·면 위치 레이어(member_tm, faces_tm, faces_pt_tm)를 함께 저장한다. 좌표 표기는 한국 측량 관례(X = 북 N, Y = 동 E).
QGIS 에 들어 있는 파이썬으로 실행해야 함:
  "C:\\Program Files\\QGIS 4.2.0\\bin\\python-qgis.bat" make_qgis_project.py <균열.gpkg> <출력.qgz> [위치도.png]
"""
import json
import sys
from pathlib import Path

from qgis.core import (Qgis, QgsAction, QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
                       QgsEditorWidgetSetup, QgsLayoutExporter, QgsLayoutItemLabel, QgsLayoutItemMap,
                       QgsLayoutItemPicture, QgsLayoutItemScaleBar, QgsLayoutPoint, QgsLayoutSize, QgsPrintLayout,
                       QgsGeometry, QgsProject, QgsRasterLayer, QgsRectangle, QgsReferencedRectangle, QgsTextFormat,
                       QgsVectorFileWriter, QgsVectorLayer)
from qgis.PyQt.QtGui import QColor, QFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "qgis_tools"))
from korea_tm import epsg_for  # noqa: E402
import crack_ai_common as cc  # noqa: E402

# 19레벨부터는 "Map data not yet available" 빈 타일이 오는 지역이 많음 -> 18까지 받고 더 확대하면 늘려서 표시
ESRI = ("type=xyz&zmin=0&zmax=18&url=https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/"
        "MapServer/tile/%7Bz%7D/%7By%7D/%7Bx%7D")


def to_tm(gpkg, src):
    """cracks 레이어를 한국 TM 으로 바꿔 같은 GPKG 의 cracks_tm 레이어로 저장 -> EPSG 설명."""
    wgs = QgsCoordinateReferenceSystem("EPSG:4326")
    c = QgsCoordinateTransform(src.crs(), wgs, QgsProject.instance()).transform(src.extent().center())
    code, name = epsg_for(c.x())
    tm = QgsCoordinateReferenceSystem(f"EPSG:{code}")
    opt = QgsVectorFileWriter.SaveVectorOptions()
    opt.driverName, opt.layerName = "GPKG", "cracks_tm"
    opt.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer
    opt.ct = QgsCoordinateTransform(src.crs(), tm, QgsProject.instance())
    res = QgsVectorFileWriter.writeAsVectorFormatV3(src, str(gpkg), QgsProject.instance().transformContext(), opt)
    if res[0] != QgsVectorFileWriter.NoError:
        raise SystemExit(f"TM 레이어 저장 실패: {res}")
    return f"EPSG:{code} ({name})"


def photo_popup(lyr):
    """피처 정보(식별 도구) 창과 지도 팁에서 사진이 보이게. 좌표는 북 N / 동 E 로."""
    cc.add_coord_fields(lyr)
    idx = lyr.fields().indexOf("photo_file")
    if idx < 0:
        return
    lyr.setEditorWidgetSetup(idx, QgsEditorWidgetSetup("ExternalResource", {
        "DocumentViewer": 1, "DocumentViewerHeight": 450, "RelativeStorage": 1,
        "FileWidget": True, "FileWidgetButton": False}))
    lyr.setFieldAlias(idx, "사진")
    lyr.setDisplayExpression('"id"')
    wtip = ('추정 최대폭 [% round("width_est_max_mm", 2) %] mm' if lyr.fields().indexOf("width_est_max_mm") >= 0
            else '최대폭 [% round("width_max_mm", 2) %] mm')
    lyr.setMapTipTemplate(
        '<b>[% "id" %]</b> ([% "status" %])<br>길이 [% round("length_m", 2) %] m · '
        f'{wtip}{cc.COORD_TIP}'
        '<br><img src="file:///[% @project_folder %]/[% "photo_file" %]" width="380">')
    open_url = Qgis.AttributeActionType.OpenUrl if hasattr(Qgis, "AttributeActionType") else QgsAction.OpenUrl
    act = QgsAction(open_url, "균열 사진 열기", 'file:///[% @project_folder %]/[% "photo_file" %]')
    act.setActionScopes({"Feature", "Canvas"})
    lyr.actions().addAction(act)


def location_png(proj, elem, layers, crs, crs_note, view, png, tags=False):
    """보고서용 위치도: 위성영상 + 부재·면 위치 + 제목·설명·축척·북쪽 표시 (A4 가로, 150 dpi)."""
    lay = QgsPrintLayout(proj)
    lay.initializeDefaults()
    page = lay.pageCollection().page(0)
    page.setPageSize(QgsLayoutSize(297, 210))

    def text(s, x, y, w, h, size, bold=False, color="#1a1a1a"):
        lb = QgsLayoutItemLabel(lay)
        lb.setText(s)
        fmt = QgsTextFormat()
        f = QFont("Malgun Gothic")
        f.setBold(bold)
        fmt.setFont(f)
        fmt.setSize(size)
        fmt.setColor(QColor(color))
        lb.setTextFormat(fmt)
        lay.addLayoutItem(lb)
        lb.attemptMove(QgsLayoutPoint(x, y))
        lb.attemptResize(QgsLayoutSize(w, h))
        return lb

    text(f"{elem} 위치도 — 균열이 있는 부재·면", 10, 6, 277, 10, 16, True)
    text("균열은 상판(도로면)이 아니라 교각·거더의 측면·하면에 있습니다. 이 지도에는 어느 면인지만 표시하고, "
         "균열 모양·위치는 면별 입면도(외관조사망도)에서 확인하세요.", 10, 15, 277, 8, 9, color="#444444")
    mp = QgsLayoutItemMap(lay)
    lay.addLayoutItem(mp)  # 크기·위치는 레이아웃에 넣은 뒤에 정해야 먹힘
    mp.attemptMove(QgsLayoutPoint(10, 24))
    mp.attemptResize(QgsLayoutSize(277, 160))
    mp.setCrs(crs)
    mp.setLayers(layers)
    mp.zoomToExtent(view)  # setExtent 는 그림 칸 크기를 범위 비율에 맞춰 바꿔 버림
    mp.setFrameEnabled(True)

    na = QgsLayoutItemPicture(lay)
    na.setPicturePath(":/images/north_arrows/layout_default_north_arrow.svg")
    na.setLinkedMap(mp)
    lay.addLayoutItem(na)
    na.attemptMove(QgsLayoutPoint(272, 27))
    na.attemptResize(QgsLayoutSize(11, 16))

    sb = QgsLayoutItemScaleBar(lay)
    sb.setStyle("Single Box")
    sb.setLinkedMap(mp)
    sb.applyDefaultSize()
    sb.setUnits(cc.enum(Qgis, "DistanceUnit.Meters"))
    sb.setNumberOfSegments(2)
    sb.setNumberOfSegmentsLeft(0)
    sb.setUnitsPerSegment(10)
    sb.setUnitLabel("m")
    sb.setBackgroundEnabled(True)
    lay.addLayoutItem(sb)
    sb.attemptMove(QgsLayoutPoint(13, 167))

    text("하늘색 선 = 균열이 있는 벽면(측면)   ○ = 상면·하면   흰 점선 = 부재 범위(상판 아래)   "
         "이름표: 면 이름 · 균열 수 · 주요 균열 수", 10, 186, 277, 6, 8.5)
    text(f"좌표계 {crs_note}, 좌표 표기 X = 북 N, Y = 동 E (m). 위치는 {cc.COORD_NOTE}"
         + ("" if cc.COORD_NOTE == cc.COORD_NOTE_TAG else " (지상기준점(GCP)으로 개선)") + ". 배경: Esri World Imagery", 10, 193, 277, 6, 7.5,
         color="#666666")
    if tags:
        text("■ QR 태그 측량점 (파랑 하단 · 초록 중단 · 자홍 상단). " + cc.TAG_NOTE, 10, 199, 277, 6, 7.5,
             color="#7a1fa2")
    ex = QgsLayoutExporter(lay)
    st = QgsLayoutExporter.ImageExportSettings()
    st.dpi = 150
    res = ex.exportToImage(str(png), st)
    if res != cc.enum(QgsLayoutExporter, "ExportResult.Success", "Success"):
        raise SystemExit(f"위치도 저장 실패: {res}")


def main():
    gpkg, qgz = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    cc.set_notes(gpkg.parent.parent)  # 측량 태그에 맞춘 결과면 안내문을 그에 맞게 (11/17)
    app = QgsApplication([], False)
    app.initQgis()
    proj = QgsProject.instance()
    proj.setFileName(str(qgz))  # 레이어/사진 경로를 이 파일 기준 상대경로로 저장

    base = QgsRasterLayer(ESRI, "위성영상 (Esri)", "wms")
    src = QgsVectorLayer(f"{gpkg}|layername=cracks", "균열(원본)", "ogr")
    if not src.isValid():
        raise SystemExit(f"레이어를 열 수 없음: {gpkg}")
    crs_note = to_tm(gpkg, src)
    del src
    elem = gpkg.stem.replace("_균열", "")
    crit = gpkg.parent / f"{elem}_주요균열.json"
    ids = json.load(open(crit, encoding="utf-8")).get("main", []) if crit.exists() else []

    # 부재·면 위치 (위성 지도에 보이는 것). GPKG 에 쓰는 동안 다른 레이어를 열어 두지 않음 (열려 있으면 연결이 깨짐)
    cc.write_face_layers(gpkg, ids)
    lyr = QgsVectorLayer(f"{gpkg}|layername=cracks_tm", "균열", "ogr")
    proj.setCrs(lyr.crs())
    member = QgsVectorLayer(f"{gpkg}|layername=member_tm", "부재 위치 (상판 아래)", "ogr")
    walls = QgsVectorLayer(f"{gpkg}|layername=faces_tm", "면 위치 - 벽면(측면)", "ogr")
    tb = QgsVectorLayer(f"{gpkg}|layername=faces_pt_tm", "면 위치 - 상면·하면", "ogr")
    cc.style_member(member)
    cc.style_faces(walls)
    cc.style_faces(tb)

    # 균열 (평면 투영): 상판에 있는 것처럼 보이므로 기본은 꺼 둠. 켜면 균열 양옆을 따라 그림, 누르면 사진
    lyr.setName("균열 (평면 투영, 참고용)")
    cc.style_status(lyr)
    photo_popup(lyr)
    cracks = [lyr]
    n_main = 0
    if ids:
        main_lyr = QgsVectorLayer(f"{gpkg}|layername=cracks_tm", f"주요 균열 ({len(ids)}개, 평면 투영)", "ogr")
        main_lyr.setSubsetString('"id" IN (' + ",".join("'" + i.replace("'", "''") + "'" for i in ids) + ")")
        cc.style_main(main_lyr)
        photo_popup(main_lyr)
        cracks.append(main_lyr)
        n_main = main_lyr.featureCount()

    root = proj.layerTreeRoot()
    for lr in [base, member, walls, tb] + cracks:
        proj.addMapLayer(lr, False)
    grp = root.addGroup("균열 (평면 투영 - 실제는 측면·하면, 입면도 참고)")
    for lr in reversed(cracks):
        grp.addLayer(lr)
    grp.setItemVisibilityChecked(False)
    grp.setExpanded(False)
    for lr in (tb, walls, member, base):
        root.addLayer(lr)
    tags = cc.tag_layer()  # 교수님 측량 성과 CSV 가 있으면 (없으면 건너뜀)
    if tags is not None:
        cc.style_tags(tags)
        proj.addMapLayer(tags, False)
        root.insertLayer(0, tags)

    ext = QgsRectangle(member.extent())
    ext.grow(max(ext.width(), ext.height()) * 1.5 + 10)
    proj.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(ext, lyr.crs()))
    if not proj.write():
        raise SystemExit("프로젝트 저장 실패")
    print(f"저장: {qgz} (균열 {lyr.featureCount()}개, 주요 균열 {n_main}개, 면 {walls.featureCount()}+"
          f"{tb.featureCount()}개, 좌표계 {crs_note})")

    if len(sys.argv) > 3:  # 보고서용 위치도 (교량이 보이게 부재 범위보다 넓게)
        view = cc.location_view(member.extent())  # 면 이름표 간격도 이 범위로 계산함 (crack_ai_common.face_marks)
        shown = [tb, walls, member, base]
        if tags is not None:  # 부재에서 15 m 안의 태그가 보이게 범위를 넓힘
            near = [f.geometry().boundingBox() for f in tags.getFeatures()
                    if f.geometry().distance(QgsGeometry.fromRect(member.extent())) < 15]
            for b in near:
                view.combineExtentWith(b)
            if near:
                view.grow(4)
                view = cc.fit_aspect(view)
            shown = [tags] + shown
        location_png(proj, elem, shown, lyr.crs(), crs_note, view, sys.argv[3], tags is not None)
        print(f"위치도: {sys.argv[3]}")

    # 면별 입면도 프로젝트 (make_elevation.py 가 외관조사망도.gpkg 를 만들어 둔 경우)
    elev = gpkg.parent / f"{elem}_외관조사망도.gpkg"
    if elev.exists():
        import make_qgis_elevation
        make_qgis_elevation.build(elev)
    else:
        print(f"입면도 생략: {elev.name} 없음 (make_elevation.py 실행 후 make_qgis_elevation.py 로 만들 수 있음)")
    app.exitQgis()


if __name__ == "__main__":
    main()
