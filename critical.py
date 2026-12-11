r"""
주요 균열 고르기·집계: 아주 작은 균열은 빼고 점검에 중요한 균열만

  python critical.py runs\<부재코드> [--drawing]
  -> 결과\<부재>_주요균열.xlsx (주요 균열 · 확인 후보 · 면별 집계, 균열 중심의 한국 TM 좌표 X·Y),
     결과\<부재>_주요균열.json (QGIS 강조 표시용 번호 목록), --drawing 이면 주요 균열만 그린 외관조사망도도

기준은 프로그램 폴더의 주요균열_기준.json (관리 화면 '주요 균열' 탭에서 바꿀 수 있음). 기본값:
  주요 균열 = 판정 '균열'(검증기가 확신) + 길이 0.5 m 이상 + 사진 2장 이상에서 확인 + 추정 최대폭 0.3 mm 이상
  확인 후보 = 판정 '검토필요'지만 길이 1.0 m 이상 + 사진 3장 이상 (사람이 봐야 주요 균열인지 앎)
- 폭 0.3 mm 는 세부지침 상태평가 기준표에서 콘크리트 교각·RC 거더·RC 바닥판 균열폭의 b/c 경계 (0.3 mm 이상이면 c 이하, PSC 부재는
  c/d 경계 - 2026.1 판 원문, docs\펜_기준표_1119. 11/19 전에는 '세부지침의 보수 검토 기준'이라 적었으나 원문에서 그 말은 못 찾음).
  이 사진들은 1픽셀이 0.5~1 mm 라 픽셀 수로 잰 폭으로는 걸러지지 않아서,
  11/10 부터 밝기로 픽셀보다 가는 폭까지 잰 추정 최대폭(crack_width.py)에 기준을 적용한다. 추정은 넓은 쪽(안전 쪽)으로
  나오는 편이다. 길이·사진 수는 되는데 폭 때문에 빠진 균열(사람이 확인한 것 포함)은 엑셀 '폭 0.3 mm 미만' 시트에 남긴다.
- 사람 검수(critical_review.py 묶음의 labels.json)가 있으면 그대로 따른다: '아님'은 빼고, '균열'이면 확인 후보도 주요 균열로.
- 다시 분석해 번호가 바뀌어도 앞선 검수를 이어받는다 (판정 누적): 같은 결과면 번호로, 아니면 검수한 사진의 같은 자리에서
  잡힌 균열로, 그래도 없으면 같은 3D 모델 위의 같은 위치로. 검수끼리 엇갈린 곳과, 전에 '균열'이었는데 이번에 못 찾은
  것은 엑셀의 '판정 엇갈림'·'이전 확정·이번 없음' 시트에 남긴다 (사람이 다시 확인).
- 곧은 이음선 (11/26 교수님 피드백, joint_lines.py): 길고 자로 그은 듯 곧은 가로·세로 선(시공 이음·거푸집 이음·면 경계)은
  균열이 아니라서 주요 균열·확인 후보에서 빼고 엑셀 '곧은 이음선으로 뺀 것' 시트에 남긴다. 사람이 '균열'로 판정한 선은 빼지 않고
  '곧은 선·사람 균열' 시트에 따로 적는다 (사용자: '균열인 건 빼면 안 됨').
"""
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from crack_width import best_width, width_class  # noqa: E402
import joint_lines  # noqa: E402

DATA = HERE / "retrain" / "data"
RULES = HERE / "주요균열_기준.json"
# 12/1 사용자 '균열의 길이보단 폭이 제일 중요하고 크리티컬하니까 주요 균열엔 폭이 0.2 mm 이상을 기준으로': 길이 조건을 없애고(0) 폭 0.2 mm.
# 그 전 = 길이 0.5 m · 폭 0.3 mm. 사진 2장 이상(여러 사진에서 같은 균열로 확인)은 그대로. 확인 후보 기준(길이 1 m·사진 3장)도 그대로
DEFAULT = {"min_length_m": 0.0, "min_width_mm": 0.2, "min_photos": 2, "status": "균열",
           "review_min_length_m": 1.0, "review_min_photos": 3}
FACE_KO = {"N": "북측면", "NE": "북동측면", "E": "동측면", "SE": "남동측면", "S": "남측면", "SW": "남서측면",
           "W": "서측면", "NW": "북서측면", "T": "상면", "B": "하면"}
HUMAN_KO = {"yes": "균열 맞음", "no": "아님"}


def rules():
    r = {**DEFAULT, **joint_lines.DEFAULT}  # 곧은 이음선 기준(joint_*)은 관리 화면에 없지만 기준 파일에 적으면 바뀜
    if RULES.exists():
        r.update(json.load(open(RULES, encoding="utf-8")))
    return r


