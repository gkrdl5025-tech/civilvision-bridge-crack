r"""
사진 폴더 -> SfM 만 (고밀도 점군·메쉬 없이) -> 덩어리별로 세운 3D 모델 (2026-11-17)

  python sfm_only.py <사진 폴더> <만들 폴더> [--model <세운 모델 폴더>] [--qr <QR검출.csv>] [--geo <geo.txt>] [--limit N]
  예: python sfm_only.py "데이터\hucheon s1 southbound lane half" C:\odm_projects\sfm\hc_s1_sb --model C:\odm_projects\pieces\hc_s1_sb

왜: ODM 전체(고밀도 점군·메쉬·텍스처)는 사진 1,500장에 4~12시간이고 그래픽카드를 써서 탐지와 같이 못 돌린다. 게다가 다리 밑 사진은
  덩어리가 갈리고 ODM 이 그것을 GPS 로만 합쳐 휜 모델이 된다 (odm_check.py). 3D 단계가 실제로 쓰는 것은 카메라 자세와 면까지 거리뿐이라
  OpenSfM 의 다섯 단계만 직접 돌리고(CPU 만), 덩어리마다 세워서(piece_align.py) SfM 점으로 메쉬를 만든다.
    extract_metadata -> detect_features -> match_features -> create_tracks -> reconstruct -> piece_align
  끝난 단계는 건너뛴다 (같은 명령을 다시 실행하면 이어서 함).

ODM 이 쓰던 설정과 다른 점 (실험 e1·e2, README '덩어리별로 세우기')
  - 매칭 이웃: GPS 이웃 40장 + 촬영 순서 이웃 20장 (ODM 기본은 GPS 삼각망만 -> P2 하행이 8덩어리로 갈렸음, 이 설정으로 2덩어리)
  - 번들 조정에 사진 GPS 를 쓰지 않음 (--gps-bundle 을 주면 씀): 다리 밑 GPS 는 수십 m 까지 틀려 약하게 이어진 사진 묶음의 축척을 끌고 간다
  - 카메라 내부값: 센서 크기를 아는 카메라(sensors)는 공칭값 고정. --optimize-cameras 를 주면 사진으로 보정
  - 합치지 않은 reconstruction.json (덩어리별 목록) 을 그대로 둔다 - ODM 은 덩어리를 GPS 로 합친 것으로 덮어씀

만드는 것: <만들 폴더>\images (사진 하드링크 - 한글 경로를 피함), opensfm\ (OpenSfM 자료), photos.json · geo.txt (bridgecrack 과 같은 GPS 보간),
  sfm.log, run_sfm.bat. --model 을 주면 piece_align.py 까지 돌려 세운 모델을 만든다.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
STEPS =["extract_metadata", "detect_features", "match_features", "create_tracks", "reconstruct"]
CONFIG = {
    "align_method": "auto", "align_orientation_prior": "vertical", "bundle_outlier_filtering_type": "AUTO",
    "feature_min_frames": 10000, "feature_process_size": 1024, "feature_type": "DSPSIFT", "flann_algorithm": "KDTREE",
    "local_bundle_radius": 0, "matcher_type": "FLANN", "matching_gps_distance": 0, "matching_gps_neighbors": 40,
    "matching_graph_rounds": 0, "matching_order_neighbors": 20, "optimize_camera_parameters": "false", "processes": 8,
    "reconstruction_algorithm": "incremental", "retriangulation_ratio": 2, "sift_peak_threshold": 0.066, "triangulation_type": "ROBUST",
    "undistorted_image_format": "tif", "undistorted_image_max_size": 512, "use_altitude_tag": "true", "use_exif_size": "false",
    "bundle_use_gps": "false",
}


def log(msg):
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


def needs_join(sizes, n_photos=None):
    """덩어리별 사진 수(sizes)를 보고 '잇기'가 필요한지: 가장 큰 덩어리 밖에 있는 사진이 30장 이상이고 전체의 5 % 이상이면 필요.
    (사진 몇 장짜리 부스러기 덩어리 때문에 두세 시간짜리 잇기를 돌리지 않게)"""
    sizes = sorted((int(s) for s in sizes), reverse=True)
    if len(sizes) < 2:
        return False
    rest = sum(sizes[1:])
    return rest >= 30 and rest >= 0.05 * (n_photos or sum(sizes))


def done(osfm, step, n):
    if step == "create_tracks":
        return (osfm / "tracks.csv").exists()
    if step == "reconstruct":
        return (osfm / "reconstruction.json").exists()
    d = osfm / {"extract_metadata": "exif", "detect_features": "features", "match_features": "matches"}[step]
    return d.is_dir() and sum(1 for _ in d.iterdir()) >= n


def run_steps(odm, out, osfm, steps, n):
    """OpenSfM 단계를 ODM 환경에서 차례로 실행 (로그는 <만들 폴더>\\sfm.log 에 이어 붙임). 실패하면 멈춤."""
    bat = out / f"run_{osfm.name}.bat"
    lines = ["@echo off", "set ODM_NONINTERACTIVE=1", f"cd /d {odm}", f"call {odm}\\win32env.bat",
             f"set PATH=%PATH%;{odm}\\SuperBuild\\install\\bin",
             f"set PYTHONPATH=%PYTHONPATH%;{odm}\\SuperBuild\\install\\lib\\python3.12\\dist-packages;"
             f"{odm}\\SuperBuild\\install\\lib\\python3\\dist-packages;{odm}\\SuperBuild\\install\\bin\\opensfm",
             f"set DS={osfm}"]
    for s in steps:
        lines += [f"echo === %date% %time% {osfm.name} {s}", f"call {odm}\\SuperBuild\\install\\bin\\opensfm\\bin\\opensfm.bat {s} %DS%",
                  "if errorlevel 1 exit /b 1"]
    lines += ["echo === %date% %time% done", "exit /b 0", ""]
    bat.write_text("\r\n".join(lines), encoding="ascii")
    with open(out / "sfm.log", "a", encoding="utf-8", errors="replace") as lf:
        r = subprocess.run(["cmd", "/c", str(bat)], stdout=lf, stderr=subprocess.STDOUT)
    left = [s for s in steps if not done(osfm, s, n)]
    if r.returncode != 0 or left:
        raise SystemExit(f"OpenSfM 실패 (종료 코드 {r.returncode}, 안 끝난 단계: {', '.join(left)}) - 로그: {out / 'sfm.log'}")


def run_odm_py(odm, out, script, args, tag):
    """우리 스크립트를 ODM 의 파이썬(opensfm 모듈이 있는 환경)으로 실행. 한글 경로를 피하려고 <만들 폴더>에 복사해서 부른다.
    출력은 <만들 폴더>\\sfm.log 에 이어 붙임. 종료 코드를 돌려준다 (실패해도 멈추지 않음 - 부르는 쪽이 판단)."""
    local = out / f"_{Path(script).name}"
    local.write_text(Path(script).read_text(encoding="utf-8"), encoding="utf-8")
    bat = out / f"run_{tag}.bat"
    lines = ["@echo off", "set ODM_NONINTERACTIVE=1", f"cd /d {odm}", f"call {odm}\\win32env.bat",
             f"set PATH=%PATH%;{odm}\\SuperBuild\\install\\bin",
             f"set PYTHONPATH=%PYTHONPATH%;{odm}\\SuperBuild\\install\\lib\\python3.12\\dist-packages;"
             f"{odm}\\SuperBuild\\install\\lib\\python3\\dist-packages;{odm}\\SuperBuild\\install\\bin\\opensfm",
             f"echo === %date% %time% {tag}",
             f'python "{local}" ' + " ".join(f'"{x}"' if " " in str(x) else str(x) for x in args),
             "exit /b %errorlevel%", ""]
    bat.write_text("\r\n".join(lines), encoding="ascii")
    with open(out / "sfm.log", "a", encoding="utf-8", errors="replace") as lf:
        return subprocess.run(["cmd", "/c", str(bat)], stdout=lf, stderr=subprocess.STDOUT).returncode


def strip_opk(osfm):
    """exif 의 방위각(opk)을 지운다. 있으면 OpenSfM 이 이웃을 고를 때 '광축이 땅에 닿는 점'을 쓰는데 (pairs_selection.get_gps_opk_point),
    옆을 보는 사진(짐벌 기록이 수평)에서는 그 점이 사실상 무한히 먼 곳이 되어 '같은 방향을 보는 사진'끼리만 짝이 된다 (후천교 e1·e2 가 그랬음)."""
    n = 0
    for f in (osfm / "exif").glob("*.exif"):
        d = json.load(open(f, encoding="utf-8"))
        if d.pop("opk", None) is not None:
            json.dump(d, open(f, "w", encoding="utf-8"), indent=4)
            n += 1
    if n:
        log(f"exif 의 방위각(opk)을 지움: {n}장 (이웃 고르기가 카메라 위치로 되게)")


def main():
    ap = argparse.ArgumentParser(description="사진 폴더 -> OpenSfM 만 -> (덩어리별로 세운 모델)")
    ap.add_argument("photos", type=Path, help="사진 폴더")
    ap.add_argument("out", type=Path, help="만들 폴더 (한글·공백 없는 경로, 예: C:\\odm_projects\\sfm\\hc_s1_sb)")
    ap.add_argument("--geo", type=Path, default=None, help="bridgecrack 의 geo.txt (없으면 여기서 같은 방법으로 만듦)")
    ap.add_argument("--model", type=Path, default=None, help="세운 모델을 만들 폴더 (주면 piece_align.py 까지)")
    ap.add_argument("--qr", type=Path, default=None, help="QR 검출 CSV - piece_align 에 넘김 (측량 태그로 위치·축척)")
    ap.add_argument("--odm", default=r"C:\ODM", help="OpenDroneMap 설치 폴더 (OpenSfM 이 들어 있음)")
    ap.add_argument("--neighbors", type=int, default=40, help="매칭: GPS 이웃 수")
    ap.add_argument("--order", type=int, default=20, help="매칭: 촬영 순서 이웃 수")
    ap.add_argument("--processes", type=int, default=8)
    ap.add_argument("--gps-bundle", action="store_true", help="번들 조정에 사진 GPS 를 씀 (ODM 방식 - 다리 밑에서는 권하지 않음)")
    ap.add_argument("--optimize-cameras", action="store_true", help="카메라 내부값(초점거리·주점·왜곡)을 사진으로 보정")
    ap.add_argument("--tag-size-mm", default="", help='QR 무늬 한 변 길이 - piece_align 에 넘김 (예: "Br-8=68.5,Br-10=68.5")')
    ap.add_argument("--second-pass", action="store_true",
                    help="첫 SfM 뒤에 '바라본 지점'이 가까운 사진끼리 다시 매칭해 한 번 더 재구성 (시간 약 2배, GPS 가 나쁘거나 없는 사진에 권함)")
    ap.add_argument("--join-pass", action="store_true",
                    help="세운 모델이 여러 덩어리면, 세운 모델(모든 덩어리가 한 좌표계)에서 사진마다 '바라본 지점'을 구해 다시 매칭·재구성해 "
                         "<세운 모델>_j 를 만든다 (--model 필요). 끝나면 <만들 폴더>\\join_done.txt 를 남김 (필요 없어서 안 한 경우에도)")
    ap.add_argument("--join-neighbors", type=int, default=80, help="잇기: 바라본 지점이 가까운 이웃 수 (덩어리가 몇 m 어긋나 놓여 있어도 짝이 되게 넉넉히)")
    ap.add_argument("--join-force", action="store_true", help="덩어리가 하나여도 잇기를 돌림 (시험용)")
    ap.add_argument("--no-join-links", action="store_true",
                    help="잇기에서 '덩어리끼리 직접 매칭해 이을 짝 찾기'(tools\\sfm_link_pieces.py)를 하지 않음 (바라본 지점 이웃만)")
    ap.add_argument("--limit", type=int, default=0, help="앞에서 N장만 (시험용)")
    ap.add_argument("--until", choices=STEPS, default="reconstruct", help="이 단계까지만")
    a = ap.parse_args()

    sys.path.insert(0, str(HERE))
    import bridgecrack as B
    out, osfm, img = a.out, a.out / "opensfm", a.out / "images"
    osfm.mkdir(parents=True, exist_ok=True)
    img.mkdir(exist_ok=True)
    # 1) 사진 정보·GPS 보간 (bridgecrack 의 scan / gps 단계와 같음)
    if (out / "photos.json").exists():
        photos = json.load(open(out / "photos.json", encoding="utf-8"))
    else:
        photos = B.scan(a.photos, out)
    if a.limit:
        photos = photos[:a.limit]
    names = [p["name"] for p in photos]
    # GPS: 다리 밑에서는 GPS 가 아예 안 잡힌 사진이 많다 (후천교 S1 은 1,261장 중 앞 558장, P2 교량은 611장 중 608장이 위도·경도 0).
    #  - 앞뒤 2분 안에 정상 GPS 가 있는 짧은 빈칸은 시각으로 보간한 값을 쓴다 (bridgecrack 의 gps 단계와 같은 geo.txt)
    #  - 긴 빈칸은 GPS 없음으로 넘긴다 (모두 같은 자리로 보간하면 GPS 이웃 매칭이 엉뚱한 짝을 고름) -> 그 사진들은 촬영 순서 이웃으로만 이어짐
    def has(p):
        return p["lat"] is not None and p["lon"] is not None and abs(p["lat"]) > 1 and abs(p["lon"]) > 1
    lat0 = float(np.median([p["lat"] for p in photos if has(p)])) if any(has(p) for p in photos) else None
    good = [has(p) and abs(p["lat"] - lat0) < 0.01 for p in photos] if lat0 is not None else [False] * len(photos)
    t = np.array([p["time"] if p["time"] is not None else i for i, p in enumerate(photos)], float)
    tg = np.sort(t[np.array(good)]) if any(good) else np.zeros(0)
    near = []
    for i, g in enumerate(good):
        if g or not len(tg):
            near.append(g)
            continue
        k = np.searchsorted(tg, t[i])
        near.append(0 < k < len(tg) and tg[k] - tg[k - 1] <= 120.0)
    gps = {}
    if any(good):
        geo = out / "geo.txt"
        if a.geo and a.geo.exists() and not geo.exists():
            shutil.copy(a.geo, geo)
        if not geo.exists():
            B.fix_gps(photos, out)
        for line in geo.read_text(encoding="utf-8").splitlines()[1:]:
            v = line.split()
            if len(v) >= 4:
                gps[v[0]] = [float(v[1]), float(v[2]), float(v[3])]
    use = {n for n, ok in zip(names, near) if ok and n in gps}
    # OpenSfM 의 'GPS 이웃' 고르기는 사진이 하나라도 GPS 가 없으면 짝을 하나도 내지 않는다 (pairs_selection.match_candidates_by_distance:
    # "either ALL of them or NONE"). 그래서 모든 사진에 위치가 있을 때만 GPS 이웃을 쓰고, 아니면 촬영 순서 이웃만으로 첫 SfM 을 한다
    # (공간 이웃은 2차 매칭 tools\sfm_second_pass.py 가 첫 SfM 의 '바라본 지점'으로 채움).
    gps_pairs = len(use) == len(names)
    neighbors, order = (a.neighbors, a.order) if gps_pairs else (0, max(a.order, 60))
    log(f"GPS: 정상 {sum(good)}장, 짧은 빈칸 보간 {len(use) - sum(good)}장, GPS 없는 사진 {len(names) - len(use)}장 -> "
        + (f"GPS 이웃 {neighbors}장 + 촬영 순서 이웃 {order}장" if gps_pairs else f"GPS 이웃은 쓰지 않고 촬영 순서 이웃 {order}장만 (GPS 없는 사진이 있음)"))
    for n in names:  # 원본은 건드리지 않음: 같은 드라이브면 하드링크, 아니면 복사 (OpenSfM 이 한글 경로에서 문제를 일으키지 않게)
        dst = img / n
        if not dst.exists():
            try:
                os.link(a.photos / n, dst)
            except OSError:
                shutil.copy2(a.photos / n, dst)
    (osfm / "image_list.txt").write_text("\n".join(str(img / n) for n in names) + "\n", encoding="ascii")
    cfg = dict(CONFIG, matching_gps_neighbors=neighbors, matching_order_neighbors=order, processes=a.processes,
               bundle_use_gps="true" if a.gps_bundle else "false", optimize_camera_parameters="true" if a.optimize_cameras else "false")
    fixed = out / "fixed_cameras.json"
    if B.camera_json(photos, fixed):  # 센서 크기를 아는 카메라: 공칭 초점거리·무왜곡 (보정을 켜면 이것이 출발값)
        cam = next(iter(json.load(open(fixed)).values()))
        cam.update({k + "_prior": cam[k] for k in ("focal_x", "focal_y", "c_x", "c_y", "k1", "k2", "p1", "p2", "k3")})
        json.dump({"all": cam}, open(osfm / "camera_models_overrides.json", "w"))
    else:
        cfg["optimize_camera_parameters"] = "true"
        log("센서 크기를 모르는 카메라 - 카메라 내부값을 사진으로 보정합니다")
    (osfm / "config.yaml").write_text("".join(f"{k}: {v}\n" for k, v in cfg.items()), encoding="ascii")
    json.dump({n: {"gps": {"latitude": gps[n][1], "longitude": gps[n][0], "altitude": gps[n][2], "dop": 10.0} if n in use else {}} for n in names},
              open(osfm / "exif_overrides.json", "w"))
    # 2) OpenSfM 단계 (끝난 것은 건너뜀)
    todo = [s for s in STEPS[:STEPS.index(a.until) + 1] if not done(osfm, s, len(names))]
    log(f"사진 {len(names)}장 -> {out}  (할 단계: {', '.join(todo) or '없음 - 모두 끝남'})")
    t0 = time.time()
    if "extract_metadata" in todo:
        run_steps(a.odm, out, osfm, ["extract_metadata"], len(names))
        todo = todo[1:]
    strip_opk(osfm)
    if todo:
        run_steps(a.odm, out, osfm, todo, len(names))
        log(f"OpenSfM 끝 ({(time.time() - t0) / 60:.0f}분)")
    if a.until != "reconstruct":
        return

    def pieces(folder, label):
        recs = json.load(open(folder / "reconstruction.json", encoding="utf-8"))
        sizes = sorted((len(r["shots"]) for r in recs), reverse=True)
        log(f"{label}: 덩어리 {len(recs)}개, 사진 {sizes[:8]}장 (정합 {sum(sizes)}/{len(names)}장)")
        return sizes

    def align(folder, model):
        # 이미 이 재구성으로 세운 모델이 있으면 다시 만들지 않는다 (같은 명령을 --join-pass 만 더해 다시 실행하는 경우 - 15~20분 아낌)
        pa, rj = Path(model) / "piece_align.json", folder / "reconstruction.json"
        if pa.exists() and pa.stat().st_mtime >= rj.stat().st_mtime:
            log(f"세운 모델이 이미 있음 - 다시 만들지 않음 ({model})")
            return
        cmd = [sys.executable, "-X", "utf8", "-u", str(HERE / "piece_align.py"), str(folder), str(img), str(model)]
        if a.qr and a.qr.exists():
            cmd += ["--qr", str(a.qr)]
        if a.tag_size_mm:
            cmd += ["--tag-size-mm", a.tag_size_mm]
        if subprocess.run(cmd).returncode != 0:
            raise SystemExit(f"piece_align 실패 ({model})")

    pieces(osfm, "첫 SfM")
    final = osfm
    # 3) 2차 매칭 (--second-pass): 첫 SfM 으로 세운 모델에서 사진마다 '바라본 지점'을 구해 그 지점이 가까운 사진끼리 다시 매칭
    #    (tools\sfm_second_pass.py). GPS 가 틀리거나 없어서 서로 이어지지 못한 사진 묶음을 잇는다
    if a.second_pass:
        osfm2 = out / "opensfm2"
        if not (osfm2 / "reconstruction.json").exists():
            if not (osfm2 / "config.yaml").exists():
                r = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "tools" / "sfm_second_pass.py"), str(osfm), str(osfm2)])
                if r.returncode != 0:
                    raise SystemExit("2차 매칭 준비 실패 (tools\\sfm_second_pass.py)")
            t1 = time.time()
            run_steps(a.odm, out, osfm2, [s for s in ("match_features", "create_tracks", "reconstruct") if not done(osfm2, s, len(names))], len(names))
            log(f"2차 매칭·재구성 끝 ({(time.time() - t1) / 60:.0f}분)")
        pieces(osfm2, "2차 매칭 뒤")
        final = osfm2
    # 4) 덩어리별로 세운 모델
    if a.model:
        align(final, a.model)
    # 5) 잇기 (--join-pass, 2026-11-17): 2차 매칭은 덩어리마다 좌표계가 달라 '같은 덩어리 안'의 이웃만 채운다 (덩어리끼리는 5 km 떨어뜨려 둠).
    #    세운 모델은 모든 덩어리를 측량 태그·나침반·GPS 로 한 좌표계에 놓은 것이므로, 그 메쉬에서 사진마다 바라본 지점을 구하면 다른 덩어리의
    #    사진도 이웃이 된다 -> 다시 매칭·재구성 (P2 하행 e4·e5 가 이 방식으로 두 덩어리를 하나로 이음. P2 상행은 GPS 없는 사진 18장 때문에
    #    첫 SfM 이 촬영 순서 이웃만 써서 6덩어리로 갈렸고 2차 매칭으로는 그대로였음). 세운 모델은 <모델>_j 로 따로 만든다 (원래 것은 그대로).
    if a.join_pass and a.model:
        sizes = pieces(final, "잇기 전")
        note = "덩어리가 하나(또는 부스러기뿐)라 잇기를 하지 않음"
        if a.join_force or needs_join(sizes, len(names)):
            osfm3 = out / "opensfm3"
            if not (osfm3 / "reconstruction.json").exists():
                if not (osfm3 / "config.yaml").exists():
                    r = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "tools" / "sfm_second_pass.py"), str(final), str(osfm3),
                                        "--model", str(a.model), "--neighbors", str(a.join_neighbors)])
                    if r.returncode != 0:
                        raise SystemExit("잇기 준비 실패 (tools\\sfm_second_pass.py --model)")
                t1 = time.time()
                steps3 = [s for s in ("match_features", "create_tracks", "reconstruct") if not done(osfm3, s, len(names))]
                if "match_features" in steps3:
                    run_steps(a.odm, out, osfm3, ["match_features"], len(names))
                    steps3.remove("match_features")
                # 덩어리끼리 직접 매칭해 이을 짝 찾기 (위치 정보를 쓰지 않음): GPS 도 태그도 없어 제자리에 놓이지 못한 덩어리는 '바라본 지점'
                # 이웃으로는 다른 덩어리를 못 찾는다 (S1 앞 558장, P2 교량). 실패해도 잇기는 바라본 지점 이웃만으로 계속한다
                if not a.no_join_links and "create_tracks" in steps3 and not (osfm3 / "link_report.json").exists():
                    rc = run_odm_py(a.odm, out, HERE / "tools" / "sfm_link_pieces.py", [final, osfm3], "link_pieces")
                    rep = osfm3 / "link_report.json"
                    if rc == 0 and rep.exists():
                        lr = json.load(open(rep, encoding="utf-8"))
                        log(f"잇기: 덩어리끼리 직접 매칭 - 시도 {lr.get('discover_pairs', 0):,}쌍 중 이어진 짝 {lr.get('links', 0):,}쌍 "
                            f"(덩어리 쌍 {len(lr.get('linked_piece_pairs', {}))}개), 넓혀서 더한 매칭 {lr.get('added_pairs', 0):,}쌍, {lr.get('seconds', 0) / 60:.0f}분")
                    else:
                        log(f"잇기: 덩어리끼리 직접 매칭은 실패 (종료 코드 {rc}) - 바라본 지점 이웃만으로 계속 (로그: {out / 'sfm.log'})")
                if steps3:
                    run_steps(a.odm, out, osfm3, steps3, len(names))
                log(f"잇기: 매칭·재구성 끝 ({(time.time() - t1) / 60:.0f}분)")
            after = pieces(osfm3, "잇기 뒤")
            model_j = a.model.with_name(a.model.name + "_j")
            align(osfm3, model_j)
            note = f"잇기 함: 덩어리 {sizes[:8]} -> {after[:8]}, 세운 모델 {model_j}"
        (out / "join_done.txt").write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {note}\n", encoding="utf-8")
        log(note)


if __name__ == "__main__":
    main()
