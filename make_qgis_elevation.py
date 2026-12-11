"""
면별로 펼친 입면도(외관조사망도) QGIS 프로젝트(.qgz)와 그림(.png) 만들기.
균열은 교각·거더의 측면·하면에 있으므로, 위성 지도(make_qgis_project.py)에는 부재·면 위치만 두고
균열 모양은 여기서 '그 면을 정면에서 본' 그림으로 본다.

입력은 make_elevation.py 가 만드는 <부재>_외관조사망도.gpkg (지도 좌표계 없는 로컬 좌표, 단위 m):
  faces    면 외곽 (face, name, view, width_m, height_m, cracks, critical, length_m)
  coverage 사진에 실제로 찍힌 곳 (나머지는 빗금 = 사진 없음)
  cracks   균열 (id, face, status, critical=주요, human=균열 맞음/아님, length_m, width_max_mm, photo)
x = 면을 바라볼 때 오른쪽, y = 높이. 벽면은 교각을 돌며 이웃한 순서로 가로로 펼쳐져 있다.

QGIS 에 들어 있는 파이썬으로 실행:
  "C:\\Program Files\\QGIS 4.2.0\\bin\\python-qgis.bat" make_qgis_elevation.py <외관조사망도.gpkg> [출력.qgz] [그림.png]
  (출력을 생략하면 같은 폴더에 <부재>_입면도_QGIS.qgz, <부재>_입면도.png)
"""
import sys
from pathlib import Path

from qgis.core import (Qgis, QgsAction, QgsApplication, QgsCoordinateReferenceSystem, QgsEditorWidgetSetup,
                       QgsFillSymbol, QgsLayoutExporter, QgsLayoutItemLabel, QgsLayoutItemMap,
                       QgsLayoutItemScaleBar, QgsLayoutPoint, QgsLayoutSize, QgsLinePatternFillSymbolLayer,
                       QgsPalLayerSettings, QgsPrintLayout, QgsProject, QgsProperty, QgsRectangle,
                       QgsReferencedRectangle, QgsSingleSymbolRenderer, QgsTextFormat, QgsVectorLayer, QgsVectorLayerSimpleLabeling)
from qgis.PyQt.QtGui import QColor, QFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "qgis_tools"))
import crack_ai_common as cc  # noqa: E402

NONE = QgsCoordinateReferenceSystem()  # 지도 좌표계 없음 (로컬 m)


def text_format(size, color="black", halo="white", bold=False):
    fmt = QgsTextFormat()
    f = QFont("Malgun Gothic")
    f.setBold(bold)
    fmt.setFont(f)
    fmt.setSize(size)
    fmt.setColor(QColor(color))
    if halo:
        fmt.buffer().setEnabled(True)
        fmt.buffer().setSize(0.8)
        fmt.buffer().setColor(QColor(halo))
    return fmt


def open_layer(gpkg, name, title, subset=None):
    lyr = QgsVectorLayer(f"{gpkg}|layername={name}", title, "ogr")
    if not lyr.isValid():
        raise SystemExit(f"레이어를 열 수 없음: {gpkg} / {name}")
    lyr.setCrs(NONE)
    if subset:
        lyr.setSubsetString(subset)
    return lyr


def style_faces(lyr):
    """면 외곽: 회색 빗금(사진 없음) + 진한 테두리. 사진이 있는 곳은 위의 coverage 가 덮는다."""
    sym = QgsFillSymbol.createSimple({"color": "255,255,255,0", "outline_color": "#555555", "outline_width": "0.35"})
    hatch = QgsLinePatternFillSymbolLayer()
    hatch.setLineAngle(45)
    hatch.setDistance(1.6)
    hatch.setColor(QColor("#bdbdbd"))
    hatch.setLineWidth(0.18)
    sym.insertSymbolLayer(0, hatch)
    lyr.setRenderer(QgsSingleSymbolRenderer(sym))
    pal = QgsPalLayerSettings()
    pal.isExpression = True
    pal.fieldName = ("\"name\" || '(' || \"face\" || ') · ' || \"view\" || '\\n' || "
                     "format_number(\"width_m\", 1) || ' × ' || format_number(\"height_m\", 1) || ' m · 균열 ' || "
                     "\"cracks\" || if(\"critical\" > 0, ' · 주요 ' || \"critical\", '')")
    pal.setFormat(text_format(8, "#1a1a1a", "white", True))
    pal.placement = cc.enum(Qgis, "LabelPlacement.OverPoint")
    pal.placementSettings().setOverlapHandling(cc.enum(Qgis, "LabelOverlapHandling.AllowOverlapAtNoCost"))
    pal.zIndex = 10  # 면 이름은 균열 번호보다 위
    props = pal.dataDefinedProperties()
    P = QgsPalLayerSettings
    props.setProperty(cc.enum(P, "Property.PositionX", "PositionX"),
                      QgsProperty.fromExpression("x_min($geometry)"))
    props.setProperty(cc.enum(P, "Property.PositionY", "PositionY"),
                      QgsProperty.fromExpression("y_max($geometry)"))
    props.setProperty(cc.enum(P, "Property.Hali", "Hali"), QgsProperty.fromValue("Left"))
    props.setProperty(cc.enum(P, "Property.Vali", "Vali"), QgsProperty.fromValue("Bottom"))
    pal.setDataDefinedProperties(props)
    lyr.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    lyr.setLabelsEnabled(True)


