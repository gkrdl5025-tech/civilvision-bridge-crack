"""
부재별 결과 보고서 PPT 자동 생성 (bridgecrack.py 9단계).
  python make_report.py <결과/report.json> <2d/3d/<부재>_cracks_3d.json> <출력.pptx>
같은 결과 폴더의 photos/ (균열 사진), <부재>_위치도.png 를 넣는다.
표·사진·면별 수는 주요 균열(critical.py 기준, 아주 작은 균열은 뺌)로 보여 주고, 전체 검출 망도는 참고로 뒤에 둔다.
"""
import json
import sys
from collections import Counter
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

sys.path.insert(0, str(Path(__file__).resolve().parent))
from crack_width import best_width  # noqa: E402

FONT = "맑은 고딕"
DARK, INK, MUTED, CARD, WHITE = "23272B", "1F2328", "5F6670", "F1F2F4", "FFFFFF"
YELLOW, ORANGE = "FFC400", "F28C28"
FACE = {"N": "북측면", "NE": "북동측면", "E": "동측면", "SE": "남동측면", "S": "남측면", "SW": "남서측면", "W": "서측면", "NW": "북서측면", "T": "상면", "B": "하면"}


def rgb(h):
    return RGBColor.from_string(h)


def font(run, size, color=INK, bold=False):
    run.font.size, run.font.bold = Pt(size), bold
    run.font.color.rgb = rgb(color)
    run.font.name = FONT
    rpr = run._r.get_or_add_rPr()  # 한글은 East Asian 글꼴 칸을 따로 봄
    ea = rpr.find(qn("a:ea"))
    if ea is None:
        ea = rpr.makeelement(qn("a:ea"), {})
        rpr.append(ea)
    ea.set("typeface", FONT)


def text(slide, x, y, w, h, lines, size=16, color=INK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, gap=6):
    """lines: 문자열 또는 [(문자열, {size,color,bold}), ...]"""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, ln in enumerate([lines] if isinstance(lines, str) else lines):
        s, o = (ln, {}) if isinstance(ln, str) else ln
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(gap)
        font(p.add_run(), o.get("size", size), o.get("color", color), o.get("bold", bold))
        p.runs[0].text = s
    return tb


def box(slide, x, y, w, h, fill=CARD):
    from pptx.enum.shapes import MSO_SHAPE
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    s.adjustments[0] = 0.06
    s.fill.solid()
    s.fill.fore_color.rgb = rgb(fill)
    s.line.fill.background()
    s.shadow.inherit = False
    return s


def page(prs, title, dark=False):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    bg = s.background.fill
    bg.solid()
    bg.fore_color.rgb = rgb(DARK if dark else WHITE)
    if title:
        text(s, 0.6, 0.45, 12.1, 0.8, title, 30, WHITE if dark else INK, True)
    return s


def text_width_pt(s, size):
    """글 한 줄의 너비 어림 (pt): 한글·한자는 글자 크기만큼, 영문·숫자는 0.6, 빈칸은 0.33."""
    return sum(0.33 if ch == " " else 0.6 if ord(ch) < 0x2E80 else 1.0 for ch in s) * size


def page2_quality(quality):
    """보고서 2쪽 '한눈에 보기' 상자에 넣을 신뢰도 줄 [(이름, 값)]. 11/19: 검사점·길이·폭 축척·측량 태그 정밀도 줄이 더해져 상자가 넘쳐서
    (P2 하행 시험), 2쪽에서는 '측량 태그 좌표 정밀도'는 빼고, 측량 태그에 맞춘 모델이면 'GPS 정밀도'도 뺀다 (위치를 GPS 로 정하지 않았으므로).
    두 줄 모두 '신뢰도와 한계' 쪽에는 그대로 있다."""
    tagged = any(q.startswith("3D 위치:") and "측량 태그 좌표에 맞춤" in q for q in quality)
    out = []
    for q in quality:
        if ":" not in q or q.startswith("주의"):
            continue
        k, v = q.split(":", 1)
        if k == "측량 태그 좌표 정밀도" or (tagged and k.startswith("GPS 정밀도")):
            continue
        out.append((k, v.strip()))
    return out


PAGE2_DROP = ("3D 모델 점검", "3D 정합 사진")  # 2쪽 상자가 가장 작은 글자로도 넘칠 때 이 차례로 뺌 (11/23)


