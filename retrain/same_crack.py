r"""
같은 물리 균열 무리 단위로 학습·시험 나누기 (11/19)

검수 묶음을 새로 만들 때 split(학습/시험)을 타일 하나씩 무작위로 정하면 같은 균열이 학습용과 시험용에 갈린다.
11/19 에 센 판정된 묶음(r1~r12)에서는 시험 398장 가운데 76장이 같은 균열이 학습에도 있었다 (docs\검수순서_1119\정리.md 3절).
그래서 새 묶음(critical_review.py, retrain\loop.py prepare, retrain\draw_set.py)은 split 을 무리 단위로 정한다:
  1. 새 타일과 이미 있는 모든 묶음(retrain\data - 판정 전 묶음도)의 타일을 아래 규칙으로 잇는다 (이어진 것끼리 한 무리).
  2. 이미 있는 타일과 이어진 무리는 그 split 을 따른다. 이미 학습·시험이 섞인 무리는 학습
     (시험에 넣으면 '같은 균열이 학습에도 있는 시험 타일'이 하나 더 는다).
  3. 이어진 것이 없는 새 무리는 무작위 차례로, 새 무리 타일의 약 20 %가 될 때까지 무리째 시험에 넣는다 (예전과 같은 비율).
같은 균열로 보는 규칙 (modeling-data-curator 대기열 계획 1절, docs\검수순서_1119\leak_labeled.py 와 같음):
  (가) 같은 사진에서 두 타일(640 px 창)이 반 이상 겹침
  (나) 같은 3D 모델(geom.json 의 odm)에서 3D 선이 4 cm 안에 닿고 방향이 20° 안 - 3D 선이 있는 주요 균열 묶음만
한계: 3D 선이 없는 무작위·그리기 묶음은 (가)만 본다 (같은 균열이 다른 사진에 찍힌 것은 못 잇는다). 3D 모델이 다르면
(runs 의 예전 모델과 runs_full 의 덩어리 모델) 좌표가 달라 (나)로 잇지 않는다. 보관한 묶음(retrain\보관)은 학습·평가에
안 쓰므로 보지 않는다. 이미 있는 묶음의 split 은 바꾸지 않는다 (읽기만 함).
"""
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

TILE = 640  # 검수 타일 한 변 (px)
OVER = 0.5  # (가) 같은 사진에서 두 타일이 겹친 넓이 비율
TOL = 0.04  # (나) 3D 선 사이 거리 (m)
ANG = 20.0  # (나) 3D 선 방향 차이 (도)
RATIO = 0.2  # 새 무리 타일 중 시험용 비율


def existing(data, skip=()):
    """이미 있는 묶음의 모든 타일 [(묶음 이름, 타일, geom 항목 또는 None)]. 판정 여부와 상관없이 (판정 전 묶음도 판정되면
    학습·시험에 들어가므로). skip: 뺄 묶음 이름."""
    data, out = Path(data), []
    for d in sorted(data.iterdir()) if data.exists() else []:
        if d.name in skip or not (d / "tiles.json").exists():
            continue
        tiles = json.loads((d / "tiles.json").read_text(encoding="utf-8"))
        geom = json.loads((d / "geom.json").read_text(encoding="utf-8")) if (d / "geom.json").exists() else {}
        out += [(d.name, t, geom.get(t.get("id"))) for t in tiles]
    return out


