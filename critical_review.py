r"""
주요 균열 검수 묶음 만들기: 주요 균열 + 확인 후보를 하나도 빼지 않고 사람이 판정하게

  python critical_review.py runs\HC-P2-SB runs\HC-S1-SB ...  [--recheck] [--majority] [--note 설명] [--include-pending]
  -> retrain\data\r?_critical_<부재들>\  (재학습 루프와 같은 형식: tiles.json, img, mask, other, set.json)
  --recheck: 검수끼리 판정이 엇갈린 균열만 다시 묻는 묶음 (r?_critical_recheck_..., 팀원 다수결로 합침)
  --majority: 같은 묶음(zip)을 여러 팀원이 판정해 다수결로 합침 (set.json 의 vote, 팀검수/판정_합치기.py). --recheck 는 늘 다수결
  --note: set.json 설명(kind) 뒤 괄호에 붙일 말 (예: 11/10 3D 통합 개선 뒤 재집계)
  --include-pending: 판정을 기다리는 다른 검수 묶음에 이미 든 균열도 다시 묻기 (기본은 뺌)

- 무작위로 뽑는 검수(retrain/loop.py prepare)와 달리, 지금 기준으로 '주요 균열'과 '확인 후보'에 든 것을 전부 묻는다.
  판정이 끝나면 (1) 주요 균열 목록이 사람이 확인한 목록이 되고 (2) 긴 균열 vs 시공 이음·모서리를 가르는 학습 자료가 된다.
- 타일은 검출할 때와 같은 원본 해상도 640 px (긴 균열은 가운데 부분만 보임). 대표 사진 = 3D 통합에서 가장 길게 잡힌 사진.
- 시험용(학습에 안 씀)은 같은 균열 무리 단위로 정한다 (11/19, retrain/same_crack.py): 이미 있는 묶음의 같은 균열(같은 사진
  반 이상 겹침, 같은 3D 모델 4 cm·20° 안)과 이어지면 그 split 을 따르고, 새 무리는 타일의 약 20 %를 무리째 시험용으로.
  11/18 까지는 타일마다 무작위 20 %라 같은 균열이 학습·시험에 갈렸다 (set.json 의 split_rule 에 요약).
- 판정은 critical.py 가 바로 읽어 주요 균열 목록에 반영한다 ('아님'은 빠짐). 이미 판정한 균열은 다음 묶음에서 다시 묻지 않는다.
- geom.json 에 판정할 균열의 모양(사진 속 중심선, 3D 선, 3D 모델)을 남겨, 다시 분석해 번호가 바뀌어도 판정을 이어받게 한다.
- 판정을 아직 받지 않은 검수 묶음(labels.json 에 없는 타일)이 가리키는 균열은 기본으로 다시 묻지 않는다 (11/10, pending):
  같은 균열을 두 묶음에서 물으면 일이 겹치고, 판정이 다르면 나중에 받은 쪽이 앞의 것을 덮는다. 그 묶음의 판정이
  '균열'이든 '아님'이든 이어받게 될 균열만 뺀다 (critical._Target.match 를 두 판정으로 맞춰 본 교집합).
- 테두리(mask)는 그 2D 균열 자신의 픽셀만 (11/10, own_pixels): 예전에는 검출 상자 안의 마스크를 모두 써서, 상자 안에 다른
  균열이나 버린 후보가 있으면 그것까지 테두리를 쳐 무엇을 묻는지 흐려지고, 학습 자료에도 같은 판정으로 섞였다.
  타일 가운데도 상자 가운데가 아니라 상자 가운데에서 가장 가까운 중심선 점 (휜 균열은 상자 가운데가 빈 곳일 수 있음).
- 조각에 다 안 들어가는 균열은 ctx/<타일>.jpg 에 전체 보기 그림을 남긴다 (11/10, context_view; tiles.json 의 ctx,
  seen = 조각에 보이는 균열 픽셀 비율). 검수 화면(retrain/label.html, 팀검수/검수화면.html)에서 W 로 본다.
"""
import argparse
import json
import random
import sys
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import critical  # noqa: E402
from crack_pipeline import imread, imwrite  # noqa: E402

