r"""
덩어리별로 세운 모델 후보 가운데 가장 굳은 것을 고름 (2026-11-17)

  python tools\pick_piece_model.py <모델 폴더 1> <모델 폴더 2> ...      -> 마지막 줄에 고른 폴더 (앞줄들은 후보별 값)

- 점수 = 2 x 막히는 관측 광선 비율 + (구간 축척 차가 15 % 를 넘는 만큼) + 0.5 x 측량 태그에 못 맞춘 덩어리의 사진 비율
         + (같은 태그가 시간대마다 5 cm 넘게 어긋나면 0.1). 작을수록 좋음 (사진 수로 가중 평균)
  (11/17 05:23 고침: 구간 축척 차는 고도계가 ±5 % 쯤 흔들려 13 % 까지는 굳은 모델에서도 나오므로 15 % 넘을 때만 벌점.
   사진 전부가 한 덩어리로 태그에 맞은 e5 가 두 덩어리인 e3 보다 낮게 나오던 것을 바로잡음)
  · 구간 축척 차: 덩어리별 구간별 비의 최대/최소 - 1 (tools\piece_scale_drift.py) - 덩어리가 굳은 정도
  · 막히는 관측 광선: 카메라가 실제로 본 점으로 가는 광선이 메쉬에 먼저 막히는 비율 (piece_align 이 깎은 뒤 기록) - 면이 겹으로 놓인 정도.
    e2(공칭 카메라)는 구간 차 12 %·막힘 7 %, e3(카메라 보정)는 13 %·1.4 % 라 구간 차만 보면 e2 를 고르게 되어 이 항을 넣음 (11/17)
- 정합된 사진 수가 가장 많은 후보의 95 % 에 못 미치는 후보는 뺀다 (사진을 많이 버린 모델이 굳어 보이는 것을 막음)
- 점수가 0.01 안에서 같으면 정합 사진이 많은 쪽, 그것도 같으면 덩어리가 적은 쪽 (11/17 15:30)
- 사진 폴더는 각 모델의 piece_align.json 에 적힌 images 를 쓴다. piece_align.json 이나 사진 폴더가 없는 후보는 건너뛴다
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import piece_scale_drift as D  # noqa: E402


def score(model):
    model = Path(model)
    pa = model / "piece_align.json"
    if not pa.exists() or not (model / "odm_meshing" / "odm_mesh.ply").exists():
        return None
    images = Path(json.load(open(pa, encoding="utf-8")).get("images", ""))
    if not images.is_dir():
        return None
    pieces = D.drift(model, images)
    used = [p for p in pieces if p["ratio_min"]]
    if not used:
        return None
    n = sum(p["photos"] for p in used)
    # 면이 겹으로 놓였는지: piece_align 이 적어 둔 '관측 광선이 점보다 앞에서 막히는 비율'(깎은 뒤). 기록이 없으면(11/17 02시 전 모델) 15 % 로 봄
    info = json.load(open(pa, encoding="utf-8")).get("pieces", [])
    blk = [(p.get("photos", 0), ((p.get("mesh") or {}).get("carved") or {}).get("blocked", 0.15)) for p in info]
    blocked = sum(a * b for a, b in blk) / max(sum(a for a, _ in blk), 1) if blk else 0.15
    span = sum(p["photos"] * (p["ratio_max"] / p["ratio_min"] - 1) for p in used) / n
    # 구간 축척 차는 고도계가 설명할 수 있는 만큼(15 %)을 넘는 덩어리만 벌점 (고도계 자체가 구간마다 ±5 % 쯤 흔들림 - README)
    over = sum(p["photos"] * max(p["ratio_max"] / p["ratio_min"] - 1 - 0.15, 0.0) for p in used) / n
    # 측량 태그에 맞추지 못한 덩어리(위치가 사진 GPS·임의)의 사진 비율, 태그가 시간대마다 5 cm 넘게 어긋나는지
    tot = max(sum(p.get("photos", 0) for p in info), 1)
    untagged = sum(p.get("photos", 0) for p in info if not p.get("tags")) / tot
    late = max((p.get("tag_time_off_cm") or 0.0) for p in info) if info else 0.0
    return {"model": str(model), "photos": sum(p["photos"] for p in pieces), "span": span, "blocked": blocked, "untagged": untagged, "late": late,
            "score": 2 * blocked + over + 0.5 * untagged + (0.1 if late > 5 else 0.0),
            "pieces": [(p["photos"], p["ratio_min"], p["ratio_max"]) for p in pieces]}


def pick(models):
    cands = [s for s in (score(m) for m in models) if s]
    if not cands:
        return None, []
    most = max(c["photos"] for c in cands)
    ok = [c for c in cands if c["photos"] >= 0.95 * most]
    # (11/17 15:30) 점수가 0.01 안에서 같으면 사진을 더 많이 정합한 쪽, 그것도 같으면 덩어리가 적은 쪽을 고른다. 통합 경로 시험(사진 90장,
    # 서로 겹치지 않는 두 묶음)에서 잇기가 아무것도 잇지 못하고 사진만 한 장 잃은 모델이 점수 0.512 ↔ 0.514 로 뽑혔다
    low = min(c["score"] for c in ok)
    tied = [c for c in ok if c["score"] <= low + 0.01]
    return max(tied, key=lambda c: (c["photos"], -len(c["pieces"]), -c["score"])), cands


if __name__ == "__main__":
    best, cands = pick(sys.argv[1:])
    for c in cands:
        print(f"{c['model']}: 정합 사진 {c['photos']}장, 구간 축척 차(가중 평균) {c['span'] * 100:.1f} %, 막히는 관측 광선 {c['blocked'] * 100:.1f} %, "
              f"태그에 못 맞춘 사진 {c['untagged'] * 100:.0f} %, 태그 시간대 어긋남 {c['late']:.1f} cm, 점수 {c['score']:.3f} (작을수록 좋음), 덩어리별 "
              + ", ".join(f"{n}장 {lo:.3f}~{hi:.3f}" if lo else f"{n}장 (잴 수 없음)" for n, lo, hi in c["pieces"]))
    if best is None:
        raise SystemExit("쓸 수 있는 세운 모델이 없습니다")
    print(best["model"])
