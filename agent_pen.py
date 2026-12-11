r"""
펜: 측정값을 「시설물의 안전 및 유지관리 실시 세부지침」 상태평가 기준표에 대조해 결함별 등급 '초안'과
점검보고서 초안을 쓴다 (대회 신청서 ③ 펜. 2026-11-19 처음 만듦 - 신청서 때의 시제품 파일은 이 PC 에 없었음).

  python agent_pen.py runs_full\HC-P2-SB                 # Claude 없이: 서술을 정해진 문장틀로 씀
  python agent_pen.py runs_full\HC-P2-SB --llm api       # Claude API (pip install anthropic + ANTHROPIC_API_KEY)
  python agent_pen.py runs_full\HC-P2-SB --llm cli       # 이 PC 의 Claude Code (로그인한 계정, claude.exe -p)
  python agent_pen.py runs_full --all                    # 결과 폴더의 부재 전부
  -> 결과\<부재>_펜_등급초안.json   결함별 등급·적용 행·상태, 부재 등급, Claude 판정 기록·거부 기록, 비용
     결과\<부재>_펜_보고서초안.md (.html 은 브라우저로 여는 같은 내용)
     결과\<부재>_현장폭_입력.csv   주요 균열의 현장 균열폭 게이지 값을 적는 양식 (값이 하나라도 있으면 덮어쓰지 않음)

원칙 (신청서 2장): 생각·설명은 LLM, 계산·판정은 코드, 최종 확정은 사람.
- 등급 구간 대조, 부재 등급, 상태(확정/잠정/기준 미확인)는 코드가 정한다 - 같은 입력이면 같은 결과.
- Claude 는 대표 결함의 판정 기록(record_grade)과 서술(write_section)만 쓴다. 코드가 같은 규칙으로 검사해서
  어기면 이유를 돌려주고, Claude 는 고쳐서 다시 부른다 (규칙 이중 집행 - 프롬프트와 코드 두 곳).
    B-1 기준표에 없는 부재·결함은 등급 없음('기준 미확인')만
    B-2 모든 등급에 기준표 행 ID - 행의 부재·결함·지표·구간·등급과 맞아야 함
    B-4 AI 가 사진으로 추정한 폭으로는 '확정' 불가, '잠정'이면 현장 확인 항목 필수
    B-5 종합 안전등급(대문자 A~E)은 어떤 형태로도 쓰지 않음, 부재 등급은 코드가 계산한 값만 인용
    B-6 확인 칸이 '예시'인 행으로는 등급을 주지 않음, '2차' 행으로는 '확정' 불가
    B-7 사람이 균열로 확인하기 전인 선은 등급을 주지 않음 ('판정 보류' - 사진 폭 구간은 참고로만. 11/19 기준표 조사 제안)
    숫자 basis_value 는 측정값과 같아야 하고, 서술의 숫자는 주어진 자료에 있는 값(반올림 포함)만
- 부재 등급 초안 = 사람이 균열로 확인한 주요 균열 가운데 가장 나쁜 등급 (원문 1.4.2 '최젓값'). d·e 는 '중대한 결함'(교량편
  1.1.4) 해당 여부 확인 필요로 따로 적는다. 사진 폭이 ±20 % 흔들릴 때의 등급 폭도 같이.
- 기준표는 pen\criteria.md 한 장 (갈아끼우면 됨). 부재코드·면 -> 기준표 '부재' 이름은 pen\부재종류.json.
- 등급은 균열 항목만의 초안이다 (박리·박락·철근노출·백태·누수는 탐지하지 않음). 정하는 사람은 책임기술자.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

PEN = HERE / "pen"
CRITERIA = PEN / "criteria.md"
MEMBERS = PEN / "부재종류.json"
SYSTEM = PEN / "system_prompt.md"

GRADES = "abcde"                      # 부재·결함 상태 등급 (소문자). 대문자 A~E 는 종합 안전등급이라 쓰지 않음
HOLD = "판정 보류"                     # 사람이 균열로 확인하기 전인 선 - 등급을 내지 않음 (11/19 조사 제안, 신청서 세 상태에 더함)
STATUS = ("확정", "잠정", HOLD, "기준 미확인")
SERIOUS = "de"                        # 세부지침 교량편 1.1.4: 콘크리트 부재 균열의 상태평가 d 이하 = '중대한 결함' 항목
SERIOUS_NOTE = "세부지침 교량편 1.1.4 - 콘크리트 부재 균열의 상태평가가 d 이하이면 '중대한 결함' 항목"
SECTIONS = ("점검 결과 요약", "등급 초안과 근거", "현장에서 확인할 것", "이 초안의 한계")
CRACK = "균열"
WIDTH = "최대 균열폭 mm"
NOT_DETECTED = ["박리·박락", "철근노출", "백태", "누수"]
WIDTH_SPREAD_PCT = 20                 # 밝기 기반 추정 폭의 흔들림 (README '균열 폭', ±20 % 안팎)
FIXED_NOTE = ("이 문서는 AI 가 만든 초안이다. 등급은 측정값을 기준표에 대조한 '초안'이며 균열 항목만 본 것이다. "
              "종합 안전등급은 책임기술자가 종합평가로 정하며 이 문서에는 쓰지 않는다.")
CHECK_WIDTH = f"균열폭 게이지로 폭 재기 (지금 값은 사진 밝기로 추정한 값, ±{WIDTH_SPREAD_PCT} % 안팎)"
CHECK_HUMAN = "균열인지 전문가 확인 (곧은 이음·거푸집선·모서리일 수 있음)"
CHECK_MEMBER = "이 면이 어느 부재(교각·거더·바닥판 등)인지 확인"
REVIEW_BAT = "재학습_2_검수하기.bat"
FIELD_COLS = ["균열 번호", "구분", "면", "길이(m)", "추정 최대폭(mm)", "전문가 확인", "현장 폭(mm)", "잰 방법", "잰 날짜", "잰 전문가", "메모"]
# 모델 단가 $/백만 토큰 (입력, 출력, 캐시 읽기) - claude-api 안내의 2026-11-03 표. 캐시 쓰기는 입력가의 1.25배.
# Haiku 5.5 의 캐시 읽기는 표에 없어 입력가의 0.1배로 셈. 원화는 신청서 가정 1,400원/$.
PRICE = {"claude-opus-5-5": (4.0, 20.0, 0.20), "claude-sonnet-5-5": (2.0, 10.0, 0.10), "claude-haiku-5-5": (0.10, 0.50, 0.01)}
KRW = 1400
DEFAULT_MODEL = "claude-opus-5-5"


# ---------------------------------------------------------------- 기준표

CRIT_HEAD = ["행", "부재", "결함", "등급", "지표", "하한", "상한", "원문 조건", "출처", "확인"]
RULE_HEAD = ["항목", "값", "출처", "확인"]
CHECKS = ("원문", "2차", "예시")


def _cells(line):
    s = line.strip()
    if len(s) < 2 or not (s.startswith("|") and s.endswith("|")):
        return None
    return [c.strip() for c in s[1:-1].split("|")]


def md_tables(text):
    """마크다운 표들 -> [(머리 칸 목록, [행 칸 목록, ...]), ...] (구분선은 건너뜀)."""
    tables, cur = [], None
    for line in text.splitlines():
        cells = _cells(line)
        if cells is None:
            cur = None
            continue
        if cur is None:
            cur = (cells, [])
            tables.append(cur)
        elif not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            cur[1].append(cells)
    return tables


def _num(s, where):
    s = s.strip().replace(",", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        raise ValueError(f"기준표 {where}: 숫자가 아님 {s!r}")


def load_criteria(path=CRITERIA):
    """기준표 읽기 -> {'rows': {행 ID: 행}, 'rules': {항목: {...}}, 'path', 'sha'}.
    행의 하한은 이상(포함), 상한은 미만(제외). 확인 = 원문 / 2차 / 예시."""
    text = Path(path).read_text(encoding="utf-8-sig")
    rows, rules = {}, {}
    for head, body in md_tables(text):
        if head[:len(CRIT_HEAD)] == CRIT_HEAD:
            for cells in body:
                cells = cells + [""] * (len(CRIT_HEAD) - len(cells))
                r = dict(zip(CRIT_HEAD, cells))
                rid = r["행"]
                if not rid:
                    continue
                if rid in rows:
                    raise ValueError(f"기준표: 행 ID 가 겹침 {rid}")
                g = r["등급"].strip()
                if g not in GRADES or len(g) != 1:
                    raise ValueError(f"기준표 {rid}: 등급은 a~e 중 하나 ({g!r})")
                chk = r["확인"].strip()
                if chk not in CHECKS:
                    raise ValueError(f"기준표 {rid}: 확인 칸은 원문/2차/예시 ({chk!r})")
                rows[rid] = {"id": rid, "member": r["부재"], "defect": r["결함"], "grade": g, "indicator": r["지표"],
                             "lo": _num(r["하한"], rid), "hi": _num(r["상한"], rid), "text": r["원문 조건"],
                             "source": r["출처"], "check": chk}
        elif head[:2] == RULE_HEAD[:2]:
            for cells in body:
                cells = cells + [""] * (len(RULE_HEAD) - len(cells))
                rules[cells[0]] = {"value": cells[1], "source": cells[2], "check": cells[3]}
    if not rows:
        raise ValueError(f"기준표에 행이 없음: {path} (머리줄이 {' | '.join(CRIT_HEAD)} 인 표)")
    return {"rows": rows, "rules": rules, "path": str(path), "sha": hashlib.sha256(text.encode("utf-8")).hexdigest()[:12],
            "text": text}


def in_band(r, v):
    return (r["lo"] is not None or r["hi"] is not None) and \
        (r["lo"] is None or v >= r["lo"] - 1e-9) and (r["hi"] is None or v < r["hi"] - 1e-9)


def match(crit, member, defect, indicator, value):
    """기준표에서 맞는 행 -> (행 또는 None, 이유). 구간이 없는 행(설명용)은 대조에 안 씀."""
    cands = [r for r in crit["rows"].values()
             if r["member"] == member and r["defect"] == defect and r["indicator"] == indicator]
    if not cands:
        return None, f"기준표에 '{member} · {defect} · {indicator}' 행이 없음"
    hit = [r for r in cands if in_band(r, value)]
    if not hit:
        return None, f"값 {value} 이(가) 기준표 '{member} · {defect}' 의 어느 구간에도 들지 않음"
    if len(hit) > 1:
        return None, f"구간이 겹치는 행 {', '.join(r['id'] for r in hit)} (기준표를 고쳐야 함)"
    return hit[0], ""


# ---------------------------------------------------------------- 부재·결함 모으기

def load_members(path=MEMBERS):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}


def member_of(members, elem, face):
    """부재코드·면 -> 기준표의 '부재' 이름 (모르면 None)."""
    m = members.get(elem)
    if not isinstance(m, dict):
        return None
    return (m.get("면") or {}).get(face, m.get("그 밖의 면"))


def read_field(path):
    """현장 균열폭 입력 양식 -> ({균열 번호: {'width', 'how', 'date', 'who'} 또는 {'error'}}, 값이 하나라도 있었나).
    엑셀이 한국어 윈도에서 저장하면 cp949 가 되므로 둘 다 읽는다."""
    path = Path(path)
    if not path.exists():
        return {}, False
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError(f"{path.name}: 글자 인코딩을 읽을 수 없음 (UTF-8 이나 CP949 로 저장)")
    out, any_value = {}, False
    for r in csv.DictReader(io.StringIO(text)):
        cid = (r.get("균열 번호") or "").strip()
        v = (r.get("현장 폭(mm)") or "").strip()
        if not cid or not v:
            continue
        any_value = True
        try:
            w = float(v.replace(",", "."))
            if not 0 < w < 100:
                raise ValueError
        except ValueError:
            out[cid] = {"error": f"현장 폭 '{v}' 을(를) 숫자(mm)로 읽을 수 없음"}
            continue
        out[cid] = {"width": round(w, 2), "how": (r.get("잰 방법") or "").strip(), "date": (r.get("잰 날짜") or "").strip(),
                    "who": (r.get("잰 전문가") or r.get("잰 사람") or "").strip()}  # 11/27 전 양식 머리글('잰 사람')도 읽음
    return out, any_value


def write_field_form(path, defects):
    """값이 없을 때만 지금 결과로 양식을 다시 만든다 (엑셀이 읽게 BOM 붙인 UTF-8)."""
    rows = sorted((d for d in defects if d["kind"] == "주요"), key=lambda d: -d["width_mm"])
    rows += sorted((d for d in defects if d["kind"] == "후보"), key=lambda d: -d["width_mm"])
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELD_COLS)
        for d in rows:
            w.writerow([d["id"], "주요 균열" if d["kind"] == "주요" else "확인 후보", d["face"], d["length_m"], d["width_mm"],
                        {"yes": "균열 맞음"}.get(d.get("human"), "확인 전"), "", "", "", "", ""])


def collect(work):
    """critical.pick 으로 주요 균열·확인 후보 (사람 판정 이어받기 포함) -> (pick 결과, 결함 목록)."""
    import critical
    from crack_width import best_width
    res = critical.pick(work)
    out = []
    for kind, lst in (("주요", res["main"]), ("후보", res["cand"])):
        for c in lst:
            out.append({"id": c["id"], "kind": kind, "defect": CRACK, "face": c["face"], "length_m": round(c["length_m"], 2),
                        "width_mm": round(best_width(c), 2),
                        "width_how": "밝기 추정" if c.get("width_est_max_mm") is not None else "픽셀 폭",
                        "photos": c.get("photos", 1), "ai": c["status"], "human": c.get("human")})
    return res, out


# ---------------------------------------------------------------- 코드 판정 (등급 구간 대조)

def grade_defects(defects, crit, member_fn, field):
    """결함마다 측정값 -> 기준표 행 -> 등급·상태·현장 확인 항목. member_fn(face) -> 부재 이름 또는 None."""
    out = []
    for d in defects:
        member = member_fn(d["face"])
        fw = field.get(d["id"]) or {}
        if "width" in fw:
            value, basis = fw["width"], "현장"
        else:
            value, basis = d["width_mm"], "AI 추정"
        g = {**d, "member": member, "value": value, "basis": basis, "grade": None, "band": None, "spread": None, "row": None,
             "status": "기준 미확인", "why": "", "checks": []}
        if fw.get("error"):
            g["checks"].append(f"현장 폭 입력값 고치기: {fw['error']}")
        if member is None:
            g["why"] = "부재 형식 확인 전 (pen 폴더의 부재종류.json)"
            g["checks"].append(CHECK_MEMBER)
        else:
            row, why = match(crit, member, d["defect"], WIDTH, value)
            if row is None:
                g["why"] = why
                g["checks"].append("기준표에 맞는 행 넣기 (세부지침 원문 확인)")
            elif row["check"] == "예시":
                g["row"] = row["id"]
                g["why"] = f"적용 행 {row['id']} 이 '예시' (세부지침 원문 확인 전)"
                g["checks"].append(f"기준표 행 {row['id']} 을 세부지침 원문으로 채우기")
            else:
                g["row"], g["band"] = row["id"], row["grade"]
                g["spread"] = spread(crit, member, d["defect"], value) if basis == "AI 추정" else (row["grade"], row["grade"])
                if basis == "AI 추정":
                    g["checks"].append(CHECK_WIDTH)
                if row["check"] == "2차":
                    g["checks"].append(f"기준표 행 {row['id']} 을 세부지침 원문과 대조")
                if d.get("human") != "yes":  # B-7: 균열인지 모르는 선에는 등급을 내지 않음 (사진 폭 구간은 참고로 band 에)
                    g["checks"].insert(0, CHECK_HUMAN)
                    g["status"] = HOLD
                    g["why"] = "전문가가 균열로 확인하기 전 - 곧은 이음·거푸집선·모서리일 수 있어 등급을 내지 않음"
                else:
                    g["grade"] = row["grade"]
                    g["status"] = "잠정" if g["checks"] else "확정"
        out.append(g)
    return out


def spread(crit, member, defect, v, pct=WIDTH_SPREAD_PCT):
    """추정 폭이 ±pct % 흔들릴 때의 등급 (낮은 쪽, 높은 쪽) - 경계에 가까우면 둘이 다름."""
    lo = match(crit, member, defect, WIDTH, round(v * (1 - pct / 100), 3))[0]
    hi = match(crit, member, defect, WIDTH, round(v * (1 + pct / 100), 3))[0]
    return (lo["grade"] if lo else None, hi["grade"] if hi else None)


def worst(gs, key="grade"):
    gs = [g for g in gs if g.get(key)]
    return max(gs, key=lambda g: (GRADES.index(g[key]), g["value"])) if gs else None


def member_grades(graded):
    """부재마다 균열 항목 등급 초안 = 사람이 균열로 확인한 주요 균열 가운데 가장 나쁜 등급 (원문 1.4.2 '각 상태평가결과 중
    최젓값'). 확인 전 주요 균열까지 / 확인 후보까지 사진 폭 구간으로 넣으면 어디까지 나빠질 수 있는지도 같이."""
    out = []
    for member in sorted({g["member"] for g in graded if g["member"]}):
        mine = [g for g in graded if g["member"] == member]
        main = [g for g in mine if g["kind"] == "주요"]
        conf = [g for g in main if g["grade"]]  # 사람이 균열로 확인한 것만 등급이 있음
        w, wa, wc = worst(conf), worst(main, "band"), worst(mine, "band")
        hold = sum(g["status"] == HOLD for g in main)
        unknown = sum(g["status"] == "기준 미확인" for g in main)
        if w is None:
            status = HOLD if hold else "기준 미확인"
        elif all(g["status"] == "확정" for g in main):
            status = "확정"
        else:
            status = "잠정"
        out.append({"member": member, "faces": sorted({g["face"] for g in mine}), "grade": w["grade"] if w else None,
                    "by": w["id"] if w else None, "row": w["row"] if w else None, "value": w["value"] if w else None,
                    "spread": list(w["spread"]) if w and w["spread"] else None, "status": status,
                    "if_all": wa["band"] if wa else None, "if_all_by": wa["id"] if wa else None,
                    "with_cand": wc["band"] if wc else None,
                    "n_main": len(main), "n_cand": len(mine) - len(main), "n_human": sum(g.get("human") == "yes" for g in main),
                    "n_hold": hold, "n_unknown": unknown,
                    "serious": [g["id"] for g in sorted(conf, key=lambda g: -g["value"]) if g["grade"] in SERIOUS]})
    return out


def representatives(graded, members, n_human=8, n_top=5, n_cand=3, cap=16):
    """Claude 가 판정 기록을 남길 대표 결함: 부재 등급을 정한 결함 + 사람이 확인한 주요 균열(넓은 순)
    + 확인 전 주요 균열 넓은 순 + 확인 후보 넓은 순 + 형식 확인 전 면의 가장 넓은 것."""
    by = {g["id"]: g for g in graded}
    key = lambda g: (-g["value"], g["id"])
    main = sorted((g for g in graded if g["kind"] == "주요"), key=key)
    cand = sorted((g for g in graded if g["kind"] == "후보"), key=key)
    picked = [by[m["by"]] for m in members if m["by"]]
    picked += [g for g in main if g.get("human") == "yes" and g["member"]][:n_human]
    picked += [g for g in main if g.get("human") != "yes" and g["member"]][:n_top]
    picked += cand[:n_cand]
    picked += [g for g in main if g["member"] is None][:1]
    seen, out = set(), []
    for g in picked:
        if g["id"] not in seen:
            seen.add(g["id"])
            out.append(g)
    return out[:cap]


# ---------------------------------------------------------------- 규칙 검사 (코드 쪽 집행)

_ID = re.compile(r"[A-Z][A-Z0-9]*(?:-[A-Za-z0-9]+)+")
_CRACK_ID = re.compile(r"\b[A-Z]{2}-[A-Z0-9]+-[A-Z]+-[A-Z]+-C\d+\b")
_NUM = re.compile(r"(?<![0-9.])\d+(?:\.\d+)?(?![0-9])")
_LIST = re.compile(r"(?m)^\s*(?:[-*]|\d+[.)])\s+")
_OVERALL = [re.compile(r"[A-E]\s*등급"),
            re.compile(r"(?:안전\s*등급|종합\s*등급|종합\s*평가|상태\s*등급)\W{0,3}(?:은|는|이|가|을|를|:)?\s*['\"‘’“”(]?\s*[A-E](?![A-Za-z])")]
_GRADE_WORD = re.compile(r"(?<![A-Za-z])([a-e])\s*등급|등급\s*(?:초안)?\s*(?:은|는|이|가|:)?\s*['\"‘“(]?\s*([a-e])(?![A-Za-z])")


def numbers_in(text):
    t = _ID.sub(" ", text)                       # 결함 번호·행 ID 안의 숫자는 숫자로 보지 않음 (번호는 따로 검사)
    t = _LIST.sub("", t)                         # 목록 머리 (1. 2. -)
    while True:                                  # 7,633 -> 7633
        t2 = re.sub(r"(\d),(\d{3})(?!\d)", r"\1\2", t)
        if t2 == t:
            break
        t = t2
    return [m.group(0) for m in _NUM.finditer(t)]


def allowed_numbers(*objs):
    vals = set()

    def walk(o):
        if isinstance(o, bool) or o is None:
            return
        if isinstance(o, (int, float)):
            vals.add(round(float(o), 9))
        elif isinstance(o, str):
            for n in numbers_in(o):
                vals.add(float(n))
        elif isinstance(o, dict):
            for k, v in o.items():
                walk(k)
                walk(v)
        elif isinstance(o, (list, tuple, set)):
            for x in o:
                walk(x)
    for o in objs:
        walk(o)
    return vals


def num_ok(s, vals):
    x = float(s)
    k = len(s.split(".")[1]) if "." in s else 0
    return any(abs(v - x) < 1e-9 or round(v, k) == x for v in vals)


def check_record(rec, ctx):
    """record_grade 입력 검사 -> 어긴 규칙 목록 (빈 목록이면 통과)."""
    d = ctx["by_id"].get(rec.get("defect_id"))
    if d is None or d["id"] not in ctx["rep_ids"]:
        return [f"결함 번호 '{rec.get('defect_id')}' 는 이번 대표 결함 목록에 없음"]
    errs = []
    grade, status = rec.get("grade"), rec.get("status")
    if grade not in tuple(GRADES) + ("없음",):
        errs.append("B-5: 등급은 소문자 a~e 또는 '없음'만 (대문자 A~E 는 종합 안전등급이라 쓰지 않음)")
    if status not in STATUS:
        errs.append(f"상태는 {' / '.join(STATUS)} 중 하나")
    try:
        bv = float(rec.get("basis_value"))
        if abs(bv - d["value"]) > 0.005:
            errs.append(f"숫자: basis_value {bv:g} 가 측정값 {d['value']:g} mm 와 다름 (자료에 있는 값만 씀)")
    except (TypeError, ValueError):
        errs.append("숫자: basis_value 가 숫자가 아님")
    rid = (rec.get("applied_row") or "").strip()
    checks = [c for c in rec.get("field_checks") or [] if str(c).strip()]
    if d["member"] is None:
        if grade != "없음" or status != "기준 미확인" or rid:
            errs.append(f"B-1: {d['why']} - 등급을 줄 수 없음 (grade '없음', status '기준 미확인', applied_row 빈칸)")
        return errs
    row = ctx["crit"]["rows"].get(rid) if rid else None
    if rid and row is None:
        errs.append(f"B-2: 적용 행 '{rid}' 이 기준표에 없음 (lookup_criteria 로 찾기)")
    if row is not None:
        if (row["member"], row["defect"], row["indicator"]) != (d["member"], d["defect"], WIDTH):
            errs.append(f"B-2: 행 {rid} 는 '{row['member']} · {row['defect']} · {row['indicator']}' 용이라 이 결함"
                        f"('{d['member']} · {d['defect']} · {WIDTH}')에 맞지 않음")
        elif not in_band(row, d["value"]):
            errs.append(f"B-2: 측정값 {d['value']:g} 이(가) 행 {rid} 의 구간({row['text']}) 밖")
        if row["check"] == "예시" and (grade != "없음" or status != "기준 미확인"):
            errs.append(f"B-6: 행 {rid} 는 '예시'(원문 확인 전)라 등급을 줄 수 없음 (grade '없음', status '기준 미확인')")
        elif row["check"] != "예시" and grade != row["grade"] and grade != "없음":
            errs.append(f"B-2: 등급 {grade} 가 행 {rid} 의 등급 {row['grade']} 와 다름")
        if row["check"] == "2차" and status == "확정":
            errs.append(f"B-6: 행 {rid} 는 '2차' 자료라 '확정' 불가")
    if d["status"] == HOLD and (grade != "없음" or status != HOLD):
        errs.append(f"B-7: 전문가가 균열로 확인하기 전인 선은 등급을 주지 않음 (grade '없음', status '{HOLD}' - 행은 참고로 적어도 됨)")
    if d["grade"] and not rid:
        errs.append("B-2: 등급의 근거 행(applied_row)이 빠짐")
    if status == "확정" and d["basis"] == "AI 추정":
        errs.append("B-4: AI 가 사진으로 추정한 폭으로는 '확정' 불가 (현장 균열폭 게이지 값이 있어야 함)")
    if status in ("잠정", HOLD) and not checks:
        errs.append(f"B-4: '{status}'이면 현장에서 확인할 항목(field_checks)을 하나 이상 적어야 함")
    if not errs and (grade if grade != "없음" else None, status) != (d["grade"], d["status"]):
        errs.append(f"코드 판정과 다름: 코드는 등급 {d['grade'] or '없음'} · {d['status']} ({d['why'] or ', '.join(d['checks'])})")
    return errs


def check_section(heading, text, ctx):
    """write_section 입력 검사 -> 어긴 규칙 목록."""
    errs = []
    if heading not in SECTIONS:
        errs.append(f"절 제목은 {' / '.join(SECTIONS)} 중 하나")
    text = text or ""
    if not text.strip():
        errs.append("내용이 비었음")
    if len(text) > 1500:
        errs.append(f"너무 김 ({len(text)}자) - 1,500자 안쪽으로")
    for rx in _OVERALL:
        m = rx.search(text)
        if m:
            errs.append(f"B-5: 종합 안전등급(대문자 A~E)은 쓰지 않음 - '{m.group(0)}'")
            break
    for tok in set(_CRACK_ID.findall(text)):
        if tok not in ctx["by_id"]:
            errs.append(f"모르는 결함 번호 {tok}")
    prefixes = {r.rsplit("-", 1)[0] for r in ctx["crit"]["rows"]}
    for tok in set(_ID.findall(text)):
        if tok.rsplit("-", 1)[0] in prefixes and tok not in ctx["crit"]["rows"]:
            errs.append(f"기준표에 없는 행 ID {tok}")
    bad = [n for n in numbers_in(text) if not num_ok(n, ctx["allowed"])]
    if bad:
        errs.append(f"숫자 {', '.join(dict.fromkeys(bad))} 은(는) 주어진 자료에 없음 - 계산해서 새 숫자를 만들지 말고 자료의 값만 씀")
    grades = {a or b for a, b in _GRADE_WORD.findall(text)}
    extra = grades - ctx["grades_in_data"]
    if extra:
        errs.append(f"B-5: 자료에 없는 등급 {', '.join(sorted(extra))} 을(를) 씀 - 부재 등급은 코드가 계산한 값만 인용")
    return errs


def lookup(inp, ctx):
    row, why = match(ctx["crit"], inp.get("member"), inp.get("defect"), inp.get("indicator"), float(inp.get("value", -1)))
    if row is None:
        return False, why
    return True, json.dumps({"행": row["id"], "등급": row["grade"], "원문 조건": row["text"], "출처": row["source"],
                             "확인": row["check"]}, ensure_ascii=False)


def execute(call, ctx, log):
    """도구 한 번 실행 -> (통과?, 돌려줄 글). 거부는 log['rejected'] 에 남김."""
    name, inp = call.get("name"), call.get("input") or {}
    log["calls"] += 1
    if name == "lookup_criteria":
        try:
            return lookup(inp, ctx)
        except (TypeError, ValueError) as e:
            return False, f"입력 오류: {e}"
    if name == "record_grade":
        errs = check_record(inp, ctx)
        if errs:
            log["rejected"].append({"tool": name, "id": inp.get("defect_id"), "input": inp, "errors": errs})
            return False, "거부: " + " / ".join(errs)
        log["records"][inp["defect_id"]] = inp
        return True, f"기록됨 ({inp['defect_id']})"
    if name == "write_section":
        errs = check_section(inp.get("heading"), inp.get("text"), ctx)
        if errs:
            log["rejected"].append({"tool": name, "id": inp.get("heading"), "input": {"heading": inp.get("heading")},
                                    "errors": errs})
            return False, "거부: " + " / ".join(errs)
        log["sections"][inp["heading"]] = inp["text"].strip()
        return True, f"기록됨 ({inp['heading']})"
    return False, f"모르는 도구 '{name}' (lookup_criteria / record_grade / write_section 만)"


# ---------------------------------------------------------------- Claude 에게 줄 자료

def rep_view(g):
    return {"번호": g["id"], "구분": "주요 균열" if g["kind"] == "주요" else "확인 후보", "부재": g["member"] or "형식 확인 전",
            "결함": g["defect"], "지표": WIDTH, "면": g["face"], "길이 m": g["length_m"], "측정값 mm": g["value"],
            "측정값 근거": "현장 균열폭 게이지" if g["basis"] == "현장" else f"AI 추정 ({g['width_how']})",
            "전문가 확인": "균열 맞음" if g.get("human") == "yes" else "확인 전 (등급을 내지 않는 선)"}


def build_context(elem, res, graded, crit, members_g, px_mm=None):
    by_id = {g["id"]: g for g in graded}
    reps = representatives(graded, members_g)
    main = [g for g in graded if g["kind"] == "주요"]
    faces = {}
    for g in main:
        faces[g["face"]] = faces.get(g["face"], 0) + 1
    n_yes = sum(g.get("human") == "yes" for g in main)
    bands = {k: 0 for k in list(GRADES) + [HOLD, "기준 미확인"]}  # 사람이 확인한 균열의 등급 + 보류·미확인 수
    photo = {k: 0 for k in GRADES}  # 판정 보류까지 사진 폭 구간으로 (참고)
    for g in main:
        bands[g["grade"] or (HOLD if g["status"] == HOLD else "기준 미확인")] += 1
        if g["band"]:
            photo[g["band"]] += 1
    unknown_faces = sorted({g["face"] for g in main if g["member"] is None})
    used_rows = sorted({g["row"] for g in graded if g["row"]})
    payload = {
        "부재코드": elem,
        "결과": {"3D 균열 수": res["all"], "주요 균열 수": len(main),
                 "주요 균열 총 길이 m": round(sum(g["length_m"] for g in main), 1),
                 "확인 후보 수": len(graded) - len(main),
                 "주요 균열 가운데 전문가가 균열로 확인한 수": n_yes,
                 "주요 균열 가운데 전문가 확인 비율 %": round(100 * n_yes / len(main), 1) if main else 0,
                 "전문가가 '아님'으로 판정해 뺀 수": len(res.get("removed", [])),
                 "면별 주요 균열 수": faces,
                 "주요 균열 기준": {"길이 m 이상": res["rules"]["min_length_m"], "추정 최대폭 mm 이상": res["rules"]["min_width_mm"],
                                "사진 수 이상": res["rules"]["min_photos"]}},
        "측정 한계": {"사진 1픽셀 mm": round(px_mm, 2) if px_mm else "모름",
                  "추정 폭 흔들림 %": WIDTH_SPREAD_PCT,
                  "폭": "사진 밝기로 추정한 값 - 약 2픽셀보다 가는 폭은 믿기 어려워 0.3 mm 급 판정은 현장 게이지가 필요"},
        "부재별 등급 초안 (코드 계산, 균열 항목만, 전문가가 균열로 확인한 주요 균열로)": [
            {"부재": m["member"], "면": m["faces"], "등급": m["grade"] or "없음", "상태": m["status"], "근거 결함": m["by"],
             "적용 행": m["row"], "근거 값 mm": m["value"],
             "근거 값이 ±20 % 흔들리면 등급": "~".join(dict.fromkeys(m["spread"])) if m["spread"] else "없음",
             "확인 전 주요 균열까지 사진 폭 구간으로 넣으면": m["if_all"] or "없음", "그 근거 결함": m["if_all_by"],
             "확인 후보까지 넣으면": m["with_cand"] or "없음", "주요 균열 수": m["n_main"],
             "그 가운데 전문가 확인 수": m["n_human"], "판정 보류 수": m["n_hold"], "기준 미확인 수": m["n_unknown"],
             "중대한 결함 해당 여부 확인 필요 (전문가 확인 균열 가운데 d·e)": m["serious"],
             "중대한 결함 확인 필요 수": len(m["serious"])} for m in members_g],
        "중대한 결함": SERIOUS_NOTE,
        "부재 형식 확인 전 면": [{"면": f, "주요 균열 수": faces.get(f, 0),
                           "전문가 확인 수": sum(g["face"] == f and g.get("human") == "yes" for g in main)} for f in unknown_faces],
        "등급별 주요 균열 수 (전문가 확인 균열의 등급 + 판정 보류 + 기준 미확인)": bands,
        "사진 폭 구간별 주요 균열 수 (판정 보류 포함, 참고)": photo,
        "대표 결함 (record_grade 로 하나씩 기록)": [rep_view(g) for g in reps],
        "탐지하지 않는 결함": NOT_DETECTED,
    }
    rows = [crit["rows"][r] for r in used_rows]
    ctx = {"elem": elem, "crit": crit, "graded": graded, "by_id": by_id, "reps": reps, "rep_ids": {g["id"] for g in reps},
           "members": members_g, "payload": payload, "rows_used": rows}
    ctx["allowed"] = allowed_numbers(payload, [{k: v for k, v in r.items() if k != "id"} for r in crit["rows"].values()],
                                     FIXED_NOTE, SERIOUS_NOTE, REVIEW_BAT)
    ctx["grades_in_data"] = {x for m in members_g for x in [m["grade"], m["if_all"], m["with_cand"]] + (m["spread"] or []) if x} | \
        {x for g in reps for x in (g["grade"], g["band"]) if x} | {r["grade"] for r in crit["rows"].values()}
    return ctx


def system_text(crit):
    """시스템 프롬프트 = 규칙(pen/system_prompt.md) + 기준표 전문. 부재가 바뀌어도 같은 글이라 캐시가 듣는다."""
    return SYSTEM.read_text(encoding="utf-8-sig").strip() + "\n\n# 기준표 (pen/criteria.md 전문)\n\n" + crit["text"].strip()


def user_text(ctx):
    return ("다음은 한 부재의 측정 결과다. 대표 결함마다 record_grade 를 한 번씩 부르고, write_section 으로 네 절("
            + " / ".join(SECTIONS) + ")을 쓴 뒤 끝내라.\n\n```json\n"
            + json.dumps(ctx["payload"], ensure_ascii=False, indent=1) + "\n```")


# ---------------------------------------------------------------- 정해진 문장틀 (Claude 없이)

def template_sections(ctx):
    p, ms = ctx["payload"], ctx["members"]
    r = p["결과"]
    faces = ", ".join(f"{f} {n}개" for f, n in sorted(r["면별 주요 균열 수"].items()))
    s1 = (f"{p['부재코드']} 의 3D 균열 {r['3D 균열 수']}개 가운데 주요 균열 {r['주요 균열 수']}개(총 길이 {r['주요 균열 총 길이 m']} m)와 "
          f"확인 후보 {r['확인 후보 수']}개를 기준표에 대조했다. 주요 균열 가운데 전문가가 균열로 확인한 것은 "
          f"{r['주요 균열 가운데 전문가가 균열로 확인한 수']}개({r['주요 균열 가운데 전문가 확인 비율 %']} %)다. 면별 주요 균열은 {faces or '없음'}.")
    lines = []
    for m in ms:
        f = ", ".join(m["faces"])
        sp = "~".join(dict.fromkeys(m["spread"])) if m["spread"] else None
        if m["grade"]:
            t = (f"{m['member']}({f})의 균열 항목 등급 초안은 {m['grade']} ({m['status']})이다. 전문가가 균열로 확인한 주요 균열 "
                 f"{m['n_human']}개 가운데 가장 나쁜 {m['by']} 의 폭 {m['value']} mm 가 기준표 행 {m['row']} 에 든다.")
            if sp and sp != m["grade"]:
                t += f" 이 폭은 사진으로 추정한 값이라 ±{WIDTH_SPREAD_PCT} % 흔들리면 {sp} 이다."
            if m["n_hold"]:
                t += (f" 전문가 확인 전인 주요 균열 {m['n_hold']}개는 판정 보류이며, 사진 폭 구간으로만 보면 {m['if_all']} 까지 "
                      f"나빠질 수 있다 ({m['if_all_by']}).")
            if m["serious"]:
                t += f" d·e 인 균열 {len(m['serious'])}개는 {SERIOUS_NOTE}이라 해당 여부를 책임기술자가 확인해야 한다."
        elif m["n_hold"]:
            t = (f"{m['member']}({f})는 전문가가 균열로 확인한 주요 균열이 없어 등급 초안을 내지 않았다 (판정 보류 {m['n_hold']}개, "
                 f"사진 폭 구간으로만 보면 {m['if_all'] or '없음'} 까지).")
        else:
            t = f"{m['member']}({f})는 기준표에 맞는 원문 행이 없어 등급을 정하지 않았다 (기준 미확인)."
        lines.append(t)
    uf = p["부재 형식 확인 전 면"]
    if uf:
        lines.append("어느 부재인지 확인 전인 면(" + ", ".join(
            f"{u['면']} {u['주요 균열 수']}개" + (f" - 전문가 확인 {u['전문가 확인 수']}개" if u["전문가 확인 수"] else "") for u in uf)
            + ")의 주요 균열은 '기준 미확인'이다." + (" 전문가가 확인한 균열이 있는 면은 부재 형식만 정해지면 등급이 나온다."
                                               if any(u["전문가 확인 수"] for u in uf) else ""))
    s2 = " ".join(lines) or "등급을 정할 주요 균열이 없다."
    todo = []
    for m in ms:
        if m["grade"] and m["status"] != "확정":
            todo.append(f"- {m['member']} 등급을 정한 균열 {m['by']} 의 폭을 균열자·균열현미경으로 잰다 (지금 {m['value']} mm 는 사진 추정).")
        if m["serious"]:
            todo.append(f"- 중대한 결함 해당 여부 확인 (전문가 확인 균열 가운데 사진 폭 d·e): {', '.join(m['serious'])}")
    holds = sorted((g for g in ctx["graded"] if g["kind"] == "주요" and g["status"] == HOLD), key=lambda g: (-g["value"], g["id"]))
    if holds:
        n_hold = p["등급별 주요 균열 수 (전문가 확인 균열의 등급 + 판정 보류 + 기준 미확인)"][HOLD]
        todo.append(f"- 전문가 확인 전인 주요 균열 {n_hold}개가 곧은 이음·거푸집선·모서리가 아닌지 검수한다 ({REVIEW_BAT}). "
                    f"사진 폭이 넓은 것부터: {', '.join(g['id'] for g in holds[:3])}.")
    if p["부재 형식 확인 전 면"]:
        todo.append("- " + ", ".join(u["면"] for u in p["부재 형식 확인 전 면"]) + " 면이 어느 부재(교각 코핑·거더·바닥판 등)인지 확인한다.")
    if any(row["check"] == "2차" for row in ctx["rows_used"]):
        todo.append("- 2차 자료에서 옮긴 기준표 행을 세부지침 원문과 대조한다.")
    s3 = "\n".join(todo) or "- 현장에서 더 확인할 것이 없다."
    bounds = sorted({x for r in ctx["crit"]["rows"].values() if r["indicator"] == WIDTH and r["member"] in {m["member"] for m in ms}
                     for x in (r["lo"], r["hi"]) if x is not None})
    s4 = f"폭은 사진 1픽셀이 {p['측정 한계']['사진 1픽셀 mm']} mm 인 사진에서 밝기로 추정한 값이라 ±{WIDTH_SPREAD_PCT} % 안팎 흔들린다. "
    if bounds:
        s4 += (f"기준표의 균열폭 경계({'·'.join(f'{x:g}' for x in bounds)} mm)는 대부분 1픽셀보다 가늘어 사진만으로는 가를 수 없으므로, "
               "사진 폭으로 낸 등급은 모두 '잠정'이다. ")
    s4 += (f"전문가가 균열로 확인하지 않은 선에는 등급을 내지 않았다 ({HOLD}). 균열 이외 결함({', '.join(NOT_DETECTED)})은 탐지하지 않아 "
           "이 등급에 들어 있지 않다. " + FIXED_NOTE)
    return dict(zip(SECTIONS, (s1, s2, s3, s4)))


def template_record(g):
    return {"defect_id": g["id"], "grade": g["grade"] or "없음", "applied_row": g["row"] or "",
            "basis_value": g["value"], "status": g["status"], "field_checks": g["checks"],
            "note": g["why"] or "코드 판정 그대로"}


class TemplateLLM:
    """Claude 연결 없이: 코드 판정을 그대로 기록하고 서술은 정해진 문장틀로. 같은 검사를 거친다 (자체 점검)."""
    name, model = "none", None

    def __init__(self):
        self.usage = {}
        self._ctx = None

    def start(self, system, user, ctx):
        self._ctx = ctx
        calls = [{"id": f"r{i}", "name": "record_grade", "input": template_record(g)} for i, g in enumerate(ctx["reps"])]
        calls += [{"id": f"s{i}", "name": "write_section", "input": {"heading": h, "text": t}}
                  for i, (h, t) in enumerate(template_sections(ctx).items())]
        return calls

    def reply(self, results):
        return []


# ---------------------------------------------------------------- Claude API (공식 SDK, 도구 사용)

TOOLS = [
    {"name": "lookup_criteria", "strict": True,
     "description": "기준표에서 부재·결함·지표·측정값에 맞는 행을 찾는다. 행 ID·등급·원문 조건·출처·확인 상태를 돌려준다. "
                    "맞는 행이 없으면 그 이유를 돌려준다.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["member", "defect", "indicator", "value"],
                      "properties": {"member": {"type": "string", "description": "자료의 '부재' 값 그대로"},
                                     "defect": {"type": "string", "description": "자료의 '결함' 값 그대로 (예: 균열)"},
                                     "indicator": {"type": "string", "description": "자료의 '지표' 값 그대로"},
                                     "value": {"type": "number", "description": "자료의 '측정값 mm' 그대로"}}}},
    {"name": "record_grade", "strict": True,
     "description": "대표 결함 하나의 등급 판정 기록. 코드가 규칙 B-1~B-6 과 숫자 대조로 검사해 어기면 거부 이유를 돌려준다.",
     "input_schema": {"type": "object", "additionalProperties": False,
                      "required": ["defect_id", "grade", "applied_row", "basis_value", "status", "field_checks", "note"],
                      "properties": {"defect_id": {"type": "string", "description": "결함 번호"},
                                     "grade": {"type": "string", "enum": list(GRADES) + ["없음"]},
                                     "applied_row": {"type": "string", "description": "기준표 행 ID (등급이 없으면 빈칸)"},
                                     "basis_value": {"type": "number", "description": "판정에 쓴 측정값 (자료 값 그대로)"},
                                     "status": {"type": "string", "enum": list(STATUS),
                                                "description": "전문가 확인 전이면 판정 보류, 부재·행을 모르면 기준 미확인"},
                                     "field_checks": {"type": "array", "items": {"type": "string"},
                                                      "description": "현장에서 확인할 것 ('잠정'이면 필수)"},
                                     "note": {"type": "string", "description": "한 줄 근거"}}}},
    {"name": "write_section", "strict": True,
     "description": "보고서 초안의 한 절을 쓴다. 코드가 종합등급·자료에 없는 숫자·모르는 번호를 검사해 어기면 거부 이유를 돌려준다.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["heading", "text"],
                      "properties": {"heading": {"type": "string", "enum": list(SECTIONS)},
                                     "text": {"type": "string", "description": "쉬운 한국어 3~8문장, 1,500자 안쪽"}}}},
]


