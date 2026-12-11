"""QGIS 에 '균열 AI' 처리 도구 3개를 설치한다 (QGIS 처리 도구상자 > 스크립트 > 균열 AI (교량균열_자동분석)).

  python install_qgis_tools.py            # 설치 (프로그램 폴더를 옮긴 뒤에도 다시 실행)
  python install_qgis_tools.py --remove   # 지우기

QGIS 사용자 프로필의 processing\\scripts 폴더(%APPDATA%\\QGIS\\QGIS4\\profiles\\default\\processing\\scripts)에
도구 파일을 복사하고, 그 안의 프로그램 경로를 이 폴더로 바꿔 넣는다. 공통 코드(qgis_tools\\crack_ai_common.py)와
AI 추론은 프로그램 폴더에 그대로 두고 쓴다. QGIS 가 켜져 있으면 다시 켜거나 처리 도구상자에서 새로고침.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE / "qgis_tools"
NAMES = ["crack_ai_raster.py", "crack_ai_load.py", "crack_ai_run.py"]


def scripts_dir():
    base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "QGIS"
    for ver in ("QGIS4", "QGIS3"):
        prof = base / ver / "profiles" / "default"
        if prof.exists():
            return prof / "processing" / "scripts"
    raise SystemExit("QGIS 사용자 프로필을 찾지 못했습니다. QGIS 를 한 번 켰다 끈 뒤 다시 실행하세요.")


def main():
    dst = scripts_dir()
    if "--remove" in sys.argv:
        for n in NAMES:
            (dst / n).unlink(missing_ok=True)
        print(f"지웠습니다: {dst}")
        return
    dst.mkdir(parents=True, exist_ok=True)
    for n in NAMES:
        text = (TOOLS / n).read_text(encoding="utf-8").replace("__TOOLS__", str(TOOLS))
        (dst / n).write_text(text, encoding="utf-8")
    print(f"설치했습니다: {dst}")
    print("QGIS > 처리 도구상자(Ctrl+Alt+T) > 스크립트 > 균열 AI (교량균열_자동분석)")


if __name__ == "__main__":
    main()
