"""
균열 깊이: 현장 초음파 '측정 계획표' + 측정값 -> 깊이 자동 계산.

사진과 3D 모델은 표면만 보이므로 균열 깊이는 잴 수 없다 (빛은 균열 속 '폭의 몇 배'까지만 들어가 그보다 깊은 곳은 사진에서 모두 같은
검은색 - docs/조사_균열깊이_방법_1117.md). 대신
  1) 부재마다 <부재>_균열깊이_입력.xlsx 를 만든다
     - '계획' 시트: 주요 균열·확인 후보만, 먼저 잴 차례대로 (사람이 균열로 확인한 것 → 사람 확인 전 → 확인 후보, 같은 무리 안에서는
       추정 최대폭이 넓은 순). 가까운 QR 태그 기준 위치('T10 에서 북 +1.2 m · 동 −0.4 m · 위 +0.8 m')와 먼저 재 볼 이유를 함께 적는다
     - '측정값' 시트: 한 줄 = 한 번 측정 (같은 균열을 여러 자리·여러 탐촉자 거리로 재도 됨) + 현장 조건(균열 속 물·철근·피복·기울기)
     - '그 밖 균열' 시트: 계획에 없는 나머지 균열 (계획 밖 균열을 쟀을 때 번호 찾기용)
  2) 점검자가 '측정값' 시트에 적고 bridgecrack.py 를 다시 실행하면
  3) 균열마다 깊이(측정값 가운데 가장 깊은 값)·측정 수·범위·주의를 계산해 균열목록.xlsx / GPKG / 보고서에 넣는다.
  예전 양식의 '입력' 시트(균열 하나에 한 줄)에 적힌 값도 그대로 읽는다.

계산식 (음파가 균열 끝을 돌아간다고 보는 기하 관계, 균열이 표면에 수직이고 음속이 같다는 가정):
  Tc-To법   탐촉자를 균열 양쪽 a 거리에 두고 Tc(균열 건너), To(건전부 같은 2a 거리) 측정
            d = a * sqrt((Tc/To)^2 - 1)
  BS법      옛 BS 1881-203 (1986) 의 방식 - 이 기준은 2004 년에 폐지되고 BS EN 12504-4 로 대체됐으며 지금 기준(BS EN 12504-4:2021,
            ASTM C597-22)에는 균열 깊이 절차가 없다. 장비(Pundit 등)에는 이 방식이 지금도 들어 있다.
            균열 양쪽 a 거리에서 t1, 2a 거리에서 t2 측정:  d = a * sqrt((4 t1^2 - t2^2) / (t2^2 - t1^2))
  Tc+V      건전부 음속 V(km/s = mm/µs) 를 따로 재 두고 Tc 하나로:  d = sqrt((V * Tc / 2)^2 - a^2)

자동 주의 (대부분의 현장 요인은 깊이를 '얕게' 만든다 - 초음파 깊이는 '적어도 이만큼'으로 읽고, 확정은 코어):
  균열 속 젖음·물참 / 철근이 가로지름·가까움 → '얕게 나왔을 수 있음'
  깊이 ÷ a < 0.5 → '불확실 큼 - a 를 줄여 다시' (시간 비 1 % 오차가 깊이 5 % 넘게 번짐)
  깊이 ≥ 피복 → '철근까지 닿았을 수 있음',  기울기 '경사' → '경사 균열 - 수직 가정이 안 맞음'
  같은 균열을 여러 번 잰 값의 차이가 20 % 넘음 → '잰 값 차이 큼' (20 % 는 현장 자료로 다시 정할 값, 확인 전)
"""
import csv
import math
from copy import copy
from pathlib import Path

HERE = Path(__file__).resolve().parent
TAGS_CSV = HERE / "docs" / "QR태그_측량성과_T01-T12.csv"  # 후천교 QR 태그 측량 좌표 (EPSG:5187 N·E·Z)
TAG_EPSG = 5187

