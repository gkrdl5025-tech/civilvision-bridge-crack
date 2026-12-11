r"""
핵심 기능 자동 시험 (pytest 없이):  python tests\test_core.py [--slow]
고친 뒤 이것이 모두 '통과'면 결과가 예전과 같은 방식으로 나온다는 뜻. --slow 는 탐지 모델(CPU)까지 돌림 (1분 안팎).

1 밝기 기반 폭: 폭을 아는 합성 균열(1/8 px 정밀)을 P2(0.51 mm/px)·S1(1.07 mm/px) 해상도로 재서 ±0.06 mm 안
2 최대폭 잡음 보정: 폭이 일정한 균열의 최대폭이 폭보다 0.08 mm 넘게 크지 않음
3 창 크기·폭 구간·값 없음 처리
4 주요 균열 기준: 추정 최대폭이 있으면 그것으로, 없으면 픽셀 폭으로 0.3 mm 판정, 확인 후보도 같은 폭 기준
5 같은 부재 코드 폴더 묶기: 사진은 하드링크, 원본은 그대로, 두 번 해도 같음
6 사람 판정 이어받기 (재분석 뒤 같은 균열을 찾아 판정을 옮김), 묶음끼리는 번호 순으로 나중 묶음이 덮음 (파일 수정 시각과 무관)
7 모델 교체 규칙의 '우연인지 검사' (짝지은 복원추출): 우연일 수 있는 작은 차이로는 바꾸지 않음
8 합성 균열 넓이: 어느 방향이든 그려진 폭 = 정한 폭 (폭 검증 tests\width_validation.py 의 정답)
9 3D 통합: 이음선에 닿은 짧은 균열들이 이음선을 통해 하나로 이어지지 않음
10 검수 묶음: 그 균열 자신의 픽셀만 테두리, 타일 가운데는 균열 위, 긴 균열 전체 보기, 판정 기다리는 균열은 다시 안 물음
11 2D 그물 나누기: 갈림점에서 곧은 선끼리 한 조각, 꺾임·잔가지는 그대로, 길이 합 보존, 나눈 조각은 본 것만 판정 이어받음,
   사람 확인 자리 살리기도 이어받기와 같은 규칙 (타일 밖으로 이어진 보였던 조각은 살리고 타일 밖 조각은 안 살림)
13 측량 태그 보정: 알고 있는 축척·방위·이동을 되찾음, 태그 2개면 방위 고정, 1개면 이동만, TM <-> UTM 변환
14 탐지 결과 한 장씩 읽기 (cracks_io): 통째로 읽은 것과 같은 내용, 끊어 읽어도 같음
15 탐지 중간 저장·이어서 하기: 끝난 사진만 이어받음, 설정·사진 차례가 다르면 처음부터, 이어 붙인 결과가 통째로 쓴 것과 글자까지 같음
16 덩어리별로 세우기 (piece_align): 비행 나누기, 광선 삼각측량, 태그로 축척·방위, 세운 모델은 ODM 점검에서 나쁨이 아님
17 3D 투영의 메쉬 구멍 확인 (check_with_obs): 구멍으로 빠진 검출만 사진이 본 점들의 평면에 다시 놓고, 비스듬한 면·면 끝 너머·배경은 그대로
18 검수 묶음의 학습·시험 나누기 (same_crack, 11/19): 같은 균열 무리 단위, 이미 있는 같은 균열의 split 을 따르고 섞인 무리는 학습
19 묶음 만들기 도구의 탐지 결과 한 장씩 읽기 (11/19): draw_set 은 통째로 읽던 예전과 같은 타일·난수 차례 (중심선을 나눠 읽어도),
   loop.py prepare 는 후보 값을 줄여 담아도 다 담은 것과 같은 묶음
20 누수 뺀 시험 (leak_free, 11/19): 같은 균열이 학습에도 있는 시험 타일만 빼고 hits 로 다시 센 숫자, 정확도 기록의 '누수 뺀 점수' 칸
21 펜 (agent_pen, 11/19): 기준표 대조·상태·부재 등급, 규칙 검사(B-1~B-6·숫자·번호)가 어긴 기록·서술 거부, 가짜 Claude 가 고치는 흐름,
   문장틀도 같은 검사 통과, 현장 폭 양식(CP949). API 경로는 이 PC 안의 가짜 Messages API 서버로 (anthropic 없으면 건너뜀)
23 곧은 이음선 (joint_lines.py, 11/26 교수님 피드백): 같은 높이의 가로선(모서리를 돌아가도)·연직 세로선·아랫면 축 방향 곧은 선은 이음선,
   구불거리는 세로 균열·짧은 선·비스듬한 선은 아님, 주요 균열에서 빠지되 사람이 '균열'로 판정한 것은 남음
22 .3sm -> OBJ (tools/sm_to_obj.py, 11/24): 작은 가짜 .3sm 으로 - 잎 노드만(빈 잎 건너뜀), 원점 빼기, 노드마다 점 번호 이어 붙이기,
   텍스처는 TexID 번호로 (노드 번호와 같은 미끼가 아님), v 는 뒤집지 않음, 면 상한이면 거친 단계, 텍스처 줄이기, check_obj 로 다시 읽어 원본과 같음
24 관리 화면 새 디자인 (app/server.py, 11/27): 펼친 면 선 점 줄이기(곧은 선은 두 점, 꺾인 곳은 남김)·면 좌표·짧은 선 빼기·캐시,
   사진 썸네일은 정사각형에 위 검은 글자 띠를 뺌, 3D 파일 요약은 파일이 바뀔 때만 다시 읽음
25 화면 판 (11/27 사용자 요청): 기본 / 는 index.html = 예전 화면 ('사람' 문구 없음. 합친 디자인 '전부 이상', 시안 2 '종이 문서 같은 틀이 이상'으로 두 번 되돌림),
   /old = 디자인 합치기 전, /new = 합친 디자인, /v2 = 시안 2 점검 보고서(종이판), /v3 = 애플형(써 보고 고르기 전). 검수 화면도 /label.html (기본)·/label_old.html·/label_new.html
   (다른 묶음은 /s/<묶음>/...), 다음 묶음 단추는 자기 판에 머묾. 관리 서버 연결 대기열 128 (사진 여러 장을 한꺼번에)
26 표면 거름 --surface-review (11/27 실험 뒤 사용자 결정으로 기본 켬): 표면 필터에 걸린 후보도 검증기 확률 t_lo 이상이면 '검토필요'로 남김,
   --no-surface-review 로 끄면 예전처럼 확정 기준 t_hi 이상만 살림, 표면 필터에 안 걸린 후보는 상관없음, 끄면 탐지 중간 저장 설정 열쇠가 예전 그대로
27 지금 기본이 고른 자리 나눠 보기 (picked_split, 11/28): 지금 기본의 분석 결과에서 뽑은 묶음의 시험 타일(다시 보기는 예전 묶음을 따름)과
   그 밖을 나눠 hits 로 다시 센 숫자·쪽마다 기본 대비, 기본이 되기 전·다른 모델·못 찾는 결과는 그 밖, 정확도 기록의 표
28 3D 와 탐지의 순서 --order (bridgecrack, 11/28): 3d-first(기본) = 예전 차례, detect-first = 탐지 먼저, overlap = 3D 의 CPU 단계(ODM --end-with
   opensfm, 또는 sfm_only 전체)를 낮은 우선순위로 뒤에서 돌리며 탐지, 그 뒤 그래픽카드 단계. 끝난 단계 건너뛰기·'3D_나중에'·--redo, 탐지 실패 때 뒤 작업
   기다리기, 기본 ODM bat 은 예전과 같은 글, 관리 화면이 로그를 읽는 법, 뒤 작업의 우선순위를 자식도 물려받음
29 보고서의 분석 모델 (bridgecrack.detect_model_used, 11/28): 보고서 단계만 다시 돌려도 요약·report.json·보고서의 '모델'은 탐지 결과 파일
   summary 의 모델·검증기 (지금 기본 current.json 이 아님), summary·파일이 없으면 이번 실행 설정
30 --order overlap-all (bridgecrack, 11/28 밤): 이 PC 의 ODM 은 고밀도 점군도 그래픽카드를 쓰지 않아(ODM 폴더의 CUDA 대역 nvcuda.dll)
   ODM 전체를 탐지와 같이 뒤에서. 대역이 없는 설치면 overlap 처럼 CPU 단계만, 메모리가 모자라면 탐지 뒤에 ODM 전체
31 다시 탐지 때 살리는 전문가 '균열' 자리 (crack_pipeline.load_confirmed, 11/28): 다시 보기(replaces)가 균열/아님으로 판정한 예전 타일은 빼고
   (모르겠음이면 예전 판정 그대로), 다시 보기 '균열' 타일은 선 전체 (보였던 부분을 따지지 않음)
32 ODM 을 같은 프로젝트로 다시 불러도 처음부터 하지 않게 (bridgecrack.camera_json, 11/28 밤): fixed_cameras.json 에 *_prior 짝을 미리 넣어
   ODM 이 cameras 를 고쳐 options.json 에 남기지 않음 (overlap 의 그래픽카드 단계가 CPU 단계를 다시 하던 것). 뒤 작업 시간은 끝난 때까지
33 성과품 3D 꺼내기 (tools/ref3d_from_sm.py, 11/30): 균열 둘레에 걸치는 노드만 더 깊은 단계로 (면 수 상한 안에서), 텍스처의 빈 곳(검정)을
   둘레 색으로 메움 (쓰인 곳은 그대로 - 타일 경계의 어두운 줄을 없애려고)
34 탐지 조각 합치기가 마스크 0개짜리 결과에서 멈추지 않음 (crack_pipeline.tiled_mask, 12/1 S1 하행 910번째 사진)
12 (--slow) 타일 마스크 합치기(GPU/CPU 한꺼번에)가 조각별로 합치던 예전 방식과 똑같음,
   검증기 크롭은 혼자든 섞인 묶음이든 같은 임베딩
"""
import shutil
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import crack_width as cw  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(f"{'통과' if ok else '실패'}  {name}" + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILS.append(name)


def flat_bg(rng, n=200, level=140, noise=6.0):
    """콘크리트 비슷한 배경: 고른 밝기 + 결(흐린 잡음)."""
    g = np.full((n, n), level, np.float32) + cv2.GaussianBlur(rng.normal(0, noise, (n, n)).astype(np.float32), (0, 0), 1.0)
    return np.clip(g, 0, 255).astype(np.uint8)


def synth_line(bg8, w_px, rho=cw.RHO, sigma=0.7, ss=8, w_end=None):
    """bg8 위에 폭 w_px(끝에서 w_end 로 변함)의 기운 직선 균열 -> (회색 영상, 중심선 점들)."""
    n = bg8.shape[0]
    lin = cw.linear_gray(bg8)
    p0, p1 = np.array([20.0, 30.0]), np.array([n - 20.0, n - 45.0])
    k = 40
    pts = np.linspace(p0, p1, k)
    ws = np.linspace(w_px, w_end if w_end is not None else w_px, k - 1)
    sub = np.zeros((n * ss, n * ss), np.float32)
    for i in range(k - 1):
        line = np.full((n * ss, n * ss), 255, np.uint8)
        q = np.round((pts[i:i + 2] + 0.5) * ss - 0.5).astype(np.int32)
        cv2.line(line, tuple(q[0]), tuple(q[1]), 0, 1, cv2.LINE_8)
        dist = cv2.distanceTransform(line, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
        np.maximum(sub, (dist <= ws[i] * ss / 2).astype(np.float32), out=sub)
    cov = cv2.GaussianBlur(cv2.resize(sub, (n, n), interpolation=cv2.INTER_AREA), (0, 0), sigma)
    out = lin * (1 - (1 - rho) * cov)
    srgb = np.where(out <= 0.0031308, out * 12.92, 1.055 * np.power(np.clip(out, 0, 1), 1 / 2.4) - 0.055)
    g8 = (np.clip(srgb, 0, 1) * 255 + 0.5).astype(np.uint8)
    sk = np.vstack([np.linspace(pts[i], pts[i + 1], 8, endpoint=False) for i in range(k - 1)])
    return g8, sk


def test_width():
    rng = np.random.default_rng(0)
    for gsd in (0.511, 1.07):
        for w_mm in ((0.2, 0.3, 0.5, 1.0) if gsd < 1 else (0.3, 0.5, 1.0)):
            ests, maxs = [], []
            for _ in range(4):
                g8, sk = synth_line(flat_bg(rng), w_mm / gsd)
                e, x = cw.est_mm(cw.width_curve(cw.linear_gray(g8), sk), gsd, w_mm / gsd)
                ests.append(e)
                maxs.append(x)
            e, x = float(np.median(ests)), float(np.median(maxs))
            check(f"폭 {w_mm} mm @ {gsd} mm/px", abs(e - w_mm) <= 0.06, f"추정 {e:.3f} mm")
            check(f"최대폭 {w_mm} mm @ {gsd} mm/px", x - w_mm <= 0.08 and x >= e - 1e-9, f"최대 {x:.3f} mm")


def test_small_things():
    check("창 크기: P2 ±2 mm", abs(cw.window_px(0.5) - 4.0) < 1e-9)
    check("창 크기: 최소 1.5 px", abs(cw.window_px(2.0) - 1.5) < 1e-9)
    check("창 크기: 넓은 균열은 넓게", abs(cw.window_px(0.5, 10) - 6.0) < 1e-9)
    check("값 없음", cw.est_mm(None, 0.5) == (None, None) and cw.est_mm([[2.0, None, None, 0]], 0.5) == (None, None))
    check("폭 구간", [cw.width_class(v) for v in (0.05, 0.15, 0.25, 0.4, 0.7, 2)] ==
          ["<0.1", "0.1~0.2", "0.2~0.3", "0.3~0.5", "0.5~1.0", ">=1.0"])
    check("보고용 폭: 추정이 있으면 추정", cw.best_width({"width_est_max_mm": 0.2, "width_max_mm": 1.0}) == 0.2
          and cw.best_width({"width_max_mm": 1.0}) == 1.0)


def test_rule():
    import critical
    r = dict(critical.DEFAULT)
    base = {"length_m": 2.0, "photos": 3, "width_max_mm": 1.2}
    check("주요: 확신 + 추정 0.4 mm", critical.classify({**base, "status": "균열", "width_est_max_mm": 0.4}, r) == "주요")
    check("기준 = 폭 0.2 mm 이상·길이 조건 없음·사진 2장 (12/1 사용자 '주요 균열엔 폭이 0.2mm 이상을 기준으로')",
          r["min_width_mm"] == 0.2 and r["min_length_m"] == 0.0 and r["min_photos"] == 2, str(r))
    check("주요: 추정 0.2 mm (경계 포함)", critical.classify({**base, "status": "균열", "width_est_max_mm": 0.2}, r) == "주요")
    check("주요 아님: 추정 0.15 mm", critical.classify({**base, "status": "균열", "width_est_max_mm": 0.15}, r) is None)
    check("짧아도 폭이 되면 주요 (12/1 폭 기준 - 예전 0.5 m 기준이면 빠졌을 0.12 m)",
          critical.classify({"length_m": 0.12, "photos": 2, "width_max_mm": 0.6, "status": "균열", "width_est_max_mm": 0.25}, r) == "주요")
    check("사진 1장이면 폭이 넓어도 주요 아님",
          critical.classify({"length_m": 0.12, "photos": 1, "width_max_mm": 0.6, "status": "균열", "width_est_max_mm": 0.25}, r) is None)
    check("추정 없으면 픽셀 폭", critical.classify({**base, "status": "균열"}, r) == "주요")
    check("후보: 검토필요 + 추정 0.4 mm", critical.classify({**base, "status": "검토필요", "width_est_max_mm": 0.4}, r) == "후보")
    check("후보 아님: 검토필요 + 추정 0.15 mm", critical.classify({**base, "status": "검토필요", "width_est_max_mm": 0.15}, r) is None)
    one = {"length_m": 0.98, "photos": 1, "width_max_mm": 1.0, "status": "검토필요", "width_est_max_mm": 0.55}
    check("사람 '균열' 확인: 사진 1장이어도 길이·폭이 되면 주요", critical.final_kind(one, "yes", r) == "주요")
    check("사람 확인 없으면 사진 1장은 주요 아님", critical.final_kind(one, None, r) is None)
    check("사람 '균열' 확인이어도 폭이 모자라면 주요 아님", critical.final_kind({**one, "width_est_max_mm": 0.15}, "yes", r) is None)
    check("사람 '아님'은 뺌", critical.final_kind({**base, "status": "균열", "width_est_max_mm": 0.4}, "no", r) == "뺌")


def test_group_folders():
    import bridgecrack as bc
    root = Path(tempfile.mkdtemp(prefix="grp_"))
    try:
        rng = np.random.default_rng(1)
        names = {"hucheon p2 southbound lane": ["a.JPG", "b.JPG"], "hucheon p2 southbound lane N,E,W": ["b.JPG", "c.JPG"],
                 "hucheon s1 southbound lane half": ["d.JPG"]}
        for d, files in names.items():
            (root / d).mkdir()
            for f in files:
                p = root / d / f
                if not p.exists():
                    cv2.imencode(".jpg", rng.integers(0, 255, (8, 8), dtype=np.uint8))[1].tofile(str(p))
        shutil.copy(root / "hucheon p2 southbound lane" / "b.JPG", root / "hucheon p2 southbound lane N,E,W" / "b.JPG")
        folders = sorted(d for d in root.iterdir() if d.is_dir())
        codes = [(f, bc.element_code(f.name, "HC"), None) for f in folders]
        g1 = bc.group_folders(codes, root)
        g2 = bc.group_folders(codes, root)
        by = {e: f for f, e, _ in g1}
        comb = by.get("HC-P2-SB")
        ok = comb is not None and sorted(p.name for p in comb.glob("*.JPG")) == ["a.JPG", "b.JPG", "c.JPG"]
        check("같은 부재 폴더 묶기", ok and by.get("HC-S1-SB") == root / "hucheon s1 southbound lane half",
              f"{sorted(by)}")
        check("두 번 해도 같음", [(str(f), e) for f, e, _ in g1] == [(str(f), e) for f, e, _ in g2])
        check("원본 그대로", (root / "hucheon p2 southbound lane" / "a.JPG").exists() and (comb / "a.JPG").stat().st_nlink >= 2)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    # 부재 코드 (11/15): 양방향을 함께 찍은 '교량' 폴더는 교각(NB/SB) 폴더와 섞이지 않게 BR
    codes = {n: bc.element_code(n, "HC") for n in ("hucheon p2 north,southbound lane bridge", "hucheon p1 north, southbound lane bridge",
                                                   "hucheon p2 northbound lane N,E,W", "hucheon p2 southbound lane", "hucheon s1 southbound lane half")}
    check("부재 코드: 양방향 '교량' 폴더는 BR, 교각·경간은 그대로", list(codes.values()) == ["HC-P2-BR", "HC-P1-BR", "HC-P2-NB", "HC-P2-SB", "HC-S1-SB"],
          str(codes))


def test_verdict_match():
    """판정 이어받기 (critical._Target.match): 같은 결과 -> 같은 사진 위치 -> 같은 3D 모델 위치."""
    import json
    import critical
    work = Path(tempfile.mkdtemp(prefix="match_"))
    try:
        line = lambda x0, y0, x1, y1: [[float(x), float(y0 + (y1 - y0) * (x - x0) / max(x1 - x0, 1))] for x in range(x0, x1 + 1)]  # noqa: E731
        (work / "2d").mkdir()
        json.dump({"photos": [{"photo": "A.JPG", "cracks": [
            {"id": "2D-1", "skeleton_px": line(100, 100, 300, 100)},
            {"id": "2D-2", "skeleton_px": line(100, 200, 300, 200)},
            {"id": "2D-3", "skeleton_px": line(0, 400, 1000, 400)}]}]},
            open(work / "2d" / "E_cracks.json", "w", encoding="utf-8"))
        (work / "odm_project.txt").write_text("C:/odm/x", encoding="utf-8")
        cracks = [{"id": f"E-C00{i}", "src_id": f"2D-{i}", "photo": "A.JPG", "length_m": ln, "members": [["A.JPG", f"2D-{i}"]],
                   "pts": p} for i, ln, p in ((1, 0.2, [[0, 0, 0], [0.2, 0, 0]]), (2, 0.2, [[0, 1, 0], [0.2, 1, 0]]),
                                              (3, 1.0, [[5, 5, 0], [6, 5, 0]]))]
        T = critical._Target("E", cracks, work)
        m = T.match
        check("이어받기: 같은 결과", m({"crack_3d": "E-C001", "src_id": "2D-1", "photo": "A.JPG", "length_m": 0.2}, {}, "yes")
              == (["E-C001"], "같은 결과"))
        check("이어받기: 같은 사진 위치 (2 px 옆)", m({"crack_3d": "OLD"}, {"photo": "A.JPG", "skel": line(100, 102, 300, 102)}, "no")
              == (["E-C001"], "같은 사진 위치"))
        check("이어받기: 먼 선은 안 붙음", m({"crack_3d": "OLD"}, {"photo": "A.JPG", "skel": line(100, 150, 300, 150)}, "yes") == ([], None))
        short = {"photo": "A.JPG", "skel": line(400, 400, 500, 400)}  # 새 결과는 같은 균열을 훨씬 길게 잡음
        check("이어받기: '균열'은 더 길게 잡힌 균열로", m({"crack_3d": "OLD"}, short, "yes") == (["E-C003"], "같은 사진 위치"))
        check("이어받기: '아님'은 더 긴 것에 안 붙음", m({"crack_3d": "OLD"}, short, "no") == ([], None))
        g3 = {"photo": "B.JPG", "skel": [], "pts": [[0, 1.01, 0], [0.2, 1.01, 0]], "odm": "C:/odm/x"}
        check("이어받기: 같은 3D 모델 위치 (1 cm)", m({"crack_3d": "OLD", "length_m": 0.2}, g3, "yes") == (["E-C002"], "같은 3D 모델 위치"))
        check("이어받기: 다른 3D 모델이면 옛 3D 점은 안 씀 (사진 선이 없으면 안 붙음)",
              m({"crack_3d": "OLD", "length_m": 0.2}, {**g3, "odm": "C:/odm/y"}, "yes") == ([], None))
        check("이어받기: 다른 3D 모델인데 지금 모델 파일이 없으면 멈추지 않고 건너뜀",
              m({"crack_3d": "OLD", "length_m": 0.2}, {**g3, "odm": "C:/odm/y", "photo": "Z.JPG", "skel": line(0, 900, 50, 900)},
                "yes") == ([], None))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def test_reproject():
    """다른 ODM 모델로 만든 검수 타일의 3D 이어받기 (critical._Target.reproject, 11/15): 그 사진의 옛 2D 중심선을 지금 모델의
    같은 사진 카메라로 지금 메쉬에 찍어, 그 선 위의 지금 3D 균열에만 붙임 (50 cm 옆 균열에는 안 붙음). 180° 돌려 잰 사진도 같게."""
    import math
    import open3d as o3d
    import critical
    work = Path(tempfile.mkdtemp(prefix="reproj_"))
    try:
        mesh = o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector([[-5, -5, 0], [5, -5, 0], [5, 5, 0], [-5, 5, 0]]),
                                         o3d.utility.Vector3iVector([[0, 1, 2], [0, 2, 3]]))  # z = 0 평면
        scene = o3d.t.geometry.RaycastingScene()
        scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
        # 5 m 위에서 내려다보는 카메라 (사진 x -> 세계 x, 사진 y -> 세계 -y), 1000 px, 초점 1000 px
        rec = {"shots": {"P.JPG": {"rotation": [math.pi, 0.0, 0.0], "translation": [0.0, 0.0, 5.0], "camera": "c"}},
               "cameras": {"c": {"width": 1000, "height": 1000, "focal": 1.0}}}
        xs = np.linspace(-1, 1, 201)
        cracks = [{"id": "NEW-1", "pts": [[x, 0.0, 0.0] for x in xs], "length_m": 2.0},     # 사람이 본 선 위
                  {"id": "NEW-2", "pts": [[x, 0.5, 0.0] for x in xs], "length_m": 2.0}]     # 50 cm 옆 다른 균열
        T = critical._Target("E", cracks, work)
        T.odm = r"C:\new_model"
        T.odm_model = lambda: (rec, scene)
        skel = [[200 * x + 499.5, 499.5] for x in np.linspace(-1, 1, 101)]  # 세계 (x, 0, 0) 이 찍히는 픽셀
        g = {"photo": "P.JPG", "skel": skel, "odm": r"C:\old_model", "pts": [[9.0, 9.0, 9.0], [9.1, 9.0, 9.0]]}
        ids, how = T.match({"id": "t0", "length_m": 2.0}, g, "no")
        T._rot["P.JPG"] = True  # 180° 돌려 잰 사진: 중심선이 돌린 기준이면 원본 기준으로 되돌려 찍음
        g2 = {**g, "skel": [[1000 - 1 - u, 1000 - 1 - v] for u, v in skel]}
        ids2, _ = T.match({"id": "t1", "length_m": 2.0}, g2, "no")
        check("다른 3D 모델 이어받기: 사진 선을 지금 메쉬에 찍어 그 선 위 균열에만 붙음 (50 cm 옆 균열 X, 180° 사진도 같음)",
              ids == ["NEW-1"] and how.startswith("다른 3D 모델") and ids2 == ["NEW-1"], f"{ids} {how} / {ids2}")
        T._rot["P.JPG"] = False
        ids3, _ = T.match({"id": "t2", "length_m": 2.0}, {**g, "photo": "없는사진.JPG"}, "no")
        check("다른 3D 모델 이어받기: 그 사진이 지금 모델에 없으면 붙이지 않음", ids3 == [], str(ids3))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def test_odm_check():
    """ODM 모델 점검 (odm_check.check, 11/15): 부분 모델이 여럿이면(ODM 이 GPS 로만 이어 붙임) 나쁨,
    사진 가로축이 한 평면에 놓이면 잔차 0, 한 덩어리 + 가로축 맞음이면 이상 없음."""
    import json
    import odm_check

    def shot(yaw_deg, roll_deg=0.0):  # 수평으로 찍은 카메라: 가로축 = (cos, sin, 0) 을 roll 만큼 기울임
        a, r = math.radians(yaw_deg), math.radians(roll_deg)
        x = np.array([math.cos(a) * math.cos(r), math.sin(a) * math.cos(r), math.sin(r)])
        y = np.cross([-math.sin(a), math.cos(a), 0.0], x)
        y /= np.linalg.norm(y)
        z = np.cross(x, y)
        return {"rotation": cv2.Rodrigues(np.array([x, y, z]))[0].ravel().tolist(), "translation": [0, 0, 0]}
    import math
    tmp = Path(tempfile.mkdtemp(prefix="odmchk_"))
    try:
        for name, parts, rolls in (("one", [12], [0.0] * 12), ("merged", [8, 4], [0.0] * 8 + [25.0] * 4)):
            p = tmp / name
            (p / "opensfm" / "reports").mkdir(parents=True)
            recs = [{"bootstrap": {"decision": "Success", "image_pair": ["a", "b"]},
                     "grow": {"steps": [{"images": [f"i{k}"]} for k in range(n - 2)]}} for n in parts]
            json.dump({"reconstructions": recs}, open(p / "opensfm" / "reports" / "reconstruction.json", "w"))
            json.dump([{"shots": {f"s{k}": shot(30 * k, r) for k, r in enumerate(rolls)}}], open(p / "opensfm" / "reconstruction.json", "w"))
        a, b = odm_check.check(tmp / "one"), odm_check.check(tmp / "merged")
        check("ODM 모델 점검: 한 덩어리·가로축 한 평면이면 이상 없음, 부분 모델 2개(4장이 25° 기움)면 나쁨",
              a["ok"] and a["xaxis_median_deg"] < 0.5 and not b["ok"] and b["partials"] == 2, f"{a['note'][:40]} / {b['note'][:60]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_report_text():
    """보고서 글 (11/17): '확인 필요' 상자 높이는 글 길이에 맞추고 한 쪽에 들어가는 만큼만 놓음 (make_report.layout_needs),
    태그가 하나뿐인 덩어리는 '잔차 0 cm' 라고 쓰지 않음 (bridgecrack.tag_res_note)."""
    import json
    import bridgecrack as bc
    import make_report as mr
    short = ("균열 깊이", "사진·3D 모델은 표면만 보여서 균열 깊이는 알 수 없음", "현장 초음파 측정값")
    long = ("구간별 축척", "덩어리 안에서 촬영 구간마다 축척이 크게 다름 " * 9, "SfM 을 굳게 다시 만들기 " * 8)
    a = mr.layout_needs([short] * 4)
    b = mr.layout_needs([long, long, short, short, short, short])
    huge = mr.layout_needs([("x", "가" * 1200, "나" * 60)])
    fits = all(sum(it[3] for it in pg) + 0.15 * (len(pg) - 1) <= 5.3 + 1e-9 for pg in a + b + huge)
    check("보고서: '확인 필요' 상자 - 짧은 글 4개는 한 쪽에 같은 높이로, 긴 글은 상자를 키우고 넘치면 다음 쪽으로, 한 쪽보다 긴 글은 글자를 줄임",
          len(a) == 1 and len({it[3] for it in a[0]}) == 1 and len(b) >= 2 and b[0][0][3] > a[0][0][3] * 1.5
          and [it[0] for pg in b for it in pg] == [long[0]] * 2 + [short[0]] * 4 and fits and huge[0][0][4] < 14,
          f"쪽 수 {len(a)}/{len(b)}, 높이 {a[0][0][3]:.2f}/{b[0][0][3]:.2f}, 글자 {huge[0][0][4]}")
    one = [{"tags": {"Br-6": {}}, "tag_res_cm": [0.0]}]
    three = [{"tags": {"a": {}, "b": {}, "c": {}}, "tag_res_cm": [1.2, 2.4, 1.9]}]
    check("보고서: 태그 잔차 문구 - 태그 3개면 '맞춤 잔차 … 독립 검사가 아님'(11/19), 1개뿐이면 '확인할 수 없음' (0 cm 라고 쓰지 않음), 섞이면 둘 다",
          bc.tag_res_note(three) == " (맞춤 잔차 최대 2 cm - 맞춤에 쓴 태그라 독립 검사가 아님)" and "0 cm" not in bc.tag_res_note(one)
          and "확인할 수 없음" in bc.tag_res_note(one) and "맞춤 잔차 최대 2 cm" in bc.tag_res_note(three + one)
          and "덩어리 1개는" in bc.tag_res_note(three + one) and bc.tag_res_note([]) == "", bc.tag_res_note(three + one))
    wide = {"scale": 3.5149, "scale_altitude": 3.4595, "alt_range_m": 13.27}
    narrow = {"scale": 4.2725, "scale_altitude": 3.6592, "alt_range_m": 1.32, "scale_by_window": {"weak": True}}
    cp60 = {"scale_checks": {"alt_pct": -1.26, "alt_pair_s": 60, "alt_range_m": 13.27}}
    check("보고서: 태그 축척과 상대 고도 기준의 차이 - 고도 변화가 넉넉하면 차이와 짝 규칙을 적고, 2 m 미만이면 견주지 않음, "
          "검사점 파일이 있으면 지금 규칙(60 초 짝)으로 다시 잰 값 (부호는 '이 축척 / 고도 기준 − 1' 그대로)",
          bc.alt_cmp_note(wide) == " (상대 고도(전체 짝) 기준과 +1.6 % 차)" and "%" not in bc.alt_cmp_note(narrow) and "1.3 m" in bc.alt_cmp_note(narrow)
          and bc.alt_cmp_note({"scale": 1.0}) == "" and "%" not in bc.alt_cmp_note({"scale": 1.0, "scale_altitude": 0.9, "alt_range_m": 1.9})
          and bc.alt_cmp_note(wide, cp60) == " (상대 고도(60 초 짝) 기준과 +1.3 % 차)"
          and bc.alt_cmp_note({**wide, "alt_pairs": {"n": 500, "within_s": 60}}) == " (상대 고도(60 초 짝) 기준과 +1.6 % 차)",
          f"{bc.alt_cmp_note(wide)} / {bc.alt_cmp_note(wide, cp60)}")
    tag = lambda T, qr, fit, **k: {"tag": T, "qr": qr, "fit": fit, "photos": k.get("n", 3), "err_cm": k.get("e", 1.0),  # noqa: E731
                                  "horiz_cm": k.get("h", 1.0), "height_cm": k.get("z", 0.0), "weak": k.get("w", False)}
    cp_br = {"fit_tags": ["T09", "T11"], "scale_from": "측량 태그 (태그 2개)", "survey_rmse_mm": {"수평": 36.8, "표고": 42.4, "출처": "측량성과보고서"},
             "tags": [tag("T09", "Br-10", True), tag("T12", "Br-7", False, e=14.1, h=13.9, z=-1.9), tag("T08", "Br-11", False, n=2, e=3.0, w=True)],
             "distance_checks": [{"diff_pct": 1.19}, {"diff_pct": 1.91}, {"diff_pct": -0.13}],
             "scale_checks": {"qr_size_pct": 0.28, "alt_pct": -3.42, "alt_pair_s": 60, "alt_range_m": 1.32}}
    lb = bc.checkpoint_lines(cp_br)
    cp_sb = {"fit_tags": ["T10", "T11", "T12"], "scale_from": "측량 태그", "tags": [tag("T10", "Br-9", True)], "distance_checks": [],
             "scale_checks": {"qr_size_pct": None, "alt_pct": -0.76, "alt_pair_s": 60, "alt_range_m": 13.1}}
    ls = bc.checkpoint_lines(cp_sb)
    l1 = bc.checkpoint_lines({"fit_tags": ["T06"], "scale_from": "QR 무늬 크기 (Br-6 68.5 mm)", "tags": [tag("T06", "Br-6", True)],
                              "scale_checks": {"alt_pct": 2.92, "alt_pair_s": 60, "alt_range_m": 4.3}})
    check("보고서: 검사점 줄 (11/19) - 맞춤에 안 쓴 태그만 검사점, 광선이 약하면 '두 방향만', 고도 변화 2 m 미만은 참고만, 거리 차를 포함해 ±% "
          "(P2 교량 ±2 %), 검사점이 없으면 '독립 검증 안 됨', QR 무늬 크기 축척은 ±3~5 %",
          any("Br-7 14.1 cm" in x and "Br-11 3.0 cm" in x and "두 방향만" in x for x in lb) and any("±2 %" in x and "참고만" in x for x in lb)
          and any("37·표고 42 mm" in x for x in lb) and any("독립 검증 안 됨" in x for x in ls) and any("±1 %" in x for x in ls)
          and any("±3~5 %" in x and "2.9 % 차" in x for x in l1) and bc.checkpoint_lines(None) == [], " | ".join(lb + ls + l1))
    qtag = ["3D 정합 사진: 610/611장", "GPS 정밀도(표준편차 중앙값): 3.9 m, RTK 고정해 0/611장", "3D 위치: 덩어리 1/1개는 측량 태그 좌표에 맞춤 (…)"] + lb
    keys = [k for k, _ in mr.page2_quality(qtag)]
    keys_gps = [k for k, _ in mr.page2_quality(["GPS 정밀도(표준편차 중앙값): 3.9 m", "3D 위치: 측량 태그가 없어 사진 GPS 기준"])]
    check("보고서: 2쪽 상자 - 측량 태그 정밀도 줄은 빼고, 태그에 맞춘 모델이면 GPS 정밀도도 뺌 (상자가 넘치지 않게, '신뢰도와 한계' 쪽에는 그대로)",
          "측량 태그 좌표 정밀도" not in keys and not any(k.startswith("GPS") for k in keys) and "검사점" in keys and "길이·폭 축척" in keys
          and any(k.startswith("GPS") for k in keys_gps), f"{keys} / {keys_gps}")
    head = [x.split(":", 1)[1].strip().split(" (")[0] for x in lb + ls + l1]  # 보고서 2쪽 상자가 보여 주는 부분 (make_report.fit_facts)
    check("보고서: 검사점·축척 줄은 결론이 첫 괄호 앞에 와서 2쪽 상자에서 잘려도 남음",
          any(h == "Br-11 3.0 cm·Br-7 14.1 cm" for h in head) and any(h == "태그 근처 ±2 % 쯤" for h in head)
          and any(h == "없음" for h in head) and any(h == "±3~5 % 쯤" for h in head) and any(h == "수평 37·표고 42 mm" for h in head), " | ".join(head))
    few = [("촬영거리(중앙값)", "4.13 m"), ("3D 정합 사진", "1254/1261장"), ("3D 모델 점검", "한 덩어리(1254장)를 사진으로 세운 모델"), ("검사점", "없음")]
    many = few + [(f"항목{i}", "값") for i in range(6)]  # 8·10 pt 로 한 줄짜리 10개 = 256 pt > 상자 237.6 pt, 하나 빼면 230.4 pt
    k1, v1, f1 = mr.fit_facts(few, 4.6, 3.3)
    k2, v2, f2 = mr.fit_facts(many, 4.6, 3.3)
    k3, v3, f3 = mr.fit_facts(many + [(f"항목{i}", "값") for i in range(6, 12)], 4.6, 3.3)  # 둘 다 빼도 넘침 -> 가장 작은 글자 그대로
    check("보고서: 2쪽 상자 (11/23) - 넉넉하면 줄을 빼지 않고, 가장 작은 글자로도 넘치면 '3D 모델 점검'부터 빼서 상자 안에 (하나로 되면 하나만), "
          "더 뺄 것이 없으면 가장 작은 글자 그대로",
          f1 == few and k1 == 12 and [k for k, _ in f2] == [k for k, _ in many if k != "3D 모델 점검"] and (k2, v2) == (8, 10)
          and "3D 정합 사진" not in [k for k, _ in f3] and "3D 모델 점검" not in [k for k, _ in f3] and (k3, v3) == (8, 10),
          f"{len(f1)}/{len(few)}, {[k for k, _ in f2][:4]}, {k2}/{v2}, {len(f3)}")
    s_few, p_few = mr.fit_paragraphs(["짧은 줄"] * 5, 12.1, 5.5)
    s_mid, p_mid = mr.fit_paragraphs(["가나다라 " * 30] * 9, 12.1, 5.5)
    s_big, p_big = mr.fit_paragraphs(["가나다라 " * 30] * 30, 12.1, 5.5)
    check("보고서: '신뢰도와 한계' 쪽 (11/23) - 짧으면 15 pt 한 쪽, 길면 글자를 줄여 한 쪽, 12 pt 로도 넘치면 '(계속)' 쪽으로 나눔 (빠지는 줄 없음)",
          (s_few, len(p_few)) == (15, 1) and len(p_mid) == 1 and s_mid < 15 and s_big == 12 and len(p_big) > 1
          and sum(len(p) for p in p_big) == 30, f"{s_few}/{len(p_few)}, {s_mid}/{len(p_mid)}, {s_big}/{len(p_big)}")
    exs = {"who": "교수님 iTwin 모델", "caveat": "확인 전", "models_note": "두 모델끼리 1.5 % 다름",
           "surface": [{"ref": "11/3 Merged", "dist_median_cm": 2.2, "within10_pct": 87, "scale_pct": -0.41, "rot_max_deg": 0.3, "shift_max_cm": 1.9},
                       {"ref": "11/19 상행 P2", "dist_median_cm": 4.7, "dist_note": "구멍 난 북서 면 빼고", "within10_pct": 86, "scale_pct": -1.86}]}
    exd = {"who": "교수님 iTwin 모델", "caveat": "확인 전",
           "depth": {"ref": "11/3 Merged", "depth_m": 3.24, "diff_cm": -0.3, "diff_ci_cm": [-6.3, 6.2], "scale_pct": -0.09, "scale_ci_pct": [-1.9, 1.9],
                     "tilt_deg": 1.0, "coverage_note": "안쪽 일부만"}}
    le = bc.checkpoint_lines(cp_sb, exs)
    ld = bc.checkpoint_lines({"fit_tags": ["T06"], "scale_from": "QR 무늬 크기 (Br-6 68.5 mm)", "tags": [tag("T06", "Br-6", True)],
                              "scale_checks": {"alt_pct": 2.92, "alt_pair_s": 60, "alt_range_m": 4.3}}, exd)
    hd = lambda L, k: [x.split(":", 1)[1].strip().split(" (")[0] for x in L if x.startswith(k + ":")]  # noqa: E731
    ki = [x.split(":", 1)[0] for x in le]
    tmpd = Path(tempfile.mkdtemp(prefix="extchk_"))
    try:
        (tmpd / "외부모델_대조.json").write_text(json.dumps({"model": str(tmpd / "모델A"), **exs}, ensure_ascii=False), encoding="utf-8")
        same, other = bc.load_external(tmpd, tmpd / "모델A"), bc.load_external(tmpd, tmpd / "모델B")
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)
    check("보고서: 외부 모델 대조 (11/23) - 대조가 있으면 검사점은 '측량 태그로는 없음' + 바로 뒤 '독립 대조' 줄(거리·축척 / 거더 깊이), "
          "QR 무늬 크기 부재는 높이 방향 축척을 대조 값으로(축 방향은 ±3~5 % 그대로), 대조가 없으면 예전 그대로, 다른 3D 모델로 견준 파일은 버림",
          hd(le, "검사점") == ["측량 태그로는 없음"] and ki.index("독립 대조") == ki.index("검사점") + 1
          and hd(le, "독립 대조") == ["교수님 iTwin 모델과 균열 선 거리 가운데값 2.2 cm, 축척 차 0.4 %"]
          and any("우리 모델이 0.4 % 큼" in x and "11/19 상행 P2 모델과는 4.7 cm(구멍 난 북서 면 빼고)·축척 1.9 %" in x for x in le)
          and hd(ld, "독립 대조") == ["교수님 iTwin 모델과 거더 깊이 차 -0.3 cm"] and hd(ld, "길이·폭 축척") == ["높이 방향은 교수님 iTwin 모델과 0.1 % 차"]
          and any(x.startswith("길이·폭 축척:") and "±3~5 %" in x and "±1.9 %" in x for x in ld)
          and hd(ls, "검사점") == ["없음"] and not hd(ls, "독립 대조") and bc.checkpoint_lines(None, exd) == bc.external_lines(exd)
          and same is not None and other is None, " | ".join(le + ld))
    tmpd = Path(tempfile.mkdtemp(prefix="pxmm_"))
    try:
        (tmpd / "opensfm").mkdir()
        (tmpd / "opensfm" / "reconstruction.json").write_text(json.dumps([{"cameras": {"c": {"width": 8000, "height": 5000, "focal_x": 1.0}}}]))
        px = bc.pixel_mm([{"model": "?"}], 4.0, tmpd)
        check("보고서: 사진 1픽셀 크기는 3D 모델의 보정 초점거리로 (11/19, 공칭 초점거리보다 정확)", abs(px - 0.5) < 1e-9, f"{px}")
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)


