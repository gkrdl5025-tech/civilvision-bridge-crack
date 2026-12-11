"""
밝기 기반 균열 폭 추정 (픽셀보다 가는 폭까지, 2026-11-10)

지금 폭(crack_pipeline.measure 의 width_max_mm)은 '어두운 픽셀 수'라서 1픽셀(P2 0.47~0.58 mm, S1 0.50 mm - 전체 사진 결과 report.json pixel_mm; 예전 일부 사진 S1 은 1.07 mm)보다 작게 나올 수 없다.
카메라 픽셀은 그 칸에 들어온 빛의 평균이므로, 0.3 mm 균열이 0.5 mm 픽셀을 지나가면 그 픽셀은 균열이 차지한 비율만큼만
어두워진다. 그래서 균열을 가로지르는 밝기 단면에서 '주변보다 어두운 양'을 모두 더하면 (흐림·샤픈·픽셀 크기와 상관없이 보존되는 양)

    어두운 양(픽셀·밝기) = 폭(픽셀) x (주변 밝기 - 균열 속 밝기)

이고, 폭 = 어두운 양 / (주변 밝기 x (1 - RHO)), RHO = 균열 속 밝기 / 주변 밝기.
- 밝기는 JPEG 감마를 풀어 빛의 양(선형)으로 바꿔서 계산한다 (감마 값으로 더하면 틀림).
- 단면 창은 실제 길이로 균열 중심 ±A_MM(2 mm), 그 바깥 2.5 mm 띠가 배경. 균열 둘레에는 폭 5 mm 안팎의 옅게 어두운 띠
  (물때·오염)가 있어서 창을 픽셀 수로 정하면 사진 해상도에 따라 그 띠가 들어가는 양이 달라진다 -> 창은 mm 로 정한다.
  탐지 단계는 실제 픽셀 크기를 모르므로(촬영거리는 3D 단계에서 나옴) 창 크기 여러 개의 값(width_curve)을 저장하고,
  3D 단계가 사진마다 실제 픽셀 크기로 창을 골라 mm 로 바꾼다 (est_mm).
- 창 크기 주의: 실제 균열은 둘레 얼룩 때문에 창을 넓힐수록 폭이 커진다 (P2 확인 균열 중앙값 ±1/1.5/2/3 mm ->
  0.13/0.20/0.25/0.34 mm). ±2 mm 는 S1 해상도까지 같은 기준으로 잴 수 있는 가장 작은 창 - 실제 입 폭보다 크게(안전 쪽)
  나올 수 있고, 근접 사진·균열폭 게이지와 비교해 A_MM 을 정해야 한다.
- RHO 0.25: 가장 넓은 확인 균열 7개(5 px 이상, 속이 보임)에서 균열 속 밝기가 주변의 0.26 (중앙값), 픽셀 폭과 맞추면 0.24.
  가는 균열은 보통 속이 더 어두워서(RHO 가 더 작아서) 실제 폭은 이 추정보다 약간 작다 -> 추정은 안전한 쪽(크게)으로 나온다.
- 균열 하나의 폭 = 단면 지점 값들의 중앙값, 최대 폭 = 중심선을 따라 10 mm 안 평균의 상위 90 % 에서 잡음 몫을 뺀 값
  (잡음 몫 = 같은 측정을 균열 옆 맨 콘크리트에서 했을 때의 상위 90 % - 중앙값).

시험 (11/10, retrain/data 의 사람이 '균열'로 확인한 타일 625개 + 합성 균열; 스크립트 %TEMP%\\claude_crit_test\\width_*.py):
- 해상도를 2배 낮춘 사진(P2 0.51 -> 1.02 mm/px, S1 수준)에서 다시 재도 같은 폭: 차이 중앙값 +0.001 mm (지금 방식은 +0.46 mm)
- 같은 균열을 거리가 다른 여러 사진에서 잰 폭이 픽셀 크기를 따라가는 정도(기울기, 1 = 픽셀 크기일 뿐):
  지금 방식 +0.93~0.97, 밝기 기반 +0.03 (P2) / +0.22 (S1). 사진 한 장 값은 ±25~30 % 흩어져 여러 사진의 중앙값을 쓴다.
- 실제 콘크리트 면 사진(검수에서 '아님' 타일 30장)에 폭을 아는 균열을 1/16 px 정밀도로 그려 넣고(렌즈 흐림, JPEG 포함) 잰 값
  (중앙값, 균열 속 밝기가 가정과 같을 때): P2 픽셀 0.51 mm 에서 0.11/0.21/0.31/0.51/1.03 mm -> 0.10/0.21/0.30/0.50/1.02,
  S1 수준 1.07 mm 에서 0.23/0.35/0.52/1.02 -> 0.24/0.35/0.52/0.99 (한 장 값 10~90 % 범위 ±0.04~0.06 mm).
  지금 방식은 0.5 mm 이하를 모두 0.53~0.67 mm (S1 수준 1.17~1.19 mm)로 잼. 균열 속 밝기가 가정(0.25)과 다르면
  (0.10 / 0.40) 추정이 +20 % / -20 % 안팎 어긋남 -> 확정 폭은 근접 촬영·균열폭 게이지로.
"""
import numpy as np