def fit_facts(facts, width_in, height_in, gap=2):
    """[(이름, 값)] 을 너비 width_in·높이 height_in (인치) 상자에 넣을 글자 크기를 고른다 -> (이름 크기, 값 크기, 넣을 목록).
    2026-11-17: 덩어리별로 세운 모델은 '3D 모델 점검'·'축척' 줄이 길어 상자 밖으로 넘쳤다 (P2 하행 전체 보고서 2쪽).
    긴 값은 괄호 앞까지만 보이고 (전체 글은 '신뢰도와 한계' 쪽에 그대로 있음), 그래도 넘치면 글자를 줄인다."""
    import math
    w = width_in * 72

    def lines(s, size):
        return max(1, math.ceil(text_width_pt(s, size) * 1.05 / w))

    facts = [(k, v.split(" (")[0] if lines(v, 14) > 1 and " (" in v else v) for k, v in facts]
    # 11/23: 가장 작은 글자로도 넘치면 덜 중요한 기술 줄부터 2쪽에서 뺌 ('신뢰도와 한계' 쪽에는 그대로) - '독립 대조' 줄이 더해져
    # S1·P2 상행 2쪽 마지막 줄(추정 최대폭)이 상자 아래로 넘쳤음. 지금까지 넘치지 않던 보고서는 그대로
    drop = [d for d in PAGE2_DROP]
    while True:
        for ks, vs in ((12, 16), (11, 14), (10, 13), (10, 12), (9, 11), (8, 10)):
            h = sum((ks * 1.2 + gap) * lines(k, ks) + (vs * 1.2 + gap) * lines(v, vs) for k, v in facts)
            if h <= height_in * 72:
                return ks, vs, facts
        k = next((d for d in drop if any(f[0] == d for f in facts)), None)
        if k is None:
            return ks, vs, facts
        drop.remove(k)
        facts = [f for f in facts if f[0] != k]


def pen_rows(d):
    """펜 등급초안 json -> 표 줄 [[부재, 면, 등급 초안, 상태, 근거 결함, 근거 값, 확인 전 균열까지, 주요 균열 (사람 확인 / 판정 보류)], ...]"""
    rows = []
    for m in d.get("members", []):
        sp = "~".join(dict.fromkeys(m["spread"])) if m.get("spread") else ""
        rows.append([m["member"], ", ".join(m["faces"]), m["grade"] or "없음", m["status"], m["by"] or "-",
                     f"{m['value']} mm" + (f" ({sp})" if sp else "") if m.get("value") is not None else "-",
                     m["if_all"] or "없음", f"{m['n_main']} ({m['n_human']} / {m['n_hold']})"])
    for u in d.get("unknown_faces", []):
        rows.append(["형식 확인 전", u["면"], "없음", "기준 미확인", "-", "-", "-", f"{u['주요 균열 수']} ({u.get('전문가 확인 수', u.get('사람 확인 수', 0))} / 0)"])  # 11/27 전에 저장한 펜 JSON 은 옛 키('사람 확인 수')
    return rows


def pen_slide(prs, res, elem):
    """펜(agent_pen.py)의 상태평가 등급 초안 한 쪽 (11/23). 결과\\<부재>_펜_등급초안.json 이 없으면 쪽을 만들지 않고 False.
    등급은 소문자 a~e 만, 종합 안전등급(대문자 A~E)은 쓰지 않음 (펜의 B-5 규칙과 같음)."""
    p = res / f"{elem}_펜_등급초안.json"
    if not p.exists():
        return False
    d = json.load(open(p, encoding="utf-8"))
    sl = page(prs, "상태평가 등급 초안 (펜 · 균열 항목만)")
    text(sl, 0.6, 1.15, 12.1, 0.6, "AI 초안 - 주요 균열의 폭을 「시설물의 안전 및 유지관리 실시 세부지침」(안전점검·진단 편 2026.1) 상태평가 기준표에 "
         "대조함. 전문가가 균열로 확인하기 전인 선은 등급을 내지 않음(판정 보류). 종합 안전등급은 책임기술자가 정하며 여기에는 쓰지 않음", 12, MUTED)
    rows = pen_rows(d)
    hdr = ["부재", "면", "등급 초안", "상태", "근거 결함", "근거 값 (±20 % 면)", "확인 전 균열까지", "주요 균열 (전문가 확인 / 보류)"]
    widths = (1.25, 1.45, 0.95, 1.1, 2.45, 1.75, 1.2, 1.95)
    y = 1.85
    if rows:
        rh = 0.38
        tb = sl.shapes.add_table(len(rows) + 1, len(hdr), Inches(0.6), Inches(y), Inches(12.1), Inches(rh * (len(rows) + 1))).table
        for j, w in enumerate(widths):
            tb.columns[j].width = Inches(w)
        for i, row in enumerate([hdr] + rows):
            for j, v in enumerate(row):
                cell = tb.cell(i, j)
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(DARK if i == 0 else (CARD if i % 2 == 0 else WHITE))
                cell.margin_top = cell.margin_bottom = Inches(0.03)
                tf = cell.text_frame
                tf.paragraphs[0].alignment = PP_ALIGN.CENTER if j in (2, 3, 6) else PP_ALIGN.LEFT
                rr = tf.paragraphs[0].add_run()
                rr.text = v
                serious = i and j == 2 and v in ("d", "e")
                graded = i and j == 2 and v in tuple("abcde")
                font(rr, 12 if i == 0 else 13 if graded else 11, WHITE if i == 0 else ORANGE if serious else MUTED if (j == 2 and not graded) else INK,
                     i == 0 or graded)
        y += rh * (len(rows) + 1) + 0.25
    else:
        text(sl, 0.6, y, 12.1, 0.4, "등급을 낼 주요 균열이 없음", 16, MUTED)
        y += 0.6
    lines = []
    serious = [(m["member"], i) for m in d.get("members", []) for i in m.get("serious", [])]
    if serious:
        by = {g["id"]: g for g in d.get("defects", [])}
        ids = [f"{i} ({by[i]['value']} mm, {by[i]['grade']})" if i in by else i for _, i in serious]
        lines.append((f"중대한 결함 해당 여부 확인 필요 - 세부지침 교량편 1.1.4 (균열 상태평가 d 이하), 전문가 확인 균열 {len(ids)}개, 모두 사진 추정 폭이라 잠정: "
                      + ", ".join(ids[:6]) + (f" 외 {len(ids) - 6}개" if len(ids) > 6 else ""), {"size": 12, "color": "8A4B08"}))
    b, pb = d.get("bands") or {}, d.get("photo_bands") or {}
    if b:
        lines.append(("주요 균열: " + " · ".join(f"{k} {v}개" for k, v in b.items() if v)
                      + (" | 참고 - 판정 보류까지 사진 폭 구간: " + " · ".join(f"{k} {v}개" for k, v in pb.items() if v) if any(pb.values()) else ""),
                      {"size": 12}))
    lines.append(("등급 초안 = 그 부재에서 전문가가 균열로 확인한 주요 균열 가운데 가장 나쁜 등급 (교량편 1.4.2 '최젓값'). '확정'은 전문가 확인 + 현장 균열자 값 + "
                  "원문 기준표 행일 때만 - 지금은 사진 폭이라 모두 잠정", {"size": 11, "color": MUTED}))
    text(sl, 0.6, y, 12.1, 6.95 - y, lines, gap=6)
    llm = (d.get("llm") or {}).get("cost", "")
    text(sl, 0.6, 6.95, 12.1, 0.35, f"근거·현장 확인 항목·규칙 검사 기록: {elem}_펜_보고서초안.html · 기준표 {d['criteria']['file']} ({d['criteria']['sha']}) · "
         f"서술: {'정해진 문장틀' if (d.get('llm') or {}).get('backend') == 'none' else llm} · 만든 때 {d.get('created', '?')}", 10, MUTED)
    return True


