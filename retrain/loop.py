"""
재학습 루프: 검수 -> 학습 -> 평가 -> (더 나으면) 기본 모델 교체 -> 기록

  python retrain/loop.py prepare <결과폴더> [--n 300]  검수할 후보 타일 뽑기 (애매한 후보 위주 + 버린 후보 점검)
  python retrain/loop.py label [묶음이름]              검수 화면 (1=균열, 2=아님, 3=모르겠음, 4·5=아님 종류)
                                                       묶음을 안 주면 보는 순서(retrain/queue)에서 먼저 볼 묶음부터
  python retrain/loop.py train                         지금까지의 모든 판정으로 검증기·탐지 모델 학습
                                                       -> 고정 시험 타일로 평가 -> 지금 기본보다 나으면 교체
  python retrain/loop.py status                        판정 수, 지금 기본 조합, 정확도 기록

- 판정은 retrain/data/<묶음>/labels.json 에 쌓인다. 묶음마다 타일의 20%는 처음부터 '시험용'으로 정해져 학습에 쓰지 않는다.
  11/19 부터 새 묶음의 시험용은 같은 균열 무리 단위 (retrain/same_crack.py): 이미 있는 묶음의 같은 균열과 이어지면 그 split.
- 재현율 = 사람이 '균열'이라 한 것 중 프로그램이 찾은 비율, 오탐률 = '아님'이라 한 것 중 균열로 낸 비율 (시험 타일 기준).
- 학습 때 타일 안의 '판정하지 않은 다른 후보'는 주변 질감으로 지운다(인페인팅). 지우지 않으면 진짜 균열이
  배경으로 학습되어 재현율이 떨어진다 (1차 재학습에서 실제로 0.84 -> 0.68).
- 지금 기본 조합: retrain/runs/current.json (crack_pipeline.py, bridgecrack.py 가 읽음). 기록: retrain/정확도_기록.md
"""
import argparse
import json
import random
import shutil
import sys
import time
import webbrowser
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

R = Path(__file__).resolve().parent
ROOT = R.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(R))
import crack_pipeline as cp  # noqa: E402
import verifier as V  # noqa: E402

DATA, RUNS, WORK = R / "data", R / "runs", R / "work"
CUR = RUNS / "current.json"
HIST, HIST_MD, NOTES = R / "history.json", R / "정확도_기록.md", R / "notes.json"
BASE_MODEL = RUNS / "exp-6.pt"   # 원래 학습된 모델. 재학습은 늘 여기서 출발(이전 재학습의 잡음이 쌓이지 않게)
TILE = 640
SEG_MIN_LABELS = 600             # 탐지 모델(YOLO) 재학습은 학습용 판정이 이만큼 모인 뒤부터


def log(msg):
    print(f"{datetime.now():%H:%M:%S} {msg}", flush=True)


def next_round(data=DATA):
    """새 검수 묶음 번호 r<N>: 있는 묶음과 보관한 묶음(retrain/보관) 이름의 번호 중 가장 큰 것 + 1.
    예전에는 '묶음 폴더 수 + 1' 이라 묶음을 보관으로 옮기면 다음 번호가 남은 묶음과 겹쳤다 (11/11, r10 보관 때).
    loop.py prepare, draw_set.py, critical_review.py 가 같이 씀."""
    import re
    data = Path(data)
    nums = [int(m.group(1)) for d in (data, data.parent / "보관") if d.is_dir()
            for p in d.iterdir() if (m := re.match(r"r(\d+)_", p.name))]
    return 1 + max(nums, default=0)


def read_img(p):
    return cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)


def read_mask(p):
    p = Path(p)
    if not p.exists():
        return np.zeros((TILE, TILE), bool)
    return cv2.imdecode(np.fromfile(str(p), np.uint8), 0) > 127


def write_png(p, m):
    cv2.imencode(".png", m.astype(np.uint8) * 255)[1].tofile(str(p))


def jload(p, default=None):
    p = Path(p)
    return json.load(open(p, encoding="utf-8")) if p.exists() else default


