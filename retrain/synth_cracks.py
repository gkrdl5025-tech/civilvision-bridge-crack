"""
합성 균열 (2026-11-10 실험): 실제 콘크리트 타일(사람이 '균열 아님'으로 판정한 학습용 타일 - 거푸집 이음·모서리·얼룩이 찍힌
어려운 배경)에 폭·경로를 아는 가짜 균열을 그려 넣어 탐지 모델 학습 데이터를 늘린다. 사람 판정은 늘지 않으므로
효과는 반드시 사람이 판정한 시험 타일로만 잰다 (loop.py evaluate).

균열 모양 (실제 후천교 균열에서 본 특징):
- 중심선: 한 방향을 유지하면서 굽이치는 길(방향 유지 + 무작위 흔들림 + 가끔 꺾임), 골재 경계를 따라 잘게 지그재그,
  35 % 는 곁가지
- 폭: 0.12~2.2 px 로그 균등(후천교 1픽셀 0.5~1.1 mm 기준 약 0.06~2.4 mm, 실제 가는 균열처럼 대부분 1픽셀보다 가늚), 길이 방향으로 천천히 변하고 양 끝이 가늘어짐
- 밝기(빛의 양, 감마를 푼 값): 균열 속 = 주변 x rho(0.1~0.5), 렌즈 흐림 0.5~0.9 px, 60 % 는 둘레에 옅은 얼룩 띠
  (2~6 px, 1~4 % 어두움 - crack_width 시험에서 본 실제 균열의 띠), JPEG 85~95
- 라벨 마스크: 중심선 3 px 띠 + 균열이 30 % 넘게 덮은 픽셀 (실제 학습 라벨인 탐지 마스크 폭과 비슷하게)
"""
import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d

_x = np.arange(256) / 255.0
LIN = np.where(_x <= 0.04045, _x / 12.92, ((_x + 0.055) / 1.055) ** 2.4).astype(np.float32)
_t = np.linspace(0, 1, 4096)
SRGB = (np.clip(np.where(_t <= 0.0031308, _t * 12.92, 1.055 * _t ** (1 / 2.4) - 0.055), 0, 1) * 255 + 0.5).astype(np.uint8)


def _walk(rng, p0, th0, length, step=2.0):
    """한 방향을 유지하며 굽이치는 길 (방향이 th0 쪽으로 되돌아오는 무작위 걸음)."""
    th, p, pts = th0, np.array(p0, float), [np.array(p0, float)]
    for _ in range(max(2, int(length / step))):
        th += -0.08 * (th - th0) + rng.normal(0, 0.12)
        if rng.random() < 0.02:
            th += rng.normal(0, 0.5)
        p = p + step * np.array([np.cos(th), np.sin(th)])
        pts.append(p.copy())
    pts = np.array(pts)
    t = np.gradient(pts, axis=0)
    n = np.column_stack([-t[:, 1], t[:, 0]]) / (np.linalg.norm(t, axis=1, keepdims=True) + 1e-9)
    jit = gaussian_filter1d(rng.normal(0, 1, len(pts)), 1.5) * rng.uniform(0.3, 1.0)  # 골재 경계를 따라 잘게
    return pts + n * jit[:, None]


def make_crack(rng, size=640):
    """[(점들 (N,2), 점마다 폭 px)] - 본 균열 + 곁가지."""
    c = rng.uniform(0.2, 0.8, 2) * size
    th0 = rng.uniform(0, np.pi)
    L = rng.uniform(150, 900)
    a = _walk(rng, c, th0, L / 2)
    b = _walk(rng, c, th0 + np.pi, L / 2)
    pts = np.vstack([b[::-1], a[1:]])
    w0 = float(np.exp(rng.uniform(np.log(0.12), np.log(2.2))))  # 실제 가는 균열은 대부분 1픽셀보다 가늘다
    s = np.linspace(0, 1, len(pts))
    w = w0 * np.exp(0.25 * gaussian_filter1d(rng.normal(0, 1, len(pts)), 12) * 3)
    w *= np.clip(np.minimum(s, 1 - s) / 0.15, 0.3, 1.0)  # 양 끝이 가늘어짐
    out = [(pts, np.maximum(w, 0.05))]
    if rng.random() < 0.35:  # 곁가지
        k = int(rng.uniform(0.2, 0.8) * len(pts))
        t = pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)]
        th = np.arctan2(t[1], t[0]) + rng.choice([-1, 1]) * np.radians(rng.uniform(25, 70))
        bp = _walk(rng, pts[k], th, rng.uniform(0.2, 0.6) * L)
        bw = 0.6 * w[k] * np.clip(1 - np.linspace(0, 1, len(bp)) * 0.7, 0.3, 1)
        out.append((bp, np.maximum(bw, 0.05)))
    return out


