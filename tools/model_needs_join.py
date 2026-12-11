r"""
세운 모델(piece_align.json)에 덩어리가 여럿이라 '잇기'(sfm_only.py --join-pass)가 필요한지 (2026-11-17)

  python tools\model_needs_join.py <세운 모델 폴더>
  -> 첫 줄에 "yes" 또는 "no", 둘째 줄에 덩어리별 사진 수. 종료 코드는 늘 0 (모델을 읽지 못하면 "no" - 기다리게 만들지 않음)

기준은 sfm_only.needs_join 과 같다: 가장 큰 덩어리 밖의 사진이 30장 이상이고 전체의 5 % 이상.
tools\run_3d_pick.ps1 이 '이 부재는 잇기 결과를 기다려야 하나'를 정할 때 쓴다.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))


def main():
    try:
        import sfm_only
        d = json.load(open(Path(sys.argv[1]) / "piece_align.json", encoding="utf-8"))
        sizes = [int(p.get("photos", 0)) for p in d.get("pieces", [])]
        print("yes" if sfm_only.needs_join(sizes) else "no")
        print("덩어리별 사진 수:", sorted(sizes, reverse=True))
    except Exception as e:  # noqa: BLE001
        print("no")
        print(f"모델을 읽지 못함: {e}")


if __name__ == "__main__":
    main()
