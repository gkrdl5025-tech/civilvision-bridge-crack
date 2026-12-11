r"""
주요 균열 근접 재촬영 계획: 균열 폭을 0.2 mm 안으로 재려면 어디서 몇 장을 찍어야 하나

  python closeup_plan.py runs\<부재코드> [--gsd 0.2] [--lens 50]
  -> 결과\<부재>_근접촬영계획.xlsx (균열마다 위치·바라볼 방향·촬영 거리·장수, 렌즈별 거리표)

- 1픽셀 크기(GSD) = 촬영 거리 × 픽셀 크기 / 초점거리. Zenmuse P1: 35.9 mm 센서에 8192 픽셀 -> 픽셀 4.38 µm.
  지금 사진: P2 35 mm 렌즈 4.08 m -> 0.51 mm, S1 8.57 m -> 1.07 mm (촬영거리 = 3D 모델 중앙값, 11/17 예전 일부 사진 기준 - 12/2 전체 사진 결과의 report.json pixel_mm 는 P2 0.47~0.58 · S1 0.50 mm). 0.2 mm 를 재려면 50 mm 렌즈로 약 2.3 m,
  0.2 mm 폭이 2픽셀이 되게(측정 신뢰) 0.1 mm 면 약 1.1 m 까지 다가가야 한다.
- 면 전체를 이 거리로 다시 찍으면 사진이 수천 장이라, 전체 비행(지금 거리)으로 균열을 찾고 주요 균열만 근접 촬영한다.
- 위치·높이는 외관조사망도.gpkg(면별 펼친 좌표)와 주요균열.xlsx 와 같은 기준. 절대 좌표는 드론 GPS 오차(수 m)가 있다.
"""
import argparse
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import critical  # noqa: E402

PITCH_MM = 35.9 / 8192  # Zenmuse P1 픽셀 크기 (mm)
SENSOR = (35.9, 24.0)  # 센서 가로·세로 (mm)
LENSES = (24, 35, 50)  # P1 에 끼우는 DL 렌즈


def distance_for(gsd_mm, lens_mm):
    return gsd_mm * lens_mm / PITCH_MM / 1000  # m


def plan(work, gsd, lens, overlap=0.3):
    import geopandas as gpd
    work = Path(work)
    elem = work.name
    res = critical.pick(work)
    nE, _ = critical.tm_coords(work)
    g = work / "결과" / f"{elem}_외관조사망도.gpkg"
    geo = gpd.read_file(g, layer="cracks").set_index("id") if g.exists() else None
    faces = gpd.read_file(g, layer="faces").set_index("face") if g.exists() else None
    d = distance_for(gsd, lens)
    fw, fh = d * SENSOR[0] / lens, d * SENSOR[1] / lens  # 사진 한 장이 덮는 가로·세로 (m)
    rows = []
    for c in sorted(res["main"], key=lambda c: c["id"]):
        wall = c["face"] not in ("B", "T")
        dx = dy = c["length_m"]
        height = None
        if geo is not None and c["id"] in geo.index:
            x0, y0, x1, y1 = geo.loc[c["id"]].geometry.bounds
            dx, dy = x1 - x0, y1 - y0
            height = round((y0 + y1) / 2, 1) if wall else None
        n = math.ceil(max(dx, 0.01) / (fw * (1 - overlap))) * math.ceil(max(dy, 0.01) / (fh * (1 - overlap)))
        az = faces.loc[c["face"], "azimuth"] if faces is not None and c["face"] in faces.index else None
        look = (f"{(az + 180) % 360:.0f}° 방향을 봄 (면 {az:.0f}° 쪽에서)" if wall and az == az and az is not None
                else ("위를 봄 (아래에서)" if c["face"] == "B" else "아래를 봄 (위에서)"))
        N, E = nE.get(c["id"], ("", ""))
        rows.append([c["id"], critical.FACE_KO.get(c["face"], c["face"]), round(c["length_m"], 2), round(c["width_max_mm"], 2),
                     height, N, E, look, round(d, 2), n])
    return rows, d, fw, fh


