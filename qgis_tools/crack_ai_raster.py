"""QGIS 처리 도구: 래스터 영상에서 균열 자동 디지타이징 (AI).

사람이 영상 위에 균열을 선으로 따라 그리던 '수동 디지타이징'을 AI 가 대신한다. 정사영상·면 전개 영상·드론 사진 등
QGIS 에 올린 래스터 한 장에서 균열 중심선을 찾아 선 레이어로 만든다 (래스터와 같은 좌표계, 길이는 m, 폭은 mm).
탐지·판정은 본 분석(crack_pipeline.py)과 같은 모델·검증기·기준을 쓴다.
"""
import math
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, r"__TOOLS__")  # 설치할 때 프로그램 폴더의 qgis_tools 경로로 바뀜
import crack_ai_common as cc  # noqa: E402
from osgeo import gdal  # noqa: E402
from qgis.core import (Qgis, QgsDistanceArea, QgsFeature, QgsFeatureSink, QgsField, QgsFields, QgsGeometry,  # noqa: E402
                       QgsPointXY, QgsProcessing, QgsProcessingAlgorithm, QgsProcessingException,
                       QgsProcessingParameterBoolean, QgsProcessingParameterFeatureSink, QgsProcessingParameterNumber,
                       QgsProcessingParameterRasterLayer, QgsProject, QgsUnitTypes)
from qgis.PyQt.QtCore import QMetaType  # noqa: E402