def save_rules(r):
    keep = list(DEFAULT) + list(joint_lines.DEFAULT)
    json.dump({k: r[k] for k in keep if k in r}, open(RULES, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def classify(c, r):
    """'주요' / '후보' / None. 폭은 추정 최대폭(밝기 기반, 픽셀보다 가는 폭까지; 없으면 예전 픽셀 폭)으로 본다 (11/10)."""
    big = c["length_m"] >= r["min_length_m"] and c.get("photos", 1) >= r["min_photos"] and \
        best_width(c) >= r["min_width_mm"]
    if big and (r["status"] != "균열" or c["status"] == "균열"):
        return "주요"
    # 확인 후보도 폭 기준을 넘는 것만 (사람이 '균열'이라 하면 주요가 되므로 폭이 모자란 것을 물어볼 필요가 없음)
    if c["status"] != "균열" and c["length_m"] >= r["review_min_length_m"] and c.get("photos", 1) >= r["review_min_photos"] \
            and best_width(c) >= r["min_width_mm"]:
        return "후보"
    return None


MATCH_VERSION = 9  # 이어받기 규칙을 바꾸면 올림 (저장해 둔 이어받기 결과를 다시 계산하게. 11/10: 4 는 중간 규칙이 남긴 저장 결과라 건너뜀.
#                    11/15: 7 = 묶음 순서를 labels.json 수정 시각 대신 묶음 번호로, review_order.
#                    8 = 다른 ODM 프로젝트로 만든 검수 타일도 3D 로 이어받음 (_Target.reproject)
#                    12/1: 9 = 다시 보기 타일(replaces)이 판정한 예전 타일은 뺌)


def review_order(sets):
    """검수 묶음을 검수한 차례대로 = 묶음 번호 r<N> 순 (번호는 만든 순서, retrain/loop.next_round). 번호가 없는 폴더는 맨 뒤.
    human() 에서 나중 묶음의 판정이 앞 묶음을 덮는다.
    11/15 까지는 labels.json 수정 시각 순이었다. 그래서 옛 묶음에 판정을 나중에 합치면(팀장 최종 결정, 모르겠음 다시 보기)
    그 옛 묶음이 '나중 검수'가 되어 새 묶음의 판정을 덮었다."""
    def key(d):
        m = re.match(r"r(\d+)_", Path(d).name)
        return (0, int(m.group(1)), Path(d).name) if m else (1, 0, Path(d).name)
    return sorted(sets, key=key)
TOL_PX = 10  # 같은 사진에서 같은 균열로 보는 중심선 거리 (px)
TILE = 640  # 검수 타일 크기 (critical_review.TILE)
# 그물에서 나눈 조각은 검수 타일에 보였던 부분을 기준으로 판정을 이어받는다 (11/10, v6): 옛 선 위에 놓이고(80 %) 보였던
# 부분의 VIS_MIN 이상을 덮거나, '균열' 판정이면 보였던 부분의 30 % 이상을 덮는 조각 (같은 균열을 더 길게 잡은 것).
# 2D 그물 검출을 갈림점에서 나누면(crack_split.py) 예전에 한 덩어리로 판정한 그물이 여러 조각이 되는데, 타일 밖의
# 조각(사람이 본 적 없는 이음선 등)까지 같은 판정을 받지 않게. 나누지 않은 검출(split_from 없음)은 v3 그대로 -
# 처음에는 모든 검출에 적용했더니 나누기 전 결과에서도 P2 19개·S1 41개 균열의 판정이 끊겼다 (타일 밖으로 이어진 같은 균열에
# 판정을 넓혀 주던 것). VIS_MIN 은 처음 0.25 였는데 P2 시험에서 확정 판정 2개가 끊겼다: 보였던 부분이 작은 조각 3~5개로
# 나뉘어 조각마다 13~24 % 씩만 덮음 (합치면 절반 넘음). 0.1 로 낮춤 - 타일 밖 조각은 0 % 라 여전히 막힌다.
VIS_MIN = 0.1
TOL_3D = 0.05  # 같은 3D 모델에서 같은 균열로 보는 거리 (m) - 3D 통합에서 일부만 찍힌 균열을 붙이는 거리(--merge-attach-tol)와 같은 값


def _near(a, b, tol):
    """a 의 점마다 b 의 어느 점에서 tol 이내인지 (bool 배열)."""
    import numpy as np
    from scipy.spatial import cKDTree
    if not len(a) or not len(b):
        return np.zeros(len(a), bool)
    return np.isfinite(cKDTree(b).query(a, distance_upper_bound=tol)[0])


def line_hits(old, cands, v, tol, vis=None):
    """사람이 판정 v('yes'/'no')를 내린 옛 선(old: 중심선 점 배열)을 이어받을 새 선들.
    cands = [(열쇠, 새 선 점 배열, 그물에서 나눈 조각인지)], vis = 옛 선 점마다 검수 타일에 보였는지 (bool, 모르면 None).
    돌려주는 값: (맞은 열쇠 목록 - 맞은 것을 합쳐 옛 선의 30 % (나눈 조각이 맞았으면 보였던 부분의 30 % 도 됨)를 못 덮으면 빈 목록,
    옛 선 위에 있지만 타일에 거의 안 보여서 뺀 나눈 조각이 있었는지).
    규칙 (v6, MATCH_VERSION 참고): 새 선의 80 % 가 옛 선 위면 같은 균열 조각, '균열' 판정은 옛 선을 30 % 이상 덮는 더 긴 것도.
    나눈 조각은 타일에 보였던 부분 기준: (80 % 위 + 보였던 부분의 VIS_MIN 이상) 또는 ('균열' + 보였던 부분 30 % 이상).
    3D 단계 이어받기(_Target.match)와 2D 단계 사람 확인 자리 살리기(crack_pipeline.rescue_confirmed)가 같이 쓴다 (11/11) -
    둘이 다른 규칙이면 이어받기로는 '균열'을 받을 조각을 2D 에서 버려 확정 판정이 끊길 수 있다."""
    import numpy as np
    hit, cov, split_hit, hidden = [], np.zeros(len(old), bool), False, False
    seen = vis is not None and vis.any()
    for key, new, piece in cands:
        on, oc = _near(new, old, tol), _near(old, new, tol)
        v3 = on.mean() >= 0.8 or (v == "yes" and oc.mean() >= 0.3)  # 같은 균열을 더 길게 잡은 것도 균열
        if piece and seen:  # 그물에서 나눈 조각: 타일에 보였던 부분 기준
            seen_part = (oc & vis).sum() / vis.sum()
            if not ((on.mean() >= 0.8 and seen_part >= VIS_MIN) or (v == "yes" and seen_part >= 0.3)):
                hidden |= v3  # 옛 선 위에 있지만 검수 타일에 (거의) 안 보였음: 사람이 본 적 없음
                continue
        elif not v3:
            continue
        hit.append(key)
        cov |= oc
        split_hit |= piece
    # 옛 선 전체의 30 % (11/8 규칙), 나눈 조각이면 타일에 보였던 부분의 30 % 를 덮어도 됨 (큰 그물의 한 조각)
    ok = hit and (cov.mean() >= 0.3 or (split_hit and seen and (cov & vis).sum() >= 0.3 * vis.sum()))
    return (hit if ok else []), hidden


class _Target:
    """판정을 붙일 지금 결과: 3D 균열, 사진별 2D 중심선, 2D -> 3D 연결(cracks_3d 의 members)."""

    def __init__(self, elem, cracks, work):
        self.elem, self.work = elem, work
        self.byid = {c["id"]: c for c in cracks}
        self.owner = {(p, s): c["id"] for c in cracks for p, s in c.get("members", ())}
        odm = work / "odm_project.txt"
        self.odm = odm.read_text(encoding="utf-8").strip() if odm.exists() else None
        self._skel = self._pts = self._model = None
        self._rot = {}  # 사진 -> 180° 돌려 잰 사진인지 (2D 결과의 rotated_180)

    def skel(self, photo):
        import numpy as np
        if self._skel is None:
            self._skel = {}
            d2 = self.work / "2d" / f"{self.elem}_cracks.json"

            # 사진 한 장씩 읽으면서 중심선을 한 점 걸러 배열로 줄이고 나머지는 버림 (cracks_io, 11/17 - 통째로 읽으면 예전 P2 결과도
            # 메모리 4 GB 넘고, 전체 사진 결과 1.5 GB 는 읽을 수 없음)
            if self.owner and d2.exists():
                import cracks_io
                for ph in cracks_io.iter_photos(d2):  # (id, 중심선, 나눈 조각인지)
                    self._skel[ph["photo"]] = [(c.get("id"), np.asarray(c["skeleton_px"][::2], float), bool(c.get("split_from")))
                                               for c in ph["cracks"]]
                    self._rot[ph["photo"]] = bool(ph.get("rotated_180"))
        return self._skel.get(photo, [])

    def pts(self):
        import numpy as np
        if self._pts is None:
            self._pts = [(cid, np.array(c["pts"], float)) for cid, c in self.byid.items() if c.get("pts")]
        return self._pts

    def match(self, t, g, v):
        """검수 타일 t (검수 때 모양 g, 판정 v) 가 가리키는 지금 결과의 3D 균열 id 목록과 찾은 방법.
        새 균열이 옛 선 위에 거의 다 놓이면(80 %) 같은 균열 조각, '균열' 판정은 옛 선을 30 % 이상 덮는 더 긴 것도 포함.
        조각을 모두 합쳐 옛 선의 30 % 이상을 덮어야 이어받는다 (11/8: 50 % 에서 낮춤 - 모델이 바뀌어 같은 균열을 짧게 잡은
        경우 37~47 % 만 덮어 확정 판정이 끊겼다. 조각이 옛 선 위에 놓이는 80 % 조건이 다른 균열을 막는다).
        그물에서 나눈 조각(2D 의 split_from)은 검수 타일에 보였던 옛 선 부분을 덮어야 한다 (VIS_MIN 참고)."""
        import numpy as np
        c = self.byid.get(t.get("crack_3d"))
        if c is not None and t.get("src_id", c.get("src_id")) == c.get("src_id") and t.get("photo", c.get("photo")) == c.get("photo") \
                and abs(t.get("length_m", c["length_m"]) - c["length_m"]) <= 0.05:
            return [c["id"]], "같은 결과"
        if not g:
            return [], None

        def pieces(old, cands, tol, vis=None):
            """(3D id 목록, 타일 밖이라 뺀 나눈 조각이 있었는지). cands = (3D id, 새 선, 나눈 조각인지). 규칙은 line_hits."""
            ids, hidden = line_hits(old, cands, v, tol, vis)
            return sorted(set(ids)), hidden

        old = np.array(g.get("skel") or [], float)
        if len(old) and self.owner:  # 검수한 사진에서 그 중심선 위의 2D 균열 -> 그것이 묶인 3D 균열
            lo, hi = old.min(0) - TOL_PX, old.max(0) + TOL_PX
            near = [(self.owner[(g["photo"], sid)], new, piece) for sid, new, piece in self.skel(g["photo"])
                    if len(new) and (g["photo"], sid) in self.owner and not ((new.max(0) < lo).any() or (new.min(0) > hi).any())]
            vis = None
            # 검수 타일(640 px)에 보였던 옛 선 부분. whole = 균열 전체 보기를 보고 판정하도록 다시 자른 다시 보기 타일 (11/19):
            # 선 전체를 본 판정이라 '보였던 부분'을 따지지 않는다 (예전 타일처럼 v3 규칙으로 옛 선 전체에 - 덮어쓸 판정과 같은 범위)
            if t.get("origin") and not t.get("whole"):
                X0, Y0 = t["origin"]
                vis = (old[:, 0] >= X0) & (old[:, 0] < X0 + TILE) & (old[:, 1] >= Y0) & (old[:, 1] < Y0 + TILE)
            ids, hidden = pieces(old, near, TOL_PX, vis)
            if ids:
                return ids, "같은 사진 위치"
            if hidden:
                return [], None  # 타일에 안 보였던 조각뿐: 3D 위치로 넘겨 사람이 본 적 없는 조각에 붙이지 않음
        same = bool(g.get("odm") and self.odm and Path(g["odm"]) == Path(self.odm))
        if same and g.get("pts"):  # 같은 3D 모델이면 3D 위치로
            a, how = np.array(g["pts"], float), "같은 3D 모델 위치"
        elif g.get("odm") and self.odm and not same and len(old) >= 2:
            # 다른 3D 모델(예: 전체 사진으로 새로 만든 ODM): 검수한 사진의 옛 2D 중심선을 지금 모델의 같은 사진 카메라로 지금 메쉬에 찍음
            a, how = self.reproject(g["photo"], old), "다른 3D 모델에 같은 사진으로 찍은 위치"
        else:
            a = None
        if a is not None and len(a) >= 2:
            reach = t.get("length_m", 1) + TOL_3D
            near = [(cid, b, False) for cid, b in self.pts() if np.linalg.norm(a.mean(0) - b.mean(0)) <= self.byid[cid]["length_m"] + reach]
            ids, _ = pieces(a, near, TOL_3D)
            if ids:
                return ids, how
        return [], None

    def odm_model(self):
        """지금 결과의 ODM 모델 (reconstruction, 광선 장면) - 다른 3D 모델로 만든 검수 타일을 옮겨 찍을 때만 읽는다."""
        if self._model is None:
            import open3d as o3d
            import project_to_3d as P3
            try:
                rec, mesh, _, _ = P3.load_odm(self.odm)
                scene = o3d.t.geometry.RaycastingScene()
                scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
                self._model = (rec, scene)
            except (OSError, ValueError, KeyError, IndexError):
                self._model = False  # 지금 모델을 못 읽으면(폴더를 옮기거나 지움) 옮겨 찍기는 건너뜀
        return self._model or None

    def reproject(self, photo, skel, max_depth=30.0):
        """다른 ODM 프로젝트로 만든 검수 타일 (11/15): 그 사진의 옛 2D 중심선(px, 180° 돌려 잰 사진은 돌린 기준)을
        지금 ODM 모델의 같은 사진 카메라 광선으로 지금 메쉬에 찍은 3D 점 (지금 모델 좌표). 사진이 지금 모델에 없으면 None.
        모델 전체를 카메라 위치로 맞춰 옛 3D 점을 옮기는 것보다 정확하다 (3D 이어받기 거리 5 cm 보다 두 모델 차이가 클 수 있음).
        사람이 본 그 사진의 선을 그대로 옮기므로, 옛 모델 파일이 지워져도 된다."""
        import numpy as np
        import open3d as o3d
        import project_to_3d as P3
        model = self.odm_model()
        if not model:
            return None
        rec, scene = model
        shot = rec["shots"].get(photo)
        if shot is None:
            return None
        S = P3.Shot(shot, rec["cameras"][shot["camera"]])
        px = np.asarray(skel, float)
        self.skel(photo)  # 사진별 180° 돌림 여부도 같이 읽음
        if self._rot.get(photo):  # 측정 좌표는 180° 돌린 사진 기준, ODM 은 원본 기준 (project_to_3d 와 같게)
            W, H = S.size
            px = np.column_stack([W - 1 - px[:, 0], H - 1 - px[:, 1]])
        d = S.rays(px)
        t = scene.cast_rays(o3d.core.Tensor(np.hstack([np.repeat(S.center[None], len(d), 0), d]).astype(np.float32)))["t_hit"].numpy()
        ok = np.isfinite(t) & (t < max_depth)
        return S.center + d[ok] * t[ok, None] if ok.sum() >= 2 else None


def human(elem, cracks, work=None, detail=None):
    """주요 균열 검수 판정 {3D 균열 id: 'yes'/'no'}. 나중 묶음(번호 순, review_order)의 판정이 앞의 것을 덮음.
    다시 분석해 번호가 바뀌어도 이어받는다 (_Target.match). 같은 검수 안에서 엇갈리면 '균열' 쪽으로 (진짜 균열을 빼지 않게).
    detail 에 dict 를 주면 엇갈린 판정(conflicts), 전에 '균열'인데 이번에 못 찾은 것(missed), 방법별 개수(how)를 채운다."""
    work = (Path(work) if work else HERE / "runs" / elem).resolve()
    sets = [d for d in DATA.glob("*_critical_*") if (d / "labels.json").exists()] if DATA.exists() else []
    # 이어받기는 사진 위치를 맞춰 보느라 수 초~1분 걸려서 (관리 화면은 부재마다 부름) 입력 파일이 그대로면 저장해 둔 결과를 씀.
    # 열쇠는 절대 경로로 (11/10: 명령줄은 상대 경로, 관리 화면은 절대 경로라 서로의 저장 결과를 못 써서 P2 에서 51초씩 다시 계산)
    files = [work / "2d" / "3d" / f"{elem}_cracks_3d.json", work / "2d" / f"{elem}_cracks.json"] + \
        [d.resolve() / n for d in sorted(sets) for n in ("labels.json", "tiles.json", "geom.json")]
    key = [MATCH_VERSION] + [[str(f), f.stat().st_mtime_ns] for f in files if f.exists()]
    cache = work / "2d" / "3d" / f"{elem}_판정이어받기.json"
    try:
        saved = json.load(open(cache, encoding="utf-8"))
        if saved.get("key") == key:
            if detail is not None:
                detail.update(saved["detail"])
            return saved["out"]
    except (OSError, ValueError, KeyError):
        pass
    tgt = _Target(elem, cracks, work)
    # 12/1: 다시 보기 타일(tiles.json 의 replaces)이 판정한 예전 타일은 뺀다 - 그 자리의 판정은 다시 보기 타일 것만 쓴다.
    # 예전에는 빼지 않아, 11/28 r14 '균열'을 r17~r19 다시 보기에서 '아님'으로 바꿨는데도 '균열'은 더 긴 선에도 붙고 '아님'은 옛 선 위
    # 80 % 에만 붙는 차이(line_hits) 때문에 예전 '균열'이 남았다 (품질 감시관 12/1: P2 하행 25·S1 2개가 '전문가 확인'으로 잘못 남음,
    # 하행 폭 1위 SE-C101 포함). crack_pipeline.load_confirmed·loop.load_tiles 는 11/28 부터 같은 규칙(균열/아님일 때). 여기서는
    # '모르겠음'으로 다시 본 것도 예전 판정을 지운다 - 전문가가 다시 보고 확신하지 못한 '균열'은 확인된 균열로 내보내지 않음
    replaced = set()
    for d in sets:
        lab = json.load(open(d / "labels.json", encoding="utf-8"))
        for t in json.load(open(d / "tiles.json", encoding="utf-8")):
            if t.get("replaces") and lab.get(t["id"]) in ("yes", "no", "skip"):
                replaced.update(t["replaces"])
    seen, missed, how = {}, [], {}
    for k, d in enumerate(review_order(sets)):
        lab = json.load(open(d / "labels.json", encoding="utf-8"))
        geom = json.load(open(d / "geom.json", encoding="utf-8")) if (d / "geom.json").exists() else {}
        for t in sorted(json.load(open(d / "tiles.json", encoding="utf-8")), key=lambda t: t["id"]):
            v = lab.get(t["id"])
            if t.get("elem") != elem or v not in ("yes", "no"):
                continue
            if f"{d.name}/{t['id']}" in replaced:
                how["다시 보기로 바뀜"] = how.get("다시 보기로 바뀜", 0) + 1
                continue
            ids, by = tgt.match(t, geom.get(t["id"]), v)
            if not ids:
                if v == "yes":
                    missed.append({"set": d.name, "tile": t["id"], "photo": t.get("photo"), "crack_3d": t.get("crack_3d"),
                                   "length_m": t.get("length_m")})
                continue
            how[by] = how.get(by, 0) + 1
            for cid in ids:
                seen.setdefault(cid, []).append((k, d.name, t["id"], v, by))
    out, conflicts = {}, []
    for cid, vs in seen.items():
        last = {v for k, _, _, v, _ in vs if k == vs[-1][0]}
        out[cid] = "yes" if "yes" in last else "no"
        if len({v for _, _, _, v, _ in vs}) > 1:
            conflicts.append({"id": cid, "final": out[cid], "verdicts": [{"set": s, "tile": t, "v": v, "how": b} for _, s, t, v, b in vs]})
    det = {"conflicts": conflicts, "missed": missed, "how": how,
           "from": {cid: next((f"{s.split('_')[0]} {b}" for k, s, _, _, b in reversed(vs) if b != "같은 결과"), None)
                    for cid, vs in seen.items() if all(b != "같은 결과" for k, _, _, _, b in vs if k == vs[-1][0])}}
    try:  # 임시 파일에 쓰고 바꿔서, 관리 화면과 분석이 같이 불러도 반쯤 쓴 파일을 읽지 않게
        tmp = cache.with_name(f"{cache.stem}.{os.getpid()}.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"key": key, "out": out, "detail": det}, f, ensure_ascii=False)
        os.replace(tmp, cache)
    except OSError:
        pass
    if detail is not None:
        detail.update(det)
    return out


def final_kind(c, h, rr):
    """사람 판정 h('yes'/'no'/None)까지 반영한 최종 분류: '주요' / '후보' / '뺌' / None."""
    k = classify(c, rr)
    # 사람이 균열이라 한 것은 검증기가 확신하지 않았어도, 사진 1장에서만 잡혔어도(사람이 직접 봤으므로 여러 사진 확인이
    # 필요 없음 - 11/10 3D 통합을 엄격하게 바꾼 뒤 확정 균열 조각이 사진 1장짜리 3D 균열로 나뉘는 경우) 길이·폭 기준만 넘으면 주요
    if h == "yes" and k is None and \
            classify({**c, "status": "균열", "photos": max(c.get("photos", 1), rr["min_photos"])}, rr) == "주요":
        k = "후보"
    return "뺌" if h == "no" and k else "주요" if h == "yes" and k == "후보" else k


def pick(work, r=None):
    work = Path(work)
    elem = work.name
    r = {**joint_lines.DEFAULT, **(r or rules())}
    d3 = json.load(open(work / "2d" / "3d" / f"{elem}_cracks_3d.json", encoding="utf-8"))
    cracks = d3["cracks"]
    detail = {}
    hv = human(elem, cracks, work, detail)
    # 곧은 이음선 (11/26): 사람 판정과 따로 3D 선 모양 + 사진 속 매끈함(울퉁불퉁하면 균열로 남김)으로 찾고,
    # 사람이 '균열'이라 한 것은 아래에서 남긴다. 사진 값(photo_rough, 보고서 단계에서 만듦)이 없으면 3D 모양만 봄
    rough = joint_lines.saved_rough(work)
    joints = joint_lines.find(cracks, (d3.get("orient") or {}).get("wall_axis_deg") or 0.0, r, rough)
    final = final_kind
    kind, narrow, joint_yes = {}, [], []
    no_width = {**r, "min_width_mm": 0.0}
    for c in cracks:
        h = hv.get(c["id"])
        if h:
            c["human"] = h
            if detail["from"].get(c["id"]):
                c["human_from"] = detail["from"][c["id"]]
        if c["id"] in joints:
            c["joint"] = joint_lines.KIND_KO[joints[c["id"]]]
            if h is None:
                kind[c["id"]] = "이음"
                continue
            if h == "yes":
                joint_yes.append(c)
        kind[c["id"]] = final(c, h, r)
        if kind[c["id"]] != "주요" and final(c, h, no_width) == "주요":
            narrow.append(c)  # 길이·사진 수는 되는데 추정 최대폭이 기준보다 가늘어 빠진 것 (엑셀 시트로 남김)
    main = [c for c in cracks if kind[c["id"]] == "주요"]
    cand = [c for c in cracks if kind[c["id"]] == "후보"]
    removed = [c for c in cracks if kind[c["id"]] == "뺌"]
    joint = [c for c in cracks if kind[c["id"]] == "이음"]
    by_face = {}
    for c in main:
        f = by_face.setdefault(c["face"], {"n": 0, "len": 0.0, "wmax": 0.0, "west": 0.0})
        f["n"] += 1
        f["len"] += c["length_m"]
        f["wmax"] = max(f["wmax"], c["width_max_mm"])
        f["west"] = max(f["west"], best_width(c))  # 추정 최대폭 (밝기 기반, 없으면 픽셀 폭)
    byid = {c["id"]: c for c in cracks}
    for x in detail["conflicts"]:
        x["crack"] = byid[x["id"]]
    return {"elem": elem, "rules": r, "all": len(cracks), "main": main, "cand": cand, "by_face": by_face, "narrow": narrow,
            "small": sum(c["length_m"] < r["min_length_m"] for c in cracks), "removed": removed,
            "joint": joint, "joint_m": round(sum(c["length_m"] for c in joint), 1), "joint_human_yes": joint_yes,
            "joint_photo_check": rough is not None,
            "joint_was": {k: sum(1 for c in joint if final_kind(c, None, r) == k) for k in ("주요", "후보")},
            "human": {"yes": sum(v == "yes" for v in hv.values()), "no": sum(v == "no" for v in hv.values())},
            "conflicts": detail["conflicts"], "missed": detail["missed"], "how": detail["how"]}


def write_json(res, path, crs=None):
    """QGIS(make_qgis_project·make_qgis_3d)가 주요 균열을 따로 강조하도록 번호 목록을 남김.
    보고서 단계(make_report)와 qgis 단계(bridgecrack)도 이것을 불러, QGIS 그림이 늘 지금 목록을 읽게 한다."""
    json.dump({"rules": res["rules"], "crs": crs, "main": [c["id"] for c in res["main"]],
               "cand": [c["id"] for c in res["cand"]], "removed": [c["id"] for c in res["removed"]],
               "joint": [c["id"] for c in res.get("joint", [])]},
              open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def tm_coords(work):
    """균열별 중심 좌표 {id: (북 N, 동 E)} 와 좌표계 이름 - 결과 GPKG 를 한국 TM(경도에 맞는 원점)으로 바꿔서.
    한국 측량 관례(X=북, Y=동) 순서로 돌려준다 (GIS 의 x=동, y=북 과 반대라 열 이름에 북·동을 적는다).
    위치가 드론 GPS(수 m 오차) 기준이라 0.1 m 까지만 적는다. GPKG 가 없으면 ({}, None)."""
    work = Path(work)
    g = work / "결과" / f"{work.name}_균열.gpkg"
    if not g.exists():
        return {}, None
    import geopandas as gpd
    from korea_tm import epsg_for
    gdf = gpd.read_file(g, layer="cracks")
    lon = gdf.to_crs(4326).geometry.union_all().centroid.x
    code, name = epsg_for(lon)
    tm = gdf.to_crs(code)
    cen = tm.geometry.centroid
    return {i: (round(p.y, 1), round(p.x, 1)) for i, p in zip(tm["id"], cen)}, f"EPSG:{code} {name}"


def write_xlsx(res, path, xy=None, crs=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    xy = xy or {}
    head = ["번호", "면", "판정", "길이(m)", "추정 최대폭(mm)", "폭 구간(mm)", "픽셀 폭(mm, 참고)", "검출 사진(장)", "전문가 확인"] + \
        (["북 N (m)", "동 E (m)"] if xy else []) + ["사진"]

    def sheet(ws, rows, title):
        ws.title = title
        ws.append(head)
        for c in sorted(rows, key=lambda c: (-best_width(c), -c["length_m"])):  # 폭 순 (12/1, 폭이 기준)
            hk = HUMAN_KO.get(c.get("human"), "확인 전")  # 12/1 빈칸이면 '전문가가 안 봄'이 안 보여서 (품질 감시관)
            if hk and c.get("human_from"):
                hk += f" ({c['human_from'].split()[0]}에서 이어받음)"
            est = c.get("width_est_max_mm")
            ws.append([c["id"], FACE_KO.get(c["face"], c["face"]), c["status"], round(c["length_m"], 2),
                       "" if est is None else round(est, 2), width_class(best_width(c)),
                       round(c["width_max_mm"], 2), c.get("photos"), hk]
                      + (list(xy.get(c["id"], ("", ""))) if xy else []) + ["보기"])
            cell = ws.cell(ws.max_row, len(head))
            cell.hyperlink = f"photos/{c['id']}.jpg"
            cell.style = "Hyperlink"
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="23272B")
            cell.alignment = Alignment(horizontal="center")
        for col, w in zip("ABCDEFGHIJKL", (20, 10, 9, 9, 14, 11, 15, 12, 22) + ((14, 14) if xy else ()) + (8,)):
            ws.column_dimensions[col].width = w
        ws.freeze_panes = "A2"

    def plain(title, head, rows, widths):
        ws = wb.create_sheet(title)
        ws.append(head)
        for row in rows:
            ws.append(row)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        for col, w in zip("ABCDEFG", widths):
            ws.column_dimensions[col].width = w
        ws.freeze_panes = "A2"

    sheet(wb.active, res["main"], "주요균열")
    sheet(wb.create_sheet(), res["cand"], "확인후보")
    if res.get("removed"):
        sheet(wb.create_sheet(), res["removed"], "전문가가 뺀 것")
    if res.get("joint"):  # 곧은 가로·세로 이음선 (11/26 교수님 피드백) - 길이 1 m 이상만이라 길이 순 상위가 많이 바뀐다
        sheet(wb.create_sheet(), res["joint"], "곧은 이음선으로 뺀 것")
        ws = wb[wb.sheetnames[-1]]
        ws.cell(1, len(head) + 1, "종류").font = Font(bold=True, color="FFFFFF")
        ws.cell(1, len(head) + 1).fill = PatternFill("solid", fgColor="23272B")
        byid = {c["id"]: c for c in res["joint"]}
        for row in range(2, ws.max_row + 1):
            ws.cell(row, len(head) + 1, byid[ws.cell(row, 1).value].get("joint", ""))
    if res.get("joint_human_yes"):  # 곧은 선 모양이지만 사람이 '균열'로 판정 -> 빼지 않음 (다시 볼 만한 것)
        sheet(wb.create_sheet(), res["joint_human_yes"], "곧은 선·전문가 균열")
    if res.get("narrow"):  # 길이·사진 수는 되지만 추정 최대폭이 기준 미만 (사람이 확인한 균열도 여기로)
        sheet(wb.create_sheet(), res["narrow"], f"폭 {res['rules']['min_width_mm']:g} mm 미만")
    if res.get("conflicts"):  # 같은 자리를 검수마다 다르게 판정 -> 지금은 나중 판정을 따름, 사람이 다시 봐야 함
        plain("판정 엇갈림", ["번호", "면", "길이(m)", "지금 따르는 판정", "검수별 판정 (오래된 것부터)"],
              [[x["id"], FACE_KO.get(x["crack"]["face"], x["crack"]["face"]), round(x["crack"]["length_m"], 2),
                HUMAN_KO[x["final"]], " → ".join(f"{v['set'].split('_')[0]} {HUMAN_KO[v['v']]}" for v in x["verdicts"])]
               for x in res["conflicts"]], (20, 10, 9, 16, 60))
    if res.get("missed"):  # 전에 '균열'로 확정했는데 이번 분석 결과에서 같은 자리를 못 찾음 -> 놓친 균열인지 확인
        plain("이전 확정·이번 없음", ["검수 묶음", "타일", "사진", "그때 번호 (이전 결과)", "그때 길이(m)"],
              [[m["set"].split("_")[0], m["tile"], m["photo"], m["crack_3d"], m["length_m"]] for m in res["missed"]],
              (12, 8, 32, 22, 12))
    ws = wb.create_sheet("집계")
    r = res["rules"]
    ws.append(["면", "주요 균열(개)", "총 길이(m)", "추정 최대폭(mm)", "픽셀 폭(mm, 참고)"])
    for f, v in sorted(res["by_face"].items(), key=lambda kv: -kv[1]["n"]):
        ws.append([FACE_KO.get(f, f), v["n"], round(v["len"], 2), round(v.get("west", v["wmax"]), 2), round(v["wmax"], 2)])
    ws.append(["합계", len(res["main"]), round(sum(c["length_m"] for c in res["main"]), 2), ""])
    ws.append([])
    ws.append(["기준", f"판정 '{r['status']}'" if r["status"] == "균열" else "판정 무관",
               f"길이 {r['min_length_m']} m 이상", f"사진 {r['min_photos']}장 이상", f"추정 최대폭 {r['min_width_mm']} mm 이상"])
    if res.get("narrow"):
        ws.append(["폭 기준 미만", f"{len(res['narrow'])}개 (전문가 확인 {sum(c.get('human') == 'yes' for c in res['narrow'])}개)",
                   f"{sum(c['length_m'] for c in res['narrow']):.1f} m", f"'폭 {r['min_width_mm']:g} mm 미만' 시트"])
    ws.append(["확인 후보", f"검토필요 중 길이 {r['review_min_length_m']} m 이상 · 사진 {r['review_min_photos']}장 이상"])
    if res.get("joint") or res.get("joint_human_yes"):
        was = res.get("joint_was", {})
        ws.append(["곧은 이음선으로 뺌", f"{len(res['joint'])}개 · {res.get('joint_m', 0)} m",
                   f"빼지 않았다면 주요 {was.get('주요', 0)} · 후보 {was.get('후보', 0)}",
                   f"길이 {r['joint_min_len_m']} m 이상 · 가로선은 높이 흔들림 {r['joint_h_tol_m'] * 100:g} cm(또는 길이의 {r['joint_h_rel'] * 100:g} %) 이하 · "
                   f"세로선은 연직 {90 - r['joint_v_min_deg']:g}° 안·곧음 {r['joint_line_tol_m'] * 100:g} cm(또는 {r['joint_line_rel'] * 100:g} %) 이하",
                   f"전문가가 균열로 판정해 남긴 곧은 선 {len(res.get('joint_human_yes', []))}개"])
    ws.append(["전체 / 기준 미만 길이", res["all"], res["small"]])
    h = res.get("human") or {}
    if h.get("yes") or h.get("no"):
        ws.append(["전문가 검수", f"균열 맞음 {h['yes']}", f"아님 {h['no']} (뺌)"])
    if res.get("how"):
        ws.append(["판정 이어받기", ", ".join(f"{k} {v}" for k, v in res["how"].items()),
                   f"엇갈림 {len(res['conflicts'])}곳 (다시 확인)", f"이전 확정·이번 없음 {len(res['missed'])}개"])
    ws.append(["주의", "추정 최대폭 = 밝기 기반 추정(픽셀보다 가는 폭까지, 사진 여러 장의 중앙값, 균열 속 밝기 가정에 따라 ±20 % 안팎) - "
                     "확정은 근접 촬영이나 균열폭 게이지로. 픽셀 폭은 해상도 한계(1픽셀 약 0.5~1.1 mm)로 실제보다 크게 재지는 참고값"])
    if crs:
        ws.append(["좌표", f"균열 중심 {crs}, 북 N·동 E (한국 측량의 X=북, Y=동 순서. QGIS 화면 좌표는 x=동, y=북). "
                         "드론 GPS 기준이라 수 m 오차 - 지상기준점(GCP)으로 개선"])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.column_dimensions["A"].width = 22
    for col in "BCDE":
        ws.column_dimensions[col].width = 18
    wb.save(path)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    work = Path([a for a in sys.argv[1:] if not a.startswith("--")][0])
    res = pick(work)
    out = work / "결과"
    xy, crs = tm_coords(work)
    write_xlsx(res, out / f"{res['elem']}_주요균열.xlsx", xy, crs)
    write_json(res, out / f"{res['elem']}_주요균열.json", crs)
    faces = ", ".join(f"{FACE_KO.get(f, f)} {v['n']}" for f, v in res["by_face"].items())
    h = res["human"]
    print(f"{res['elem']}: 전체 {res['all']}개 중 주요 균열 {len(res['main'])}개 ({faces}), 확인 후보 {len(res['cand'])}개"
          + (f", 전문가 검수 반영 (균열 맞음 {h['yes']}, 아님 {h['no']})" if h["yes"] or h["no"] else "")
          + (f", 판정 엇갈림 {len(res['conflicts'])}곳" if res["conflicts"] else "")
          + (f", 이전 확정·이번 없음 {len(res['missed'])}개" if res["missed"] else "") + f" -> {res['elem']}_주요균열.xlsx")
    if "--drawing" in sys.argv and res["main"]:
        sys.path.insert(0, str(HERE))
        import make_elevation
        make_elevation.build(work, out, only={c["id"] for c in res["main"]}, suffix="_주요균열")


if __name__ == "__main__":
    main()