def fit_paragraphs(lines, width_in, height_in, sizes=(15, 14, 13, 12), gap=10):
    """여러 문단을 한 쪽 글 상자에 넣을 글자 크기 -> (크기, [[문단, ...], ...]). 가장 작은 크기로도 넘치면 여러 쪽으로 나눈다 (11/23,
    '신뢰도와 한계' 쪽 - 줄 수는 layout_needs 와 같은 방식으로 어림: 글 폭 / 상자 폭, 한 줄 = 글자 크기 x 1.2, 문단 사이 gap pt)."""
    import math
    w, room = width_in * 72, height_in * 72

    def high(s, size):
        return math.ceil(text_width_pt(s, size) * 1.05 / w) * size * 1.2 + gap

    for size in sizes:
        if sum(high(s, size) for s in lines) <= room:
            return size, [list(lines)]
    size = sizes[-1]
    pages, cur, used = [], [], 0.0
    for s in lines:
        h = high(s, size)
        if cur and used + h > room:
            pages.append(cur)
            cur, used = [], 0.0
        cur.append(s)
        used += h
    if cur:
        pages.append(cur)
    return size, pages


def layout_needs(needs, width_in=9.1, page_h=5.3, gap=0.15, pad=0.24, min_h=1.0):
    """'확인 필요' 항목을 쪽으로 나눈다 -> [[(항목, 까닭, 필요한 것, 상자 높이(인치), 까닭 글자 크기, 필요한 것 글자 크기), ...], ...]
    2026-11-17: 상자 높이가 1.2 인치로 고정이라, 긴 글(구간별 축척·QR 무늬 크기 축척)이 상자 밖으로 넘쳐 다음 상자와 겹치고
    '필요한 것' 줄이 가려졌다 (S1 전체 보고서 9쪽). 글 줄 수로 상자 높이를 정하고 한 쪽에 들어가는 만큼만 놓는다.
    한 항목이 한 쪽보다 길면 글자를 줄인다."""
    import math
    w = width_in * 72

    def lines(s, size):
        return max(1, math.ceil(text_width_pt(s, size) * 1.05 / w))

    pages, cur, used = [], [], 0.0
    for item, why, how in needs:
        for s1, s2 in ((14, 13), (13, 12), (12, 11), (11, 10), (10, 9)):
            h = (lines(why, s1) * s1 * 1.2 + 3 + lines("필요한 것: " + how, s2) * s2 * 1.2) / 72 + pad
            if h <= page_h:
                break
        h = max(min_h, h)
        if cur and used + h > page_h:
            pages.append(cur)
            cur, used = [], 0.0
        cur.append((item, why, how, h, s1, s2))
        used += h + gap
    if cur:
        pages.append(cur)
    return pages


