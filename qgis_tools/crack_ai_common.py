"""QGIS '균열 AI' 처리 도구들이 함께 쓰는 부분 (QGIS 파이썬에서 실행됨).

QGIS 파이썬에는 torch·ultralytics 가 없으므로 AI 추론은 프로그램 가상환경 파이썬(.venvs/crack)으로 따로 돌리고,
결과(JSON·GPKG)를 받아 QGIS 레이어로 만든다. 도구 파일은 QGIS 프로필의 processing/scripts 에 설치된다
(install_qgis_tools.py).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

from qgis.core import (Qgis, QgsCategorizedSymbolRenderer, QgsField, QgsLineSymbol, QgsPalLayerSettings,
                       QgsProcessingException, QgsProcessingLayerPostProcessorInterface, QgsRendererCategory,
                       QgsSimpleLineSymbolLayer, QgsSingleSymbolRenderer, QgsTextFormat, QgsVectorLayerSimpleLabeling)
from qgis.PyQt.QtCore import QMetaType, Qt
from qgis.PyQt.QtGui import QColor

PROGRAM = Path(__file__).resolve().parent.parent
PYTHON = Path(os.environ.get("CRACK_AI_PYTHON", Path.home() / ".venvs" / "crack" / "Scripts" / "python.exe"))
sys.path.insert(0, str(PROGRAM))
from korea_tm import epsg_for  # noqa: E402,F401  (도구들이 가져다 씀)


def enum(obj, *names):
    """QGIS 3/4 사이에 바뀐 열거형 이름을 차례로 찾는다 (예: QgsProcessingParameterFile.Folder -> .Behavior.Folder)."""
    for n in names:
        cur = obj
        try:
            for part in n.split("."):
                cur = getattr(cur, part)
            return cur
        except AttributeError:
            continue
    raise AttributeError(f"{obj}: {names}")


def run(args, feedback, cwd=None):
    """가상환경 파이썬으로 명령 실행. 출력 줄을 처리 도구 로그로 보내고 '취소' 버튼을 누르면 멈춘다."""
    if not PYTHON.exists():
        raise QgsProcessingException(f"분석용 파이썬을 찾을 수 없습니다: {PYTHON} (README '새 PC 에 설치' 참고)")
    cmd = [str(PYTHON), "-X", "utf8", "-u"] + [str(a) for a in args]
    feedback.pushInfo("실행: " + " ".join(cmd))
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.Popen(cmd, cwd=str(cwd or PROGRAM), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", creationflags=flags)
    for line in p.stdout:
        line = line.rstrip()
        if line:
            feedback.pushInfo(line)
        if feedback.isCanceled():
            p.kill()
            raise QgsProcessingException("사용자가 취소했습니다")
    if p.wait() != 0:
        raise QgsProcessingException(f"분석이 실패했습니다 (종료 코드 {p.returncode}). 위 로그를 확인하세요.")


def labels(layer, max_scale):
    """확대했을 때만 균열 번호 표시."""
    pal = QgsPalLayerSettings()
    pal.fieldName = "id"
    fmt = QgsTextFormat()
    fmt.setSize(8)
    fmt.setColor(QColor("white"))
    fmt.buffer().setEnabled(True)
    fmt.buffer().setColor(QColor("black"))
    pal.setFormat(fmt)
    pal.scaleVisibility = True
    pal.maximumScale, pal.minimumScale = 1, max_scale
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


GAP_M = 0.05  # 균열에서 양옆 선까지 실제 거리 (교수님 2차 피드백: 약 5 cm 띄워 속이 빈 선으로)


def crack_symbol(color, width=0.45, gap=None, min_mm=0.7):
    """균열 바로 위가 아니라 양옆을 따라 그리는 선 두 줄. 가운데를 비워 영상의 균열이 그대로 보인다.
    gap = 지도 단위로 띄울 거리(GAP_M 을 그 레이어 단위로 바꾼 값). 축소해도 두 줄이 붙지 않게 화면에서
    최소 min_mm 는 띄운다. gap 이 없으면(단위를 모를 때) 화면 기준 1 mm."""
    from qgis.core import QgsMapUnitScale
    sym = QgsLineSymbol()
    sym.deleteSymbolLayer(0)
    for sign in (1, -1):
        sl = QgsSimpleLineSymbolLayer.create({"line_color": color, "line_width": str(width), "capstyle": "flat",
                                              "joinstyle": "round"})
        if gap:
            sl.setOffset(sign * gap)
            sl.setOffsetUnit(enum(Qgis, "RenderUnit.MapUnits"))
            mus = QgsMapUnitScale()
            mus.minSizeMMEnabled, mus.minSizeMM = True, min_mm
            sl.setOffsetMapUnitScale(mus)
        else:
            sl.setOffset(sign * 1.0)
        sym.appendSymbolLayer(sl)
    return sym


def style_status(layer, gap=GAP_M):
    """판정별 색: 균열 = 노랑, 검토필요 = 주황 (관리 화면·보고서와 같은 색). 균열 양옆 5 cm 를 따라 그림."""
    cats = [QgsRendererCategory(v, crack_symbol(c, 0.45, gap), v)
            for v, c in (("균열", "#ffd400"), ("검토필요", "#ff8c00"))]
    layer.setRenderer(QgsCategorizedSymbolRenderer("status", cats))
    labels(layer, 300)


def style_main(layer, gap=GAP_M):
    """주요 균열: 같은 자리에 굵은 빨강 (전체 균열 레이어 위에 겹쳐 그림)."""
    layer.setRenderer(QgsSingleSymbolRenderer(crack_symbol("#e8112d", 0.7, gap, 0.9)))
    labels(layer, 1000)


def style_excluded(layer, gap=GAP_M):
    """수평선 제외(검토용): 회색 점선으로 양옆."""
    sym = crack_symbol("#9a9a9a", 0.35, gap)
    for sl in sym.symbolLayers():
        sl.setPenStyle(Qt.PenStyle.DashLine)
    layer.setRenderer(QgsSingleSymbolRenderer(sym))
    labels(layer, 300)


def style_hidden_excluded(layer, gap=GAP_M):
    """검토용 레이어: 회색 점선으로 그리고 처음에는 꺼 둠 (레이어 패널에서 켜서 확인)."""
    from qgis.core import QgsProject
    style_excluded(layer, gap)
    node = QgsProject.instance().layerTreeRoot().findLayer(layer.id())
    if node is not None:
        node.setItemVisibilityChecked(False)


# 한국 측량 관례: X = 북(N), Y = 동(E). QGIS 내부 x 는 동쪽, y 는 북쪽이라 이름으로 분명히 적는다.
COORD_NOTE = "드론 GPS 기준, 수 m 오차"
COORD_TIP = ('<br>북 N [% round(y(centroid($geometry)), 1) %] m · 동 E [% round(x(centroid($geometry)), 1) %] m '
             f'<span style="color:gray">({COORD_NOTE})</span>')


def add_coord_fields(layer):
    """속성표·식별 창에 균열 중심 좌표를 '북 N (m) / 동 E (m)' (0.1 m) 로 보여 주는 계산 필드."""
    if layer.crs().isGeographic():
        return
    for name, expr in (("북 N (m)", "round(y(centroid($geometry)), 1)"),
                       ("동 E (m)", "round(x(centroid($geometry)), 1)")):
        if layer.fields().indexOf(name) < 0:
            layer.addExpressionField(expr, QgsField(name, QMetaType.Type.Double))


# ---------------------------------------------------------------- 위성 지도용 부재·면 위치
FACE_KO = {"N": "북측면", "NE": "북동측면", "E": "동측면", "SE": "남동측면", "S": "남측면", "SW": "남서측면",
           "W": "서측면", "NW": "북서측면", "T": "상면", "B": "하면"}
FACE_AZ = {"N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SW": 225, "W": 270, "NW": 315}  # 벽면 바깥 방위


def face_marks(tm_layer, main_ids=()):
    """균열(평면 투영)을 면별로 모아 위성 지도에 그릴 '부재·면 위치'를 만든다.
    부재: 벽면 균열 점들의 주축에 맞춘 사각형(3~97% 범위). 벽면: 그 사각형의 변 중 바깥 방향이 면 이름 방위
    (예: SE = 135°)에 가장 가까운 변. 상면·하면: 사각형 가운데 점.
    반환: (면 목록 [{face, face_ko, kind, geom, n_all, n_crack, n_main, label, lx, ly}], 부재 다각형)"""
    import math

    import numpy as np
    from qgis.core import QgsGeometry, QgsPointXY
    by = {}
    main_ids = set(main_ids)
    for f in tm_layer.getFeatures():
        face = str(f["element"]).rsplit("-", 1)[-1]
        d = by.setdefault(face, {"pts": [], "n": 0, "c": 0, "m": 0})
        d["pts"] += [(v.x(), v.y()) for v in f.geometry().vertices()]
        d["n"] += 1
        d["c"] += f["status"] == "균열"
        d["m"] += f["id"] in main_ids
    if not by:
        return [], None
    wall = [p for k, d in by.items() if k in FACE_AZ for p in d["pts"]] or [p for d in by.values() for p in d["pts"]]
    p = np.array(wall, float)
    c0 = np.median(p, axis=0)
    w, v = np.linalg.eigh(np.cov((p - c0).T))
    u = v[:, np.argmax(w)]
    n = np.array([-u[1], u[0]])
    (a0, a1), (b0, b1) = np.percentile((p - c0) @ u, [3, 97]), np.percentile((p - c0) @ n, [3, 97])
    if b1 - b0 < 1.0:  # 한쪽 벽만 찍혔으면 폭을 1 m 로
        b0, b1 = (b0 + b1) / 2 - 0.5, (b0 + b1) / 2 + 0.5
    ctr = c0 + u * (a0 + a1) / 2 + n * (b0 + b1) / 2
    hu, hn = (a1 - a0) / 2, (b1 - b0) / 2
    corner = [ctr + u * su * hu + n * sn * hn for su, sn in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    box = QgsGeometry.fromPolygonXY([[QgsPointXY(*q) for q in corner + corner[:1]]])
    # 변: (바깥 방향, 양 끝점)
    sides = [(n * -1, corner[0], corner[1]), (u, corner[1], corner[2]), (n, corner[2], corner[3]),
             (u * -1, corner[3], corner[0])]
    r = max(hu, hn) + 5  # 이름표는 부재 밖으로
    def side_of(az):
        return min(sides, key=lambda s: abs((math.degrees(math.atan2(s[0][0], s[0][1])) - az + 180) % 360 - 180))

    used = [id(side_of(FACE_AZ[f])) for f in by if f in FACE_AZ]
    free = [s for s in sides if id(s) not in used] or sides[:1]
    faces = []
    for face, d in by.items():
        if face in FACE_AZ:
            az = FACE_AZ[face]
            out, a, b = side_of(az)
            geom = QgsGeometry.fromPolylineXY([QgsPointXY(*a), QgsPointXY(*b)])
            lp = (a + b) / 2 + out * (r - (hn if abs(out @ n) > 0.5 else hu))
            kind = "wall"
        else:  # 상면·하면 이름표는 벽면 이름표가 없는 쪽 변 밖에 (상면이 앞, 하면이 뒤)
            geom = QgsGeometry.fromPointXY(QgsPointXY(*ctr))
            out, a, b = free[0] if face == "T" or len(free) == 1 else free[1]
            along = (b - a) / max(np.linalg.norm(b - a), 1e-9)
            k = 0 if len(free) > 1 else (-2.5 if face == "T" else 2.5)
            lp = (a + b) / 2 + out * (r - (hn if abs(out @ n) > 0.5 else hu)) + along * k
            kind = "point"
        label = f"{FACE_KO.get(face, face)}({face}) 균열 {d['n']}" + (f" · 주요 {d['m']}" if d["m"] else "")
        faces.append({"face": face, "face_ko": FACE_KO.get(face, face), "kind": kind, "geom": geom,
                      "n_all": d["n"], "n_crack": int(d["c"]), "n_main": int(d["m"]), "label": label,
                      "lx": float(lp[0]), "ly": float(lp[1])})
    # 이름표끼리 겹치지 않게: 위치도 축척(지도 1 mm 가 몇 m 인지)으로 이름표 한 줄 높이·폭을 m 로 어림해,
    # 가로로 겹칠 만큼 가까운 이름표는 한 줄 높이 이상 아래로 내림 (9pt + 테두리 ≈ 4.5 mm 높이, 약 60 mm 폭)
    box = box.buffer(0.4, 2)
    mpm = map_m_per_mm(location_view(box.boundingBox()))
    line_h, wide = 4.5 * mpm, 60 * mpm
    placed = []
    for f in sorted(faces, key=lambda f: -f["ly"]):
        for g in sorted(placed, key=lambda g: -g["ly"]):  # 위에서부터 차례로 피해 내려감
            if abs(f["lx"] - g["lx"]) < wide and abs(g["ly"] - f["ly"]) < line_h:
                f["ly"] = g["ly"] - line_h
        placed.append(f)
    return faces, box


def location_view(member_extent, page_w=277, page_h=160):
    """위치도 지도 칸 범위: 교량이 보이게 부재 범위보다 넓게, 지도 칸 비율(가로 page_w mm, 세로 page_h mm)에 맞춤."""
    from qgis.core import QgsRectangle
    view = QgsRectangle(member_extent)
    view.grow(max(view.width(), view.height()) * 1.2 + 18)
    return fit_aspect(view, page_w, page_h)


def fit_aspect(view, page_w=277, page_h=160):
    """범위를 지도 칸 비율에 맞게 가로나 세로로 넓힘 (가운데 기준)."""
    from qgis.core import QgsRectangle
    c = view.center()
    if view.height() < view.width() * page_h / page_w:
        h = view.width() * page_h / page_w
        return QgsRectangle(view.xMinimum(), c.y() - h / 2, view.xMaximum(), c.y() + h / 2)
    w = view.height() * page_w / page_h
    return QgsRectangle(c.x() - w / 2, view.yMinimum(), c.x() + w / 2, view.yMaximum())


def map_m_per_mm(view, page_w=277):
    """위치도에서 종이 1 mm 가 지도에서 몇 m 인지."""
    return view.width() / page_w


def write_face_layers(gpkg, main_ids=()):
    """GPKG 의 cracks_tm 으로 face_marks 를 구해 member_tm(부재)·faces_tm(벽면 선)·faces_pt_tm(상·하면 점) 레이어로 저장."""
    from qgis.core import (QgsFeature, QgsProject, QgsVectorFileWriter, QgsVectorLayer)
    tm = QgsVectorLayer(f"{gpkg}|layername=cracks_tm", "t", "ogr")
    faces, box = face_marks(tm, main_ids)
    crs = tm.crs().authid()
    elem = str(next(tm.getFeatures())["element"]).rsplit("-", 1)[0] if faces else ""
    del tm  # 같은 GPKG 에 쓰기 전에 닫음
    if not faces:
        return False
    attrs = ("field=face:string&field=face_ko:string&field=n_all:integer&field=n_crack:integer"
             "&field=n_main:integer&field=label:string&field=lx:double&field=ly:double")
    out = []
    mem = QgsVectorLayer(f"Polygon?crs={crs}&field=element:string&field=n_all:integer&field=n_main:integer",
                         "member_tm", "memory")
    ft = QgsFeature(mem.fields())
    ft.setGeometry(box)
    ft.setAttributes([elem, sum(f["n_all"] for f in faces), sum(f["n_main"] for f in faces)])
    mem.dataProvider().addFeatures([ft])
    out.append(mem)
    for name, kind, gtype in (("faces_tm", "wall", "LineString"), ("faces_pt_tm", "point", "Point")):
        lyr = QgsVectorLayer(f"{gtype}?crs={crs}&{attrs}", name, "memory")
        feats = []
        for f in faces:
            if f["kind"] != kind:
                continue
            ft = QgsFeature(lyr.fields())
            ft.setGeometry(f["geom"])
            ft.setAttributes([f[k] for k in ("face", "face_ko", "n_all", "n_crack", "n_main", "label", "lx", "ly")])
            feats.append(ft)
        lyr.dataProvider().addFeatures(feats)
        out.append(lyr)
    for lyr in out:
        opt = QgsVectorFileWriter.SaveVectorOptions()
        opt.driverName, opt.layerName = "GPKG", lyr.name()
        opt.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer
        res = QgsVectorFileWriter.writeAsVectorFormatV3(lyr, str(gpkg), QgsProject.instance().transformContext(), opt)
        if res[0] != QgsVectorFileWriter.NoError:
            raise RuntimeError(f"{lyr.name()} 저장 실패: {res}")
    return True


def face_label(layer, size=9):
    """면 이름표: 부재 밖(lx, ly)에 두고 지시선으로 잇는다."""
    from qgis.core import QgsPalLayerSettings as P, QgsProperty, QgsSimpleLineCallout
    pal = P()
    pal.fieldName = "label"
    fmt = QgsTextFormat()
    fmt.setSize(size)
    fmt.setColor(QColor("white"))
    fmt.buffer().setEnabled(True)
    fmt.buffer().setSize(1.2)
    fmt.buffer().setColor(QColor("#102030"))
    pal.setFormat(fmt)
    props = pal.dataDefinedProperties()
    props.setProperty(enum(P, "Property.PositionX", "PositionX"), QgsProperty.fromField("lx"))
    props.setProperty(enum(P, "Property.PositionY", "PositionY"), QgsProperty.fromField("ly"))
    pal.setDataDefinedProperties(props)
    # 위치를 정해 둔 이름표라 다른 이름표(태그 번호 등)와 겹쳐도 빠지지 않게
    pal.placementSettings().setOverlapHandling(enum(Qgis, "LabelOverlapHandling.AllowOverlapAtNoCost"))
    pal.priority = 10
    pal.zIndex = 5  # 태그 번호보다 위에 그림
    co = QgsSimpleLineCallout()
    co.setEnabled(True)
    co.setLineSymbol(QgsLineSymbol.createSimple({"line_color": "white", "line_width": "0.35"}))
    pal.setCallout(co)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


class Styler(QgsProcessingLayerPostProcessorInterface):
    """처리 결과 레이어가 지도에 올라온 뒤 색·번호를 입힌다."""
    _keep = []  # 후처리기가 사라지지 않게 붙잡아 둠

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        Styler._keep.append(self)

    def postProcessLayer(self, layer, context, feedback):
        if layer is not None and layer.isValid():
            self.fn(layer)
            layer.triggerRepaint()


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def result_gpkg(folder):
    """runs\\<부재> 또는 그 결과 폴더 -> (결과 폴더, 부재코드, 균열 GPKG)."""
    folder = Path(folder)
    out = folder / "결과" if (folder / "결과").is_dir() else folder
    g = sorted(out.glob("*_균열.gpkg"))
    if not g:
        raise QgsProcessingException(f"균열 GPKG 가 없습니다: {out} (분석이 끝난 runs\\<부재> 폴더를 고르세요)")
    return out, g[0].stem.replace("_균열", ""), g[0]


def ensure_tm(gpkg, context):
    """GPKG 에 한국 TM 레이어(cracks_tm)가 없으면 만든다 -> (레이어 소스 문자열, EPSG 코드)."""
    from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsVectorFileWriter,
                           QgsVectorLayer)
    tm_src = f"{gpkg}|layername=cracks_tm"
    t = QgsVectorLayer(tm_src, "t", "ogr")
    if t.isValid() and t.featureCount() > 0:
        return tm_src, t.crs().postgisSrid()
    src = QgsVectorLayer(f"{gpkg}|layername=cracks", "src", "ogr")
    c = QgsCoordinateTransform(src.crs(), QgsCoordinateReferenceSystem("EPSG:4326"),
                               context.transformContext()).transform(src.extent().center())
    code, _ = epsg_for(c.x())
    opt = QgsVectorFileWriter.SaveVectorOptions()
    opt.driverName, opt.layerName = "GPKG", "cracks_tm"
    opt.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer
    opt.ct = QgsCoordinateTransform(src.crs(), QgsCoordinateReferenceSystem(f"EPSG:{code}"), context.transformContext())
    QgsVectorFileWriter.writeAsVectorFormatV3(src, str(gpkg), context.transformContext(), opt)
    return tm_src, code


def load_results(folder, context, feedback, set_crs=True):
    """분석 결과를 지금 QGIS 프로젝트에 올린다: 전체 균열(판정별 색) + 주요 균열(굵은 빨강), 한국 TM 좌표.
    균열을 누르면 사진이 보이게 (결과 폴더의 photos)."""
    from qgis.core import QgsCoordinateReferenceSystem, QgsProcessingContext, QgsProject, QgsVectorLayer
    out, elem, gpkg = result_gpkg(folder)
    tm_src, code = ensure_tm(gpkg, context)
    photos = (out / "photos").as_posix()
    # 폭: 밝기 기반 추정 최대폭(11/10~ 결과)이 있으면 그것, 없으면 예전 픽셀 폭
    probe = QgsVectorLayer(f"{gpkg}|layername=cracks", "probe", "ogr")
    wt = ('추정 최대폭 [% round("width_est_max_mm", 2) %] mm'
          if probe.isValid() and probe.fields().indexOf("width_est_max_mm") >= 0 else '최대폭 [% round("width_max_mm", 2) %] mm')
    tip = ('<b>[% "id" %]</b> ([% "status" %])<br>길이 [% round("length_m", 2) %] m · '
           f'{wt}{COORD_TIP}<br><img src="file:///{photos}/[% "id" %].jpg" width="380">')

    def finish(style):
        def fn(layer):
            style(layer)
            add_coord_fields(layer)
            layer.setMapTipTemplate(tip)
            layer.setDisplayExpression('"id"')
            if set_crs:
                QgsProject.instance().setCrs(QgsCoordinateReferenceSystem(f"EPSG:{code}"))
        return fn

    loaded = []
    for name, subset, style in ((f"{elem} 균열 (EPSG:{code})", None, style_status), (None, "main", style_main)):
        if subset:
            j = out / f"{elem}_주요균열.json"
            ids = read_json(j).get("main", []) if j.exists() else []
            if not ids:
                feedback.pushInfo("주요 균열 목록이 없어 전체 균열만 올립니다 (관리 화면에서 '주요 균열 망도·목록 다시 만들기')")
                continue
            name = f"{elem} 주요 균열 {len(ids)}개"
        lyr = QgsVectorLayer(tm_src, name, "ogr")
        if subset:
            lyr.setSubsetString('"id" IN (' + ",".join("'" + i.replace("'", "''") + "'" for i in ids) + ")")
        context.temporaryLayerStore().addMapLayer(lyr)
        det = QgsProcessingContext.LayerDetails(name, context.project(), name)
        det.forceName = True  # 없으면 QGIS 가 GPKG 레이어 이름(cracks_tm)을 씀
        det.setPostProcessor(Styler(finish(style)))
        context.addLayerToLoadOnCompletion(lyr.id(), det)
        loaded.append(lyr.id())
        feedback.pushInfo(f"{name}: {lyr.featureCount()}개")

    # 부재·면 위치 (make_qgis_project.py 가 만든 레이어가 있으면): 균열은 측면·하면에 있으므로 평면 지도에서는 이것으로 위치를 봄
    for lname, name, style in (("member_tm", f"{elem} 부재 위치", style_member),
                               ("faces_tm", f"{elem} 면 위치 (벽면)", style_faces),
                               ("faces_pt_tm", f"{elem} 면 위치 (상·하면)", style_faces)):
        lyr = QgsVectorLayer(f"{gpkg}|layername={lname}", name, "ogr")
        if not lyr.isValid():
            continue
        context.temporaryLayerStore().addMapLayer(lyr)
        det = QgsProcessingContext.LayerDetails(name, context.project(), name)
        det.forceName = True
        det.setPostProcessor(Styler(style))
        context.addLayerToLoadOnCompletion(lyr.id(), det)
        loaded.append(lyr.id())
    return loaded, code


def style_member(layer):
    """부재 위치: 흰 점선 테두리 (교각·거더는 상판 아래에 있어 위성영상에는 보이지 않음)."""
    from qgis.core import QgsFillSymbol
    layer.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
        {"color": "255,255,255,40", "outline_color": "white", "outline_width": "0.6", "outline_style": "dash"})))
    pal = QgsPalLayerSettings()
    pal.fieldName = "element"
    fmt = QgsTextFormat()
    fmt.setSize(10)
    fmt.setColor(QColor("white"))
    fmt.buffer().setEnabled(True)
    fmt.buffer().setColor(QColor("black"))
    pal.setFormat(fmt)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


def style_faces(layer):
    """면 위치: 벽면은 굵은 하늘색 선, 상·하면은 하늘색 동그라미 + 지시선 이름표 (면 이름·균열 수·주요 균열 수)."""
    from qgis.core import QgsMarkerSymbol
    if layer.geometryType() == enum(Qgis, "GeometryType.Point"):
        sym = QgsMarkerSymbol.createSimple({"name": "circle", "color": "0,180,255,90", "outline_color": "#00b4ff",
                                            "outline_width": "0.6", "size": "5"})
    else:
        sym = QgsLineSymbol.createSimple({"line_color": "#00b4ff", "line_width": "1.6", "capstyle": "flat"})
    layer.setRenderer(QgsSingleSymbolRenderer(sym))
    face_label(layer)


# ---------------------------------------------------------------- QR 태그 측량점 (교수님 측량 성과)
TAG_CSV = PROGRAM / "docs" / "QR태그_측량성과_T01-T12.csv"
TAG_TIERS = (("하단", "#2f6bff"), ("중단", "#22b573"), ("상단", "#d946ef"))  # 균열 노랑·주황·빨강, 면 하늘색과 겹치지 않게
TAG_NOTE_GPS = ("QR 태그 측량점(T01~T12)은 측량 좌표(EPSG:5187)입니다. 균열·면 위치는 아직 드론 GPS 기준이라 "
                "측량점과 5~10 m 어긋나 보이는 것이 정상입니다 (태그 보정 적용 전).")
TAG_NOTE_TAG = ("QR 태그 측량점(T01~T12)은 측량 좌표(EPSG:5187)입니다. 균열·면 위치도 측량 태그에 맞춘 좌표라 측량점이 부재 위에 "
                "놓여 보여야 합니다 (태그가 없는 사진 덩어리는 드론 GPS 기준 - 확인필요.txt).")
TAG_NOTE = TAG_NOTE_GPS
COORD_NOTE_GPS = COORD_NOTE
COORD_NOTE_TAG = "측량 태그에 맞춘 좌표 - 태그가 없는 사진 덩어리는 드론 GPS 기준"


def set_notes(work):
    """안내문을 결과에 맞게 고름 (2026-11-17): 3D 결과가 측량 태그에 맞춘 것(태그 보정 tag_georef, 또는 덩어리별로 세운 모델에 태그 덩어리)이면
    '드론 GPS 기준이라 5~10 m 어긋난다'는 문구 대신 '측량 태그에 맞춘 좌표'로. work = runs\\<부재> 폴더. 돌려주는 값: 태그에 맞췄는지."""
    global TAG_NOTE, COORD_NOTE, COORD_TIP
    import json
    from pathlib import Path
    work = Path(work)
    f = work / "2d" / "3d" / f"{work.name}_cracks_3d.json"
    s = {}
    try:
        if f.exists():
            s = json.load(open(f, encoding="utf-8")).get("summary", {})
    except Exception:  # noqa: BLE001 - 안내문만 정하는 것이라 못 읽으면 예전 문구
        s = {}
    tagged = bool(s.get("측량 태그 보정")) or "위치 = 측량 태그" in str(s.get("덩어리별 세움", ""))
    TAG_NOTE = TAG_NOTE_TAG if tagged else TAG_NOTE_GPS
    COORD_NOTE = COORD_NOTE_TAG if tagged else COORD_NOTE_GPS
    COORD_TIP = ('<br>북 N [% round(y(centroid($geometry)), 1) %] m · 동 E [% round(x(centroid($geometry)), 1) %] m '
                 f'<span style="color:gray">({COORD_NOTE})</span>')
    return tagged


def tag_layer(name="QR 태그 측량점 (T01~T12)"):
    """docs 의 태그 측량 CSV(tag,N,E,Z,...; X = 북 N, Y = 동 E)를 그대로 여는 점 레이어 (Z 포함). 파일이 없으면 None."""
    from qgis.core import QgsLayerMetadata, QgsVectorLayer
    from qgis.PyQt.QtCore import QUrl
    if not TAG_CSV.exists():
        return None
    url = QUrl.fromLocalFile(str(TAG_CSV)).toString()
    lyr = QgsVectorLayer(f"{url}?type=csv&delimiter=,&encoding=UTF-8&xField=E&yField=N&zField=Z&crs=EPSG:5187"
                         "&spatialIndex=no&subsetIndex=no&watchFile=no", name, "delimitedtext")
    if not lyr.isValid():
        return None
    md = QgsLayerMetadata()
    md.setTitle(name)
    md.setAbstract(TAG_NOTE + " Z 는 표고로 전제 (정표고·타원체고 확인 전).")
    lyr.setMetadata(md)
    return lyr


def style_tags(layer):
    """태그 측량점: 계층(하단·중단·상단)별 색 네모 + 번호."""
    from qgis.core import QgsMarkerSymbol
    cats = [QgsRendererCategory(t, QgsMarkerSymbol.createSimple(
        {"name": "square", "color": c, "outline_color": "black", "outline_width": "0.3", "size": "3"}), f"태그 {t}")
        for t, c in TAG_TIERS]
    layer.setRenderer(QgsCategorizedSymbolRenderer("tier", cats))
    pal = QgsPalLayerSettings()
    pal.fieldName = "tag"
    fmt = QgsTextFormat()
    fmt.setSize(7.5)
    fmt.setColor(QColor("white"))
    fmt.buffer().setEnabled(True)
    fmt.buffer().setColor(QColor("black"))
    pal.setFormat(fmt)
    pal.dist = 1.2
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)
    layer.setMapTipTemplate('<b>[% "tag" %]</b> ([% "group" %] · [% "tier" %])<br>북 N [% "N" %] m · 동 E [% "E" %] m · '
                            f'Z [% "Z" %] m<br><span style="color:gray">{TAG_NOTE}</span>')