def write(path, elem, rows, gsd, lens, d, fw, fh):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "근접촬영 계획"
    head = ["균열 번호", "면", "길이(m)", "지금 잰 폭(mm, 참고)", "높이(m, 벽 바닥 기준)", "북 N (m)", "동 E (m)",
            "카메라 방향", "촬영 거리(m)", "사진(장)"]
    ws.append(head)
    for r in rows:
        ws.append(r)
    ws.append(["합계", "", round(sum(r[2] for r in rows), 2), "", "", "", "", "", "", sum(r[-1] for r in rows)])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="23272B")
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    for col, w in zip("ABCDEFGHIJ", (20, 10, 9, 12, 12, 12, 12, 30, 11, 9)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    t = wb.create_sheet("렌즈별 거리")
    t.append(["렌즈 (mm)", "P2 지금 4.08 m 의 1픽셀(mm)", "S1 지금 8.57 m 의 1픽셀(mm)", "1픽셀 0.2 mm 거리(m)", "1픽셀 0.1 mm 거리(m)",
              "0.2 mm 때 한 장 범위(m)"])
    for f in LENSES:
        d2 = distance_for(0.2, f)
        t.append([f, round(4.08 * PITCH_MM / f * 1000, 2), round(8.57 * PITCH_MM / f * 1000, 2), round(d2, 2),
                  round(distance_for(0.1, f), 2), f"{d2 * SENSOR[0] / f:.2f} × {d2 * SENSOR[1] / f:.2f}"])
    for cell in t[1]:
        cell.font = Font(bold=True)
    for col in "ABCDEF":
        t.column_dimensions[col].width = 22
    n = wb.create_sheet("설명")
    for line in (
            f"{elem}: 주요 균열 {len(rows)}개를 1픽셀 {gsd} mm 로 다시 찍는 계획 (Zenmuse P1 + {lens} mm 렌즈)",
            f"촬영 거리 {d:.2f} m, 사진 한 장 범위 가로 {fw:.2f} m × 세로 {fh:.2f} m, 사진끼리 30 % 겹치게",
            "1픽셀 크기 = 촬영 거리 × 픽셀 크기(4.38 µm) / 초점거리. 폭을 믿으려면 균열 폭이 2픽셀 이상이어야 함",
            "  -> 0.2 mm 를 확실히 재려면 1픽셀 0.1 mm (50 mm 렌즈 약 1.1 m). 이 거리는 근접 비행이 위험해 주요 균열만 찍음",
            "카메라 방향: 면을 정면으로 (짐벌 pitch 0, 면에 수직). 높이·좌표는 3D 모델과 드론 GPS 기준이라 수 m 오차 -> 현장에서 균열을 보고 맞춤",
            "코핑 측면·상부처럼 점검자가 직접 접근하기 위험한 곳이 먼저. 지금 잰 폭은 해상도 한계로 실제보다 큼 (참고)",
            "근접 사진을 찍으면 같은 프로그램으로 다시 분석해 폭을 0.1~0.2 mm 단위로 다시 잰다"):
        n.append([line])
    n.column_dimensions["A"].width = 120
    wb.save(path)


def main():
    ap = argparse.ArgumentParser(description="주요 균열 근접 재촬영 계획 (폭 0.2 mm 측정용)")
    ap.add_argument("work", help=r"runs\<부재코드>")
    ap.add_argument("--gsd", type=float, default=0.2, help="목표 1픽셀 크기 mm (기본 0.2)")
    ap.add_argument("--lens", type=int, default=50, choices=LENSES, help="렌즈 초점거리 mm (기본 50)")
    a = ap.parse_args()
    work = Path(a.work)
    rows, d, fw, fh = plan(work, a.gsd, a.lens)
    path = work / "결과" / f"{work.name}_근접촬영계획.xlsx"
    write(path, work.name, rows, a.gsd, a.lens, d, fw, fh)
    print(f"{work.name}: 주요 균열 {len(rows)}개, 1픽셀 {a.gsd} mm -> {a.lens} mm 렌즈 {d:.2f} m 거리, "
          f"사진 {sum(r[-1] for r in rows)}장 -> {path.name}")


if __name__ == "__main__":
    main()
