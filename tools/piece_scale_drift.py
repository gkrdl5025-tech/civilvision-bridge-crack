r"""
덩어리 안에서 축척이 구간마다 같은지 점검 (2026-11-17)

  python tools\piece_scale_drift.py <3D 모델 폴더> <사진 폴더> [창 크기=100]

- 3D 모델 폴더 = ODM 프로젝트나 piece_align.py 가 만든 폴더 (opensfm\reconstruction.json 이 있는 곳)
- 촬영 순서로 사진 100장씩(절반씩 겹쳐) 창을 옮겨 가며, 모델 속 카메라 높이 차 / 드론 상대 고도 차(XMP RelativeAltitude)의 중앙값을 낸다
  (piece_align.scale_windows). 모델이 굳은(rigid) 것이면 이 값이 모든 창에서 같아야 한다. 덩어리 전체 값에 대한 비로 보여 준다.
- 왜: SfM 덩어리는 사진 가로축 잔차가 작아도(0.2°) 안에서 축척이 구간마다 다를 수 있다. 후천교 P2 하행 실험 e1 의 큰 덩어리(1,087장)는
  08:16~08:25 구간이 +7~9 %, 08:45~08:52 구간이 −16~17 % 였다 (작은 덩어리 446장은 모든 창이 ±1 % 안). 그 구간 사진에서 잰 길이·폭은
  그만큼 틀린다. 고도계가 기준이 될 만한지는 예전 모델로 확인: 같은 사진 195장에서 모델 높이와 9 cm(90 % 22 cm)로 맞음.
- 연직은 사진 가로축으로 정한다 (짐벌이 좌우 기울기 0 을 유지 - project_to_3d.orientation_fix 와 같은 방법). 세우지 않은 모델도 볼 수 있다.
- piece_align.py 는 모델을 만들 때 같은 값을 piece_align.json 의 scale_by_window 에 적고, odm_check.py 가 15 % 넘는 차이를 '확인필요'로 올린다.
- 주의: 고도계 자체가 구간마다 ±5 % 쯤 흔들린다 (후천교 P2 하행 e3 는 태그가 시간대마다 2 cm 안에서 같은 굳은 모델인데도 0.95~1.07 로 나옴).
  그래서 5~15 % 의 차이는 모델 탓이라 단정할 수 없고, 15 % 넘는 큰 틀어짐(e1 의 31 %)을 잡는 용도다.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import odm_scale_check as SC  # noqa: E402
import piece_align as PA  # noqa: E402


def drift(model, images, win=100):
    """[{piece, photos, slope, ratio_min, ratio_max, windows}] - 덩어리마다 piece_align.scale_windows 결과 (큰 덩어리부터, 30장 미만은 뺌)."""
    model, images = Path(model), Path(images)
    rec = json.load(open(model / "opensfm" / "reconstruction.json"))[0]
    flights = PA.flight_ids(sorted(p.name for p in images.iterdir() if p.suffix.lower() in (".jpg", ".jpeg")))
    if any("piece" in s for s in rec["shots"].values()):
        groups = {}
        for n, s in rec["shots"].items():
            groups.setdefault(s.get("piece", 0), []).append(n)
    else:  # ODM 이 합친 모델: 보고서의 부분 모델 구성으로 가름
        parts = SC.pieces_from_report(model / "opensfm") or [list(rec["shots"])]
        groups = {k: [n for n in p if n in rec["shots"]] for k, p in enumerate(parts)}
    out = []
    for pc, names in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        if len(names) < 30:
            continue
        names = sorted(names)
        R = [cv2.Rodrigues(np.array(rec["shots"][n]["rotation"], float))[0] for n in names]
        C = np.array([-r.T @ np.array(rec["shots"][n]["translation"], float) for r, n in zip(R, names)])
        meta = [PA.read_meta(images / n) for n in names]
        up = np.linalg.svd(np.array([r[0] for r in R]), full_matrices=False)[2][2]
        rev = sum(m["rev"] for m in meta) > len(meta) / 2
        if ((np.array([r[1] for r in R]) @ up).mean() > 0) != rev:
            up = -up
        sw = PA.scale_windows(names, C @ up, np.array([m["rel"] for m in meta]), np.array([flights.get(n, 0) for n in names]), win)
        out.append({"piece": pc, "photos": len(names), **sw})
    return out


if __name__ == "__main__":
    win = int(sys.argv[3]) if len(sys.argv) > 3 else 100
    for p in drift(sys.argv[1], sys.argv[2], win):
        if p["ratio_min"] is None:
            print(f"\n=== 덩어리 {p['piece']}: 사진 {p['photos']}장 - 상대 고도 기록이 모자라 잴 수 없음")
            continue
        span = p["ratio_max"] / p["ratio_min"] - 1
        print(f"\n=== 덩어리 {p['piece']}: 사진 {p['photos']}장, 모델 높이 / 상대 고도 = {p['slope']:.4f} (덩어리 전체), "
              f"구간별 비 {p['ratio_min']:.3f}~{p['ratio_max']:.3f}  -> "
              + ("고르다 (구간 차 5 % 안)" if span <= 0.05 else
                 f"구간 차 {span * 100:.0f} % (고도계가 ±5 % 쯤 흔들려 모델 탓이라 단정 못 함)" if span <= 0.15 else
                 f"구간마다 축척이 크게 다름 (최대 {span * 100:.0f} % 차) - 모델이 틀어졌을 수 있음"))
        print(f"   촬영 순서 창 {win}장씩 (절반씩 겹침): 시각, 비행, 덩어리 전체에 대한 비(1 = 같음), 짝 수, 창 안 높이 흩어짐(모델 단위)")
        for w in p["windows"]:
            ratio = "   -  " if w["ratio"] is None else f"{w['ratio']:6.3f}"
            print(f"      {w['t0']}~{w['t1']}  비행 {w['flights']}  비 {ratio}  (짝 {w['pairs']:4d})  흩어짐 {w['spread']:.2f}")
