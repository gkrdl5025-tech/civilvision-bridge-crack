r"""
사진·자료 폴더 위치 (2026-11-17)

- 드론 사진과 팀원 판정 파일이 든 '데이터' 폴더는 2026-11-17 부터 프로그램 폴더 안(교량균열_자동분석\데이터)에 둔다 (사용자 결정 "그대로 두기").
  그 전에는 한 단계 위(공모전\데이터)였고, 예전 결과에는 옛 위치가 적혀 있다: runs\<부재>\결과\report.json 의 folder,
  탐지 결과 요약의 사진폴더, 검수 묶음의 photo_folder.
- photo_dir(적힌 경로): 그 폴더가 있으면 그대로. 없으면 데이터 폴더가 옮겨진 것으로 보고 지금 위치에서 같은 하위 폴더를 찾아 돌려준다
  (다른 PC 에서 만든 결과처럼 앞부분이 달라도, 경로 안의 '데이터' 아래 부분이 같으면 찾음). 어디에도 없으면 적힌 경로를 그대로 돌려준다
  - 없는 폴더를 어떻게 다룰지는 부르는 쪽이 정함.
- data_dir(): 지금 있는 데이터 폴더.
"""
from pathlib import Path, PureWindowsPath

HERE = Path(__file__).resolve().parent
DATA_NAME = "데이터"
DATA = HERE / DATA_NAME            # 지금 위치 (2026-11-17 ~)
OLD_DATA = HERE.parent / DATA_NAME  # 예전 위치


def data_dir():
    """지금 있는 데이터 폴더 (프로그램 폴더 안 -> 한 단계 위 순서). 둘 다 없으면 프로그램 폴더 안 위치."""
    return next((d for d in (DATA, OLD_DATA) if d.is_dir()), DATA)


def photo_dir(recorded):
    """기록된 사진 폴더 경로 -> 지금 있는 폴더 (Path). 빈 값은 그대로 돌려준다."""
    if not recorded:
        return recorded
    p = Path(recorded)
    if p.is_dir():
        return p
    parts = PureWindowsPath(str(recorded)).parts
    for i in range(len(parts), 0, -1):  # 경로 안의 '데이터' 폴더 아래 부분을 지금 데이터 폴더들에서 찾음 (데이터 폴더 자체도)
        if parts[i - 1] == DATA_NAME:
            for base in (DATA, OLD_DATA):
                q = base.joinpath(*parts[i:])
                if q.is_dir():
                    return q
    return p