def jsave(obj, p):
    json.dump(obj, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def stamp():
    return datetime.now().strftime("%Y%m%d_%H%M")


# ---------------------------------------------------------------- 판정 묶음
def load_tiles(with_label=True):
    """모든 묶음의 타일 (판정이 균열/아님인 것만, with_label=False 면 전부).
    다시 보기 타일(tiles.json 의 replaces = ['묶음/타일', ...], 11/19)이 균열/아님으로 판정되면 그 예전 타일은 뺀다 -
    예: 균열 선이 조각에 안 보이던 타일의 '아님'을 선이 보이게 다시 자른 타일로 다시 물은 경우, 예전 판정이 학습·시험에 남지 않게."""
    sets = sorted(p for p in DATA.iterdir() if (p / "tiles.json").exists())
    replaced = set()
    for d in sets:
        labels = jload(d / "labels.json", {})
        for t in jload(d / "tiles.json"):
            if t.get("replaces") and labels.get(t["id"]) in ("yes", "no"):
                replaced.update(t["replaces"])
    out = []
    for d in sets:
        labels = jload(d / "labels.json", {})
        for t in jload(d / "tiles.json"):
            lab = labels.get(t["id"])
            if with_label and (lab not in ("yes", "no") or f"{d.name}/{t['id']}" in replaced):
                continue
            out.append({**t, "set": d.name, "label": lab, "img": d / "img" / f"{t['id']}.jpg",
                        "mask": d / "mask" / f"{t['id']}.png", "other": d / "other" / f"{t['id']}.png"})
    return out


def defaults():
    a = cp.build_parser().parse_args(["x"])
    a.device = cp.pick_device("auto")
    return a


def current():
    cur = jload(CUR) or {"model": "exp-6-ft.pt", "conf": 0.1, "verifier": None}
    return {"name": "지금 기본", "model": str(RUNS / cur["model"]), "conf": float(cur["conf"]),
            "verifier": str(RUNS / cur["verifier"]) if cur.get("verifier") else None,
            "scales": cur.get("scales", [640]), "min_dark": cur.get("min_dark")}


# ---------------------------------------------------------------- 평가 (실제 분석과 같은 함수로)
def load_yolo(path, cache):
    if ("seg", str(path)) not in cache:
        from ultralytics import YOLO
        cache[("seg", str(path))] = YOLO(str(path))
    return cache[("seg", str(path))]


def detect_tile(model, img, gsd, conf, args, verifier, scales=(640,), min_dark=None, split=True):
    mask, confs = cp.multi_mask(model, img, TILE, 128, scales, conf, args.device)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    cracks = cp.measure(mask, confs, gray, gsd, args.min_len_mm / gsd, args.join_px,
                        args.bh_size, args.bh_thr, args.min_dark if min_dark is None else min_dark, split)
    kept, _ = cp.filter_cracks(img, mask, cracks, gsd, args, verifier)
    return mask, kept


def hits_target(mask, cracks, near, status=None):
    for c in cracks:
        if status and c["status"] != status:
            continue
        x, y, w, h = c["bbox"]
        if ((mask[y:y + h, x:x + w] > 0) & near[y:y + h, x:x + w]).sum() > 20:
            return True
    return False


def evaluate(cfg, tiles, args, cache):
    """시험 타일마다 그 후보 자리에 균열이 남는지. any = 균열+검토필요, sure = 균열만.
    hits = 타일 순서대로 한 글자씩 (4 x 사람 판정이 '균열' + 2 x any + sure): 같은 타일로 잰 두 조합을
    짝지어 비교할 때 씀 (boot_diff)."""
    model = load_yolo(cfg["model"], cache)
    ver = None
    if cfg.get("verifier"):
        if ("ver", cfg["verifier"]) not in cache:
            cache[("ver", cfg["verifier"])] = V.Verifier(cfg["verifier"], args.device)
        ver = cache[("ver", cfg["verifier"])]
    n = {"yes": 0, "no": 0}
    found = {"any": {"yes": 0, "no": 0}, "sure": {"yes": 0, "no": 0}}
    hits = []
    for t in tiles:
        img = read_img(t["img"])
        near = cv2.dilate(read_mask(t["mask"]).astype(np.uint8), np.ones((15, 15), np.uint8)) > 0
        mask, kept = detect_tile(model, img, t.get("gsd_mm", 0.626), cfg["conf"], args, ver,
                                 cfg.get("scales") or (640,), cfg.get("min_dark"), cfg.get("split", True))
        n[t["label"]] += 1
        h_any, h_sure = hits_target(mask, kept, near), hits_target(mask, kept, near, "균열")
        found["any"][t["label"]] += h_any
        found["sure"][t["label"]] += h_sure
        hits.append(str(4 * (t["label"] == "yes") + 2 * h_any + h_sure))
    r = {"n_yes": n["yes"], "n_no": n["no"]}
    for k in ("any", "sure"):
        r[f"recall_{k}"] = round(found[k]["yes"] / max(n["yes"], 1), 3)
        r[f"fpr_{k}"] = round(found[k]["no"] / max(n["no"], 1), 3)
    r["J"] = round(r["recall_any"] - r["fpr_any"], 3)
    r["hits"] = "".join(hits)
    return r


def _unpack(hits):
    h = np.frombuffer(hits.encode("ascii"), np.uint8) - 48
    return h >= 4, (h & 2) > 0, (h & 1) > 0


def boot_diff(base_hits, new_hits, n=4000, seed=0):
    """같은 시험 타일로 잰 두 조합의 차이(new - base)가 우연인지 (짝지은 복원추출, paired bootstrap).
    균열 타일과 아님 타일을 따로 복원추출해 n번 다시 재고, 점수 차이와 '확정' 판정 차이(sure_gain)의
    95 % 범위와 new 가 나을 확률(차이 > 0 인 비율)을 낸다. 타일 수가 다르거나 판정이 어긋나면 None."""
    yb, ab, sb = _unpack(base_hits)
    yn, an, sn = _unpack(new_hits)
    if len(yb) != len(yn) or (yb != yn).any() or yb.all() or not yb.any():
        return None
    iy, ino = np.flatnonzero(yb), np.flatnonzero(~yb)
    rng = np.random.default_rng(seed)
    ry, rn = iy[rng.integers(0, len(iy), (n, len(iy)))], ino[rng.integers(0, len(ino), (n, len(ino)))]

    def stats(a, s, ry, rn):
        return a[ry].mean(-1) - 0.5 * a[rn].mean(-1), s[ry].mean(-1) - s[rn].mean(-1)

    (ob_sc, ob_su), (on_sc, on_su) = stats(ab, sb, iy, ino), stats(an, sn, iy, ino)
    (b_sc, b_su), (n_sc, n_su) = stats(ab, sb, ry, rn), stats(an, sn, ry, rn)
    d_sc, d_su = n_sc - b_sc, n_su - b_su
    f = lambda v: round(float(v), 3)  # noqa: E731
    return {"d_score": f(on_sc - ob_sc), "score_lo": f(np.percentile(d_sc, 2.5)), "score_hi": f(np.percentile(d_sc, 97.5)),
            "p_score": f((d_sc > 0).mean()),
            "d_sure": f(on_su - ob_su), "sure_lo": f(np.percentile(d_su, 2.5)), "sure_hi": f(np.percentile(d_su, 97.5)),
            "p_sure": f((d_su > 0).mean()), "n": n}


def evaluate_draw(cfg, tiles, args, cache, near_px=10):
    """그린 타일(사람이 보이는 균열을 전부 그어 표시, retrain/draw_set.py): 모델이 후보로 올리지 않은 균열까지 들어 있어
    재현율을 정직하게 잰다. 그린 균열 길이 중 찾은 비율(전체·확정), 그린 선에서 먼 검출 길이(타일당 m)."""
    from skimage.morphology import skeletonize
    model = load_yolo(cfg["model"], cache)
    ver = None
    if cfg.get("verifier"):
        if ("ver", cfg["verifier"]) not in cache:
            cache[("ver", cfg["verifier"])] = V.Verifier(cfg["verifier"], args.device)
        ver = cache[("ver", cfg["verifier"])]
    k = np.ones((2 * near_px + 1, 2 * near_px + 1), np.uint8)
    tot = {"len": 0.0, "any": 0.0, "sure": 0.0, "fp_m": 0.0, "len_m": 0.0}
    for t in tiles:
        img, gsd = read_img(t["img"]), t.get("gsd_mm", 0.626)
        drawn = read_mask(t["mask"])
        mask, kept = detect_tile(model, img, gsd, cfg["conf"], args, ver, cfg.get("scales") or (640,), cfg.get("min_dark"))
        det = {"any": np.zeros(drawn.shape, bool), "sure": np.zeros(drawn.shape, bool)}
        for c in kept:
            x, y, w, h = c["bbox"]
            sub = mask[y:y + h, x:x + w] > 0
            det["any"][y:y + h, x:x + w] |= sub
            if c["status"] == "균열":
                det["sure"][y:y + h, x:x + w] |= sub
        sk = skeletonize(drawn) if drawn.any() else drawn
        tot["len"] += sk.sum()
        tot["len_m"] += sk.sum() * gsd / 1000
        for key in ("any", "sure"):
            tot[key] += (sk & (cv2.dilate(det[key].astype(np.uint8), k) > 0)).sum()
        far = skeletonize(det["any"]) & ~(cv2.dilate(drawn.astype(np.uint8), k) > 0) if det["any"].any() else det["any"]
        tot["fp_m"] += far.sum() * gsd / 1000
    n = max(len(tiles), 1)
    return {"draw_n": len(tiles), "draw_len_m": round(float(tot["len_m"]), 2),
            "draw_recall_any": round(float(tot["any"] / max(tot["len"], 1)), 3),
            "draw_recall_sure": round(float(tot["sure"] / max(tot["len"], 1)), 3),
            "draw_fp_m_per_tile": round(float(tot["fp_m"] / n), 3)}


# ---------------------------------------------------------------- 검증기 학습
def tile_features(tiles, args, cache):
    """판정 타일마다 '판정한 그 후보'의 크롭 + 형상 특징 (실제 분석 때 후보와 같은 방식으로 계산)."""
    emb_model = load_yolo(BASE_MODEL, cache)
    crops, G, keep = [], [], []
    for i, t in enumerate(tiles):
        img = read_img(t["img"])
        target = read_mask(t["mask"])
        if target.sum() < 10:
            continue
        m = target.astype(np.uint8)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        cr = cp.measure(m, m.astype(np.float32), gray, 1.0, 0, args.join_px, args.bh_size, args.bh_thr, 0)
        if not cr:
            continue
        c = max(cr, key=lambda c: c["length_px"])
        sk = np.array(c["skeleton_px"])
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        c["surface"] = list(cp.surface_features(hsv, cp.blackhat(gray, args.bh_size), sk[:, 0], sk[:, 1]))
        ys, xs = np.nonzero(target)
        bbox = [int(xs.min()), int(ys.min()), int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1]
        crops.append(V.crop(img, m, bbox))
        G.append(V.geom_features(c, 1.0))
        keep.append(i)
    E = V.embed(emb_model, crops, 320, device=args.device)
    return np.hstack([E, np.array(G, np.float32)]), keep


def feature_names(X):
    """검증기 특징 이름 (임베딩 emb0.. + 형상 특징 V.GEOM 전부). 검증기 파일에 꼭 넣는다: 없으면 Verifier.features 가
    옛 검증기처럼 형상 특징 앞 11개만 써서, 13개로 학습한 검증기와 열 수가 어긋난다 (11/15 교차검증이 267 vs 269 로 멈춤 -
    cv_eval 의 접힘별 검증기에 이것이 빠져 있었음, 11/7 형상 특징 2개 추가 때부터)."""
    return [f"emb{i}" for i in range(X.shape[1] - len(V.GEOM))] + V.GEOM


def train_verifier(train_tiles, args, cache, keep_recall):
    X, keep = tile_features(train_tiles, args, cache)
    y = np.array([1 if train_tiles[i]["label"] == "yes" else 0 for i in keep])
    log(f"검증기 학습: 후보 {len(y)}개 (균열 {y.sum()}, 아님 {len(y) - y.sum()})")
    d = V.train(X, y, keep_recall=keep_recall)
    d.update({"embed_model": BASE_MODEL.name, "imgsz": 320, "cap": 352, "dim": 0.35, "features": feature_names(X),
              "n_yes": int(y.sum()), "n_no": int(len(y) - y.sum()), "made": f"{datetime.now():%Y-%m-%d %H:%M}"})
    path = RUNS / f"verifier_{stamp()}.json"
    jsave(d, path)
    log(f"검증기 CV AUC {d['cv_auc']} (0.5=무작위, 1=완벽), 제외 기준 p<{d['t_lo']}, 확정 기준 p>={d['t_hi']} -> {path.name}")
    return path, d


# ---------------------------------------------------------------- 탐지 모델 재학습
def polygons(mask, min_area=20, eps=1.0):
    h, w = mask.shape
    cs, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = []
    for c in cs:
        if cv2.contourArea(c) < min_area:
            continue
        c = cv2.approxPolyDP(c, eps, True).reshape(-1, 2)
        if len(c) >= 3:
            out.append(" ".join(f"{x / w:.5f} {y / h:.5f}" for x, y in c))
    return out


def build_dataset(train_tiles, out, yes_copies=2, inner_val=0.15, seed=0):
    """판정한 후보만 라벨로: 균열 -> 폴리곤, 아님 -> 배경. 판정 안 한 다른 후보는 인페인팅으로 지움.
    균열 타일은 yes_copies 배로 넣어 '아님'이 많아 보수적으로 변하는 것을 막음.
    학습 중 최적 시점 고르기는 학습 타일 일부(inner_val)로 한다 (시험 타일은 끝까지 안 봄)."""
    if out.exists():
        shutil.rmtree(out)
    for s in ("train", "val"):
        (out / "images" / s).mkdir(parents=True)
        (out / "labels" / s).mkdir(parents=True)
    rnd = random.Random(seed)
    stats = {"train": [0, 0], "val": [0, 0]}
    for t in train_tiles:
        img = read_img(t["img"])
        other = read_mask(t["other"])
        if other.any():
            img = cv2.inpaint(img, cv2.dilate(other.astype(np.uint8), np.ones((7, 7), np.uint8)) * 255, 5,
                              cv2.INPAINT_TELEA)
        lines = [f"0 {p}" for p in polygons(read_mask(t["mask"]))] if t["label"] == "yes" else []
        s = "val" if rnd.random() < inner_val else "train"
        copies = yes_copies if (t["label"] == "yes" and s == "train") else 1
        for k in range(copies):
            stem = f"{t['set']}_{t['id']}_{k}"
            cp.imwrite(out / "images" / s / f"{stem}.jpg", img, quality=95)
            (out / "labels" / s / f"{stem}.txt").write_text("\n".join(lines))
        stats[s][0 if t["label"] == "yes" else 1] += 1
    (out / "data.yaml").write_text("train: images/train\nval: images/val\nnames:\n  0: crack\n", encoding="utf-8")
    log(f"탐지 모델 학습 데이터: 학습 균열/아님 {stats['train']} (균열은 {yes_copies}배), 중간점검 {stats['val']}")
    return out / "data.yaml"


def train_segmenter(train_tiles, args, epochs):
    data = build_dataset(train_tiles, WORK / "dataset")
    from ultralytics import YOLO
    name = f"seg_{stamp()}"
    YOLO(str(BASE_MODEL)).train(
        data=str(data), epochs=epochs, imgsz=640, batch=8, lr0=0.001, freeze=10, optimizer="AdamW",
        device=args.device, project=str((WORK / "train").resolve()), name=name, exist_ok=True,
        plots=False, workers=0, verbose=False, seed=0)
    dst = RUNS / f"{name}.pt"
    shutil.copy(WORK / "train" / name / "weights" / "best.pt", dst)
    log(f"탐지 모델 재학습 완료 -> {dst.name}")
    return dst


# ---------------------------------------------------------------- 기록
def write_history_md(hist):
    lines = ["# 정확도 기록", "",
             "- **재현율**: 전문가가 '균열'이라 한 것 중 프로그램이 찾은 비율 (높을수록 좋음)",
             "- **오탐률**: 전문가가 '아님'이라 한 것 중 프로그램이 균열로 낸 비율 (낮을수록 좋음)",
             "- '전체' = 균열+검토필요로 표시된 것, '확정' = '균열'로 표시된 것만",
             "- **점수** = 재현율 − 0.5 × 오탐률 (놓친 균열 1개 = 오탐 2개만큼 나쁨). 기본 조합은 이 점수가 0.02 넘게 "
             "높을 때 바꾼다. 점수 차이가 작아도 네 지표 어느 것도 나빠지지 않으면서 '확정' 판정"
             "(확정 재현율 − 확정 오탐률)이 0.05 이상 좋아지면 바꾼다.",
             "- **우연인지 검사** (2026-11-10부터): 같은 시험 타일로 잰 두 조합을 짝지어, 균열·아님 타일을 따로 복원추출해 "
             "4,000번 다시 잰다. '기본 대비' 칸 = 점수 차이 (95 % 범위, 새 조합이 나을 확률). 나을 확률이 95 % 이상일 때만 바꾼다. "
             "범위가 0을 걸치면 그 차이는 타일 몇 개로 뒤집힐 수 있는 크기다.",
             "- **누수 뺀 점수** (2026-11-19부터): 같은 균열(같은 사진에서 반 이상 겹침, 같은 3D 모델에서 4 cm·20° 안)이 학습에도 "
             "있는 시험 타일을 빼고 다시 센 점수. 시험이 학습을 본 만큼 숫자가 부풀었는지 보려고 같이 남긴다. "
             "기본 조합은 전체 시험 타일의 점수로 고른다.",
             "- **고른 자리 나눠 보기** (2026-11-28부터): 지금 기본 모델의 분석 결과에서 뽑은 묶음(주요 균열 전수 검수 등)의 시험 타일은 "
             "그 모델이 이미 균열로 낸 자리라 그 모델에 유리하게 기운다. 그 타일과 그 밖을 나눠 센 숫자를 같이 남긴다 "
             "(retrain/picked_split.py). 기본 조합은 전체 시험 타일의 점수로 고른다.",
             "- 시험 타일은 학습에 쓰지 않은 판정 타일이다. 타일이 적을수록 숫자가 크게 흔들린다 (균열 19개면 1개 = 5%).",
             "- 평가는 후보 주변 640px 타일만 보고 한다. 사진 전체로 돌린 예전 보고 숫자(예: 재현율 0.84)보다 조금 엄격하다.", ""]
    # 실험 메모(retrain/notes.json, {date, note})는 학습 기록(history.json)과 따로 두고 날짜순으로 섞어 보여 줌
    hist = sorted([h for h in hist if "note" not in h] + jload(NOTES, []), key=lambda h: h["date"])
    for h in reversed(hist):
        if "note" in h:
            lines += [f"## {h['date']}  (실험 메모)", "", h["note"], ""]
            continue
        lk = None
        if h.get("leak"):  # 누수 뺀 시험 설명 줄 (11/19, retrain/leak_free.py)
            import leak_free
            lk = leak_free.md_line(h)
        lines += [f"## {h['date']}  ({'기본 조합 교체: ' + h['chosen'] if h['promoted'] else '기본 유지'})", "",
                  f"- 판정 라벨: 학습 균열 {h['labels']['train'][0]} / 아님 {h['labels']['train'][1]}, "
                  f"시험 균열 {h['labels']['test'][0]} / 아님 {h['labels']['test'][1]}",
                  f"- 검증기 교차검증 AUC: {h.get('verifier_cv_auc', '-')} (0.5 = 무작위, 1 = 완벽)", *([lk] if lk else []), ""]
        boot = any(r.get("vs_base") for r in h["results"])
        lfc = any(r.get("leak_free") for r in h["results"])  # 누수 뺀 점수 칸 (11/19)
        lines += ["| 조합 (시험 타일) | 재현율(전체) | 오탐률(전체) | 재현율(확정) | 오탐률(확정) | 점수 |"
                  + (" 누수 뺀 점수 |" if lfc else "") + (" 기본 대비 |" if boot else ""),
                  "|---|---|---|---|---|---|" + ("---|" if lfc else "") + ("---|" if boot else "")]
        for r in h["results"]:
            mark = " **← 기본**" if r["name"] == h["chosen"] else ""
            v = r.get("vs_base")
            vs = (f" {v['d_score']:+.2f} ({v['score_lo']:+.2f}~{v['score_hi']:+.2f}, {v['p_score']:.0%}) |" if v else " - |")
            lf = r.get("leak_free")
            lines.append(f"| {r['name']}{mark} | {r['recall_any']:.2f} | {r['fpr_any']:.2f} | "
                         f"{r['recall_sure']:.2f} | {r['fpr_sure']:.2f} | {r.get('score', score(r)):+.2f} |"
                         + ((f" {lf['score']:+.2f} |" if lf else " - |") if lfc else "") + (vs if boot else ""))
        if h.get("picked"):  # 지금 기본이 고른 자리 나눠 보기 표 (11/28, retrain/picked_split.py) - 기록에 있을 때만
            try:
                import picked_split
                lines += picked_split.md_lines(h)
            except Exception as e:  # noqa: BLE001 - 덧붙이는 표라 못 만들어도 나머지 기록은 그대로
                log(f"고른 자리 나눠 보기 표를 못 만듦: {e}")
        drawn = [r for r in h["results"] if "draw_recall_any" in r]
        if drawn:
            lines += ["", f"그린 타일 시험 (전문가가 보이는 균열을 전부 그은 타일 {drawn[0]['draw_n']}장, 그린 균열 {drawn[0]['draw_len_m']} m):", "",
                      "| 조합 | 그린 균열 길이 중 찾은 비율(전체) | (확정) | 그린 곳 밖 검출 (m/타일) |", "|---|---|---|---|"]
            for r in drawn:
                lines.append(f"| {r['name']} | {r['draw_recall_any']:.2f} | {r['draw_recall_sure']:.2f} | {r['draw_fp_m_per_tile']:.2f} |")
        if h.get("cv"):
            n = h["cv"][0]
            lines += ["", f"교차검증 (모든 판정 타일, 균열 {n['n_yes']} / 아님 {n['n_no']}, 기존 탐지 모델 고정 + 검증기 5-겹):", "",
                      "| 조합 | 재현율(전체) | 오탐률(전체) | 재현율(확정) | 오탐률(확정) | 점수 |", "|---|---|---|---|---|---|"]
            for r in h["cv"]:
                lines.append(f"| {r['name']} | {r['recall_any']:.2f} | {r['fpr_any']:.2f} | "
                             f"{r['recall_sure']:.2f} | {r['fpr_sure']:.2f} | {r['score']:+.2f} |")
        lines.append("")
    HIST_MD.write_text("\n".join(lines), encoding="utf-8")


def score(r):
    """놓친 균열 1개는 오탐 2개만큼 나쁘다고 본다 (균열을 빠짐없이 찾는 것이 목표, 오탐은 사람이 걸러 낼 수 있음)."""
    return round(r["recall_any"] - 0.5 * r["fpr_any"], 3)


def pick(results):
    return max(results, key=lambda r: (r["score"], r["recall_any"]))


def sure_gain(r, base):
    """'확정'(균열로 표시) 판정이 얼마나 나아졌나: (확정 재현율 - 확정 오탐률) 의 차이."""
    return (r["recall_sure"] - r["fpr_sure"]) - (base["recall_sure"] - base["fpr_sure"])


def no_worse(r, base):
    """네 지표 어느 것도 나빠지지 않음 (균열을 덜 찾거나 오탐이 느는 교체는 하지 않는다)."""
    return (r["recall_any"] >= base["recall_any"] and r["fpr_any"] <= base["fpr_any"]
            and r["recall_sure"] >= base["recall_sure"] and r["fpr_sure"] <= base["fpr_sure"])


P_MIN = 0.95  # 바꾸려면 '새 조합이 낫다'가 우연이 아닐 확률(짝지은 복원추출로 잰 값)이 이만큼은 돼야 함 (2026-11-10~)


def add_vs_base(results):
    """results[0](지금 기본)과 같은 타일로 잰 나머지 조합마다 vs_base = boot_diff(기본, 그 조합)."""
    base = results[0]
    for r in results[1:]:
        if "vs_base" not in r:
            r["vs_base"] = boot_diff(base["hits"], r["hits"]) if base.get("hits") and r.get("hits") else None
    return results


def choose(results):
    """results[0] = 지금 기본. 바꿀 조합, 없으면 None.
    점수가 0.02 넘게 높거나, 점수 차이는 작아도 어느 지표도 나빠지지 않으면서 '확정' 판정이 0.05 이상 좋아질 때.
    어느 쪽이든 그 차이가 우연이 아니어야 함: 짝지은 복원추출로 '새 조합이 낫다'일 확률이 P_MIN 이상
    (시험 타일이 수백 개라 0.02~0.04 차이는 타일 몇 개로 뒤집힐 수 있음). 확률을 잴 수 없으면 바꾸지 않음."""
    base = add_vs_base(results)[0]
    sig = lambda r, k: bool(r.get("vs_base")) and r["vs_base"][k] >= P_MIN  # noqa: E731
    better = [r for r in results[1:] if r["score"] > base["score"] + 0.02 and sig(r, "p_score")]
    if better:
        return pick(better)
    tied = [r for r in results[1:] if no_worse(r, base) and sure_gain(r, base) >= 0.05 and sig(r, "p_sure")]
    return max(tied, key=lambda r: sure_gain(r, base)) if tied else None


def set_current(best):
    rel = lambda p: Path(p).name if p else None  # noqa: E731
    c = best["cfg"]
    jsave({"model": rel(c["model"]), "conf": c["conf"], "verifier": rel(c["verifier"]),
           **({"scales": list(c["scales"])} if list(c.get("scales") or [640]) != [640] else {}),
           **({"min_dark": c["min_dark"]} if c.get("min_dark") is not None else {}),
           "name": best["name"], "since": f"{datetime.now():%Y-%m-%d %H:%M}",
           "test": {k: best[k] for k in ("recall_any", "fpr_any", "recall_sure", "fpr_sure", "n_yes", "n_no")}},
          CUR)
    log(f"기본 조합 교체: {best['name']} (다음 분석부터 자동 사용)")


def cv_eval(tiles, args, cache, confs=(0.1, 0.25), folds=5):
    """기존 탐지 모델(exp-6)은 이 판정들을 학습에 쓴 적이 없으므로, 검증기만 5-겹으로 바꿔 가며
    모든 판정 타일에서 평가할 수 있다 (시험 타일만 쓸 때보다 표본이 5배 -> 숫자가 덜 흔들림)."""
    X, keep = tile_features(tiles, args, cache)
    y = np.array([1 if tiles[i]["label"] == "yes" else 0 for i in keep])
    order = np.random.default_rng(0).permutation(len(tiles))
    fold_of = {int(t): k % folds for k, t in enumerate(order)}
    tot = {}
    for k in range(folds):
        tr = [j for j, i in enumerate(keep) if fold_of[i] != k]
        d = V.train(X[tr], y[tr])
        d.update({"embed_model": str(BASE_MODEL), "imgsz": 320, "cap": 352, "dim": 0.35, "features": feature_names(X)})
        vp = WORK / f"cv_verifier_{k}.json"
        jsave(d, vp)
        part = [t for i, t in enumerate(tiles) if fold_of[i] == k]
        for conf in confs:
            for ver in (None, str(vp)):
                name = f"기존 모델 conf {conf}" + (" + 검증기" if ver else "")
                r = evaluate({"model": str(BASE_MODEL), "conf": conf, "verifier": ver}, part, args, cache)
                acc = tot.setdefault(name, {"yes": 0, "no": 0, "fy": 0, "fn": 0, "sy": 0, "sn": 0})
                acc["yes"] += r["n_yes"]
                acc["no"] += r["n_no"]
                acc["fy"] += round(r["recall_any"] * r["n_yes"])
                acc["fn"] += round(r["fpr_any"] * r["n_no"])
                acc["sy"] += round(r["recall_sure"] * r["n_yes"])
                acc["sn"] += round(r["fpr_sure"] * r["n_no"])
    out = []
    for name, a in tot.items():
        r = {"name": name, "n_yes": a["yes"], "n_no": a["no"],
             "recall_any": round(a["fy"] / a["yes"], 3), "fpr_any": round(a["fn"] / a["no"], 3),
             "recall_sure": round(a["sy"] / a["yes"], 3), "fpr_sure": round(a["sn"] / a["no"], 3)}
        r["J"] = round(r["recall_any"] - r["fpr_any"], 3)
        r["score"] = score(r)
        out.append(r)
        log(f"[교차검증 {a['yes']}/{a['no']}] {name:26s} 재현율 {r['recall_any']:.2f} 오탐률 {r['fpr_any']:.2f} | "
            f"확정 {r['recall_sure']:.2f}/{r['fpr_sure']:.2f}")
    return out


# ---------------------------------------------------------------- 명령
def cmd_train(a):
    args = defaults()
    WORK.mkdir(parents=True, exist_ok=True)  # 작업 폴더를 지워도 (11/15 정리) 교차검증 검증기 등을 쓸 곳이 있게
    all_t = load_tiles()
    # 그린 타일(kind=draw)은 탐지 모델 학습에만 넣고, 후보 판정용 평가·검증기 학습에서는 빼서 따로 평가 (evaluate_draw)
    draw_train = [t for t in all_t if t.get("kind") == "draw" and t.get("split") != "test"]
    draw_test = [t for t in all_t if t.get("kind") == "draw" and t.get("split") == "test"]
    tiles = [t for t in all_t if t.get("kind") != "draw"]
    train_t = [t for t in tiles if t.get("split") != "test"]
    test_t = [t for t in tiles if t.get("split") == "test"]
    cnt = lambda ts: [sum(t["label"] == "yes" for t in ts), sum(t["label"] == "no" for t in ts)]  # noqa: E731
    log(f"판정 라벨: 학습 {cnt(train_t)} / 시험 {cnt(test_t)} (균열, 아님)")
    if cnt(test_t)[0] < 5 or cnt(train_t)[0] < 20:
        raise SystemExit("판정이 너무 적습니다. 먼저 검수(prepare -> label)를 하세요.")
    cache = {}
    ver_path, ver = train_verifier(train_t, args, cache, a.keep_recall)
    n_train = sum(cnt(train_t))
    do_seg = a.seg or (not a.no_seg and n_train >= SEG_MIN_LABELS)
    if not do_seg and not a.no_seg:
        log(f"탐지 모델 재학습은 판정 {SEG_MIN_LABELS}개부터 (지금 학습용 {n_train}개). "
            f"적은 판정으로는 원래 모델보다 나빠지는 경우가 많아 검증기만 학습 (--seg 로 강제 가능)")
    if draw_train:
        log(f"그린 타일 학습용 {len(draw_train)}장 (균열 있음 {sum(t['label'] == 'yes' for t in draw_train)}), 시험용 {len(draw_test)}장")
    seg_path = train_segmenter(train_t + draw_train, args, a.epochs) if do_seg else None

    cur = current()
    cfgs = [cur, {"name": "기존 모델(exp-6) conf 0.25", "model": str(BASE_MODEL), "conf": 0.25, "verifier": None}]
    new_ver = str(ver_path)
    for conf in (0.1, 0.25):
        cfgs.append({"name": f"기존 모델 conf {conf} + 새 검증기", "model": str(BASE_MODEL), "conf": conf,
                     "verifier": new_ver})
    if seg_path:
        for conf in (0.1, 0.25):
            cfgs.append({"name": f"새 탐지 모델 conf {conf}", "model": str(seg_path), "conf": conf, "verifier": None})
            cfgs.append({"name": f"새 탐지 모델 conf {conf} + 새 검증기", "model": str(seg_path), "conf": conf,
                         "verifier": new_ver})
    # 가는 균열: 원본 해상도(640)와 2배 확대(1280)를 합치고 기준을 낮춘 조합 (11/7 시험에서 재현율 0.70 -> 0.82)
    fine = {"scales": [640, 1280], "conf": 0.05, "min_dark": 1.5}
    cfgs.append({**cur, **fine, "name": "지금 탐지 모델 1배+2배 + 새 검증기", "verifier": new_ver})
    if seg_path:
        cfgs.append({"name": "새 탐지 모델 1배+2배 + 새 검증기", "model": str(seg_path), "verifier": new_ver, **fine})
    results = []
    for c in cfgs:
        r = evaluate(c, test_t, args, cache)
        r["score"] = score(r)
        if draw_test:
            r.update(evaluate_draw(c, draw_test, args, cache))
        results.append({**r, "name": c["name"], "cfg": {k: c.get(k) for k in ("model", "conf", "verifier", "scales", "min_dark")}})
        log(f"{c['name']:32s} 재현율 {r['recall_any']:.2f} 오탐률 {r['fpr_any']:.2f} | "
            f"확정 {r['recall_sure']:.2f}/{r['fpr_sure']:.2f} | 점수 {r['score']:+.2f}"
            + (f" | 그린 균열 길이 {r['draw_recall_any']:.2f} (확정 {r['draw_recall_sure']:.2f}), 그린 곳 밖 검출 {r['draw_fp_m_per_tile']:.2f} m/타일"
               if draw_test else ""))
    leak = None
    try:  # 누수 뺀 시험 (11/19, retrain/leak_free.py): 같은 균열이 학습에도 있는 시험 타일을 빼고 다시 센 숫자 - 남기기만 함
        import leak_free
        leak = leak_free.add(results, test_t, train_t + draw_train, DATA)
        lf = results[0].get("leak_free")
        if lf:
            log(f"누수 뺀 시험: 같은 균열이 학습에도 있는 시험 타일 {leak['n_leak']}장을 빼고 {lf['n_yes'] + lf['n_no']}장 - "
                f"{results[0]['name']} 재현율 {lf['recall_any']:.2f} 오탐률 {lf['fpr_any']:.2f} 점수 {lf['score']:+.2f}")
    except Exception as e:  # noqa: BLE001 - 덧붙이는 숫자라 못 세도 학습 결과·기록은 그대로 남김
        log(f"누수 뺀 시험을 못 셈 (학습 기록은 그대로 남김): {e}")
    picked = None
    try:  # 지금 기본이 고른 자리 나눠 보기 (11/28, retrain/picked_split.py): 지금 기본의 분석 결과에서 뽑은 묶음(주요 균열 전수 검수 등)의
        # 시험 타일은 그 모델이 이미 균열로 낸 자리라 그 모델에 유리하게 기운다 - 그 밖과 나눠 센 숫자를 남기기만 함 (고르는 규칙은 그대로)
        import picked_split
        picked = picked_split.add(results, test_t, DATA, jload(CUR) or {}, boot_diff)
        pk = results[0].get("picked")
        if picked["n_cur"] and pk:
            log(f"고른 자리 나눠 보기: 지금 기본이 고른 묶음({'·'.join(picked['sets'])}) 시험 {picked['n_cur']}장 - {results[0]['name']} "
                f"재현율 {pk['cur']['recall_any']:.2f} 오탐률 {pk['cur']['fpr_any']:.2f} / 그 밖 {picked['n_other']}장 "
                f"재현율 {pk['other']['recall_any']:.2f} 오탐률 {pk['other']['fpr_any']:.2f}")
    except Exception as e:  # noqa: BLE001 - 덧붙이는 숫자라 못 세도 학습 결과·기록은 그대로 남김
        log(f"고른 자리 나눠 보기를 못 셈 (학습 기록은 그대로 남김): {e}")
    cv = [] if a.no_cv else cv_eval(tiles, args, cache)

    new = choose(results)
    for r in results[1:]:
        v = r.get("vs_base")
        if v:
            log(f"기본 대비 {r['name']:32s} 점수 {v['d_score']:+.3f} (95% {v['score_lo']:+.3f}~{v['score_hi']:+.3f}, "
                f"나을 확률 {v['p_score']:.0%}) | 확정 {v['d_sure']:+.3f} (나을 확률 {v['p_sure']:.0%})")
    if new:
        set_current(new)
    else:
        log("지금 기본 조합이 그대로 가장 낫거나 차이가 작아서 유지")
    hist = jload(HIST, [])
    hist.append({"date": f"{datetime.now():%Y-%m-%d %H:%M}", "labels": {"train": cnt(train_t), "test": cnt(test_t)},
                 "verifier_cv_auc": ver["cv_auc"], "results": results, "cv": cv,
                 "chosen": (new or results[0])["name"], "promoted": bool(new), **({"leak": leak} if leak else {}),
                 **({"picked": picked} if picked else {})})
    jsave(hist, HIST)
    write_history_md(hist)
    log(f"기록 -> {HIST_MD}")


def find_result(p, bridge="NEW"):
    """분석 결과 폴더(runs\\<부재>) 또는 사진 폴더. 사진 폴더면 2D 탐지만 돌려서(3D 생략, 250장 약 20분) 후보를 만든다."""
    p = Path(p)
    for d in (p, p / "2d"):
        js = [f for f in d.glob("*_cracks.json")] if d.exists() else []
        if js:
            return d, js[0]
    if p.is_dir() and any(f.suffix.lower() in (".jpg", ".jpeg") for f in p.iterdir()):
        import subprocess
        elem = cp.element_code(p.name, bridge)
        out = WORK / "detect" / elem
        if not list(out.glob("*_cracks.json")):
            log(f"사진 폴더 -> 2D 탐지부터 실행 (3D 모델은 만들지 않음): {out}")
            out.mkdir(parents=True, exist_ok=True)
            subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "crack_pipeline.py"), str(p), "--out", str(out),
                            "--element", elem], check=True, cwd=ROOT)
        return out, next(out.glob("*_cracks.json"))
    raise SystemExit(f"분석 결과(*_cracks.json)도 사진도 없습니다: {p}  (runs\\<부재코드> 또는 사진 폴더를 주세요)")


