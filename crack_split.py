r"""
2D 그물 검출 나누기 (11/10): 마스크를 닫아(join_px) 이어진 덩어리 하나를 균열 하나로 재던 것을 중심선 갈림점에서 나눈다.

왜: 가로 거푸집 이음선에 세로 균열 여러 개가 닿으면 검출 하나가 수 m 짜리 '망상' 덩어리가 되어 길이·폭·검증기 판정·
3D 통합·사람 검수가 모두 섞였다. 11/10 3D 통합을 고친 뒤 새로 나온 P2 주요 균열의 대표 검출 중 큰 것은 사진 거의
전체(7765 x 4959 px)에 걸친 이음선 + 균열 그물이었다 (검수 묶음 r11 의 전체 보기 그림).

방법 (닫은 덩어리의 중심선 그래프, crack_pipeline.measure 가 부름):
  1) 중심선 픽셀마다 이웃 수 (8-이웃. 4-이웃으로 이미 이어진 대각선은 셈에서 뺌 - 계단 모양이 갈림점으로 잡히지 않게)
  2) 이웃 3개 이상 = 갈림점. 갈림점 둘레(3x3)를 떼어 내면 남는 조각들 = 가지, 떼어 낸 묶음 = 마디
  3) 끝이 비어 있는 짧은 가지(spur_px 미만)는 지움 - 굵은 곳을 가늘게 만들 때 생기는 잔가지.
     지워서 가지가 둘만 남은 마디는 꺾여 있어도 그냥 이어짐 (갈림점이 아니게 됨)
  4) 짧은 가지(short_px 미만)로 이어진 두 마디는 한 마디로 - X 자 교차가 T 두 개로 잡히는 것
  5) 마디마다 곧게 이어지는 가지 둘(꺾임 max_turn 이하, 마디에서 dir_px 안쪽의 방향)을 짝지어 한 줄로:
     이음선을 가로지르는 균열이 이음선을 끊지 않고, 이음선도 그 균열을 끊지 않는다
  6) 짝지어 이은 줄 = 조각. min_len_px 보다 짧은 조각은 같은 마디에 닿은 가장 긴 조각에 곁가지로 붙임 (길이를 버리지 않게)
  7) 덩어리 픽셀은 가장 가까운 조각 중심선의 조각으로 (assign)
갈림점이 없는 덩어리(대부분)는 그대로 하나.
"""
import math
from collections import defaultdict

import cv2
import numpy as np

K8 = np.ones((3, 3), np.uint8)
# 잔가지, 한 교차로 볼 마디 사이 거리, 방향을 볼 거리, 곧게 이어진다고 볼 꺾임 (px, 도).
# SHORT_PX = DIR_PX: 마디 사이 가지가 방향을 보는 거리보다 짧으면 그 가지 방향이 곧은 선을 꺾인 것처럼 보이게 함
# (P2 NW-C577: 세로 모서리선이 비스듬한 15 px 가지로 이어진 두 T 에서 45° 꺾인 것으로 보여 끊겼다)
SPUR_PX, SHORT_PX, DIR_PX, MAX_TURN = 20, 25, 25, 35.0


def degree(skel):
    """중심선 픽셀마다 이웃 수 (4-이웃 + 모서리 두 픽셀이 모두 비어 있는 대각 이웃)."""
    s = np.asarray(skel, bool).astype(np.uint8)
    H, W = s.shape
    p = np.pad(s, 1)

    def n(dy, dx):
        return p[1 + dy:1 + dy + H, 1 + dx:1 + dx + W]

    deg = n(-1, 0) + n(1, 0) + n(0, -1) + n(0, 1)
    for dy, dx in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
        deg += n(dy, dx) & (1 - n(dy, 0)) & (1 - n(0, dx))
    return deg * s


def skel_length(skel):
    """crack_pipeline.skeleton_length_px 와 같은 셈 (직교 1, 대각 √2)."""
    s = np.asarray(skel, bool).astype(np.uint8)
    orth = np.sum(s[:, :-1] & s[:, 1:]) + np.sum(s[:-1, :] & s[1:, :])
    diag = np.sum(s[:-1, :-1] & s[1:, 1:]) + np.sum(s[:-1, 1:] & s[1:, :-1])
    return float(orth + diag * math.sqrt(2))