def add_usage(usage, model, u):
    """API 응답의 usage -> 누적 (토큰, 달러)."""
    get = lambda k: getattr(u, k, None) or 0
    inp, out = get("input_tokens"), get("output_tokens")
    cw, cr = get("cache_creation_input_tokens"), get("cache_read_input_tokens")
    for k, v in (("input", inp), ("output", out), ("cache_write", cw), ("cache_read", cr), ("requests", 1)):
        usage[k] = usage.get(k, 0) + v
    pi, po, pc = PRICE.get(model, (None, None, None))
    if pi is not None:
        usage["usd"] = round(usage.get("usd", 0) + (inp * pi + cw * pi * 1.25 + cr * pc + out * po) / 1e6, 6)


class ApiLLM:
    """Claude API 도구 사용 루프 (직접 짠 루프 - 거부 이유를 그대로 돌려주려고). 시스템 프롬프트(규칙+기준표)는 캐시."""
    name = "api"

    def __init__(self, model=DEFAULT_MODEL, effort="medium", max_tokens=16000):
        import anthropic  # pip install anthropic
        self.anthropic = anthropic
        self.client = anthropic.Anthropic()
        self.model, self.effort, self.max_tokens = model, effort, max_tokens
        self.usage, self.messages, self.system = {}, [], None

    def _call(self):
        a = self.anthropic
        try:
            # 서버 쪽 대체 모델(fallbacks "default"): 안전 분류기가 거절하면 같은 요청을 다른 모델로 다시 돌린다
            r = self.client.beta.messages.create(
                model=self.model, max_tokens=self.max_tokens, tools=TOOLS, messages=self.messages,
                system=[{"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}],
                output_config={"effort": self.effort}, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        except a.AuthenticationError:
            raise RuntimeError("Claude API 키가 없거나 틀림 - ANTHROPIC_API_KEY 환경 변수를 확인 (--llm none 이면 키 없이 됨)")
        except a.RateLimitError:
            raise RuntimeError("Claude API 사용 한도에 걸림 - 잠시 뒤 다시")
        except a.APIStatusError as e:
            raise RuntimeError(f"Claude API 오류 {e.status_code}: {e.message}")
        except a.APIConnectionError:
            raise RuntimeError("Claude API 에 연결 못 함 - 인터넷 연결 확인")
        add_usage(self.usage, self.model, r.usage)
        if r.stop_reason == "pause_turn":  # 서버 쪽이 멈춘 차례 - 그대로 돌려보내 이어 가게 (서버 도구를 안 써서 드묾)
            self.messages.append({"role": "assistant", "content": r.content})
            return self._call()
        if r.stop_reason == "refusal":
            raise RuntimeError(f"Claude 가 거절함 ({getattr(r.stop_details, 'category', None)})")
        if r.stop_reason == "max_tokens":
            raise RuntimeError("답이 max_tokens 에서 잘림")
        self.messages.append({"role": "assistant", "content": r.content})
        return [{"id": b.id, "name": b.name, "input": b.input} for b in r.content if b.type == "tool_use"]

    def start(self, system, user, ctx):
        self.system, self.messages = system, [{"role": "user", "content": user}]
        return self._call()

    def reply(self, results):
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": r["id"], "content": r["text"], "is_error": not r["ok"]} for r in results]})
        return self._call()


# ---------------------------------------------------------------- Claude Code (이 PC 에 로그인한 계정)

CLI_PROTOCOL = """
# 이 실행의 도구 부르는 방법
이 실행에서는 도구를 직접 부를 수 없다. 답할 때마다 JSON 객체 하나만 출력한다 (앞뒤 설명·코드 울타리 없이):
{"calls": [{"id": "c1", "name": "record_grade", "input": {...}}, {"id": "c2", "name": "write_section", "input": {...}}]}
이름과 입력은 아래 도구 설명과 같다. 결과는 다음 메시지에 {"results": [{"id": "c1", "ok": true, "text": "..."}]} 로 온다.
거부된 것(ok false)은 이유를 읽고 고쳐서 다시 부른다. 할 일을 다 했으면 {"calls": []} 만 출력한다.

도구 설명:
"""


def find_claude_exe():
    """claude.exe: 환경 변수 CLAUDE_EXE -> PATH -> 데스크톱 앱에 딸린 것 (가장 새 판)."""
    p = os.environ.get("CLAUDE_EXE")
    if p and Path(p).exists():
        return p
    from shutil import which
    p = which("claude")
    if p:
        return p
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Claude-Data"
    found = sorted(base.glob("*/claude-code/*/*/claude.exe"), key=lambda q: q.stat().st_mtime) if base.exists() else []
    return str(found[-1]) if found else None


class CliLLM:
    """Claude Code 를 -p 로 부른다 (도구 끔, JSON 주고받기, --resume 으로 이어감). 비용은 Claude Code 가 알려 준 값."""
    name = "cli"

    def __init__(self, exe=None, model=None, timeout=900):
        self.exe = exe or find_claude_exe()
        if not self.exe:
            raise RuntimeError("claude.exe 를 못 찾음 - CLAUDE_EXE 환경 변수로 경로를 주거나 --llm api / none")
        self.model, self.timeout = model, timeout
        self.session, self.usage = None, {}
        self.tmp = Path(tempfile.mkdtemp(prefix="pen_cli_"))

    def _run(self, prompt):
        args = [self.exe, "-p", "--output-format", "json", "--tools", ""]
        if self.session:
            args += ["--resume", self.session]
        else:
            args += ["--system-prompt-file", str(self.tmp / "system.md")]
        if self.model:
            args += ["--model", self.model]
        p = subprocess.run(args, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=self.timeout, cwd=self.tmp)
        try:
            j = json.loads(p.stdout)
        except ValueError:
            raise RuntimeError(f"Claude Code 출력이 JSON 이 아님 (종료 코드 {p.returncode}): {(p.stdout or p.stderr)[:400]}")
        if j.get("is_error"):
            raise RuntimeError(f"Claude Code 오류: {str(j.get('result'))[:400]}")
        self.session = j.get("session_id") or self.session
        self.usage["requests"] = self.usage.get("requests", 0) + 1
        if j.get("total_cost_usd") is not None:
            self.usage["usd"] = round(self.usage.get("usd", 0) + float(j["total_cost_usd"]), 6)
        u = j.get("usage") or {}
        for k, src in (("input", "input_tokens"), ("output", "output_tokens"), ("cache_write", "cache_creation_input_tokens"),
                       ("cache_read", "cache_read_input_tokens")):
            self.usage[k] = self.usage.get(k, 0) + int(u.get(src) or 0)
        if j.get("model"):
            self.model = self.model or j["model"]
        return self._parse(str(j.get("result") or ""))

    @staticmethod
    def _parse(text):
        t = text.strip()
        t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
        a, b = t.find("{"), t.rfind("}")
        if a < 0 or b < a:
            return [{"id": "bad", "name": "_format", "input": {"raw": text[:300]}}]
        try:
            j = json.loads(t[a:b + 1])
        except ValueError:
            return [{"id": "bad", "name": "_format", "input": {"raw": text[:300]}}]
        calls = j.get("calls") if isinstance(j, dict) else None
        if not isinstance(calls, list):
            return [{"id": "bad", "name": "_format", "input": {"raw": text[:300]}}]
        return [c for c in calls if isinstance(c, dict)]

    def start(self, system, user, ctx):
        tools = json.dumps([{k: t[k] for k in ("name", "description", "input_schema")} for t in TOOLS], ensure_ascii=False, indent=1)
        (self.tmp / "system.md").write_text(system + "\n" + CLI_PROTOCOL + tools, encoding="utf-8")
        return self._run(user)

    def reply(self, results):
        return self._run(json.dumps({"results": results}, ensure_ascii=False))


# ---------------------------------------------------------------- 돌리기

def run_agent(llm, ctx, max_turns=12):
    log = {"calls": 0, "turns": 0, "rejected": [], "records": {}, "sections": {}, "error": None}
    try:
        calls = llm.start(system_text(ctx["crit"]), user_text(ctx), ctx)
        while calls and log["turns"] < max_turns:
            log["turns"] += 1
            results = []
            for c in calls:
                if c.get("name") == "_format":
                    results.append({"id": c.get("id"), "ok": False,
                                    "text": "형식 오류: JSON 객체 하나({\"calls\": [...]})만 출력해야 함"})
                    log["rejected"].append({"tool": "_format", "id": None, "input": c.get("input"), "errors": ["형식 오류"]})
                    continue
                ok, text = execute(c, ctx, log)
                results.append({"id": c.get("id"), "ok": ok, "text": text})
            calls = llm.reply(results)
        if calls:
            log["error"] = f"{max_turns}번 주고받아도 끝나지 않아 멈춤"
    except Exception as e:  # Claude 쪽이 실패해도 코드 판정·보고서는 남긴다 (빠진 절은 문장틀로)
        log["error"] = str(e)
    return log


def finish(ctx, log, llm):
    """빠진 판정 기록·절은 코드 판정·문장틀로 채우고 무엇을 채웠는지 남긴다."""
    tmpl = template_sections(ctx)
    filled = []
    for h in SECTIONS:
        if h not in log["sections"]:
            log["sections"][h] = tmpl[h]
            if llm.name != "none":
                filled.append(h)
    missing = [g["id"] for g in ctx["reps"] if g["id"] not in log["records"]]
    return {"filled_sections": filled, "missing_records": missing if llm.name != "none" else []}


def cost_line(llm):
    u = llm.usage or {}
    if llm.name == "none":
        return "Claude 연결 없음 (비용 0)"
    s = f"{llm.name} · {llm.model or '기본 모델'} · 요청 {u.get('requests', 0)}번 · 입력 {u.get('input', 0):,} / 출력 {u.get('output', 0):,} 토큰"
    if u.get("cache_read") or u.get("cache_write"):
        s += f" (캐시 쓰기 {u.get('cache_write', 0):,} · 읽기 {u.get('cache_read', 0):,})"
    if u.get("usd") is not None:
        s += f" · 약 ${u['usd']:.4f} ≈ {u['usd'] * KRW:,.0f}원 ({KRW:,}원/$ 가정"
        s += ", Claude Code 가 알려 준 값 - 구독 계정이면 실제 청구와 다름)" if llm.name == "cli" else ")"
    return s


MEMBER_HEAD = ("| 부재 | 면 | 등급 초안 | 상태 | 근거 결함 | 근거 값 | 폭 ±20 % 면 | 적용 행 | 확인 전 균열까지 (사진 폭) | "
               "확인 후보까지 | 주요 균열 (전문가 확인 / 판정 보류) |")


def member_row(m, elem=None):
    sp = "~".join(dict.fromkeys(m["spread"])) if m["spread"] else "-"
    v = f"{m['value']} mm" if m["value"] is not None else "-"
    return ((f"| {elem} " if elem else "") + f"| {m['member']} | {', '.join(m['faces'])} | **{m['grade'] or '없음'}** | {m['status']} | "
            f"{m['by'] or '-'} | {v} | {sp} | {m['row'] or '-'} | {m['if_all'] or '없음'} | {m['with_cand'] or '없음'} | "
            f"{m['n_main']} ({m['n_human']} / {m['n_hold']}) |")


def report_md(ctx, log, extra, llm, field_note, created):
    p = ctx["payload"]
    L = [f"# {ctx['elem']} 상태평가 등급 초안 (펜)", "",
         f"> {FIXED_NOTE}", "",
         f"- 만든 때: {created} · 기준표: `{Path(ctx['crit']['path']).name}` ({ctx['crit']['sha']}) · 서술: "
         + ("정해진 문장틀 (Claude 연결 없음)" if llm.name == "none" else f"Claude ({cost_line(llm)})"),
         f"- 현장 균열폭: {field_note}", ""]
    L += ["## 1. 부재 등급 초안 (균열 항목만, 코드 계산)", "", MEMBER_HEAD, "|" + "---|" * (MEMBER_HEAD.count("|") - 1)]
    for m in ctx["members"]:
        L.append(member_row(m))
    for u in p["부재 형식 확인 전 면"]:
        L.append(f"| 형식 확인 전 | {u['면']} | 없음 | 기준 미확인 | - | - | - | - | - | - | {u['주요 균열 수']} ({u['전문가 확인 수']} / 0) |")
    L += ["", "부재 등급 초안 = 그 부재에서 **전문가가 균열로 확인한** 주요 균열 가운데 가장 나쁜 등급 (세부지침 교량편 1.4.2 '최젓값'). "
          f"전문가 확인 전인 선은 등급을 내지 않고({HOLD}) 사진 폭 구간만 참고로 보인다. "
          "'확정'은 근거 균열이 모두 전문가 확인 + 현장 균열자 값 + 원문 행일 때만.", ""]
    serious = [i for m in ctx["members"] for i in m["serious"]]
    if serious:
        by = ctx["by_id"]
        L += [f"**중대한 결함 해당 여부 확인 필요** ({SERIOUS_NOTE}) - 전문가 확인 균열 {len(serious)}개, 모두 사진 추정 폭이라 잠정: "
              + ", ".join(f"{i} ({by[i]['value']} mm, {by[i]['grade']})" for i in serious), ""]
    n = 2
    for h in SECTIONS:
        if h == "현장에서 확인할 것":
            continue
        L += [f"## {n}. {h}", "", log["sections"][h], ""]
        n += 1
    bands = p["등급별 주요 균열 수 (전문가 확인 균열의 등급 + 판정 보류 + 기준 미확인)"]
    photo = p["사진 폭 구간별 주요 균열 수 (판정 보류 포함, 참고)"]
    L += [f"## {n}. 결함별 등급 초안 (코드 계산)", "",
          "주요 균열: " + (", ".join(f"{k} {v}개" for k, v in bands.items() if v) or "없음")
          + " · 참고 - 판정 보류까지 사진 폭 구간으로: " + (", ".join(f"{k} {v}개" for k, v in photo.items() if v) or "없음"), "",
          "| 번호 | 구분 | 부재 | 면 | 길이 m | 폭 mm | 폭 근거 | 전문가 확인 | 등급 초안 | 상태 | 사진 폭 구간 (±20 %) | 적용 행 | Claude 기록 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    shown = ctx["reps"] + [g for g in sorted(ctx["graded"], key=lambda g: (-g["value"], g["id"]))
                           if g["kind"] == "주요" and g["id"] not in ctx["rep_ids"]][:20]
    for g in shown:
        rec = log["records"].get(g["id"])
        sp = f" ({'~'.join(dict.fromkeys(g['spread']))})" if g["spread"] and g["basis"] != "현장" and len(set(g["spread"])) > 1 else ""
        L.append(f"| {g['id']} | {'주요' if g['kind'] == '주요' else '후보'} | {g['member'] or '확인 전'} | {g['face']} | {g['length_m']} | "
                 f"{g['value']} | {'현장' if g['basis'] == '현장' else 'AI 추정'} | {'맞음' if g.get('human') == 'yes' else '확인 전'} | "
                 f"{g['grade'] or '-'} | {g['status']} | {(g['band'] or '-') + sp} | {g['row'] or '-'} | "
                 f"{'일치' if rec else ('-' if g['id'] not in ctx['rep_ids'] else '없음')} |")
    rest = len([g for g in ctx["graded"]]) - len(shown)
    if rest > 0:
        L.append(f"\n나머지 {rest}개는 `{ctx['elem']}_펜_등급초안.json` 에 (같은 규칙).")
    n += 1
    L += ["", f"## {n}. 현장에서 확인할 것", "", log["sections"]["현장에서 확인할 것"], ""]
    n += 1
    L += [f"## {n}. 적용한 기준표 행", "", "| 행 | 부재 | 결함 | 등급 | 원문 조건 | 출처 | 확인 |", "|---|---|---|---|---|---|---|"]
    for r in ctx["rows_used"]:
        L.append(f"| {r['id']} | {r['member']} | {r['defect']} | {r['grade']} | {r['text']} | {r['source']} | {r['check']} |")
    if not ctx["rows_used"]:
        L.append("| - | 적용한 행 없음 | | | | | |")
    n += 1
    rej = log["rejected"]
    L += ["", f"## {n}. 규칙 검사 기록 (코드 쪽 집행)", "",
          f"- 도구 부름 {log['calls']}번, 거부 {len(rej)}번" + (" - 거부된 것은 고쳐서 다시 기록됨" if rej and not extra["missing_records"] else ""),
          f"- 대표 결함 판정 기록: {len(log['records'])}/{len(ctx['reps'])}개가 코드 판정과 일치해 통과"
          + (f" (기록 안 됨: {', '.join(extra['missing_records'])})" if extra["missing_records"] else "")]
    if extra["filled_sections"]:
        L.append(f"- Claude 가 쓰지 않아 문장틀로 채운 절: {', '.join(extra['filled_sections'])}")
    if log["error"]:
        L.append(f"- Claude 쪽 오류: {log['error']}")
    for x in rej[:30]:
        L.append(f"  - 거부 · {x['tool']} {x['id'] or ''}: {' / '.join(x['errors'])}")
    if len(rej) > 30:
        L.append(f"  - … 외 {len(rej) - 30}건 (JSON 에)")
    L += ["", "---", "", FIXED_NOTE, ""]
    return "\n".join(L)


def _inline(s):
    import html
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", s)


def report_html(md, title):
    """보고서 초안 md -> 브라우저로 여는 HTML (이 보고서가 쓰는 마크다운만: 제목·인용·표·목록·굵게·코드·가로줄)."""
    import html
    out, lines, i = [], md.splitlines(), 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = _cells(lines[i])
                if cells is not None and not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            if rows:
                out.append("<table><thead><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in rows[0]) + "</tr></thead><tbody>"
                           + "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows[1:])
                           + "</tbody></table>")
            continue
        if ln.startswith("- ") or ln.startswith("  - "):
            items = []
            while i < len(lines) and (lines[i].startswith("- ") or lines[i].startswith("  - ")):
                items.append(f"<li class=\"{'sub' if lines[i].startswith('  ') else ''}\">{_inline(lines[i].strip()[2:])}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        if ln.startswith("# "):
            out.append(f"<h1>{_inline(ln[2:])}</h1>")
        elif ln.startswith("## "):
            out.append(f"<h2>{_inline(ln[3:])}</h2>")
        elif ln.startswith("> "):
            out.append(f"<blockquote>{_inline(ln[2:])}</blockquote>")
        elif ln.strip() == "---":
            out.append("<hr>")
        elif ln.strip():
            out.append(f"<p>{_inline(ln)}</p>")
        i += 1
    css = """
:root{--ink:#1d1d1f;--muted:#6e6e73;--line:#d2d2d7;--bg:#fff;--soft:#f5f5f7;--accent:#b4232a}
@media (prefers-color-scheme:dark){:root{--ink:#f5f5f7;--muted:#a1a1a6;--line:#3a3a3c;--bg:#1c1c1e;--soft:#2c2c2e;--accent:#ff6b6b}}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.65 "Malgun Gothic","Apple SD Gothic Neo",sans-serif}
main{max-width:1080px;margin:0 auto;padding:32px 16px 64px}
h1{font-size:26px;margin:0 0 12px}h2{font-size:19px;margin:36px 0 10px;padding-top:12px;border-top:1px solid var(--line)}
blockquote{margin:12px 0;padding:12px 16px;background:var(--soft);border-left:4px solid var(--accent);border-radius:6px}
p,li{color:var(--ink)}ul{padding-left:20px}li.sub{margin-left:18px;color:var(--muted);font-size:13.5px}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}
th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top;white-space:nowrap}
th{background:var(--soft);font-weight:600}
code{background:var(--soft);padding:1px 5px;border-radius:4px;font-size:12.5px}hr{border:0;border-top:1px solid var(--line);margin:28px 0}
@media print{h2{break-after:avoid}table{font-size:10.5px}}"""
    body = "\n".join(f'<div class="wrap">{x}</div>' if x.startswith("<table") else x for x in out)
    return (f"<!doctype html><html lang=\"ko\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,"
            f"initial-scale=1\"><title>{html.escape(title)}</title><style>{css}</style></head><body><main>{body}</main></body></html>")


def run(work, llm_kind="none", model=None, effort="medium", criteria=CRITERIA, members_file=MEMBERS, max_turns=12, exe=None,
        out=None):
    """out: 결과를 쓸 폴더 (기본 <work>\\결과 - 시험할 때만 다른 곳). 현장 폭 양식도 그 폴더."""
    work = Path(work).resolve()
    elem = work.name
    out = Path(out) if out else work / "결과"
    out.mkdir(parents=True, exist_ok=True)
    crit = load_criteria(criteria)
    members_map = load_members(members_file)
    res, defects = collect(work)
    field_path = out / f"{elem}_현장폭_입력.csv"
    field, has_values = read_field(field_path)
    if not has_values:
        write_field_form(field_path, defects)
        field_note = f"입력 없음 - 양식 `{field_path.name}` (주요 균열 넓은 순)을 만듦"
    else:
        n_ok = sum("width" in v for v in field.values())
        field_note = f"`{field_path.name}` 에서 {n_ok}개 읽음" + (f", 고칠 값 {len(field) - n_ok}개" if len(field) > n_ok else "")
    graded = grade_defects(defects, crit, lambda f: member_of(members_map, elem, f), field)
    members_g = member_grades(graded)
    px = None
    try:
        px = json.load(open(work / "결과" / "report.json", encoding="utf-8")).get("pixel_mm")
    except (OSError, ValueError):
        pass
    ctx = build_context(elem, res, graded, crit, members_g, px)
    if llm_kind == "api":
        llm = ApiLLM(model or DEFAULT_MODEL, effort)
    elif llm_kind == "cli":
        llm = CliLLM(exe, model)
    else:
        llm = TemplateLLM()
    log = run_agent(llm, ctx, max_turns)
    extra = finish(ctx, log, llm)
    created = datetime.now().strftime("%Y-%m-%d %H:%M")
    md = report_md(ctx, log, extra, llm, field_note, created)
    (out / f"{elem}_펜_보고서초안.md").write_text(md, encoding="utf-8")
    (out / f"{elem}_펜_보고서초안.html").write_text(report_html(md, f"{elem} 등급 초안 (펜)"), encoding="utf-8")
    keep = ("id", "kind", "defect", "face", "length_m", "width_mm", "width_how", "photos", "ai", "human", "member", "value",
            "basis", "grade", "band", "spread", "row", "status", "why", "checks")
    data = {"elem": elem, "created": created, "note": FIXED_NOTE,
            "criteria": {"file": Path(crit["path"]).name, "sha": crit["sha"]},
            "llm": {"backend": llm.name, "model": llm.model, "usage": llm.usage, "cost": cost_line(llm)},
            "members": members_g, "unknown_faces": ctx["payload"]["부재 형식 확인 전 면"],
            "bands": ctx["payload"]["등급별 주요 균열 수 (전문가 확인 균열의 등급 + 판정 보류 + 기준 미확인)"],
            "photo_bands": ctx["payload"]["사진 폭 구간별 주요 균열 수 (판정 보류 포함, 참고)"],
            "defects": [{k: g[k] for k in keep} for g in graded],
            "representatives": [g["id"] for g in ctx["reps"]], "records": log["records"], "sections": log["sections"],
            "rejected": log["rejected"], "calls": log["calls"], "turns": log["turns"], "error": log["error"], **extra}
    with open(out / f"{elem}_펜_등급초안.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return data


def main():
    ap = argparse.ArgumentParser(description="펜: 기준표 대조 등급 초안 + 보고서 초안")
    ap.add_argument("work", help=r"부재 결과 폴더 (예: runs_full\HC-P2-SB) - --all 이면 결과 폴더 (예: runs_full)")
    ap.add_argument("--all", action="store_true", help="폴더 안의 부재 전부")
    ap.add_argument("--llm", choices=("none", "api", "cli"), default="none",
                    help="none = Claude 없이 문장틀 / api = Claude API (ANTHROPIC_API_KEY) / cli = 이 PC 의 Claude Code")
    ap.add_argument("--model", default=None, help=f"api 기본 {DEFAULT_MODEL}, cli 기본은 Claude Code 기본 모델")
    ap.add_argument("--effort", default="medium", choices=("low", "medium", "high", "xhigh", "max"))
    ap.add_argument("--criteria", default=str(CRITERIA))
    ap.add_argument("--max-turns", type=int, default=12)
    a = ap.parse_args()
    works = [p for p in sorted(Path(a.work).iterdir()) if (p / "2d" / "3d" / f"{p.name}_cracks_3d.json").exists()] \
        if a.all else [Path(a.work)]
    done = []
    for w in works:
        d = run(w, a.llm, a.model, a.effort, a.criteria, max_turns=a.max_turns)
        done.append(d)
        ms = ", ".join(f"{m['member']} {m['grade'] or '없음'}({m['status']})" for m in d["members"]) or "등급 없음"
        print(f"{d['elem']}: {ms} · 형식 확인 전 면 {len(d['unknown_faces'])}개 · 거부 {len(d['rejected'])}번 · {d['llm']['cost']}"
              + (f" · 오류: {d['error']}" if d["error"] else ""))
    if a.all and done:
        md = summary_md(done)
        Path(a.work, "펜_부재별_등급초안.md").write_text(md, encoding="utf-8")
        Path(a.work, "펜_부재별_등급초안.html").write_text(report_html(md, "부재별 등급 초안 (펜)"), encoding="utf-8")
        print(f"요약: {Path(a.work, '펜_부재별_등급초안.md')}")


def summary_md(done):
    """부재마다 등급 초안을 한 표로 (종합 안전등급은 쓰지 않음)."""
    L = ["# 부재별 상태평가 등급 초안 (펜, 균열 항목만)", "", f"> {FIXED_NOTE}", "",
         f"- 만든 때: {done[-1]['created']} · 기준표: `{done[-1]['criteria']['file']}` ({done[-1]['criteria']['sha']})", "",
         "| 부재코드 " + MEMBER_HEAD, "|" + "---|" * MEMBER_HEAD.count("|")]
    for d in done:
        for m in d["members"]:
            L.append(member_row(m, d["elem"]))
        for u in d["unknown_faces"]:
            L.append(f"| {d['elem']} | 형식 확인 전 | {u['면']} | 없음 | 기준 미확인 | - | - | - | - | - | - | "
                     f"{u['주요 균열 수']} ({u['전문가 확인 수']} / 0) |")
    L += ["", f"부재 등급 초안은 전문가가 균열로 확인한 주요 균열로만 낸다 (확인 전인 선은 {HOLD}). d·e 는 {SERIOUS_NOTE}.",
          "부재마다 자세한 근거·현장 확인 항목·규칙 검사 기록은 각 결과 폴더의 `<부재>_펜_보고서초안.html`.", ""]
    return "\n".join(L)


if __name__ == "__main__":
    main()
