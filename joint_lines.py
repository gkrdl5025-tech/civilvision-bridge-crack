r"""
곧은 이음선 가려내기 (2026-11-26, 교수님 피드백).

교수님: "교각·교량에서 큰 직선의 가로·세로 선은 균열이 아니니 빼라."  사용자: "균열인 건 빼면 안 되고, 곧은 이음선 같은 부분을 말하는 것."
→ 시공 이음·거푸집 이음·면 경계처럼 '길고, 자로 그은 듯 곧고, 가로나 세로로 뻗은' 3D 선만 균열에서 뺀다.

규칙 (3D 균열 선 pts, 단위 m - 덩어리별로 세운 모델은 z 가 연직):
- 길이 1 m 이상이고, 다음 가운데 하나
  · 세로 면(교각·거더 옆면)의 가로선: 높이 흔들림(중앙 높이에서 벗어난 정도의 90 %)이 max(1.5 cm, 길이의 0.4 %) 이하
    - 모서리를 돌아 두 면에 걸친 시공 이음도 높이는 같아서 잡힌다 (11/26 확인: 상행 P2 길이 상위 '주요 균열'의 가로선들)
  · 세로 면의 세로선: 기울기 87° 이상(연직에서 3° 안)이고 직선에서 벗어남(90 %)이 max(2 cm, 길이의 1 %) 이하
  · 아랫면·윗면(B·T)의 선: 벽 방향(다리 축)과 나란하거나 직각에서 5° 안이고 직선에서 벗어남이 max(2 cm, 길이의 1 %) 이하
- 그리고 사진에서도 매끈해야 한다 (11/27, 사용자: '울퉁불퉁하게 난 직선은 균열, 곧은 이음선만'): 사진 검출 중심선을 6~7 cm 구간마다
  직선에 맞춰 벗어난 정도(RMS)의 가운데값이 가로선·아랫면 선 1.2 px, 세로선 0.9 px 이하. 사진 값이 없는 선은 빼지 않는다.
  사진 값은 탐지 결과를 한 번 훑어 재므로(photo_rough, 부재당 수 분) 보고서 단계에서 만들어 두고 2d/3d/<부재>_곧은선_사진.json 에 둔다.
- 사람이 '균열'로 판정한 선은 이 규칙과 상관없이 남긴다 (critical.pick 에서). '아님'은 원래대로 뺀다.
- 3D 선의 흔들림은 여러 사진의 검출을 이어 만든 것이라 1~3 cm 잡음이 있어, 짧은 선에는 고정 허용치(1.5·2 cm), 긴 선에는
  길이에 비례한 허용치를 쓴다 (긴 세로 이음선 4~5 m 가 3~4 cm 흔들림으로 빠지던 것을 잡으려고).
기준값은 critical 의 주요균열_기준.json 에서 바꿀 수 있다 (joint_* 키). 근거와 실험: docs\교수님피드백_1126\
"""
import json
from pathlib import Path

import numpy as np

VERSION = 1
DEFAULT = {"joint_rule": True, "joint_min_len_m": 1.0, "joint_h_tol_m": 0.015, "joint_h_rel": 0.004,
           "joint_v_min_deg": 87.0, "joint_line_tol_m": 0.02, "joint_line_rel": 0.01, "joint_axis_tol_deg": 5.0,
           "joint_rough_px_h": 1.2, "joint_rough_px_v": 0.9}
# 사진 매끈함 기준 (11/27, 네 부재의 3D 모양 후보 192개를 매끈함 구간별로 사진으로 봄): 0.8 px 이하는 모두 시공 이음·모서리·배관 테두리,
# 0.8~1.2 px 는 가로 이음선·아랫면 모서리가 대부분, 1.2 px 넘으면 구불거리는 진짜 세로 균열이 섞임. 진짜 세로 균열은 세로선과
# 헷갈리기 쉬워 세로선만 0.9 px 로 엄격하게. 사람이 '균열'로 판정한 3D 모양 후보 5개 가운데 세로선 2개는 1.7~1.9 px (남음),
# 가로선 3개는 0.9·1.0·1.5 px (사진으로는 이음에 붙은 것 - 사람 판정이라 어차피 남김). 실험: docs\교수님피드백_1126\
KIND_KO = {"h": "가로 이음선", "v": "세로 이음선", "f": "아랫면·윗면 곧은 선"}