DATA = HERE / "retrain" / "data"
TILE = 640
JOIN_PX = 25  # crack_pipeline.py --join-px 기본값: 검출 때 끊긴 조각을 이 크기로 닫아 한 균열로 묶었다
MIN_LEN_MM = 50  # crack_pipeline.py --min-len-mm 기본값: 그물 나누기에서 짧은 조각을 붙이는 길이 (조각 픽셀을 똑같이 되찾을 때)


def read_mask(p, shape):
    if not Path(p).exists():
        return np.zeros(shape, bool)
    return cv2.imdecode(np.fromfile(str(p), np.uint8), 0) > 0


def own_pixels(full, c2, join_px=JOIN_PX, min_len_px=None):
    """2D 균열 c2 자신의 마스크 픽셀 (사진 크기 bool). 검출(crack_pipeline.measure)과 같은 방법: 사진 마스크를 join_px 로
    닫은 연결요소 중 중심선이 지나는 것 & 원래 마스크. 닫기는 2·반지름 안의 픽셀만 보므로, 상자 둘레를 join_px 넘게 더
    잘라 닫으면 상자 안의 결과가 사진 전체를 닫은 것과 같다 (검출 때 픽셀 수 area_px 와 같은지 시험에서 확인).
    그물에서 나눈 조각(split_from)은 그 덩어리를 검출 때와 똑같이 다시 나눠(crack_split, min_len_px = 검출 때 최소 길이)
    상자가 같은 조각의 픽셀만. 못 찾으면 (마스크 파일이나 설정이 검출 때와 다르면) 덩어리 픽셀 중 그 조각 상자 안의 것."""
    H, W = full.shape
    piece = c2.get("split_from")
    x, y, bw, bh = piece or c2["bbox"]
    p = join_px + 2
    X0, Y0, X1, Y1 = max(x - p, 0), max(y - p, 0), min(x + bw + p, W), min(y + bh + p, H)
    win = full[Y0:Y1, X0:X1].astype(np.uint8)
    grp = cv2.morphologyEx(win, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (join_px, join_px))) \
        if join_px > 0 else win
    _, lab = cv2.connectedComponents(grp, connectivity=8)
    sk = np.asarray(c2.get("skeleton_px") or [], int).reshape(-1, 2)
    inside = (sk[:, 0] >= X0) & (sk[:, 0] < X1) & (sk[:, 1] >= Y0) & (sk[:, 1] < Y1)
    ids = np.unique(lab[sk[inside, 1] - Y0, sk[inside, 0] - X0])
    ids = ids[ids > 0]
    out = np.zeros((H, W), bool)
    comp = np.isin(lab, ids)
    comp[:max(y - Y0, 0)] = comp[y - Y0 + bh:] = False  # 같은 연결요소는 검출(덩어리) 상자 안에 있음
    comp[:, :max(x - X0, 0)] = comp[:, x - X0 + bw:] = False
    own = comp & (win > 0)
    if piece and own.any():
        import crack_split
        from skimage.morphology import skeletonize
        cy0, cx0 = y - Y0, x - X0
        c_box = comp[cy0:cy0 + bh, cx0:cx0 + bw]
        sub = own[cy0:cy0 + bh, cx0:cx0 + bw]
        if min_len_px is not None:
            labk, K = crack_split.split_skeleton(skeletonize(c_box), min_len_px)
            for psub, _, ox, oy in (crack_split.assign(sub, skeletonize(sub), labk, K, min_len_px) if K > 1 else []):
                if [x + ox, y + oy, psub.shape[1], psub.shape[0]] == list(c2["bbox"]):
                    out[y + oy:y + oy + psub.shape[0], x + ox:x + ox + psub.shape[1]] = psub
                    return out
        px, py, pw, ph_ = c2["bbox"]  # 못 찾음: 덩어리 픽셀 중 조각 상자 안
        out[Y0:Y1, X0:X1] = own
        keep = np.zeros((H, W), bool)
        keep[py:py + ph_, px:px + pw] = True
        out &= keep
        return out if out.any() else _box(full, c2)
    if own.any():
        out[Y0:Y1, X0:X1] = own
        return out
    return _box(full, c2)


def _box(full, c2):
    """예전 방식: 검출 상자 안의 마스크 전부."""
    out = np.zeros(full.shape, bool)
    x, y, bw, bh = c2["bbox"]
    out[y:y + bh, x:x + bw] = full[y:y + bh, x:x + bw]
    return out