FACE = {"N": "북측면", "NE": "북동측면", "E": "동측면", "SE": "남동측면", "S": "남측면", "SW": "남서측면", "W": "서측면", "NW": "북서측면",
        "T": "상면", "B": "하면"}
PLAN_HEAD = ["순위", "번호", "구분", "전문가 확인", "면", "길이(m)", "추정 최대폭(mm)", "폭 구간", "가까운 태그 기준 위치", "높이(m, 해발)",
             "대표 사진", "먼저 재 볼 이유"]
MEAS_HEAD = ["번호", "측정점(어디를 쟀는지)", "측정방법(Tc-To/BS/Tc+V)", "탐촉자 거리 a(mm)", "Tc(µs)", "To(µs)", "t1(µs)", "t2(µs)",
             "건전부 음속 V(km/s)", "균열 속(마름/젖음/물참/모름)", "철근(가로지름/가까움/없음/모름)", "피복(mm)",
             "균열 기울기(수직/경사/모름)", "장비", "측정자", "날짜", "비고"]
OTHER_HEAD = ["번호", "면", "판정", "길이(m)", "추정 최대폭(mm)"]
OLD_HEAD = ["번호", "면", "판정", "길이(m)", "최대폭(mm)", "측정방법(Tc-To/BS)", "탐촉자 거리 a(mm)",  # 11/17 까지의 '입력' 시트
            "Tc(µs)", "To(µs)", "t1(µs)", "t2(µs)", "비고"]
DIFF_LIMIT = 0.20  # 같은 균열 여러 번 잰 값 차이 경고 (확인 전 - 현장 첫 자료로 다시 정함)
MEAS_ROWS = 300   # 측정값 시트에 고르기 목록을 걸어 둘 줄 수


def _best_width(c):
    v = c.get("width_est_max_mm")
    return float(v if v is not None else c.get("width_max_mm", 0.0))


def _width_class(mm):
    try:
        from crack_width import width_class
        return width_class(mm)
    except Exception:  # noqa: BLE001
        return ""


def depth_mm(method, a, tc=None, to=None, t1=None, t2=None, v=None):
    """(깊이 mm, 메모). 값이 모자라거나 물리적으로 맞지 않으면 깊이 None. 방법을 비우면 적힌 값으로 알아서 고른다."""
    m = (method or "").replace(" ", "").upper()
    if not a:
        return None, "a(mm) 없음"
    if m in ("TC-TO", "TCTO", "") and tc and to:
        if tc <= to:
            return None, "Tc 가 To 보다 커야 함 (입력값 확인)"
        return a * math.sqrt((tc / to) ** 2 - 1), "Tc-To법"
    if m in ("BS", "BS1881", "") and t1 and t2:
        num, den = 4 * t1 ** 2 - t2 ** 2, t2 ** 2 - t1 ** 2
        if num <= 0 or den <= 0:
            return None, "t1, t2 관계가 맞지 않음 (입력값 확인)"
        return a * math.sqrt(num / den), "BS법"
    if m in ("TC+V", "TCV", "") and tc and v:
        half = v * tc / 2  # km/s = mm/µs 이므로 mm
        if half <= a:
            return None, "V × Tc / 2 가 a 보다 커야 함 (입력값 확인)"
        return math.sqrt(half ** 2 - a ** 2), "Tc+V"
    return None, "측정값 없음"


def cautions(d, a, wet=None, rebar=None, cover=None, tilt=None):
    """측정 하나에 붙는 주의 (문자열 목록)."""
    out = []
    if (wet or "").strip() in ("젖음", "물참"):
        out.append("얕게 나왔을 수 있음(균열 속 물)")
    if (rebar or "").strip() in ("가로지름", "가까움"):
        out.append("얕게 나왔을 수 있음(철근)")
    if d is not None and a and d / a < 0.5:
        out.append("불확실 큼 - a 를 줄여 다시")
    if d is not None and cover and d >= cover:
        out.append("철근까지 닿았을 수 있음")
    if (tilt or "").strip() == "경사":
        out.append("경사 균열 - 수직 가정이 안 맞음")
    return out


