r"""
한 부재에서 모양으로 맞춘 임의 좌표 성과품 변환(local_align.json)을 다른 부재의 모델 좌표로 옮긴다 (2026-12-01).
각 부재의 우리 모델 좌표는 서로 다르지만(부재마다 따로 세운 SfM 덩어리), 모두 측량 좌표(EPSG:5187)로 바꾸는 식이 있으므로
  임의 좌표 --(그 부재에서 맞춘 T)--> 그 부재 모델 --(model_to_tm)--> EPSG:5187 --(다른 부재 model_to_tm 의 역)--> 다른 부재 모델
로 이어 붙이면 새로 맞추지 않아도 된다 (예: 8월 성과품을 P2 교량부에서 맞춘 것을 P2 하행·상행에 씀 - 두 교각이 같은 모델 안에 있음).

  python tools\ref3d_chain_align.py runs_full\HC-P2-BR\결과\ref3d\local_align.json runs_full\HC-P2-BR runs_full\HC-P2-SB
  -> runs_full\HC-P2-SB\결과\ref3d\local_align.json
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tools"))


def sim(work):
    import ref3d_from_sm as R3
    s, R, t, res, _ = R3.fit_model_to_tm(Path(work).resolve())
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = s * R, t
    return T, float(res.max())


def main():
    src_json, src_work, dst_work = map(Path, sys.argv[1:4])
    la = json.load(open(src_json, encoding="utf-8"))
    if not la.get("ok"):
        raise SystemExit("원래 맞춤이 '믿을 만함'이 아님")
    Ta = np.array(la["T"], float)
    Sa, ra = sim(src_work)
    Sb, rb = sim(dst_work)
    T = np.linalg.inv(Sb) @ Sa @ Ta
    out = Path(dst_work) / "결과" / "ref3d" / "local_align.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    res = {**la, "made": time.strftime("%Y-%m-%d %H:%M"), "made_by": "tools/ref3d_chain_align.py", "T": T.tolist(),
           "scale": float(np.cbrt(np.linalg.det(T[:3, :3]))),
           "chained_from": {"align": str(src_json), "work": Path(src_work).name, "to": Path(dst_work).name,
                            "model_to_tm_residual_mm": [round(ra * 1000, 2), round(rb * 1000, 2)]},
           "chosen": f"{la.get('chosen')} - {Path(src_work).name} 맞춤을 측량 좌표로 이어 {Path(dst_work).name} 로"}
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{out} (축척 {res['scale']:.4f}, 측량 좌표 변환 잔차 {ra * 1000:.1f}·{rb * 1000:.1f} mm)")


if __name__ == "__main__":
    main()