def features(pts, axis_deg=0.0):
    """3D 선 모양: 높이 흔들림 dz90, 직선에서 벗어남 dev90 (m), 기울기 elev (°, 90 = 연직), 벽 방향과 어긋난 각 daxis (°)."""
    P = np.asarray(pts, float)
    if len(P) < 3:
        return None
    z = P[:, 2]
    Q = P - P.mean(0)
    _, _, Vt = np.linalg.svd(Q, full_matrices=False)
    d = Vt[0]
    perp = np.linalg.norm(Q - np.outer(Q @ d, d), axis=1)
    r = (np.degrees(np.arctan2(d[1], d[0])) - (axis_deg or 0.0)) % 90
    return {"dz90": float(np.percentile(np.abs(z - np.median(z)), 90)), "dev90": float(np.percentile(perp, 90)),
            "elev": float(np.degrees(np.arcsin(min(1.0, abs(d[2]))))), "daxis": float(min(r, 90 - r))}


def kind(c, axis_deg=0.0, r=None):
    """곧은 이음선이면 'h'(가로)·'v'(세로)·'f'(아랫면·윗면), 아니면 None."""
    r = {**DEFAULT, **(r or {})}
    if not r["joint_rule"] or c.get("length_m", 0) < r["joint_min_len_m"]:
        return None
    g = features(c.get("pts") or [], axis_deg)
    if g is None:
        return None
    L = c["length_m"]
    line_ok = g["dev90"] <= max(r["joint_line_tol_m"], r["joint_line_rel"] * L)
    if c.get("face") in ("T", "B"):
        return "f" if (g["daxis"] <= r["joint_axis_tol_deg"] and line_ok) else None
    if g["dz90"] <= max(r["joint_h_tol_m"], r["joint_h_rel"] * L):
        return "h"
    if g["elev"] >= r["joint_v_min_deg"] and line_ok:
        return "v"
    return None


def find(cracks, axis_deg=0.0, r=None, rough=None):
    """{3D 균열 id: 'h'|'v'|'f'} - 곧은 이음선으로 보이는 것 (사람 판정은 여기서 보지 않음).
    rough = photo_rough 결과 {id: (사진 속 울퉁불퉁함 px, 사진 수)} 를 주면 3D 모양이 맞아도 사진에서 울퉁불퉁하면(기준 px 넘으면)
    균열로 남기고, 사진 값이 없는 선도 남긴다 (진짜 균열을 빼지 않는 쪽). None 이면 3D 모양만 봄."""
    r = {**DEFAULT, **(r or {})}
    out = {}
    for c in cracks:
        k = kind(c, axis_deg, r)
        if k and rough is not None:
            v = rough.get(c["id"])
            if v is None or v[0] > r["joint_rough_px_v" if k == "v" else "joint_rough_px_h"]:
                continue
        if k:
            out[c["id"]] = k
    return out


def for_work(work, r=None):
    """결과 폴더(runs_full\\<부재>)의 3D 균열에서 곧은 이음선 {id: 종류}."""
    work = Path(work)
    d = json.load(open(work / "2d" / "3d" / f"{work.name}_cracks_3d.json", encoding="utf-8"))
    return find(d["cracks"], (d.get("orient") or {}).get("wall_axis_deg") or 0.0, r)