def summarize(meas):
    """한 균열의 측정 목록 [(깊이 또는 None, 방법·오류 메모, [주의])] -> (보고할 깊이 또는 None, 메모).
    보고할 깊이 = 계산된 값 가운데 가장 깊은 것 (현장 요인은 대부분 얕게 만들므로)."""
    ok = [(d, m, c) for d, m, c in meas if d is not None]
    if not ok:
        return None, meas[0][1] if meas else "측정값 없음"
    ds = [d for d, _, _ in ok]
    hi, lo = max(ds), min(ds)
    methods = "·".join(dict.fromkeys(m for _, m, _ in ok))
    note = f"{methods} {len(ok)}회" + (f" (범위 {lo:.0f}~{hi:.0f} mm)" if len(ok) > 1 else "")
    warn = list(dict.fromkeys(w for _, _, c in ok for w in c))
    if len(ok) > 1 and hi > 0 and (hi - lo) / hi > DIFF_LIMIT:
        warn.append("잰 값 차이 큼")
    bad = len(meas) - len(ok)
    if bad:
        warn.append(f"계산 못 한 행 {bad}개")
    return hi, note + (" · " + " · ".join(warn) if warn else "")


def load_tags(path=TAGS_CSV):
    """[(이름, N, E, Z)] - 측량 태그 좌표 (없으면 빈 목록)."""
    if not Path(path).exists():
        return []
    with open(path, encoding="utf-8-sig") as f:
        return [(r["tag"], float(r["N"]), float(r["E"]), float(r["Z"])) for r in csv.DictReader(f)]


def describe_offset(n, e, z, tags, max_m=60.0):
    """균열 중심 (N, E, Z) 에서 가장 가까운 태그 기준 위치 글. 태그가 max_m 넘게 멀면 '' (다른 교량)."""
    if not tags:
        return ""
    best = min(tags, key=lambda t: math.dist((n, e, z), t[1:]))
    dn, de, dz = n - best[1], e - best[2], z - best[3]
    if math.dist((n, e, z), best[1:]) > max_m:
        return ""
    return (f"{best[0]} 에서 북 {dn:+.1f} m · 동 {de:+.1f} m · {'위' if dz >= 0 else '아래'} {abs(dz):.1f} m "
            f"(수평 {math.hypot(dn, de):.1f} m)")


def crack_positions(gpkg, epsg=TAG_EPSG):
    """{번호: (N, E, Z)} - 결과 GPKG 의 균열 선 점들의 평균 (태그 좌표계로). 높이가 없거나 읽지 못하면 {}."""
    try:
        import geopandas as gpd
        import numpy as np
        g = gpd.read_file(gpkg, layer="cracks")
        if not len(g) or not bool(g.has_z.all()):
            return {}
        g = g.to_crs(epsg)
        out = {}
        for i, geom in zip(g["id"], g.geometry):
            c = np.asarray(geom.coords, float)
            out[i] = (float(c[:, 1].mean()), float(c[:, 0].mean()), float(c[:, 2].mean()))
        return out
    except Exception:  # noqa: BLE001 - 위치를 못 적어도 계획표는 만든다
        return {}


