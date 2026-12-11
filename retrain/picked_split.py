r"""
지금 기본이 고른 자리 나눠 보기 (11/28): 시험 타일을 '지금 기본 모델의 분석 결과에서 뽑은 묶음의 타일'과 '그 밖'으로 나눠 센 숫자를
정확도 기록에 같이 남긴다 (사용자 '네, 남겨 줘', 11/28).

왜: 주요 균열 전수 검수 묶음(critical_review.py)은 그때 기본 모델이 '주요 균열'로 낸 자리에서 타일을 뽑는다. 그 모델은 시험 때도 그
자리를 거의 다 다시 내므로, 그 타일들에서는 재현율·오탐률이 모두 1 가까이 나오고 다른 조합과 견주면 그 모델에 유리하게 기운다.
11/28 15:33 학습: 새로 들어온 r13·r14 시험 197장에서 지금 기본 재현율 0.98·오탐률 0.94, 나머지 396장 0.89·0.61. 새 탐지 모델은
나머지에서 +0.025 (나을 확률 79 %), r13·r14 에서 -0.063 (8 %) - docs\학습결과_1128\.
- '지금 기본이 고른' 묶음: set.json 의 made 가 지금 기본이 된 때(current.json 의 since) 이후이고, sources 의 분석 결과 파일 summary 의
  '모델'·'검증기' 파일 이름이 지금 기본의 것과 같은 묶음. 다시 보기 묶음의 타일(tiles.json 의 replaces)은 첫 예전 타일이 든 묶음을
  따른다. sources 가 없거나 결과 파일을 못 읽으면 '그 밖'.
- 숫자는 evaluate 의 hits(시험 타일 차례대로 한 글자씩)에서 다시 센다 - 탐지를 다시 돌리지 않는다 (leak_free 와 같은 방법).
  기본 조합을 고르는 규칙(loop.choose)은 그대로 전체 시험 타일 기준이다. 이 숫자는 남기기만 한다.
- 예전 학습 기록에 붙이기: python retrain/picked_split.py --backfill "2026-11-28 15:33" [--ignore <묶음> ...] [--dry-run]
  그 학습 뒤에 판정된 묶음은 --ignore 로 빼야 시험 타일이 그때와 같아진다. 판정 표시가 기록과 하나라도 다르면 붙이지 않는다.
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

R = Path(__file__).resolve().parent
ROOT = R.parent
for _p in (str(ROOT), str(R)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

RULE = ("지금 기본 모델의 분석 결과에서 뽑은 묶음 (set.json 의 made 가 current.json 의 since 이후, sources 결과 파일의 모델·검증기 "
        "이름이 지금 기본과 같음; 다시 보기 타일은 예전 타일의 묶음을 따름)")


def _jload(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _when(s):
    """'2026-11-08 00:08' / '2026-10-29' -> 견줄 수 있는 문자열 (시각이 없으면 00:00)."""
    s = str(s or "").strip()
    return s if len(s) > 10 else (s + " 00:00" if s else "")


def _name(s):
    """'C:\\...\\seg_X.pt (conf 0.05, ...)' -> 'seg_X.pt'."""
    return Path(str(s or "").split(" (")[0].strip()).name


def _num(name):
    """'r13_critical_...' -> 13 (정렬용)."""
    head = str(name).split("_")[0]
    return int(head[1:]) if head[1:].isdigit() else 10 ** 6


def result_path(p, root=ROOT):
    """set.json sources 의 결과 경로. 프로그램 폴더를 옮긴 뒤(예전 Desktop\\교량균열_자동분석)에도 지금 폴더에서 찾는다. 없으면 None."""
    p = Path(str(p or ""))
    if str(p) and p.exists():
        return p
    parts = p.parts
    for k in range(len(parts) - 1, -1, -1):
        if parts[k] == Path(root).name:
            q = Path(root).joinpath(*parts[k + 1:])
            return q if q.exists() else None
    q = Path(root) / p
    return q if str(p) and q.exists() else None


def pack_picked(d, cur, root=ROOT, summaries=None):
    """묶음 폴더 d 가 지금 기본(cur = {'model', 'verifier', 'since'} - 파일 이름이나 경로)의 분석 결과에서 뽑은 것인지."""
    import cracks_io
    s = _jload(Path(d) / "set.json", {}) or {}
    srcs = s.get("sources") or []
    if not srcs or not cur.get("model") or not cur.get("since") or _when(s.get("made")) < _when(cur["since"]):
        return False
    summaries = {} if summaries is None else summaries
    for src in srcs:
        p = result_path(src.get("result"), root)
        if p is None:
            return False
        if str(p) not in summaries:
            try:
                summaries[str(p)] = cracks_io.read_summary(p) or {}
            except Exception:  # noqa: BLE001 - 못 읽는 결과는 '그 밖'
                summaries[str(p)] = {}
        summ = summaries[str(p)]
        if _name(summ.get("모델")) != _name(cur["model"]):
            return False
        if cur.get("verifier") and _name(summ.get("검증기")) != _name(cur["verifier"]):
            return False
    return True


def picked_mask(test_t, data, cur, root=ROOT):
    """test_t[i] 가 '지금 기본이 고른' 묶음 타일이면 True (test_t 차례의 bool 배열). 다시 보기 타일은 첫 예전 타일의 묶음을 따른다."""
    memo, summaries = {}, {}
    out = []
    for t in test_t:
        rep = t.get("replaces") or []
        name = str(rep[0]).split("/", 1)[0] if rep else t["set"]
        if name not in memo:
            memo[name] = pack_picked(Path(data) / name, cur, root, summaries)
        out.append(memo[name])
    return np.array(out, bool)


def add(results, test_t, data, cur, boot=None, root=ROOT):
    """results(evaluate 결과 목록, 같은 test_t 로 잰 hits)마다 picked = {'cur': 고른 자리 숫자, 'other': 그 밖 숫자}를 붙이고
    (boot = loop.boot_diff 를 주면 results[0] 대비 vs_base 도), 기록(history)에 남길 요약을 낸다.
    hits 길이나 판정이 test_t 와 안 맞는 결과에는 붙이지 않는다."""
    import leak_free as LF
    test_t = list(test_t)
    mask = picked_mask(test_t, data, cur, root)
    lab = np.array([t["label"] == "yes" for t in test_t], bool)

    def ok(hs):
        return bool(hs) and len(hs) == len(test_t) and ((np.frombuffer(hs.encode("ascii"), np.uint8) - 48 >= 4) == lab).all()

    def sub(hs, m):
        return "".join(c for c, keep in zip(hs, m) if keep)

    base = (results[0].get("hits") or "") if results else ""
    for k, r in enumerate(results):
        hs = r.get("hits") or ""
        if not ok(hs):
            continue
        r["picked"] = {"cur": LF.metrics(hs, mask), "other": LF.metrics(hs, ~mask)}
        if k and boot and ok(base):
            for g, m in (("cur", mask), ("other", ~mask)):
                r["picked"][g]["vs_base"] = boot(sub(base, m), sub(hs, m)) if m.any() else None
    return {"rule": RULE, "model": _name(cur.get("model")), "verifier": _name(cur.get("verifier")) or None, "since": cur.get("since"),
            "sets": sorted({t["set"].split("_")[0] for t, m in zip(test_t, mask) if m}, key=_num),
            "n_cur": int(mask.sum()), "n_cur_yes": int((mask & lab).sum()), "n_cur_no": int((mask & ~lab).sum()),
            "n_other": int((~mask).sum()), "n_other_yes": int((~mask & lab).sum()), "n_other_no": int((~mask & ~lab).sum())}


def md_lines(h):
    """정확도 기록에 넣을 설명 줄과 표 (기록에 picked 가 있고 두 쪽 모두 타일이 있을 때만, 없으면 빈 목록)."""
    p = h.get("picked")
    rows = [r for r in h.get("results", []) if r.get("picked")]
    if not p or not rows or not p.get("n_cur") or not p.get("n_other"):
        return []

    def cell(g):
        return f"{g['recall_any']:.2f} / {g['fpr_any']:.2f} / {g['score']:+.2f}"

    def vs(g):
        v = g.get("vs_base")
        return f"{v['d_score']:+.2f} ({v['score_lo']:+.2f}~{v['score_hi']:+.2f}, {v['p_score']:.0%})" if v else "-"

    out = ["", f"지금 기본이 고른 자리 나눠 보기: 지금 기본({p['model']}) 분석 결과에서 뽑은 묶음({'·'.join(p['sets'])})의 시험 타일 "
               f"{p['n_cur']}장(균열 {p['n_cur_yes']}, 아님 {p['n_cur_no']})은 그 모델이 이미 균열로 낸 자리라 그 모델에 유리하게 기운다. "
               f"그 밖 {p['n_other']}장(균열 {p['n_other_yes']}, 아님 {p['n_other_no']})과 나눠 셈 (칸마다 재현율(전체) / 오탐률(전체) / 점수). "
               "기본 조합을 고르는 규칙은 그대로 전체 시험 기준" + (f" ({p['added']})" if p.get("added") else "") + ":", "",
           "| 조합 | 고른 자리 | 기본 대비 | 그 밖 | 기본 대비 |", "|---|---|---|---|---|"]
    for r in rows:
        mark = " **← 기본**" if r["name"] == h.get("chosen") else ""
        c, o = r["picked"]["cur"], r["picked"]["other"]
        out.append(f"| {r['name']}{mark} | {cell(c)} | {vs(c)} | {cell(o)} | {vs(o)} |")
    return out


def _tiles(L, ignore=()):
    """loop.load_tiles 와 같되, ignore 묶음은 판정이 없던 것처럼 (그 타일도 빠지고 replaces 도 안 먹음)."""
    if not ignore:
        return L.load_tiles()
    orig, ign = L.jload, set(ignore)

    def jl(p, default=None):
        p = Path(p)
        return default if p.name == "labels.json" and p.parent.name in ign else orig(p, default)

    L.jload = jl
    try:
        return L.load_tiles()
    finally:
        L.jload = orig


def backfill(date, ignore=(), dry=False):
    """history.json 의 date 학습 기록에 picked 를 나중에 붙이고 정확도 기록을 다시 쓴다. 판정 표시가 모든 조합의 hits 와 같아야 함."""
    import loop as L
    hist = _jload(L.HIST, [])
    e = next((h for h in hist if h.get("date") == date and "results" in h), None)
    if e is None:
        raise SystemExit(f"학습 기록이 없습니다: {date}")
    tiles = _tiles(L, ignore)
    test_t = [t for t in tiles if t.get("kind") != "draw" and t.get("split") == "test"]
    cfg = e["results"][0].get("cfg") or {}
    cj = _jload(L.CUR, {}) or {}
    since = cj.get("since") if _name(cfg.get("model")) == _name(cj.get("model")) else None
    if since is None:  # 그 뒤에 기본이 바뀌었으면: 그 기록 전에 마지막으로 기본을 바꾼 학습 때
        since = max((h["date"] for h in hist if h.get("promoted") and h["date"] <= date), default=None)
    res = [dict(r) for r in e["results"]]
    info = add(res, test_t, L.DATA, {"model": cfg.get("model"), "verifier": cfg.get("verifier"), "since": since}, L.boot_diff)
    miss = [r["name"] for r in res if not r.get("picked")]
    if miss:
        raise SystemExit(f"시험 타일 {len(test_t)}장이 기록의 판정 표시와 맞지 않아 붙이지 않음 ({', '.join(miss)}) - "
                         f"그 학습 뒤에 판정된 묶음을 --ignore 로 빼 보세요")
    info["added"] = (f"{datetime.now():%m/%d %H:%M} 에 나중에 셈 - 시험 {len(test_t)}장 판정 표시가 기록과 모두 같음을 확인"
                     + (f", 그 뒤 판정된 {', '.join(str(i).split('_')[0] for i in ignore)} 은 뺌" if ignore else ""))
    b = res[0]["picked"]
    print(f"{date}: 고른 자리 {info['n_cur']}장 ({'·'.join(info['sets'])}) - {res[0]['name']} 재현율 {b['cur']['recall_any']:.3f} "
          f"오탐률 {b['cur']['fpr_any']:.3f} / 그 밖 {info['n_other']}장 재현율 {b['other']['recall_any']:.3f} 오탐률 {b['other']['fpr_any']:.3f}")
    for r in res[1:]:
        c, o = r["picked"]["cur"], r["picked"]["other"]
        print(f"   {r['name']:32s} 고른 자리 {c['score']:+.3f} (기본 대비 {c['vs_base']['d_score'] if c.get('vs_base') else '-'}) | "
              f"그 밖 {o['score']:+.3f} (기본 대비 {o['vs_base']['d_score'] if o.get('vs_base') else '-'}, "
              f"{o['vs_base']['p_score'] if o.get('vs_base') else '-'})")
    if dry:
        return info
    e["results"], e["picked"] = res, info
    L.jsave(hist, L.HIST)
    L.write_history_md(hist)
    print(f"기록 -> {L.HIST_MD}")
    return info


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="지금 기본이 고른 자리 나눠 보기를 예전 학습 기록에 붙이기")
    ap.add_argument("--backfill", required=True, help="history.json 의 학습 기록 날짜 (예: '2026-11-28 15:33')")
    ap.add_argument("--ignore", nargs="*", default=[], help="그 학습 뒤에 판정된 묶음 이름 (판정이 없던 것처럼 뺌)")
    ap.add_argument("--dry-run", action="store_true", help="숫자만 보이고 기록은 안 고침")
    a = ap.parse_args()
    backfill(a.backfill, a.ignore, a.dry_run)