class _UF:
    def __init__(self):
        self.p = {}

    def find(self, a):
        self.p.setdefault(a, a)
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def split_skeleton(skel, min_len_px=0.0, spur_px=SPUR_PX, short_px=SHORT_PX, dir_px=DIR_PX, max_turn=MAX_TURN, debug=None):
    """skel (bool, 한 덩어리의 중심선) -> (중심선 픽셀마다 조각 번호 1..K 를 단 int32 배열, K). 갈림점이 없으면 K = 1.
    조각 번호는 긴 조각부터. debug 에 list 를 주면 마디마다 (가운데, 가지 방향, 짝) 을 남긴다 (확인용)."""
    skel = np.asarray(skel, bool)
    J = skel & (degree(skel) >= 3)
    if not J.any():
        return skel.astype(np.int32), int(skel.any())
    JZ = (cv2.dilate(J.astype(np.uint8), K8) > 0) & skel  # 갈림점 둘레: 가지끼리 대각으로 붙어 한 가지가 되지 않게
    nn, NL = cv2.connectedComponents(JZ.astype(np.uint8), connectivity=8)
    nb, BL = cv2.connectedComponents((skel & ~JZ).astype(np.uint8), connectivity=8)
    by, bx = np.nonzero(BL)
    bl = BL[by, bx]
    order = np.argsort(bl, kind="stable")
    bpts = np.column_stack([by, bx])[order]
    bstart = np.r_[0, np.cumsum(np.bincount(bl, minlength=nb))]
    ny, nx = np.nonzero(NL)
    nl = NL[ny, nx]
    norder = np.argsort(nl, kind="stable")
    npts = np.column_stack([ny, nx])[norder]
    nstart = np.r_[0, np.cumsum(np.bincount(nl, minlength=nn))]
    touch = defaultdict(set)  # 가지 -> 닿은 마디들
    pN = np.pad(NL, 1)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy or dx:
                v = pN[1 + by + dy, 1 + bx + dx]
                m = v > 0
                for b, q in set(zip(bl[m].tolist(), v[m].tolist())):
                    touch[b].add(q)

    def bp(b):
        return bpts[bstart[b]:bstart[b + 1]]

    # 그래프: 가지(edge) = {br: 원래 가지들, via: 지나는 마디들, ends: [마디|None, 마디|None], len}
    edges, inc, nodes = {}, defaultdict(set), {q: [q] for q in range(1, nn)}  # nodes: 합친 마디 -> 원래 마디들
    for b in range(1, nb):
        t = sorted(touch[b])[:2]
        ends = t + [None] * (2 - len(t))
        edges[b] = {"br": [b], "via": [], "ends": ends, "len": float(len(bp(b)))}
        for k, q in enumerate(ends):
            if q is not None:
                inc[q].add((b, k))
    nid = [nb]

    def center(q):
        p = np.concatenate([npts[nstart[o]:nstart[o + 1]] for o in nodes[q]])
        return p.mean(0)

    def drop(e):
        for k, q in enumerate(edges[e]["ends"]):
            if q is not None:
                inc[q].discard((e, k))
        del edges[e]

    def join(q):
        """가지가 둘만 남은 마디 q 에서 두 가지를 한 가지로."""
        (e1, k1), (e2, k2) = sorted(inc[q])
        if e1 == e2:
            return False
        d1, d2 = edges[e1], edges[e2]
        a, b = d1["ends"][1 - k1], d2["ends"][1 - k2]
        nid[0] += 1
        e = nid[0]
        edges[e] = {"br": d1["br"] + d2["br"], "via": d1["via"] + [q] + d2["via"], "ends": [a, b],
                    "len": d1["len"] + d2["len"] + len(nodes[q])}
        drop(e1)
        drop(e2)
        for k, r in enumerate((a, b)):
            if r is not None:
                inc[r].add((e, k))
        return True

    def tidy():
        changed = True
        while changed:
            changed = False
            for e in list(edges):  # 잔가지: 한쪽 끝이 비고 짧으며, 다른 끝 마디에 가지가 셋 이상
                d = edges.get(e)
                if d is None or d["len"] >= spur_px:
                    continue
                free = [k for k in (0, 1) if d["ends"][k] is None]
                if len(free) == 1 and len(inc[d["ends"][1 - free[0]]]) >= 3:
                    drop(e)
                    changed = True
            for q in list(inc):
                if len(inc[q]) == 2 and join(q):
                    changed = True

    tidy()
    # 가까운 마디 합치기 (짧은 가지로 이어진 두 갈림점 = 한 교차)
    for e in sorted(edges, key=lambda e: edges[e]["len"]):
        d = edges.get(e)
        if d is None or d["len"] >= short_px or None in d["ends"] or d["ends"][0] == d["ends"][1]:
            continue
        a, b = d["ends"]
        if len(inc[a]) < 3 or len(inc[b]) < 3:
            continue
        drop(e)  # 이 짧은 가지의 픽셀은 아래 꼬리표 단계에서 가장 가까운 조각으로
        for f, k in list(inc[b]):
            edges[f]["ends"][k] = a
            inc[a].add((f, k))
        del inc[b]
        nodes[a] += nodes.pop(b)
    tidy()

    # 마디마다 곧게 이어지는 두 가지를 짝지음
    uf = _UF()
    for q in list(inc):
        ends = sorted(inc[q])
        if len(ends) < 3:
            continue
        c = center(q)
        vec = {}
        for e, k in ends:
            p = np.concatenate([bp(b) for b in edges[e]["br"]]).astype(float)
            dist = np.hypot(*(p - c).T)
            near = p[dist <= dir_px] if (dist <= dir_px).sum() >= 3 else p[np.argsort(dist)[:10]]
            v = near.mean(0) - c
            vec[(e, k)] = v / (np.hypot(*v) + 1e-9)
        cand = []
        for i in range(len(ends)):
            for j in range(i + 1, len(ends)):
                if ends[i][0] == ends[j][0]:
                    continue
                cosang = float(np.clip(-vec[ends[i]] @ vec[ends[j]], -1, 1))
                cand.append((math.degrees(math.acos(cosang)), ends[i], ends[j]))
        used, paired = set(), []
        for turn, a, b in sorted(cand):
            if turn > max_turn:
                break
            if a in used or b in used:
                continue
            used |= {a, b}
            uf.union(a[0], b[0])
            paired.append((a[0], b[0], round(turn, 1)))
        if debug is not None:
            debug.append({"center": c.round(1).tolist(), "nodes": list(nodes[q]),
                          "edges": {e: (round(edges[e]["len"]), vec[(e, k)].round(2).tolist()) for e, k in ends},
                          "paired": paired})
    groups = defaultdict(list)
    for e in edges:
        groups[uf.find(e)].append(e)
    pieces = list(groups.values())
    plen = [sum(edges[e]["len"] for e in g) for g in pieces]

    # 짧은 조각은 닿은 마디의 가장 긴 조각에 붙임
    if min_len_px > 0 and len(pieces) > 1:
        owner = {e: i for i, g in enumerate(pieces) for e in g}
        for i in sorted(range(len(pieces)), key=lambda i: plen[i]):
            if plen[i] >= min_len_px or not pieces[i]:
                continue
            touching = {owner[f] for e in pieces[i] for q in edges[e]["ends"] if q is not None for f, _ in inc[q]} - {i}
            touching = [j for j in touching if pieces[j]]
            if not touching:
                continue
            j = max(touching, key=lambda j: plen[j])
            for e in pieces[i]:
                owner[e] = j
            pieces[j] += pieces[i]
            plen[j] += plen[i]
            pieces[i], plen[i] = [], 0.0
        keep = [i for i in range(len(pieces)) if pieces[i]]
        pieces, plen = [pieces[i] for i in keep], [plen[i] for i in keep]

    order = np.argsort(plen)[::-1]
    lab = np.zeros(skel.shape, np.int32)
    for rank, i in enumerate(order, 1):
        for e in pieces[i]:
            for b in edges[e]["br"]:
                p = bp(b)
                lab[p[:, 0], p[:, 1]] = rank
            for q in edges[e]["via"]:
                for o in nodes[q]:
                    p = npts[nstart[o]:nstart[o + 1]]
                    lab[p[:, 0], p[:, 1]] = rank
    rest = skel & (lab == 0)  # 지운 잔가지·끝 마디: 가장 가까운 조각
    if rest.any() and (lab > 0).any():
        from scipy.spatial import cKDTree
        ly, lx = np.nonzero(lab)
        ry, rx = np.nonzero(rest)
        lab[ry, rx] = lab[ly, lx][cKDTree(np.column_stack([ly, lx])).query(np.column_stack([ry, rx]))[1]]
    return lab, len(pieces)


