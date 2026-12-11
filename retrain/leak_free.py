r"""
누수 뺀 시험 (11/19): 같은 균열이 학습에도 있는 시험 타일을 빼고 다시 센 정확도를 정확도 기록에 같이 남긴다.

시험 타일은 학습에 안 쓰지만, 같은 물리 균열이 다른 타일(다른 묶음·다른 사진)로 학습에 들어가 있으면 시험이 학습을 본 셈이다.
11/19 에 센 판정된 묶음(r1~r12)에서는 시험 398장 중 76장이 그랬다 (docs\검수순서_1119\정리.md 3절). 11/19 부터 새 묶음은 같은
균열 무리 단위로 나누지만(retrain\same_crack.py), 예전 묶음의 split 은 예전 기록과 비교하려고 그대로 두었으므로 두 숫자를 같이 남긴다.
- 누수 시험 타일: same_crack.link 로 이은 무리(같은 사진 반 이상 겹침, 같은 3D 모델 4 cm·20° 안)에 이번 학습에 쓴 타일(판정 학습
  타일 + 그린 학습 타일 - 탐지 모델이 배우는 것 전부)이 하나라도 있는 시험 타일. 무리는 이번 학습·시험에 쓰는 타일끼리만 잇는다.
- 숫자는 evaluate 의 hits(시험 타일 차례대로 한 글자씩)에서 그 타일만 빼고 다시 센다 - 탐지를 다시 돌리지 않는다.
- 기본 조합을 고르는 규칙(loop.choose)은 그대로 전체 시험 타일 기준이다. 이 숫자는 남기기만 한다.
"""
import json
from pathlib import Path

import numpy as np

import same_crack as SC


def leak_mask(test_t, train_t, data):
    """test_t[i] 와 같은 균열이 train_t 에 있으면 True (test_t 차례의 bool 배열). 타일은 loop.load_tiles 형식 (set·id·photo·origin),
    3D 선은 data/<묶음>/geom.json 에서 읽는다."""
    test_t, train_t = list(test_t), list(train_t)
    geom = {}
    for s in {t["set"] for t in test_t + train_t}:
        p = Path(data) / s / "geom.json"
        if p.exists():
            geom[s] = json.loads(p.read_text(encoding="utf-8"))
    tiles = test_t + train_t
    root = SC.link(tiles, [geom.get(t["set"], {}).get(t["id"]) for t in tiles])
    trained = {root[len(test_t) + j] for j in range(len(train_t))}
    return np.array([root[i] in trained for i in range(len(test_t))], bool)


def metrics(hits, keep):
    """evaluate 의 hits 문자열에서 keep 인 타일만으로 다시 센 재현율·오탐률(전체·확정)과 점수 (evaluate·loop.score 와 같은 반올림)."""
    h = np.frombuffer(hits.encode("ascii"), np.uint8) - 48
    keep = np.asarray(keep, bool)
    y, a, s = (h >= 4)[keep], ((h & 2) > 0)[keep], ((h & 1) > 0)[keep]
    ny, nn = int(y.sum()), int((~y).sum())
    f = lambda v, n: round(float(v.sum()) / max(n, 1), 3)  # noqa: E731
    r = {"n_yes": ny, "n_no": nn, "recall_any": f(a[y], ny), "fpr_any": f(a[~y], nn),
         "recall_sure": f(s[y], ny), "fpr_sure": f(s[~y], nn)}
    r["score"] = round(r["recall_any"] - 0.5 * r["fpr_any"], 3)
    return r


def add(results, test_t, train_t, data):
    """results(evaluate 결과 목록, 같은 test_t 로 잰 hits)마다 leak_free(누수 뺀 숫자)를 붙이고, 기록(history)에 남길 요약을 낸다.
    hits 길이나 판정이 test_t 와 안 맞는 결과에는 붙이지 않는다."""
    test_t = list(test_t)
    mask = leak_mask(test_t, train_t, data)
    lab = np.array([t["label"] == "yes" for t in test_t], bool)
    for r in results:
        hs = r.get("hits") or ""
        if len(hs) == len(test_t) and ((np.frombuffer(hs.encode("ascii"), np.uint8) - 48 >= 4) == lab).all():
            r["leak_free"] = metrics(hs, ~mask)
    return {"rule": "같은 균열 무리 (retrain/same_crack.py: 같은 사진 반 이상 겹침, 같은 3D 모델 4 cm·20° 안)",
            "n_test": len(test_t), "n_leak": int(mask.sum()),
            "n_leak_yes": int((mask & lab).sum()), "n_leak_no": int((mask & ~lab).sum()),
            "tiles": [f"{t['set'].split('_')[0]}/{t['id']}" for t, m in zip(test_t, mask) if m]}


def md_line(h):
    """정확도 기록에 넣을 설명 한 줄 (기록에 leak 이 있을 때)."""
    lk = h.get("leak")
    base = next((r for r in h.get("results", []) if r.get("leak_free")), None)
    if not lk or not base:
        return None
    lf = base["leak_free"]
    return (f"- 누수 뺀 시험: 같은 균열이 학습에도 있는 시험 타일 {lk['n_leak']}장(균열 {lk['n_leak_yes']}, 아님 {lk['n_leak_no']})을 빼고 "
            f"{lf['n_yes'] + lf['n_no']}장으로 다시 셈 (표의 '누수 뺀 점수' 칸). {base['name']}: 재현율 {lf['recall_any']:.2f} / "
            f"오탐률 {lf['fpr_any']:.2f} / 점수 {lf['score']:+.2f} (전체 시험 {base['recall_any']:.2f} / {base['fpr_any']:.2f} / "
            f"{base.get('score', 0):+.2f}). 기본 조합은 전체 시험 기준으로 고른다" + (f" ({lk['added']})" if lk.get("added") else ""))
