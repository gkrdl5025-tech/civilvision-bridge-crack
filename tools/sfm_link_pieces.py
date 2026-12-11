r"""
덩어리끼리 이을 사진 짝을 '직접 매칭해서' 찾아 매칭 파일에 더한다 (2026-11-17) - ODM 의 파이썬으로 실행 (opensfm 모듈이 거기에만 있음)

  python sfm_link_pieces.py <덩어리 목록이 있는 opensfm 폴더> <매칭을 더할 opensfm 폴더>
         [--step 6] [--min-matches 30] [--expand 4] [--max-discover 20000] [--max-expand 30000] [--fake-split N]
  sfm_only.py --join-pass 가 match_features 뒤, create_tracks 앞에 부른다 (스크립트를 SfM 폴더에 복사해서 - 한글 경로를 피함).

왜: '바라본 지점' 이웃(sfm_second_pass.py)은 덩어리가 한 좌표계에서 제자리에 놓여 있어야 다른 덩어리의 사진을 찾는다. 사진 GPS 도 측량 태그도 없는
  덩어리(후천교 S1 앞 558장, P2 교량 608장)는 수평 위치를 알 수 없어 그 방법이 통하지 않는다. OpenSfM 의 모양 기반 이웃 찾기(BoW·VLAD)는
  HAHOG 특징점용 사전만 들어 있어 우리 특징점(DSPSIFT)으로는 쓸 수 없다.
무엇을 (위치 정보를 전혀 쓰지 않음):
  1 찾기: 덩어리마다 촬영 순서로 step 장에 한 장씩 뽑아, 서로 다른 덩어리의 사진끼리 모두 매칭해 본다 (OpenSfM 의 매칭 함수 그대로)
  2 넓히기: 매칭이 min-matches 개 이상인 짝(= 같은 곳을 본 사진)마다, 두 사진의 촬영 순서 앞뒤 expand 장끼리도 매칭해 이음매를 두껍게 한다
  3 더하기: 얻은 매칭을 <매칭을 더할 폴더>\matches 에 덧붙인다 (있던 매칭은 그대로, 이미 있는 짝은 다시 하지 않음)
  끝나면 <매칭을 더할 폴더>\link_report.json (덩어리 쌍별로 찾은 짝 수). 그 뒤 create_tracks, reconstruct 를 돌리면 된다.
  --fake-split N: 시험용 - 덩어리 목록 대신 사진을 앞 N장 / 나머지 두 덩어리로 본다.
(출력은 영어로만 - ODM 의 파이썬이 한글을 로그에 못 쓰는 환경이 있음)
"""
import argparse
import json
import os
import time