def link(tiles, geoms):
    """같은 균열 무리: 반환값[i] = tiles[i] 가 속한 무리의 대표 번호. geoms[i] = tiles[i] 의 geom.json 항목(pts·odm) 또는 None."""
    n = len(tiles)
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    by_photo = defaultdict(list)  # (가) 같은 사진에서 반 이상 겹친 타일
    for i, t in enumerate(tiles):
        if t.get("photo") and t.get("origin"):
            by_photo[t["photo"]].append(i)
    for ids in by_photo.values():
        O = np.asarray([tiles[i]["origin"] for i in ids], float)
        for a in range(len(ids) - 1):
            d = np.abs(O[a + 1:] - O[a])
            ov = np.clip(TILE - d[:, 0], 0, None) * np.clip(TILE - d[:, 1], 0, None) / TILE ** 2
            for b in np.nonzero(ov >= OVER)[0]:
                union(ids[a], ids[a + 1 + b])
    by_model = defaultdict(list)  # (나) 같은 3D 모델에서 4 cm 안에 닿고 방향이 20° 안인 3D 선
    for i, g in enumerate(geoms):
        P = np.asarray((g or {}).get("pts") or [], float)
        if g and g.get("odm") and P.ndim == 2 and len(P) >= 2:
            c = P.mean(0)
            u = np.linalg.svd(P - c, full_matrices=False)[2][0]  # 선의 주 방향
            by_model[g["odm"]].append((i, P, c, float(np.linalg.norm(P - c, axis=1).max()), u))
    for items in by_model.values():
        from scipy.spatial import cKDTree
        trees = [cKDTree(P) for _, P, _, _, _ in items]
        cen = np.array([it[2] for it in items])
        rad = np.array([it[3] for it in items])
        U = np.array([it[4] for it in items])
        for a in range(len(items) - 1):
            near = np.linalg.norm(cen[a + 1:] - cen[a], axis=1) <= rad[a] + rad[a + 1:] + TOL
            ang = np.degrees(np.arccos(np.clip(np.abs(U[a + 1:] @ U[a]), 0, 1)))
            for b in np.nonzero(near & (ang <= ANG))[0] + a + 1:
                if np.isfinite(trees[a].query(items[b][1], distance_upper_bound=TOL)[0]).any():
                    union(items[a][0], items[b][0])
    return [find(i) for i in range(n)]


def assign_split(meta, geom=None, data=None, ratio=RATIO, seed=0, skip=(), keep_free=False):
    """새 묶음 타일 meta(목록, 타일마다 id·photo·origin)의 split 을 같은 균열 무리 단위로 정해 meta 에 쓴다.
    geom: {타일 id: geom.json 항목} (3D 선이 있는 주요 균열 묶음), data: 이미 있는 묶음 폴더 (retrain/data),
    skip: data 안에서 뺄 묶음 이름 (새 묶음 자신). keep_free: 이미 있는 타일과 안 이어진 무리는 meta 에 적힌 split 을
    그대로 둠 (다시 보기 묶음 - 예전 타일의 split 을 이미 적어 둠). 이미 있는 묶음은 읽기만 한다.
    반환: set.json 의 split_rule 에 남길 요약."""
    old = existing(data, skip) if data else []
    geom = geom or {}
    tiles = [t for _, t, _ in old] + list(meta)
    root = link(tiles, [g for _, _, g in old] + [geom.get(t.get("id")) for t in meta])
    n0 = len(old)
    old_split = defaultdict(set)
    for i in range(n0):  # split 이 없는 옛 타일은 학습 (retrain/loop.py train 과 같음)
        old_split[root[i]].add("test" if tiles[i].get("split") == "test" else "train")
    groups = defaultdict(list)  # 새 타일의 무리 (meta 차례대로 - 같은 seed 면 같은 결과)
    for j in range(len(meta)):
        groups[root[n0 + j]].append(j)
    took, free = Counter(), []
    for r, js in groups.items():
        s = old_split.get(r)
        if not s:
            free.append(js)
            continue
        sp = next(iter(s)) if len(s) == 1 else "train"
        for j in js:
            meta[j]["split"] = sp
        took["학습·시험 섞인 무리 -> 학습" if len(s) > 1 else ("시험" if sp == "test" else "학습")] += len(js)
    random.Random(seed).shuffle(free)
    want = int(round(sum(map(len, free)) * ratio))
    n_test = 0
    for js in free:
        if keep_free:  # 무리 안이 갈려 있으면 학습 (같은 균열이 양쪽에 들어가지 않게)
            sp = "test" if all(meta[j].get("split") == "test" for j in js) else "train"
        else:
            sp = "test" if n_test + len(js) <= want else "train"
        n_test += len(js) if sp == "test" else 0
        for j in js:
            meta[j]["split"] = sp
    return {"rule": "같은 균열 무리 단위 (retrain/same_crack.py, 11/19)",
            "test": sum(t.get("split") == "test" for t in meta), "train": sum(t.get("split") != "test" for t in meta),
            "inherited": dict(took), "new_groups": len(free), "new_group_tiles": sum(map(len, free)), "new_group_test": n_test,
            "multi_tile_groups": sum(len(js) > 1 for js in groups.values())}