A_MM = 2.0                  # 단면 창 반폭 (mm)
BG_RATIO = 1.25             # 배경 띠 폭 = 창 반폭 x 1.25 (2.5 mm)
RHO = 0.25                  # 균열 속 밝기 / 주변 밝기 (넓은 균열에서 보정)
A_LIST = (1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0)  # 탐지 단계에서 미리 재 두는 창 반폭 (px)
SMOOTH = 5.0               # 최대폭: 중심선을 따라 창 반폭 x 5 (= 10 mm) 안을 평균

WIDTH_BINS = [(0.1, "<0.1"), (0.2, "0.1~0.2"), (0.3, "0.2~0.3"), (0.5, "0.3~0.5"), (1.0, "0.5~1.0"), (1e9, ">=1.0")]


def width_class(mm):
    for lim, name in WIDTH_BINS:
        if mm < lim:
            return name
    return WIDTH_BINS[-1][1]


def best_width(c):
    """보고용 최대폭: 추정 최대폭(밝기 기반)이 있으면 그것, 없으면(11/10 이전 결과) 픽셀 폭."""
    v = c.get("width_est_max_mm")
    return v if v is not None else c.get("width_max_mm", 0.0)


# sRGB -> 선형 빛의 양 (0~1)
_x = np.arange(256) / 255.0
LIN_LUT = np.where(_x <= 0.04045, _x / 12.92, ((_x + 0.055) / 1.055) ** 2.4).astype(np.float32)


def linear_gray(gray_u8):
    """8비트 회색(감마) 영상 -> 선형 밝기 float32."""
    return LIN_LUT[gray_u8]


def directions(skel_xy, idx, r=5.0, k=11):
    """중심선 점들 중 idx 지점의 접선 방향 (r px 안 가까운 점 k개까지의 주성분). 점이 3개 미만이면 nan. 한꺼번에 계산."""
    from scipy.spatial import cKDTree
    P = np.asarray(skel_xy, float)
    idx = np.asarray(idx, int)
    k = min(k, len(P))
    d, nb = cKDTree(P).query(P[idx], k=k, distance_upper_bound=r)
    d, nb = d.reshape(len(idx), k), nb.reshape(len(idx), k)
    ok = np.isfinite(d)
    Q = P[np.where(ok, nb, 0)]
    wt = ok.astype(float)[..., None]
    cnt = wt.sum(1)
    mu = (Q * wt).sum(1) / np.maximum(cnt, 1)
    D = (Q - mu[:, None]) * wt
    C = np.einsum("nki,nkj->nij", D, D)
    ev, evec = np.linalg.eigh(C)
    T = evec[:, :, -1]
    T[cnt[:, 0] < 3] = np.nan
    return T


