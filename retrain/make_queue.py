r"""
보는 순서 파일 만들기 (11/19): 대기열 csv -> retrain\queue\<묶음>.json (검수 화면 label.html 이 이 순서로 보여 줌, label_server.py 참고)

  python retrain/make_queue.py docs\수습평가_1119\modeling-data-curator\전체_순서.csv [--dry-run]

- csv 칸: 묶음(r13 처럼 번호만 또는 폴더 이름), 타일, 전체순위, 차수, 세션 (modeling-data-curator 의 전체_순서.csv 형식).
- 한 번에 이어서 볼 몫(block): 1차는 csv 의 세션마다 (묶음 하나씩 번갈아), 2차부터는 차수·묶음마다. 몫의 차례는 몫 안 가장 앞
  전체순위 순. 몇 장뿐인 차수(6차 4장)는 앞 차수에 붙인다 (대기열 계획: '6차 4장은 5차에 붙여 보면 됨').
- 묶음 폴더의 파일은 건드리지 않는다. 같은 이름의 순서 파일이 있으면 덮어쓴다 (다시 보기 묶음의 순서 파일은 그대로).
"""
import argparse
import csv
import json
from datetime import datetime
from pathlib import Path

R = Path(__file__).resolve().parent
DATA, QUEUE = R / "data", R / "queue"
SMALL_ROUND = 10  # 이보다 적은 장수의 차수는 앞 차수에 붙임


def full_name(short):
    if (DATA / short / "tiles.json").exists():
        return short
    hits = [d.name for d in DATA.iterdir() if d.name.startswith(short + "_") and (d / "tiles.json").exists()]
    if len(hits) != 1:
        raise SystemExit(f"묶음 '{short}' 을 하나로 못 찾음: {hits}")
    return hits[0]


def build(rows, small=SMALL_ROUND):
    """csv 줄 -> {묶음 이름: [항목, ...]} (항목: id, rank, round, block, label)."""
    per_round = {}
    for r in rows:
        per_round[int(r["차수"])] = per_round.get(int(r["차수"]), 0) + 1
    merge = {}  # 작은 차수 -> 붙일 차수
    for k in sorted(per_round):
        if per_round[k] < small and k > 1 and (k - 1) in per_round:
            merge[k] = merge.get(k - 1, k - 1)
    names = {}
    blocks = {}
    for r in rows:
        name = names.setdefault(r["묶음"], full_name(r["묶음"]))
        k = int(r["차수"])
        kb = merge.get(k, k)
        if kb == 1 and r.get("세션"):
            key, label = (1, "s" + r["세션"]), f"1차 세션 {r['세션']}"
        else:
            tail = [kk for kk, to in merge.items() if to == kb]
            key, label = (kb, name), f"{'·'.join(str(x) for x in [kb] + tail)}차"
        b = blocks.setdefault(key, {"label": label, "min": 10 ** 9, "items": []})
        b["min"] = min(b["min"], int(r["전체순위"]))
        b["items"].append((name, {"id": r["타일"], "rank": int(r["전체순위"]), "round": k}))
    out = {}
    for n, (key, b) in enumerate(sorted(blocks.items(), key=lambda kv: kv[1]["min"]), 1):
        for name, it in b["items"]:
            out.setdefault(name, []).append({**it, "block": n, "label": b["label"]})
    for name in out:
        out[name].sort(key=lambda it: (it["block"], it["rank"]))
    return out


def main():
    ap = argparse.ArgumentParser(description="보는 순서 파일 만들기")
    ap.add_argument("csv", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.csv, encoding="utf-8-sig")))
    out = build(rows)
    for name, items in out.items():
        tiles = {t["id"] for t in json.loads((DATA / name / "tiles.json").read_text(encoding="utf-8"))}
        miss = [it["id"] for it in items if it["id"] not in tiles]
        if miss:
            raise SystemExit(f"{name}: tiles.json 에 없는 타일 {len(miss)}개 (예: {miss[:3]})")
        blocks = {}
        for it in items:
            blocks.setdefault((it["block"], it["label"]), 0)
            blocks[(it["block"], it["label"])] += 1
        print(f"{name}: {len(items)}/{len(tiles)}장 - " + ", ".join(f"[{b}] {lab} {n}" for (b, lab), n in blocks.items()))
        if a.dry_run:
            continue
        QUEUE.mkdir(exist_ok=True)
        (QUEUE / f"{name}.json").write_text(json.dumps(
            {"출처": str(a.csv), "만든 때": f"{datetime.now():%Y-%m-%d %H:%M}", "items": items},
            ensure_ascii=False, indent=0), encoding="utf-8")


if __name__ == "__main__":
    main()