class CrackDigitizeRaster(QgsProcessingAlgorithm):
    INPUT, GSD, CONFIRMED, HORIZ, STRAIGHT, OUTPUT = ("INPUT", "GSD_MM", "ONLY_CONFIRMED", "HORIZ_DEG", "STRAIGHT_PX",
                                                      "OUTPUT")
    HORIZ_OUT, STRAIGHT_OUT = "HORIZONTAL", "STRAIGHT"

    def name(self):
        return "crack_ai_raster"

    def displayName(self):
        return "1. 래스터 영상에서 균열 자동 디지타이징 (AI)"

    def group(self):
        return "균열 AI (교량균열_자동분석)"

    def groupId(self):
        return "crack_ai"

    def shortHelpString(self):
        return ("선택한 래스터(정사영상, 면 전개 영상, 드론 사진 등)에서 AI 가 균열을 찾아 중심선을 선 레이어로 그립니다.\n"
                "· 좌표계가 있는 래스터는 지도 좌표로, 없는 사진은 픽셀 좌표로 그립니다.\n"
                "· 1픽셀 크기(mm)를 비워 두면 래스터의 픽셀 크기로 계산합니다. 좌표가 없는 사진은 꼭 입력하세요.\n"
                "· 표시: 균열 양옆 5 cm 를 따라 속이 빈 선 두 줄 (가운데 실제 균열이 보이게).\n"
                "· 판정: 균열(검증기가 확신) / 검토필요. 폭은 사진 해상도 한계로 실제보다 크게 잴 수 있습니다.\n"
                "· 수평선 제외: 영상 가로축에서 정한 각도(기본 10°) 안의 길쭉한 선은 시공 이음·거푸집 자국일 때가 많아\n"
                "  균열 레이어에서 빼고 '수평선 제외(검토용)' 레이어에 따로 둡니다 (기본 꺼짐, 진짜 수평 균열이 약 6% 섞임).\n"
                "  측면을 정면에서 찍은 사진·면 전개 영상용입니다. 하면을 올려다본 사진이나 북쪽이 위인 정사영상은 0(끄기).\n"
                "· 곧은 선 제외: 중심선을 직선으로 맞췄을 때 벗어난 정도(RMS)가 기본 1.5 px 미만인 자로 잰 듯 곧은 선은\n"
                "  '곧은 선(검토용)' 레이어로 뺍니다 (균열은 삐뚤빼뚤 나감, 진짜 균열 약 12% 섞임 -> 기본 꺼짐).\n"
                "  1.5 px 는 1픽셀 0.51 mm 사진 기준(약 0.8 mm). 해상도가 크게 다르면(50 mm 렌즈 근접 등) 다시 맞추세요.\n"
                "· GPU 가 있으면 8192×5460 사진 한 장에 약 10초, CPU 는 약 30초.")

    def createInstance(self):
        return CrackDigitizeRaster()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterRasterLayer(self.INPUT, "균열을 찾을 래스터 영상"))
        p = QgsProcessingParameterNumber(self.GSD, "1픽셀 크기 (mm, 0 = 래스터에서 계산)",
                                         cc.enum(QgsProcessingParameterNumber, "Type.Double", "Double"), 0.0, False, 0.0)
        self.addParameter(p)
        self.addParameter(QgsProcessingParameterBoolean(self.CONFIRMED, "확정 균열만 (검토필요 제외)", False))
        self.addParameter(QgsProcessingParameterNumber(
            self.HORIZ, "수평선 제외 각도 (°, 영상 가로축 기준, 0 = 끄기)",
            cc.enum(QgsProcessingParameterNumber, "Type.Double", "Double"), 10.0, False, 0.0, 45.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.STRAIGHT, "곧은 선 제외 기준 (직선에서 벗어난 RMS, px, 0 = 끄기)",
            cc.enum(QgsProcessingParameterNumber, "Type.Double", "Double"), 1.5, False, 0.0, 20.0))
        line = cc.enum(Qgis, "ProcessingSourceType.VectorLine") if hasattr(Qgis, "ProcessingSourceType") \
            else QgsProcessing.TypeVectorLine
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "AI 균열 중심선", line))
        self.addParameter(QgsProcessingParameterFeatureSink(self.HORIZ_OUT, "수평선 제외 (검토용)", line, optional=True))
        self.addParameter(QgsProcessingParameterFeatureSink(self.STRAIGHT_OUT, "곧은 선 제외 (검토용)", line,
                                                            optional=True))

    def processAlgorithm(self, parameters, context, feedback):
        layer = self.parameterAsRasterLayer(parameters, self.INPUT, context)
        if layer is None:
            raise QgsProcessingException("래스터를 고르세요")
        path = layer.source().split("|")[0]
        ds = gdal.Open(path)
        if ds is None:
            raise QgsProcessingException(f"파일로 된 래스터만 쓸 수 있습니다: {path}")
        gt = list(ds.GetGeoTransform())
        crs = layer.crs()
        georef = crs.isValid() and gt != [0, 1, 0, 0, 0, 1]
        if not georef:  # 좌표 없는 사진: QGIS 가 그리는 방식대로 왼쪽 위 (0,0), 아래로 갈수록 y 음수
            gt = [0, 1, 0, 0, 0, -1]

        # 1픽셀 크기 (mm)
        gsd = self.parameterAsDouble(parameters, self.GSD, context)
        if gsd <= 0:
            if not georef:
                raise QgsProcessingException("좌표가 없는 영상은 '1픽셀 크기(mm)'를 입력하세요 (예: 드론 사진 0.5)")
            px = math.hypot(gt[1], gt[4]), math.hypot(gt[2], gt[5])
            if crs.isGeographic():
                lat = math.radians(gt[3] + gt[5] * ds.RasterYSize / 2)
                m = (px[0] * 111320 * math.cos(lat) + px[1] * 110540) / 2
            else:
                m = (px[0] + px[1]) / 2 * QgsUnitTypes.fromUnitToUnitFactor(
                    crs.mapUnits(), cc.enum(Qgis, "DistanceUnit.Meters"))
            gsd = m * 1000
        feedback.pushInfo(f"영상 {ds.RasterXSize}×{ds.RasterYSize}px, 1픽셀 {gsd:.3f} mm, "
                          f"좌표계 {crs.authid() if georef else '없음(픽셀 좌표)'}")

        # 모델 입력 영상: JPEG/PNG/8비트 TIFF 는 그대로, 그 밖에는 8비트 PNG 로
        tmp = Path(tempfile.mkdtemp(prefix="crack_ai_"))
        img = path
        drv = ds.GetDriver().ShortName
        if drv not in ("JPEG", "PNG", "BMP") and not (drv == "GTiff" and ds.GetRasterBand(1).DataType == gdal.GDT_Byte):
            img = str(tmp / "input.png")
            bands = [1, 2, 3] if ds.RasterCount >= 3 else [1]
            gdal.Translate(img, ds, format="PNG", outputType=gdal.GDT_Byte, bandList=bands, scaleParams=[[]])
        ds = None
        out = tmp / "cracks.json"
        horiz = self.parameterAsDouble(parameters, self.HORIZ, context)
        strt = self.parameterAsDouble(parameters, self.STRAIGHT, context)
        cc.run([cc.PROGRAM / "raster_digitize.py", img, out, "--gsd-mm", f"{gsd:.4f}", "--horiz-deg", f"{horiz:g}",
                "--straight-px", f"{strt:g}"], feedback)
        res = cc.read_json(out)

        fields = QgsFields()
        for n, t in (("id", "QString"), ("status", "QString"), ("length_m", "Double"), ("width_est_max_mm", "Double"),
                     ("width_est_mm", "Double"), ("width_max_mm", "Double"), ("width_avg_mm", "Double"), ("type", "QString"), ("conf", "Double"), ("p_crack", "Double"),
                     ("horiz_deg", "Double"), ("straight_rms_px", "Double")):
            fields.append(QgsField(n, getattr(QMetaType.Type, t)))
        out_crs = crs if georef else QgsProject.instance().crs()
        wkb = cc.enum(Qgis, "WkbType.MultiLineString")
        sink, dest = self.parameterAsSink(parameters, self.OUTPUT, context, fields, wkb, out_crs)
        hsink, hdest = self.parameterAsSink(parameters, self.HORIZ_OUT, context, fields, wkb, out_crs)
        ssink, sdest = self.parameterAsSink(parameters, self.STRAIGHT_OUT, context, fields, wkb, out_crs)
        da = QgsDistanceArea()
        if georef and crs.isGeographic():
            da.setSourceCrs(crs, context.transformContext())
            da.setEllipsoid(crs.ellipsoidAcronym() or "EPSG:7030")
        k = 1.0 if not georef else QgsUnitTypes.fromUnitToUnitFactor(crs.mapUnits(), cc.enum(Qgis, "DistanceUnit.Meters"))
        only = self.parameterAsBool(parameters, self.CONFIRMED, context)
        n = nh = ns = 0
        fast = cc.enum(QgsFeatureSink, "Flag.FastInsert", "FastInsert")
        for c in res["cracks"]:
            if only and c["status"] != "균열":
                continue
            if c.get("excluded") and not (c.get("horizontal") or c.get("straight")):
                continue
            parts = [[QgsPointXY(gt[0] + x * gt[1] + y * gt[2], gt[3] + x * gt[4] + y * gt[5]) for x, y in ln]
                     for ln in c["lines"]]
            geom = QgsGeometry.fromMultiPolylineXY(parts)
            if georef and crs.isGeographic():
                length = da.measureLength(geom)
            elif georef:
                length = geom.length() * k
            else:
                length = geom.length() * gsd / 1000
            f = QgsFeature(fields)
            f.setGeometry(geom)
            rest = [round(length, 3), c.get("width_est_max_mm"), c.get("width_est_mm"), c["width_max_mm"], c["width_avg_mm"], c["type"], c["conf"], c.get("p_crack"),
                    c.get("horiz_deg"), c.get("straight_rms")]
            if c.get("horizontal"):  # 수평선: 번호를 H 로 따로 매겨 검토용 레이어에
                nh += 1
                f.setAttributes([f"H{nh:03d}", c["status"]] + rest)
                if hsink is not None:
                    hsink.addFeature(f, fast)
            elif c.get("straight"):  # 곧은 선: S 번호
                ns += 1
                f.setAttributes([f"S{ns:03d}", c["status"]] + rest)
                if ssink is not None:
                    ssink.addFeature(f, fast)
            else:
                n += 1
                f.setAttributes([f"C{n:03d}", c["status"]] + rest)
                sink.addFeature(f, fast)
            if feedback.isCanceled():
                break
        feedback.pushInfo(f"균열 {n}개를 그렸습니다 (모델 {res['model']}, 검증기 {res.get('verifier') or '없음'}, "
                          f"{res['seconds']}초). 검토용으로 뺀 것: 수평선 {nh}개 (기준 {horiz:g}°), "
                          f"곧은 선 {ns}개 (기준 {strt:g} px). 0 이면 끔.")
        # 양옆 선 간격 5 cm 를 이 레이어의 지도 단위로: 좌표 없는 사진은 픽셀, 경위도는 도, 그 밖은 m 환산
        if not georef:
            gap = cc.GAP_M * 1000 / gsd
        elif crs.isGeographic():
            gap = cc.GAP_M / 111320
        else:
            gap = cc.GAP_M / k
        if context.willLoadLayerOnCompletion(dest):
            context.layerToLoadOnCompletionDetails(dest).setPostProcessor(cc.Styler(lambda l: cc.style_status(l, gap)))
        for d in (hdest, sdest):
            if d and context.willLoadLayerOnCompletion(d):
                context.layerToLoadOnCompletionDetails(d).setPostProcessor(
                    cc.Styler(lambda l: cc.style_hidden_excluded(l, gap)))
        return {self.OUTPUT: dest, self.HORIZ_OUT: hdest, self.STRAIGHT_OUT: sdest}
