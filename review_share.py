"""검수 묶음을 동료와 함께 판정하는 웹 페이지로 내보내고, 모인 판정을 합친다.

  python review_share.py build <묶음이름> <출력폴더>       # index.html + tiles.json + img/ (claude.ai 페이지로 올릴 파일)
  python review_share.py merge <묶음이름|폴더> <reviews>    # 동료 판정 + 내 판정(labels.json) -> 다수결 -> labels.json

- 페이지(app/share_review.html)는 사람마다 판정을 reviews/<그 사람 id> 문서 하나에 저장한다.
  다른 사람 판정은 화면에 안 보이고, 적게 판정된 사진부터 보여 준다 (여럿이 나눠도 겹치지 않게 시작).
  모델 정보(검증기 점수·그룹)는 페이지에 넣지 않는다 (판정에 영향을 주지 않게).
- reviews = 페이지의 reviews 문서들: 내려받은 폴더(reviews/<id>.json, 내용은 {"v": {타일: yes|no|skip},
  "k": {타일: joint|edge|other}, "owner": bool}) 또는 그 목록 JSON [{"id": ..., "v": ..., "k": ..., "owner": ...}].
  k = '아님'의 종류 (11/18, 아님인 사진만): joint 곧은 이음·거푸집선, edge 모서리·경계, other 그 밖. 예전 판 페이지 문서에는 없음.
- 합치기: 사진마다 균열/아님 표를 세어 많은 쪽, 같으면 'skip'(학습에서 빠짐). 모르겠음은 표로 안 셈.
  이 컴퓨터의 검수 화면 판정(labels.json)은 주인 한 표, 주인이 페이지에서도 판정했으면 페이지 쪽이 우선.
  주인 판정은 labels_owner.json, 지난번 합친 결과는 labels_merged.json 에 남긴다. 합친 뒤 이 컴퓨터에서 더 판정하면
  (labels.json 이 지난 결과와 달라진 칸) 다음 합치기 때 주인 판정으로 들어간다. 사람별 판정은 labels_reviewers.json.
  합치는 동안에는 이 컴퓨터의 검수 화면을 닫아 둔다 (열린 화면이 저장하면 합친 결과를 덮어씀).
- '아님'의 종류: 아님으로 합쳐진 사진만, '아님'이라 한 사람들의 종류 중 많은 쪽 (같으면 종류 없음 - 짐작하지 않음).
  주인 종류는 이 컴퓨터의 labels_kind.json (검수 화면 2·4·5 버튼), 판정과 같은 방식으로 labels_kind_owner.json /
  labels_kind_merged.json / labels_kind.json / labels_kind_reviewers.json 에 남긴다. 합친 뒤 이 컴퓨터에서 '아님'인 사진에
  종류만 눌러도 주인이 그 사진을 아님으로 판정한 것으로 센다.
"""
import base64
import json
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "retrain" / "data"
PAGE = HERE / "app" / "share_review.html"
KINDS = ("joint", "edge", "other")  # '아님'의 종류 (retrain/label_server.py 의 KINDS 와 같음)
KIND_KO = {"joint": "이음·거푸집선", "edge": "모서리·경계", "other": "그 밖"}


def jload(p, default=None):
    p = Path(p)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def jsave(o, p):
    Path(p).write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8")


def build(name, out):
    d, out = DATA / name, Path(out)
    tiles = jload(d / "tiles.json")
    (out / "img").mkdir(parents=True, exist_ok=True)
    rows = []
    for t in tiles:
        shutil.copy2(d / "img" / f"{t['id']}.jpg", out / "img" / f"{t['id']}.jpg")
        mask = base64.b64encode((d / "mask" / f"{t['id']}.png").read_bytes()).decode()
        rows.append({"id": t["id"], "elem": t.get("elem", ""), "gsd": round(t.get("gsd_mm") or 0.63, 3),
                     "mask": "data:image/png;base64," + mask})
    jsave({"set": name, "made": f"{datetime.now():%Y-%m-%d %H:%M}", "tiles": rows}, out / "tiles.json")
    shutil.copy2(PAGE, out / "index.html")
    by = Counter(r["elem"] for r in rows)
    print(f"{out}: 사진 {len(rows)}장 ({', '.join(f'{e} {n}' for e, n in by.items())}), "
          f"tiles.json {(out / 'tiles.json').stat().st_size // 1024} KB")


def load_reviews(p):
    p = Path(p)
    if p.is_dir():
        files = sorted((p / "reviews").glob("*.json")) or sorted(p.glob("*.json"))
        return [{"id": f.stem, **jload(f, {})} for f in files]
    return jload(p, [])


