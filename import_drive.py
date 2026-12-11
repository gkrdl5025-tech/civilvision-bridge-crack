r"""
구글 드라이브에서 받은 압축 조각을 폴더별로 합쳐 풀고, 빠진 사진이 없는지 비행 기록으로 확인

  python import_drive.py <zip 이 있는 폴더> [--to <데이터 폴더>] [--dry]
  -> <데이터 폴더>\<드라이브 폴더 이름>\ (기본 데이터 폴더 = 교량균열_자동분석\데이터, 2026-11-17 전에는 공모전\데이터 - paths.py),
     결과는 가져오기_기록.txt 에도 남김

- 드라이브는 큰 폴더를 2 GB 조각(<폴더>-<시각>Z-1-001.zip, -002 ...)으로 나눠 준다. 조각마다 사진이 섞여 있어서
  하나만 받으면 사진이 빠진다 (11/4 확인: P2 하행 N,E,W 는 비행 005 기록 535장 중 248장만 받았음).
- 폴더 이름은 zip 파일 이름이 아니라 zip 안의 첫 폴더 이름을 쓴다 (프로그램이 이 이름으로 부재 코드를 만든다).
- 이미 있는 같은 크기 파일은 건너뛰고, 크기가 다르면 덮어쓰지 않고 알려 준다. 원본 zip 은 건드리지 않는다.
- 빠진 사진 확인: 비행마다 DJI_<시작>_<번호>_Timestamp.MRK 에 찍은 사진이 한 줄씩 있다 -> 기록 수와 받은 사진 번호를
  비교. 기록이 없는 비행은 사진 번호가 1부터 이어지는지만 본다.
"""
import argparse
import re
import shutil
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
PHOTO = re.compile(r"^DJI_(\d{14})_(\d{4})", re.I)
MRK = re.compile(r"^DJI_(\d{12})_(\d{3})_Timestamp\.MRK$", re.I)
DRIVE = re.compile(r"(-\d{8}T\d{6}Z-\d+-\d+|^drive-download-.*)\.zip$", re.I)  # 드라이브가 붙이는 조각 이름


def ranges(nums):
    """[1,2,3,7,8] -> '1-3, 7-8'"""
    out, start, prev = [], None, None
    for n in sorted(nums):
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(f"{start}-{prev}" if prev > start else f"{start}")
            start = prev = n
    if start is not None:
        out.append(f"{start}-{prev}" if prev > start else f"{start}")
    return ", ".join(out)


def unpack(zips, dest, dry, only=None):
    """only = 풀 드라이브 폴더 이름 집합 (없으면 전부). 한 번에 여러 폴더를 받은 drive-download 조각에서 필요한 것만 풀 때."""
    st = defaultdict(lambda: {"new": 0, "same": 0, "diff": [], "zips": set()})
    for z in zips:
        with zipfile.ZipFile(z) as zf:
            for info in zf.infolist():
                parts = Path(info.filename).parts
                if info.is_dir() or not parts:
                    continue
                folder = parts[0] if len(parts) > 1 else re.sub(r"-\d{8}T\d{6}Z-\d+-\d+$", "", z.stem)
                if only and folder not in only:
                    continue
                rel = Path(*parts[1:]) if len(parts) > 1 else Path(parts[0])
                s = st[folder]
                s["zips"].add(z.name)
                f = dest / folder / rel
                if f.exists():
                    if f.stat().st_size == info.file_size:
                        s["same"] += 1
                    else:
                        s["diff"].append(str(rel))
                    continue
                s["new"] += 1
                if not dry:
                    f.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info) as a, open(f, "wb") as b:
                        shutil.copyfileobj(a, b, 1 << 20)
    return st