def coverage(cracks, H, W, ss=8, step=0.02, k=6):
    """균열이 픽셀마다 덮는 넓이 비율 (정확히): 픽셀을 ss x ss 칸으로 나눠 칸마다 한 점(칸 안 무작위 - 격자와 선 방향이
    맞을 때 생기는 계단 오차를 없앰, 고정 난수라 늘 같은 그림)을 찍고, 어느 균열 중심선에서든 그 자리 폭/2 안에 드는 비율.
    중심선은 step px 간격으로 촘촘히 보간(폭도 같이). 픽셀 (x, y) 는 [x-0.5, x+0.5] x [y-0.5, y+0.5].
    (11/10 까지 쓰던 cv2 굵은 선은 실제 폭이 방향·굵기에 따라 0.6~1.8배로 그려져서 폭 검증에 못 씀 - 바꿈)"""
    from scipy.spatial import cKDTree
    dense, wd = [], []
    for pts, w in cracks:
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        s = np.r_[0.0, np.cumsum(seg)]
        t = np.arange(0.0, s[-1] + 1e-9, step)
        dense.append(np.column_stack([np.interp(t, s, pts[:, 0]), np.interp(t, s, pts[:, 1])]))
        wd.append(np.interp(t, s, w))
    dense, wd = np.vstack(dense), np.concatenate(wd)
    cand = np.zeros((H, W), np.uint8)
    r = int(np.ceil(float(wd.max()) / 2 + 1.5))
    for pts, _ in cracks:
        cv2.polylines(cand, [np.round(pts).astype(np.int32).reshape(-1, 1, 2)], False, 1, 2 * r + 1, cv2.LINE_8)
    ys, xs = np.nonzero(cand)
    jr = np.random.default_rng(12345)
    gx, gy = np.meshgrid(np.arange(ss), np.arange(ss))
    sx = (xs[:, None] + (gx.ravel()[None] + jr.random((len(xs), ss * ss))) / ss - 0.5).ravel()
    sy = (ys[:, None] + (gy.ravel()[None] + jr.random((len(xs), ss * ss))) / ss - 0.5).ravel()
    d, i = cKDTree(dense).query(np.column_stack([sx, sy]), k=min(k, len(dense)))
    d, i = d.reshape(len(sx), -1), i.reshape(len(sx), -1)
    inside = (d <= wd[i] / 2).any(1).reshape(len(xs), ss * ss).mean(1)
    cov = np.zeros((H, W), np.float32)
    cov[ys, xs] = inside
    return cov


def render(bg_bgr, cracks, rng, ss=8, rho=None, psf=None, halo=None, jpeg=None):
    """배경 위에 균열을 빛의 양(선형)으로 그림 -> (BGR 영상, 라벨 마스크 bool).
    라벨은 보이는 부분만: 검은 선으로 친 폭 w x (1 - rho) 가 0.08 px 이상인 구간 (그보다 옅으면 사람 눈에도 안 보임).
    rho(균열 속 밝기 비), psf(렌즈 흐림 px), halo(0 = 없음, (흐림 px, 어두운 정도)), jpeg(품질)를 주면 그 값으로 그림
    (폭 측정 검증용, tests/width_validation.py). 안 주면 무작위 (학습용).
    균열 넓이는 coverage() 로 정확히 계산 (2026-11-10 05시부터. 그 전 합성 학습 실험(03:10)의 균열은 cv2 굵은 선이라
    정해진 폭의 0.6~1.8배로 그려졌음 - 어둡기는 그려진 그림으로 실제 균열과 맞춰 봤으므로 실험 결론에는 영향 적음)."""
    H, W = bg_bgr.shape[:2]
    rho = rng.uniform(0.1, 0.5) if rho is None else float(rho)
    cl = np.zeros((H, W), np.uint8)
    for pts, w in cracks:
        vis = w * (1 - rho) >= 0.08
        for i in range(len(pts) - 1):
            if vis[i] and vis[i + 1]:
                cv2.line(cl, tuple(np.round(pts[i]).astype(int)), tuple(np.round(pts[i + 1]).astype(int)), 1, 1, cv2.LINE_8)
    cov = coverage(cracks, H, W, ss)
    covb = cv2.GaussianBlur(cov, (0, 0), rng.uniform(0.5, 0.9) if psf is None else float(psf))
    fac = 1 - (1 - rho) * np.clip(covb, 0, 1)
    if halo is None:
        halo = (rng.uniform(2, 6), rng.uniform(0.01, 0.04)) if rng.random() < 0.6 else 0
    if halo:  # 둘레의 옅은 얼룩 띠
        hb = cv2.GaussianBlur(np.clip(cov * 4, 0, 1), (0, 0), float(halo[0]))
        fac *= 1 - float(halo[1]) * hb / max(float(hb.max()), 1e-6)
    lin = LIN[bg_bgr] * fac[..., None]
    out = SRGB[np.clip((lin * 4095).astype(int), 0, 4095)]
    q = int(rng.uniform(85, 95)) if jpeg is None else int(jpeg)
    out = cv2.imdecode(cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, q])[1], cv2.IMREAD_COLOR)
    mask = (cv2.dilate(cl, np.ones((3, 3), np.uint8)) > 0) | ((cov > 0.3) & (cv2.dilate(cl, np.ones((9, 9), np.uint8)) > 0))
    return out, mask


def synth_tile(bg_bgr, rng):
    """배경 하나에 균열 1~2개."""
    cracks = make_crack(rng, bg_bgr.shape[0])
    if rng.random() < 0.3:
        cracks += make_crack(rng, bg_bgr.shape[0])
    return render(bg_bgr, cracks, rng)


def is_concrete_bg(bgr):
    """배경으로 쓸 만한 콘크리트 타일인가: 채도 낮고 너무 밝거나 어둡지 않음 (하늘·수풀 제외)."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return float(hsv[..., 1].mean()) < 40 and 50 < float(hsv[..., 2].mean()) < 210 and float(np.percentile(hsv[..., 2], 99)) < 250