def style_coverage(lyr):
    lyr.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
        {"color": "#ece9e2", "outline_style": "no"})))


def short_labels(lyr, max_scale, size=7, color="white", halo="black"):
    """균열 번호를 면 안 번호(C073)로 짧게."""
    pal = QgsPalLayerSettings()
    pal.isExpression = True
    pal.fieldName = "regexp_substr(\"id\", 'C[0-9]+$')"
    pal.setFormat(text_format(size, color, halo, True))
    pal.placement = cc.enum(Qgis, "LabelPlacement.Horizontal")  # 짧고 꺾인 균열에도 붙게
    pal.placementSettings().setOverlapHandling(cc.enum(Qgis, "LabelOverlapHandling.AllowOverlapIfRequired"))
    if max_scale:
        pal.scaleVisibility = True
        pal.maximumScale, pal.minimumScale = 1, max_scale
    lyr.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    lyr.setLabelsEnabled(True)


def popup(lyr):
    """균열을 누르면 사진·크기·면 위치. 좌표는 면을 정면에서 본 가로·높이 (지도 좌표 아님)."""
    idx = lyr.fields().indexOf("photo")
    if idx >= 0:
        lyr.setEditorWidgetSetup(idx, QgsEditorWidgetSetup("ExternalResource", {
            "DocumentViewer": 1, "DocumentViewerHeight": 450, "RelativeStorage": 1,
            "FileWidget": True, "FileWidgetButton": False}))
        lyr.setFieldAlias(idx, "사진")
    lyr.setDisplayExpression('"id"')
    # 폭: 밝기 기반 추정 최대폭(11/10~ 결과)이 있으면 그것, 없으면 픽셀 폭(참고값)
    wtip = ('추정 최대폭 [% round("width_est_max_mm", 2) %] mm' if lyr.fields().indexOf("width_est_max_mm") >= 0
            else '최대폭 [% round("width_max_mm", 2) %] mm (참고값)')
    lyr.setMapTipTemplate(
        '<b>[% "id" %]</b> ([% "status" %][% if("critical" = \'주요\', \' · 주요 균열\', \'\') %])<br>'
        f'길이 [% round("length_m", 2) %] m · {wtip}<br>'
        '면 안 위치: 가로 [% round(x(centroid($geometry)), 1) %] m · 높이 [% round(y(centroid($geometry)), 1) %] m'
        '<br><img src="file:///[% @project_folder %]/[% "photo" %]" width="380">')
    open_url = Qgis.AttributeActionType.OpenUrl if hasattr(Qgis, "AttributeActionType") else QgsAction.OpenUrl
    act = QgsAction(open_url, "균열 사진 열기", 'file:///[% @project_folder %]/[% "photo" %]')
    act.setActionScopes({"Feature", "Canvas"})
    lyr.actions().addAction(act)


