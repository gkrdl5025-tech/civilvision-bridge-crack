"""QGIS 처리 도구: 드론 사진 폴더 -> 3D 균열 자동 디지타이징 (전체 분석 후 불러오기).

bridgecrack.py 전체 과정(사진 확인 -> GPS -> 3D 모델 -> AI 균열 탐지 -> 3D 투영 -> 사진·깊이 -> 뷰어 -> QGIS -> 보고서)을
돌린 뒤 결과를 지금 프로젝트에 올린다. 3D 모델 만들기에 수십 분~수 시간이 걸리고, 중간에 멈춰도 다시 실행하면
끝난 단계는 건너뛴다.
"""
import sys
from pathlib import Path

sys.path.insert(0, r"__TOOLS__")  # 설치할 때 프로그램 폴더의 qgis_tools 경로로 바뀜
import crack_ai_common as cc  # noqa: E402
from qgis.core import (QgsProcessingAlgorithm, QgsProcessingException, QgsProcessingParameterFile,  # noqa: E402
                       QgsProcessingParameterString)


class CrackRunPipeline(QgsProcessingAlgorithm):
    PHOTOS, BRIDGE = "PHOTOS", "BRIDGE"

    def name(self):
        return "crack_ai_run"

    def displayName(self):
        return "3. 드론 사진 폴더 -> 3D 균열 자동 디지타이징 (전체 분석)"

    def group(self):
        return "균열 AI (교량균열_자동분석)"

    def groupId(self):
        return "crack_ai"

    def shortHelpString(self):
        return ("부재 하나를 찍은 드론 사진 폴더를 고르면 전체 분석을 돌리고 결과 균열을 한국 TM 좌표로 올립니다.\n"
                "· 폴더 이름에서 부재코드를 만듭니다 (예: 'hucheon p2 southbound lane' -> HC-P2-SB).\n"
                "· 3D 모델(OpenDroneMap)에 수십 분~수 시간. QGIS 를 닫지 마세요. 멈췄다 다시 돌리면 끝난 단계는 건너뜁니다.\n"
                "· 같은 분석을 관리 화면(균열분석_관리화면.bat)에서도 할 수 있습니다.")

    def createInstance(self):
        return CrackRunPipeline()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFile(
            self.PHOTOS, "드론 사진 폴더", cc.enum(QgsProcessingParameterFile, "Behavior.Folder", "Folder")))
        self.addParameter(QgsProcessingParameterString(self.BRIDGE, "교량 약어 (부재코드 앞부분)", "HC"))

    def processAlgorithm(self, parameters, context, feedback):
        photos = Path(self.parameterAsFile(parameters, self.PHOTOS, context))
        if not photos.is_dir():
            raise QgsProcessingException("사진 폴더를 고르세요")
        runs = cc.PROGRAM / "runs"
        before = {p: p.stat().st_mtime for p in runs.iterdir() if p.is_dir()} if runs.exists() else {}
        cc.run([cc.PROGRAM / "bridgecrack.py", photos, "--bridge",
                self.parameterAsString(parameters, self.BRIDGE, context) or "HC"], feedback)
        # 이번에 만들거나 고친 부재 폴더 (분석 결과 GPKG 가 있는 것)
        done = [p for p in runs.iterdir() if p.is_dir() and list((p / "결과").glob("*_균열.gpkg"))
                and p.stat().st_mtime >= before.get(p, 0)]
        if not done:
            raise QgsProcessingException("분석은 끝났지만 결과 GPKG 를 찾지 못했습니다. 위 로그를 확인하세요.")
        target = max(done, key=lambda p: max(f.stat().st_mtime for f in (p / "결과").glob("*")))
        ids, code = cc.load_results(target, context, feedback, True)
        return {"FOLDER": str(target), "LAYERS": ids, "EPSG": code}