def check(folder, extra=None):
    """비행 기록(MRK)과 받은 사진 번호 비교. extra = 아직 안 푼 zip 안 파일 {이름: MRK 내용 또는 None} (--dry 용)."""
    files = {p.name: None for p in folder.iterdir()} if folder.exists() else {}
    files.update(extra or {})
    flights = {}
    for n, text in files.items():
        m = MRK.match(n)
        if m:
            if text is None and (folder / n).exists():
                text = (folder / n).read_text(encoding="utf-8", errors="replace")
            rec = {int(x.split("\t")[0]) for x in text.splitlines() if x.split("\t")[0].isdigit()} if text is not None else None
            flights[(m.group(1), m.group(2))] = {"rec": rec, "have": set()}  # 같은 분에 시작한 비행도 있어 번호까지 키로
    photos = sorted((m.group(1), int(m.group(2))) for n in files if (m := PHOTO.match(n)) and n.lower().endswith(".jpg"))
    starts = sorted(flights)
    loose = set()
    for t, k in photos:
        # 사진 시각 이전에 시작한 마지막 비행 (같은 번호가 이미 있으면 기록이 없는 다른 비행 사진)
        f = next((s for s in reversed(starts) if s[0] <= t[:12] and k not in flights[s]["have"]
                  and (flights[s]["rec"] is None or k in flights[s]["rec"])), None)
        if f is not None:
            flights[f]["have"].add(k)
        else:
            loose.add((t, k))
    lines = []
    for s in starts:
        f = flights[s]
        when = f"{s[0][4:6]}-{s[0][6:8]} {s[0][8:10]}:{s[0][10:12]}"
        if f["rec"] is None:
            lines.append(f"  비행 {s[1]} ({when}): 기록 파일을 못 읽음, 사진 {len(f['have'])}장")
            continue
        miss = f["rec"] - f["have"]
        lines.append(f"  비행 {s[1]} ({when}): 기록 {len(f['rec'])}장 중 {len(f['rec'] & f['have'])}장 있음"
                     + (f" -> {len(miss)}장 없음 (번호 {ranges(miss)[:80]})" if miss else " (빠진 사진 없음)"))
    if loose:
        ks = {k for _, k in loose}
        gaps = set(range(1, max(ks) + 1)) - ks
        lines.append(f"  비행 기록이 없는 사진 {len(loose)}장 (번호 {min(ks)}~{max(ks)})"
                     + (f", 1~{max(ks)} 중 빈 번호 {len(gaps)}개 -> 다른 조각에 있을 수 있음" if gaps else ""))
    return len(photos), lines


def main():
    ap = argparse.ArgumentParser(description="구글 드라이브 압축 조각 합쳐 풀기 + 빠진 사진 확인")
    ap.add_argument("src", help="zip 조각이 있는 폴더 (또는 zip 파일 하나)")
    import paths  # 데이터 폴더: 2026-11-17 부터 프로그램 폴더 안 (그 전 위치에 있으면 그쪽)
    ap.add_argument("--to", default=str(paths.data_dir()), help="풀 곳 (기본: 교량균열_자동분석\\데이터)")
    ap.add_argument("--dry", action="store_true", help="풀지 않고 무엇이 들어 있는지만 확인")
    ap.add_argument("--only", action="append", default=None,
                    help="이 드라이브 폴더만 풂 (여러 번 줄 수 있음, 이름에 쉼표가 있어도 됨). 겹치는 폴더를 두 번 풀지 않을 때")
    a = ap.parse_args()
    src, dest = Path(a.src), Path(a.to)
    zips = [src] if src.is_file() else sorted(src.glob("*.zip"))
    other = [z for z in zips if not DRIVE.search(z.name)]
    zips = [z for z in zips if DRIVE.search(z.name)]
    if not zips:
        raise SystemExit(f"구글 드라이브 압축 조각(<폴더>-<시각>Z-1-001.zip 등)이 없습니다: {src}")
    st = unpack(zips, dest, a.dry, set(a.only) if a.only else None)
    out = [f"== {datetime.now():%Y-%m-%d %H:%M} {'확인만' if a.dry else '풀기'}: {src} (zip {len(zips)}개) -> {dest}"]
    if other:
        out.append(f"드라이브 조각이 아니라 건너뜀: {', '.join(z.name for z in other)}")
    for folder, s in sorted(st.items()):
        extra = {}
        if a.dry:
            for z in zips:
                with zipfile.ZipFile(z) as zf:
                    for n in zf.namelist():
                        if Path(n).parts[:1] == (folder,):
                            extra[Path(n).name] = zf.read(n).decode("utf-8", "replace") if MRK.match(Path(n).name) else None
        n, lines = check(dest / folder, extra)
        out.append(f"{folder}: 사진 {n}장 (새로 {s['new']}개 파일, 이미 있음 {s['same']}개, 조각 {len(s['zips'])}개)")
        out += lines
        if s["diff"]:
            out.append(f"  크기가 다른 같은 이름 파일 {len(s['diff'])}개 - 덮어쓰지 않음: {', '.join(s['diff'][:5])}")
    text = "\n".join(out)
    print(text)
    if not a.dry:
        dest.mkdir(parents=True, exist_ok=True)
        with open(dest / "가져오기_기록.txt", "a", encoding="utf-8") as f:
            f.write(text + "\n\n")
    print("\n다음: 사진 폴더를 균열분석_실행.bat 에 끌어다 놓기 (또는 관리 화면에서 분석)")


if __name__ == "__main__":
    main()