def test_depth_plan():
    """균열 깊이 측정 계획표 (crack_depth, 11/18): 계산식 세 가지가 모의 측정값을 깊이로 되돌리고, 자동 주의가 붙고, 여러 번 잰 값은
    가장 깊은 값으로 모이며, 계획은 '사람 확인 균열 → 확인 전 → 확인 후보' 와 폭 순, 위치는 가까운 태그 기준, 예전 '입력' 시트도 읽음."""
    import math
    import crack_depth as cd
    from openpyxl import Workbook
    v, a, d = 4.0, 100.0, 50.0
    tc, to = 2 * math.hypot(a, d) / v, 2 * a / v
    t1, t2 = tc, 2 * math.hypot(2 * a, d) / v
    got = [cd.depth_mm("Tc-To", a, tc=tc, to=to)[0], cd.depth_mm("BS", a, t1=t1, t2=t2)[0], cd.depth_mm("Tc+V", a, tc=tc, v=v)[0]]
    bad = [cd.depth_mm("Tc-To", a, tc=10, to=20)[0], cd.depth_mm("Tc+V", a, tc=10, v=4)[0], cd.depth_mm("", None, tc=tc, to=to)[0]]
    check("균열 깊이: Tc-To·BS·Tc+V 식이 모의값 50 mm 를 되돌리고, 맞지 않는 값은 계산하지 않음",
          all(abs(x - 50) < 1e-6 for x in got) and bad == [None, None, None], str([round(x, 3) for x in got]))
    cs = cd.cautions(30, 100, wet="젖음", rebar="가까움", cover=25, tilt="경사")
    check("균열 깊이: 자동 주의 - 물·철근은 '얕게 나왔을 수 있음', 깊이 ÷ a < 0.5 는 불확실, 깊이 ≥ 피복, 경사",
          len(cs) == 5 and cd.cautions(80, 100, wet="마름", rebar="없음", cover=90, tilt="수직") == [], str(cs))
    s = cd.summarize([(40.0, "Tc-To법", []), (55.0, "Tc-To법", ["얕게 나왔을 수 있음(철근)"]), (None, "Tc 가 To 보다 커야 함", [])])
    check("균열 깊이: 여러 번 잰 값은 가장 깊은 값 + 측정 수·범위·주의, 차이 20 % 넘음·계산 못 한 행도 적음",
          s[0] == 55.0 and "2회" in s[1] and "40~55" in s[1] and "철근" in s[1] and "차이 큼" in s[1] and "1개" in s[1], s[1])
    tags = [("T07", 608075.238, 164282.184, 59.999), ("T12", 608083.212, 164286.456, 54.565)]
    main = [{"id": "A", "human": None, "length_m": 1.0, "width_est_max_mm": 0.9, "face": "NE"},
            {"id": "B", "human": "yes", "length_m": 0.6, "width_est_max_mm": 0.35, "face": "B"},
            {"id": "C", "human": None, "length_m": 2.0, "width_est_max_mm": 0.4, "face": "SW"}]
    cand = [{"id": "D", "length_m": 1.2, "width_est_max_mm": 1.5, "face": "NW"}]
    rows = cd.plan_rows(main, cand, {"B": (608083.0, 164287.0, 55.4)}, tags)
    where = rows[0]["가까운 태그 기준 위치"]
    check("균열 깊이 계획: 사람이 확인한 균열 → 확인 전(폭 순) → 확인 후보, 위치는 가까운 태그 기준, 0.5 mm 넘는 폭·폭 구간 표본 표시",
          [r["번호"] for r in rows] == ["B", "A", "C", "D"] and [r["순위"] for r in rows] == [1, 2, 3, 4]
          and where.startswith("T12 에서 북 -0.2 m · 동 +0.5 m · 위 0.8 m") and "폭 넓음" in rows[1]["먼저 재 볼 이유"]
          and "표본" in rows[0]["먼저 재 볼 이유"] and rows[3]["구분"] == "확인 후보", where)
    tmp = Path(tempfile.mkdtemp(prefix="depth_"))
    try:
        wb = Workbook()  # 11/17 까지의 양식 ('입력' 시트, 균열 하나에 한 줄)
        ws = wb.active
        ws.title = "입력"
        ws.append(cd.OLD_HEAD)
        ws.append(["X-1", "북측면", "균열", 1.0, 0.5, "Tc-To", a, tc, to, None, None, ""])
        ws.append(["X-2", "북측면", "균열", 1.2, 0.4, "", None, None, None, None, None, ""])
        wb.save(tmp / "old.xlsx")
        old = cd.read_depths(tmp / "old.xlsx")
        cd.make_template(tmp / "new.xlsx", rows, [{"id": "E", "face": "T", "status": "검토필요", "length_m": 0.2}])
        from openpyxl import load_workbook
        nb = load_workbook(tmp / "new.xlsx")
        ms = nb["측정값"]
        ms.append(["B", "최대폭 지점", "Tc+V", a, tc, None, None, None, v, "물참", "없음", None, "수직"])
        nb.save(tmp / "new.xlsx")
        new = cd.read_depths(tmp / "new.xlsx")
        sheets = load_workbook(tmp / "new.xlsx", read_only=True).sheetnames
        check("균열 깊이 양식: 예전 '입력' 시트 값도 읽고, 새 양식은 계획·측정값·그 밖 균열·설명 시트, 측정값 시트 값으로 깊이·주의 계산",
              list(old) == ["X-1"] and abs(old["X-1"][0] - 50) < 1e-6 and sheets == ["계획", "측정값", "그 밖 균열", "설명"]
              and abs(new["B"][0] - 50) < 1e-6 and "물" in new["B"][1], f"{old} / {new}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_label_kinds():
    """검수 화면 서버 (retrain/label_server.py, 11/17 '아님' 종류): labels.json 은 예전처럼 yes/no/skip 만, 종류는 labels_kind.json 에.
    합쳐 저장하고(탭 둘이 서로 지우지 않음), null 이면 종류를 지우고, 정해진 종류(joint/edge/other) 말고는 받지 않음."""
    import json
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer
    sys.path.insert(0, str(HERE / "retrain"))
    import label_server as LS
    tmp = Path(tempfile.mkdtemp(prefix="labelkind_"))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), LS.make_handler(tmp))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"

    def post(path, d):
        req = urllib.request.Request(url + path, json.dumps(d).encode(), {"Content-Type": "application/json"}, method="POST")
        return urllib.request.urlopen(req).status

    try:
        empty = json.loads(urllib.request.urlopen(url + "/kinds").read())
        post("/labels", {"t0": "no", "t1": "no", "t2": "yes"})
        post("/kinds", {"t0": "joint", "t1": "edge", "t2": None, "t9": "엉뚱한 값", "t5": "metal", "t6": "stain"})
        post("/labels", {"t1": "yes"})  # 다른 탭: t1 을 균열로 바꿈
        post("/kinds", {"t1": None})
        lab = json.loads((tmp / "labels.json").read_text(encoding="utf-8"))
        kind = json.loads(urllib.request.urlopen(url + "/kinds").read())
        check("검수 서버: 판정 파일은 yes/no/skip 그대로, '아님' 종류는 따로 저장 (합치기·null 로 지우기·엉뚱한 값 거름, 12/1 배관·철물·얼룩 종류)",
              empty == {} and lab == {"t0": "no", "t1": "yes", "t2": "yes"} and kind == {"t0": "joint", "t5": "metal", "t6": "stain"},
              f"{lab} / {kind}")
    finally:
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)


def test_label_queue():
    """보는 순서 (retrain/queue, 11/19 인사팀 수습 평가 방법 A): csv -> 몫(block) 나누기, 먼저 볼 묶음 고르기, 한 서버가 다른 묶음도
    /s/<묶음>/ 로 보여 주고 판정은 그 묶음 파일에, 이상한 묶음 이름은 거름, 화면의 학습 단추. 다시 보기 타일(replaces)이 판정되면
    예전 타일은 학습·시험에서 빠짐. 다시 자를 때 중심선은 점마다 찍어 그림 (저장 순서가 선을 따라가지 않아 이으면 없는 직선이 생김)."""
    import json
    import threading
    import urllib.error
    import urllib.request
    from http.server import ThreadingHTTPServer
    sys.path.insert(0, str(HERE / "retrain"))
    import label_server as LS
    import loop as L
    import make_queue as MQ
    import recheck_set as RC
    tmp = Path(tempfile.mkdtemp(prefix="queue_"))
    data, qd = tmp / "data", tmp / "queue"
    srv = None
    try:
        for name, n in (("r13_A", 4), ("r14_B", 3)):
            (data / name).mkdir(parents=True)
            (data / name / "tiles.json").write_text(json.dumps([{"id": f"t{k:04d}", "split": "train"} for k in range(n)]),
                                                    encoding="utf-8")
        row = lambda s, t, rank, k, ses="": {"묶음": s, "타일": t, "전체순위": str(rank), "차수": str(k), "세션": ses}  # noqa: E731
        rows = [row("r13", "t0001", 1, 1, "1"), row("r13", "t0003", 2, 1, "1"), row("r14", "t0002", 3, 1, "2"),
                row("r14", "t0000", 4, 2), row("r13", "t0000", 5, 2), row("r14", "t0001", 6, 2), row("r13", "t0002", 7, 3)]
        old_data, MQ.DATA = MQ.DATA, data
        try:
            q = MQ.build(rows, small=2)  # 3차(1장)는 2차에 붙음
        finally:
            MQ.DATA = old_data
        blocks = {n: [(it["id"], it["block"]) for it in items] for n, items in q.items()}
        check("보는 순서 만들기: 1차는 세션마다 묶음을 번갈아, 2차부터는 차수·묶음마다(전체순위 앞선 쪽 먼저), 작은 차수는 앞 차수에",
              blocks == {"r13_A": [("t0001", 1), ("t0003", 1), ("t0000", 4), ("t0002", 4)],
                         "r14_B": [("t0002", 2), ("t0000", 3), ("t0001", 3)]}
              and q["r13_A"][2]["label"] == "2·3차" and q["r13_A"][0]["label"] == "1차 세션 1", str(blocks))
        qd.mkdir()
        for n, items in q.items():
            (qd / f"{n}.json").write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
        first = LS.pick_set(data, qd)
        (data / "r13_A" / "labels.json").write_text(json.dumps({"t0001": "yes", "t0003": "no"}), encoding="utf-8")
        second = LS.pick_set(data, qd)
        check("먼저 볼 묶음: 판정 안 된 가장 앞 몫이 든 묶음 (세션 1 을 끝내면 세션 2 의 묶음)",
              first == data / "r13_A" and second == data / "r14_B", f"{first} -> {second}")

        called = []
        srv = ThreadingHTTPServer(("127.0.0.1", 0), LS.make_handler(data / "r13_A", on_train=lambda: called.append(1), queue_dir=qd))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        get = lambda p: json.loads(urllib.request.urlopen(url + p).read())  # noqa: E731

        def post(p, d):
            req = urllib.request.Request(url + p, json.dumps(d).encode(), {"Content-Type": "application/json"}, method="POST")
            return urllib.request.urlopen(req).status

        def status(p, method="GET"):
            try:
                return urllib.request.urlopen(urllib.request.Request(url + p, b"{}" if method == "POST" else None, method=method)).status
            except urllib.error.HTTPError as e:
                return e.code
        qa, qb = get("/queue"), get("/s/r14_B/queue")
        post("/s/r14_B/labels", {"t0002": "yes"})
        lab_a = json.loads((data / "r13_A" / "labels.json").read_text(encoding="utf-8"))
        lab_b = json.loads((data / "r14_B" / "labels.json").read_text(encoding="utf-8"))
        moved = urllib.request.urlopen(url + "/s/r14_B").geturl()
        check("검수 서버: 처음 묶음은 /, 다른 묶음은 /s/<묶음>/ (순서·타일·판정이 그 묶음 것), 다른 묶음의 다음 몫을 알려 줌",
              [it["id"] for it in qa["items"]] == ["t0001", "t0003", "t0000", "t0002"] and qa["others"][0]["set"] == "r14_B"
              and qa["others"][0]["block"] == 2 and qa["train"] is True
              and [o["set"] for o in qb["others"]] == ["r13_A"] and qb["others"][0]["left"] == 2
              and len(get("/s/r14_B/tiles.json")) == 3 and lab_b == {"t0002": "yes"} and lab_a == {"t0001": "yes", "t0003": "no"}
              and moved.endswith("/s/r14_B/"), f"{qa} / {qb} / {lab_b} / {moved}")
        check("검수 서버: 없는 묶음·'..' 이름은 404, 학습 단추는 학습을 기다릴 때만",
              status("/s/../queue") == 404 and status("/s/nope/tiles.json") == 404 and status("/train", "POST") == 204
              and called == [1], f"{called}")
        srv.shutdown()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), LS.make_handler(data / "r13_A", queue_dir=qd))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        check("검수 서버: 그냥 검수(학습 대기 없음)면 학습 단추 없음", status("/train", "POST") == 404 and get("/queue")["train"] is False)

        # 다시 보기 타일 (replaces): 판정되면 예전 타일을 학습·시험에서 뺌, 판정 전에는 예전 판정 그대로
        d2 = tmp / "data2"
        for name, tiles, labs in (("r1_x", [{"id": "t0000"}, {"id": "t0001"}], {"t0000": "no", "t0001": "yes"}),
                                  ("r2_critical_recheck_x", [{"id": "t0000", "replaces": ["r1_x/t0000"]}], {})):
            (d2 / name).mkdir(parents=True)
            (d2 / name / "tiles.json").write_text(json.dumps(tiles), encoding="utf-8")
            (d2 / name / "labels.json").write_text(json.dumps(labs), encoding="utf-8")
        old_data, L.DATA = L.DATA, d2
        try:
            before = sorted(f"{t['set']}/{t['id']}" for t in L.load_tiles())
            (d2 / "r2_critical_recheck_x" / "labels.json").write_text(json.dumps({"t0000": "yes"}), encoding="utf-8")
            after = sorted(f"{t['set']}/{t['id']}" for t in L.load_tiles())
            every = len(L.load_tiles(with_label=False))
        finally:
            L.DATA = old_data
        check("다시 보기 타일: 판정되면 예전 타일은 학습·시험에서 빠지고, 판정 전에는 예전 판정 그대로 (판정 없는 목록에는 다 남음)",
              before == ["r1_x/t0000", "r1_x/t0001"] and after == ["r1_x/t0001", "r2_critical_recheck_x/t0000"] and every == 3,
              f"{before} -> {after}, {every}")
        a1 = np.array([[x, 100.0] for x in range(100, 201, 2)])  # 떨어진 두 선의 점을 번갈아 저장 (그물 골격처럼 순서가 섞임)
        a2 = np.array([[x, 900.0] for x in range(700, 801, 2)])
        mixed = np.empty((len(a1) + len(a2), 2))
        mixed[0::2], mixed[1::2] = a1, a2
        n_parts = cv2.connectedComponents(RC.line_mask(mixed.tolist(), (1000, 1000)).astype(np.uint8))[0] - 1
        org = RC.best_origin(np.vstack([a1, a2, [[750.0, 900.0]] * 40]), 1000, 1000, tile=300)
        check("다시 자르기: 중심선은 점마다 찍어 그림 (떨어진 두 선이 이어지지 않음), 타일은 선이 가장 많이 든 자리",
              n_parts == 2 and 500 < org[0] <= 700 and org[1] == 700, f"{n_parts}개, 자리 {org}")
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)


