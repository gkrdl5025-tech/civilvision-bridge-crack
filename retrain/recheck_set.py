r"""
다시 보기 묶음 만들기 (11/19): 이미 판정한 주요 균열 검수 타일을 '균열 선이 보이게' 사진에서 다시 잘라 다시 묻는다.

  python retrain/recheck_set.py r3_critical_HC-P2-SB_HC-S1-SB/t0041 r6_.../t0042 r7_.../t0004 ... \
         [--same r3_.../t0077,r6_.../t0108] [--note 설명] [--runs runs_full] [--dry-run]
  -> retrain\data\r<N>_critical_recheck_<부재들>\  + retrain\queue\<그 묶음>.json (보는 순서 맨 앞, 0번 몫 '다시 보기')

왜: 11/10 전에 만든 묶음(r3·r6·r7·r8)은 타일 가운데를 검출 상자 가운데에 두어, 굽은 균열·그물은 타일에 균열 선이 하나도 안 보인 채
'아님' 판정을 받은 것이 있다 (인사팀 수습 평가 11/19: 중심선 점이 타일 창 안에 0개인 '아님' 5장). 그런 판정도 지금 결과의 같은 선에
이어받아진다 (critical._Target.match: 보였던 부분이 없으면 선 전체에 v3 규칙). 판정이 엇갈린 같은 균열(예: S1 SW-C057, r3 '균열' ↔
r6 '아님')도 전체 보기와 함께 다시 묻는다.

- 사람이 판정한 파일(labels.json 등)은 고치지 않는다. 새 묶음의 판정이 번호 순서(critical.review_order)로 예전 판정을 덮는다.
- 새 타일의 geom.json 은 예전 타일의 것(사진 속 중심선·3D 선·3D 모델)을 그대로 써서, 이어받는 대상이 예전 판정과 같다.
  tiles.json 의 whole = true: 균열 전체 보기(ctx)로 판정 -> critical.match 가 '타일에 보였던 부분'을 따지지 않음 (예전 타일과 같은 범위).
- tiles.json 의 replaces = ['묶음/타일', ...]: 새 타일이 균열/아님으로 판정되면 loop.load_tiles 가 예전 타일을 학습·시험에서 뺀다.
- 같은 사진·같은 균열을 가리키는 예전 타일 여럿(예: r6 t0042 과 그 재확인 r7 t0004)은 새 타일 하나로.
- 시험용(split): 예전 타일의 것. --same 으로 같은 물리 균열이라고 준 타일들은 가장 앞 묶음 타일의 split 으로 맞춤 (학습·시험에 같은
  균열이 갈리지 않게). 11/19 오후부터는 그다음 retrain/same_crack.py 로 한 번 더 본다: 예전 타일과 같은 균열로 이어진 다른 묶음
  타일(같은 사진 반 이상 겹침, 같은 3D 모델 4 cm·20° 안)까지 split 이 하나면 그것, 학습·시험이 섞였으면 학습.
- 사진 그림·180° 돌림·마스크는 지금 결과(--runs, 기본 runs_full)의 같은 사진 것: 균열 픽셀 = 지금 마스크 중 예전 중심선 12 px 안
  (못 찾으면 중심선을 3 px 굵기로 그림). 타일 자리 = 예전 중심선이 가장 많이 들어오는 640 px 창.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

R = Path(__file__).resolve().parent
ROOT = R.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(R))
from crack_pipeline import imread, imwrite  # noqa: E402

DATA, QUEUE = R / "data", R / "queue"
TILE = 640
NEAR_PX = 12


def jload(p, default=None):
    p = Path(p)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def set_num(name):
    m = re.match(r"r(\d+)_", name)
    return int(m.group(1)) if m else 10 ** 6


def best_origin(sk, H, W, tile=TILE):
    """중심선 점이 가장 많이 들어오는 tile x tile 창의 왼쪽 위 (중심선 점마다 그 점을 가운데 둔 창을 견줌, 사진 안으로 밀어 넣음)."""
    sk = np.asarray(sk, float).reshape(-1, 2)
    best, org = -1, (0, 0)
    for k in range(0, len(sk), max(1, len(sk) // 400)):  # 점이 많으면 400 곳 정도만 견줌
        X0 = int(np.clip(round(sk[k, 0]) - tile // 2, 0, max(W - tile, 0)))
        Y0 = int(np.clip(round(sk[k, 1]) - tile // 2, 0, max(H - tile, 0)))
        n = int(((sk[:, 0] >= X0) & (sk[:, 0] < X0 + tile) & (sk[:, 1] >= Y0) & (sk[:, 1] < Y0 + tile)).sum())
        if n > best:
            best, org = n, (X0, Y0)
    return org


def line_mask(sk, shape, width=3):
    """중심선 점(한 점 걸러 저장한 골격 픽셀)을 점마다 찍어 width 굵기로. 저장 순서가 선을 따라가지 않아(그물·여러 줄기) 점을 선으로
    이으면 멀리 떨어진 점 사이에 없는 직선이 생긴다 - 점 사이는 2 px 남짓이라 찍고 부풀리면 이어진다."""
    m = np.zeros(shape, np.uint8)
    pts = np.round(np.asarray(sk, float)).astype(int).reshape(-1, 2)
    pts = pts[(pts[:, 0] >= 0) & (pts[:, 0] < shape[1]) & (pts[:, 1] >= 0) & (pts[:, 1] < shape[0])]
    m[pts[:, 1], pts[:, 0]] = 1
    r = max(width, 3) // 2 + 1  # 점 사이(최대 약 2.8 px)가 끊기지 않게
    return cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1,) * 2)) > 0


def own_from(full, sk, near=NEAR_PX):
    """예전 중심선(sk) 근처의 지금 마스크 픽셀과, 중심선 점 중 지금 마스크 near px 안에 있는 비율."""
    near_line = cv2.dilate(line_mask(sk, full.shape, 1).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * near + 1,) * 2)) > 0
    own = full & near_line
    pts = np.round(np.asarray(sk, float)).astype(int).reshape(-1, 2)
    pts = pts[(pts[:, 0] >= 0) & (pts[:, 0] < full.shape[1]) & (pts[:, 1] >= 0) & (pts[:, 1] < full.shape[0])]
    reach = cv2.dilate(full.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * near + 1,) * 2)) > 0
    cover = float(reach[pts[:, 1], pts[:, 0]].mean()) if len(pts) else 0.0
    return own, cover


class Current:
    """지금 결과(runs_full\\<부재>)의 사진 폴더·사진별 180° 돌림·gsd·마스크."""

    def __init__(self, runs):
        self.runs, self._ph = Path(runs), {}

    def photo_info(self, elem, photos):
        need = [p for p in photos if (elem, p) not in self._ph]
        if need:
            import cracks_io
            want = set(need)
            for ph in cracks_io.iter_photos(self.runs / elem / "2d" / f"{elem}_cracks.json", keep_skeleton=False):
                if ph["photo"] in want:
                    self._ph[(elem, ph["photo"])] = {"rot": bool(ph.get("rotated_180")), "gsd": ph.get("gsd_mm", 0.626)}
                    want.discard(ph["photo"])
                    if not want:
                        break
        return {p: self._ph.get((elem, p)) for p in photos}

    def photo_path(self, elem, photo):
        import paths
        rep = jload(self.runs / elem / "결과" / "report.json", {})
        folder = Path(paths.photo_dir(rep.get("folder")) or "")
        p = folder / photo
        if p.exists():
            return p
        hits = list(folder.rglob(photo)) if folder.is_dir() else []
        return hits[0] if hits else None

    def mask(self, elem, photo, shape):
        p = self.runs / elem / "2d" / "masks" / f"{Path(photo).stem}_mask.png"
        if not p.exists():
            return np.zeros(shape, bool)
        return cv2.imdecode(np.fromfile(str(p), np.uint8), 0) > 0


def main():
    ap = argparse.ArgumentParser(description="다시 보기 묶음 만들기")
    ap.add_argument("keys", nargs="+", help="다시 물을 예전 타일 '묶음/타일'")
    ap.add_argument("--same", action="append", default=[], help="같은 물리 균열인 타일들 (쉼표로) - split 을 가장 앞 묶음 것으로 맞춤")
    ap.add_argument("--note", default="", help="set.json 설명 뒤에 붙일 말")
    ap.add_argument("--runs", type=Path, default=ROOT / "runs_full", help="사진·마스크를 가져올 지금 결과 폴더")
    ap.add_argument("--why", action="append", default=[], help="'묶음/타일=이유' (tiles.json 의 why, 화면에는 안 보임)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    from loop import next_round

    why = dict(w.split("=", 1) for w in a.why)
    old = []
    for key in a.keys:
        s, _, tid = key.partition("/")
        d = DATA / s
        tiles = {t["id"]: t for t in jload(d / "tiles.json", [])}
        geom = jload(d / "geom.json", {})
        if tid not in tiles or tid not in geom:
            raise SystemExit(f"타일이나 geom 이 없습니다: {key}")
        old.append({"key": key, "set": s, "t": tiles[tid], "g": geom[tid], "label": jload(d / "labels.json", {}).get(tid)})
    # 같은 사진·같은 균열(같은 2D 검출 번호)을 가리키는 예전 타일은 하나로
    groups = {}
    for o in old:
        groups.setdefault((o["t"]["elem"], o["g"]["photo"], o["g"].get("src_id"), o["t"].get("crack_3d")), []).append(o)
    same_split = {}
    for grp in a.same:
        ks = [k.strip() for k in grp.split(",") if k.strip()]
        first = min(ks, key=lambda k: set_num(k.split("/")[0]))
        sp = next(o["t"].get("split", "train") for o in old if o["key"] == first)
        same_split.update({k: sp for k in ks})

    cur = Current(a.runs)
    elems = sorted({g[0] for g in groups})
    info = {e: cur.photo_info(e, sorted({g[1] for g in groups if g[0] == e})) for e in elems}
    name = f"r{next_round(DATA)}_critical_recheck_" + "_".join(elems)
    out = DATA / name
    if out.exists():
        raise SystemExit(f"이미 있는 묶음입니다: {out}")
    rows, meta, geom_out = [], [], {}
    import critical_review as CR
    for k, ((elem, photo, src_id, c3), os_) in enumerate(sorted(groups.items(), key=lambda kv: min(set_num(o["set"]) for o in kv[1]))):
        o0 = min(os_, key=lambda o: set_num(o["set"]))
        g = o0["g"]
        sk = np.asarray(g.get("skel") or [], float).reshape(-1, 2)
        ph = info[elem].get(photo)
        path = cur.photo_path(elem, photo)
        if ph is None or path is None or not len(sk):
            raise SystemExit(f"지금 결과에서 사진을 못 찾음: {elem} {photo}")
        img = imread(path)
        if ph["rot"]:
            img = cv2.rotate(img, cv2.ROTATE_180)
        H, W = img.shape[:2]
        full = cur.mask(elem, photo, (H, W))
        own, cover = own_from(full, sk)
        how = "지금 마스크"
        if cover < 0.5 or own.sum() < 50:  # 지금 결과가 그 선을 거의 못 잡았으면 중심선을 그대로 그림
            own, how = line_mask(sk, (H, W)), "중심선 그림"
        X0, Y0 = best_origin(sk, H, W)
        tt = own[Y0:Y0 + TILE, X0:X0 + TILE]
        other = full[Y0:Y0 + TILE, X0:X0 + TILE] & ~(cv2.dilate(tt.astype(np.uint8), np.ones((21, 21), np.uint8)) > 0)
        seen = round(float(tt.sum()) / max(int(own.sum()), 1), 3)
        vis_old = float(((sk[:, 0] >= o0["t"]["origin"][0]) & (sk[:, 0] < o0["t"]["origin"][0] + TILE)
                         & (sk[:, 1] >= o0["t"]["origin"][1]) & (sk[:, 1] < o0["t"]["origin"][1] + TILE)).mean())
        vis_new = float(((sk[:, 0] >= X0) & (sk[:, 0] < X0 + TILE) & (sk[:, 1] >= Y0) & (sk[:, 1] < Y0 + TILE)).mean())
        splits = {same_split.get(o["key"], o["t"].get("split", "train")) for o in os_}
        split = "test" if "test" in splits and len(splits) == 1 else same_split.get(o0["key"], o0["t"].get("split", "train"))
        tid = f"t{k:04d}"
        rows.append((tid, [o["key"] for o in os_], [o["label"] for o in os_], split, vis_old, vis_new, seen, how, round(cover, 2), (X0, Y0)))
        meta.append({"id": tid, "group": "다시보기", "elem": elem, "photo": photo, "origin": [X0, Y0], "gsd_mm": ph["gsd"],
                     "p_crack": o0["t"].get("p_crack"), "length_m": o0["t"].get("length_m"), "crack_3d": c3, "src_id": src_id,
                     "split": split, "seen": seen, **({"ctx": True} if seen < 1 else {}), "whole": True,
                     "replaces": [o["key"] for o in os_], "why": "; ".join(why[o["key"]] for o in os_ if o["key"] in why)})
        geom_out[tid] = dict(g)
        if a.dry_run:
            continue
        for sub in ("img", "mask", "other", "ctx"):
            (out / sub).mkdir(parents=True, exist_ok=True)
        imwrite(out / "img" / f"{tid}.jpg", img[Y0:Y0 + TILE, X0:X0 + TILE], quality=92)
        cv2.imencode(".png", tt.astype(np.uint8) * 255)[1].tofile(str(out / "mask" / f"{tid}.png"))
        cv2.imencode(".png", other.astype(np.uint8) * 255)[1].tofile(str(out / "other" / f"{tid}.png"))
        if seen < 1:
            imwrite(out / "ctx" / f"{tid}.jpg", CR.context_view(img, own, (X0, Y0)), quality=90)
    import same_crack  # 같은 균열은 학습·시험 한쪽에만 (11/19): 예전 타일과 이어진 다른 묶음 타일까지 보고 정함
    split_rule = same_crack.assign_split(meta, geom_out, DATA, skip=(name,), keep_free=True)
    final = {m["id"]: m["split"] for m in meta}
    print(f"{'(시험) ' if a.dry_run else ''}다시 보기 묶음 {name}: {len(meta)}장")
    for tid, keys, labs, split, vo, vn, seen, how, cover, org in rows:
        sp = final[tid] + (f" (예전 타일만 보면 {split}, 이어진 다른 묶음 타일까지 보고 바꿈)" if final[tid] != split else "")
        print(f"  {tid}  {', '.join(keys)}  예전 판정 {labs}  split {sp}  예전 타일에 보인 선 {vo:.0%} -> 새 타일 {vn:.0%}"
              f"  (조각에 보이는 균열 픽셀 {seen:.0%}, {how}, 지금 마스크가 덮은 선 {cover:.0%}, 자리 {org})")
    if a.dry_run:
        return
    json.dump(meta, open(out / "tiles.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    json.dump(geom_out, open(out / "geom.json", "w", encoding="utf-8"), ensure_ascii=False)
    kind = "다시 보기: 균열 선이 보이게 다시 자르고 전체 보기와 함께 다시 묻기" + (f" ({a.note})" if a.note else "")
    json.dump({"name": name, "photo_folder": str(cur.photo_path(meta[0]["elem"], meta[0]["photo"]).parent),
               "made": f"{datetime.now():%Y-%m-%d %H:%M}", "kind": kind, "runs": str(a.runs),
               "groups": {"다시보기": len(meta)}, "replaces": {m["id"]: m["replaces"] for m in meta}, "split_rule": split_rule},
              open(out / "set.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    QUEUE.mkdir(exist_ok=True)
    json.dump({"출처": "retrain/recheck_set.py (다시 보기 묶음은 보는 순서 맨 앞)", "만든 때": f"{datetime.now():%Y-%m-%d %H:%M}",
               "items": [{"id": m["id"], "rank": 0, "round": 1, "block": 0, "label": "다시 보기"} for m in meta]},
              open(QUEUE / f"{name}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"보는 순서 -> {QUEUE / (name + '.json')}")


if __name__ == "__main__":
    main()