def export_png(proj, elem, layers, extent, png, n_all, n_main):
    """보고서용 입면도 그림 (A4 가로, 150 dpi)."""
    lay = QgsPrintLayout(proj)
    lay.initializeDefaults()
    lay.pageCollection().page(0).setPageSize(QgsLayoutSize(297, 210))

    def text(s, x, y, w, h, size, bold=False, color="#1a1a1a"):
        lb = QgsLayoutItemLabel(lay)
        lb.setText(s)
        lb.setTextFormat(text_format(size, color, None, bold))
        lay.addLayoutItem(lb)
        lb.attemptMove(QgsLayoutPoint(x, y))
        lb.attemptResize(QgsLayoutSize(w, h))

    text(f"{elem} 입면도 — 면별로 펼친 균열 위치 (균열 {n_all}개, 주요 {n_main}개)", 10, 6, 277, 10, 15, True)
    text("각 면을 정면에서 본 그림을 교각을 돌며 이웃한 순서로 펼쳤습니다 (하면은 아래에서, 상면은 위에서 봄). "
         "균열은 양옆 선으로 표시해 가운데 실제 균열 자리를 비워 둡니다.", 10, 15, 277, 8, 8.5, color="#444444")
    mp = QgsLayoutItemMap(lay)
    lay.addLayoutItem(mp)
    mp.attemptMove(QgsLayoutPoint(10, 24))
    mp.attemptResize(QgsLayoutSize(277, 160))
    mp.setCrs(NONE)
    mp.setLayers(layers)
    mp.zoomToExtent(extent)
    mp.setFrameEnabled(True)

    sb = QgsLayoutItemScaleBar(lay)
    sb.setStyle("Single Box")
    sb.setLinkedMap(mp)
    sb.applyDefaultSize()
    sb.setUnits(cc.enum(Qgis, "DistanceUnit.Unknown"))  # 로컬 좌표 = m 그대로
    sb.setNumberOfSegments(2)
    sb.setNumberOfSegmentsLeft(0)
    w = extent.width()
    sb.setUnitsPerSegment(next(s for s in (1, 2, 5, 10, 20, 50) if s * 8 >= w))
    sb.setUnitLabel("m")
    sb.setBackgroundEnabled(True)
    lay.addLayoutItem(sb)
    sb.attemptMove(QgsLayoutPoint(13, 167))

    text("빨강 = 주요 균열(번호)   노랑 = 균열   주황 = 검토필요   회색 빗금 = 사진이 없는 곳   "
         "전문가 검수 '아님' 판정은 뺐음", 10, 186, 277, 6, 8.5)
    text("좌표: 면을 정면에서 본 가로(오른쪽 +)·높이(가장 낮은 벽 바닥 = 0), 단위 m. 지도 좌표 아님. "
         + ("축척은 측량 태그(없는 사진 덩어리는 드론 고도) 기준 - 확인필요.txt. " if cc.TAG_NOTE == cc.TAG_NOTE_TAG
            else "축척은 드론 GPS 기준이라 수 % 오차 가능. ") + "폭은 사진 해상도 한계로 크게 잴 수 있음.", 10, 193, 277, 6, 7.5,
         color="#666666")
    st = QgsLayoutExporter.ImageExportSettings()
    st.dpi = 150
    res = QgsLayoutExporter(lay).exportToImage(str(png), st)
    if res != cc.enum(QgsLayoutExporter, "ExportResult.Success", "Success"):
        raise SystemExit(f"입면도 그림 저장 실패: {res}")


def build(gpkg, qgz=None, png=None):
    """입면도 프로젝트 저장 (QgsApplication 이 이미 켜져 있어야 함). make_qgis_project.py 에서도 부른다."""
    gpkg = Path(gpkg).resolve()
    elem = gpkg.stem.replace("_외관조사망도", "")
    qgz = Path(qgz or gpkg.parent / f"{elem}_입면도_QGIS.qgz").resolve()
    proj = QgsProject.instance()
    proj.clear()
    proj.setFileName(str(qgz))  # 사진 경로(photos/<id>.jpg)가 이 파일 기준
    proj.setCrs(NONE)

    faces = open_layer(gpkg, "faces", "면 (회색 빗금 = 사진 없음)")
    cover = open_layer(gpkg, "coverage", "사진이 찍힌 곳")
    cracks = open_layer(gpkg, "cracks", "균열", "\"human\" IS NULL OR \"human\" <> '아님'")
    main = open_layer(gpkg, "cracks", "주요 균열", "\"critical\" = '주요'")
    rejected = open_layer(gpkg, "cracks", "전문가 검수 '아님' (참고)", "\"human\" = '아님'")
    style_faces(faces)
    style_coverage(cover)
    cc.style_status(cracks)
    short_labels(cracks, 60)
    cc.style_main(main)
    short_labels(main, 0, 7.5, "#e8112d", "white")
    cc.style_excluded(rejected)
    for lr in (cracks, main, rejected):
        popup(lr)
    # featureCount() 는 같은 GPKG 를 여러 레이어로 열면 -1 이 나올 때가 있어 직접 셈
    n_all, n_main = (sum(1 for _ in lr.getFeatures()) for lr in (cracks, main))

    root = proj.layerTreeRoot()
    order = [rejected, main, cracks, cover, faces]
    for lr in order:
        proj.addMapLayer(lr, False)
        root.addLayer(lr)
    root.findLayer(rejected.id()).setItemVisibilityChecked(False)

    ext = QgsRectangle(faces.extent())
    ext.grow(max(ext.width(), ext.height()) * 0.06 + 1.5)
    proj.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(ext, NONE))
    if not proj.write():
        raise SystemExit("입면도 프로젝트 저장 실패")
    print(f"입면도 저장: {qgz} (균열 {n_all}개, 주요 {n_main}개, 면 {faces.featureCount()}개)")
    if png is not False:
        png = Path(png or gpkg.parent / f"{elem}_입면도.png")
        export_png(proj, elem, [main, cracks, cover, faces], ext, png, n_all, n_main)
        print(f"입면도 그림: {png}")
    return qgz


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    try:  # 측량 태그에 맞춘 결과면 안내문을 그에 맞게 (11/17). 인자 = <부재>_외관조사망도.gpkg (runs\<부재>\결과 안)
        cc.set_notes(Path(sys.argv[1]).resolve().parent.parent)
    except Exception:  # noqa: BLE001
        pass
    app = QgsApplication([], False)
    app.initQgis()
    build(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None, sys.argv[3] if len(sys.argv) > 3 else None)
    app.exitQgis()


if __name__ == "__main__":
    main()
