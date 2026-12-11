r"""
놓친 균열 그리기 묶음 만들기: 사람이 타일 위의 균열을 '전부' 직접 그어 표시한다 (모델이 후보로 올리지 않은 가는 균열까지).

  python retrain/draw_set.py runs\HC-P2-SB runs\HC-S1-SB [--n 120] [--seed 0]
  -> retrain\data\r?_draw_<부재들>\  (img\<타일>.jpg 원본 해상도 640 px, tiles.json, set.json {"draw": true})
  팀원에게: python 팀검수/묶음_만들기.py <묶음>  -> 팀검수\보내기\그리기_<묶음>.zip (균열그리기.html)
  받은 파일: 팀검수\판정_합치기.bat 에 끌어다 놓기 -> mask\<타일>.png (그린 선) + labels.json (있음 yes / 없음 no)

- 지금 검수는 모델이 후보로 낸 것만 '균열/아님'으로 묻기 때문에, 모델이 아예 못 본 균열은 학습에도 평가에도 안 들어간다.
  그린 타일은 균열이 빠짐없이 표시돼 있어서 (1) 탐지 모델이 놓친 균열로 직접 배우고 (2) 그린 균열 길이 중 몇 %를 찾는지로
  재현율을 정직하게 잰다 (retrain/loop.py train 이 시험용 그린 타일로 '그린 균열 길이 재현율'을 따로 기록).
- 타일 절반은 지금 검출된 균열 근처(위치를 조금 비켜서, 놓친 갈래·이어지는 부분을 보려고), 절반은 콘크리트 면에서 무작위.
  하늘·수풀·철제처럼 콘크리트가 아닌 곳이 많은 타일은 뺀다. 20 %는 시험용 (학습에 안 씀).
  11/19 부터 시험용은 같은 균열 무리 단위 (retrain/same_crack.py): 이미 있는 묶음의 타일과 같은 사진에서 반 이상 겹치면
  그 split 을 따르고, 새 무리는 타일의 약 20 %를 무리째 시험용으로.

12/2 현장 재현율용 (--random --by-photos --ctx --all-test, 사용자 '400장은 그을 수 있는데 한 균열에서 사진 전체를 보여줘야 해' → '조각 안에만'):
- --random: 검출 근처를 고르지 않고 전부 무작위 (사진도 자리도) - 검출 근처를 고르면 AI 가 찾은 곳 위주라 재현율이 부풀어서.
  콘크리트 비율 90 % 이상인 자리만은 그대로 (균열은 콘크리트에만 있음 - 그 한계는 set.json 에 적음).
- --by-photos: 부재별 타일 수를 사진 수에 비례해 나눔 (현장 전체를 대표하게).
- --ctx: 타일마다 주변(타일 3x3 = 1920 px, 원본 해상도)과 사진 전체(긴 변 2000 px) 그림을 남김. 둘 다 타일 자리를 노란 네모로 표시.
  긋기 화면에서 C·W 로 보며, 조각 밖으로 이어지는 균열을 확인 (긋기는 조각 안에만).
- --all-test: 모두 시험용 (학습에 안 씀) - 재현율 자로 계속 쓰려고. 이미 판정한 묶음과 같은 균열이 섞였을 수는 있음 (same_crack 결과는 set.json 에 남김).
"""
import argparse
import json
import random
import sys
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

R = Path(__file__).resolve().parent
sys.path.insert(0, str(R.parent))
from crack_pipeline import imread, imwrite  # noqa: E402

DATA = R / "data"
TILE = 640


def concrete_share(tile):
    """콘크리트처럼 보이는 픽셀 비율: 채도 낮고 너무 어둡거나 밝지 않음 (수풀·하늘·그림자·철제 빼려고)."""
    hsv = cv2.cvtColor(cv2.resize(tile, (160, 160)), cv2.COLOR_BGR2HSV)
    ok = (hsv[..., 1] < 50) & (hsv[..., 2] > 50) & (hsv[..., 2] < 215)
    return float(ok.mean())


def skeletons(js, want):
    """탐지 결과에서 want(파일 안 사진 순번 모음) 사진의 균열 중심선만: {순번: [균열마다 (N, 2) 정수 배열]}.
    한 장씩 읽고 나머지 사진은 버린다 (cracks_io)."""
    import cracks_io
    out = {}
    for i, ph in enumerate(cracks_io.iter_photos(js)):
        if i in want:
            out[i] = [c["skeleton_px"] for c in ph["cracks"]]
            if len(out) == len(want):
                break
    return out