def plan_rows(main, cand, pos=None, tags=None):
    """측정 계획 줄 (먼저 잴 차례대로). main·cand = critical.pick 의 주요 균열·확인 후보 (사람 판정 'human' 이 붙어 있음)."""
    pos, tags = pos or {}, tags or []
    groups = [("주요", [c for c in main if c.get("human") == "yes"], "전문가가 균열로 확인"),
              ("주요", [c for c in main if c.get("human") != "yes"], "전문가 확인 전 - 현장에서 먼저 균열인지 눈으로"),
              ("확인 후보", list(cand), "확인 후보 (검토필요·1 m 이상) - 현장에서 먼저 균열인지 눈으로")]
    rows, seen_bins = [], set()
    for kind, cs, why in groups:
        for c in sorted(cs, key=lambda c: -_best_width(c)):
            w = _best_width(c)
            reasons = [why]
            if w >= 0.5:
                reasons.append("폭 넓음(0.5 mm 이상)")
            b = _width_class(w)
            if kind == "주요" and b and b not in seen_bins:
                seen_bins.add(b)
                reasons.append(f"폭 구간 {b} mm 표본 - 균열폭 게이지로 폭도 재기")
            p = pos.get(c["id"])
            rows.append({"번호": c["id"], "구분": kind, "전문가 확인": "맞음" if c.get("human") == "yes" else "아직",
                         "면": FACE.get(c.get("face"), c.get("face", "")), "길이(m)": round(float(c["length_m"]), 2),
                         "추정 최대폭(mm)": round(w, 2), "폭 구간": b,
                         "가까운 태그 기준 위치": describe_offset(*p, tags) if p else "",
                         "높이(m, 해발)": round(p[2], 1) if p else None, "대표 사진": c.get("photo", ""),
                         "먼저 재 볼 이유": " / ".join(reasons)})
    for k, r in enumerate(rows, 1):
        r["순위"] = k
    return rows


def _style_head(ws, widths):
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="23272B")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for k, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(k)].width = w
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "A2"


