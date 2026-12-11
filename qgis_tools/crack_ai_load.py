"""QGIS 처리 도구: 균열 분석 결과 불러오기 (한국 TM 좌표).

드론 사진 -> 3D 모델 -> AI 균열 탐지로 자동 디지타이징한 결과(runs\\<부재>)를 지금 프로젝트에 올린다.
좌표는 경도에 맞는 한국 TM 원점(후천교는 동부원점 EPSG:5187). 주요 균열은 굵은 빨강, 균열을 누르면 사진.
"""
import sys

sys.path.insert(0, r"__TOOLS__")  # 설치할 때 프로그램 폴더의 qgis_tools 경로로 바뀜
import crack_ai_common as cc  # noqa: E402
from qgis.core import (QgsProcessingAlgorithm, QgsProcessingParameterBoolean,  # noqa: E402
                       QgsProcessingParameterFile)


class CrackLoadResults(QgsProcessingAlgorithm):
    FOLDER, SET_CRS = "FOLDER", "SET_CRS"

    def name(self):
        return "crack_ai_load"

    def displayName(self):
        return "2. 균열 분석 결과 불러오기 (한국 TM 좌표)"

    def group(self):
        return "균열 AI (교량균열_자동분석)"

    def groupId(self):
        return "crack_ai"

    def shortHelpString(self):
        return ("분석이 끝난 부재 폴더(프로그램 폴더의 runs\\<부재코드>)를 고르면 균열 레이어를 올립니다.\n"
                "· 좌표계: 경도에 맞는 한국 TM (후천교 = 동부원점 EPSG:5187). GPKG 에 cracks_tm 레이어로 저장됩니다.\n"
                "· 주요 균열(critical.py 기준·전문가 검수 반영)은 굵은 빨강, 나머지는 판정별 노랑·주황.\n"
                "· 지도 팁(말풍선)에 균열 사진이 보입니다.\n"
                "· 위치는 드론 GPS 기준이라 수 m 오차가 있을 수 있습니다 (지상기준점(GCP)으로 개선).")

    def createInstance(self):
        return CrackLoadResults()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFile(
            self.FOLDER, "분석 결과 폴더 (runs\\<부재코드>)",
            cc.enum(QgsProcessingParameterFile, "Behavior.Folder", "Folder"), defaultValue=str(cc.PROGRAM / "runs")))
        self.addParameter(QgsProcessingParameterBoolean(self.SET_CRS, "프로젝트 좌표계를 한국 TM 으로 바꾸기", True))

    def processAlgorithm(self, parameters, context, feedback):
        folder = self.parameterAsFile(parameters, self.FOLDER, context)
        ids, code = cc.load_results(folder, context, feedback,
                                    self.parameterAsBool(parameters, self.SET_CRS, context))
        return {"LAYERS": ids, "EPSG": code}