PREP_PHOTO_KEYS = ("photo", "rotated_180", "gsd_mm")  # prepare 가 쓰는 사진 값 (그 밖은 버림)
PREP_CAND_KEYS = ("bbox", "length_px", "p_crack", "excluded", "status", "length_m")  # prepare 가 쓰는 후보 값


def cmd_prepare(a):
    # 탐지 결과는 사진 한 장씩 읽는다 (cracks_io, 11/19): runs_full 결과는 파일 하나가 0.25~1.37 GB 라 통째로 읽으면(json.load)
    # 중심선이 파이썬 목록으로 수십 GB 가 되어 16 GB PC 가 멈춘다 (관리 화면 기본 결과 폴더가 11/18 부터 runs_full).
    # 후보마다 아래에서 쓰는 값만 남긴다. 같은 seed 면 예전과 같은 타일 (runs\HC-S1-SB 로 확인).
    import cracks_io
    import paths  # 탐지 결과에 적힌 사진 폴더: 데이터 폴더가 옮겨졌으면 지금 위치 (2026-11-17)
    srcs = []  # 결과(또는 사진) 폴더 여러 개를 한 검수 묶음으로
    for r in a.result:
        res, js = find_result(r, a.bridge)
        summary = cracks_io.read_summary(js)
        folder = Path(a.photos) if a.photos and len(a.result) == 1 else Path(paths.photo_dir(summary["사진폴더"]))
        srcs.append({"res": res, "js": js, "folder": folder, "elem": summary["부재코드"]})
    name = a.name or f"r{next_round()}_" + "_".join(s["elem"] for s in srcs)
    out = DATA / name
    if out.exists():
        raise SystemExit(f"이미 있는 묶음입니다: {out}")

    # 이미 판정한 자리(같은 사진의 타일 영역)는 다시 묻지 않음
    seen = {}
    for t in load_tiles(with_label=False):
        seen.setdefault(t["photo"], []).append(t["origin"])

    def fresh(ph, c):
        x, y, w, h = c["bbox"]
        cx, cy = x + w // 2, y + h // 2
        return not any(X0 <= cx < X0 + TILE and Y0 <= cy < Y0 + TILE for X0, Y0 in seen.get(ph["photo"], []))

    pool = []
    for k, s in enumerate(srcs):
        for full_ph in cracks_io.iter_photos(s["js"], keep_skeleton=False):  # 한 장씩 (중심선·폭 곡선은 읽으면서 버림)
            ph = {key: full_ph[key] for key in PREP_PHOTO_KEYS if key in full_ph}
            ph["_src"] = k
            for c in full_ph["cracks"] + full_ph.get("excluded", []):
                if c["length_px"] >= 80 and fresh(ph, c):
                    pool.append((ph, {key: c[key] for key in PREP_CAND_KEYS if key in c}))
    has_p = any("p_crack" in c for _, c in pool)
    ver = jload(current()["verifier"]) if current()["verifier"] else None
    t_lo, t_hi = (ver["t_lo"], ver["t_hi"]) if ver else (0.3, 0.6)

    def group(c):
        why = c.get("excluded", "")
        if why and "검증기" not in why:
            return "표면필터 제외"
        if not has_p:
            return "제외" if why else c.get("status", "검토필요")
        p = c.get("p_crack", 0)
        return "검증기 제외" if why else ("애매" if p < t_hi else "확정")

    by = {}
    for ph, c in pool:
        by.setdefault(group(c), []).append((ph, c))
    quota = ({"애매": .45, "검증기 제외": .2, "확정": .15, "표면필터 제외": .1} if has_p
             else {"균열": .35, "검토필요": .35, "제외": .2, "표면필터 제외": .1})
    rnd = random.Random(a.seed)
    picks, per_photo = [], {}
    for g, share in quota.items():
        items = by.get(g, [])
        rnd.shuffle(items)
        if g == "애매":  # 0.5 에 가까운 것부터 = 모델이 가장 헷갈리는 것
            items.sort(key=lambda it: abs(it[1].get("p_crack", .5) - .5))
        k = 0
        for ph, c in items:
            if k >= int(a.n * share):
                break
            if per_photo.get(ph["photo"], 0) >= 4:
                continue
            per_photo[ph["photo"]] = per_photo.get(ph["photo"], 0) + 1
            picks.append((g, ph, c))
            k += 1
    rest = [(g, ph, c) for g, its in by.items() for ph, c in its if all(c is not q[2] for q in picks)]
    rnd.shuffle(rest)
    picks += rest[:max(0, a.n - len(picks))]
    if not picks:
        raise SystemExit("새로 물어볼 후보가 없습니다.")

    for d in ("img", "mask", "other"):
        (out / d).mkdir(parents=True)
    picks.sort(key=lambda q: q[1]["photo"])
    meta, cache = [], {}
    for i, (g, ph, c) in enumerate(picks):
        s = srcs[ph["_src"]]
        if cache.get("photo") != (ph["_src"], ph["photo"]):
            img = cp.imread(s["folder"] / ph["photo"])
            if ph.get("rotated_180"):
                img = cv2.rotate(img, cv2.ROTATE_180)
            mp = s["res"] / "masks" / f"{Path(ph['photo']).stem}_mask.png"
            full = read_mask(mp) if mp.exists() else np.zeros(img.shape[:2], bool)
            cache = {"photo": (ph["_src"], ph["photo"]), "img": img, "full": full}
        img, full = cache["img"], cache["full"]
        H, W = img.shape[:2]
        x, y, w, h = c["bbox"]
        X0 = int(np.clip(x + w // 2 - TILE // 2, 0, W - TILE))
        Y0 = int(np.clip(y + h // 2 - TILE // 2, 0, H - TILE))
        target = np.zeros((H, W), bool)
        target[y:y + h, x:x + w] = full[y:y + h, x:x + w]
        tt = target[Y0:Y0 + TILE, X0:X0 + TILE]
        other = full[Y0:Y0 + TILE, X0:X0 + TILE] & ~(cv2.dilate(tt.astype(np.uint8), np.ones((21, 21), np.uint8)) > 0)
        tid = f"t{i:04d}"
        cp.imwrite(out / "img" / f"{tid}.jpg", img[Y0:Y0 + TILE, X0:X0 + TILE], quality=92)
        write_png(out / "mask" / f"{tid}.png", tt)
        write_png(out / "other" / f"{tid}.png", other)
        meta.append({"id": tid, "group": g, "elem": s["elem"], "photo": ph["photo"], "origin": [X0, Y0],
                     "gsd_mm": ph.get("gsd_mm", 0.626), "p_crack": c.get("p_crack"),
                     "length_m": round(c.get("length_m", 0), 2), "split": "train"})  # 아래에서 무리 단위로 정함
        if (i + 1) % 50 == 0:
            log(f"{i + 1}/{len(picks)}")
    import same_crack  # 같은 균열은 학습·시험 한쪽에만 (11/19): 같은 사진에서 반 이상 겹친 타일끼리 한 무리
    split_rule = same_crack.assign_split(meta, None, DATA, seed=a.seed, skip=(name,))
    rnd.shuffle(meta)
    jsave(meta, out / "tiles.json")
    jsave({"name": name, "photo_folder": str(srcs[0]["folder"]), "made": f"{datetime.now():%Y-%m-%d %H:%M}",
           "sources": [{"elem": s["elem"], "photo_folder": str(s["folder"]), "result": str(s["js"]),
                        "tiles": sum(1 for m in meta if m["elem"] == s["elem"])} for s in srcs],
           "groups": {g: sum(1 for m in meta if m["group"] == g) for g in {m["group"] for m in meta}},
           "split_rule": split_rule},
          out / "set.json")
    log(f"검수 묶음 {name}: {len(meta)}장 (시험용 {split_rule['test']}, 같은 균열 무리 단위) {jload(out / 'set.json')['groups']}")
    log("다음: 재학습_2_검수하기.bat (또는 python retrain/loop.py label)")


def cmd_label(a):
    from label_server import QUEUE, make_handler, pick_set, queue_left, serve
    sets = sorted(d for d in DATA.iterdir() if (d / "tiles.json").exists())
    picked = None
    if a.set:
        d = DATA / a.set
    else:  # 보는 순서(retrain/queue, 11/19)가 있으면 그 순서에서 먼저 볼 묶음, 없으면 판정이 덜 끝난 가장 최근 묶음
        todo = [d for d in sets if len(jload(d / "labels.json", {})) < len(jload(d / "tiles.json"))]
        picked = pick_set(DATA)
        d = picked or (todo or sets)[-1]
    url = f"http://localhost:{a.port}/label.html"
    if picked:
        left = queue_left(DATA)
        log(f"보는 순서(retrain\\queue)에 따라 {d.name} 부터 엽니다 - 남은 순서: "
            + ", ".join(f"{k} {len(v)}장" for k, v in sorted(left.items(), key=lambda kv: kv[1][0].get('block', 1e9))))
    if not a.train_when_done:
        log(f"검수 묶음 {d.name} -> {url}  (다 끝나면 이 창을 닫으세요)")
        webbrowser.open(url)
        serve(d, a.port)
        return
    # 검수가 다 끝나면(전부 판정하고 1분 동안 변화 없음) 같은 창에서 바로 학습·평가.
    # 보는 순서가 있으면 한 화면이 순서 파일의 묶음들을 옮겨 다니므로(/s/<묶음>/), 그 묶음들이 모두 끝나야 '다 판정'이다 -
    # 예전처럼 처음 연 묶음만 보면, 몇 장짜리 다시 보기 묶음을 끝내고 다음 묶음을 보는 사이에 학습이 시작돼 서버가 멈춘다.
    # 차수(먼저 볼 200장 등)를 끝내면 화면의 '지금 학습·평가 시작' 단추로 바로 시작한다 (POST train).
    import threading
    from http.server import ThreadingHTTPServer
    go = threading.Event()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(d, on_train=go.set))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    watch = [d]
    if QUEUE.is_dir():
        watch += [DATA / p.stem for p in sorted(QUEUE.glob("*.json")) if (DATA / p.stem / "tiles.json").exists() and p.stem != d.name]
    total = sum(len(jload(w / "tiles.json")) for w in watch)
    log(f"검수 묶음 {d.name} ({len(jload(d / 'tiles.json'))}장) -> {url}  "
        + (f"보는 순서의 묶음 {len(watch)}개({total}장)를 " if len(watch) > 1 else "")
        + "다 판정하면 자동으로 학습·평가를 시작합니다"
        + (" (차수를 끝내면 화면의 '지금 학습·평가 시작' 단추로도)" if len(watch) > 1 else ""))
    if not a.no_open:
        webbrowser.open(url)
    last, still = -1, 0
    while True:
        if go.wait(10):
            n = sum(len(jload(w / "labels.json", {})) for w in watch)
            log(f"검수 화면에서 '지금 학습·평가 시작'을 누름 ({n}/{total}장 판정)")
            break
        n = sum(len(jload(w / "labels.json", {})) for w in watch)
        still = still + 10 if n == last else 0
        last = n
        if n >= total and still >= 60:
            break
    log(f"검수 완료 ({n}장) -> 학습·평가 시작")
    srv.shutdown()
    import subprocess  # 별도 'train' 프로세스로 (관리 화면이 GPU 작업 중임을 알아볼 수 있게)
    subprocess.run([sys.executable, "-X", "utf8", str(R / "loop.py"), "train"], cwd=ROOT)
    log(f"끝. 정확도 기록: {HIST_MD}")


def cmd_status(a):
    print("판정 묶음:")
    for d in sorted(p for p in DATA.iterdir() if (p / "tiles.json").exists()):
        lab = jload(d / "labels.json", {})
        tot = len(jload(d / "tiles.json"))
        c = {k: sum(v == k for v in lab.values()) for k in ("yes", "no", "skip")}
        kd = jload(d / "labels_kind.json", {})  # '아님'의 종류 (검수 화면 4·5·2 버튼, 11/17)
        kk = {k: sum(kd.get(t) == k for t, v in lab.items() if v == "no") for k in ("joint", "edge", "other", "metal", "stain")}
        kinds = (f" - 아님 종류: 이음·거푸집선 {kk['joint']}, 모서리·경계 {kk['edge']}, 배관·철물 {kk['metal']}, 얼룩·물자국 {kk['stain']},"
                 f" 그 밖 {kk['other']}") if kd else ""
        print(f"  {d.name}: {len(lab)}/{tot} 판정 (균열 {c['yes']}, 아님 {c['no']}, 모름 {c['skip']}){kinds}")
    print("지금 기본 조합:", json.dumps(jload(CUR), ensure_ascii=False))
    if HIST_MD.exists():
        print(f"정확도 기록: {HIST_MD}")


def main():
    ap = argparse.ArgumentParser(description="재학습 루프: 검수 -> 학습 -> 평가 -> 교체 -> 기록")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare", help="검수할 후보 타일 뽑기")
    p.add_argument("result", nargs="+", help="분석 결과 폴더 (runs\\<부재코드>) 또는 사진 폴더 (여러 개면 한 묶음으로)")
    p.add_argument("--bridge", default="NEW", help="사진 폴더를 줄 때 교량 약어")
    p.add_argument("--photos", default=None, help="사진 폴더 (기본: 결과에 적힌 폴더)")
    p.add_argument("--n", type=int, default=300)
    p.add_argument("--name", default=None)
    p.add_argument("--seed", type=int, default=0)
    p = sub.add_parser("label", help="검수 화면 열기")
    p.add_argument("set", nargs="?", default=None)
    p.add_argument("--port", type=int, default=8766)
    p.add_argument("--train-when-done", action="store_true", help="다 판정하면 자동으로 train 실행")
    p.add_argument("--no-open", action="store_true", help="브라우저를 새로 열지 않음")
    p = sub.add_parser("train", help="학습 -> 평가 -> 더 나으면 기본 교체")
    p.add_argument("--epochs", type=int, default=30)
    p.add_argument("--no-seg", action="store_true", help="탐지 모델은 다시 학습하지 않고 검증기만")
    p.add_argument("--seg", action="store_true", help=f"판정이 {SEG_MIN_LABELS}개 미만이어도 탐지 모델 재학습")
    p.add_argument("--no-cv", action="store_true", help="교차검증 보고 생략 (2~3분 단축)")
    p.add_argument("--keep-recall", type=float, default=0.97, help="검증기가 진짜 균열을 이 비율 이상 남기도록")
    sub.add_parser("status", help="판정 수와 지금 기본 조합")
    a = ap.parse_args()
    {"prepare": cmd_prepare, "label": cmd_label, "train": cmd_train, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    main()