def make_template(path, plan, others):
    """측정 계획표 만들기. 이미 있으면 점검자가 적은 값이 있을 수 있으므로 절대 덮어쓰지 않는다 (apply 가 값 없는 양식만 지움)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.worksheet.datavalidation import DataValidation
    if path.exists():
        return False
    wb = Workbook()
    ws = wb.active
    ws.title = "계획"
    ws.append(PLAN_HEAD)
    for r in plan:
        ws.append([r[h] for h in PLAN_HEAD])
    _style_head(ws, (6, 22, 9, 8, 9, 8, 10, 9, 44, 9, 30, 52))

    ms = wb.create_sheet("측정값")
    ms.append(MEAS_HEAD)
    _style_head(ms, (22, 22, 12, 10, 8, 8, 8, 8, 10, 12, 14, 8, 12, 14, 10, 11, 24))
    for col, opts in (("C", "Tc-To,BS,Tc+V"), ("J", "마름,젖음,물참,모름"), ("K", "가로지름,가까움,없음,모름"), ("M", "수직,경사,모름")):
        dv = DataValidation(type="list", formula1=f'"{opts}"', allow_blank=True)
        ms.add_data_validation(dv)
        dv.add(f"{col}2:{col}{MEAS_ROWS + 1}")

    os_ = wb.create_sheet("그 밖 균열")
    os_.append(OTHER_HEAD)
    for c in sorted(others, key=lambda c: (c.get("face", ""), c["id"])):
        os_.append([c["id"], FACE.get(c.get("face"), c.get("face", "")), c.get("status", ""), round(float(c["length_m"]), 2),
                    round(_best_width(c), 2)])
    _style_head(os_, (22, 10, 9, 8, 12))

    info = wb.create_sheet("설명")
    for row in [
        ["균열 깊이 측정 계획표"],
        ["사진·3D 모델로는 균열 깊이를 알 수 없어(빛이 균열 속 '폭의 몇 배'까지만 들어감) 현장 초음파 측정값으로 계산합니다."],
        ["1. '계획' 시트 순서대로 잽니다 (전문가가 균열로 확인한 것 → 전문가 확인 전 → 확인 후보, 폭이 넓은 순). 위치는 가까운 QR 태그 기준."],
        ["", "곧게 뻗은 수평·수직선(시공 이음·거푸집 자국·모서리)은 균열이 아니므로 재지 않습니다 (교수님 11/17)."],
        ["2. 잰 값은 '측정값' 시트에 한 줄씩 적습니다 - 같은 균열을 여러 자리·여러 탐촉자 거리로 재면 여러 줄. 번호는 '계획'·'그 밖 균열' 시트의 번호."],
        ["3. bridgecrack.py 를 다시 실행하면 깊이가 균열목록·GIS·보고서에 들어갑니다 (균열마다 잰 값 가운데 가장 깊은 값 + 측정 수·범위·주의)."],
        [""],
        ["Tc-To법", "측정방법=Tc-To, a=균열에서 탐촉자까지 거리(mm), Tc=균열 건너 전달시간, To=건전부 같은 거리(2a) 전달시간"],
        ["", "깊이 d = a × √((Tc/To)² − 1)"],
        ["BS법", "옛 BS 1881-203(1986) 방식 - 이 기준은 2004년에 폐지돼 BS EN 12504-4 로 대체됐고 지금 기준에는 균열 깊이 절차가 없음 (장비에는 들어 있음)"],
        ["", "측정방법=BS, a=첫 거리(mm), t1=양쪽 a 거리 전달시간, t2=양쪽 2a 거리 전달시간.  d = a × √((4·t1² − t2²) / (t2² − t1²))"],
        ["Tc+V", "부재마다 건전부 음속 V(km/s) 를 한 번 재 두면 Tc 하나로:  d = √((V·Tc/2)² − a²)"],
        [""],
        ["재기 전에", "균열에 수직인 선 위에 탐촉자를 균열 양쪽 대칭으로 / 철근탐지기로 철근을 피함 / 비 온 뒤 젖은 균열은 피함 / "
                    "같은 자리에서 a 를 2~3가지로 / 측정 자리·조건을 사진으로 남김"],
        ["읽는 법", "물·철근·붙은 균열면이 있으면 깊이가 얕게 나옵니다 → 초음파 깊이는 '적어도 이만큼'으로 읽고, 확정이 필요하면 코어"],
        ["자동 주의", "균열 속 젖음·물참, 철근 가로지름·가까움 → 얕게 나왔을 수 있음 / 깊이 ÷ a < 0.5 → 불확실 큼, a 를 줄여 다시 / "
                    "깊이 ≥ 피복 → 철근까지 닿았을 수 있음 / 기울기 경사 → 수직 가정이 안 맞음 / 여러 번 잰 값 차이 20 % 넘음(확인 전 기준)"],
        ["자세한 근거", "docs/조사_균열깊이_방법_1117.md"],
    ]:
        info.append(row)
    info["A1"].font = Font(bold=True, size=14)
    info.column_dimensions["A"].width = 14
    info.column_dimensions["B"].width = 130
    wb.save(path)
    return True


def _num(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def read_measurements(path):
    """{번호: [(깊이 또는 None, 방법·오류 메모, [주의]), ...]} - '측정값' 시트(새)와 '입력' 시트(11/17 까지의 양식) 모두."""
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    out = {}
    for name in ("측정값", "입력"):
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        head = [c.value for c in ws[1]]
        idx = {h: i for i, h in enumerate(head) if h}

        def get(row, *keys):
            for k in keys:
                if k in idx and idx[k] < len(row):
                    return row[idx[k]]
            return None

        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row or not row[0]:
                continue
            a = _num(get(row, "탐촉자 거리 a(mm)"))
            tc, to, t1, t2 = (_num(get(row, k)) for k in ("Tc(µs)", "To(µs)", "t1(µs)", "t2(µs)"))
            v = _num(get(row, "건전부 음속 V(km/s)"))
            if not any(x is not None for x in (a, tc, to, t1, t2, v)):
                continue
            d, memo = depth_mm(get(row, "측정방법(Tc-To/BS/Tc+V)", "측정방법(Tc-To/BS)"), a, tc, to, t1, t2, v)
            cs = cautions(d, a, get(row, "균열 속(마름/젖음/물참/모름)"), get(row, "철근(가로지름/가까움/없음/모름)"),
                          _num(get(row, "피복(mm)")), get(row, "균열 기울기(수직/경사/모름)"))
            out.setdefault(str(row[0]).strip(), []).append((d, memo, cs))
    wb.close()
    return out


def read_depths(path):
    """{번호: (깊이 mm 또는 None, 메모)} - 값이 하나라도 적힌 균열만 (균열마다 summarize)."""
    return {k: summarize(v) for k, v in read_measurements(path).items()}


def apply(out_dir, elem, cracks):
    """계획표 준비 + 측정값이 있으면 GPKG/Excel 에 깊이 열 추가. (측정 수, 전체 수, 양식 경로, {번호: (깊이, 메모)}) 반환."""
    import geopandas as gpd
    from openpyxl import load_workbook
    out_dir = Path(out_dir)
    tpl = out_dir / f"{elem}_균열깊이_입력.xlsx"
    ids = {c["id"] for c in cracks}
    if tpl.exists() and not read_measurements(tpl):
        # 값이 하나도 없는 양식은 지금 결과(번호·주요 균열·사람 판정)로 다시 만든다. 값이 있으면 절대 안 건드림
        tpl.unlink()
    gp = out_dir / f"{elem}_균열.gpkg"
    if not tpl.exists():
        try:
            import critical
            crit = critical.pick(out_dir.parent)
            main, cand = crit["main"], crit["cand"]
        except Exception:  # noqa: BLE001 - 주요 균열을 못 고르면 판정 '균열' 전부를 계획으로
            main, cand = [c for c in cracks if c.get("status") == "균열"], []
        plan = plan_rows(main, cand, crack_positions(gp) if gp.exists() else {}, load_tags())
        in_plan = {r["번호"] for r in plan}
        make_template(tpl, plan, [c for c in cracks if c["id"] not in in_plan])
    depths = read_depths(tpl)
    stale = [k for k in depths if k not in ids]  # 값은 있는데 지금 번호에 없는 행 -> 확인 필요
    if gp.exists():
        gdf = gpd.read_file(gp, layer="cracks")
        gdf["depth_mm"] = [round(depths[i][0], 1) if i in depths and depths[i][0] is not None else None for i in gdf["id"]]
        gdf["depth_note"] = [depths[i][1] if i in depths else "미측정" for i in gdf["id"]]
        gdf.to_file(gp, layer="cracks", driver="GPKG")
    xl = out_dir / f"{elem}_균열목록.xlsx"
    if xl.exists():
        wb = load_workbook(xl)
        ws = wb["균열목록"]
        heads = [c.value for c in ws[1]]
        for name in ("깊이(mm)", "깊이 측정"):  # 다시 실행해도 열이 늘지 않게 이름으로 찾음
            if name not in heads:
                col = len(heads) + 1
                ws.cell(1, col, name).font = copy(ws.cell(1, 1).font)
                ws.cell(1, col).fill = copy(ws.cell(1, 1).fill)
                heads.append(name)
        cd, cn = heads.index("깊이(mm)") + 1, heads.index("깊이 측정") + 1
        for r in range(2, ws.max_row + 1):
            d = depths.get(ws.cell(r, 1).value)
            ws.cell(r, cd, round(d[0], 1) if d and d[0] is not None else None)
            ws.cell(r, cn, d[1] if d else "미측정")
        wb.save(xl)
    measured = sum(1 for k, v in depths.items() if v[0] is not None and k in ids)
    for k in stale:
        depths[k] = (None, "번호가 지금 결과에 없음 (3D 투영을 다시 해서 번호가 바뀌었을 수 있음)")
    return measured, len(depths), tpl, depths


if __name__ == "__main__":  # 계산식 자체 점검: 깊이 50 mm, a 100 mm, 음속 4000 m/s 로 만든 전달시간이 50 mm 로 되돌아와야 함
    v = 4.0  # mm/µs
    a, d = 100.0, 50.0
    tc, to = 2 * math.hypot(a, d) / v, 2 * a / v
    t1, t2 = 2 * math.hypot(a, d) / v, 2 * math.hypot(2 * a, d) / v
    print("Tc-To", depth_mm("Tc-To", a, tc=tc, to=to))
    print("BS   ", depth_mm("BS", a, t1=t1, t2=t2))
    print("Tc+V ", depth_mm("Tc+V", a, tc=tc, v=v))
    print("잘못된 값", depth_mm("Tc-To", a, tc=10, to=20))