# ---------------------------------------------------------------- 사진 속 울퉁불퉁함 (11/26 사용자: '울퉁불퉁하게 난 직선은 균열')
def local_rough(S, bin_px=120, min_pts=25):
    """사진 속 중심선 픽셀 S (N,2)를 주 방향으로 bin_px(약 6~7 cm) 구간씩 잘라 구간마다 직선을 맞추고, 벗어난 정도(RMS px)의
    가운데값과 구간 수. 자로 그은 이음선은 0.3~0.6 px (픽셀 계단), 울퉁불퉁한 균열은 1 px 넘게 흔들린다."""
    S = np.asarray(S, float)
    if len(S) < 2 * min_pts:
        return None, 0
    c = S.mean(0)
    _, _, Vt = np.linalg.svd(S - c, full_matrices=False)
    t = (S - c) @ Vt[0]
    lo = t.min()
    rms = []
    for b in range(int((t.max() - lo) // bin_px) + 1):
        m = (t >= lo + b * bin_px) & (t < lo + (b + 1) * bin_px)
        if m.sum() < min_pts:
            continue
        q = S[m] - S[m].mean(0)
        _, _, V2 = np.linalg.svd(q, full_matrices=False)
        rms.append(float(np.sqrt(np.mean((q @ V2[1]) ** 2))))
    return (float(np.median(rms)), len(rms)) if rms else (None, 0)


def photo_rough(work, ids=None, log=print):
    """3D 균열마다 사진 검출 중심선의 울퉁불퉁함 {id: (가운데값 px, 잰 사진 수)} - 탐지 결과 파일을 한 번 훑음 (부재당 1~5분).
    ids 를 주면 그 균열만. 결과는 2d/3d/<부재>_곧은선_사진.json 에 저장해 두고, 입력 파일이 그대로면 다시 쓰지 않는다."""
    import cracks_io
    work = Path(work)
    elem = work.name
    f3, f2 = work / "2d" / "3d" / f"{elem}_cracks_3d.json", work / "2d" / f"{elem}_cracks.json"
    cache = work / "2d" / "3d" / f"{elem}_곧은선_사진.json"
    key = [VERSION, f3.stat().st_mtime_ns, f2.stat().st_mtime_ns if f2.exists() else 0]
    try:
        saved = json.load(open(cache, encoding="utf-8"))
        if saved.get("key") == key and (ids is None or set(ids) <= set(saved.get("ids", []))):
            return {k: tuple(v) for k, v in saved["rough"].items()}
    except (OSError, ValueError, KeyError):
        saved = None
    d = json.load(open(f3, encoding="utf-8"))
    want, ids = {}, set(ids) if ids is not None else {c["id"] for c in d["cracks"]}
    for c in d["cracks"]:
        if c["id"] in ids:
            for ph, cid in c.get("members", []):
                want.setdefault(ph, {}).setdefault(cid, []).append(c["id"])
    vals = {}
    if f2.exists():
        for ph in cracks_io.iter_photos(f2, keep_skeleton=True):
            w = want.get(ph["photo"])
            if not w:
                continue
            for c in ph["cracks"]:
                for rid in w.get(c.get("id"), []):
                    rough, nb = local_rough(c["skeleton_px"])
                    if rough is not None and nb >= 3:
                        vals.setdefault(rid, []).append(rough)
    out = {k: (float(np.median(v)), len(v)) for k, v in vals.items()}
    try:
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps({"key": key, "rough": out, "ids": sorted(ids)}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(cache)
    except OSError as e:
        log(f"곧은선 사진 결과를 저장 못 함: {e}")
    return out


def saved_rough(work):
    """photo_rough 가 저장해 둔 값 (입력 파일이 그대로일 때만). 없으면 None - 관리 화면처럼 빨리 세야 할 때 씀."""
    work = Path(work)
    elem = work.name
    f3, f2 = work / "2d" / "3d" / f"{elem}_cracks_3d.json", work / "2d" / f"{elem}_cracks.json"
    try:
        saved = json.load(open(work / "2d" / "3d" / f"{elem}_곧은선_사진.json", encoding="utf-8"))
        key = [VERSION, f3.stat().st_mtime_ns, f2.stat().st_mtime_ns if f2.exists() else 0]
        return {k: tuple(v) for k, v in saved["rough"].items()} if saved.get("key") == key else None
    except (OSError, ValueError, KeyError):
        return None
