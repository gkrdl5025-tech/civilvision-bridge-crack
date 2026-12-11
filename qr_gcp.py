r"""
사진 속 QR 태그(교수님 QR+RFID 지상기준점) 자동 찾기 -> ODM 지상기준점 파일

  python qr_gcp.py find <사진폴더> <출력.csv>
      사진마다 QR 태그를 찾아 태그 이름과 사진 안 위치(원본 파일 기준 픽셀)를 적는다.
  python qr_gcp.py gcp <QR태그.csv> <태그좌표.csv> <gcp_list.txt> [--epsg 5187]
      태그좌표.csv (열: tag, N, E, H - 태그 이름은 QR 글자 그대로, EPSG:5187 북·동·높이 m)와 합쳐
      OpenDroneMap 의 gcp_list.txt 를 만든다 (bridgecrack 은 ODM 프로젝트 폴더에 이 파일이 있으면 씀).

- 태그는 사진에서 작게(수백 픽셀) 찍혀 원본 전체로는 못 찾는 경우가 많아, 2,700 px 조각으로 겹쳐 나눠서 찾는다.
- 위치는 원본 파일의 픽셀 좌표 (P2 처럼 뒤집혀 저장된 사진도 돌리지 않은 원본 기준 - ODM 이 그대로 읽음).
- 같은 사진에서 같은 태그가 여러 조각에 걸리면 하나로 합친다. 글자를 못 읽고 위치만 잡힌 것은 '?' 로 남긴다.
"""
import argparse
import csv
import sys
from pathlib import Path

import cv2
import numpy as np

TILE, STEP = 2700, 2000


def imread(p):
    return cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)


def find_tags(img):
    """[(글자, 중심 x, 중심 y, 꼭짓점 4개)] - 원본 픽셀 좌표."""
    det = cv2.QRCodeDetectorAruco()
    H, W = img.shape[:2]
    found = []
    ys = sorted({min(y, max(H - TILE, 0)) for y in range(0, H, STEP)})
    xs = sorted({min(x, max(W - TILE, 0)) for x in range(0, W, STEP)})
    for y0 in ys:
        for x0 in xs:
            tile = img[y0:y0 + TILE, x0:x0 + TILE]
            ok, texts, pts, _ = det.detectAndDecodeMulti(tile)
            if not ok or pts is None:
                continue
            for t, q in zip(texts, pts):
                q = q.reshape(-1, 2) + [x0, y0]
                c = q.mean(0)
                hit = next((f for f in found if np.hypot(*(f[1] - c)) < 150), None)
                if hit is None:
                    found.append([t or "?", c, q])
                elif hit[0] == "?" and t:
                    hit[0] = t
    return [(t, float(c[0]), float(c[1]), q.round(1).tolist()) for t, c, q in found]


def save_rows(rows, out):
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["photo", "tag", "x", "y", "corners"])
        w.writeheader()
        w.writerows(rows)


def cmd_find(folder, out):
    photos = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in (".jpg", ".jpeg"))
    rows = []
    for i, p in enumerate(photos, 1):
        img = imread(p)
        for t, cx, cy, q in find_tags(img):
            rows.append({"photo": p.name, "tag": t, "x": round(cx, 1), "y": round(cy, 1), "corners": q})
        if i % 20 == 0 or i == len(photos):
            print(f"[{i}/{len(photos)}] 태그 {len(rows)}개", flush=True)
        if i % 100 == 0:  # 사진 1,500장이면 1~2시간이라 중간에 멈춰도 찾은 것이 남게 (11/15)
            save_rows(rows, out)
    save_rows(rows, out)
    tags = sorted({r["tag"] for r in rows})
    print(f"사진 {len(photos)}장 중 {len({r['photo'] for r in rows})}장에서 태그 {len(rows)}개, 종류 {len(tags)}: {', '.join(tags)}")


def cmd_gcp(tags_csv, coords_csv, out, epsg):
    coords = {}
    with open(coords_csv, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            coords[r["tag"].strip()] = (float(r["E"]), float(r["N"]), float(r["H"]))
    lines, missing = [f"EPSG:{epsg}"], set()
    with open(tags_csv, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["tag"] in coords:
                e, n, h = coords[r["tag"]]
                lines.append(f"{e:.3f} {n:.3f} {h:.3f} {float(r['x']):.1f} {float(r['y']):.1f} {r['photo']} {r['tag']}")
            else:
                missing.add(r["tag"])
    Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"gcp_list: 점 {len(lines) - 1}개 -> {out}" + (f" (좌표 없는 태그: {', '.join(sorted(missing))})" if missing else ""))


def main():
    ap = argparse.ArgumentParser(description="사진 속 QR 태그 찾기 / ODM 지상기준점 파일 만들기")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("find")
    a.add_argument("folder")
    a.add_argument("out")
    b = sub.add_parser("gcp")
    b.add_argument("tags_csv")
    b.add_argument("coords_csv")
    b.add_argument("out")
    b.add_argument("--epsg", type=int, default=5187)
    args = ap.parse_args()
    if args.cmd == "find":
        cmd_find(args.folder, args.out)
    else:
        cmd_gcp(args.tags_csv, args.coords_csv, args.out, args.epsg)


if __name__ == "__main__":
    sys.exit(main())