def _profiles(lin, skel_xy, L, step=0.5, max_pts=300, every=2):
    """중심선 지점들에서 균열에 수직인 밝기 단면 (지점 수 x 단면 칸). 돌려주는 값: (지점 좌표, s, 단면)."""
    import cv2
    P = np.asarray(skel_xy, float)
    if len(P) < 3:
        return None, None, None
    idx = np.arange(0, len(P), every)
    if len(idx) > max_pts:
        idx = idx[np.linspace(0, len(idx) - 1, max_pts).astype(int)]
    T = directions(P, idx)
    ok = np.isfinite(T[:, 0])
    if not ok.any():
        return None, None, None
    pts, T = P[idx][ok], T[ok]
    N = np.column_stack([-T[:, 1], T[:, 0]])
    s = np.arange(-L, L + 1e-6, step, dtype=np.float32)
    mx = (pts[:, 0:1] + s[None] * N[:, 0:1]).astype(np.float32)
    my = (pts[:, 1:2] + s[None] * N[:, 1:2]).astype(np.float32)
    return pts, s, cv2.remap(np.ascontiguousarray(lin), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def _deficit(s, prof, a, bg, step=0.5, asym_max=0.35):
    """창 반폭 a 안의 '어두운 양' / 주변 밝기 = 검은 선으로 쳤을 때의 폭(px). 양옆 배경 밝기 차가 크면(모서리·단차·그림자 경계) 버림."""
    left, right, mid = (s < -a) & (s >= -a - bg), (s > a) & (s <= a + bg), np.abs(s) <= a
    if left.sum() < 2 or right.sum() < 2:
        return np.zeros(0, bool), np.zeros(0)
    bl, br = prof[:, left].mean(1), prof[:, right].mean(1)
    bm = 0.5 * (bl + br)
    base = bm[:, None] + (br - bl)[:, None] * (s[None] / (2 * a + bg))  # 양옆 배경을 잇는 직선 (밝기 기울기 보정)
    D = ((base - prof)[:, mid]).sum(1) * step
    good = (bm > 0.01) & (np.abs(br - bl) / np.maximum(bm, 1e-6) <= asym_max)
    return good, D / np.maximum(bm, 1e-6)


def profile_widths(lin, skel_xy, a=4.0, bg=6.0, step=0.5, max_pts=300, every=2, asym_max=0.35):
    """지점별 폭(px, RHO=0 기준)과 주변 밝기 - 시험용."""
    pts, s, prof = _profiles(lin, skel_xy, a + bg, step, max_pts, every)
    if prof is None:
        return np.zeros(0), np.zeros(0)
    good, w = _deficit(s, prof, a, bg, step, asym_max)
    left, right = (s < -a) & (s >= -a - bg), (s > a) & (s <= a + bg)
    bm = 0.5 * (prof[:, left].mean(1) + prof[:, right].mean(1))
    return w[good], bm[good]


def _smooth(p, w, r):
    """중심선을 따라 r px 안 지점끼리 평균 (희소 행렬로 한꺼번에)."""
    from scipy.sparse import coo_matrix
    from scipy.spatial import cKDTree
    n = len(p)
    pr = cKDTree(p).query_pairs(r, output_type="ndarray")
    i = np.concatenate([pr[:, 0], pr[:, 1], np.arange(n)])
    j = np.concatenate([pr[:, 1], pr[:, 0], np.arange(n)])
    A = coo_matrix((np.ones(len(i)), (i, j)), shape=(n, n)).tocsr()
    return (A @ w) / (A @ np.ones(n))


def width_curve(lin, skel_xy, a_list=A_LIST, min_pts=5):
    """창 반폭 a(px)마다 [a, 중앙값, 최대, 지점 수] (RHO=0, px). 값이 없으면 None.
    최대 = 중심선을 따라 SMOOTH x a (창을 2 mm 로 고르면 10 mm) 안 평균의 상위 90 % 에서, 잡음만으로 생기는 만큼(같은 측정을
    균열 옆 맨 콘크리트에서 한 값의 상위 90 % - 중앙값)을 뺀 값. 단면 한 곳 값은 ±0.3 mm 안팎으로 흩어져서 보정 없이 상위 값을
    쓰면 폭이 일정한 0.2 mm 균열도 0.35 mm 로 나온다 (11/10 합성 균열 시험; 보정 후 0.23 mm).
    탐지 단계에서 저장해 두고 3D 단계가 실제 픽셀 크기로 창을 골라 mm 로 바꾼다 (est_mm)."""
    L = max(a_list) * (3 + 2 * BG_RATIO)
    pts, s, prof = _profiles(lin, skel_xy, L)
    out = []
    for a in a_list:
        if prof is None:
            out.append([a, None, None, 0])
            continue
        bg = max(2.0, BG_RATIO * a)
        good, w = _deficit(s, prof, a, bg)
        if good.sum() < min_pts:
            out.append([a, None, None, int(good.sum())])
            continue
        wc, pc = w[good], pts[good]
        med = float(np.median(wc))
        r = SMOOTH * a
        p90 = float(np.percentile(_smooth(pc, wc, r), 90))
        off = 2 * a + bg  # 균열 창·배경 띠 바깥에 같은 크기 창 (양옆)
        nw, npn = [], []
        for sgn in (-1, 1):
            gd, w0 = _deficit(s - sgn * off, prof, a, bg)
            nw.append(w0[gd]); npn.append(pts[gd])
        nw, npn = np.concatenate(nw), np.vstack(npn)
        over = 0.0
        if len(nw) >= min_pts:
            sm0 = _smooth(npn, nw, r)
            over = max(0.0, float(np.percentile(sm0, 90) - np.median(sm0)))
        out.append([a, round(max(med, 0.0), 4), round(max(p90 - over, med, 0.0), 4), int(good.sum())])
    return out


def window_px(gsd_mm, w_pix_max=None):
    """그 사진의 창 반폭(px): 실제 ±A_MM, 최소 1.5 px, 넓은 균열은 균열이 다 들어가게."""
    return max(1.5, A_MM / gsd_mm, 0.5 * float(w_pix_max or 0) + 1.0)


def est_mm(curve, gsd_mm, w_pix_max=None):
    """width_curve + 그 사진의 픽셀 크기(mm) -> 추정 폭 mm (대표=중앙값, 최대). 재지 못했으면 (None, None)."""
    pts = [(a, m, p) for a, m, p, _ in (curve or []) if m is not None]
    if not pts or not gsd_mm:
        return None, None
    A = np.array([q[0] for q in pts], float)
    a = window_px(gsd_mm, w_pix_max)
    m = float(np.interp(a, A, [q[1] for q in pts]))
    p = float(np.interp(a, A, [q[2] for q in pts]))
    k = gsd_mm / (1.0 - RHO)
    return m * k, max(p, m) * k


def crack_width(lin, skel_xy, rho, w_pix=None, **kw):
    """시험용: 창을 px 로 직접 정해 (중앙값, 상위 90 %, 지점 수) px."""
    a = max(4.0, 0.5 * float(w_pix) + 2.5) if w_pix else 4.0
    w, _ = profile_widths(lin, skel_xy, a=a, **kw)
    if len(w) < 5:
        return None, None, int(len(w))
    w = w / (1.0 - rho)
    return float(max(np.median(w), 0.0)), float(max(np.percentile(w, 90), 0.0)), int(len(w))