def test_same_crack_split():
    """학습·시험 나누기 (retrain/same_crack.py, 11/19): 같은 균열 무리 단위. 이미 있는 묶음의 같은 균열(같은 사진에서 반 이상
    겹침, 같은 3D 모델 4 cm·20° 안)과 이어지면 그 split, 학습·시험이 섞인 무리는 학습, 새 무리는 무리째 약 20 %가 시험,
    이미 있는 묶음 파일은 그대로. 다시 보기(keep_free)는 안 이어진 무리의 split 을 그대로 둠."""
    import json
    sys.path.insert(0, str(HERE / "retrain"))
    import same_crack as SC
    tmp = Path(tempfile.mkdtemp(prefix="samecrack_"))
    try:
        line = lambda x0, y0, dx, dy, n=9: [[x0 + dx * k, y0 + dy * k, 50.0] for k in range(n)]  # noqa: E731
        old = [{"id": "o1", "photo": "P1.JPG", "origin": [0, 0], "split": "test"},
               {"id": "o2", "photo": "P2.JPG", "origin": [0, 0], "split": "train"},
               {"id": "o3", "photo": "P3.JPG", "origin": [0, 0], "split": "test"},
               {"id": "o4a", "photo": "P4.JPG", "origin": [0, 0], "split": "test"},
               {"id": "o4b", "photo": "P4.JPG", "origin": [100, 0], "split": "train"},
               {"id": "o5", "photo": "P5.JPG", "origin": [0, 0]},
               {"id": "o6", "photo": "Q1.JPG", "origin": [0, 0], "split": "test"}]
        geom_old = {"o6": {"odm": "M1", "pts": line(0, 0, 0.05, 0)}}
        d = tmp / "r3_critical_E"
        d.mkdir()
        (d / "tiles.json").write_text(json.dumps(old), encoding="utf-8")
        (d / "geom.json").write_text(json.dumps(geom_old), encoding="utf-8")
        (tmp / "r9_new").mkdir()  # 새 묶음 자신 (skip): 여기 든 학습 타일이 n1 무리를 '섞임'으로 만들면 안 됨
        (tmp / "r9_new" / "tiles.json").write_text(json.dumps([{"id": "x", "photo": "P1.JPG", "origin": [100, 100],
                                                              "split": "train"}]), encoding="utf-8")
        before = {p: p.read_bytes() for p in tmp.rglob("*.json")}
        new = [{"id": "n1", "photo": "P1.JPG", "origin": [100, 100]},  # o1(시험)과 71 % 겹침 -> 시험
               {"id": "n2", "photo": "P2.JPG", "origin": [300, 0]},  # o2(학습)와 53 % -> 학습
               {"id": "n3", "photo": "P3.JPG", "origin": [330, 0]},  # o3 와 48 % -> 안 이어짐
               {"id": "n4", "photo": "P4.JPG", "origin": [50, 0]},  # 시험·학습 섞인 무리 -> 학습
               {"id": "n5", "photo": "P5.JPG", "origin": [0, 200]},  # split 없는 옛 타일(=학습)과 69 % -> 학습
               {"id": "n6", "photo": "Q2.JPG", "origin": [0, 0]},  # 3D: o6(시험)과 2 cm 나란히 -> 시험
               {"id": "n7", "photo": "Q3.JPG", "origin": [0, 0]},  # 3D: 닿지만 45° -> 안 이어짐
               {"id": "n8", "photo": "Q4.JPG", "origin": [0, 0]},  # 3D: 다른 모델 -> 안 이어짐
               {"id": "n9", "photo": "Q5.JPG", "origin": [0, 0]},  # 3D: 10 cm 떨어짐 -> 안 이어짐
               {"id": "n10a", "photo": "P6.JPG", "origin": [0, 0]},  # 새 타일끼리 같은 무리
               {"id": "n10b", "photo": "P6.JPG", "origin": [50, 50]}]
        new += [{"id": f"f{k:02d}", "photo": f"F{k:02d}.JPG", "origin": [0, 0]} for k in range(20)]
        geom_new = {"n6": {"odm": "M1", "pts": line(0, 0.02, 0.05, 0)}, "n7": {"odm": "M1", "pts": line(0.2, 0, 0.05, 0.05)},
                    "n8": {"odm": "M2", "pts": line(0, 0, 0.05, 0)}, "n9": {"odm": "M1", "pts": line(0, 0.1, 0.05, 0)}}
        info = SC.assign_split(new, geom_new, tmp, seed=0, skip=("r9_new",))
        sp = {t["id"]: t["split"] for t in new}
        want = {"n1": "test", "n2": "train", "n4": "train", "n5": "train", "n6": "test"}
        check("학습·시험 나누기: 이미 있는 같은 균열(같은 사진 반 이상 겹침·3D 4 cm 안)의 split, 섞인 무리·split 없는 옛 타일은 학습, "
              "새 묶음 자신은 안 봄", all(sp[k] == v for k, v in want.items()), str({k: sp[k] for k in want}))
        free_ids = ["n3", "n7", "n8", "n9", "n10a", "n10b"] + [f"f{k:02d}" for k in range(20)]
        r = SC.link(old + new, [geom_old.get(t["id"]) for t in old] + [geom_new.get(t["id"]) for t in new])
        idx = {t["id"]: i for i, t in enumerate(old + new)}
        old_roots = {r[i] for i in range(len(old))}
        check("학습·시험 나누기: 48 % 겹침·45° 방향·다른 3D 모델·10 cm 떨어진 선은 안 이음",
              all(r[idx[k]] not in old_roots for k in free_ids) and info["new_group_tiles"] == len(free_ids),
              f"새 무리 타일 {info['new_group_tiles']}/{len(free_ids)}")
        check("학습·시험 나누기: 새 타일끼리 같은 무리는 같은 split, 새 무리 타일의 20 %(반올림)가 시험",
              r[idx["n10a"]] == r[idx["n10b"]] and sp["n10a"] == sp["n10b"] and info["new_group_test"] == round(len(free_ids) * 0.2)
              and sum(sp[k] == "test" for k in free_ids) == info["new_group_test"],
              f"새 무리 시험 {info['new_group_test']}/{len(free_ids)}")
        again = [{k: v for k, v in t.items() if k != "split"} for t in new]
        SC.assign_split(again, geom_new, tmp, seed=0, skip=("r9_new",))
        check("학습·시험 나누기: 같은 seed 면 같은 결과, 이미 있는 묶음 파일은 그대로",
              [t["split"] for t in again] == [t["split"] for t in new] and all(p.read_bytes() == b for p, b in before.items()))
        rc = [{"id": "k1", "photo": "Z1.JPG", "origin": [0, 0], "split": "test"},  # 안 이어짐 -> 적어 둔 시험 그대로
              {"id": "k2", "photo": "P4.JPG", "origin": [0, 50], "split": "test"},  # 섞인 무리와 이어짐 -> 학습
              {"id": "k3", "photo": "Z2.JPG", "origin": [0, 0], "split": "test"},  # 새 타일끼리 갈림 -> 둘 다 학습
              {"id": "k4", "photo": "Z2.JPG", "origin": [10, 10], "split": "train"}]
        SC.assign_split(rc, {}, tmp, skip=("r9_new",), keep_free=True)
        check("학습·시험 나누기: 다시 보기(keep_free)는 안 이어진 타일의 split 그대로, 섞인 무리·갈린 새 무리는 학습",
              [t["split"] for t in rc] == ["test", "train", "train", "train"], str([t["split"] for t in rc]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_leak_free():
    """누수 뺀 시험 (retrain/leak_free.py, 11/19): 학습 타일과 같은 균열(같은 사진 반 이상 겹침, 같은 3D 모델 4 cm·20° 안)인 시험
    타일만 빼고(시험끼리만 이어진 것은 누수 아님) hits 로 다시 센 숫자가 손으로 센 것과 같고, hits 가 안 맞는 결과에는 안 붙이고,
    정확도 기록에 '누수 뺀 점수' 칸과 설명 줄이 들어감 (기록에 없으면 칸도 없음)."""
    import json
    sys.path.insert(0, str(HERE / "retrain"))
    import leak_free as LF
    import loop as L
    tmp = Path(tempfile.mkdtemp(prefix="leakfree_"))
    try:
        (tmp / "r3_critical_E").mkdir()
        geom = {"g1": {"odm": "M", "pts": [[0, 0, 0], [0.3, 0, 0]]}, "g2": {"odm": "M", "pts": [[0, 0.01, 0], [0.3, 0.01, 0]]}}
        (tmp / "r3_critical_E" / "geom.json").write_text(json.dumps(geom), encoding="utf-8")
        T = lambda i, photo, x, lab, s="r1_E": {"set": s, "id": i, "photo": photo, "origin": [x, 0], "label": lab}  # noqa: E731
        test_t = [T("a", "P1", 0, "yes"),  # 학습 b 와 같은 사진에서 84 % 겹침 -> 누수
                  T("c", "P2", 0, "no"), T("d", "P2", 50, "yes"),  # 시험끼리만 겹침 -> 누수 아님
                  T("g1", "Q1", 0, "yes", "r3_critical_E"),  # 다른 사진이지만 3D 로 학습 g2 와 1 cm -> 누수
                  T("e", "P3", 0, "no")]  # 학습 f 와 37 % -> 안 이음
        train_t = [T("b", "P1", 100, "no"), T("g2", "Q2", 0, "no", "r3_critical_E"), T("f", "P3", 400, "yes")]
        m = LF.leak_mask(test_t, train_t, tmp)
        check("누수 뺀 시험: 학습 타일과 같은 균열인 시험 타일만 (같은 사진 겹침·3D), 시험끼리만 이어진 것은 아님",
              m.tolist() == [True, False, False, True, False], str(m.tolist()))
        hits = "".join(str(4 * (t["label"] == "yes") + 2 * a + s)  # evaluate 와 같은 글자: 4 x 균열 + 2 x any + sure
                       for t, (a, s) in zip(test_t, [(1, 1), (1, 0), (0, 0), (1, 0), (0, 0)]))
        res = [{"name": "기본", "hits": hits, "recall_any": 0.667, "fpr_any": 0.5, "recall_sure": 0.333, "fpr_sure": 0.0,
                "score": 0.417}, {"name": "길이 안 맞음", "hits": hits[:-1]}]
        info = LF.add(res, test_t, train_t, tmp)
        lf = res[0].get("leak_free")  # 남는 시험 c(아님, 찾음)·d(균열, 놓침)·e(아님) -> 재현율 0, 오탐률 1/2, 점수 -0.25
        check("누수 뺀 시험: hits 에서 누수 타일만 빼고 다시 센 숫자, hits 가 안 맞는 결과에는 안 붙임",
              lf == {"n_yes": 1, "n_no": 2, "recall_any": 0.0, "fpr_any": 0.5, "recall_sure": 0.0, "fpr_sure": 0.0, "score": -0.25}
              and "leak_free" not in res[1] and (info["n_leak"], info["n_leak_yes"], info["n_leak_no"]) == (2, 2, 0)
              and info["tiles"] == ["r1/a", "r3/g1"], f"{lf}, {info['n_leak']}")
        h = {"date": "2026-11-20 10:00", "labels": {"train": [1, 2], "test": [3, 2]}, "verifier_cv_auc": 0.8, "results": [res[0]],
             "cv": [], "chosen": "기본", "promoted": False, "leak": info}
        old = {k: v for k, v in h.items() if k != "leak"}  # 11/19 전 기록: 누수 숫자가 없음
        old["results"] = [{k: v for k, v in res[0].items() if k != "leak_free"}]
        old_md, old_notes = L.HIST_MD, L.NOTES
        L.HIST_MD, L.NOTES = tmp / "기록.md", tmp / "notes.json"
        try:
            L.write_history_md([h])
            md = L.HIST_MD.read_text(encoding="utf-8")
            L.write_history_md([old])
            md_old = L.HIST_MD.read_text(encoding="utf-8")
        finally:
            L.HIST_MD, L.NOTES = old_md, old_notes
        row = next((ln for ln in md.splitlines() if ln.startswith("| 기본")), "")
        check("누수 뺀 시험: 정확도 기록에 '누수 뺀 점수' 칸과 설명 줄, 누수 숫자가 없는 예전 기록은 칸 없이 그대로",
              "| 점수 | 누수 뺀 점수 |" in md and row.endswith("| +0.42 | -0.25 |") and "2장(균열 2, 아님 0)" in md
              and "| 조합 (시험 타일) | 재현율(전체) | 오탐률(전체) | 재현율(확정) | 오탐률(확정) | 점수 |" in md_old.splitlines()
              and "누수 뺀 시험:" not in md_old, row)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_picked_split():
    """지금 기본이 고른 자리 나눠 보기 (retrain/picked_split.py, 11/28): 지금 기본이 된 뒤 그 모델·검증기의 분석 결과에서 뽑은 묶음의
    시험 타일(다시 보기 타일은 예전 타일의 묶음을 따름)과 그 밖을 나눠 hits 로 다시 센 숫자가 손으로 센 것과 같고, 기본이 되기 전 묶음·다른
    모델 결과·결과를 못 찾는 묶음은 그 밖, 옮기기 전 프로그램 폴더 경로도 찾고, 정확도 기록에 표가 들어감 (기록에 없으면 표도 없음)."""
    import json
    sys.path.insert(0, str(HERE / "retrain"))
    import loop as L
    import picked_split as PS
    tmp = Path(tempfile.mkdtemp(prefix="picked_"))
    try:
        root = tmp / "교량균열_자동분석"
        data = root / "retrain" / "data"

        def result(elem, model, ver):
            p = root / "runs_full" / elem / "2d" / f"{elem}_cracks.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({"summary": {"부재코드": elem, "모델": f"C:\\x\\retrain\\runs\\{model} (conf 0.05, 추론 크기 640,1280)",
                                                 "검증기": f"C:\\x\\retrain\\runs\\{ver}"}, "photos": []}, ensure_ascii=False), encoding="utf-8")
            return p

        def pack(name, made, srcs):
            (data / name).mkdir(parents=True)
            (data / name / "set.json").write_text(json.dumps({"name": name, "made": made, "sources": [{"result": str(s)} for s in srcs]},
                                                             ensure_ascii=False), encoding="utf-8")

        cur = {"model": "seg_B.pt", "verifier": "ver_B.json", "since": "2026-11-08 00:08"}
        a, b = result("A", "seg_B.pt", "ver_B.json"), result("B", "seg_OLD.pt", "ver_B.json")
        pack("r1_E", "2026-10-29", [a])  # 지금 기본이 되기 전 -> 그 밖 (결과 파일은 지금 기본 것이어도)
        pack("r2_critical_E", "2026-11-17 18:58", ["C:\\옛 폴더\\교량균열_자동분석\\runs_full\\A\\2d\\A_cracks.json"])  # 옮기기 전 경로 -> 고른 자리
        pack("r3_critical_E", "2026-11-20 10:00", [b])  # 다른 모델의 결과 -> 그 밖
        pack("r4_critical_E", "2026-11-21 10:00", [root / "없는_결과.json"])  # 결과를 못 찾음 -> 그 밖
        (data / "r5_critical_recheck_E").mkdir(parents=True)  # 다시 보기 묶음: sources 없음, 타일마다 replaces
        (data / "r5_critical_recheck_E" / "set.json").write_text(json.dumps({"made": "2026-11-28 15:25"}), encoding="utf-8")
        T = lambda s, i, lab, rep=None: {"set": s, "id": i, "label": lab, **({"replaces": rep} if rep else {})}  # noqa: E731
        test_t = [T("r1_E", "a", "yes"), T("r2_critical_E", "b", "yes"), T("r2_critical_E", "c", "no"), T("r3_critical_E", "d", "no"),
                  T("r4_critical_E", "e", "no"), T("r5_critical_recheck_E", "f", "no", ["r2_critical_E/t9"]),
                  T("r5_critical_recheck_E", "g", "yes", ["r1_E/t3"])]
        m = PS.picked_mask(test_t, data, cur, root)
        check("고른 자리 나눠 보기: 지금 기본이 된 뒤 그 모델·검증기 결과에서 뽑은 묶음만 (옮기기 전 경로도 찾음), 다시 보기 타일은 예전 묶음을 따름",
              m.tolist() == [False, True, True, False, False, True, False], str(m.tolist()))
        enc = lambda marks: "".join(str(4 * (t["label"] == "yes") + 2 * x + s) for t, (x, s) in zip(test_t, marks))  # noqa: E731
        base = enc([(0, 0), (1, 1), (1, 0), (1, 0), (0, 0), (1, 1), (1, 0)])  # evaluate 와 같은 글자: 4 x 균열 + 2 x any + sure
        new = enc([(0, 0), (1, 1), (0, 0), (1, 0), (0, 0), (0, 0), (1, 0)])  # 고른 자리의 '아님' 두 장을 안 냄, 그 밖은 같음
        res = [{"name": "기본", "hits": base, "recall_any": 0.667, "fpr_any": 0.75, "recall_sure": 0.333, "fpr_sure": 0.25, "score": 0.292},
               {"name": "새 조합", "hits": new, "recall_any": 0.667, "fpr_any": 0.25, "recall_sure": 0.333, "fpr_sure": 0.0, "score": 0.542},
               {"name": "길이 안 맞음", "hits": base[:-1]}]
        info = PS.add(res, test_t, data, cur, L.boot_diff, root)
        c0, o0, c1, o1 = res[0]["picked"]["cur"], res[0]["picked"]["other"], res[1]["picked"]["cur"], res[1]["picked"]["other"]
        strip = lambda g: {k: v for k, v in g.items() if k != "vs_base"}  # noqa: E731
        check("고른 자리 나눠 보기: hits 에서 두 쪽으로 다시 센 숫자, 기본 대비는 쪽마다 짝지은 복원추출, hits 가 안 맞는 결과에는 안 붙임",
              c0 == {"n_yes": 1, "n_no": 2, "recall_any": 1.0, "fpr_any": 1.0, "recall_sure": 1.0, "fpr_sure": 0.5, "score": 0.5}
              and o0 == {"n_yes": 2, "n_no": 2, "recall_any": 0.5, "fpr_any": 0.5, "recall_sure": 0.0, "fpr_sure": 0.0, "score": 0.25}
              and strip(c1)["fpr_any"] == 0.0 and strip(c1)["score"] == 1.0 and strip(o1) == o0
              and c1["vs_base"]["d_score"] == 0.5 and c1["vs_base"]["p_score"] == 1.0 and o1["vs_base"]["d_score"] == 0.0
              and "picked" not in res[2] and info["sets"] == ["r2", "r5"]
              and (info["n_cur"], info["n_cur_yes"], info["n_cur_no"], info["n_other"]) == (3, 1, 2, 4), f"{c0}, {o0}, {c1}, {info}")
        h = {"date": "2026-11-29 10:00", "labels": {"train": [1, 2], "test": [3, 4]}, "verifier_cv_auc": 0.8, "results": res[:2],
             "cv": [], "chosen": "기본", "promoted": False, "picked": info}
        old = {k: v for k, v in h.items() if k != "picked"}  # 11/28 전 기록: 나눠 본 숫자가 없음
        old["results"] = [{k: v for k, v in r.items() if k != "picked"} for r in res[:2]]
        old_md, old_notes = L.HIST_MD, L.NOTES
        L.HIST_MD, L.NOTES = tmp / "기록.md", tmp / "notes.json"
        try:
            L.write_history_md([h])
            md = L.HIST_MD.read_text(encoding="utf-8")
            L.write_history_md([old])
            md_old = L.HIST_MD.read_text(encoding="utf-8")
        finally:
            L.HIST_MD, L.NOTES = old_md, old_notes
        check("고른 자리 나눠 보기: 정확도 기록에 설명 줄과 표 (쪽마다 재현율 / 오탐률 / 점수, 기본 대비), 나눈 숫자가 없는 예전 기록은 표 없이",
              "지금 기본이 고른 자리 나눠 보기: 지금 기본(seg_B.pt) 분석 결과에서 뽑은 묶음(r2·r5)의 시험 타일 3장(균열 1, 아님 2)" in md
              and "| 기본 **← 기본** | 1.00 / 1.00 / +0.50 | - | 0.50 / 0.50 / +0.25 | - |" in md
              and "| 새 조합 | 1.00 / 0.00 / +1.00 | +0.50 (+0.50~+0.50, 100%) | 0.50 / 0.50 / +0.25 | +0.00 (+0.00~+0.00, 0%) |" in md
              and "고른 자리 나눠 보기:" not in md_old and "| 고른 자리 |" not in md_old, md[-900:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_pen():
    """펜 (agent_pen.py, 11/19): 기준표 표 읽기, 구간 대조(하한 이상·상한 미만)·상태(확정/잠정/기준 미확인)·부재 등급(가장 나쁜
    등급), 규칙 검사(B-1·B-2·B-4·B-5·B-6·숫자·번호)가 어긴 기록·서술을 거부, 가짜 Claude 가 거부 이유를 받고 고치는 흐름,
    Claude 없이 쓰는 문장틀이 같은 검사를 통과, 현장 폭 양식 (UTF-8·CP949, 틀린 값은 고칠 항목으로)."""
    import agent_pen as AP
    tmp = Path(tempfile.mkdtemp(prefix="pen_"))
    try:
        head = ["| 행 | 부재 | 결함 | 등급 | 지표 | 하한 | 상한 | 원문 조건 | 출처 | 확인 |", "|---|---|---|---|---|---|---|---|---|---|"]
        rows = ["| P-CR-b | 교각 | 균열 | b | 최대 균열폭 mm |  | 0.3 | 0.3 미만 | 시험 표 1 | 원문 |",
                "| P-CR-c | 교각 | 균열 | c | 최대 균열폭 mm | 0.3 | 1.0 | 0.3 이상 1.0 미만 | 시험 표 1 | 2차 |",
                "| P-CR-d | 교각 | 균열 | d | 최대 균열폭 mm | 1.0 | 2.0 | 1.0 이상 2.0 미만 | 시험 표 1 | 원문 |",
                "| P-CR-e | 교각 | 균열 | e | 최대 균열폭 mm | 2.0 |  | 2.0 이상 | 시험 표 1 | 예시 |"]
        crit_md = "\n".join(head + rows)
        (tmp / "c.md").write_text(crit_md, encoding="utf-8")
        crit = AP.load_criteria(tmp / "c.md")
        bad_ok = []
        for bad in (crit_md + "\n" + rows[0], crit_md.replace("| b | 최대", "| B | 최대", 1), crit_md.replace("| 원문 |", "| 확인됨 |", 1)):
            (tmp / "bad.md").write_text(bad, encoding="utf-8")
            try:
                AP.load_criteria(tmp / "bad.md")
                bad_ok.append(False)
            except ValueError:
                bad_ok.append(True)
        check("펜: 기준표 표 읽기 - 행 4개, 행 ID 겹침·대문자 등급·모르는 확인 값은 거부",
              len(crit["rows"]) == 4 and crit["rows"]["P-CR-c"]["lo"] == 0.3 and crit["rows"]["P-CR-b"]["lo"] is None
              and all(bad_ok), str(bad_ok))
        r1, _ = AP.match(crit, "교각", "균열", AP.WIDTH, 1.0)
        r2, _ = AP.match(crit, "교각", "균열", AP.WIDTH, 0.999)
        r3, why = AP.match(crit, "거더", "균열", AP.WIDTH, 0.5)
        check("펜: 구간 대조 - 하한은 이상, 상한은 미만, 기준표에 없는 부재는 이유와 함께 없음",
              r1["id"] == "P-CR-d" and r2["id"] == "P-CR-c" and r3 is None and "거더" in why)

        def D(i, face, w, kind="주요", human=None):
            return {"id": f"HC-P9-SB-{face}-C{i}", "kind": kind, "defect": "균열", "face": face, "length_m": 1.2, "width_mm": w,
                    "width_how": "밝기 추정", "photos": 3, "ai": "균열", "human": human}
        defects = [D("001", "NE", 0.5, human="yes"),  # c (2차 행) -> 잠정: 게이지 + 원문 대조
                   D("002", "NE", 1.5),  # 사람 확인 전 -> 판정 보류 (사진 폭 구간 d 는 참고로만)
                   D("003", "B", 9.0),  # 부재 형식 확인 전 -> 기준 미확인
                   D("004", "NE", 0.4, human="yes"),  # 현장 게이지 0.25 -> b (원문), 사람 확인 -> 확정
                   D("005", "NE", 2.5, kind="후보"),  # e 행이 '예시' -> 기준 미확인
                   D("006", "SW", 1.2, human="yes")]  # d -> 잠정: 게이지
        ids = [d["id"] for d in defects]
        field = {ids[3]: {"width": 0.25, "how": "게이지", "date": "", "who": ""}}
        graded = AP.grade_defects(defects, crit, lambda f: "교각" if f in ("NE", "SW") else None, field)
        st = [(g["grade"], g["status"], g["row"]) for g in graded]
        check("펜: 결함 등급 - 2차 행·AI 추정은 잠정, 현장 게이지 + 사람 확인 + 원문 행만 확정, 사람 확인 전은 판정 보류(등급 없음, "
              "사진 폭 구간만), 부재 모름·예시 행은 기준 미확인, 추정 폭 ±20 % 의 등급 폭",
              st == [("c", "잠정", "P-CR-c"), (None, "판정 보류", "P-CR-d"), (None, "기준 미확인", None), ("b", "확정", "P-CR-b"),
                     (None, "기준 미확인", "P-CR-e"), ("d", "잠정", "P-CR-d")]
              and graded[1]["band"] == "d" and graded[5]["spread"] == ("c", "d") and graded[3]["spread"] == ("b", "b")
              and graded[3]["basis"] == "현장" and graded[3]["value"] == 0.25 and graded[1]["checks"][0] == AP.CHECK_HUMAN
              and any("원문과 대조" in c for c in graded[0]["checks"]) and AP.CHECK_MEMBER in graded[2]["checks"], str(st))
        ms = AP.member_grades(graded)
        m = ms[0] if ms else {}
        check("펜: 부재 등급 = 사람이 확인한 주요 균열 가운데 가장 나쁜 등급 (같은 등급이면 넓은 것), 확인 전까지·확인 후보까지는 사진 폭 구간으로, "
              "d·e 는 중대한 결함 확인 필요",
              len(ms) == 1 and (m["member"], m["grade"], m["by"], m["status"], m["spread"], m["if_all"], m["if_all_by"], m["with_cand"],
                                m["n_main"], m["n_cand"], m["n_human"], m["n_hold"], m["serious"])
              == ("교각", "d", ids[5], "잠정", ["c", "d"], "d", ids[1], "d", 4, 1, 3, 1, [ids[5]]), str(m))
        res = {"all": 100, "rules": {"min_length_m": 0.5, "min_width_mm": 0.3, "min_photos": 2}, "removed": []}
        ctx = AP.build_context("HC-P9-SB", res, graded, crit, ms, 0.58)
        check("펜: 대표 결함 - 부재 등급을 정한 결함 먼저, 사람 확인 넓은 순, 판정 보류, 확인 후보, 형식 모르는 면",
              [g["id"] for g in ctx["reps"]] == [ids[5], ids[0], ids[3], ids[1], ids[4], ids[2]],
              str([g["id"][-4:] for g in ctx["reps"]]))
        R = lambda i, **kw: {**{"defect_id": ids[i], "grade": "d", "applied_row": "P-CR-d", "basis_value": 1.2, "status": "잠정",  # noqa: E731
                                 "field_checks": ["균열폭 게이지"], "note": ""}, **kw}
        cases = [(R(5), None), (R(5, status="확정"), "B-4"), (R(5, field_checks=[]), "B-4"),
                 (R(2, basis_value=9.0), "B-1"), (R(5, applied_row="P-CR-x"), "B-2"), (R(5, grade="c"), "B-2"),
                 (R(4, grade="e", applied_row="P-CR-e", basis_value=2.5), "B-6"),
                 (R(0, grade="c", applied_row="P-CR-c", basis_value=0.5, status="확정"), "B-6"),
                 (R(5, basis_value=1.6), "숫자"), (R(5, grade="D"), "B-5"),
                 (R(3, grade="b", applied_row="P-CR-b", basis_value=0.25, status="확정", field_checks=[]), None),
                 (R(1, basis_value=1.5), "B-7"),
                 (R(1, grade="없음", basis_value=1.5, status="판정 보류", field_checks=["전문가 확인"]), None),
                 ({**R(5), "defect_id": "HC-P9-SB-NE-C999"}, "대표 결함 목록에 없음")]
        got = []
        for rec, want in cases:
            errs = AP.check_record(rec, ctx)
            got.append((not errs) if want is None else any(want in e for e in errs))
        check("펜: 판정 기록 검사 - 맞는 기록은 통과, AI 추정 확정·현장 항목 없는 잠정(B-4), 부재 모름에 등급(B-1), 없는 행·다른 등급(B-2), "
              "예시 행·2차 행 확정(B-6), 측정값과 다른 숫자, 대문자 등급(B-5), 사람 확인 전에 등급(B-7)은 거부, 판정 보류 기록은 통과", all(got), str(got))
        S = lambda t: AP.check_section("등급 초안과 근거", t, ctx)  # noqa: E731
        good = f"교각의 균열 항목 등급 초안은 d (잠정)이다. 근거는 {ids[5]} (1.2 mm, 행 P-CR-d)이고 주요 균열 5개 가운데 3개(60 %)를 전문가가 봤다."
        sec = [not S(good), any("B-5" in e for e in S("종합 안전등급은 C 로 본다.")), any("B-5" in e for e in S("교각은 D등급이다.")),
               any("B-5" in e for e in S("교각 등급 초안은 a 이다.")), any("숫자 12.3" in e for e in S("폭은 12.3 mm 이다.")),
               any("모르는 결함 번호" in e for e in S("HC-P9-SB-NE-C999 를 본다.")), any("없는 행 ID" in e for e in S("행 P-CR-z 를 쓴다.")),
               not S("폭 1.50 mm, 0.3 mm 이상."), any("절 제목" in e for e in AP.check_section("머리말", good, ctx))]
        check("펜: 서술 검사 - 자료 값·반올림은 통과, 종합 안전등급·대문자 등급·자료에 없는 등급(B-5), 없는 숫자·번호·행 ID 는 거부",
              all(sec), str(sec))

        class Fake:
            name, model = "fake", "fake"

            def __init__(self):
                self.usage, self.turn, self.first, self.sys_ok = {}, 0, None, False

            def start(self, system, user, c):
                self.sys_ok = "B-4" in system and "P-CR-d" in system and ids[1] in user
                return [{"id": "1", "name": "record_grade", "input": R(5, status="확정")},
                        {"id": "2", "name": "write_section", "input": {"heading": "점검 결과 요약", "text": "종합 안전등급은 C 다."}},
                        {"id": "3", "name": "lookup_criteria",
                         "input": {"member": "교각", "defect": "균열", "indicator": AP.WIDTH, "value": 1.5}}]

            def reply(self, results):
                self.turn += 1
                if self.turn == 1:
                    self.first = [(r["ok"], r["text"]) for r in results]
                    return [{"id": "4", "name": "record_grade", "input": R(5)},
                            {"id": "5", "name": "write_section", "input": {"heading": "점검 결과 요약", "text": "교각 등급 초안은 d (잠정)이다."}}]
                return []
        fk = Fake()
        log = AP.run_agent(fk, ctx)
        extra = AP.finish(ctx, log, fk)
        first = fk.first or []
        check("펜: 가짜 Claude - 규칙·기준표가 시스템 글에, AI 추정 확정 기록(B-4)·종합등급 서술(B-5)은 이유와 함께 거부, 기준표 찾기는 통과",
              fk.sys_ok and [ok for ok, _ in first] == [False, False, True] and "B-4" in first[0][1] and "B-5" in first[1][1]
              and "P-CR-d" in first[2][1] and log["sections"]["점검 결과 요약"].startswith("교각"),
              str([(ok, t[:40]) for ok, t in first]))
        check("펜: 가짜 Claude 흐름 숫자 - 거부 2번, 기록 1개, 문장틀로 채운 절 3개, 기록 안 된 대표 결함 5개",
              len(log["rejected"]) == 2 and list(log["records"]) == [ids[5]] and extra["filled_sections"] == list(AP.SECTIONS[1:])
              and len(extra["missing_records"]) == 5, f"{len(log['rejected'])}, {extra}")
        tl = AP.TemplateLLM()
        tlog = AP.run_agent(tl, ctx)
        md = AP.report_md(ctx, tlog, AP.finish(ctx, tlog, tl), tl, "없음", "2026-11-19 00:00")
        check("펜: Claude 없이 쓰는 문장틀도 같은 검사를 모두 통과, 보고서에 부재 등급 칸·고정 문구, 대문자 등급 없음",
              not tlog["rejected"] and len(tlog["records"]) == 6 and len(tlog["sections"]) == 4
              and f"| 교각 | NE, SW | **d** | 잠정 | {ids[5]} | 1.2 mm | c~d | P-CR-d | d | d | 4 (3 / 1) |" in md
              and "중대한 결함 해당 여부 확인 필요" in md and AP.HOLD in md
              and md.count(AP.FIXED_NOTE) >= 2 and not any(rx.search(md) for rx in AP._OVERALL),
              str([x["errors"] for x in tlog["rejected"]][:2]))
        f_csv = tmp / "f.csv"
        AP.write_field_form(f_csv, defects)
        empty = AP.read_field(f_csv)
        lines = [",".join(AP.FIELD_COLS), f"{ids[3]},주요 균열,NE,1.2,0.4,균열 맞음,0.25,게이지,11/20,김,", f"{ids[1]},주요 균열,NE,1.2,1.5,확인 전,abc,,,,"]
        f_csv.write_bytes("\r\n".join(lines).encode("cp949"))
        fv, has = AP.read_field(f_csv)
        g2 = AP.grade_defects(defects, crit, lambda f: "교각", fv)
        check("펜: 현장 폭 양식 - 빈 양식은 값 없음, 엑셀(CP949)로 저장한 값도 읽고, 숫자가 아닌 값은 고칠 항목으로",
              empty == ({}, False) and has and fv[ids[3]]["width"] == 0.25 and "error" in fv[ids[1]]
              and any("현장 폭 입력값 고치기" in c for c in g2[1]["checks"]) and g2[3]["status"] == "확정", str(fv))
        # 결과보고서의 '상태평가 등급 초안' 쪽 (11/23, make_report.pen_slide) - 펜 json 으로 표·중대한 결함 줄, 없으면 쪽을 안 만듦
        import json
        import make_report as mr
        from pptx import Presentation
        from pptx.util import Inches
        pj = {"members": ms, "unknown_faces": ctx["payload"]["부재 형식 확인 전 면"],
              "bands": ctx["payload"]["등급별 주요 균열 수 (전문가 확인 균열의 등급 + 판정 보류 + 기준 미확인)"],
              "photo_bands": ctx["payload"]["사진 폭 구간별 주요 균열 수 (판정 보류 포함, 참고)"],
              "defects": [{k: g[k] for k in ("id", "value", "grade")} for g in graded], "criteria": {"file": "c.md", "sha": crit["sha"]},
              "llm": {"backend": "none", "cost": "Claude 연결 없음 (비용 0)"}, "created": "2026-11-23 00:00"}
        (tmp / "HC-P9-SB_펜_등급초안.json").write_text(json.dumps(pj, ensure_ascii=False), encoding="utf-8")
        prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
        made = mr.pen_slide(prs, tmp, "HC-P9-SB")
        txt = " ".join(sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame) + " " + " ".join(
            c.text for sl in prs.slides for sh in sl.shapes if sh.has_table for r in sh.table.rows for c in r.cells)
        none_made = mr.pen_slide(Presentation(), tmp, "없는부재")
        rows = mr.pen_rows(pj)
        check("펜: 결과보고서 '상태평가 등급 초안' 쪽 - 부재 등급 표(등급·상태·근거 결함·±20 % 면·확인 전까지·전문가 확인/보류), 형식 모르는 면 줄, "
              "중대한 결함 확인 필요 줄, 대문자 등급 없음, 펜 결과가 없으면 쪽을 안 만듦",
              made and len(prs.slides) == 1 and rows[0] == ["교각", "NE, SW", "d", "잠정", ids[5], "1.2 mm (c~d)", "d", "4 (3 / 1)"]
              and rows[1][:4] == ["형식 확인 전", "B", "없음", "기준 미확인"] and "중대한 결함 해당 여부 확인 필요" in txt and ids[5] in txt
              and "종합 안전등급" in txt and not any(rx.search(txt) for rx in AP._OVERALL) and none_made is False, f"{rows[:2]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_pen_api():
    """펜의 Claude API 경로 (11/19): 이 PC 안의 가짜 Messages API 서버로 - 공식 SDK 가 요청 인자(effort·fallbacks·betas·strict
    도구·시스템 캐시)를 받아들이고, 거부된 기록은 is_error 로 돌아가고, 사용량·비용이 맞음. anthropic 이 없으면 건너뜀."""
    import importlib.util
    import json
    import os
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    if importlib.util.find_spec("anthropic") is None:
        print("건너뜀  펜 API 경로 (anthropic 이 설치되지 않음 - pip install anthropic)")
        return
    import agent_pen as AP
    reqs, script = [], []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)).decode("utf-8"))
            reqs.append({"path": self.path, "beta": self.headers.get("anthropic-beta", ""), "body": body})
            data = json.dumps(script.pop(0)).encode("utf-8")
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    def msg(content, stop, u):
        return {"id": "msg", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": content,
                "stop_reason": stop, "stop_sequence": None,
                "usage": dict(zip(("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"), u))}
    tmp = Path(tempfile.mkdtemp(prefix="penapi_"))
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    old = {k: os.environ.get(k) for k in ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY")}
    os.environ["ANTHROPIC_BASE_URL"], os.environ["ANTHROPIC_API_KEY"] = f"http://127.0.0.1:{srv.server_port}", "test-local-mock"
    try:
        (tmp / "c.md").write_text("\n".join([
            "| 행 | 부재 | 결함 | 등급 | 지표 | 하한 | 상한 | 원문 조건 | 출처 | 확인 |", "|---|---|---|---|---|---|---|---|---|---|",
            "| P-CR-c | 교각 | 균열 | c | 최대 균열폭 mm | 0.3 | 1.0 | 0.3 이상 1.0 미만 | 시험 | 원문 |",
            "| P-CR-d | 교각 | 균열 | d | 최대 균열폭 mm | 1.0 |  | 1.0 이상 | 시험 | 원문 |"]), encoding="utf-8")
        crit = AP.load_criteria(tmp / "c.md")
        d = {"id": "HC-P9-SB-NE-C001", "kind": "주요", "defect": "균열", "face": "NE", "length_m": 1.2, "width_mm": 1.5,
             "width_how": "밝기 추정", "photos": 3, "ai": "균열", "human": "yes"}
        graded = AP.grade_defects([d], crit, lambda f: "교각", {})
        ms = AP.member_grades(graded)
        ctx = AP.build_context("HC-P9-SB", {"all": 10, "rules": {"min_length_m": 0.5, "min_width_mm": 0.3, "min_photos": 2},
                                            "removed": []}, graded, crit, ms, 0.58)
        good = {"defect_id": d["id"], "grade": "d", "applied_row": "P-CR-d", "basis_value": 1.5, "status": "잠정",
                "field_checks": ["균열폭 게이지"], "note": ""}
        script += [msg([{"type": "text", "text": "찾음"},
                        {"type": "tool_use", "id": "t1", "name": "lookup_criteria",
                         "input": {"member": "교각", "defect": "균열", "indicator": AP.WIDTH, "value": 1.5}},
                        {"type": "tool_use", "id": "t2", "name": "record_grade", "input": {**good, "status": "확정", "field_checks": []}}],
                       "tool_use", (1200, 300, 4000, 0)),
                   msg([{"type": "tool_use", "id": "t3", "name": "record_grade", "input": good}], "tool_use", (400, 500, 0, 4000)),
                   msg([{"type": "text", "text": "끝"}], "end_turn", (400, 500, 0, 4000))]
        llm = AP.ApiLLM("claude-opus-5-5", "medium")
        log = AP.run_agent(llm, ctx)
    finally:
        srv.shutdown()
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)
    b0 = reqs[0]["body"] if reqs else {}
    tr = [c for c in reqs[1]["body"]["messages"][-1]["content"]] if len(reqs) > 1 else []
    exp = (1200 * 4 + 4000 * 4 * 1.25 + 300 * 20 + 2 * (400 * 4 + 4000 * 0.20 + 500 * 20)) / 1e6
    check("펜 API 경로: SDK 가 effort·fallbacks·betas·strict 도구·시스템 캐시를 그대로 보내고, 거부된 기록은 is_error 로 돌아가고, "
          "고친 기록만 남음, 사용량·비용이 맞음",
          len(reqs) == 3 and b0.get("output_config") == {"effort": "medium"} and b0.get("fallbacks") == "default"
          and "server-side-fallback-2026-07-01" in reqs[0]["beta"] and b0["system"][0].get("cache_control") == {"type": "ephemeral"}
          and all(t.get("strict") for t in b0["tools"]) and [(c["tool_use_id"], c["is_error"]) for c in tr] == [("t1", False), ("t2", True)]
          and list(log["records"]) == [d["id"]] and len(log["rejected"]) == 1 and log["error"] is None
          and abs(llm.usage.get("usd", 0) - exp) < 1e-9, f"요청 {len(reqs)}, 거부 {len(log['rejected'])}, 오류 {log['error']}")