def pick_tiles(work, n, rnd, random_only=False, ctx=False, sink=None):
    """부재 하나에서 n 개: 절반은 검출 근처, 절반은 무작위 (콘크리트 비율 90 % 이상).
    탐지 결과는 사진 한 장씩 읽는다 (cracks_io, 11/19): runs_full 결과는 0.25~1.37 GB 라 통째로 읽으면(json.load) 중심선이
    수십 GB 가 되어 16 GB PC 가 멈춘다. 먼저 중심선 없이 사진 목록만 읽어 섞고, 검출 근처 타일을 뽑을 사진의 중심선만 따로 읽는다.
    무작위로 고르는 차례는 예전과 같아서 같은 seed 면 같은 타일 (runs\\HC-S1-SB 로 확인)."""
    import cracks_io
    import paths
    elem = work.name
    rep = json.load(open(work / "결과" / "report.json", encoding="utf-8"))
    folder = paths.photo_dir(rep["folder"])  # 데이터 폴더가 옮겨졌으면 지금 위치 (2026-11-17)
    js = work / "2d" / f"{elem}_cracks.json"
    photos = [{"i": i, "photo": ph["photo"], "rotated_180": ph.get("rotated_180"), "gsd_mm": ph.get("gsd_mm", 0.626),
               "cracks": len(ph["cracks"])}  # 균열은 개수만 (중심선은 아래에서 고른 사진만 읽음)
              for i, ph in enumerate(cracks_io.iter_photos(js, keep_skeleton=False)) if (folder / ph["photo"]).exists()]
    rnd.shuffle(photos)
    out, want_near, skel = [], (0 if random_only else n // 2), {}
    for k, ph in enumerate(photos):
        if len(out) >= n:
            break
        img = imread(folder / ph["photo"])
        if ph["rotated_180"]:  # 측정·학습과 같은 방향
            img = cv2.rotate(img, cv2.ROTATE_180)
        H, W = img.shape[:2]
        n_near = sum(t["near"] for t in out)
        near = n_near < want_near and ph["cracks"]
        if near and ph["i"] not in skel:  # 이 사진부터 뒤이어 볼 균열 사진 몇 장의 중심선을 한 번에 읽어 둠 (모자라면 또 읽음)
            ahead = [q["i"] for q in photos[k:] if q["cracks"]][:max(10, 3 * (want_near - n_near))]
            skel = skeletons(js, set(ahead))
        for _ in range(12):  # 콘크리트 비율이 맞는 자리를 몇 번 찾아봄
            if near:
                sk = np.asarray(rnd.choice(skel[ph["i"]]))
                cx, cy = sk[rnd.randrange(len(sk))] + np.array([rnd.randint(-220, 220), rnd.randint(-220, 220)])
            else:
                cx, cy = rnd.randint(TILE // 2, W - TILE // 2), rnd.randint(TILE // 2, H - TILE // 2)
            x0, y0 = int(np.clip(cx - TILE // 2, 0, W - TILE)), int(np.clip(cy - TILE // 2, 0, H - TILE))
            tile = img[y0:y0 + TILE, x0:x0 + TILE]
            if concrete_share(tile) >= 0.9:
                # 타일은 복사해 담는다 (11/19): 잘라낸 조각(view)을 그대로 담으면 사진 전체(8192x5460, 약 134 MB)가 같이 남아
                # 120장이면 16 GB 를 붙잡았다 (runs\HC-S1-SB 로 예전 코드가 최대 18 GB 확보). 픽셀 값은 같음
                it = {"elem": elem, "photo": ph["photo"], "origin": [x0, y0], "gsd_mm": ph.get("gsd_mm", 0.626),
                      "near": bool(near), "img": tile.copy(), "folder": str(folder)}
                if ctx:  # 주변 3x3 (원본 해상도, 사진 안으로 밀어 넣은 정사각형) + 사진 전체 (작게), 타일 자리 노란 네모
                    S = 3 * TILE
                    nx0, ny0 = int(np.clip(x0 - TILE, 0, max(W - S, 0))), int(np.clip(y0 - TILE, 0, max(H - S, 0)))
                    near_img = img[ny0:ny0 + S, nx0:nx0 + S].copy()
                    ox, oy = x0 - nx0, y0 - ny0
                    cv2.rectangle(near_img, (ox - 2, oy - 2), (ox + TILE + 1, oy + TILE + 1), (0, 220, 255), 3)
                    sc = 2000 / max(W, H)
                    whole = cv2.resize(img, (round(W * sc), round(H * sc)), interpolation=cv2.INTER_AREA)
                    cv2.rectangle(whole, (round(x0 * sc), round(y0 * sc)), (round((x0 + TILE) * sc), round((y0 + TILE) * sc)), (0, 220, 255), 3)
                    it.update({"near_img": near_img, "near_off": [ox, oy], "whole_img": whole, "whole_scale": sc})
                # sink: 그림을 바로 파일로 쓰고 작은 정보만 돌려줌 (12/2 - 주변·전체 그림까지 400장을 메모리에 들고 있다가 8 GB 를 넘겨
                # Windows 가 '시스템 리소스 부족'으로 사진 읽기를 거부했다)
                out.append(sink(it) if sink else it)
                break
    return out


def main():
    ap = argparse.ArgumentParser(description="놓친 균열 그리기 묶음 만들기")
    ap.add_argument("works", nargs="+", help=r"runs\<부재코드> ...")
    ap.add_argument("--n", type=int, default=120, help="타일 수 (부재마다 나눔)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--random", action="store_true", help="검출 근처 없이 전부 무작위 (현장 재현율용, 12/2)")
    ap.add_argument("--by-photos", action="store_true", help="부재별 타일 수를 사진 수에 비례해")
    ap.add_argument("--ctx", action="store_true", help="주변 3x3·사진 전체 그림도 남김 (긋기 화면 C·W)")
    ap.add_argument("--all-test", action="store_true", help="모두 시험용 (학습에 안 씀)")
    a = ap.parse_args()
    works = [Path(w) for w in a.works]
    sys.path.insert(0, str(R))
    from loop import next_round  # 보관한 묶음 번호까지 보고 겹치지 않는 번호
    name = f"r{next_round(DATA)}_draw_" + "_".join(w.name for w in works)
    out = DATA / name
    if out.exists():
        raise SystemExit(f"이미 있는 묶음입니다: {out}")
    rnd = random.Random(a.seed)
    if a.by_photos:  # 사진 수 비례 (가장 큰 나머지 순으로 맞춤)
        cnt = [json.load(open(w / "결과" / "report.json", encoding="utf-8")).get("n_photos") or 1 for w in works]
        raw = [a.n * c / sum(cnt) for c in cnt]
        share = [int(x) for x in raw]
        for k in sorted(range(len(works)), key=lambda k: raw[k] - share[k], reverse=True)[:a.n - sum(share)]:
            share[k] += 1
    else:
        share = [a.n // len(works) + (k < a.n % len(works)) for k in range(len(works))]
    (out / "img").mkdir(parents=True)
    (out / "mask").mkdir()
    (out / "other").mkdir()
    if a.ctx:
        (out / "near").mkdir()
        (out / "whole").mkdir()
    meta = []

    def sink(it):  # 고른 즉시 그림을 쓰고 작은 정보만 남김 (메모리)
        tid = f"t{len(meta):04d}"
        imwrite(out / "img" / f"{tid}.jpg", it.pop("img"), quality=95)
        m = {"id": tid, "kind": "draw", **{k: it[k] for k in ("elem", "photo", "origin", "gsd_mm", "near")}, "split": "train",
             "folder": it["folder"]}
        if "near_img" in it:
            imwrite(out / "near" / f"{tid}.jpg", it.pop("near_img"), quality=88)
            wimg = it.pop("whole_img")
            imwrite(out / "whole" / f"{tid}.jpg", wimg, quality=85)
            m.update({"near_off": it["near_off"], "near_size": [3 * TILE, 3 * TILE], "whole_scale": round(it["whole_scale"], 6),
                      "whole_size": [int(wimg.shape[1]), int(wimg.shape[0])]})
        meta.append(m)  # split 은 아래에서 무리 단위로 정함
        return m
    items = []
    try:
        for k, w in enumerate(works):
            items += pick_tiles(w, share[k], rnd, random_only=a.random, ctx=a.ctx, sink=sink)
    except BaseException:
        import shutil
        shutil.rmtree(out, ignore_errors=True)  # 반쯤 만든 묶음은 지움 (같은 이름으로 다시 만들 수 있게)
        raise
    folder0 = meta[0]["folder"] if meta else ""
    for m in meta:
        m.pop("folder", None)
    import same_crack  # 같은 균열은 학습·시험 한쪽에만 (11/19)
    split_rule = same_crack.assign_split(meta, None, DATA, seed=a.seed, skip=(name,))
    if a.all_test:  # 재현율 자 - 모두 시험용 (같은 균열 무리 결과는 기록만)
        split_rule = {**split_rule, "all_test": True, "same_crack_would_train": sum(m["split"] == "train" for m in meta)}
        for m in meta:
            m["split"] = "test"
    rnd.shuffle(meta)
    json.dump(meta, open(out / "tiles.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    json.dump({"name": name, "made": f"{datetime.now():%Y-%m-%d %H:%M}", "kind": "놓친 균열 그리기", "draw": True,
               "photo_folder": folder0, "elems": [w.name for w in works],
               "near": sum(m["near"] for m in meta), "random": sum(not m["near"] for m in meta), "split_rule": split_rule,
               **({"purpose": "현장 재현율 (12/2): 사진·자리 무작위, 콘크리트 비율 90 % 이상 자리만, 긋기는 조각 안에만, 모두 시험용",
                   "per_elem": dict(zip([w.name for w in works], share)), "ctx": True} if a.ctx else {})},
              open(out / "set.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"그리기 묶음 {name}: {len(meta)}장 (검출 근처 {sum(m['near'] for m in meta)}, 무작위 {sum(not m['near'] for m in meta)}, "
          f"시험용 {split_rule['test']}, 같은 균열 무리 단위)")


if __name__ == "__main__":
    main()