def context_view(img, own, tile_xy, size=TILE, gap=4, width=2):
    """사진 조각(640 px)에 다 안 들어가는 균열의 전체 보기 (size x size BGR): 균열을 둘러싼 정사각 영역을 줄여 넣고(사진보다
    크면 사진 전체, 남는 곳은 검정), 균열 둘레에 빨간 테두리(균열 위는 칠하지 않음), 확대 조각 자리에 하늘색 네모.
    긴 균열을 가운데 640 px 만 보고 판정하지 않게 (11/10: 3D 통합을 고친 뒤 새로 나온 P2 주요 균열은 대표 검출이
    사진 세로 길이를 넘거나 여러 균열이 이어진 그물인 것이 많음)."""
    H, W = own.shape
    ys, xs = np.nonzero(own)
    S = int(max(xs.max() - xs.min() + 1, ys.max() - ys.min() + 1, TILE) * 1.15)
    cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
    X0, Y0 = int(np.clip(cx - S / 2, 0, max(W - S, 0))), int(np.clip(cy - S / 2, 0, max(H - S, 0)))
    X1, Y1 = min(X0 + S, W), min(Y0 + S, H)
    s = size / S
    w, h = max(1, round((X1 - X0) * s)), max(1, round((Y1 - Y0) * s))
    small = cv2.resize(img[Y0:Y1, X0:X1], (w, h), interpolation=cv2.INTER_AREA)
    m = cv2.resize(own[Y0:Y1, X0:X1].astype(np.float32), (w, h), interpolation=cv2.INTER_AREA) > 0  # 가는 균열도 남게
    ox, oy = (size - w) // 2, (size - h) // 2
    out = np.zeros((size, size, 3), np.uint8)
    out[oy:oy + h, ox:ox + w] = small
    mm = np.zeros((size, size), np.uint8)
    mm[oy:oy + h, ox:ox + w] = m
    d = cv2.distanceTransform(1 - mm, cv2.DIST_L2, 3)
    out[(d > gap) & (d <= gap + width)] = (30, 30, 255)
    tx, ty = tile_xy
    cv2.rectangle(out, (int(ox + (tx - X0) * s), int(oy + (ty - Y0) * s)),
                  (int(ox + (tx + TILE - X0) * s), int(oy + (ty + TILE - Y0) * s)), (255, 200, 0), 2)
    return out