def test_share_kinds():
    """팀 검수 페이지 합치기 (review_share.merge, 11/18 '아님' 종류): 판정은 예전처럼 다수결, 아님으로 합쳐진 사진의 종류는
    '아님'이라 한 사람들의 종류 중 많은 쪽 (같으면 종류 없음), 엉뚱한 값은 거름. 다시 합칠 때는 주인이 이 컴퓨터에서 새로 누른 종류만
    주인 것으로 바뀌고, 합친 뒤 아님인 사진에 종류만 눌러도 주인 표가 됨. 페이지의 주인 판정은 이 컴퓨터 판정보다 우선."""
    import json
    import review_share as RS
    tmp = Path(tempfile.mkdtemp(prefix="sharekind_"))
    d = tmp / "set"
    d.mkdir()

    def jw(o, p):
        p.write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")

    def jr(name):
        return json.loads((d / name).read_text(encoding="utf-8"))

    try:
        jw([{"id": t} for t in "abcde"], d / "tiles.json")
        jw({"a": "no", "b": "no", "c": "yes"}, d / "labels.json")  # 주인 (이 컴퓨터의 검수 화면)
        jw({"a": "joint", "b": "edge"}, d / "labels_kind.json")
        peers = [{"id": "p1", "v": {"a": "no", "b": "no", "c": "no", "d": "no", "e": "no"},
                  "k": {"a": "joint", "b": "other", "c": "edge", "d": "edge", "e": "엉뚱한 값"}},
                 {"id": "p2", "v": {"a": "no", "b": "no", "c": "yes", "d": "no"}, "k": {"a": "edge", "b": "joint", "d": "edge"}}]
        jw(peers, tmp / "r1.json")
        RS.merge(str(d), str(tmp / "r1.json"))
        lab1, kind1 = jr("labels.json"), jr("labels_kind.json")
        # 다시 합치기: 주인이 이 컴퓨터에서 b 종류를 이음으로, (판정 안 했던) e 에 이음을 누름 + 페이지에서 d 를 균열로 판정
        jw({**kind1, "b": "joint", "e": "joint"}, d / "labels_kind.json")
        jw(peers + [{"id": "me", "owner": True, "v": {"d": "yes"}}], tmp / "r2.json")
        RS.merge(str(d), str(tmp / "r2.json"))
        lab2, kind2, own2 = jr("labels.json"), jr("labels_kind.json"), jr("labels_kind_owner.json")
        check("팀 검수 합치기: '아님' 종류는 아님이라 한 사람들 중 많은 쪽, 같으면 없음, 다시 합칠 때 주인이 새로 누른 종류 반영",
              lab1 == {"a": "no", "b": "no", "c": "yes", "d": "no", "e": "no"} and kind1 == {"a": "joint", "d": "edge"}
              and lab2 == lab1 and kind2 == {"a": "joint", "b": "joint", "d": "edge", "e": "joint"}
              and own2 == {"a": "joint", "b": "joint", "e": "joint"} and jr("labels_owner.json").get("e") == "no",
              f"{lab1} / {kind1} / {lab2} / {kind2} / {own2}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_width_rule():
    """여러 사진의 추정 폭을 하나로 (project_to_3d.pick_width, 11/17 교수님 '수직 사진 우선'): all = 모든 사진 중앙값 (예전 med_or_none 과 같음),
    perp = 수직 20° 안 3장 이상이면 그것들, 아니면 가장 수직 + 10° 안, cos = 보는 각 cos 무게 중앙값. None 은 빼고, 다 None 이면 None."""
    import project_to_3d as p3
    w = [0.30, 0.40, None, 0.50, 0.90, 1.00]
    th = [5.0, 15.0, 10.0, 18.0, 60.0, 70.0]
    far = [0.3, 0.6, 0.9]
    check("폭 고르기: all = 예전 중앙값, perp = 수직 20° 안 3장(0.3·0.4·0.5)의 중앙값, 3장 미만이면 가장 수직 +10° 안, cos 는 비스듬한 사진을 가볍게",
          p3.pick_width(w, th, "all") == p3.med_or_none(w) == 0.5
          and p3.pick_width(w, th, "perp") == 0.4
          and abs(p3.pick_width(far, [35.0, 42.0, 70.0], "perp") - 0.45) < 1e-9
          and p3.pick_width(w, th, "cos") < p3.pick_width(w, th, "all")
          and p3.pick_width([None, None], [1.0, 2.0], "perp") is None,
          f"{p3.pick_width(w, th, 'perp')} / {p3.pick_width(far, [35.0, 42.0, 70.0], 'perp')} / {p3.pick_width(w, th, 'cos')}")
    check("보는 각: 면을 정면으로 보면 0°, 45° 로 보면 45°, 법선이 반대로 놓여도 같음",
          abs(p3.view_angle_deg([0, 0, 1], [0, 0, 5], [[0, 0, 0]])) < 1e-3
          and abs(p3.view_angle_deg([0, 0, -1], [3, 0, 3], [[0, 0, 0]]) - 45.0) < 1e-3)


def test_sfm_model_pick():
    """--model3d sfm 의 모델 고르기 (bridgecrack.sfm_base_model / pick_sfm_model, 11/17): 잇기 결과(<모델>_j)를 골라 적어 둔 뒤 다시
    실행해도 sfm_only 에는 잇기 전 모델 이름을 넘기고, 잇기 결과가 없거나 덜 만들어졌으면 잇기 전 모델을 그대로 쓴다."""
    import bridgecrack as bc
    tmp = Path(tempfile.mkdtemp(prefix="sfmpick_"))
    try:
        base, joined = tmp / "hc_x", tmp / "hc_x_j"
        base.mkdir()
        joined.mkdir()
        alone = bc.sfm_base_model(joined) == joined  # 잇기 전 모델이 없으면 이름이 _j 로 끝나도 그대로
        (base / "piece_align.json").write_text("{}", encoding="utf-8")
        check("SfM 모델: 잇기 결과를 골라 둔 뒤에도 sfm_only 에는 잇기 전 모델 이름을 넘김 (잇기 전 모델이 없으면 그대로)",
              alone and bc.sfm_base_model(joined) == base and bc.sfm_base_model(base) == base and bc.sfm_base_model(str(joined)) == base)
        none = bc.pick_sfm_model(base) == base  # 잇기 결과에 piece_align.json 이 없음
        (joined / "piece_align.json").write_text("{}", encoding="utf-8")
        check("SfM 모델: 잇기 결과가 없거나 덜 만들어졌으면(메쉬 없음) 잇기 전 모델을 씀", none and bc.pick_sfm_model(base) == base)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # 모델 고르기 (tools\pick_piece_model.pick): 점수가 뚜렷이 낮은 쪽, 0.01 안에서 같으면 사진이 많은 쪽·덩어리가 적은 쪽, 사진을 5 % 넘게 잃은 후보는 뺌
    sys.path.insert(0, str(HERE / "tools"))
    import pick_piece_model as pk
    fake = {"j": {"model": "j", "photos": 88, "score": 0.512, "pieces": [(44, 1, 1), (44, 1, 1)]},
            "b": {"model": "b", "photos": 89, "score": 0.514, "pieces": [(45, 1, 1), (44, 1, 1)]},
            "one": {"model": "one", "photos": 1254, "score": 0.049, "pieces": [(1254, 0.9, 1.05)]},
            "three": {"model": "three", "photos": 1254, "score": 0.248, "pieces": [(696, 1, 1), (453, 1, 1), (105, 1, 1)]},
            "same1": {"model": "same1", "photos": 100, "score": 0.105, "pieces": [(100, 1, 1)]},
            "same3": {"model": "same3", "photos": 100, "score": 0.100, "pieces": [(40, 1, 1), (30, 1, 1), (30, 1, 1)]},
            "few": {"model": "few", "photos": 80, "score": 0.0, "pieces": [(80, 1, 1)]}}
    real = pk.score
    try:
        pk.score = lambda m: fake.get(m)
        got = [pk.pick(ms)[0]["model"] for ms in (["j", "b"], ["one", "three"], ["three", "one"], ["same3", "same1"], ["few", "same1"], ["없음", "b"])]
        none = pk.pick(["없음"])[0] is None
    finally:
        pk.score = real
    check("SfM 모델 고르기: 점수가 뚜렷이 낮은 쪽, 0.01 안에서 같으면 사진이 많은 쪽·덩어리가 적은 쪽, 사진을 5 % 넘게 잃은 후보와 못 읽는 후보는 뺌",
          got == ["b", "one", "one", "same1", "same1", "b"] and none, str(got))


def _fake_photo(rng, i, elem="E", seq0=0):
    """탐지 결과의 사진 항목 하나를 지어냄 (crack_pipeline 이 쓰는 모양)."""
    cracks = []
    for j in range(int(rng.integers(0, 4))):
        sk = rng.integers(0, 5000, (int(rng.integers(2, 30)), 2)).tolist()
        cracks.append({"id": f"{elem}-C{seq0 + j + 1:04d}", "status": "균열" if j % 2 else "검토필요", "bbox": [1, 2, 30, 40 + j],
                       "skeleton_px": sk, "wcurve": [[1.5, 0.61, 0.9, 12], [3.0, None, None, 0]], "length_px": 123.5, "length_m": 0.5 + j,
                       "width_max_mm": 0.6 + 0.1 * j, "width_avg_mm": 0.4, "width_est_max_mm": None if j == 0 else 0.31,
                       "type": "세로", "angle_deg": 88.0, "conf": 0.7, "dark_ratio": 3.2, "p_crack": 0.9,
                       "note": 'a "따옴표" ] } , \\ 글자'})
    excluded = [{"excluded": "선명도" if i % 2 else "하늘", "bbox": [5, 6, 7, 8], "skeleton_px": [[1, 2], [3, 4]]}] if i % 3 else []
    return {"photo": f"DJI_{i:04d}.JPG", "meta": {"cam_reverse": True, "t": 1.5e9}, "gsd_mm": 0.626, "rotated_180": True,
            "cracks": cracks, "excluded": excluded}


def test_paths():
    """기록된 사진 폴더 찾기 (paths.photo_dir, 11/17): 데이터 폴더가 옮겨졌으면 지금 위치의 같은 하위 폴더, 있는 폴더는 그대로,
    다른 PC 경로도 '데이터' 아래 부분이 같으면 찾음, 어디에도 없으면 적힌 대로."""
    import paths
    tmp = Path(tempfile.mkdtemp(prefix="paths_"))
    keep = paths.DATA, paths.OLD_DATA
    try:
        paths.DATA, paths.OLD_DATA = tmp / "공모전" / "프로그램" / "데이터", tmp / "공모전" / "데이터"
        (paths.DATA / "p2 lane" / "sub").mkdir(parents=True)
        (tmp / "다른곳").mkdir()
        old = paths.OLD_DATA / "p2 lane" / "sub"
        check("사진 폴더 찾기: 옮겨진 데이터 폴더를 따라감 (옛 위치·다른 PC 경로·데이터 폴더 자체), 있는 폴더·없는 폴더·빈 값은 그대로",
              paths.photo_dir(str(old)) == paths.DATA / "p2 lane" / "sub"
              and paths.photo_dir(r"X:\어디\공모전\데이터\p2 lane") == paths.DATA / "p2 lane"
              and paths.photo_dir(str(paths.OLD_DATA)) == paths.DATA and paths.data_dir() == paths.DATA
              and paths.photo_dir(str(tmp / "다른곳")) == tmp / "다른곳"
              and paths.photo_dir(str(paths.OLD_DATA / "없는 폴더")) == paths.OLD_DATA / "없는 폴더"
              and paths.photo_dir("") == "" and paths.photo_dir(None) is None)
    finally:
        paths.DATA, paths.OLD_DATA = keep
        shutil.rmtree(tmp, ignore_errors=True)


def test_cracks_io():
    """탐지 결과를 사진 한 장씩 읽기 (cracks_io, 11/17): 통째로 읽은 것(json.load)과 내용이 같고, 파일을 몇 글자씩 끊어 읽어도 같음.
    중심선은 정수 배열, 가볍게 읽으면 중심선·폭 곡선을 버림, data["photos"] 흉내(for 두 번, [0], len, bool)."""
    import json
    import cracks_io
    rng = np.random.default_rng(3)
    tmp = Path(tempfile.mkdtemp(prefix="cio_"))
    try:
        ok = []
        for n, chunk in ((0, None), (1, 7), (6, 64), (30, 1000), (30, None)):
            ref = {"summary": {"부재코드": "E", "사진폴더": "C:\\사진\\폴더", "중첩": {"a": [1, 2, {"b": "]"}]}},
                   "photos": [_fake_photo(rng, i) for i in range(n)]}
            p = tmp / f"t{n}_{chunk}.json"
            json.dump(ref, open(p, "w", encoding="utf-8"), ensure_ascii=False)
            got = list(cracks_io.iter_photos(p, True, chunk))
            back = json.loads(json.dumps(got, default=cracks_io.to_json, ensure_ascii=False))
            arr = all(isinstance(c["skeleton_px"], np.ndarray) and c["skeleton_px"].dtype == np.int32 for ph in got for c in ph["cracks"])
            light = list(cracks_io.iter_photos(p, False, chunk))
            bare = all("skeleton_px" not in c and "wcurve" not in c for ph in light for c in ph["cracks"] + ph["excluded"])
            d = cracks_io.load(p)
            names = [ph["photo"] for ph in ref["photos"]]
            seq = bool(d["photos"]) == (n > 0) and len(d["photos"]) == n and (n == 0 or d["photos"][0]["photo"] == names[0]) \
                and [ph["photo"] for ph in d["photos"]] == names and [ph["photo"] for ph in d["photos"]] == names
            ok.append(cracks_io.read_summary(p) == ref["summary"] and back == ref["photos"] and arr and bare and seq)
        check("탐지 결과 한 장씩 읽기: json.load 와 같은 내용 (0~30장, 7글자씩 끊어 읽어도), 중심선은 정수 배열, 가볍게 읽기, 목록 흉내",
              all(ok), str(ok))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_set_tools_stream():
    """묶음 만들기 도구가 탐지 결과를 한 장씩 읽기 (cracks_io, 11/19 - runs_full 결과는 0.25~1.37 GB 라 통째로 못 읽음):
    draw_set.pick_tiles 는 통째로 읽던 예전 방식과 같은 타일·같은 난수 차례 (중심선은 고른 사진만 읽고, 모자라 나눠 읽어도 같음),
    loop.py prepare 는 후보 값을 줄여 담아도 다 담은 것과 같은 묶음."""
    import argparse
    import contextlib
    import hashlib
    import io
    import json
    import random
    import crack_pipeline as cp
    import paths
    sys.path.insert(0, str(HERE / "retrain"))
    import draw_set as D
    import loop as L
    rng = np.random.default_rng(11)
    tmp = Path(tempfile.mkdtemp(prefix="setio_"))
    try:
        work, pdir = tmp / "runs" / "E-1", tmp / "사진"
        for d in (work / "결과", work / "2d" / "masks", pdir):
            d.mkdir(parents=True)
        H, W = 700, 800
        photos = []
        for i in range(36):
            gray = i % 6 in (0, 3)  # 회색(콘크리트) 12장, 나머지 초록(수풀) - 근처 타일 찾기가 길어져 중심선을 나눠 읽게 됨
            name = f"P{i:03d}.JPG"
            if i not in (5, 11):  # 두 장은 사진 파일이 없음 (고를 때 뺌)
                img = np.full((H, W, 3), (136, 140, 138) if gray else (40, 160, 60), np.float64)
                cp.imwrite(pdir / name, np.clip(img + rng.normal(0, 4, img.shape), 0, 255).astype(np.uint8), quality=92)
            cracks = []
            for j in range(0 if i % 6 == 3 else int(rng.integers(1, 4))):
                sk = np.cumsum(rng.integers(-3, 4, (int(rng.integers(5, 40)), 2)), 0) + rng.integers(60, 640, 2)
                sk = np.clip(sk, 0, [W - 1, H - 1])
                (x, y), (w, h) = sk.min(0), sk.max(0) - sk.min(0) + 1
                cracks.append({"id": f"E-1-C{i:03d}{j}", "bbox": [int(x), int(y), int(w), int(h)], "skeleton_px": sk.tolist(),
                               "wcurve": [[1.0, 0.5, 0.4, 3]], "length_px": float(rng.choice([60, 90, 150])), "length_m": 0.1 + j,
                               "status": "검토필요", "p_crack": round(float(rng.random()), 3), "type": "세로"})
            excluded = [{"excluded": "검증기(균열 아님)" if i % 2 else "수풀/유색", "bbox": [100, 100, 90, 20],
                         "skeleton_px": [[100, 100], [189, 119]], "length_px": 95.0, "p_crack": 0.2}] if i % 4 == 1 else []
            photos.append({"photo": name, "meta": {"t": i}, "gsd_mm": 0.5 + 0.01 * i, "rotated_180": i % 4 == 0,
                           "cracks": cracks, "excluded": excluded})
            if gray and i % 12 == 0:  # 마스크가 있는 사진도
                m = np.zeros((H, W), np.uint8)
                m[100:300, 100:400] = 255
                cv2.imencode(".png", m)[1].tofile(str(work / "2d" / "masks" / f"P{i:03d}_mask.png"))
        json.dump({"folder": str(pdir)}, open(work / "결과" / "report.json", "w", encoding="utf-8"), ensure_ascii=False)
        json.dump({"summary": {"부재코드": "E-1", "사진폴더": str(pdir)}, "photos": photos},
                  open(work / "2d" / "E-1_cracks.json", "w", encoding="utf-8"), ensure_ascii=False)

        def old_pick(work, n, rnd):  # 11/19 전 draw_set.pick_tiles 그대로 (json.load 로 통째로) - 비교 기준
            elem = work.name
            rep = json.load(open(work / "결과" / "report.json", encoding="utf-8"))
            folder = paths.photo_dir(rep["folder"])
            d2 = json.load(open(work / "2d" / f"{elem}_cracks.json", encoding="utf-8"))
            photos = [ph for ph in d2["photos"] if (folder / ph["photo"]).exists()]
            rnd.shuffle(photos)
            out, want_near = [], n // 2
            for ph in photos:
                if len(out) >= n:
                    break
                img = cp.imread(folder / ph["photo"])
                if ph.get("rotated_180"):
                    img = cv2.rotate(img, cv2.ROTATE_180)
                H, W = img.shape[:2]
                near = sum(t["near"] for t in out) < want_near and ph["cracks"]
                for _ in range(12):
                    if near:
                        sk = np.array(rnd.choice(ph["cracks"])["skeleton_px"])
                        cx, cy = sk[rnd.randrange(len(sk))] + np.array([rnd.randint(-220, 220), rnd.randint(-220, 220)])
                    else:
                        cx, cy = rnd.randint(D.TILE // 2, W - D.TILE // 2), rnd.randint(D.TILE // 2, H - D.TILE // 2)
                    x0, y0 = int(np.clip(cx - D.TILE // 2, 0, W - D.TILE)), int(np.clip(cy - D.TILE // 2, 0, H - D.TILE))
                    tile = img[y0:y0 + D.TILE, x0:x0 + D.TILE]
                    if D.concrete_share(tile) >= 0.9:
                        out.append({"elem": elem, "photo": ph["photo"], "origin": [x0, y0], "gsd_mm": ph.get("gsd_mm", 0.626),
                                    "near": bool(near), "img": tile, "folder": str(folder)})
                        break
            return out

        same, passes, biggest, keep_fn = [], [], 0, D.skeletons
        try:
            for seed in range(4):
                calls = []
                D.skeletons = lambda js, want: (calls.append(len(want)), keep_fn(js, want))[1]  # noqa: E731
                r0, r1 = random.Random(seed), random.Random(seed)
                a, b = old_pick(work, 8, r0), D.pick_tiles(work, 8, r1)
                same.append(len(a) == len(b) > 0 and r0.random() == r1.random() and all(
                    all(x[k] == y[k] for k in ("elem", "photo", "origin", "gsd_mm", "near", "folder"))
                    and np.array_equal(x["img"], y["img"]) for x, y in zip(a, b)))
                passes.append(len(calls))
                biggest = max([biggest] + calls)
        finally:
            D.skeletons = keep_fn
        check("그리기 묶음 고르기: 탐지 결과를 한 장씩 읽어도 통째로 읽던 예전과 같은 타일·같은 난수 차례 (seed 4개)", all(same), str(same))
        check("그리기 묶음 고르기: 중심선은 고른 사진만 (한 번에 12장 이하), 모자라 여러 번 나눠 읽어도 같음",
              max(passes) >= 2 and biggest <= 12, f"중심선 읽은 횟수 {passes}, 한 번에 최대 {biggest}장")

        # loop.py prepare: 후보 값을 줄여 담은 지금 방식 == 다 담은 방식 (중심선·폭 곡선은 원래 안 씀)
        for i in (5, 11):  # prepare 는 (예전에도) 없는 사진을 빼지 않으므로 채워 둠
            cp.imwrite(pdir / f"P{i:03d}.JPG", np.full((H, W, 3), 140, np.uint8), quality=92)
        all_ph =tuple(sorted({k for ph in photos for k in ph} - {"cracks", "excluded"}))
        all_c = tuple(sorted({k for ph in photos for c in ph["cracks"] + ph["excluded"] for k in c} - {"skeleton_px", "wcurve"}))
        keep_keys, keep_data, outs = (L.PREP_PHOTO_KEYS, L.PREP_CAND_KEYS), L.DATA, []
        try:
            for tag, keys in (("줄임", keep_keys), ("다", (all_ph, all_c))):
                L.PREP_PHOTO_KEYS, L.PREP_CAND_KEYS = keys
                L.DATA = tmp / f"data_{tag}"
                L.DATA.mkdir()
                with contextlib.redirect_stdout(io.StringIO()):
                    L.cmd_prepare(argparse.Namespace(result=[str(work)], bridge="HC", photos=None, n=12, name="r1_E-1", seed=0))
                d = L.DATA / "r1_E-1"
                outs.append((json.loads((d / "tiles.json").read_text(encoding="utf-8")),
                             {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in sorted(d.rglob("*")) if p.suffix in (".jpg", ".png")}))
        finally:
            L.PREP_PHOTO_KEYS, L.PREP_CAND_KEYS = keep_keys
            L.DATA = keep_data
        check("검수 묶음 만들기(prepare): 탐지 결과를 한 장씩 읽고 후보 값을 줄여 담아도 다 담은 것과 같은 타일·그림",
              outs[0] == outs[1] and len(outs[0][0]) >= 10 and len(outs[0][1]) == 3 * len(outs[0][0]),
              f"{len(outs[0][0])}장, 그림 {len(outs[0][1])}개")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_detect_partial():
    """탐지 중간 저장·이어서 하기 (crack_pipeline.read_partial·tally·assemble, 11/17): 끊긴 실행의 끝난 사진만 이어받고(쓰다 만 줄은 자름),
    설정이나 사진 차례가 다르면 이어받지 않음. 이어 붙인 결과 JSON 은 통째로 쓴 것과 글자까지 같고, 엑셀 줄도 예전 방식과 같음."""
    import json
    import crack_pipeline as cp
    rng = np.random.default_rng(5)
    tmp = Path(tempfile.mkdtemp(prefix="part_"))
    try:
        recs, seq = [], 0
        for i in range(5):
            recs.append(_fake_photo(rng, i, "E", seq))
            seq += len(recs[-1]["cracks"])
        names = [r["photo"] for r in recs]
        key = {"conf": 0.05, "scales": "640,1280", "model": ["seg.pt", 123]}
        part = tmp / "E_cracks.partial.jsonl"
        lines = [json.dumps({"partial": cp.PART_VERSION, "elem": "E", "key": key}, ensure_ascii=False)] \
            + [json.dumps(r, ensure_ascii=False) for r in recs]
        part.write_bytes(("\n".join(lines[:4]) + "\n" + lines[4][:50]).encode("utf-8"))  # 사진 3장 + 쓰다 만 4번째 줄
        st, why = cp.read_partial(part, key, names, "E")
        n3 = sum(len(r["cracks"]) for r in recs[:3])
        cut = part.read_bytes()
        check("탐지 이어서 하기: 끝난 사진 3장만 이어받고 쓰다 만 줄은 잘라 냄",
              st is not None and st["photos"] == 3 and st["seq"] == n3 and len(st["rows"]) == n3 and cut.endswith(b"\n")
              and cut.count(b"\n") == 4, f"{why} {st and st['photos']}")
        check("탐지 이어서 하기: 설정이 다르면 이어받지 않음", cp.read_partial(part, {**key, "conf": 0.1}, names, "E")[0] is None
              and "conf" in cp.read_partial(part, {**key, "conf": 0.1}, names, "E")[1])
        check("탐지 이어서 하기: 사진 차례가 다르면(사진이 빠짐·끼어듦) 이어받지 않음, 중간 저장이 없으면 처음부터",
              cp.read_partial(part, key, [names[0]] + names[2:], "E")[0] is None and cp.read_partial(part, key, names[:2], "E")[0] is None
              and cp.read_partial(tmp / "없음.jsonl", key, names, "E") == (None, ""))
        # 남은 2장을 붙이고 이어 붙이기 = 통째로 쓴 결과와 글자까지 같음
        with open(part, "a", encoding="utf-8", newline="\n") as f:
            for r in recs[3:]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                cp.tally(st, r, "E")
        summary = {"부재코드": "E", "검출 균열 수": len(st["rows"]), "설명": '따옴표 " 와 한글'}
        cp.assemble(part, tmp / "E_cracks.json", summary)
        whole = tmp / "whole.json"
        with open(whole, "w", encoding="utf-8") as f:
            json.dump({"summary": summary, "photos": recs}, f, ensure_ascii=False)
        check("탐지 중간 저장: 이어 붙인 결과 JSON 이 통째로 쓴 것과 글자까지 같음",
              (tmp / "E_cracks.json").read_bytes() == whole.read_bytes() and not (tmp / "E_cracks.json.tmp").exists())
        old_rows = [{**c, "element": "E", "photo": r["photo"], "gsd_mm": r["gsd_mm"], "bbox_str": ",".join(map(str, c["bbox"]))}
                    for r in recs for c in r["cracks"]]
        cells = lambda rows: [[r.get(k, "") for _, k, _ in cp.COLUMNS] for r in rows]
        removed = {}
        for r in recs:
            for c in r["excluded"]:
                removed[c["excluded"]] = removed.get(c["excluded"], 0) + 1
        check("탐지 중간 저장: 엑셀 줄·균열 수·제외 수·균열 사진 수가 모두 들고 있던 예전 방식과 같음",
              cells(st["rows"]) == cells(old_rows) and st["seq"] == len(old_rows) and dict(st["removed"]) == removed
              and list(st["removed"]) == list(removed) and st["with"] == sum(1 for r in recs if r["cracks"]) and st["photos"] == 5)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_piece_align():
    """덩어리별로 세우기 (piece_align, 11/16): 비행 나누기, 광선 삼각측량(튀는 광선 제외), 태그로 축척·방위 되찾기.
    세운 모델(piece_align.json 이 있는 폴더)은 덩어리가 여럿이어도 odm_check 가 나쁨으로 보지 않고, 태그 없는 덩어리는 주의로 남김."""
    import json
    import math
    import odm_check
    import piece_align as PA
    names = [f"DJI_202607210800{k:02d}_{k:04d}.JPG" for k in range(1, 6)] + [f"DJI_202607210900{k:02d}_{k:04d}.JPG" for k in range(1, 4)]
    fl = PA.flight_ids(names)
    check("덩어리 세우기: 사진 번호가 줄어들면 새 비행", [fl[n] for n in names] == [0] * 5 + [1] * 3, str([fl[n] for n in names]))
    rng = np.random.default_rng(2)
    X0 = np.array([1.0, 2.0, 3.0])
    cams = rng.normal(0, 5, (12, 3)) + [0, 0, 20]
    rays = [(c, (X0 - c) / np.linalg.norm(X0 - c)) for c in cams]
    bad = np.array([0.3, -0.2, 0.9])
    X, used, miss = PA.triangulate(rays + [(cams[0] + [4.0, 0, 0], bad / np.linalg.norm(bad))])
    check("덩어리 세우기: 광선 삼각측량이 튀는 광선 하나를 빼고 점을 되찾음", np.linalg.norm(X - X0) < 1e-6 and used == 12, f"{X} {used}")
    O = rng.normal(0, 3, (5, 3))
    k0, th0 = 0.577, math.radians(-12.0)
    Q = k0 * (O @ PA.rot_z(th0).T) + [100.0, 200.0, 30.0]
    k, th, res = PA.fit_tags(O, Q)
    check("덩어리 세우기: 태그로 축척·방위(연직축 회전)를 되찾음", abs(k - k0) < 1e-9 and abs(th - th0) < 1e-9 and float(res.max()) < 1e-9,
          f"{k:.4f} {math.degrees(th):.2f}")
    # 태그 2개 (11/17, P2 교량): 축척·방위는 풀리지만 남는 것이 없어, 다른 근거의 축척과 5 % 안에서 맞을 때만 씀
    k2, th2, res2 = PA.fit_tags(O[:2], Q[:2])
    yes, why_yes = PA.two_tag_check(4.2725, 4.2845, 3.6592, 1.3)   # QR 무늬 크기와 -0.3 %, 고도는 범위 1.3 m 라 안 봄
    no, why_no = PA.two_tag_check(4.2725, None, 3.6592, 1.3)       # 견줄 근거가 없음
    no2, _ = PA.two_tag_check(4.9, 4.2845, 4.3, 5.0)               # 둘 다 5 % 넘게 다름 (대응이 틀렸을 때)
    check("덩어리 세우기: 태그 2개로도 축척·방위를 풀고, 다른 근거(QR 무늬 크기·고도)와 5 % 안에서 맞을 때만 씀",
          abs(k2 - k0) < 1e-9 and abs(th2 - th0) < 1e-9 and yes and "QR 무늬 크기 기준과 -0.3 %" in why_yes and not no and not no2
          and "없음" in why_no, f"{why_yes} / {why_no[:40]}")
    # 기준 위치 (11/17, P2 교량): 사진 GPS 가 태그 자리와 동떨어지거나 몇 장뿐이면 측량 태그 파일의 가운데를 씀
    tag_ll = (128.593155, 38.071937)
    nan = float("nan")
    r1 = PA.reference_lonlat([60.7856] * 3 + [nan] * 607, [17.9966] * 3 + [nan] * 607, tag_ll, True)   # 엉터리 GPS 3장
    r2 = PA.reference_lonlat([128.5930] * 300 + [nan] * 300, [38.0720] * 300 + [nan] * 300, tag_ll, True)  # 멀쩡한 GPS
    r3 = PA.reference_lonlat([nan] * 10, [nan] * 10, tag_ll, False)                                    # GPS 없음
    r4 = PA.reference_lonlat([127.0] * 300, [37.5] * 300, tag_ll, False)                               # 태그를 안 찾은 다른 곳의 부재
    check("덩어리 세우기: 기준 위치 - 엉터리 사진 GPS 는 버리고 측량 태그 자리로, 멀쩡하면 사진 GPS 중앙값, 태그를 안 찾은 부재는 건드리지 않음",
          r1[:3] == (tag_ll[0], tag_ll[1], True) and r2[:3] == (128.5930, 38.0720, False) and r2[3] is None
          and r3[:3] == (tag_ll[0], tag_ll[1], False) and r4[:3] == (127.0, 37.5, False), f"{r1[3][:50]}")

    def shot(yaw_deg):  # 수평으로 찍은 카메라
        a = math.radians(yaw_deg)
        x, z = np.array([math.cos(a), math.sin(a), 0.0]), np.array([-math.sin(a), math.cos(a), 0.0])
        return {"rotation": cv2.Rodrigues(np.array([x, np.cross(z, x), z]))[0].ravel().tolist(), "translation": [0, 0, 0]}
    # 구간별 축척 (scale_windows, 11/17): 굳은 모델은 모든 창이 1 근처, 뒤쪽 절반이 15 % 작게 붙은 모델은 창마다 다르게 나옴
    n = 400
    nm = [f"DJI_2026072108{k // 60 % 60:02d}{k % 60:02d}_{k:04d}.JPG" for k in range(n)]
    alt = 5 + 5 * np.sin(np.arange(n) / 7.0)
    z_rigid = 2.0 * alt + 100 + rng.normal(0, 0.03, n)
    z_soft = np.where(np.arange(n) < n // 2, z_rigid, 0.85 * 2.0 * alt + 101 + rng.normal(0, 0.03, n))
    sr, sb = PA.scale_windows(nm, z_rigid, alt, np.zeros(n, int)), PA.scale_windows(nm, z_soft, alt, np.zeros(n, int))
    check("덩어리 세우기: 구간별 축척 - 굳은 모델은 모든 창이 ±2 % 안, 절반이 15 % 작게 붙은 모델은 창마다 12 % 넘게 다름",
          sr["ratio_min"] > 0.98 and sr["ratio_max"] < 1.02 and sb["ratio_max"] / sb["ratio_min"] - 1 > 0.12 and sb["windows"][0]["t0"] == "0800",
          f"{sr['ratio_min']:.3f}~{sr['ratio_max']:.3f} / {sb['ratio_min']:.3f}~{sb['ratio_max']:.3f}")
    # 고도계가 흐를 때의 고도 기준 축척 (alt_slope, 11/17 13시): 두 높이를 10분 간격으로 오가며 찍고(오르내릴 때는 30초 동안 사진을 찍음),
    # 고도계가 20분에 1.2 m 흐르면 모든 짝으로 구한 기울기는 크게 틀리고 촬영 시각이 가까운 짝으로 구한 값은 맞아야 함 (S1 에서 생긴 일)
    tt = np.arange(0, 1200, 2.0)                                   # 2초에 한 장, 20분
    phase = (tt % 600) / 600
    true_h = np.where(phase < 0.45, 10.0, np.where(phase < 0.5, 10.0 + (phase - 0.45) / 0.05 * 3.0,
                      np.where(phase < 0.95, 13.0, 13.0 - (phase - 0.95) / 0.05 * 3.0)))
    names_d = [f"DJI_20260722{9 + int(s) // 3600:02d}{int(s) % 3600 // 60:02d}{int(s) % 60:02d}_{k:04d}.JPG" for k, s in enumerate(tt)]
    alt_m = true_h - 10.0 + 1.2 * tt / 1200 + rng.normal(0, 0.02, len(tt))  # 고도계: 상대 고도 + 흐름 + 잡음
    z_m = 2.0 * true_h + rng.normal(0, 0.01, len(tt))                        # 모델 높이 = 2 x 실제 (기울기 2 가 정답)
    ts = [PA._tsec(n) for n in names_d]
    s_loc, n_loc, within = PA.alt_slope(z_m, alt_m, np.zeros(len(tt), int), ts)
    s_all = float(np.median(PA.alt_ratios(z_m, alt_m, np.zeros(len(tt), int), ts)))
    two_fl = np.where(tt < 600, 0, 1)                                         # 비행이 바뀌면(이륙점이 달라 상대 고도가 0.7 m 어긋남) 짝짓지 않음
    alt_2 = alt_m + np.where(two_fl == 1, 0.7, 0.0)
    s_2fl, _, _ = PA.alt_slope(z_m, alt_2, two_fl, ts)
    check("덩어리 세우기: 고도계가 흘러도 촬영 시각이 가까운 짝으로 구한 기울기는 맞음 (모든 짝으로는 5 % 넘게 틀림), 비행이 달라도 같음",
          abs(s_loc / 2.0 - 1) < 0.03 and within == 60 and abs(s_all / 2.0 - 1) > 0.05 and abs(s_2fl / 2.0 - 1) < 0.03,
          f"가까운 짝 {s_loc:.3f} ({n_loc}개, {within}초 안), 모든 짝 {s_all:.3f}, 비행 둘 {s_2fl:.3f} (정답 2)")
    sw_d = PA.scale_windows(names_d, z_m, alt_2, two_fl)
    check("덩어리 세우기: 구간별 축척도 같은 규칙 - 고도계가 흐르고 비행이 바뀌어도 굳은 모델의 창은 ±8 % 안",
          sw_d["ratio_min"] is not None and sw_d["ratio_min"] > 0.92 and sw_d["ratio_max"] < 1.08, f"{sw_d['ratio_min']}~{sw_d['ratio_max']}")
    # 축척 근거 고르기 (pick_scale_source, 11/17): QR 무늬 크기와 고도 기준이 5 % 안에서 맞으면 QR 무늬 크기, 아니면 고도 (그리고 적어 둠)
    a1, a2, a3, a4, a5 = (PA.pick_scale_source(3.3778, 3.2821, 4.3), PA.pick_scale_source(4.2010, 3.2821, 4.3), PA.pick_scale_source(3.66, 4.28, 1.3),
                          PA.pick_scale_source(3.4, None, 4.3), PA.pick_scale_source(None, 4.28, 0.5))
    check("덩어리 세우기: 축척 근거 - QR 무늬 크기와 고도가 5 % 안에서 맞으면 QR 무늬 크기, 크게 다르면 고도(적어 둠), 고도 범위가 좁으면 QR 무늬 크기",
          a1[0] == "size" and "-2.8 %" in a1[1] and a2[0] == "alt" and "쓰지 않음" in a2[1] and a3 == ("size", None) and a4 == ("alt", None)
          and a5 == ("size", None), f"{a1} / {a2[0]}")
    # 관측으로 깎기 (carve, 11/17): 벽(z = 0) 앞 1 m 에 뜬 조각이 있으면, 벽의 점으로 가는 관측 광선을 막으므로 지워져야 하고 벽은 남아야 함
    import open3d as o3d

    def grid(x0, x1, y0, y1, z, step):
        xs, ys = np.arange(x0, x1 + 1e-9, step), np.arange(y0, y1 + 1e-9, step)
        V = np.array([[x, y, z] for y in ys for x in xs])
        nx = len(xs)
        T = [[j * nx + i, j * nx + i + 1, (j + 1) * nx + i] for j in range(len(ys) - 1) for i in range(nx - 1)] \
            + [[j * nx + i + 1, (j + 1) * nx + i + 1, (j + 1) * nx + i] for j in range(len(ys) - 1) for i in range(nx - 1)]
        return V, np.array(T)
    Vw, Tw = grid(-2, 2, -2, 2, 0.0, 0.05)
    Vf, Tf = grid(-0.4, 0.4, -0.4, 0.4, 1.0, 0.05)
    mesh = o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(np.vstack([Vw, Vf])), o3d.utility.Vector3iVector(np.vstack([Tw, Tf + len(Vw)])))
    n_wall = len(Tw)
    cams3 = np.array([[x, y, 4.0] for x in (-1.0, 0.0, 1.0) for y in (-1.0, 0.0, 1.0)])
    wall_pts = np.column_stack([rng.uniform(-1.8, 1.8, 6000), rng.uniform(-1.8, 1.8, 6000), np.zeros(6000)])
    float_pts = np.column_stack([rng.uniform(-0.3, 0.3, 4), rng.uniform(-0.3, 0.3, 4), np.ones(4)])  # 잘못 삼각측량된 점 몇 개
    Pall = np.vstack([wall_pts, float_pts])
    ids = [str(1000 + k) for k in range(len(Pall))]
    obs = {"shots": np.array([f"c{k}" for k in range(len(cams3))] + ["다른덩어리"]), "track": [], "shot": []}
    for k in range(len(Pall)):
        for c in rng.choice(len(cams3), 3, replace=False):
            obs["track"].append(1000 + k)
            obs["shot"].append(int(c))
    obs["track"] += [5, 1000]
    obs["shot"] += [0, len(cams3)]  # 이 덩어리에 없는 점, 다른 덩어리 사진의 관측 -> 빠져야 함
    obs["track"], obs["shot"] = np.array(obs["track"], np.int64), np.array(obs["shot"], np.int32)
    rp, rc = PA.observation_rays(obs, ids, [f"c{k}" for k in range(len(cams3))])
    err0, tri0, _ = PA.ray_errors(mesh, Pall, cams3, rp, rc)
    removed, st = PA.carve(mesh, Pall, cams3, rp, rc, min_piece=50)
    left = np.asarray(mesh.vertices)[np.asarray(mesh.triangles)].mean(1)[:, 2]
    check("덩어리 세우기: 관측 목록에서 이 덩어리의 (점, 카메라) 짝만 고름",
          len(rp) == 3 * len(Pall) and set(rp.tolist()) == set(range(len(Pall))) and rc.max() < len(cams3))
    check("덩어리 세우기: 관측으로 깎기 - 벽 앞에 뜬 조각은 지우고 벽은 남김 (막히던 광선이 없어짐)",
          float(np.mean(err0 < -0.1)) > 0.02 and st["blocked"] == 0.0 and not (left > 0.5).any() and (left < 0.01).sum() >= 0.98 * n_wall
          and removed >= len(Tf), f"막힘 {np.mean(err0 < -0.1) * 100:.1f} % -> {st['blocked'] * 100:.1f} %, 지운 삼각형 {removed} (뜬 조각 {len(Tf)}), 벽 {int((left < 0.01).sum())}/{n_wall}")
    tmp = Path(tempfile.mkdtemp(prefix="pa_"))
    try:
        stood = [{"photos": 8, "scale_from": "측량 태그", "tags": {"Br-7": {}}, "tag_res_cm": [3.0]},
                 {"photos": 4, "scale_from": "드론 상대 고도 x 고도계 눈금 보정 1.033", "tags": {}, "gps_spread_m": 0.6}]
        soft = [{**stood[0], "scale_by_window": {"ratio_min": 0.831, "ratio_max": 1.09,
                                                 "windows": [["0800", "0814", 1.0, 4000], ["0845", "0850", 0.831, 4361], ["0816", "0821", 1.09, 4275]]}}]
        weak = [{**stood[0], "scale_by_window": {**soft[0]["scale_by_window"], "weak": True}}]  # 고도 범위가 좁아 판단 못 하는 덩어리
        for name, pieces in (("bent", None), ("stood", stood), ("soft", soft), ("weak", weak)):
            p = tmp / name
            (p / "opensfm" / "reports").mkdir(parents=True)
            recs = [{"bootstrap": {"decision": "Success", "image_pair": ["a", "b"]},
                     "grow": {"steps": [{"images": [f"i{k}"]} for k in range(n - 2)]}} for n in (8, 4)]
            json.dump({"reconstructions": recs}, open(p / "opensfm" / "reports" / "reconstruction.json", "w"))
            json.dump([{"shots": {f"s{k}": shot(30 * k) for k in range(12)}}], open(p / "opensfm" / "reconstruction.json", "w"))
            if pieces:
                json.dump({"pieces": pieces}, open(p / "piece_align.json", "w", encoding="utf-8"), ensure_ascii=False)
        a, b, c = odm_check.check(tmp / "bent"), odm_check.check(tmp / "stood"), odm_check.check(tmp / "soft")
        check("ODM 모델 점검: 덩어리별로 세운 모델은 덩어리 2개여도 이상 없음, 태그 없는 덩어리는 '덩어리 위치' 주의로 남김",
              not a["ok"] and a["aligned"] is None and not a["cautions"] and b["ok"] and len(b["aligned"]) == 2
              and [c[0] for c in b["cautions"]] == ["덩어리 위치"] and "세운 모델" in b["note"], f"{a['note'][:30]} / {b['note'][:70]}")
        check("ODM 모델 점검: 세운 모델의 덩어리 안 구간별 축척이 5 % 넘게 다르면 '구간별 축척' 주의 (가장 벗어난 구간을 적음)",
              c["ok"] and [k[0] for k in c["cautions"]] == ["구간별 축척"] and "0845~0850 0.83배" in c["cautions"][0][1], str(c["cautions"])[:120])
        w = odm_check.check(tmp / "weak")
        check("ODM 모델 점검: 고도 범위가 좁아 구간별 축척을 판단할 수 없는 덩어리(weak)는 주의로 올리지 않음", w["ok"] and not w["cautions"], str(w["cautions"])[:80])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_tiled_mask_slow():
    import crack_pipeline as cp
    from ultralytics import YOLO
    cur = cp.load_current()
    model = YOLO(cur["model"])
    tiles = sorted((HERE / "retrain" / "data").glob("r*_critical_*/img/*.jpg"))[:4]
    img = np.vstack([np.hstack([cp.imread(tiles[0]), cp.imread(tiles[1])]), np.hstack([cp.imread(tiles[2]), cp.imread(tiles[3])])])
    m, c = cp.tiled_mask(model, img, 640, 128, 640, 0.05, "cpu")
    # 예전 방식: 조각 마스크를 하나씩 CPU 로 옮겨 합침
    H, W = img.shape[:2]
    full = np.zeros((H, W), np.uint8)
    confs = np.zeros((H, W), np.float32)
    xs = list(range(0, max(W - 640, 0) + 1, 512)) + ([W - 640] if (W - 640) % 512 else [])
    ys = list(range(0, max(H - 640, 0) + 1, 512)) + ([H - 640] if (H - 640) % 512 else [])
    boxes = [(x, y) for y in ys for x in xs]
    for i in range(0, len(boxes), 16):  # 같은 묶음 크기(16)로 추론해야 숫자가 똑같이 나옴
        chunk = boxes[i:i + 16]
        res = model.predict([img[y:y + 640, x:x + 640] for x, y in chunk], imgsz=640, conf=0.05, device="cpu",
                            retina_masks=True, verbose=False)
        for (x, y), r in zip(chunk, res):
            if r.masks is None:
                continue
            for mi, ci in zip(r.masks.data.cpu().numpy(), r.boxes.conf.cpu().numpy()):
                sel = mi > 0.5
                full[y:y + 640, x:x + 640][sel] = 1
                reg = confs[y:y + 640, x:x + 640]
                np.maximum(reg, sel * ci, out=reg)
    check("타일 마스크 합치기 = 예전 방식", bool((m == full).all()) and float(np.abs(c - confs).max()) < 1e-6,
          f"마스크 픽셀 {int(m.sum())}")


def _result(lab, a, s):
    """시험 타일 결과(사람 판정, any, sure 0/1 배열) -> loop.evaluate 와 같은 모양의 dict."""
    import loop as L
    y, n = lab == 1, lab == 0
    r = {"recall_any": round(a[y].mean(), 3), "fpr_any": round(a[n].mean(), 3),
         "recall_sure": round(s[y].mean(), 3), "fpr_sure": round(s[n].mean(), 3),
         "hits": "".join(str(4 * int(l) + 2 * int(x) + int(z)) for l, x, z in zip(lab, a, s))}
    r["score"] = L.score(r)
    return r


def test_boot():
    """모델 교체 규칙의 '우연인지 검사' (loop.boot_diff, choose)."""
    sys.path.insert(0, str(HERE / "retrain"))
    import loop as L
    rng = np.random.default_rng(1)
    lab = np.r_[np.ones(130, int), np.zeros(217, int)]
    a = (rng.random(347) < np.where(lab == 1, 0.85, 0.5)).astype(int)
    s = a & (rng.random(347) < 0.4).astype(int)
    base = _result(lab, a, s)
    same = L.boot_diff(base["hits"], base["hits"])
    check("같은 결과끼리는 차이 0, 나을 확률 0", same["d_score"] == 0 and same["p_score"] == 0)
    check("타일 수가 다르면 비교 안 함", L.boot_diff(base["hits"], base["hits"][:-1]) is None)
    b = a.copy()
    b[np.flatnonzero((lab == 0) & (a == 1))[:40]] = 0  # 오탐 40개 줄임: 점수 +0.09
    big = _result(lab, b, s & b)
    v = L.boot_diff(base["hits"], big["hits"])
    check("확실히 나은 조합은 나을 확률 99 % 이상", v["p_score"] >= 0.99 and v["score_lo"] > 0, f"{v['p_score']:.3f}")
    c = a.copy()
    miss, hit = np.flatnonzero((lab == 1) & (a == 0)), np.flatnonzero((lab == 1) & (a == 1))
    c[miss[:10]] = 1
    c[hit[:6]] = 0  # 균열 10개 더 찾고 6개 놓침: 점수 +0.03 이지만 타일 16개가 엇갈림
    noisy = _result(lab, c, s & c)
    w = L.boot_diff(base["hits"], noisy["hits"])
    check("엇갈린 작은 차이는 우연일 수 있음 (나을 확률 95 % 미만)", noisy["score"] > base["score"] + 0.02 and w["p_score"] < 0.95,
          f"점수 차 {noisy['score'] - base['score']:+.3f}, 나을 확률 {w['p_score']:.3f}")
    check("우연일 수 있는 차이로는 바꾸지 않음", L.choose([dict(base), dict(noisy)]) is None)
    pick = L.choose([dict(base), dict(noisy), dict(big)])
    check("확실히 나은 조합으로는 바꿈", pick is not None and pick["hits"] == big["hits"])
    import verifier as V
    names = L.feature_names(np.zeros((1, 256 + len(V.GEOM)), np.float32))  # 교차검증 접힘별 검증기도 같은 이름 목록 (11/15)
    check("검증기 특징 이름: 형상 특징 전부(13개)를 적어 점수 낼 때 열 수가 학습 때와 같음",
          len(names) == 256 + len(V.GEOM) and sum(not f.startswith("emb") for f in names) == len(V.GEOM) == 13,
          f"{sum(not f.startswith('emb') for f in names)}개")


def test_coverage():
    """합성 균열 넓이 (retrain/synth_cracks.coverage): 어느 방향이든 그려진 폭 = 정한 폭."""
    sys.path.insert(0, str(HERE / "retrain"))
    import synth_cracks as S
    worst = 0.0
    for ang in (13, 45):
        th = np.radians(ang)
        pts = np.linspace([100.0, 100.0], [100.0 + 300 * np.cos(th), 100.0 + 300 * np.sin(th)], 151)
        for w in (0.1, 0.5, 2.0):
            cov = S.coverage([(pts, np.full(len(pts), w))], 480, 480)
            worst = max(worst, abs((cov.sum() - np.pi * w * w / 4) / 300 - w))
    check("합성 균열 넓이: 그려진 폭 오차 0.01 px 안", worst <= 0.01, f"최대 {worst:.4f} px")


def test_merge():
    """3D 중복 통합 (project_to_3d.merge_duplicates): 이음선에 닿은 짧은 균열들이 이음선을 통해 하나로 이어지지 않음."""
    import project_to_3d as M

    def seg(p0, p1, photo, dz=0.0):
        p0, p1 = np.array(p0, float), np.array(p1, float)
        n = max(2, int(np.linalg.norm(p1 - p0) / 0.003))
        pts = np.linspace(p0, p1, n) + [0, 0, dz]
        return {"pts3d": pts, "photo": photo, "length_m": float(np.linalg.norm(p1 - p0))}

    dets = [seg([0, 0, 1], [2, 0, 1], "A"), seg([0.5, 0, 1], [2.5, 0, 1], "B", 0.01),      # 0,1 거푸집 이음 (두 사진)
            seg([0.5, 0, 1], [0.5, 0, 1.1], "A"), seg([0.5, 0, 1], [0.5, 0, 1.1], "C", 0.01),  # 2,3 이음에 닿은 짧은 균열 1
            seg([2.5, 0, 1], [2.5, 0, 1.1], "B"), seg([2.5, 0, 1], [2.5, 0, 1.1], "C", 0.01),  # 4,5 이음에 닿은 짧은 균열 2
            seg([1.4, 0, 1], [1.5, 0, 1], "D", 0.005)]                                         # 6 이음의 일부만 찍힌 조각
    as_set = lambda gs: sorted(sorted(g) for g in gs)  # noqa: E731
    new = as_set(M.merge_duplicates(dets, 0.03, 0.5))  # 지금 기본값 (project_to_3d --merge-*)
    old = as_set(M.merge_duplicates(dets, 0.05, 0.3, max_angle=90, min_mutual=0, attach=0, dedup=0))
    check("3D 통합: 같은 균열은 사진이 달라도 묶음, 이음에 닿은 균열은 따로", new == [[0, 1, 6], [2, 3], [4, 5]], str(new))
    check("3D 통합: 예전 방식이면 이음을 통해 모두 이어짐 (고친 문제 재현)", old == [[0, 1, 2, 3, 4, 5, 6]], str(old))
    # 겹침 세기 (11/17: 짝을 배열로 담고, 이웃을 배열로 바로 받아 스레드로 나눠 셈): 스레드 수·긴 검출을 나눠 찾는 크기와 무관하게 같은 배열
    a = M.overlap_fractions(dets, [0.03, 0.05], 30.0, threads=1, chunk=10 ** 6)
    b = M.overlap_fractions(dets, [0.03, 0.05], 30.0, threads=3, chunk=7)
    eq = all(x[q].dtype == y[q].dtype and np.array_equal(x[q], y[q]) for x, y in zip(a, b) for q in range(3))
    check("3D 통합: 겹침 세기가 스레드 수·점 나누는 크기와 상관없이 같음", eq and len(a[0][1]) > 0,
          f"짝 {len(a[0][1])} + {len(a[1][1])}개")
    # 모든 점 짝을 직접 견준 값과 같은지 (KD 트리 없이): i 의 점 중 '다른 사진 검출 j 의 점이 3 cm 안에 같은 방향으로 있는' 점의 비율
    pts = np.vstack([d["pts3d"] for d in dets])
    own = np.concatenate([np.full(len(d["pts3d"]), i) for i, d in enumerate(dets)])
    tan = np.vstack([M.local_dirs(d["pts3d"]) for d in dets])
    near = np.linalg.norm(pts[:, None] - pts[None], axis=2) <= 0.03
    cosd = np.abs(tan @ tan.T)
    near &= np.isnan(cosd) | (cosd >= np.cos(np.radians(30.0)))
    brute = {}
    for i in range(len(dets)):
        for j in range(len(dets)):
            if dets[i]["photo"] != dets[j]["photo"]:
                f = near[np.ix_(own == i, own == j)].any(1).mean()
                if f > 0:
                    brute[(i, j)] = float(f)
    rowptr, cols, vals = a[0]
    got = {(i, int(c)): float(v) for i in range(len(dets))
           for c, v in zip(cols[rowptr[i]:rowptr[i + 1]], vals[rowptr[i]:rowptr[i + 1]])}
    # 3D 투영: 검출 하나의 광선이 닿은 깊이 가운데 다른 면(메쉬 구멍 뒤·배경)에 닿은 점은 뺀다 (11/17)
    t = np.array([4.00, 4.01, 4.02, 9.50, 9.60, 4.03, 4.04, np.inf, 4.05])
    hit = np.isfinite(t)
    slope = np.linspace(4.0, 6.0, 200)  # 비스듬히 본 한 면: 깊이가 이어져 변함 -> 모두 남아야 함
    check("3D 투영: 깊이가 튄 점(다른 면)은 빼고 점이 많은 쪽 면만, 비스듬한 한 면은 그대로",
          M.same_surface(t, hit, 0.15).tolist() == [True, True, True, False, False, True, True, False, True]
          and M.same_surface(t, hit, 0).tolist() == hit.tolist()
          and bool(M.same_surface(slope, np.ones(200, bool), 0.15).all()),
          f"남긴 점 {int(M.same_surface(t, hit, 0.15).sum())}/{int(hit.sum())}")
    check("3D 통합: 겹침 비율이 모든 점 짝을 직접 견준 값과 같음",
          got.keys() == brute.keys() and all(abs(got[k] - brute[k]) < 1e-12 for k in got), f"짝 {len(got)}개 (직접 견준 것 {len(brute)}개)")


def test_obs_check():
    """사진이 실제로 본 SfM 점으로 메쉬 구멍 확인 (project_to_3d.check_with_obs, 11/17): 면 한가운데의 구멍으로 빠진 검출만 점들의 평면에
    다시 놓고, 비스듬한 면·면 끝 너머·먼 배경은 그대로 둔다. 합성: 카메라 앞 평면 위에 관측 점을 뿌리고 세로 검출선 하나."""
    import project_to_3d as M
    from scipy.spatial import cKDTree
    S = M.Shot({"rotation": [0, 0, 0], "translation": [0, 0, 0], "camera": "c"},
               {"projection_type": "brown", "width": 8000, "height": 6000, "focal_x": 1.0, "focal_y": 1.0})
    rng = np.random.default_rng(0)

    def plane_pts(normal, d0, n=400, xmax=7000):
        nrm = np.array(normal, float) / np.linalg.norm(normal)
        opx = np.column_stack([rng.uniform(1000, xmax, n), rng.uniform(1000, 5000, n)])
        return nrm, opx, (d0 * nrm[2]) / (S.rays(opx) @ nrm)

    def line(x):
        return np.column_stack([np.full(120, float(x)), np.linspace(2000, 4000, 120)])

    px, ok = line(4000), np.ones(120, bool)
    miss = np.full(120, np.inf)
    hole, same, nohit = [], [], []
    for normal in ((0, 0, 1), (0.4, 0.1, 1), (-0.3, 0.5, 1)):
        nrm, opx, odep = plane_pts(normal, 5.0)
        tt = (5.0 * nrm[2]) / (S.rays(px) @ nrm)
        tree = cKDTree(opx)
        k, r = M.check_with_obs(S, px, tt + 1.0, ok, opx, odep, tree)  # 메쉬에 닿은 곳이 1 m 뒤
        hole.append(k == "구멍" and r["valid"].mean() > 0.9 and float(np.abs(r["t"][r["valid"]] - tt[r["valid"]]).max()) < 1e-3)
        k, r = M.check_with_obs(S, px, tt + 0.2, ok, opx, odep, tree)
        same.append(k == "맞음" and r is None)
        k, r = M.check_with_obs(S, px, miss, ~ok, opx, odep, tree)  # 메쉬에 안 닿음
        nohit.append(k == "안닿음" and float(np.abs(r["t"][r["valid"]] - tt[r["valid"]]).max()) < 1e-3)
    check("3D 투영: 메쉬 구멍으로 빠진 검출은 사진이 본 점들의 평면에 다시 놓음 (자리 오차 1 mm 안)", all(hole))
    check("3D 투영: 메쉬에 닿은 곳이 점들의 평면과 맞으면(20 cm 차) 그대로", all(same))
    check("3D 투영: 메쉬에 안 닿았어도 점들이 둘러싼 곳이면 그 평면에 놓음", all(nohit))
    nrm, opx, odep = plane_pts((0, 0, 1), 5.0, xmax=3950)  # 점이 검출의 왼쪽에만: 앞쪽 면의 끝 너머
    k4 = M.check_with_obs(S, px, np.full(120, 6.0), ok, opx, odep, cKDTree(opx))
    k5 = M.check_with_obs(S, px, miss, ~ok, opx, odep, cKDTree(opx))
    nrm, opx, odep = plane_pts((0, 0, 1), 15.0)  # 근처 점이 12 m 보다 먼 배경
    k6 = M.check_with_obs(S, px, miss, ~ok, opx, odep, cKDTree(opx))
    far = np.column_stack([rng.uniform(0, 500, 50), rng.uniform(0, 500, 50)])  # 근처에 점이 없음
    k7 = M.check_with_obs(S, px, np.full(120, 6.0), ok, far, np.full(50, 5.0), cKDTree(far))
    check("3D 투영: 점이 한쪽에만 있거나(면 끝 너머) 먼 배경이거나 근처에 점이 없으면 다시 놓지 않음",
          (k4, k5, k6, k7) == (("경계", None), ("배경", None), ("배경", None), (None, None)), f"{k4[0]}, {k5[0]}, {k6[0]}, {k7[0]}")
    nrm, opx, odep = plane_pts((-2.5, 0, 1), 5.0, n=600, xmax=5100)  # 아주 비스듬한 면: 검출 옆의 점들은 0.3 m 넘게 앞
    px2 = line(5200)
    tt2 = (5.0 * nrm[2]) / (S.rays(px2) @ nrm)
    near = M.nearest_obs(cKDTree(opx), px2, 400, 15)
    k8 = M.check_with_obs(S, px2, tt2 + 0.02, ok, opx, odep, cKDTree(opx))
    check("3D 투영: 비스듬한 면에서 옆 점들이 0.3 m 넘게 앞에 있어도 그 평면과 맞으면 그대로",
          k8 == ("맞음", None) and float(np.mean(odep[near] < np.median(tt2) - 0.3)) >= 0.75,
          f"가까운 점 {np.median(odep[near]):.2f} m, 검출 {np.median(tt2):.2f} m")
    ring = np.column_stack([np.cos(np.arange(8) * np.pi / 4), np.sin(np.arange(8) * np.pi / 4)]) * 100
    check("3D 투영: 둘러싸였는지 - 사방에 점이면 1, 반쪽에만 있으면 0",
          M.surrounded(np.zeros((1, 2)), ring, 400) == 1.0 and M.surrounded(np.zeros((1, 2)), ring[ring[:, 0] > 1], 400) == 0.0)
    # 덩어리가 여럿인 모델 (piece_scenes, 11/17): 덩어리 0 의 면은 5 m 앞, 어긋나게 놓인 덩어리 1 의 면이 3 m 앞에서 가림 -> 사진은 자기 덩어리 면에 닿아야 함
    import open3d as o3d

    def quad(z):
        return o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(np.array([[-5, -5, z], [5, -5, z], [5, 5, z], [-5, 5, z]], float)),
                                         o3d.utility.Vector3iVector(np.array([[0, 1, 2], [0, 2, 3]])))
    both = quad(5.0)
    both += quad(3.0)
    both.compute_triangle_normals()
    tn = np.asarray(both.triangle_normals)
    two = [{"piece": 0, "mesh": {"triangles": 2}}, {"piece": 1, "mesh": {"triangles": 2}}]
    sc = M.piece_scenes(both, tn, two)
    ray = o3d.core.Tensor(np.array([[0, 0, 0, 0, 0, 1]], np.float32))
    all_sc = o3d.t.geometry.RaycastingScene()
    all_sc.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(both))
    hit = [float(s.cast_rays(ray)["t_hit"].numpy()[0]) for s in (all_sc, sc[0][0], sc[1][0])] if len(sc) == 2 else []
    check("3D 투영: 덩어리가 여럿인 모델은 사진마다 자기 덩어리의 메쉬에만 쏨 (한 덩어리·삼각형 수가 안 맞으면 합친 메쉬 그대로)",
          hit == [3.0, 5.0, 3.0] and len(sc[0][1]) == 2 and M.piece_scenes(both, tn, two[:1]) == {}
          and M.piece_scenes(both, tn, [{"piece": 0, "mesh": {"triangles": 3}}, two[1]]) == {}, f"닿은 거리 {hit}")


def test_draw_merge():
    """그리기 합치기 다수결 (팀검수/판정_합치기.merge_draw, 11/15): 둘 다 그림 -> 균열, 둘 다 없음 -> 아님, 갈림 -> 학습 제외."""
    import importlib.util
    import json
    spec = importlib.util.spec_from_file_location("draw_merge", HERE / "팀검수" / "판정_합치기.py")
    M = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(M)
    tmp = Path(tempfile.mkdtemp(prefix="draw_"))
    try:
        M.DATA = tmp
        s = "r1_draw_E"
        (tmp / s).mkdir()
        json.dump([{"id": f"t{i}"} for i in range(4)], open(tmp / s / "tiles.json", "w"))
        line = lambda: [{"w": 3, "pts": [[10, 10], [100, 100]]}]  # noqa: E731
        a = {"pack": s, "reviewer": "A", "strokes": {f"{s}/t0": line(), f"{s}/t1": line()}, "none": [f"{s}/t2", f"{s}/t3"]}
        b = {"pack": s, "reviewer": "B", "strokes": {f"{s}/t0": line()}, "none": [f"{s}/t1", f"{s}/t2"]}
        M.merge_draw(s, [a, b], [])
        lab = json.load(open(tmp / s / "labels.json", encoding="utf-8"))
        m1 = cv2.imdecode(np.fromfile(str(tmp / s / "mask" / "t1.png"), np.uint8), 0)
        check("그리기 합치기: 둘 다 그림 균열·둘 다 없음 아님·갈림은 학습 제외(마스크 비움)",
              lab == {"t0": "yes", "t1": "skip", "t2": "no", "t3": "no"} and not m1.any(), str(lab))
        # 팀장 최종 결정 (같은 수인 타일에만): 그리기는 '균열'이면 그어진 선을 정답으로, 다수결 묶음은 같은 수만 바꿈
        M.HERE = tmp  # 합치기_기록.txt 를 임시 폴더에
        s2 = "r2_critical_E"
        (tmp / s2).mkdir()
        json.dump({"vote": "majority"}, open(tmp / s2 / "set.json", "w"))
        json.dump([{"id": "t0"}, {"id": "t1"}], open(tmp / s2 / "tiles.json", "w"))
        json.dump({"t0": {"A": "yes", "B": "no"}, "t1": {"A": "yes", "B": "yes"}}, open(tmp / s2 / "votes.json", "w"))
        json.dump({"draw": True}, open(tmp / s / "set.json", "w"))
        fin = tmp / "final.json"
        json.dump({"pack": "최종결정", "kind": "final_decision", "reviewer": "K",
                   "labels": {f"{s}/t1": "yes", f"{s2}/t0": "no", f"{s2}/t1": "no"}}, open(fin, "w", encoding="utf-8"))
        M.main([str(fin)])
        lab = json.load(open(tmp / s / "labels.json", encoding="utf-8"))
        lab2 = json.load(open(tmp / s2 / "labels.json", encoding="utf-8"))
        m1 = cv2.imdecode(np.fromfile(str(tmp / s / "mask" / "t1.png"), np.uint8), 0)
        check("팀장 최종 결정: 같은 수인 타일만 결정대로 (그리기 선 살림), 다수결이 난 타일은 그대로",
              lab["t1"] == "yes" and m1.any() and lab2 == {"t0": "no", "t1": "yes"}, f"{lab['t1']}, {lab2}")
        # 모르겠음 다시 보기 (skip_recheck): 지금 모르겠음인 타일만 새 판정, 이미 정해진 타일은 그대로, 다수결 묶음은 한 표
        s3 = "r3_E"
        (tmp / s3).mkdir()
        json.dump([{"id": f"t{i}"} for i in range(4)], open(tmp / s3 / "tiles.json", "w"))
        json.dump({"t0": "skip", "t1": "yes", "t2": "skip", "t3": "skip"}, open(tmp / s3 / "labels.json", "w"))
        json.dump({"t0": "A", "t1": "A", "t2": "K"}, open(tmp / s3 / "reviewers.json", "w", encoding="utf-8"))
        json.dump({"t0": {"A": "yes", "B": "no", "K": "skip"}, "t1": {"A": "yes", "B": "yes"}},
                  open(tmp / s2 / "votes.json", "w", encoding="utf-8"))
        json.dump({}, open(tmp / s2 / "final.json", "w"))
        json.dump({"t0": "skip", "t1": "yes"}, open(tmp / s2 / "labels.json", "w"))
        rc = tmp / "recheck.json"
        json.dump({"pack": "모르겠음_다시보기", "kind": "skip_recheck", "reviewer": "K", "saved": "2026-11-15",
                   "labels": {f"{s3}/t0": "no", f"{s3}/t1": "no", f"{s3}/t2": "yes", f"{s3}/t3": "skip", f"{s2}/t0": "yes"}},
                  open(rc, "w", encoding="utf-8"))
        M.main([str(rc)])
        lab3 = json.load(open(tmp / s3 / "labels.json", encoding="utf-8"))
        who3 = json.load(open(tmp / s3 / "reviewers.json", encoding="utf-8"))
        rec3 = json.load(open(tmp / s3 / "recheck.json", encoding="utf-8"))
        lab2 = json.load(open(tmp / s2 / "labels.json", encoding="utf-8"))
        check("모르겠음 다시 보기: 모르겠음만 새 판정 (정해진 타일·새 모르겠음은 그대로), 다수결 묶음은 한 표로 다시 다수결",
              lab3 == {"t0": "no", "t1": "yes", "t2": "yes", "t3": "skip"} and who3["t0"] == "A(모르겠음), K"
              and who3["t2"] == "K" and sorted(rec3) == ["t0", "t2", "t3"] and lab2 == {"t0": "yes", "t1": "yes"},
              f"{lab3}, {who3}, {sorted(rec3)}, {lab2}")
        # 잠근 묶음 (set.json locked): 잠근 사람(K) 파일만 들어가고 다른 사람(B) 판정 파일은 건너뜀
        json.dump({"vote": "majority", "locked": {"by": "K", "at": "2026-11-15"}},
                  open(tmp / s2 / "set.json", "w", encoding="utf-8"))
        b2, k2 = tmp / "b2.json", tmp / "k2.json"
        json.dump({"pack": s2, "reviewer": "B", "labels": {f"{s2}/t1": "no"}}, open(b2, "w", encoding="utf-8"))
        json.dump({"pack": s2, "reviewer": "K", "labels": {f"{s2}/t0": "no"}}, open(k2, "w", encoding="utf-8"))
        M.main([str(b2)])
        lab_b = json.load(open(tmp / s2 / "labels.json", encoding="utf-8"))
        M.main([str(k2)])
        lab_k = json.load(open(tmp / s2 / "labels.json", encoding="utf-8"))
        check("잠근 묶음: 다른 사람 판정 파일은 건너뛰고 잠근 사람 파일만 반영",
              lab_b == {"t0": "yes", "t1": "yes"} and lab_k == {"t0": "no", "t1": "yes"}, f"{lab_b}, {lab_k}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_review_order():
    """검수 묶음 차례 (critical.review_order, 11/15): 묶음 번호 순. 옛 묶음 labels.json 을 나중에 고쳐도(최종 결정·다시 보기
    합치기) 그 묶음이 '나중 검수'가 되지 않음 - 예전 수정 시각 순에서는 r3 의 옛 판정이 r6·r7 의 판정을 덮었다."""
    import os
    import critical as C
    tmp = Path(tempfile.mkdtemp(prefix="order_"))
    try:
        names = ["r12_critical_E", "r3_critical_E", "r7_critical_recheck_E", "x_critical_E"]
        for i, n in enumerate(["r3_critical_E", "r12_critical_E", "r7_critical_recheck_E", "x_critical_E"]):
            (tmp / n).mkdir()
            (tmp / n / "labels.json").write_text("{}", encoding="utf-8")
            t = 1_700_000_000 + (100 if n.startswith("r3_") else i)  # r3 을 가장 나중에 고친 것처럼
            os.utime(tmp / n / "labels.json", (t, t))
        got = [d.name for d in C.review_order([tmp / n for n in names])]
        check("검수 묶음 차례: 묶음 번호 순 (r3 < r7 < r12, 번호 없으면 맨 뒤), 파일 수정 시각과 무관",
              got == ["r3_critical_E", "r7_critical_recheck_E", "r12_critical_E", "x_critical_E"], str(got))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_review():
    """주요 균열 검수 묶음 (critical_review.py): 그 균열 자신의 픽셀만 테두리, 타일 가운데는 균열 위, 전체 보기 그림,
    판정을 기다리는 묶음에 이미 든 균열은 다시 묻지 않음."""
    import json
    import critical_review as CR
    from crack_pipeline import measure
    rng = np.random.default_rng(3)
    H, W = 1600, 2200
    mask = np.zeros((H, W), np.uint8)
    cv2.line(mask, (100, 100), (700, 700), 1, 5)        # A: 대각선 균열, 가운데 끊김 (검출 때 닫기로 하나가 됨)
    mask[398:404, 398:404] = 0
    cv2.line(mask, (520, 150), (680, 150), 1, 5)        # B: A 의 검출 상자 안에 있지만 A 와 떨어진 다른 균열
    cv2.line(mask, (1000, 200), (1000, 1500), 1, 5)     # C: 타일(640 px)보다 긴 세로 균열
    cv2.line(mask, (1200, 500), (1500, 500), 1, 5)      # D: L 자 균열 (상자 가운데가 빈 곳)
    cv2.line(mask, (1500, 500), (1500, 800), 1, 5)
    gray = np.clip(150 + rng.normal(0, 3, (H, W)) - 80 * mask, 0, 255).astype(np.uint8)
    dets = measure(mask, mask.astype(np.float32), gray, 0.6, 20, 25, 15, 8, 1.5)
    same = [int(CR.own_pixels(mask > 0, c).sum()) == c["area_px"] for c in dets]
    check("검수 테두리: 검출 때 픽셀을 그대로 되찾음 (area_px)", len(dets) == 4 and all(same), f"검출 {len(dets)}개, 같음 {sum(same)}")
    a = next(c for c in dets if c["bbox"][0] < 150)
    x, y, bw, bh = a["bbox"]
    own = CR.own_pixels(mask > 0, a)
    check("검수 테두리: 상자 안의 다른 균열은 빼고 끊긴 조각은 포함", not own[140:160, 520:680].any() and own[380:395, 380:395].any()
          and own[410:425, 410:425].any() and mask[y:y + bh, x:x + bw].sum() > own.sum())
    d = next(c for c in dets if c["bbox"][0] > 1100)
    X0, Y0 = CR.tile_origin(d, H, W)
    cx, cy = X0 + CR.TILE // 2, Y0 + CR.TILE // 2
    check("타일 가운데는 균열 위 (L 자 균열)", min(np.hypot(*(np.array(d["skeleton_px"]) - (cx, cy)).T)) <= 1.5, f"가운데 {cx},{cy}")
    c = next(c for c in dets if 900 < c["bbox"][0] < 1100)
    own = CR.own_pixels(mask > 0, c)
    X0, Y0 = CR.tile_origin(c, H, W)
    seen = own[Y0:Y0 + CR.TILE, X0:X0 + CR.TILE].sum() / own.sum()
    v = CR.context_view(np.dstack([gray] * 3), own, (X0, Y0))
    red = (v[..., 2] == 255) & (v[..., 0] == 30)
    sky = (v[..., 0] == 255) & (v[..., 1] == 200) & (v[..., 2] == 0)
    check("전체 보기: 긴 균열은 일부만 보임 -> 전체 그림에 테두리와 조각 자리", seen < 0.6 and v.shape == (640, 640, 3)
          and red.sum() > 500 and sky.sum() > 300, f"보이는 비율 {seen:.2f}")

    # 판정 기다리는 묶음: labels.json 이 없는 타일이 가리키는 균열만 (판정이 있는 묶음의 타일은 상관없음)
    tmp = Path(tempfile.mkdtemp(prefix="pending_"))
    try:
        work, data = tmp / "E", tmp / "data"
        (work / "2d").mkdir(parents=True)
        line = lambda x0, y0, x1: [[float(xx), float(y0)] for xx in range(x0, x1 + 1)]  # noqa: E731
        json.dump({"photos": [{"photo": "A.JPG", "cracks": [{"id": f"2D-{k}", "skeleton_px": line(100, 100 * k, 300)} for k in (1, 2, 3)]}]},
                  open(work / "2d" / "E_cracks.json", "w", encoding="utf-8"))
        cracks = [{"id": f"E-C00{k}", "src_id": f"2D-{k}", "photo": "A.JPG", "length_m": 0.2, "members": [["A.JPG", f"2D-{k}"]]}
                  for k in (1, 2, 3)]
        for name, tl, lab in (("r1_critical_E", [("t0000", 1)], {"t0000": "yes"}), ("r2_critical_E", [("t0000", 2), ("t0001", 3)], {"t0001": "no"})):
            (data / name).mkdir(parents=True)
            json.dump([{"id": t, "elem": "E", "crack_3d": "OLD", "photo": "A.JPG"} for t, k in tl], open(data / name / "tiles.json", "w"))
            json.dump({t: {"photo": "A.JPG", "skel": line(100, 100 * k, 300)} for t, k in tl}, open(data / name / "geom.json", "w"))
            json.dump(lab, open(data / name / "labels.json", "w"))
        p = CR.pending("E", cracks, work, data)
        check("판정 기다리는 묶음에 든 균열만 다시 묻지 않음", p == {"E-C002": ["r2_critical_E/t0000"]}, str(p))
        # 새 묶음 번호: 묶음을 보관(retrain/보관)으로 옮겨 폴더 수가 줄어도 남은 묶음 번호와 겹치지 않게 (11/11, r10 보관)
        sys.path.insert(0, str(HERE / "retrain"))
        import loop as L
        n0 = L.next_round(data)
        (tmp / "보관" / "r5_critical_E_옛것").mkdir(parents=True)
        shutil.move(str(data / "r1_critical_E"), str(tmp / "보관" / "r1_critical_E_옛것"))
        check("새 묶음 번호 = 있는 묶음·보관한 묶음 번호 중 가장 큰 것 + 1", n0 == 3 and L.next_round(data) == 6,
              f"{n0}, {L.next_round(data)}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_split():
    """2D 그물 나누기 (crack_split.py, crack_pipeline.measure split): 갈림점에서 곧게 이어지는 선끼리 한 조각,
    잔가지·꺾임·짧은 곁가지는 나누지 않음, 나눈 조각은 검수 타일에 보였던 것만 판정을 이어받음."""
    import json
    import crack_split as S
    import critical
    from crack_pipeline import measure
    from skimage.morphology import skeletonize

    def shape(lines, n=600, w=7):
        m = np.zeros((n, n), np.uint8)
        for a, b in lines:
            cv2.line(m, a, b, 1, w)
        return m

    cases = {"직선": ([((50, 300), (550, 300))], 1),
             "십자": ([((50, 300), (550, 300)), ((300, 50), (300, 550))], 2),
             "T 자 (이음선 + 균열)": ([((50, 200), (550, 200)), ((300, 200), (300, 550))], 2),
             "이음선 + 세로 균열 3개": ([((30, 100), (570, 100)), ((150, 100), (150, 500)), ((300, 100), (310, 450)),
                                    ((450, 100), (440, 550))], 4),
             "L 자 꺾임은 그대로": ([((100, 100), (100, 500)), ((100, 500), (500, 500))], 1),
             "잔가지(12 px)는 지움": ([((50, 300), (550, 300)), ((300, 300), (300, 288))], 1),
             "엇갈린 교차(5 px)는 한 교차": ([((50, 300), (550, 300)), ((300, 50), (300, 296)), ((305, 304), (305, 550))], 2),
             "짧은 곁가지(40 px)는 붙임": ([((50, 300), (550, 300)), ((300, 300), (300, 340))], 1)}
    for name, (lines, k) in cases.items():
        lab, K = S.split_skeleton(skeletonize(shape(lines) > 0), 60)
        check(f"그물 나누기: {name} -> {k}조각", K == k, f"{K}조각")
    # 측정: 나눠도 길이 합은 그대로, 조각마다 나눈 덩어리 상자
    m = shape(cases["이음선 + 세로 균열 3개"][0])
    gray = np.clip(150 + np.random.default_rng(0).normal(0, 3, m.shape) - 80 * m, 0, 255).astype(np.uint8)
    one = measure(m, m.astype(np.float32), gray, 0.6, 20, 25, 15, 8, 1.5, split=False)
    parts = measure(m, m.astype(np.float32), gray, 0.6, 20, 25, 15, 8, 1.5, split=True)
    L1, L2 = sum(c["length_px"] for c in one), sum(c["length_px"] for c in parts)
    check("그물 나누기: 측정 4조각, 길이 합 1 % 안, 나눈 덩어리 표시", len(one) == 1 and len(parts) == 4 and abs(L2 - L1) <= 0.01 * L1
          and all(c["split_from"] == one[0]["bbox"] for c in parts), f"{len(parts)}조각, {L1:.0f} -> {L2:.0f} px")
    import critical_review as CR
    same = [int(CR.own_pixels(m > 0, c, min_len_px=20).sum()) == c["area_px"] for c in parts]
    check("검수 테두리: 나눈 조각도 검출 때 픽셀을 그대로 되찾음", all(same), f"{sum(same)}/{len(parts)}")

    # 판정 이어받기: 그물을 한 덩어리로 '아님' 판정 (타일엔 가로 이음선만 보임) -> 나눈 뒤 타일 밖 세로 균열은 안 받음
    work = Path(tempfile.mkdtemp(prefix="vis_"))
    try:
        (work / "2d").mkdir()
        hline = [[float(x), 100.0] for x in range(0, 601, 2)]     # 이음선 (타일 안)
        vline = [[300.0, float(y)] for y in range(800, 1401, 2)]  # 세로 균열 (타일 밖)
        old = {"photo": "A.JPG", "skel": hline + vline}
        tile = {"crack_3d": "OLD", "origin": [0, 0]}
        for split in (True, False):
            extra = {"split_from": [0, 0, 600, 1400]} if split else {}
            json.dump({"photos": [{"photo": "A.JPG", "cracks": [{"id": "2D-1", "skeleton_px": hline, **extra},
                                                                 {"id": "2D-2", "skeleton_px": vline, **extra}]}]},
                      open(work / "2d" / "E_cracks.json", "w", encoding="utf-8"))
            cr = [{"id": f"E-C00{k}", "src_id": f"2D-{k}", "photo": "A.JPG", "length_m": 0.4, "members": [["A.JPG", f"2D-{k}"]]}
                  for k in (1, 2)]
            got = critical._Target("E", cr, work).match(tile, old, "no")
            if split:
                check("이어받기: 나눈 조각은 검수 타일에 보였던 것만", got == (["E-C001"], "같은 사진 위치"), str(got))
                whole = critical._Target("E", cr, work).match({**tile, "whole": True}, old, "no")
                check("이어받기: 전체 보기로 판정한 다시 보기 타일(whole, 11/19)은 타일 밖 조각까지 옛 선 전체에",
                      whole == (["E-C001", "E-C002"], "같은 사진 위치"), str(whole))
            else:
                check("이어받기: 나누지 않은 검출은 예전 규칙 그대로 (옛 선 위면 모두)", got == (["E-C001", "E-C002"], "같은 사진 위치"), str(got))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    # 사람 확인 자리 살리기 (crack_pipeline.rescue_confirmed = 이어받기와 같은 critical.line_hits, 11/11):
    # 확인한 선(가로 2,000 px)의 타일에 보였던 부분(x 600~1240)이 조각 셋으로 나뉘고 양 끝 조각은 타일 밖으로 이어짐.
    # 예전 규칙(선의 50 % 를 덮거나 조각의 80 % 가 보였던 부분 위)은 가운데 조각만 살렸다. 타일 밖 조각·다른 선은 그대로 제외.
    import crack_pipeline as cp
    s = np.array([[float(x), 100.0] for x in range(0, 2001, 2)])
    vis = (s[:, 0] >= 600) & (s[:, 0] < 1240)
    seg = lambda name, x0, x1: {"id": name, "skeleton_px": [[x, 100] for x in range(x0, x1 + 1)],  # noqa: E731
                                "split_from": [0, 0, 2000, 1000], "excluded": "검증기(균열 아님)"}
    exc = [seg("A", 300, 760), seg("B", 760, 1080), seg("C", 1080, 1500), seg("D", 1600, 1900),
           {"id": "E", "skeleton_px": [[300, y] for y in range(400, 901)], "excluded": "검증기(균열 아님)"}]
    kept = []
    cp.rescue_confirmed(kept, exc, [(s, vis)])
    check("사람 확인 자리 살리기: 보였던 부분의 조각은 타일 밖으로 이어져도 살림, 타일 밖 조각·다른 선은 제외",
          sorted(c["id"] for c in kept) == ["A", "B", "C"] and sorted(c["id"] for c in exc) == ["D", "E"]
          and all(c["status"] == "검토필요" and c["rescued"].startswith("사람 확인 자리") for c in kept),
          f"살림 {sorted(c['id'] for c in kept)}")


def test_georef():
    """측량 태그 보정 (tag_georef.py, 11/15): 알고 있는 축척·방위·이동을 되찾는지, 태그 2개면 방위 고정, 1개면 이동만,
    TM(EPSG:5187) <-> UTM 52N 변환이 되돌아오는지."""
    import tag_georef as TG
    rng = np.random.default_rng(3)
    P = rng.uniform(-6, 6, (5, 3)) + [464300.0, 4214000.0, 30.0]
    g0 = {"scale": 0.9, "yaw_deg": 12.0, "pivot_utm": P.mean(0).tolist(), "shift": [5.0, -3.0, -25.0]}
    Q = TG.apply(TG.georef_matrix(g0), P)
    g = TG.fit(P, Q, yaw=True)
    check("태그 보정: 태그 5개면 축척·방위·이동을 되찾음", abs(g["scale"] - 0.9) < 1e-9 and abs(g["yaw_deg"] - 12.0) < 1e-7
          and np.allclose(g["shift"], g0["shift"]) and g["rms_m"] < 1e-6, f"x{g['scale']:.4f}, {g['yaw_deg']:+.2f}°")
    P2 = np.array([[0.0, 0.0, 0.0], [1.3, -1.3, 6.6]]) + [464300.0, 4214000.0, 30.0]  # 위아래로 놓인 태그 둘 (수평 간격 1.8 m)
    Q2 = TG.apply(TG.georef_matrix({"scale": 0.89, "yaw_deg": 0.0, "pivot_utm": P2.mean(0).tolist(), "shift": [2.0, 4.0, 24.0]}), P2)
    g2 = TG.fit(P2, Q2, yaw=True)  # 수평 간격 3 m 미만이라 방위는 풀지 않음
    check("태그 보정: 태그 2개(수평 간격 짧음)면 방위 고정, 축척·이동은 되찾음", g2["yaw_deg"] == 0.0 and abs(g2["scale"] - 0.89) < 1e-9
          and np.allclose(g2["shift"], [2.0, 4.0, 24.0]), f"x{g2['scale']:.4f}")
    g1 = TG.fit(P2[:1], P2[:1] + [1.0, 2.0, 3.0])
    check("태그 보정: 태그 1개면 이동만", g1["scale"] == 1.0 and g1["yaw_deg"] == 0.0 and np.allclose(g1["shift"], [1, 2, 3]))
    from pyproj import Transformer
    x, y = TG.tm_to_utm(608075.238, 164282.184)
    E, N = Transformer.from_crs(TG.UTM, TG.TM, always_xy=True).transform(x, y)
    check("태그 보정: 측량 좌표 TM -> UTM 52N -> TM 이 1 mm 안에서 되돌아옴", abs(E - 164282.184) < 1e-3 and abs(N - 608075.238) < 1e-3,
          f"UTM {x:.2f}, {y:.2f}")
    # 태그 대응을 모를 때 위치로 찾기 (match_tags, 11/15): 실제 측량 12개소에서 몇 개를 골라 축척·방위·이동을 틀어 '우리 모델' 자리로
    import csv
    sv = TG.survey_utm({r["tag"]: r for r in csv.DictReader(open(HERE / "docs" / "QR태그_측량성과_T01-T12.csv", encoding="utf-8-sig"))})

    def ours(names, s=1.25, yaw=-6.0, shift=(-7.0, 4.0, -18.0), noise=0.03):
        Q = np.array([sv[n] for n in names])
        g = {"scale": s, "yaw_deg": yaw, "pivot_utm": Q.mean(0).tolist(), "shift": list(shift)}
        return TG.apply(TG.georef_matrix(g), Q) + rng.normal(0, noise, Q.shape)
    true = ("T07", "T08", "T10", "T12")  # 두 기둥(남서 T07~T09, 북동 T10~T12)에 걸친 4개
    c4 = TG.match_tags(ours(true), sv, top=0)
    best, why = TG.match_verdict(c4, 4)
    check("태그 짝 찾기: 두 기둥에 걸친 4개면 측량 이름을 위치로 되찾고 축척(1/1.25)도 맞음",
          best is not None and best[0] == true and abs(best[1]["scale"] - 0.8) < 0.02, f"{why}, {c4[0][0] if c4 else '-'}")
    c2 = TG.match_tags(ours(("T07", "T09")), sv, top=0)
    check("태그 짝 찾기: 태그 2개(같은 기둥 위아래)는 정하지 않음", TG.match_verdict(c2, 2)[0] is None and len(c2) >= 2, f"후보 {len(c2)}가지")
    # 무작위로 고른 태그·잡음·축척·방위·이동에서 '확정'이 틀린 적이 없어야 함 (11/15 시험 600번: 확정 274, 틀림 0).
    # 한 기둥 위·가운데·아래 3개만이어도 두 기둥의 층 사이 수평 어긋남(1~2 m)이 달라 가려지는 경우가 많고, 헷갈리는 조합
    # (예: T05·T06·T03, 2등 잔차가 1등보다 0.1 m 남짓 큼)은 2등과의 차이 기준(2배·0.3 m)에 걸려 정하지 않는다
    rr = np.random.default_rng(11)
    wrong = decided = 0
    for _ in range(120):
        k = int(rr.integers(3, 6))
        names = tuple(rr.choice(sorted(sv), k, replace=False))
        noise = float(rr.choice([0.05, 0.15, 0.3])) / np.sqrt(3)
        Pk = ours(names, s=float(rr.uniform(0.4, 2.5)), yaw=float(rr.uniform(-15, 15)), shift=tuple(rr.uniform(-10, 10, 3)), noise=noise)
        b, _ = TG.match_verdict(TG.match_tags(Pk, sv, top=0), k)
        decided += b is not None
        wrong += b is not None and b[0] != names
    check("태그 짝 찾기: 무작위 120번(3~5개, 위치 오차 5~30 cm, 축척 0.4~2.5배)에서 틀린 확정 0번",
          wrong == 0 and decided >= 40, f"확정 {decided}, 틀림 {wrong}")


def test_verifier_crop_slow():
    """검증기 크롭은 묶음 구성과 상관없이 같은 임베딩 (verifier.square, 11/11): 정사각형이 아닌 크롭(사진 가장자리)을
    혼자 넣든 다른 크기 크롭과 섞어 넣든 같아야 한다 (Ultralytics 는 같은 모양 묶음이면 여백을 다르게 줌)."""
    import json
    sys.path.insert(0, str(HERE / "retrain"))
    import verifier as V
    cur = json.load(open(HERE / "retrain" / "runs" / "current.json", encoding="utf-8"))
    ver = V.Verifier(HERE / "retrain" / "runs" / cur["verifier"], "cpu")
    img = cv2.imread(str(sorted((HERE / "retrain" / "data").glob("r*_critical_*/img/*.jpg"))[0]))
    c = img[0:210, 0:330].copy()
    alone = V.embed(ver.model, [c], 320, device="cpu")[0]
    mixed = V.embed(ver.model, [c, img[100:400, 100:400].copy(), img[0:500, 0:500].copy()], 320, device="cpu")[0]
    check("검증기 크롭: 혼자든 섞인 묶음이든 같은 임베딩", float(np.abs(alone - mixed).max()) < 1e-4,
          f"최대 차 {float(np.abs(alone - mixed).max()):.2g}")


def test_joint_lines():
    """23 곧은 이음선 (11/26): 3D 선 모양 규칙 + critical.pick 에서 빠짐 (사람 '균열'은 남음)."""
    import json
    import joint_lines as J
    import critical as C
    rng = np.random.default_rng(3)

    def line(p0, p1, n=80, noise=0.004):
        t = np.linspace(0, 1, n)[:, None]
        return (np.asarray(p0, float) + t * (np.asarray(p1, float) - np.asarray(p0, float)) + rng.normal(0, noise, (n, 3))).tolist()

    def crack(cid, pts, face="SE"):
        P = np.asarray(pts)
        return {"id": cid, "face": face, "pts": pts, "length_m": float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()),
                "status": "균열", "photos": 3, "width_max_mm": 1.0, "width_est_max_mm": 0.6}

    z0 = 50.0
    corner = line([0, 0, z0], [1.2, 1.2, z0], 60) + line([1.2, 1.2, z0], [2.4, 0.0, z0], 60)  # 모서리를 도는 같은 높이 선
    t = np.linspace(0, 1, 120)
    wavy = np.c_[0.05 * np.sin(t * 9), 0.04 * np.cos(t * 7), z0 + 2.0 * t].tolist()  # 연직이지만 ±5 cm 구불거림
    cs = [crack("h", line([0, 0, z0], [2.0, 2.0, z0])), crack("hc", corner), crack("v", line([1, 1, z0], [1, 1, z0 + 2.5])),
          crack("wavy", wavy), crack("short", line([0, 0, z0], [0.4, 0.4, z0])), crack("slant", line([0, 0, z0], [1.5, 1.5, z0 + 1.2])),
          crack("bf", line([0, 0, z0], [2.0, 2.0, z0]), "B"), crack("boff", line([0, 0, z0], [2.0, 0.7, z0]), "B")]
    got = J.find(cs, 45.0)
    check("곧은 이음선: 가로선(모서리를 돌아도)·세로선·아랫면 축 방향 선은 이음선",
          got.get("h") == "h" and got.get("hc") == "h" and got.get("v") == "v" and got.get("bf") == "f", str(got))
    check("곧은 이음선: 구불거리는 세로 균열·짧은 선·비스듬한 선·축에서 벗어난 아랫면 선은 아님",
          not any(k in got for k in ("wavy", "short", "slant", "boff")), str(got))
    check("곧은 이음선: 기준 파일로 끌 수 있음", J.find(cs, 45.0, {"joint_rule": False}) == {})
    xs = np.arange(0, 1500)
    flat = np.c_[xs, np.round(0.3 * xs + 5)].astype(int)
    bumpy = np.c_[xs, np.round(0.3 * xs + 4 * np.sin(xs / 15) + rng.normal(0, 1.2, len(xs)))].astype(int)
    (r_flat, n_flat), (r_bump, _) = J.local_rough(flat), J.local_rough(bumpy)
    check("곧은 이음선: 사진 중심선 울퉁불퉁함 - 자로 그은 선은 0.8 px 아래, 구불거리는 선은 위",
          r_flat < 0.8 < r_bump and n_flat >= 10, f"곧은 {r_flat:.2f} px, 울퉁불퉁 {r_bump:.2f} px")
    got2 = J.find(cs, 45.0, None, {"h": (1.1, 3), "hc": (1.6, 2), "v": (0.5, 4)})
    got3 = J.find(cs, 45.0, None, {"h": (0.4, 3), "v": (1.0, 4)})
    check("곧은 이음선: 사진에서 매끈한 것만 이음선 (가로 1.2 px·세로 0.9 px, 울퉁불퉁하거나 사진 값이 없으면 균열로 남김)",
          set(got2) == {"h", "v"} and set(got3) == {"h"}, f"{got2} / {got3}")
    tmp = Path(tempfile.mkdtemp())
    real_human = C.human
    try:
        work = tmp / "HC-T1-SB"
        (work / "2d" / "3d").mkdir(parents=True)
        json.dump({"summary": {}, "cracks": cs, "orient": {"wall_axis_deg": 45.0}},
                  open(work / "2d" / "3d" / "HC-T1-SB_cracks_3d.json", "w", encoding="utf-8"))
        C.human = lambda elem, cracks, work=None, detail=None: (detail.update({"conflicts": [], "missed": [], "how": {}, "from": {}})
                                                               if detail is not None else None) or {"v": "yes"}
        r = C.pick(work, {**C.DEFAULT})
        main = {c["id"] for c in r["main"]}
        check("곧은 이음선: 주요 균열에서 빠지고(가로·아랫면) 사람이 '균열'로 본 세로선·진짜 균열은 남음",
              {c["id"] for c in r["joint"]} == {"h", "hc", "bf"} and {"v", "wavy", "slant"} <= main and not ({"h", "hc", "bf"} & main)
              and [c["id"] for c in r["joint_human_yes"]] == ["v"], f"주요 {sorted(main)}, 이음 {[c['id'] for c in r['joint']]}")
    finally:
        C.human = real_human
        shutil.rmtree(tmp, ignore_errors=True)


def test_sm_to_obj():
    """22 .3sm -> OBJ (11/24): 잎 노드만, 원점 빼기, 점·UV 번호 이어 붙이기, 텍스처는 TexID 로, v 그대로, 거친 단계·텍스처 줄이기, 다시 읽기."""
    import io
    import sqlite3
    import struct
    import zlib
    from PIL import Image
    sys.path.insert(0, str(HERE / "tools"))
    import check_obj  # noqa: E402
    import sm_to_obj  # noqa: E402

    def blob(a, dt):
        return zlib.compress(np.asarray(a, dt).tobytes())

    def jpg(color, size=(8, 4)):  # .3sm 의 TexData = 16바이트 머리(가로·세로·채널·0) + JPEG
        b = io.BytesIO()
        Image.new("RGB", size, color).save(b, "JPEG", quality=95)
        return struct.pack("<4i", size[0], size[1], 3, 0) + b.getvalue()

    tmp = Path(tempfile.mkdtemp())
    try:
        src = tmp / "toy.3sm"
        con = sqlite3.connect(src)
        con.executescript(
            "create table SMMasterHeader (RootNodeId int, GCS text);"
            "create table SMNodeHeader (NodeId int, ParentNodeId int, Resolution int, NbFaceIndexes int, TexID int, Extent blob);"
            "create table SMPoint (NodeId int, PointData blob, IndexData blob);"
            "create table SMUVs (NodeId int, UVData blob, UVIndexData blob);"
            "create table SMTexture (NodeId int, TexData blob);")
        con.execute("insert into SMMasterHeader values (1, ?)", ('PROJCS["Korea 2000 / East Belt",GEOGCS["x"]]',))
        ext = struct.pack("<6d", 164300, 608050, 40, 164302, 608052, 42)
        O = np.array([164300.0, 608050.0, 0.0])
        nodes = {  # 번호: (부모, 깊이, 점, 면, UV, 면 꼭짓점 UV 번호, TexID) - 뿌리 1 = 거친 판, 2·3 = 고운 잎, 4 = 빈 잎
            1: (-1, 0, O + [[0, 0, 40], [2, 0, 40], [2, 2, 40], [0, 2, 40]], [[1, 2, 3], [1, 3, 4]],
                [[0, 0], [1, 0], [1, 1], [0, 1]], [[1, 2, 3], [1, 3, 4]], 9),
            2: (1, 1, O + [[0, 0, 40], [1, 0, 40], [1, 1, 40.5]], [[1, 2, 3]], [[0.1, 0.2], [0.9, 0.2], [0.5, 0.8], [0.3, 0.3]], [[1, 2, 3]], 7),
            3: (1, 1, O + [[1, 1, 40], [2, 1, 40], [2, 2, 40], [1, 2, 40]], [[1, 2, 3], [1, 3, 4]], None, None, -1),
            4: (1, 1, None, None, None, None, -1),
        }
        for nid, (par, res, P, F, UV, FT, tid) in nodes.items():
            con.execute("insert into SMNodeHeader values (?,?,?,?,?,?)", (nid, par, res, 3 * len(F or []), tid, ext))
            if P is not None:
                con.execute("insert into SMPoint values (?,?,?)", (nid, blob(P, "<f8"), blob(F, "<i4")))
            if UV is not None:
                con.execute("insert into SMUVs values (?,?,?)", (nid, blob(UV, "<f8"), blob(FT, "<i4")))
        tex7, tex9 = jpg((200, 30, 30)), jpg((30, 30, 200))
        con.executemany("insert into SMTexture values (?,?)", [(7, tex7), (9, tex9), (2, jpg((0, 200, 0)))])  # 2 = 노드 번호와 같은 미끼
        con.commit()
        con.close()

        out = tmp / "full"
        info = sm_to_obj.convert(src, out, origin=list(O), log=lambda *a: None)
        txt = (out / "toy.obj").read_text(encoding="ascii")
        lines = txt.splitlines()
        V = np.array([[float(x) for x in s.split()[1:]] for s in lines if s.startswith("v ")])
        VT = np.array([[float(x) for x in s.split()[1:]] for s in lines if s.startswith("vt ")])
        Fs = [s.split()[1:] for s in lines if s.startswith("f ")]
        mtl = (out / "toy.mtl").read_text(encoding="ascii")
        check("OBJ: 잎 노드만 (빈 잎은 건너뜀), 점·면 수",
              info["nodes_written"] == 2 and info["faces"] == 3 and len(V) == 7 and len(Fs) == 3,
              f"노드 {info['nodes_written']}, 면 {info['faces']}, 점 {len(V)}")
        check("OBJ: 원점을 뺀 좌표", np.allclose(V, [[0, 0, 40], [1, 0, 40], [1, 1, 40.5], [1, 1, 40], [2, 1, 40], [2, 2, 40], [1, 2, 40]]))
        check("OBJ: UV 는 그대로 (v 를 뒤집지 않음 - .3sm·OBJ 모두 v=0 이 그림 아래)", np.allclose(VT, nodes[2][4]))
        check("OBJ: 다음 노드 면 번호는 앞 노드 점 수만큼 밀림, UV 없는 노드는 'f 점'만",
              Fs[0] == ["1/1", "2/2", "3/3"] and Fs[1:] == [["4", "5", "6"], ["4", "6", "7"]], str(Fs))
        check("OBJ: 텍스처는 TexID 번호로 찾고 (노드 번호와 같은 미끼가 아님) JPEG 를 그대로 꺼냄",
              "map_Kd textures/t7.jpg" in mtl and "usemtl m7" in txt and "usemtl untextured" in txt
              and (out / "textures" / "t7.jpg").read_bytes() == tex7[16:] and not (out / "textures" / "t2.jpg").exists())
        ck = check_obj.check(out / "toy.obj", src=src, n_sample=5, log=lambda *a: None)
        check("OBJ: check_obj 로 다시 읽어 개수·원본 대조 통과",
              ck["ok"] and ck["source_compare"]["same_faces_and_uv_index"] == 2 and ck["faces"] == 3, str(ck["errors"]))
        light = sm_to_obj.convert(src, tmp / "light", origin=list(O), max_faces=2, tex_max=4, log=lambda *a: None)
        im = Image.open(tmp / "light" / "textures" / "t9.jpg")
        check("OBJ 가벼운 판: 면 상한을 넘으면 거친 단계(뿌리)로, 텍스처 긴 변 줄임",
              light["faces"] == 2 and light["nodes_written"] == 1 and light["obj"] == "toy_light.obj" and max(im.size) == 4,
              f"면 {light['faces']}, 텍스처 {im.size}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_app_screen():
    """24 관리 화면 새 디자인 (11/27): 펼친 면 선 줄이기·면 좌표, 사진 썸네일(위 글자 띠 빼기), 3D 파일 요약 캐시."""
    import json
    import os
    import time
    sys.path.insert(0, str(HERE / "app"))
    import crack_pipeline as cp
    import server as SV
    # 선 줄이기: 1 cm 안의 흔들림은 직선 두 점으로, 꺾인 곳은 남김
    t = np.linspace(0, 1, 101)
    straight = np.c_[t * 3, t * 0.5 + np.random.default_rng(1).normal(0, 0.002, 101)]
    ell = np.r_[np.c_[np.linspace(0, 2, 50), np.zeros(50)], np.c_[np.full(50, 2.0), np.linspace(0, 1, 50)]]
    s1, s2 = SV.simplify_line(straight), SV.simplify_line(ell)
    check("관리 화면: 펼친 면 선 줄이기 (곧은 선은 점 몇 개로, 꺾인 모서리는 남김)",
          len(s1) <= 4 and len(s2) <= 4 and np.min(np.hypot(*(s2 - [2.0, 0.0]).T)) < 0.05, f"{len(s1)}, {len(s2)}")
    tmp = Path(tempfile.mkdtemp())
    old = SV.RUNS, SV.RUNS_KEY, SV.CACHE
    try:
        SV.RUNS, SV.RUNS_KEY, SV.CACHE = tmp / "runs", "runs", tmp / "cache"
        work = SV.RUNS / "HC-T1-SB"
        (work / "결과" / "photos").mkdir(parents=True)
        im = np.full((420, 400, 3), 180, np.uint8)
        im[:34] = 0  # bridgecrack 이 그리는 검은 글자 띠
        # cv2.imread/imwrite 는 한글 경로(사용자 폴더 아래 임시 폴더, '결과')를 못 다룰 때가 있어 cp 의 한글 경로용 함수로
        # (11/27: 이 시험만 따로 돌리면 실패하고 전체로 돌리면 통과 - 앞선 시험이 불러온 모듈에 따라 달라짐)
        cp.imwrite(work / "결과" / "photos" / "HC-T1-SB-NE-C001.jpg", im)
        th = SV.thumb_path("HC-T1-SB", "HC-T1-SB-NE-C001")
        g = cp.imread(th)
        check("관리 화면: 사진 썸네일은 정사각형이고 위 검은 글자 띠가 빠짐",
              g.shape[:2] == (360, 360) and g[:6].mean() > 150 and SV.thumb_path("HC-T1-SB", "없는번호") is None, str(g.shape))
        rng = np.random.default_rng(2)

        def crack(cid, face, p0, p1, n=60, w=0.5):
            q = np.linspace(0, 1, n)[:, None]
            P = np.asarray(p0, float) + q * (np.asarray(p1, float) - np.asarray(p0, float)) + rng.normal(0, 0.002, (n, 3))
            return {"id": cid, "face": face, "pts": P.tolist(), "length_m": float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()),
                    "status": "균열", "photos": 3, "width_max_mm": 0.8, "width_est_max_mm": w}
        # NE-C002 = 짧고(0.25 m) 가는 것(0.1 mm) -> 선 안 보냄, NE-C003 = 짧지만 넓은 것(0.9 mm) -> 12/1 폭 기준으로 선을 보냄
        cs = [crack("HC-T1-SB-NE-C001", "NE", [0, 0, 50], [0.3, 0.3, 51.5]), crack("HC-T1-SB-NE-C002", "NE", [1, 1, 50], [1.1, 1.1, 50.2], w=0.1),
              crack("HC-T1-SB-SW-C001", "SW", [-3, -3, 50], [-3.5, -2.5, 51]), crack("HC-T1-SB-B-C001", "B", [0, 0, 49], [1.5, 0.2, 49]),
              crack("HC-T1-SB-NE-C003", "NE", [0.5, 0.5, 50.5], [0.6, 0.6, 50.65], w=0.9)]
        (work / "2d" / "3d").mkdir(parents=True)
        p3 = work / "2d" / "3d" / "HC-T1-SB_cracks_3d.json"
        json.dump({"summary": {"사진 탐지 수(중복 포함)": 9}, "cracks": cs, "orient": {"wall_axis_deg": 45.0}}, open(p3, "w", encoding="utf-8"))
        d = SV.faces_data("HC-T1-SB")
        check("관리 화면: 펼친 면 - 벽(이웃 순서)·하면 좌표, 짧고 가는 선은 안 보냄(짧아도 주요 균열 폭 이상이면 보냄, 12/1), 두 번째는 캐시",
              set(d["faces"]) == {"NE", "SW", "B"} and d["order"][-1] == "B"
              and set(d["lines"]) == {"HC-T1-SB-NE-C001", "HC-T1-SB-NE-C003", "HC-T1-SB-SW-C001", "HC-T1-SB-B-C001"}
              and d["faces"]["NE"]["kind"] == "wall" and SV.faces_data("HC-T1-SB")["key"] == d["key"] and (SV.CACHE / "runs" / "HC-T1-SB_faces.json").exists(),
              f"{d['order']} {sorted(d['lines'])}")
        a = SV.c3_summary(p3)
        same = SV.c3_summary(p3) is a
        time.sleep(0.05)
        cs2 = cs[:2]
        json.dump({"summary": {}, "cracks": cs2}, open(p3, "w", encoding="utf-8"))
        os.utime(p3, (time.time() + 5, time.time() + 5))
        b = SV.c3_summary(p3)
        check("관리 화면: 3D 파일 요약은 파일이 바뀔 때만 다시 읽음 (2.5초마다 읽던 것), 목록은 폭 순 (12/1)",
              a["total"] == 5 and same and b["total"] == 2 and a["faces"] == {"NE": 3, "SW": 1, "B": 1}
              and a["top"][0]["id"] == "HC-T1-SB-NE-C003" and a["top"][-1]["id"] == "HC-T1-SB-NE-C002", f"{a['total']} {b['total']}")
        lab = SV.bridgecrack_label
        check("관리 화면: 화면 밖 분석 이름은 사진 폴더 이름만, 보고서 단계만 다시 만드는 실행은 GPU 아님 (12/1 - python -c 로 감싼 실행)",
              lab('C:\\py\\python.exe -X utf8 -c "import x" bridgecrack.py 데이터/hucheon p2 northbound lane --bridge HC --redo qgis')
              == ("분석: hucheon p2 northbound lane (보고서 단계, CPU)", False)
              and lab('python.exe C:\\a\\bridgecrack.py "C:\\d\\hucheon p2 southbound lane" --bridge HC') == ("분석: hucheon p2 southbound lane", True)
              and lab("python bridgecrack.py D:\\p\\s1\\ --bridge HC --until odm") == ("분석: s1 (3D 모델만, CPU)", False))
    finally:
        SV.RUNS, SV.RUNS_KEY, SV.CACHE = old
        shutil.rmtree(tmp, ignore_errors=True)


def test_old_screens():
    """25 화면 판 (11/27): / 는 기본(예전 화면), /old 는 디자인 합치기 전, /new 는 합친 디자인, /v2 시안 2 종이판, /v3 애플형 - 검수 화면도 기본·_old·_new."""
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer
    sys.path.insert(0, str(HERE / "app"))
    sys.path.insert(0, str(HERE / "retrain"))
    import label_server as LS
    import server as SV
    get = lambda u: urllib.request.urlopen(u).read()  # noqa: E731
    tmp = Path(tempfile.mkdtemp(prefix="old_"))
    srvs = []
    try:
        srv = SV.Server(("127.0.0.1", 0), SV.H)
        srvs.append(srv)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        check("관리 서버: 연결 대기열을 넉넉히 (사진 수십 장을 한꺼번에 부르면 기본 5 가 넘쳐 Windows 가 연결을 거부했다)",
              SV.Server.request_queue_size >= 64 and isinstance(srv, ThreadingHTTPServer), str(SV.Server.request_queue_size))
        home, old, old2, new = get(url + "/"), get(url + "/old"), get(url + "/old/"), get(url + "/new")
        classic, classic2 = get(url + "/classic"), get(url + "/index.html")
        # 12/1 낮 '바꿔': 기본 / = 관제실형. 12/1 밤 '하얀바탕 애플형 + 3D 분석은 검은색, 합쳐봐': / = 흰 합친 판, /console = 검은 관제실형.
        # 12/1 까지의 기본(index.html) = /classic. 검은 화면의 새 분석·검수 시작·돌아가기는 흰 화면(/)으로, 흰 화면의 3D 는 /console 로
        con, con2, v4 = get(url + "/console"), get(url + "/console/"), get(url + "/v4")
        check("관리 화면 판: / = 흰 합친 판, /console = 검은 3D 분석(관제실형), /classic = 예전 기본(index.html), /old·/new 그대로",
              home == SV.MERGED_PAGE.read_bytes() and con == con2 == v4 == SV.V4_PAGE.read_bytes() and home != con
              and classic == classic2 == (SV.APP / "index.html").read_bytes()
              and b'href="/#page=new"' in con and b'href="/"' in con and b"/classic#page=" not in con
              and b"toConsole" in home and b"_3D\xeb\xb6\x84\xec\x84\x9d.jpg" in home and "사람".encode() not in home
              and old == old2 == SV.OLD_PAGE.read_bytes() and new == SV.NEW_PAGE.read_bytes() and old != new and b'href="/old"' in new,
              f"{len(home)} / {len(con)} / {len(classic)} / {len(old)} / {len(new)}")
        # 12/9: 검은 3D 화면은 /api/cracks 의 human('yes'/'no')으로 '전문가 확인'을 표시 - 예전에는 '균열'과만 비교해 한 번도 안 떴음 (시연영상 담당이 찾음)
        check("관리 화면: 검은 3D 화면의 '전문가 확인' 표시는 서버 판정 값 'yes' 를 읽음",
              b"const expYes = h => h === 'yes'" in con and "c.human === '균열'".encode() not in con)
        # 12/9 밤: 판넬 그림용 #exp=1 - 주요 균열 중 전문가가 '균열'로 확인한 것만 그림·거르기 단추·목록 (기본 화면은 그대로)
        check("관리 화면: 검은 3D 화면 #exp=1 은 전문가 확인 균열만 (선·단추·목록 셋 다)",
              b"W.exp = new URLSearchParams(location.hash.slice(1)).get('exp') === '1'" in con
              and b"W.main.forEach(l => l.visible = ok.has(l.userData.id))" in con
              and "'전문가 확인 균열'".encode() in con and b".filter(c => !W.exp || expYes(c.human))" in con
              and "['main', '주요 균열', cr.main?.length".encode() in con)
        # 3D 분석 화면이 찍은 그림 저장 (/api/poster): 임시 결과 폴더에만, JPEG 만, 부재 이름 검사
        import base64
        import io
        import json as _json
        import urllib.error
        from PIL import Image
        old_runs = SV.RUNS
        try:
            SV.RUNS = tmp / "runs"
            (SV.RUNS / "HC-T1-SB" / "결과").mkdir(parents=True)
            buf = io.BytesIO()
            Image.new("RGB", (16, 10), (10, 13, 17)).save(buf, "JPEG")

            def post(body):
                rq = urllib.request.Request(url + "/api/poster", data=_json.dumps(body).encode(), headers={"Content-Type": "application/json"})
                try:
                    return urllib.request.urlopen(rq).status
                except urllib.error.HTTPError as e:
                    return e.code
            ok = post({"elem": "HC-T1-SB", "img": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()})
            bad_img = post({"elem": "HC-T1-SB", "img": "data:image/jpeg;base64," + base64.b64encode(b"not a jpeg").decode()})
            bad_el = post({"elem": "../HC-T1-SB", "img": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()})
            no_el = post({"elem": "HC-T9-SB", "img": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()})
            f = SV.RUNS / "HC-T1-SB" / "결과" / "HC-T1-SB_3D분석.jpg"
            check("관리 화면: 3D 분석 그림 저장 - 결과\\<부재>_3D분석.jpg, JPEG 가 아니거나 부재 이름이 이상하거나 없는 부재면 거부",
                  ok == 200 and f.read_bytes() == buf.getvalue() and bad_img == bad_el == no_el == 400, f"{ok} {bad_img} {bad_el} {no_el}")
        finally:
            SV.RUNS = old_runs
        home = classic  # 아래 11/27 시험은 예전 기본 화면을 본다
        logo = get(url + "/assets/CivilVision_symbol_yellow.svg")
        v2, v3 = get(url + "/v2"), get(url + "/v3/")
        check("관리 화면 판 (11/27 밤): / 는 예전 화면('사람' 문구 없음), /v2 는 시안 2 점검 보고서(종이판·판독란), /v3 는 애플형(유리 도구 막대·사진 썸네일·띠 로고, 종이 틀·〈표〉 없음)",
              "사람".encode() not in home and v2 == SV.V2_PAGE.read_bytes() and "판독란".encode() in v2 and b'class="paper"' in v2
              and v3 == SV.V3_PAGE.read_bytes() and b"backdrop-filter" in v3 and b"/thumb/" in v3 and b"/assets/CivilVision_symbol_yellow.svg" in v3
              and "사람".encode() not in v3 and b'class="paper"' not in v3 and "〈표".encode() not in v3 and logo.lstrip().startswith(b"<svg")
              and len({home, v2, v3, new}) == 4,
              f"{len(home)} / v2 {len(v2)} / v3 {len(v3)} / 로고 {len(logo)}")
        for name in ("r1_x", "r2_y"):
            (tmp / name).mkdir()
            (tmp / name / "tiles.json").write_text("[]", encoding="utf-8")
        srv = ThreadingHTTPServer(("127.0.0.1", 0), LS.make_handler(tmp / "r1_x", queue_dir=tmp / "queue"))
        srvs.append(srv)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        a, b, cur = get(url + "/label_old.html"), get(url + "/s/r2_y/label_old.html"), get(url + "/label.html")
        n1, n2 = get(url + "/label_new.html"), get(url + "/s/r2_y/label_new.html")
        check("검수 화면 판: /label.html 은 기본, /label_old.html·/label_new.html 은 바꾸기 전·합친 디자인 (다른 묶음도), 다음 묶음 단추는 자기 판에",
              a == b == LS.OLD_PAGE.read_bytes() and n1 == n2 == LS.NEW_PAGE.read_bytes() and cur == (LS.ROOT / "label.html").read_bytes()
              and a != n1 and b"/label_old.html`" in a and b"/label_new.html`" in n1 and b"/label.html`" not in a + n1,
              f"{len(a)} / {len(n1)} / {len(cur)}")
    finally:
        for s in srvs:
            s.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)


def test_surface_review():
    """26 표면 거름 --surface-review (crack_pipeline.filter_cracks, 11/27 실험 docs/교수님피드백_1126/표면거름_개선실험.md):
    표면 필터(수풀·하늘·잡무늬)에 걸린 후보도 검증기가 '균열 아님'으로 버리지 않으면(확률 t_lo 이상) '검토필요'로 남김 (사유는 rescued).
    11/27 저녁 사용자 결정('켜는 쪽으로')으로 기본 켬. --no-surface-review 로 끄면 예전처럼 확정 기준 t_hi 이상일 때만 살림.
    표면 필터에 안 걸린 후보는 옵션과 상관없음. 탐지 중간 저장 설정 열쇠(part_key)는 끄면 옵션을 넣기 전과 같고, 켜면(기본) 달라짐."""
    import copy
    import crack_pipeline as cp
    rng = np.random.default_rng(11)

    def scene(color):
        img = np.clip(np.array(color, float) + rng.normal(0, 3, (400, 400, 3)), 0, 255)
        img[198:202, 60:340] *= 0.55  # 어두운 선 (균열)
        return img.astype(np.uint8)

    tinted, gray = scene((70, 115, 125)), scene((120, 120, 120))  # 누렇게 뜬 그늘 사진(띠 채도 50 넘음) / 회색 콘크리트
    mask = np.zeros((400, 400), np.uint8)
    mask[198:202, 60:340] = 1

    class FakeVerifier:
        t_lo, t_hi = 0.1, 0.6

        def __init__(self, p):
            self.p = p

        def score(self, img, mask, cracks, gsd):
            return np.full(len(cracks), self.p)

    def run(img, p, review):
        a = cp.build_parser().parse_args(["x"] + ([] if review is None else ["--surface-review" if review else "--no-surface-review"]))
        c = {"bbox": [60, 198, 280, 4], "skeleton_px": [[x, 200] for x in range(60, 340)], "dark_ratio": 3.0}
        kept, exc = cp.filter_cracks(img, mask, [c], 0.6, a, FakeVerifier(p))
        return ([(k["status"], k.get("rescued"), k["p_crack"]) for k in kept], [(e["excluded"], e["p_crack"]) for e in exc],
                (kept + exc)[0]["surface"])

    off, on, default = run(tinted, 0.3, False), run(tinted, 0.3, True), run(tinted, 0.3, None)
    check("표면 거름 옵션: 표면 필터에 걸리고 검증기 확률이 t_lo~t_hi 사이면 끄면 버림, 켜면 '검토필요'로 남김 (사유는 rescued), 기본은 켬",
          off[2][0] > 50 and off[:2] == ([], [("수풀/유색", 0.3)]) and on[:2] == default[:2] == ([("검토필요", "수풀/유색", 0.3)], [])
          and cp.build_parser().parse_args(["x"]).surface_review is True,
          f"띠 채도 {off[2][0]}, 끔 {off[:2]}, 켬 {on[:2]}, 기본 {default[:2]}")
    check("표면 거름 옵션: 검증기가 '균열 아님'(t_lo 미만)이면 켜도 버림, 확정 기준 이상이면 끄든 켜든 예전처럼 '검토필요'로 살림",
          run(tinted, 0.05, True)[:2] == ([], [("수풀/유색", 0.05)])
          and run(tinted, 0.7, False)[:2] == run(tinted, 0.7, True)[:2] == ([("검토필요", "수풀/유색", 0.7)], []))
    check("표면 거름 옵션: 표면 필터에 안 걸린 후보는 옵션과 상관없음 (확정·검토필요·검증기 제외)",
          all(run(gray, p, False)[:2] == run(gray, p, True)[:2] for p in (0.05, 0.3, 0.7))
          and [run(gray, p, True)[0] for p in (0.3, 0.7)] == [[("검토필요", None, 0.3)], [("균열", None, 0.7)]]
          and run(gray, 0.05, True)[1] == [("검증기(균열 아님)", 0.05)], str(run(gray, 0.3, True)[2]))
    a = cp.build_parser().parse_args(["x", "--no-surface-review"])
    old = copy.copy(a)
    del old.surface_review  # 옵션을 넣기 전의 설정
    key_on = cp.part_key(cp.build_parser().parse_args(["x"]))
    check("표면 거름 옵션: 끄면 탐지 중간 저장 설정 열쇠가 넣기 전과 같고, 켜면(기본) 달라짐 (예전 중간 저장은 이어서 하지 않고 처음부터)",
          cp.part_key(a) == cp.part_key(old) and "surface_review" not in cp.part_key(a) and key_on.get("surface_review") is True
          and {k: v for k, v in key_on.items() if k != "surface_review"} == cp.part_key(a))


def test_confirmed_recheck():
    """31 다시 탐지 때 살리는 전문가 '균열' 자리 (crack_pipeline.load_confirmed, 11/28): 다시 보기(replaces)가 균열/아님으로 판정한 예전 타일은
    빼고 (모르겠음이면 예전 판정 그대로), 다시 보기 '균열' 타일은 선 전체 (whole - 보였던 부분을 따지지 않음)."""
    import json
    import shutil
    import crack_pipeline as cp
    tmp = Path(tempfile.mkdtemp(prefix="confirmed_"))
    old_here = cp.HERE
    try:
        sk = [[10, 10], [20, 20], [30, 30]]

        def pack(name, tiles, labels):
            d = tmp / "retrain" / "data" / name
            d.mkdir(parents=True)
            (d / "tiles.json").write_text(json.dumps(tiles), encoding="utf-8")
            (d / "labels.json").write_text(json.dumps(labels), encoding="utf-8")
            (d / "geom.json").write_text(json.dumps({x["id"]: {"elem": x["elem"], "photo": x["photo"], "skel": sk} for x in tiles}),
                                         encoding="utf-8")

        old = [{"id": f"t{i}", "elem": "E", "photo": f"{p}.jpg", "origin": [0, 0]} for i, p in enumerate("abcd")]
        pack("r14_critical_E", old, {"t0": "yes", "t1": "yes", "t2": "yes", "t3": "yes"})
        pack("r19_critical_recheck_E", [{"id": f"t{i}", "elem": "E", "photo": f"{p}.jpg", "origin": [5000, 5000], "whole": True,
                                         "replaces": [f"r14_critical_E/t{i}"]} for i, p in enumerate("abc")],
             {"t0": "no", "t1": "yes", "t2": "skip"})
        cp.HERE = tmp
        got = cp.load_confirmed("E")
        ok = (sorted(got) == ["b.jpg", "c.jpg", "d.jpg"] and len(got["b.jpg"]) == 1 and got["b.jpg"][0][1] is None
              and len(got["c.jpg"]) == 1 and got["c.jpg"][0][1] is not None and bool(got["c.jpg"][0][1].all()))
        check("다시 탐지 때 살리는 자리: 다시 보기 '아님'이면 예전 '균열' 타일을 빼고, '균열'이면 다시 보기 타일(선 전체), 모르겠음이면 예전 타일",
              ok, str({k: [(len(s), None if v is None else int(v.sum())) for s, v in vs] for k, vs in got.items()}))
        check("다시 탐지 때 살리는 자리: 다른 부재·판정 없는 묶음은 영향 없음", cp.load_confirmed("다른부재") == {})
    finally:
        cp.HERE = old_here
        shutil.rmtree(tmp, ignore_errors=True)


def test_human_recheck():
    """35 주요 균열 판정 이어받기 (critical.human, 12/1 품질 감시관 지적): 다시 보기 타일(replaces)이 판정한 예전 타일은 뺀다 - 예전 '균열'이
    더 긴 선에 붙어 있고 다시 보기 '아님'은 그 선에 안 붙어도 예전 '균열'이 남지 않음. 다시 보기 '모르겠음'도 예전 판정을 지움(확인 전),
    다시 보기 판정이 아직 없으면 예전 판정 그대로."""
    import json
    import critical
    tmp = Path(tempfile.mkdtemp(prefix="human_"))
    old = critical.DATA, critical._Target
    try:
        data = tmp / "data"

        def pack(name, tiles, labels):
            d = data / name
            d.mkdir(parents=True)
            (d / "tiles.json").write_text(json.dumps(tiles), encoding="utf-8")
            (d / "labels.json").write_text(json.dumps(labels), encoding="utf-8")
        E = "HC-T1-SB"
        pack("r1_critical_HC-T1-SB", [{"id": f"t{i}", "elem": E, "crack_3d": f"{E}-NE-C00{i}"} for i in range(4)],
             {"t0": "yes", "t1": "yes", "t2": "yes", "t3": "yes"})
        pack("r2_critical_recheck_HC-T1-SB", [{"id": "t0", "elem": E, "crack_3d": f"{E}-NE-C000", "replaces": ["r1_critical_HC-T1-SB/t0"]},
                                              {"id": "t1", "elem": E, "crack_3d": f"{E}-NE-C001", "replaces": ["r1_critical_HC-T1-SB/t1"]},
                                              {"id": "t2", "elem": E, "crack_3d": f"{E}-NE-C002", "replaces": ["r1_critical_HC-T1-SB/t2"]}],
             {"t0": "no", "t1": "skip"})  # t2 는 아직 판정 전

        class FakeTarget:  # '균열'은 그 선에 붙고, '아님'은 선 위 80 % 가 안 돼서 못 붙는 경우 (line_hits 의 차이)
            def __init__(self, *a):
                pass

            def match(self, t, g, v):
                return ([t["crack_3d"]], "같은 결과") if v == "yes" else ([], "")
        critical.DATA, critical._Target = data, FakeTarget
        work = tmp / E
        (work / "2d" / "3d").mkdir(parents=True)
        det = {}
        hv = critical.human(E, [], work, det)
        check("주요 균열 판정 이어받기: 다시 보기 '아님'·'모르겠음'이 바꾼 예전 '균열'은 남지 않음, 다시 보기 판정 전이면 예전 그대로, 안 바꾼 것은 그대로",
              hv == {f"{E}-NE-C002": "yes", f"{E}-NE-C003": "yes"} and det["how"].get("다시 보기로 바뀜") == 2 and det["missed"] == [],
              f"{hv} {det['how']} {det['missed']}")
    finally:
        critical.DATA, critical._Target = old
        shutil.rmtree(tmp, ignore_errors=True)


def test_report_model():
    """29 보고서의 분석 모델 = 탐지 결과를 만든 모델 (bridgecrack.detect_model_used, 11/28): 보고서 단계만 다시 돌려도 요약·report.json·
    보고서의 '모델'은 탐지 결과 파일 summary 의 '모델'·'검증기' (지금 기본 current.json 이 아님). summary 가 없거나 파일이 없으면 이번 실행 설정."""
    import json
    import shutil
    import types
    import bridgecrack as bc
    tmp = Path(tempfile.mkdtemp(prefix="rmodel_"))
    try:
        p = tmp / "X_cracks.json"
        p.write_text(json.dumps({"summary": {"모델": r"C:\m\seg_OLD.pt (conf 0.05, 추론 크기 640,1280, 선명도 하한 1.5)",
                                             "검증기": r"C:\m\verifier_OLD.json"}, "photos": []}, ensure_ascii=False), encoding="utf-8")
        a = types.SimpleNamespace(model=r"C:\m\seg_NEW.pt", conf=0.05, verifier=r"C:\m\verifier_NEW.json")
        got = bc.detect_model_used(p, a)
        check("보고서 모델: 탐지 결과 summary 의 모델·검증기 (지금 기본이 바뀌어도)",
              got == (r"C:\m\seg_OLD.pt", r"C:\m\seg_OLD.pt (conf 0.05, 추론 크기 640,1280, 선명도 하한 1.5)", r"C:\m\verifier_OLD.json"),
              str(got))
        q = tmp / "Y_cracks.json"
        q.write_text(json.dumps({"photos": []}), encoding="utf-8")
        none = types.SimpleNamespace(model=r"C:\m\seg_NEW.pt", conf=0.1, verifier="none")
        g2, g3 = bc.detect_model_used(q, none), bc.detect_model_used(tmp / "없음_cracks.json", a)
        check("보고서 모델: summary 가 없거나 파일이 없으면 이번 실행 설정 (검증기 none = 없음)",
              g2 == (r"C:\m\seg_NEW.pt", r"C:\m\seg_NEW.pt (conf 0.1)", "없음")
              and g3 == (r"C:\m\seg_NEW.pt", r"C:\m\seg_NEW.pt (conf 0.05)", r"C:\m\verifier_NEW.json"), f"{g2} {g3}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_stage_order():
    """28 3D 와 탐지의 순서 --order (bridgecrack, 11/28): 3d-first(기본) = 예전 차례, detect-first = 탐지 먼저, overlap = 3D 의 CPU 단계를
    뒤에서 낮은 우선순위로 돌리며 탐지, 둘 다 끝난 뒤 3D 의 그래픽카드 단계. 끝난 단계 건너뛰기·'3D_나중에'·탐지 실패 때 뒤 작업 기다리기,
    기본 ODM bat 은 예전과 같은 글, 관리 화면이 로그를 읽어 두 단계를 '완료'로."""
    import json
    import os
    import re
    import time
    import types
    import bridgecrack as bc
    sys.path.insert(0, str(HERE / "app"))
    import server as SV
    S = bc.STAGES
    p1, p2, p3 = bc.stage_plan(9), bc.stage_plan(9, "detect-first"), bc.stage_plan(9, "overlap")
    check("순서: 3d-first·overlap 은 예전 차례, detect-first 는 odm·detect 자리만 바꿈, --until 은 단계 번호 기준 (탐지 먼저여도 --until detect 는 3D 포함)",
          p1 == S and p3 == S and p2 == S[:2] + ["detect", "odm"] + S[4:] and bc.stage_plan(2, "detect-first") == S[:3]
          and bc.stage_plan(3, "detect-first") == ["scan", "gps", "detect", "odm"] and bc.ORDERS[0] == "3d-first", str(p2))
    tmp = Path(tempfile.mkdtemp(prefix="order_"))
    real = {k: getattr(bc, k) for k in ("scan", "fix_gps", "run", "run_odm", "odm_prepare", "odm_script", "odm_run_bat", "Background", "log",
                                        "free_mb")}
    real_check = sys.modules.get("odm_check")
    ev, lines = [], []

    def mkfiles(root, rels):
        for r in rels:
            (root / r).parent.mkdir(parents=True, exist_ok=True)
            (root / r).write_text("x", encoding="utf-8")

    ODM_FILES = ("opensfm/reconstruction.json", "odm_meshing/odm_mesh.ply", "odm_texturing/odm_textured_model_geo.obj")
    state = {"fail_detect": False}

    class FakeBg:  # 뒤에서 도는 3D(CPU) 작업 흉내: 기다릴 때 ODM CPU 단계 결과(reconstruction.json) 또는 sfm 의 세운 모델을 남김
        def __init__(self, cmd, logfile=None, low=True, guard=None):
            self.cmd, self.alive, self.seconds, self.pauses, self.guard = [str(c) for c in cmd], True, 1.0, 0, guard
            ev.append("3d-cpu 시작")

        def running(self):
            return self.alive

        def wait(self):
            if self.alive:
                ev.append("3d-cpu 기다림")
                mkfiles(state["proj"], ODM_FILES if any(c.endswith("sfm_only.py") for c in self.cmd) else ODM_FILES[:1])
            self.alive = False
            return 0

        def kill(self):
            ev.append("3d-cpu 멈춤")
            self.alive = False
            return 1

    def fake_run(cmd, logfile, timeout=None, **kw):
        cmd = [str(c) for c in cmd]
        if any(c.endswith("sfm_only.py") for c in cmd):  # --model3d sfm 을 차례대로 (메모리가 모자라 겹쳐 돌리지 않을 때)
            ev.append("sfm 차례대로")
            mkfiles(state["proj"], ODM_FILES)
            return
        assert any(c.endswith("crack_pipeline.py") for c in cmd), cmd
        bg = state.get("bg")
        ev.append("detect" + (" (3D CPU 와 같이)" if bg is not None and bg.alive else ""))
        if state["fail_detect"]:
            raise SystemExit(f"실패 (exit 1) - 로그: {logfile}")
        d2 = Path(cmd[cmd.index("--out") + 1])
        mkfiles(d2, [f"{state['elem']}_cracks.json"])

    def fake_bg(cmd, logfile=None, low=True, guard=None):
        state["bg"] = FakeBg(cmd, logfile, low, guard)
        return state["bg"]

    def fake_odm(folder, photos, work, proj, odm_dir, rebuild=False):
        ev.append("odm 전체" + (" (처음부터)" if rebuild else ""))
        mkfiles(proj, ODM_FILES)

    def fake_script(photos, proj, odm_dir, rebuild=False, end_with=None, append=False):
        ev.append("bat " + ("cpu" if end_with else "gpu") + (" 처음부터" if rebuild else "") + (" 이어붙임" if append else ""))
        return proj.parent / ("cpu.bat" if end_with else "gpu.bat"), proj.parent / "odm.log"

    def fake_bat(bat):
        ev.append("odm 그래픽카드 단계")
        mkfiles(state["proj"], ODM_FILES)
        return 0

    def args_for(order, **kw):
        a = types.SimpleNamespace(work=str(tmp / f"w_{order}"), odm_project=None, odm_root=str(tmp / f"odm_{order}"), model3d="odm",
                                  redo=None, until="detect", order=order, model="m.pt", conf="0.1", verifier="none", odm="C:/ODM",
                                  yaw_offset=0, qr=None, tag_size_mm="")
        for k, v in kw.items():
            setattr(a, k, v)
        return a

    def go(a, elem="HC-T1-SB"):
        ev.clear()
        state["elem"], state["bg"] = elem, None
        state["proj"] = Path(a.odm_root) / ("pieces" if a.model3d == "sfm" else "") / elem.lower().replace("-", "_")
        bc.analyse(tmp / "photos", elem, a)
        return list(ev)

    def fake_scan(folder, work):
        ev.append("scan")
        ph = [{"name": "a.JPG", "gps_std_m": 1.0, "model": "x"}]
        (work / "photos.json").write_text(json.dumps(ph), encoding="utf-8")
        return ph

    def fake_gps(photos, work):
        ev.append("gps")
        (work / "geo.txt").write_text("EPSG:4326\n", encoding="utf-8")

    try:
        (tmp / "photos").mkdir()
        bc.scan, bc.fix_gps = fake_scan, fake_gps
        bc.run, bc.run_odm, bc.odm_script, bc.odm_run_bat, bc.Background = fake_run, fake_odm, fake_script, fake_bat, fake_bg
        bc.odm_prepare = lambda folder, photos, work, proj: ev.append("odm 준비")
        bc.log = lambda m: lines.append(m)
        bc.free_mb = lambda: 8000.0  # 이 PC 의 지금 남은 메모리와 상관없이
        sys.modules["odm_check"] = types.SimpleNamespace(check=lambda proj: {"note": "3D 모델 점검: 시험"})
        e1, e2 = go(args_for("3d-first")), go(args_for("detect-first"))
        lines.clear()
        e3 = go(args_for("overlap"))
        check("순서: 3d-first 는 예전처럼 3D 다음 탐지, detect-first 는 탐지 다음 3D",
              e1 == ["scan", "gps", "odm 전체", "detect"] and e2 == ["scan", "gps", "detect", "odm 전체"], f"{e1} / {e2}")
        check("순서 overlap: ODM 준비는 한 번, CPU 단계(--end-with)를 뒤에서 띄운 채 탐지, 탐지 뒤에 기다렸다가 그래픽카드 단계(로그 이어 붙임)",
              e3 == ["scan", "gps", "odm 준비", "bat cpu", "3d-cpu 시작", "detect (3D CPU 와 같이)", "3d-cpu 기다림", "bat gpu 이어붙임",
                     "odm 그래픽카드 단계"], str(e3))
        log_ov = list(lines)
        again = go(args_for("overlap"))
        check("순서 overlap: 다시 실행하면 끝난 단계를 모두 건너뜀", again == [], str(again))
        # 탐지만 끝났으면 3D 만, 3D 만 끝났으면 탐지만 (겹쳐 돌릴 것이 없음)
        a = args_for("overlap", work=str(tmp / "w_half"), odm_root=str(tmp / "odm_half"))
        mkfiles(Path(a.work) / "HC-T1-SB" / "2d", ["HC-T1-SB_cracks.json"])
        h1 = go(a)
        b = args_for("overlap", work=str(tmp / "w_half2"), odm_root=str(tmp / "odm_half2"))
        mkfiles(Path(b.odm_root) / "hc_t1_sb", ODM_FILES)
        h2 = go(b)
        check("순서 overlap: 탐지만 끝난 부재는 3D 만, 3D 만 끝난 부재는 탐지만 (같이 돌릴 것이 없으면 예전처럼)",
              h1 == ["scan", "gps", "odm 전체"] and h2 == ["scan", "gps", "detect"], f"{h1} / {h2}")
        # --redo odm: 둘 다 다시 (CPU 단계는 --rerun-all 로 처음부터, 그래픽카드 단계는 이어서)
        r = go(args_for("overlap", redo="odm"))
        check("순서 overlap: --redo odm 이면 탐지도 다시, CPU 단계만 처음부터(--rerun-all), 그래픽카드 단계는 그 결과에 이어서",
              r == ["odm 준비", "bat cpu 처음부터", "3d-cpu 시작", "detect (3D CPU 와 같이)", "3d-cpu 기다림", "bat gpu 이어붙임",
                    "odm 그래픽카드 단계"], str(r))
        # 3D_나중에.txt: 겹쳐 돌리지 않고 탐지까지만
        c = args_for("overlap", work=str(tmp / "w_later"), odm_root=str(tmp / "odm_later"))
        Path(c.work).mkdir(parents=True)
        (Path(c.work) / "3D_나중에.txt").write_text("", encoding="utf-8")
        lt = go(c)
        check("순서 overlap: '3D_나중에.txt' 가 있으면 3D 를 건너뛰고 탐지까지만 (예전 그대로)", lt == ["scan", "gps", "detect"], str(lt))
        # 탐지 실패: 뒤의 3D 를 멈추지 않고 끝나기를 기다린 뒤 실패를 그대로 올림 -> 다시 실행하면 3D CPU 는 끝나 있어 탐지 + 그래픽카드 단계만
        d = args_for("overlap", work=str(tmp / "w_fail"), odm_root=str(tmp / "odm_fail"))
        state["fail_detect"] = True
        try:
            go(d)
            raised = False
        except SystemExit:
            raised = True
        fail_ev = list(ev)
        state["fail_detect"] = False
        resume = go(d)
        check("순서 overlap: 탐지가 실패하면 뒤의 3D(CPU)를 끊지 않고 기다린 뒤 실패로 멈추고, 다시 실행하면 끝난 CPU 단계는 건너뛰고 탐지 -> 그래픽카드 단계",
              raised and fail_ev[-2:] == ["detect (3D CPU 와 같이)", "3d-cpu 기다림"] and "3d-cpu 멈춤" not in fail_ev
              and resume == ["odm 준비", "detect", "bat gpu 이어붙임", "odm 그래픽카드 단계"], f"{fail_ev} / {resume}")
        # 관리 화면(app/server.py job_progress)이 겹쳐 돈 로그를 읽는 법: 탐지 뒤에는 '지금 단계'가 3D, 끝나면 둘 다 '완료'
        jp = SV.job_progress("\n".join(f"12:00:00 {m}" for m in log_ov))
        st = jp[0]["stages"] if jp else {}
        k = next(i for i, m in enumerate(log_ov) if "detect] 완료" in m)
        mid = SV.job_progress("\n".join(f"12:00:00 {m}" for m in log_ov[:k + 2]))  # 탐지가 끝난 바로 뒤 (3D 의 나머지가 도는 중)
        check("순서 overlap: 관리 화면이 로그를 읽어 탐지 뒤에는 '지금 단계'를 3D 로, 끝나면 3D·탐지 모두 '완료'",
              len(jp) == 1 and st.get("odm") == "done" and st.get("detect") == "done" and all(v in ("done", "skip") for v in st.values())
              and mid and mid[0].get("now") == "odm" and mid[0]["stages"].get("detect") == "done" and mid[0]["stages"].get("odm") == "running",
              f"{jp} / {mid}")
        # 메모리가 모자라면 겹쳐 돌리지 않음: ODM 은 탐지 뒤에 ODM 전체(--redo odm 이면 처음부터), sfm 은 탐지 뒤에 차례대로
        bc.free_mb = lambda: 100.0
        m1 = go(args_for("overlap", work=str(tmp / "w_low"), odm_root=str(tmp / "odm_low")))
        m2 = go(args_for("overlap", work=str(tmp / "w_low"), odm_root=str(tmp / "odm_low"), redo="odm"))
        m3 = go(args_for("overlap", work=str(tmp / "w_lows"), odm_root=str(tmp / "odm_lows"), model3d="sfm"))
        bc.free_mb = lambda: 8000.0
        check("순서 overlap: 시작할 때 남은 메모리가 모자라면 겹쳐 돌리지 않고 탐지 뒤에 3D (ODM 전체·--redo 면 처음부터, sfm 은 차례대로)",
              m1 == ["scan", "gps", "odm 준비", "detect", "bat gpu 이어붙임", "odm 그래픽카드 단계"]
              and m2 == ["odm 준비", "detect", "bat gpu 처음부터 이어붙임", "odm 그래픽카드 단계"]
              and m3 == ["scan", "gps", "detect", "sfm 차례대로"], f"{m1} / {m2} / {m3}")
        # --model3d sfm: 3D 전체(sfm_only)를 뒤에서, 끝나면 세운 모델을 odm_project.txt 에
        s1 = go(args_for("overlap", work=str(tmp / "w_sfm"), odm_root=str(tmp / "odm_sfm"), model3d="sfm"))
        saved_p = (tmp / "w_sfm" / "HC-T1-SB" / "odm_project.txt").read_text(encoding="utf-8")
        cmd_s = state["bg"].cmd if state["bg"] else []
        check("순서 overlap + --model3d sfm: sfm_only 전체를 메모리 지킴과 함께 뒤에서, 탐지 뒤에 기다려 세운 모델을 적어 둠",
              s1 == ["scan", "gps", "3d-cpu 시작", "detect (3D CPU 와 같이)", "3d-cpu 기다림"]
              and any(c.endswith("sfm_only.py") for c in cmd_s) and "--join-pass" in cmd_s and state["bg"].guard == bc.OVERLAP_PAUSE_MB
              and Path(saved_p) == tmp / "odm_sfm" / "pieces" / "hc_t1_sb", f"{s1} / {saved_p}")
    finally:
        for k, v in real.items():
            setattr(bc, k, v)
        if real_check is not None:
            sys.modules["odm_check"] = real_check
        else:
            sys.modules.pop("odm_check", None)
        shutil.rmtree(tmp, ignore_errors=True)
    # 기본 ODM bat 은 예전 run_odm 과 같은 글 (탐지 먼저·겹쳐 돌리기를 넣으며 run_odm 을 나눔), CPU 단계는 --end-with opensfm·다른 bat 이름,
    # 그래픽카드 단계는 --rerun-all·--end-with 없이 로그를 이어 붙임. ODM bat 은 ASCII 라 사용자 임시 폴더에 한글이 있으면 공용 폴더에
    tdir = tempfile.gettempdir() if tempfile.gettempdir().isascii() else os.environ.get("PUBLIC", "C:\\Users\\Public")
    tmp = Path(tempfile.mkdtemp(prefix="odmbat_", dir=tdir))
    try:
        proj = tmp / "hc_t1_sb"
        proj.mkdir()
        photos = [{"name": "a.JPG", "model": "모르는카메라", "make": "", "focal_mm": 35.0, "focal35": None, "width_px": 100, "height_px": 80}]
        oldlog = bc.log
        bc.log = lambda m: None
        try:
            bat0, lg = bc.odm_script(photos, proj, "C:\\ODM", rebuild=True)
            want = "\r\n".join(["@echo off", "set ODM_NONINTERACTIVE=1", "cd /d C:\\ODM", "call C:\\ODM\\win32env.bat",
                                f"python -X utf8 C:\\ODM\\run.py --project-path {proj.parent} {proj.name} "
                                + " ".join(str(o) for o in list(bc.ODM_OPTS) + ["--geo", proj / "geo.txt", "--rerun-all"]) + f" > {lg} 2>&1",
                                "exit /b %ERRORLEVEL%", ""])
            # 예전 run_odm 도 write_text("\r\n".join(...)) 라 Windows 에서는 줄 끝이 \r\r\n (cmd 는 그대로 읽음) - 바이트로 견줌
            same = (bat0.name == "run_hc_t1_sb.bat" and bat0.read_bytes() == want.replace("\n", os.linesep).encode("ascii")
                    and lg.name == "hc_t1_sb_odm.log")
            bat1, _ = bc.odm_script(photos, proj, "C:\\ODM", rebuild=True, end_with="opensfm")
            bat2, _ = bc.odm_script(photos, proj, "C:\\ODM", append=True)
            t1, t2 = bat1.read_text(encoding="ascii"), bat2.read_text(encoding="ascii")
        finally:
            bc.log = oldlog
        check("ODM bat: 기본은 예전과 같은 글, CPU 단계는 --rerun-all --end-with opensfm (다른 bat), 그래픽카드 단계는 둘 다 없이 로그 이어 붙임",
              same and bat1.name == "run_hc_t1_sb_opensfm.bat" and "--rerun-all" in t1 and "--end-with opensfm >" in t1
              and "--end-with" not in t2 and "--rerun-all" not in t2 and f">> {lg}" in t2 and bat2.name == "run_hc_t1_sb.bat")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # ODM 이 --end-with·--rerun-all·--max-concurrency 를 바꿔도 '옵션이 바뀌어 처음부터'로 보지 않는지 (config.rerun_stages 가 None) - 설치돼 있을 때만
    cfg = Path("C:/ODM/opendm/config.py")
    if cfg.exists():
        txt = cfg.read_text(encoding="utf-8", errors="replace")
        check("ODM: --end-with·--rerun-all 을 바꿔 다시 불러도 끝난 단계를 다시 하지 않음 (ODM 의 rerun_stages 가 None)",
              all(re.search(rf"'{k}':\s*None", txt) for k in ("end_with", "rerun_all", "max_concurrency")))
    # 진짜 뒤 작업: 낮은 우선순위로 뜨고 자식도 물려받음, 기다리면 종료 코드·걸린 시간, kill 은 무리째
    import psutil
    code = ("import subprocess,sys,time; c=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)']); "
            "print(c.pid, flush=True); time.sleep(float(sys.argv[1]))")
    tmp = Path(tempfile.mkdtemp(prefix="bg_"))
    try:
        bg = bc.Background([sys.executable, "-c", code, "1.5"], tmp / "bg.log")
        time.sleep(0.8)
        pr = psutil.Process(bg.p.pid)
        nice = pr.nice()
        knice = [c.nice() for c in pr.children(recursive=True)]
        alive = bg.running()
        rc = bg.wait()
        child = int((tmp / "bg.log").read_text(encoding="utf-8").split()[0])
        if psutil.pid_exists(child):
            psutil.Process(child).kill()
        bg2 = bc.Background([sys.executable, "-c", code, "30"], tmp / "bg2.log")
        time.sleep(0.8)
        kids2 = [c.pid for c in psutil.Process(bg2.p.pid).children(recursive=True)]
        t0 = time.time()
        bg2.kill()
        time.sleep(0.3)
        gone = not any(psutil.pid_exists(k) and psutil.Process(k).status() != psutil.STATUS_ZOMBIE for k in kids2)
        check("뒤 작업(Background): 낮은 우선순위로 뜨고 자식도 물려받음, 기다리면 종료 코드·시간, 멈추면 자식까지",
              alive and rc == 0 and nice == psutil.BELOW_NORMAL_PRIORITY_CLASS and knice and all(k == psutil.BELOW_NORMAL_PRIORITY_CLASS for k in knice)
              and bg.seconds >= 1.0 and gone and time.time() - t0 < 10, f"nice {nice}, kids {knice}, rc {rc}, gone {gone}")
        # 메모리 지킴: 남은 메모리가 늘 '아래 값' 밑이면(시험이라 아주 큰 값) 두 번 확인 뒤 멈춰 두고(글자 수가 늘지 않음), wait() 가 다시 돌려 끝까지
        tick = tmp / "tick.txt"
        code2 = (f"import time\nfor i in range(40):\n    open(r'{tick}', 'a').write('x')\n    time.sleep(0.05)\n")
        oldlog = bc.log
        bc.log = lambda m: None
        try:
            bg3 = bc.Background([sys.executable, "-c", code2], tmp / "bg3.log", guard=(10 ** 9, 10 ** 9 + 1, 0.2))
            time.sleep(1.2)
            n1 = tick.stat().st_size if tick.exists() else -1
            time.sleep(0.8)
            n2 = tick.stat().st_size if tick.exists() else -1
            was_paused = bg3.paused
            rc3 = bg3.wait()
            n3 = tick.stat().st_size if tick.exists() else -1
        finally:
            bc.log = oldlog
        check("뒤 작업 메모리 지킴: 남은 메모리가 모자라면 무리째 멈춰 두고(끊지 않음), 기다릴 때 다시 돌려 끝까지 마침",
              was_paused and bg3.pauses == 1 and 0 < n1 == n2 < 40 and rc3 == 0 and n3 == 40 and not bg3.paused, f"{n1}, {n2}, {n3}, {bg3.pauses}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_stage_order_whole():
    """30 --order overlap-all (bridgecrack, 11/28 밤): 이 PC 의 ODM 은 고밀도 점군도 그래픽카드를 쓰지 않아(ODM 폴더의 CUDA 대역 nvcuda.dll)
    ODM 전체를 탐지와 같이 뒤에서 돌린다. 대역이 없는 설치면 overlap 처럼 CPU 단계만, 메모리가 모자라면 탐지 뒤에 ODM 전체."""
    import json
    import types
    import bridgecrack as bc
    tmp = Path(tempfile.mkdtemp(prefix="orderall_"))
    real = {k: getattr(bc, k) for k in ("scan", "fix_gps", "run", "run_odm", "odm_prepare", "odm_script", "odm_run_bat", "Background", "log",
                                        "free_mb", "odm_densify_gpu")}
    real_check = sys.modules.get("odm_check")
    ev, st, lines = [], {}, []
    ODM_FILES = ("opensfm/reconstruction.json", "odm_meshing/odm_mesh.ply", "odm_texturing/odm_textured_model_geo.obj")

    def mk(root, rels):
        for r in rels:
            (root / r).parent.mkdir(parents=True, exist_ok=True)
            (root / r).write_text("x", encoding="utf-8")

    class Bg:  # 뒤 작업 흉내: 기다릴 때 CPU 단계 bat(cpu.bat)이면 reconstruction.json 만, ODM 전체 bat(odm.bat)이면 ODM 결과 모두
        def __init__(self, cmd, logfile=None, low=True, guard=None):
            self.cmd, self.alive, self.seconds, self.pauses, self.guard = [str(c) for c in cmd], True, 1.0, 0, guard
            ev.append("뒤 시작 " + Path(self.cmd[-1]).stem)

        def running(self):
            return self.alive

        def wait(self):
            if self.alive:
                ev.append("뒤 기다림")
                mk(st["proj"], ODM_FILES if self.cmd[-1].endswith("odm.bat") else ODM_FILES[:1])
            self.alive = False
            return 0

        def kill(self):
            self.alive = False
            return 1

    def fake_run(cmd, logfile, timeout=None, **kw):
        cmd = [str(c) for c in cmd]
        assert any(c.endswith("crack_pipeline.py") for c in cmd), cmd
        b = st.get("bg")
        ev.append("detect" + (" (뒤와 같이)" if b is not None and b.alive else ""))
        mk(Path(cmd[cmd.index("--out") + 1]), [f"{st['elem']}_cracks.json"])

    def fake_bg(cmd, logfile=None, low=True, guard=None):
        st["bg"] = Bg(cmd, logfile, low, guard)
        return st["bg"]

    def fake_script(photos, proj, odm_dir, rebuild=False, end_with=None, append=False):
        ev.append("bat " + ("cpu" if end_with else "전체") + (" 처음부터" if rebuild else "") + (" 이어붙임" if append else ""))
        return proj.parent / ("cpu.bat" if end_with else "odm.bat"), proj.parent / "odm.log"

    def fake_bat(bat):
        ev.append("odm 차례대로")
        mk(st["proj"], ODM_FILES)
        return 0

    def args_for(tag, **kw):
        a = types.SimpleNamespace(work=str(tmp / f"w_{tag}"), odm_project=None, odm_root=str(tmp / f"odm_{tag}"), model3d="odm",
                                  redo=None, until="detect", order="overlap-all", model="m.pt", conf="0.1", verifier="none", odm="C:/ODM",
                                  yaw_offset=0, qr=None, tag_size_mm="")
        for k, v in kw.items():
            setattr(a, k, v)
        return a

    def go(a, elem="HC-T1-SB"):
        ev.clear()
        st["elem"], st["bg"] = elem, None
        st["proj"] = Path(a.odm_root) / elem.lower().replace("-", "_")
        bc.analyse(tmp / "photos", elem, a)
        return list(ev)

    def fake_scan(folder, work):
        ph = [{"name": "a.JPG", "gps_std_m": 1.0, "model": "x"}]
        (work / "photos.json").write_text(json.dumps(ph), encoding="utf-8")
        return ph

    try:
        (tmp / "photos").mkdir()
        bc.scan = fake_scan
        bc.fix_gps = lambda photos, work: (work / "geo.txt").write_text("EPSG:4326\n", encoding="utf-8")
        bc.run, bc.odm_script, bc.odm_run_bat, bc.Background = fake_run, fake_script, fake_bat, fake_bg
        bc.run_odm = lambda *a, **k: ev.append("run_odm")  # overlap-all 에서는 쓰이지 않아야 함
        bc.odm_prepare = lambda folder, photos, work, proj: ev.append("odm 준비")
        bc.log = lambda m: lines.append(m)
        bc.free_mb = lambda: 8000.0  # 이 PC 의 지금 남은 메모리와 상관없이
        sys.modules["odm_check"] = types.SimpleNamespace(check=lambda proj: {"note": "3D 모델 점검: 시험"})
        bc.odm_densify_gpu = lambda odm_dir: False  # 이 PC: 고밀도 점군이 CPU
        w1 = go(args_for("a"))
        again = go(args_for("a"))
        w2 = go(args_for("a", redo="odm"))
        bc.odm_densify_gpu = lambda odm_dir: True  # 대역이 없는 설치 -> overlap 과 같음
        w3 = go(args_for("b"))
        bc.odm_densify_gpu = lambda odm_dir: False
        bc.free_mb = lambda: 100.0
        w4 = go(args_for("c"))
        bc.free_mb = lambda: 8000.0
        check("순서 overlap-all: ODM 전체를 뒤에서 띄운 채 탐지, 탐지 뒤에는 기다리기만 (ODM 을 다시 부르지 않음), 다시 실행하면 모두 건너뜀, "
              "--redo odm 이면 ODM 전체를 처음부터",
              w1 == ["odm 준비", "bat 전체", "뒤 시작 odm", "detect (뒤와 같이)", "뒤 기다림"] and again == []
              and w2 == ["odm 준비", "bat 전체 처음부터", "뒤 시작 odm", "detect (뒤와 같이)", "뒤 기다림"], f"{w1} / {again} / {w2}")
        check("순서 overlap-all: 고밀도 점군이 그래픽카드를 쓸 수 있는 설치면 overlap 처럼 CPU 단계만, 메모리가 모자라면 탐지 뒤에 ODM 전체",
              w3 == ["odm 준비", "bat cpu", "뒤 시작 cpu", "detect (뒤와 같이)", "뒤 기다림", "bat 전체 이어붙임", "odm 차례대로"]
              and w4 == ["odm 준비", "detect", "bat 전체 이어붙임", "odm 차례대로"], f"{w3} / {w4}")
    finally:
        for k, v in real.items():
            setattr(bc, k, v)
        if real_check is not None:
            sys.modules["odm_check"] = real_check
        else:
            sys.modules.pop("odm_check", None)
        shutil.rmtree(tmp, ignore_errors=True)
    # 대역 nvcuda.dll 알아보기: 작은 파일(대역)이면 그래픽카드 못 씀, 없거나 진짜 크기면 쓸 수 있다고 봄
    tmp = Path(tempfile.mkdtemp(prefix="stub_"))
    try:
        b = tmp / "SuperBuild" / "install" / "bin"
        b.mkdir(parents=True)
        none = bc.odm_densify_gpu(tmp)
        (b / "nvcuda.dll").write_bytes(b"x" * 19968)
        small = bc.odm_densify_gpu(tmp)
        (b / "nvcuda.dll").write_bytes(b"x" * 2_000_000)
        big = bc.odm_densify_gpu(tmp)
        here = Path("C:/ODM/SuperBuild/install/bin/nvcuda.dll")
        check("ODM 고밀도 점군 그래픽카드: ODM 폴더의 nvcuda.dll 이 작은 대역이면 못 씀, 없거나 진짜 크기면 쓸 수 있다고 봄 (이 PC 설치와도 맞음)",
              none and not small and big and (not here.exists() or bc.odm_densify_gpu("C:/ODM") == (here.stat().st_size >= 1_000_000)),
              f"{none} {small} {big}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_ref3d():
    """33 성과품 3D 꺼내기 (tools/ref3d_from_sm.py, 11/30): 균열 둘레(초점 상자)에 걸치는 노드만 더 깊은 단계로 - 면 수 상한을 넘으면 바깥과 같은
    단계, 텍스처의 빈 곳(검정)은 둘레 색으로 메우고 쓰인 곳(UV 삼각형 안)은 그대로."""
    import io
    import sqlite3
    import struct
    from PIL import Image
    sys.path.insert(0, str(HERE / "tools"))
    import ref3d_from_sm as R3
    tmp = Path(tempfile.mkdtemp(prefix="ref3d_"))
    try:
        con = sqlite3.connect(tmp / "toy.3sm")
        con.executescript("create table SMMasterHeader (RootNodeId int, GCS text);"
                          "create table SMNodeHeader (NodeId int, ParentNodeId int, Resolution int, NbFaceIndexes int, TexID int, Extent blob);")
        con.execute("insert into SMMasterHeader values (1, '')")
        # 번호: (부모, 깊이, 면 수, 범위) - 뿌리 1, 그 아래 2(초점 쪽)·3, 2 아래 4(초점)·5, 3 아래 6·7
        N = {1: (-1, 0, 10, (0, 0, 0, 10, 10, 10)), 2: (1, 1, 20, (0, 0, 0, 5, 10, 10)), 3: (1, 1, 20, (5, 0, 0, 10, 10, 10)),
             4: (2, 2, 40, (0, 0, 0, 5, 5, 10)), 5: (2, 2, 40, (0, 5, 0, 5, 10, 10)), 6: (3, 2, 40, (5, 0, 0, 10, 5, 10)),
             7: (3, 2, 40, (5, 5, 0, 10, 10, 10))}
        for nid, (par, res, nf, e) in N.items():
            con.execute("insert into SMNodeHeader values (?,?,?,?,?,?)", (nid, par, res, 3 * nf, -1, struct.pack("<6d", *map(float, e))))
        con.commit()
        lo, hi, flo, fhi = np.zeros(3), np.full(3, 10.0), np.zeros(3), np.full(3, 2.0)
        a = R3.choose_nodes(con, lo, hi, 45, flo, fhi, 45)
        b = R3.choose_nodes(con, lo, hi, 45, flo, fhi, 30)
        c = R3.choose_nodes(con, lo, hi, 45)
        con.close()
        check("성과품 3D: 균열 둘레에 걸치는 노드만 더 깊은 단계로 (바깥은 그대로), 상한을 넘으면 바깥과 같은 단계",
              (sorted(a[0]), a[1], a[2]) == ([3, 4, 5], 1, 2) and (sorted(b[0]), b[1], b[2]) == ([2, 3], 1, 1)
              and (sorted(c[0]), c[1], c[2]) == ([2, 3], 1, 1), f"{sorted(a[0])} {a[1:3]} / {sorted(b[0])} {b[1:3]} / {sorted(c[0])}")
        # 텍스처: 왼쪽 아래 삼각형만 쓰임 (밝은 회색), 나머지는 검정 -> 메운 뒤 검정이 없어지고 쓰인 곳 색은 그대로
        im = np.zeros((64, 64, 3), np.uint8)
        yy, xx = np.mgrid[0:64, 0:64]
        used = (xx + (63 - yy)) < 40  # v=0 이 그림 아래: 그림 왼쪽 아래 삼각형
        im[used] = (180, 170, 160)
        UV = np.array([[0.0, 0.0], [40 / 64, 0.0], [0.0, 40 / 64]])
        out = np.asarray(Image.open(io.BytesIO(R3.pad_texture(Image.fromarray(im), UV, np.array([[0, 1, 2]]), 64))).convert("RGB"), float)
        inner = (xx + (63 - yy)) < 34
        check("성과품 3D: 텍스처 빈 곳(검정)을 둘레 색으로 메움, 쓰인 곳은 그대로",
              out[~used].min() > 120 and abs(out[inner] - np.array([180, 170, 160])).max() < 12,
              f"빈 곳 최소 {out[~used].min():.0f}, 쓰인 곳 최대 차 {abs(out[inner] - np.array([180, 170, 160])).max():.0f}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_empty_masks():
    """34 탐지 조각 합치기가 마스크 0개짜리 결과(masks 는 있으나 n=0)에서 멈추지 않고, 마스크 있는 조각은 그대로 합침 (12/1)."""
    import types
    import torch
    import crack_pipeline as cp

    def res(n, t=8):
        m = torch.zeros((n, t, t))
        if n:
            m[0, 2:4, 2:6] = 1
        return types.SimpleNamespace(masks=types.SimpleNamespace(data=m), boxes=types.SimpleNamespace(conf=torch.full((n,), 0.7)))

    class M:
        def predict(self, tiles, **k):
            return [res(0 if i % 2 else 1) for i in range(len(tiles))] + [types.SimpleNamespace(masks=None, boxes=None)][:0]

    img = np.zeros((16, 16, 3), np.uint8)
    try:
        full, confs = cp.tiled_mask(M(), img, 8, 0, 8, 0.1, "cpu")
        ok = full.sum() == 2 * 8 and abs(confs.max() - 0.7) < 1e-6
        detail = f"마스크 화소 {int(full.sum())}, 최대 conf {confs.max():.2f}"
    except Exception as e:  # noqa: BLE001
        ok, detail = False, repr(e)
    check("탐지 조각 합치기: 마스크 0개짜리 결과는 건너뛰고 나머지는 그대로", ok, detail)


def test_odm_camera_prior():
    """32 ODM 을 같은 프로젝트로 다시 불러도 처음부터 하지 않게 (bridgecrack.camera_json, 11/28 밤): ODM 은 실행할 때 cameras 에 *_prior 짝을
    더해(opendm/camera.py, 짝이 없을 때만) options.json 에 남기고, 다음 실행에서 짝이 없는 cameras 를 '바뀜'으로 보고 dataset 부터 다시 했다
    (r2 overlap 실측: 'Rerunning from: dataset', 'cameras ... [changed]'). 짝을 미리 같은 값으로 넣어 두면 ODM 이 더할 것이 없음.
    뒤 작업 시간(Background.seconds)은 기다리기 시작한 때가 아니라 실제로 끝난 때까지."""
    import json
    import time
    import bridgecrack as bc
    tmp = Path(tempfile.mkdtemp(prefix="campr_"))
    try:
        photos = [{"name": "a.JPG", "model": "ZenmuseP1", "make": "DJI", "focal_mm": 35.0, "focal35": None, "width_px": 8192, "height_px": 5460}]
        ok = bc.camera_json(photos, tmp / "c.json")
        cams = json.load(open(tmp / "c.json", encoding="utf-8"))
        fields = ["focal", "focal_x", "focal_y", "c_x", "c_y", "k1", "k2", "p1", "p2", "k3"]
        after = json.loads(json.dumps(cams))  # ODM(get_opensfm_camera_models)이 하는 일 그대로: 짝이 없으면 같은 값으로 더함
        for cam in after.values():
            for k in list(cam):
                if k in fields and k + "_prior" not in cam:
                    cam[k + "_prior"] = cam[k]
        pairs = bool(cams) and all(c[k + "_prior"] == c[k] for c in cams.values() for k in fields if k in c)
        src = Path("C:/ODM/opendm/camera.py")
        odm_same = not src.exists() or "not param_prior in camera" in src.read_text(encoding="utf-8", errors="replace")
        check("ODM 카메라: fixed_cameras.json 에 *_prior 짝이 같은 값으로 들어 있어 ODM 이 고칠 것이 없음 (다시 불러도 'cameras 바뀜'으로 처음부터 하지 않음)",
              ok and pairs and after == cams and odm_same, str(list(cams.values())[0] if cams else cams))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    tmp = Path(tempfile.mkdtemp(prefix="bgend_"))
    try:
        bg = bc.Background([sys.executable, "-c", "import time; time.sleep(0.3)"], tmp / "b.log")
        time.sleep(3.0)
        rc = bg.wait()
        check("뒤 작업 시간: 기다리기 시작한 때가 아니라 실제로 끝난 때까지 (0.3초 작업을 3초 뒤에 기다려도 2초 안쪽)",
              rc == 0 and bg.seconds is not None and bg.seconds < 2.0, f"{bg.seconds}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    test_width()
    test_small_things()
    test_rule()
    test_group_folders()
    test_verdict_match()
    test_reproject()
    test_odm_check()
    test_report_text()
    test_depth_plan()
    test_label_kinds()
    test_label_queue()
    test_same_crack_split()
    test_leak_free()
    test_picked_split()
    test_pen()
    test_pen_api()
    test_share_kinds()
    test_width_rule()
    test_sfm_model_pick()
    test_boot()
    test_coverage()
    test_merge()
    test_obs_check()
    test_draw_merge()
    test_review_order()
    test_review()
    test_split()
    test_georef()
    test_paths()
    test_cracks_io()
    test_set_tools_stream()
    test_detect_partial()
    test_piece_align()
    test_sm_to_obj()
    test_joint_lines()
    test_app_screen()
    test_old_screens()
    test_surface_review()
    test_stage_order()
    test_report_model()
    test_stage_order_whole()
    test_confirmed_recheck()
    test_human_recheck()
    test_odm_camera_prior()
    test_ref3d()
    test_empty_masks()
    if "--slow" in sys.argv:
        test_tiled_mask_slow()
        test_verifier_crop_slow()
    print(f"\n{'모두 통과' if not FAILS else f'실패 {len(FAILS)}개: ' + ', '.join(FAILS)}")
    sys.exit(1 if FAILS else 0)
