"""
2단계 검증기: YOLO 가 낸 균열 후보마다 '진짜 균열일 확률'(0~1)을 매긴다.

특징 = 후보 주변 크롭의 YOLO(기존 exp-6) 임베딩 256개 + 형상·표면 특징 11개 -> L2 로지스틱 회귀.
  - 크롭: 후보 마스크 주변만 밝게, 나머지는 어둡게(0.35배) -> 어떤 후보를 묻는지 모델에 알려 줌
  - 확률 < t_lo : 균열 아님으로 제외 (학습 때 진짜 균열의 97%가 남도록 정함)
  - 확률 >= t_hi: '균열', 그 사이: '검토필요'
학습은 retrain/loop.py train, 사용은 crack_pipeline.py 가 한다. 외부 라이브러리 없이 numpy 로만 계산.
"""
import json
import math
from pathlib import Path

import cv2
import numpy as np

GEOM = ["log_len", "axis_dev", "linearity", "tortuosity", "w_max_px", "w_ratio", "fill",
        "dark_ratio", "sat", "val", "clutter", "dev_line", "dev_local"]  # 뒤 2개는 11/7 추가 (옛 검증기는 앞 11개만 씀)


# ---------------------------------------------------------------- 특징
def wiggle(sk, win=41):
    """중심선이 옆으로 흔들리는 정도 (px, log1p): 직선에서 벗어난 정도, 짧은 굽이(이동 평균에서 벗어난 정도).
    균열은 한 방향으로 나가며 잘게 굽고, 모서리·시공 이음·거푸집 자국은 자로 그은 듯 곧다 (검수 자료에서 곧은 선 70 %가 아님)."""
    P = np.asarray(sk, float)
    if len(P) < 15:
        return 0.0, 0.0
    c = P - P.mean(0)
    vec = np.linalg.eigh(np.cov(c.T))[1]
    along, side = c @ vec[:, -1], c @ vec[:, 0]
    dev_line = float(np.sqrt((side ** 2).mean()))
    s = side[np.argsort(along)]
    if len(s) > win:
        smooth = np.convolve(np.pad(s, (win // 2, win // 2), mode="edge"), np.ones(win) / win, mode="valid")
        dev_local = float(np.sqrt(((s - smooth) ** 2).mean()))
    else:
        dev_local = dev_line
    return math.log1p(dev_line), math.log1p(dev_local)


def geom_features(c, gsd_mm):
    """crack_pipeline.measure() 결과 한 개 -> 형상·표면 특징 (단위는 픽셀)."""
    sk = np.asarray(c["skeleton_px"], float)
    if len(sk) > 2:
        ctr = sk - sk.mean(0)
        ev, evec = np.linalg.eigh(np.cov(ctr.T))
        linearity = ev[-1] / (ev.sum() + 1e-9)
        extent = np.ptp(ctr @ evec[:, -1])
    else:
        linearity, extent = 1.0, 1.0
    ang = float(c["angle_deg"])
    surf = c.get("surface") or [0.0, 0.0, 0.0]
    w_max = c["width_max_mm"] / gsd_mm
    return [math.log(max(c["length_px"], 1.0)), min(abs(ang), abs(ang - 90)), linearity,
            c["length_px"] / max(extent, 1.0), w_max, c["width_max_mm"] / max(c["width_avg_mm"], 1e-6),
            c["area_px"] / max(c["length_px"], 1.0), c["dark_ratio"], surf[0], surf[1], surf[2], *wiggle(sk)]


def crop(img, mask, bbox, cap=352, dim=0.35):
    """후보 하나를 묻는 크롭. mask 는 사진(또는 타일) 전체 마스크, 후보 = bbox 안의 마스크."""
    H, W = img.shape[:2]
    x, y, w, h = bbox
    cx, cy = x + w // 2, y + h // 2
    s = min(max(w, h, 128) // 2 + 32, cap)
    X0, Y0, X1, Y1 = max(cx - s, 0), max(cy - s, 0), min(cx + s, W), min(cy + s, H)
    out = img[Y0:Y1, X0:X1].copy()
    t = np.zeros((Y1 - Y0, X1 - X0), np.uint8)
    bx0, by0, bx1, by1 = max(x, X0), max(y, Y0), min(x + w, X1), min(y + h, Y1)
    if bx1 > bx0 and by1 > by0:
        t[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0] = mask[by0:by1, bx0:bx1] > 0
    near = cv2.dilate(t, np.ones((41, 41), np.uint8)) > 0
    out[~near] = (out[~near] * dim).astype(np.uint8)
    return out


def square(crops, imgsz=320):
    """크롭마다 imgsz 정사각형으로 레터박스 (Ultralytics LetterBox auto=False, 회색 114 여백 - 섞인 묶음에서 쓰던 것과 같음).
    11/11: Ultralytics 예측은 한 묶음의 그림 크기가 모두 같으면 정사각형 대신 최소 여백(auto, 직사각형)으로 맞춘다.
    학습(loop.tile_features)은 크롭을 한꺼번에 16개씩 넣어 거의 늘 섞인 묶음(정사각형)인데, 평가(타일마다)·실제 분석(사진마다)은
    후보가 1개뿐이거나 마지막 묶음 크롭 모양이 같으면 직사각형이라, 사진 가장자리에서 잘린(정사각형 아닌) 크롭은 같은 크롭이
    묶음에 따라 다른 점수를 받았다 (시험: 0.087 -> 0.021, 시험 타일 347장 중 크롭 49개가 직사각형 여백이었으나 판정은 그대로).
    미리 정사각형으로 맞춰 넘기면 묶음과 상관없이 늘 같은 입력이고, 섞인 묶음의 예전 입력과 똑같다 (임베딩 차 0)."""
    from ultralytics.data.augment import LetterBox
    lb = LetterBox((imgsz, imgsz), auto=False, stride=32)
    return [c if c.shape[:2] == (imgsz, imgsz) else lb(image=c) for c in crops]


def embed(model, crops, imgsz=320, batch=16, device=None):
    crops = square(crops, imgsz)  # 묶음 구성과 상관없이 같은 점수 (square 참고)
    E = []
    for i in range(0, len(crops), batch):
        kw = {"device": device} if device is not None else {}
        E += [e.cpu().numpy().ravel() for e in model.embed(crops[i:i + batch], imgsz=imgsz, verbose=False, **kw)]
    return np.array(E, np.float32).reshape(len(crops), -1)


# ---------------------------------------------------------------- 로지스틱 회귀
def fit_logreg(X, y, lam, iters=3000, lr=0.1):
    mu, sd = X.mean(0), X.std(0) + 1e-6
    A = np.hstack([(X - mu) / sd, np.ones((len(X), 1))])
    w = np.zeros(A.shape[1])
    n = len(y)
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(A @ w, -30, 30)))
        g = A.T @ (p - y) / n + lam / n * np.r_[w[:-1], 0]
        w -= lr * g
    return mu, sd, w


def predict(X, mu, sd, w):
    A = np.hstack([(X - mu) / sd, np.ones((len(X), 1))])
    return 1 / (1 + np.exp(-np.clip(A @ w, -30, 30)))


def cv_predict(X, y, lam, folds=5, seed=0):
    idx = np.random.default_rng(seed).permutation(len(y))
    pred = np.zeros(len(y))
    for te in np.array_split(idx, folds):
        tr = np.setdiff1d(idx, te)
        pred[te] = predict(X[te], *fit_logreg(X[tr], y[tr], lam))
    return pred


def auc(s, y):
    s, y = np.asarray(s, float), np.asarray(y)
    n1, n0 = int(y.sum()), int(len(y) - y.sum())
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = np.argsort(np.argsort(s)) + 1
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def train(X, y, keep_recall=0.97, hi_fpr=0.10, lams=(10.0, 50.0, 200.0)):
    """정규화 세기는 5-겹 CV AUC 로 고르고, 임계값은 CV 예측으로 정한다."""
    best = None
    for lam in lams:
        a = np.mean([auc(cv_predict(X, y, lam, seed=s), y) for s in range(3)])
        if best is None or a > best[1]:
            best = (lam, a)
    lam, cv_auc = best
    p = cv_predict(X, y, lam)
    t_lo = float(np.quantile(p[y == 1], 1 - keep_recall))
    t_hi = max(float(np.quantile(p[y == 0], 1 - hi_fpr)), t_lo)
    mu, sd, w = fit_logreg(X, y, lam)
    return {"lam": lam, "cv_auc": round(float(cv_auc), 3), "t_lo": round(t_lo, 4), "t_hi": round(t_hi, 4),
            "mu": mu.tolist(), "sd": sd.tolist(), "w": w.tolist()}


# ---------------------------------------------------------------- 사용
class Verifier:
    def __init__(self, path, device=None):
        from ultralytics import YOLO
        self.path = Path(path)
        d = json.load(open(self.path, encoding="utf-8"))
        self.d = d
        self.model = YOLO(str((self.path.parent / d["embed_model"]).resolve()))
        self.device = device
        self.mu, self.sd, self.w = (np.array(d[k]) for k in ("mu", "sd", "w"))
        self.t_lo, self.t_hi = d["t_lo"], d["t_hi"]

    def features(self, img, mask, cracks, gsd_mm):
        crops = [crop(img, mask, c["bbox"], self.d["cap"], self.d["dim"]) for c in cracks]
        E = embed(self.model, crops, self.d["imgsz"], device=self.device)
        G = np.array([geom_features(c, gsd_mm) for c in cracks], np.float32)
        n_geom = sum(not f.startswith("emb") for f in self.d.get("features", GEOM[:11]))  # 이 검증기가 배운 형상 특징 수
        return np.hstack([E, G[:, :n_geom]])

    def score(self, img, mask, cracks, gsd_mm):
        if not cracks:
            return np.zeros(0)
        return predict(self.features(img, mask, cracks, gsd_mm), self.mu, self.sd, self.w)