def tile_origin(c2, H, W):
    """타일(640 px) 왼쪽 위: 검출 상자 가운데에서 가장 가까운 중심선 점이 가운데 오게 (사진 밖으로 나가지 않게 밀어 넣음)."""
    x, y, bw, bh = c2["bbox"]
    c = np.array([x + bw / 2, y + bh / 2])
    sk = np.asarray(c2.get("skeleton_px") or [], float).reshape(-1, 2)
    if len(sk):
        c = sk[np.argmin(((sk - c) ** 2).sum(1))]
    return int(np.clip(round(c[0]) - TILE // 2, 0, W - TILE)), int(np.clip(round(c[1]) - TILE // 2, 0, H - TILE))


def pending(elem, cracks, work, data=None):
    """판정을 아직 받지 않은 검수 타일(*_critical_* 묶음에서 labels.json 에 없는 것)이 가리키는 지금 3D 균열
    {3D 균열 id: ['묶음/타일', ...]}. 그 판정이 '균열'이어도 '아님'이어도 이어받을 균열만 (두 규칙으로 맞춰 본 교집합)."""
    data = Path(data) if data else DATA
    tgt = critical._Target(elem, cracks, Path(work).resolve())
    out = {}
    for d in sorted(data.glob("*_critical_*")) if data.exists() else []:
        if not (d / "tiles.json").exists():
            continue
        lab = json.load(open(d / "labels.json", encoding="utf-8")) if (d / "labels.json").exists() else {}
        geom = json.load(open(d / "geom.json", encoding="utf-8")) if (d / "geom.json").exists() else {}
        for t in json.load(open(d / "tiles.json", encoding="utf-8")):
            if t.get("elem") != elem or t["id"] in lab:
                continue
            g = geom.get(t["id"])
            for cid in sorted(set(tgt.match(t, g, "yes")[0]) & set(tgt.match(t, g, "no")[0])):
                out.setdefault(cid, []).append(f"{d.name}/{t['id']}")
    return out


def main():
    ap = argparse.ArgumentParser(description="주요 균열 검수 묶음 만들기")
    ap.add_argument("works", nargs="+", type=Path, help=r"부재 결과 폴더 (runs\<부재코드>)")
    ap.add_argument("--recheck", action="store_true", help="검수끼리 엇갈린 균열만 다시 묻기 (다수결)")
    ap.add_argument("--majority", action="store_true", help="같은 묶음을 여러 팀원이 판정해 다수결로 합침")
    ap.add_argument("--note", default="", help="set.json 설명(kind) 뒤 괄호에 붙일 말")
    ap.add_argument("--include-pending", action="store_true", help="판정을 기다리는 묶음에 이미 든 균열도 다시 묻기")
    a = ap.parse_args()
    works, recheck = [w.resolve() for w in a.works], a.recheck  # set.json 에 절대 경로로 (관리 화면이 만든 묶음과 같게)
    sys.path.insert(0, str(HERE / "retrain"))
    from loop import next_round  # 보관한 묶음(retrain/보관) 번호까지 보고 겹치지 않는 번호
    name = f"r{next_round(DATA)}_critical_{'recheck_' if recheck else ''}" + "_".join(w.name for w in works)
    out = DATA / name
    if out.exists():
        raise SystemExit(f"이미 있는 묶음입니다: {out}")
    items, sources, odms, skipped = [], [], {}, {}
    for w in works:
        elem = w.name
        rep = json.load(open(w / "결과" / "report.json", encoding="utf-8"))
        import paths
        folder = paths.photo_dir(rep["folder"])  # 데이터 폴더가 옮겨졌으면 지금 위치 (2026-11-17)
        odm = w / "odm_project.txt"
        odms[elem] = odm.read_text(encoding="utf-8").strip() if odm.exists() else None
        res = critical.pick(w)
        cracks = json.load(open(w / "2d" / "3d" / f"{elem}_cracks_3d.json", encoding="utf-8"))["cracks"]
        groups = (("재확인", [x["crack"] for x in res["conflicts"]]),) if recheck else (("주요", res["main"]), ("확인후보", res["cand"]))
        # 물어볼 균열의 대표 검출만 2D 결과에서 찾는다. (11/17) 예전에는 2D 결과를 통째로 읽었는데(json.load), 전체 사진 결과는 1.2 GB 라
        # 글자만으로 2~3 GB 를 쓴다 - 한 장씩 읽고(cracks_io) 필요한 검출만 남긴다. 결과(tiles.json·geom.json·그림)는 예전과 같다
        import cracks_io
        want = {c3.get("src_id") for _, cs in groups for c3 in cs}
        byid = {}
        for ph in cracks_io.iter_photos(w / "2d" / f"{elem}_cracks.json"):
            keep = [c for c in ph["cracks"] if c["id"] in want]
            if not keep:
                continue
            head = {k: v for k, v in ph.items() if k not in ("cracks", "excluded")}
            for c in keep:
                c["skeleton_px"] = np.asarray(c["skeleton_px"]).tolist()  # 아래 코드와 geom.json 은 목록으로 씀
                byid[c["id"]] = (head, c)
        pend = {} if a.include_pending else pending(elem, cracks, w)
        n0, n_skip = len(items), 0
        for group, cs in groups:
            for c3 in cs:
                hit = byid.get(c3.get("src_id"))
                if not hit or (not recheck and c3.get("human")):  # 이미 사람이 판정한 균열은 다시 묻지 않음
                    continue
                if c3["id"] in pend:  # 판정을 기다리는 묶음에 이미 있음 (묶음별 균열 수)
                    for s in dict.fromkeys(k.split("/")[0] for k in pend[c3["id"]]):
                        skipped[s] = skipped.get(s, 0) + 1
                    n_skip += 1
                    continue
                items.append((elem, folder, w, group, c3, *hit))
        sources.append({"elem": elem, "photo_folder": str(folder), "result": str(w / "2d" / f"{elem}_cracks.json"),
                        "tiles": len(items) - n0, "skipped_pending": n_skip})
    if skipped:
        print(f"판정을 기다리는 묶음에 이미 든 균열 {sum(s['skipped_pending'] for s in sources)}개는 뺌 "
              f"({', '.join(f'{k} {v}개' for k, v in skipped.items())}; 다시 물으려면 --include-pending)")
    if not items:
        raise SystemExit("물어볼 주요 균열이 없습니다")
    for sub in ("img", "mask", "other", "ctx"):
        (out / sub).mkdir(parents=True)
    rnd = random.Random(0)
    items.sort(key=lambda it: (it[0], it[5]["photo"]))
    meta, cache, geom = [], {}, {}
    for i, (elem, folder, w, group, c3, ph, c2) in enumerate(items):
        key = (elem, ph["photo"])
        if cache.get("key") != key:
            img = imread(folder / ph["photo"])
            if ph.get("rotated_180"):  # 측정 좌표는 180° 돌린 사진 기준
                img = cv2.rotate(img, cv2.ROTATE_180)
            full = read_mask(w / "2d" / "masks" / f"{Path(ph['photo']).stem}_mask.png", img.shape[:2])
            cache = {"key": key, "img": img, "full": full}
        img, full = cache["img"], cache["full"]
        H, W = img.shape[:2]
        X0, Y0 = tile_origin(c2, H, W)
        own = own_pixels(full, c2, min_len_px=MIN_LEN_MM / ph.get("gsd_mm", 0.626))
        tt = own[Y0:Y0 + TILE, X0:X0 + TILE]
        other = full[Y0:Y0 + TILE, X0:X0 + TILE] & ~(cv2.dilate(tt.astype(np.uint8), np.ones((21, 21), np.uint8)) > 0)
        tid = f"t{i:04d}"
        imwrite(out / "img" / f"{tid}.jpg", img[Y0:Y0 + TILE, X0:X0 + TILE], quality=92)
        cv2.imencode(".png", tt.astype(np.uint8) * 255)[1].tofile(str(out / "mask" / f"{tid}.png"))
        cv2.imencode(".png", other.astype(np.uint8) * 255)[1].tofile(str(out / "other" / f"{tid}.png"))
        seen = round(float(tt.sum()) / max(int(own.sum()), 1), 3)  # 조각에 보이는 균열 픽셀 비율
        if seen < 1:  # 조각에 다 안 들어가는 균열은 전체 보기 그림도 (검수 화면에서 W)
            imwrite(out / "ctx" / f"{tid}.jpg", context_view(img, own, (X0, Y0)), quality=90)
        meta.append({"id": tid, "group": group, "elem": elem, "photo": ph["photo"], "origin": [X0, Y0],
                     "gsd_mm": ph.get("gsd_mm", 0.626), "p_crack": c2.get("p_crack"), "length_m": round(c3["length_m"], 2),
                     "crack_3d": c3["id"], "src_id": c3.get("src_id"), "split": "train",  # 아래에서 무리 단위로 정함
                     "seen": seen, **({"ctx": True} if seen < 1 else {})})
        geom[tid] = {"elem": elem, "photo": ph["photo"], "src_id": c2["id"], "crack_3d": c3["id"],
                     "skel": c2["skeleton_px"][::2], "pts": c3.get("pts"), "odm": odms[elem]}
    import same_crack  # retrain/same_crack.py (위에서 retrain 을 sys.path 에 넣음): 같은 균열은 학습·시험 한쪽에만 (11/19)
    split_rule = same_crack.assign_split(meta, geom, DATA, skip=(name,))
    rnd.shuffle(meta)
    json.dump(meta, open(out / "tiles.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    json.dump(geom, open(out / "geom.json", "w", encoding="utf-8"), ensure_ascii=False)
    groups = {g: sum(m["group"] == g for m in meta) for g in dict.fromkeys(m["group"] for m in meta)}
    kind = "엇갈린 판정 재확인 (팀원 다수결)" if recheck else "주요 균열 전수 검수"
    if a.note:
        kind += f" ({a.note})"
    json.dump({"name": name, "photo_folder": sources[0]["photo_folder"], "made": f"{datetime.now():%Y-%m-%d %H:%M}",
               "kind": kind, "sources": sources, "groups": groups, "split_rule": split_rule,
               **({"skipped_pending": skipped} if skipped else {}),
               **({"vote": "majority"} if recheck or a.majority else {})},
              open(out / "set.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    took = ", ".join(f"{k} {v}" for k, v in split_rule["inherited"].items())
    print(f"검수 묶음 {name}: {len(meta)}장 ({', '.join(f'{g} {n}' for g, n in groups.items())}, 시험용 {split_rule['test']}"
          f" - 같은 균열 무리 단위{', 이미 있는 묶음과 같은 균열이라 그 split: ' + took if took else ''})")


if __name__ == "__main__":
    main()