def picture_fit(slide, path, x, y, w, h):
    from PIL import Image
    iw, ih = Image.open(path).size
    s = min(w / iw, h / ih)
    slide.shapes.add_picture(str(path), Inches(x + (w - iw * s) / 2), Inches(y + (h - ih * s) / 2),
                             Inches(iw * s), Inches(ih * s))


def main():
    rep = json.load(open(sys.argv[1], encoding="utf-8"))
    cracks = json.load(open(sys.argv[2], encoding="utf-8"))["cracks"]
    out = Path(sys.argv[3])
    res = Path(sys.argv[1]).parent
    elem = rep["elem"]
    real = [c for c in cracks if c["status"] == "균열"]
    total = sum(c["length_m"] for c in cracks)
    s = rep["summary"]
    sys.path.insert(0, str(Path(__file__).resolve().parent))

    # 주요 균열 (아주 작은 균열은 빼고): critical.py 기준으로 고름. 고르지 못하면 판정=균열 전체로
    crit = None
    try:
        import critical
        crit = critical.pick(res.parent)
        try:
            xy, crs = critical.tm_coords(res.parent)
        except Exception:  # noqa: BLE001 - 좌표가 없어도 목록은 만든다
            xy, crs = {}, None
        critical.write_xlsx(crit, res / f"{elem}_주요균열.xlsx", xy, crs)
        critical.write_json(crit, res / f"{elem}_주요균열.json", crs)  # 이 뒤의 QGIS 3D 보기·입면도가 이 목록을 읽음
    except Exception as e:  # noqa: BLE001
        print(f"주요 균열을 고르지 못했습니다: {e}")
    if crit and crit.get("joint"):  # 곧은 가로·세로 이음선(11/26 교수님 피드백)은 균열이 아니라서 전체 수·길이에서도 뺌
        jids = {c["id"] for c in crit["joint"]}
        cracks = [c for c in cracks if c["id"] not in jids]
        real = [c for c in cracks if c["status"] == "균열"]
        total = sum(c["length_m"] for c in cracks)
    major = crit["main"] if crit else real
    name = "주요 균열" if crit else "균열 판정"
    top = sorted(major, key=lambda c: (-best_width(c), -c["length_m"]))[:12]  # 폭 순 (12/1 - 주요 균열은 폭이 기준)
    faces = Counter(c["face"] for c in major)

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

    # 1 표지
    sl = page(prs, None, dark=True)
    text(sl, 0.8, 2.2, 11.5, 1.0, elem, 54, YELLOW, True)
    text(sl, 0.8, 3.3, 11.5, 0.8, "균열 점검 결과", 32, WHITE, True)
    text(sl, 0.8, 4.3, 11.5, 0.5, f"드론 사진 {rep['n_photos']}장 자동 분석 · {rep['date']}", 18, "C9CDD2")
    text(sl, 0.8, 6.4, 11.5, 0.4, "bridgecrack.py 자동 생성 · 수치는 프로토타입 근사값 (확인 필요 사항 참고)", 12, "9AA0A8")

    # 2 한눈에 보기 (주요 균열 기준, 전체 검출 수는 참고로)
    sl = page(prs, "한눈에 보기")
    if crit:
        stats = [(f"{len(major)}", "주요 균열"), (f"{sum(c['length_m'] for c in major):.1f} m", "주요 균열 총 길이"),
                 (f"{len(crit['cand'])}", "확인 후보 (전문가 확인 필요)"), (f"{len(cracks)}", "전체 검출 (작은 것 포함)")]
    else:
        stats = [(f"{len(cracks)}", "3D 통합 균열"), (f"{len(real)}", "균열 판정"),
                 (f"{len(cracks) - len(real)}", "검토필요"), (f"{total:.1f} m", "총 길이")]
    for i, (v, lab) in enumerate(stats):
        x = 0.6 + i * 3.08
        box(sl, x, 1.45, 2.85, 1.55)
        text(sl, x + 0.3, 1.6, 2.4, 0.8, v, 36, ORANGE if lab == "검토필요" or "후보" in lab else MUTED if "전체" in lab else INK, True)
        text(sl, x + 0.3, 2.45, 2.4, 0.4, lab, 14, MUTED)
        if crit and i == 0 and major:
            # 주요 균열 가운데 사람이 '맞음'이라 한 수 (11/17): 검수한 적 없는 부재(P2 상행 477개 가운데 0개)는 길이 순 상위가 거푸집 이음·
            # 경계선 같은 균열 아닌 선으로 채워져 있었다 - 첫 장의 숫자를 확인된 균열 수로 읽지 않게 바로 아래에 적는다
            seen = sum(c.get("human") == "yes" for c in major)
            text(sl, x + 0.3, 2.7, 2.4, 0.25, f"전문가 확인 {seen}/{len(major)}개", 11, ORANGE if seen < 0.5 * len(major) else MUTED)
    order = [f for f in FACE if faces.get(f)]
    if order:
        cd = CategoryChartData()
        cd.categories = [FACE[f] for f in order]
        cd.add_series("균열 수", [faces[f] for f in order])
        ch = sl.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(0.6), Inches(3.35), Inches(6.6), Inches(3.7), cd).chart
        ch.has_legend = False
        ch.has_title = True
        ch.chart_title.text_frame.text = f"면별 {name} 수"
        font(ch.chart_title.text_frame.paragraphs[0].runs[0], 14, INK, True)
        pl = ch.plots[0]
        pl.gap_width = 60
        pl.has_data_labels = True
        pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        pl.data_labels.font.size, pl.data_labels.font.name = Pt(12), FONT
        pl.series[0].format.fill.solid()
        pl.series[0].format.fill.fore_color.rgb = rgb(YELLOW)
        ch.value_axis.visible = False
        ch.value_axis.has_major_gridlines = False
        ch.category_axis.tick_labels.font.size, ch.category_axis.tick_labels.font.name = Pt(12), FONT
        ch.category_axis.reverse_order = True
    else:
        text(sl, 0.6, 4.9, 6.6, 0.5, f"{name} 없음", 18, MUTED, align=PP_ALIGN.CENTER)
    facts = [("촬영거리(중앙값)", f"{s.get('촬영거리(중앙값, m)', '-')} m")]
    if rep.get("pixel_mm"):
        facts.append(("사진 1픽셀", f"약 {rep['pixel_mm']:.2f} mm"))
    facts += page2_quality(rep["quality"])
    if crit and crit.get("joint"):
        facts.append(("곧은 이음선", f"{len(crit['joint'])}개 · {crit['joint_m']:g} m 뺌 (길고 곧은 가로·세로 선 = 시공·거푸집 이음 추정)"))
    facts.append((f"추정 최대폭({name})", f"{max((best_width(c) for c in major), default=0):.2f} mm"))
    box(sl, 7.6, 3.35, 5.13, 3.7)
    ks, vs, facts = fit_facts(facts, 4.6, 3.3)
    text(sl, 7.9, 3.55, 4.6, 3.3, [(f"{k}", {"size": ks, "color": MUTED}) if j % 2 == 0 else (v, {"size": vs, "bold": True})
                                   for k, v in facts for j in (0, 1)], gap=2)

    # 3 위치도
    sl = page(prs, "위치도")
    mp = res / f"{elem}_위치도.png"
    if mp.exists():
        picture_fit(sl, mp, 0.6, 1.4, 8.4, 5.6)
    else:
        text(sl, 0.6, 3.5, 8.4, 0.5, "위치도 그림 없음 (QGIS 미설치)", 16, MUTED)
    text(sl, 9.4, 1.5, 3.4, 5.4, [("노랑 = 균열, 주황 = 검토필요", {"bold": True}),
                                  ("배경: Esri 위성영상", {"color": MUTED, "size": 13}),
                                  ("", {}),
                                  ("QGIS 에서 보기", {"bold": True}),
                                  (f"{elem}_QGIS.qgz 더블클릭 → 균열을 클릭하면 사진이 뜸", {"size": 13}),
                                  ("", {}),
                                  ("3D 로 보기", {"bold": True}),
                                  ("뷰어_열기.bat 더블클릭", {"size": 13}),
                                  ("", {}),
                                  ("위에서 내려다본 그림이라 교각 벽면 균열은 겹쳐 보임 → 외관조사망도 (면별 전개도)", {"color": MUTED, "size": 12})],
         15, gap=4)

    # 4 주요 균열 집계: 길이 구간 · 면별 표 · 고른 기준 (목록 전체는 <부재>_주요균열.xlsx)
    if crit:
        r, cand = crit["rules"], crit["cand"]
        sl = page(prs, f"주요 균열 집계 ({len(major)}개 / 전체 {len(cracks)}개)")
        # 폭 구간 (12/1: 주요 균열은 폭이 기준 - 그 전에는 길이 구간)
        cuts = sorted({r["min_width_mm"], *(v for v in (0.5, 1.0) if v > r["min_width_mm"])})
        stats = [(f"{sum(best_width(c) >= cuts[-1] for c in major)}", f"주요 · 폭 {cuts[-1]:g} mm 이상")]
        stats += [(f"{sum(lo <= best_width(c) < hi for c in major)}", f"주요 · 폭 {lo:g} ~ {hi:g} mm") for lo, hi in zip(cuts, cuts[1:])][::-1]
        stats.append((f"{len(cracks) - len(major) - len(cand)}", "뺀 균열 (작거나 불확실)"))
        for i, (v, lab) in enumerate(stats):
            x = 0.6 + i * 3.08
            box(sl, x, 1.4, 2.85, 1.35)
            text(sl, x + 0.3, 1.5, 2.4, 0.7, v, 30, MUTED if "뺀" in lab else INK, True)
            text(sl, x + 0.3, 2.25, 2.4, 0.4, lab, 13, MUTED)
        rows = [["면", "주요 균열", "총 길이 (m)", "가장 넓은 것 (mm)", "확인 후보"]]
        for f in [f for f in FACE if any(c["face"] == f for c in major + cand)]:
            ls = [c["length_m"] for c in major if c["face"] == f]
            ws_ = [best_width(c) for c in major if c["face"] == f]
            rows.append([FACE[f], f"{len(ls)}", f"{sum(ls):.1f}", f"{max(ws_):.2f}" if ws_ else "-", f"{sum(c['face'] == f for c in cand)}"])
        rows.append(["합계", f"{len(major)}", f"{sum(c['length_m'] for c in major):.1f}", "", f"{len(cand)}"])
        tb = sl.shapes.add_table(len(rows), 5, Inches(0.6), Inches(3.0), Inches(7.6), Inches(0.36 * len(rows))).table
        for j, w in enumerate((1.6, 1.4, 1.6, 1.6, 1.4)):
            tb.columns[j].width = Inches(w)
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                cell = tb.cell(i, j)
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(DARK if i == 0 else (CARD if i % 2 == 0 else WHITE))
                tf = cell.text_frame
                tf.paragraphs[0].alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.RIGHT
                rr = tf.paragraphs[0].add_run()
                rr.text = v
                font(rr, 12, WHITE if i == 0 else INK, i in (0, len(rows) - 1))
        text(sl, 8.6, 3.0, 4.15, 3.9, [
            ("고른 기준", {"bold": True}),
            (f"추정 최대폭 {r['min_width_mm']:g} mm 이상 (폭이 기준)", {"size": 12, "bold": True}),
            ("판정 '균열' (검증기가 확신) 또는 전문가 확인" if r["status"] == "균열" else "판정 무관", {"size": 12}),
            (f"사진 {r['min_photos']}장 이상에서 확인", {"size": 12}),
            *([(f"길이 {r['min_length_m']:g} m 이상", {"size": 12})] if r["min_length_m"] > 0 else []),
            ("", {}),
            ("확인 후보", {"bold": True}),
            (f"검토필요지만 길이 {r['review_min_length_m']} m·사진 {r['review_min_photos']}장 이상", {"size": 12}),
            ("", {}),
            (f"전체 목록·사진 링크: {elem}_주요균열.xlsx", {"size": 12}),
            *([(f"전문가 검수 반영: 균열 맞음 {crit['human']['yes']} · 아님 {crit['human']['no']} (뺌)", {"size": 12, "bold": True})]
              if crit["human"]["yes"] or crit["human"]["no"] else []),
            *([(f"폭 {r['min_width_mm']:g} mm 미만으로 빠진 것 {len(crit['narrow'])}개 (목록 시트에 남김)", {"size": 12})]
              if crit.get("narrow") else []),
            *([(f"곧은 가로·세로 이음선 {len(crit['joint'])}개 · {crit['joint_m']:g} m 뺌 (목록 시트)", {"size": 12, "bold": True})]
              if crit.get("joint") else []),
            ("", {}),
            ("주의: 폭은 밝기 기반 추정(±20 % 안팎, 넓은 쪽). 길고 곧은 이음선은 뺐지만(전문가가 균열로 본 것은 남김) 남은 선도 전문가 확인 필요",
             {"size": 11, "color": "8A4B08"})], 13, gap=3)
        if major:
            try:
                import make_elevation
                pdf2, png2, dxf2 = make_elevation.build(res.parent, res, only={c["id"] for c in major}, suffix="_주요균열")
                sl = page(prs, "외관조사망도 - 주요 균열만")
                picture_fit(sl, png2, 0.6, 1.25, 12.1, 5.55)
                text(sl, 0.6, 6.85, 12.1, 0.35, f"{pdf2.name} · {dxf2.name} · 목록: {elem}_주요균열.xlsx", 12, MUTED)
            except Exception as e:  # noqa: BLE001
                print(f"주요 균열 망도를 만들지 못했습니다: {e}")

    # 5 주요 균열 표 (폭 순, 12/1)
    sl = page(prs, f"{name} (폭 순 상위 {len(top)}개)" if top else name)
    if top:
        # '사람 확인' 칸 (2026-11-17): 길이 순 상위에는 곧게 뻗은 거푸집 이음·부재 모서리가 섞여 있다 (P2 하행 전체: 상위 6개 가운데 사람이 본 것은 2개).
        # 어느 것이 검수에서 '균열 맞음'을 받은 것이고 어느 것이 아직 사람이 안 본 것인지를 그대로 보여 준다 (분류는 바꾸지 않음)
        hdr = ["번호", "면", "길이 (m)", "추정 최대폭 (mm)", "검출 사진"] + (["전문가 확인"] if crit else [])
        widths = (3.9, 1.6, 1.7, 2.1, 1.4, 1.4) if crit else (4.3, 1.8, 2.0, 2.2, 1.8)
        tb = sl.shapes.add_table(len(top) + 1, len(hdr), Inches(0.6), Inches(1.4), Inches(12.1), Inches(0.4 * (len(top) + 1))).table
        for j, w in enumerate(widths):
            tb.columns[j].width = Inches(w)
        for i, row in enumerate([hdr] + [[c["id"], FACE.get(c["face"], c["face"]), f"{c['length_m']:.2f}",
                                          f"{best_width(c):.2f}", f"{c['photos']}장"] + (["맞음" if c.get("human") == "yes" else "아직"] if crit else [])
                                         for c in top]):
            for j, v in enumerate(row):
                cell = tb.cell(i, j)
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(DARK if i == 0 else (CARD if i % 2 == 0 else WHITE))
                cell.margin_top = cell.margin_bottom = Inches(0.04)
                tf = cell.text_frame
                tf.paragraphs[0].alignment = (PP_ALIGN.LEFT, PP_ALIGN.CENTER)[j] if j < 2 else PP_ALIGN.CENTER if j == 5 else PP_ALIGN.RIGHT
                rr = tf.paragraphs[0].add_run()
                rr.text = v
                font(rr, 13, WHITE if i == 0 else MUTED if (j == 5 and v == "아직") else INK, i == 0 or (j == 5 and v == "맞음"))
        seen = sum(c.get("human") == "yes" for c in major) if crit else 0
        text(sl, 0.6, 6.85, 12.1, 0.55, [
            ("추정 최대폭: 밝기 기반(픽셀보다 가는 폭까지, ±20 % 안팎) - 확정은 근접 촬영·균열폭 게이지"
             + (f" · 전체 목록: {elem}_주요균열.xlsx" if crit else ""), {}),
            *([(f"전문가 확인: 검수에서 '균열 맞음'으로 판정한 것 ({name} {len(major)}개 가운데 {seen}개). '아직' = 전문가가 안 본 것 - "
                "길게 곧은 선은 거푸집 이음·부재 모서리일 수 있음", {})] if crit else [])], 11, MUTED, gap=2)
    else:
        text(sl, 0.6, 2.0, 12.1, 0.5, "기준에 드는 균열이 없습니다 - 관리 화면 '주요 균열' 탭에서 기준을 확인", 18, MUTED)

    # 4-2 균열 깊이 (현장 초음파 값이 있을 때만)
    dep = rep.get("depths") or {}
    if dep:
        by_id = {c["id"]: c for c in cracks}
        rows = sorted(dep.items(), key=lambda kv: -kv[1][0])[:12]
        sl = page(prs, f"균열 깊이 (현장 초음파 측정 {len(dep)}개)")
        # 11/18: 메모에 측정 수·범위·주의(얕게 나왔을 수 있음 등)가 들어가므로 마지막 칸을 넓힘 (crack_depth.summarize)
        hdr = ["번호", "면", "추정 최대폭 (mm)", "깊이 (mm)", "측정 · 주의"]
        tb = sl.shapes.add_table(len(rows) + 1, 5, Inches(0.6), Inches(1.4), Inches(12.1), Inches(0.4 * (len(rows) + 1))).table
        for j, w in enumerate((3.2, 1.3, 1.7, 1.3, 4.6)):
            tb.columns[j].width = Inches(w)
        text(sl, 0.6, 6.85, 12.1, 0.35, "초음파 깊이는 '적어도 이만큼'으로 읽음 (균열 속 물·철근·붙은 균열면은 깊이를 얕게 만듦) - 확정이 필요하면 코어. "
             "깊이 = 균열마다 잰 값 가운데 가장 깊은 값", 11, MUTED)
        for i, row in enumerate([hdr] + [[k, FACE.get(by_id.get(k, {}).get("face"), "-"),
                                          f"{best_width(by_id[k]):.2f}" if k in by_id else "-", f"{d:.1f}", m]
                                         for k, (d, m) in rows]):
            for j, v in enumerate(row):
                cell = tb.cell(i, j)
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(DARK if i == 0 else (CARD if i % 2 == 0 else WHITE))
                tf = cell.text_frame
                tf.paragraphs[0].alignment = (PP_ALIGN.LEFT, PP_ALIGN.CENTER)[j] if j < 2 else PP_ALIGN.LEFT if j == 4 else PP_ALIGN.RIGHT
                r = tf.paragraphs[0].add_run()
                r.text = v
                font(r, 11 if (j == 4 and i) else 13, WHITE if i == 0 else INK, i == 0)

    # 6 주요 균열 사진
    shots = [c for c in top if (res / "photos" / f"{c['id']}.jpg").exists()][:6]
    if shots:
        sl = page(prs, f"{name} 사진 (폭 순)")
        for k, c in enumerate(shots):
            x, y = 0.6 + (k % 3) * 4.1, 1.35 + (k // 3) * 3.05
            picture_fit(sl, res / "photos" / f"{c['id']}.jpg", x, y, 3.9, 2.6)
            text(sl, x, y + 2.65, 3.9, 0.3, f"{c['id']} · {c['length_m']:.2f} m"
                 + ((" · 전문가 확인" if c.get("human") == "yes" else " · 전문가 확인 전") if crit else ""), 12, MUTED, align=PP_ALIGN.CENTER)

    # 6-2 외관조사망도 전체 (면별 전개도, 작은 균열 포함): make_elevation.py 로 PDF·DXF·PNG. 실패해도 보고서는 계속
    try:
        import make_elevation
        pdf, png, dxf = make_elevation.build(res.parent, res)
        sl = page(prs, "외관조사망도 - 전체 (작은 균열 포함, 참고)")
        picture_fit(sl, png, 0.6, 1.25, 12.1, 5.55)
        text(sl, 0.6, 6.85, 12.1, 0.35, f"면별 확대(모든 균열 번호): {pdf.name}  ·  CAD 편집용: {dxf.name}", 12, MUTED)
    except Exception as e:  # noqa: BLE001
        print(f"외관조사망도를 만들지 못했습니다: {e}")

    # 6-3 상태평가 등급 초안 (펜, 11/23) - bridgecrack 보고서 단계가 이 보고서보다 먼저 agent_pen 을 돌려 결과\<부재>_펜_등급초안.json 을 남김
    try:
        if not pen_slide(prs, res, elem):
            print("펜 등급 초안이 없어 그 쪽은 뺌 (python agent_pen.py <작업 폴더>)")
    except Exception as e:  # noqa: BLE001 - 등급 초안 쪽이 안 돼도 보고서는 만든다
        print(f"펜 등급 초안 쪽을 만들지 못했습니다: {e}")

    # 6 확인 필요 사항 (프로그램이 모르는 것)
    needs = rep["needs"]
    for n, pg in enumerate(layout_needs(needs) or [[]]):  # 상자 높이는 글 길이에 맞춤 (layout_needs)
        sl = page(prs, "확인 필요 사항" + (" (계속)" if n else ""))
        text(sl, 0.6, 1.2, 12.1, 0.4, "프로그램이 추측하지 않고 남긴 항목입니다. 아래 정보가 있으면 결과를 믿을 수 있게 됩니다.", 14, MUTED)
        if not needs:
            text(sl, 0.6, 2.0, 12.1, 0.5, "없음", 18)
        y = 1.8
        for item, why, how, h, s1, s2 in pg:
            box(sl, 0.6, y, 12.1, h)
            text(sl, 0.9, y + 0.12, 2.4, h - 0.24, item, 16, INK, True, anchor=MSO_ANCHOR.MIDDLE)
            text(sl, 3.4, y + 0.12, 9.1, h - 0.24, [(why, {"size": s1}), ("필요한 것: " + how, {"size": s2, "color": "8A4B08"})], gap=3)
            y += h + 0.15

    # 7 신뢰도와 한계
    lim = rep["quality"] + [
        "균열 판정은 AI 결과라 오탐(철제 통로, 거푸집 이음, 모서리)과 미탐이 있음 - 검토필요 항목은 전문가 확인 필요",
        # 축척 근거: 덩어리별로 세운 모델은 위의 '축척:' 줄에 무엇으로 정했는지(측량 태그·QR 무늬 크기·상대 고도) 적혀 있다 (11/17 전에는 늘 드론 GPS)
        ("길이·폭은 3D 모델 축척 기준 근사값 (축척 근거는 위 '축척' 줄)" if any(q.startswith("축척:") for q in rep["quality"])
         else "길이·폭은 3D 모델(드론 GPS 축척) 기준 근사값"),
        f"분석 모델: {Path(rep['model']).name}"]
    if crit:
        r = crit["rules"]
        lim.insert(0, f"주요 균열 = 추정 최대폭 {r['min_width_mm']:g} mm 이상 · {'판정 균열(또는 전문가 확인) · ' if r['status'] == '균열' else ''}"
                      f"사진 {r['min_photos']}장 이상" + (f" · 길이 {r['min_length_m']:g} m 이상" if r["min_length_m"] > 0 else "")
                      + " (주요균열_기준.json 에서 바꿈). 폭은 사진 밝기로 추정 - 사진 1픽셀이 약 0.5 mm 라 0.2~0.3 mm 는 근접 촬영·게이지로 확인")
    size, pages = fit_paragraphs(lim, 12.1, 5.5)  # 11/23: 15 pt 고정이라 '독립 대조' 줄이 더해진 S1 에서 마지막 두 줄이 쪽 밖으로 넘쳤음
    for k, pg in enumerate(pages):
        sl = page(prs, "신뢰도와 한계" + (" (계속)" if k else ""))
        text(sl, 0.6, 1.5, 12.1, 5.5, [(ln, {"size": size}) for ln in pg], gap=10)

    prs.save(out)
    print(f"보고서: {out} ({len(prs.slides)}장)")


if __name__ == "__main__":
    main()