def merge(name, reviews_path):
    d = Path(name) if Path(name).is_dir() else DATA / name
    tiles = [t["id"] for t in jload(d / "tiles.json")]
    labels, last = jload(d / "labels.json", {}), jload(d / "labels_merged.json")
    if last is None:  # 처음 합침: labels.json 은 전부 주인 판정
        owner = dict(labels)
    else:  # 지난 결과와 달라진 칸만 그 뒤에 주인이 판정한 것
        owner = {**jload(d / "labels_owner.json", {}), **{t: v for t, v in labels.items() if last.get(t) != v}}
    # '아님'의 종류도 같은 방식: 처음이면 labels_kind.json 이 전부 주인 것, 그 뒤엔 지난 합친 결과와 달라진 칸만 주인이 새로 누른 것
    kinds, klast = jload(d / "labels_kind.json", {}), jload(d / "labels_kind_merged.json")
    if klast is None:
        owner_k = {t: k for t, k in kinds.items() if k in KINDS}
    else:
        owner_k = {**jload(d / "labels_kind_owner.json", {}),
                   **{t: k for t, k in kinds.items() if k in KINDS and klast.get(t) != k}}
    for t in owner_k:  # 합친 뒤 '아님'인 사진에 종류만 누른 것 = 주인도 아님으로 판정
        if labels.get(t) == "no" and t not in owner:
            owner[t] = "no"
    reviews = load_reviews(reviews_path)
    voters, kvoters = {"owner": dict(owner)}, {}
    for r in reviews:
        v = {k: x for k, x in (r.get("v") or {}).items() if x in ("yes", "no", "skip")}
        k = {t: x for t, x in (r.get("k") or {}).items() if v.get(t) == "no" and x in KINDS}
        if r.get("owner"):
            voters["owner"].update(v)
            for t in v:  # 주인이 페이지에서 다시 판정한 사진은 종류도 페이지 것 (없으면 지움)
                owner_k.pop(t, None)
            owner_k.update(k)
        elif v:
            voters[r["id"]] = v
            kvoters[r["id"]] = k
    owner_k = {t: k for t, k in owner_k.items() if voters["owner"].get(t) == "no"}
    kvoters["owner"] = owner_k
    per = {t: {who: v[t] for who, v in voters.items() if t in v} for t in tiles}
    merged, split = {}, []
    for t, votes in per.items():
        c = Counter(votes.values())
        if not votes:
            continue
        merged[t] = "yes" if c["yes"] > c["no"] else "no" if c["no"] > c["yes"] else "skip"
        if c["yes"] and c["no"]:
            split.append(t)
    # 아님으로 합쳐진 사진의 종류: '아님'이라 한 사람들의 종류 중 많은 쪽, 같으면 종류 없음
    kmerged, kper, ksplit = {}, {}, 0
    for t, votes in per.items():
        if merged.get(t) != "no":
            continue
        ks = {who: kvoters.get(who, {}).get(t) for who, x in votes.items() if x == "no"}
        ks = {who: k for who, k in ks.items() if k}
        if not ks:
            continue
        kper[t] = ks
        top = Counter(ks.values()).most_common(2)
        if len(top) == 1 or top[0][1] > top[1][1]:
            kmerged[t] = top[0][0]
        else:
            ksplit += 1
    jsave(owner, d / "labels_owner.json")
    jsave(merged, d / "labels_merged.json")
    jsave(merged, d / "labels.json")
    jsave(per, d / "labels_reviewers.json")
    jsave(owner_k, d / "labels_kind_owner.json")
    jsave(kmerged, d / "labels_kind_merged.json")
    jsave(kmerged, d / "labels_kind.json")
    jsave(kper, d / "labels_kind_reviewers.json")
    n_people = sum(1 for v in voters.values() if v)
    multi = sum(1 for v in per.values() if len(v) >= 2)
    agree = [t for t in tiles if len(per[t]) >= 2 and t not in split]
    print(f"{name}: 판정한 전문가 {n_people}명 (주인 포함), 판정된 사진 {len(merged)}/{len(tiles)}, "
          f"2명 이상 본 사진 {multi} (의견 일치 {len(agree)}, 갈림 {len(split)})")
    print(f"  합친 결과: {dict(Counter(merged.values()))} -> {d / 'labels.json'}")
    n_no, kc = sum(v == "no" for v in merged.values()), Counter(kmerged.values())
    print(f"  아님 {n_no}장의 종류: " + ", ".join(f"{KIND_KO[k]} {kc[k]}" for k in KINDS)
          + f" (종류가 갈림 {ksplit}, 종류 없음 {n_no - len(kmerged) - ksplit}) -> {d / 'labels_kind.json'}")
    for k, (who, v) in enumerate((w, v) for w, v in voters.items() if v):
        print(f"  {'주인' if who == 'owner' else f'동료 {k}'}: {len(v)}장 {dict(Counter(v.values()))}")


if __name__ == "__main__":
    if len(sys.argv) < 4 or sys.argv[1] not in ("build", "merge"):
        raise SystemExit(__doc__)
    (build if sys.argv[1] == "build" else merge)(sys.argv[2], sys.argv[3])