def assign(sub, skel, lab, K, min_len_px=0.0):
    """덩어리 픽셀 sub 와 중심선 skel 을 가장 가까운 조각 중심선(lab)의 조각으로 나눔.
    -> [(조각 픽셀, 조각 중심선, ox, oy), ...] 조각마다 자기 상자로 자른 배열과 덩어리 상자 안에서의 왼쪽 위.
    중심선 길이가 min_len_px 보다 짧아진 조각(끊긴 곳이 많은 조각)은 가장 가까운 다른 조각에 붙인다."""
    from scipy.spatial import cKDTree
    sy, sx = np.nonzero(sub)
    for _ in range(K):
        ly, lx = np.nonzero(lab)
        own = lab[ly, lx][cKDTree(np.column_stack([ly, lx])).query(np.column_stack([sy, sx]))[1]]
        order = np.argsort(own, kind="stable")
        o, ys, xs = own[order], sy[order], sx[order]
        sk = skel[ys, xs]
        bounds = np.searchsorted(o, np.arange(1, K + 2))
        out, short = [], None
        for k in range(1, K + 1):
            a, b = bounds[k - 1], bounds[k]
            if a == b:
                continue
            py, px, pk = ys[a:b], xs[a:b], sk[a:b]
            y0, x0 = int(py.min()), int(px.min())
            psub = np.zeros((int(py.max()) - y0 + 1, int(px.max()) - x0 + 1), bool)
            psub[py - y0, px - x0] = True
            pskel = np.zeros_like(psub)
            pskel[py[pk] - y0, px[pk] - x0] = True
            if K > 1 and short is None and skel_length(pskel) < min_len_px:
                short = k
            out.append((psub, pskel, x0, y0))
        if short is None or len(out) <= 1:
            return out
        oy, ox = np.nonzero(lab == short)  # 짧은 조각의 중심선 -> 가장 가까운 다른 조각 번호
        ly, lx = np.nonzero((lab > 0) & (lab != short))
        lab = lab.copy()
        lab[oy, ox] = lab[ly, lx][cKDTree(np.column_stack([ly, lx])).query(np.column_stack([oy, ox]))[1]]
    return out