import numpy as np
from opensfm import dataset, matching


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--step", type=int, default=6)
    ap.add_argument("--min-matches", type=int, default=30)
    ap.add_argument("--expand", type=int, default=4)
    ap.add_argument("--max-discover", type=int, default=20000)
    ap.add_argument("--max-expand", type=int, default=30000)
    ap.add_argument("--fake-split", type=int, default=0)
    a = ap.parse_args()
    t0 = time.time()
    data = dataset.DataSet(a.dst)
    images = list(data.images())
    order = {im: i for i, im in enumerate(images)}

    # 덩어리: 사진 이름 -> 덩어리 번호. 정합되지 않은 사진은 한 장짜리 덩어리로 본다
    piece = {}
    if a.fake_split:
        for i, im in enumerate(images):
            piece[im] = 0 if i < a.fake_split else 1
    else:
        recs = json.load(open(os.path.join(a.src, "reconstruction.json"), encoding="utf-8"))
        recs = sorted(recs, key=lambda r: -len(r["shots"]))
        for k, r in enumerate(recs):
            for im in r["shots"]:
                if im in order:
                    piece[im] = k
        nxt = len(recs)
        for im in images:
            if im not in piece:
                piece[im] = nxt
                nxt += 1
    members = {}
    for im in images:
        members.setdefault(piece[im], []).append(im)  # 촬영 순서 (image_list 차례)
    sizes = {k: len(v) for k, v in members.items()}
    print("pieces: %d, sizes (largest 10): %s" % (len(members), sorted(sizes.values(), reverse=True)[:10]), flush=True)
    report = {"pieces": len(members), "sizes": sorted(sizes.values(), reverse=True), "step": a.step}
    if len(members) < 2:
        print("only one piece - nothing to link", flush=True)
        json.dump(dict(report, note="one piece"), open(os.path.join(a.dst, "link_report.json"), "w"), indent=1)
        return

    # 이미 있는 짝 (어느 쪽 파일에 있든): 다시 매칭하지 않음
    have = set()
    for im in images:
        if data.matches_exists(im):
            for other in data.load_matches(im):
                have.add((im, other) if im < other else (other, im))
    print("existing pairs in matches: %d (%.0f s)" % (len(have), time.time() - t0), flush=True)

    def key(x, y):
        return (x, y) if x < y else (y, x)

    # 1 찾기
    step = max(1, a.step)
    while True:
        sub = {}
        for k, ims in members.items():
            s = step if len(ims) >= 3 * step else max(1, len(ims) // 3)
            pick = ims[::s]
            if ims[-1] not in pick:
                pick.append(ims[-1])
            sub[k] = pick
        ks = sorted(sub)
        pairs = [key(x, y) for i, k1 in enumerate(ks) for k2 in ks[i + 1:] for x in sub[k1] for y in sub[k2]]
        pairs = [p for p in dict.fromkeys(pairs) if p not in have]
        if len(pairs) <= a.max_discover or step >= 60:
            break
        step += 2
    report.update(step_used=step, discover_pairs=len(pairs))
    print("discovery: step %d, %d cross-piece pairs to try" % (step, len(pairs)), flush=True)
    exifs = {im: data.load_exif(im) for im in images}
    found = {}
    if pairs:
        res = matching.match_images_with_pairs(data, {}, exifs, pairs)
        for (x, y), m in res.items():
            if len(m):
                found[key(x, y)] = (x, y, np.asarray(m))
    links = [(x, y, len(m)) for (x, y, m) in found.values() if len(m) >= a.min_matches]
    per = {}
    for x, y, n in links:
        kk = tuple(sorted((piece[x], piece[y])))
        per[kk] = per.get(kk, 0) + 1
    print("links (>= %d matches): %d of %d tried, piece pairs linked: %d (%.0f s)" % (a.min_matches, len(links), len(pairs), len(per), time.time() - t0), flush=True)
    for kk, n in sorted(per.items()):
        print("   piece %d (%d photos) - piece %d (%d photos): %d links" % (kk[0], sizes[kk[0]], kk[1], sizes[kk[1]], n), flush=True)
    report.update(links=len(links), linked_piece_pairs={"%d-%d" % kk: n for kk, n in sorted(per.items())})

    # 2 넓히기: 이어진 짝의 앞뒤 사진끼리
    pos = {im: i for ims in members.values() for i, im in enumerate(ims)}
    tried = set(pairs) | have
    more = []
    seen = set()
    for x, y, n in sorted(links, key=lambda t: -t[2]):
        ax, ay = members[piece[x]], members[piece[y]]
        for u in ax[max(0, pos[x] - a.expand): pos[x] + a.expand + 1]:
            for v in ay[max(0, pos[y] - a.expand): pos[y] + a.expand + 1]:
                p = key(u, v)
                if p not in tried and p not in seen:
                    seen.add(p)
                    more.append(p)
        if len(more) >= a.max_expand:
            break
    more = more[:a.max_expand]
    report.update(expand_pairs=len(more))
    print("expansion: %d pairs around the links (+-%d photos)" % (len(more), a.expand), flush=True)
    if more:
        res = matching.match_images_with_pairs(data, {}, exifs, more)
        for (x, y), m in res.items():
            if len(m):
                found[key(x, y)] = (x, y, np.asarray(m))

    # 3 더하기
    add = {}
    for (x, y, m) in found.values():
        add.setdefault(x, {})[y] = m
    n_new = 0
    for im1, new in add.items():
        cur = data.load_matches(im1) if data.matches_exists(im1) else {}
        for im2, m in new.items():
            if im2 not in cur:
                cur[im2] = m
                n_new += 1
        data.save_matches(im1, cur)
    cross = sum(1 for (x, y, m) in found.values() if piece[x] != piece[y])
    report.update(added_pairs=n_new, added_cross_piece_pairs=cross, seconds=round(time.time() - t0))
    json.dump(report, open(os.path.join(a.dst, "link_report.json"), "w"), indent=1)
    print("added %d matched pairs (%d across pieces) to %s, total %.0f s" % (n_new, cross, os.path.join(a.dst, "matches"), time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
