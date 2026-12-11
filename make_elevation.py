r"""
외관조사망도 (면별 전개도) 자동 작성

  python make_elevation.py <runs\<부재코드>>
  -> runs\<부재>\결과\<부재>_외관조사망도.pdf / .dxf / .png

- 균열 3D 선을 면 판정과 같은 기준(사진 수평선으로 맞춘 연직 + 드론 나침반 방위)으로 세운 뒤, 면마다 그 면을
  정면에서 본 평면에 투영한다. 벽면: 가로 = 면을 바라볼 때 오른쪽, 세로 = 높이. 상면은 위에서, 하면은 아래에서 본 그림.
- 벽 방향은 3D 모델 표면의 방향(사각 교각은 90°마다 반복)에서 구한다. 벽면은 교각을 한 바퀴 돌며 이웃한 순서로
  나란히 펼친다 (앞 면의 오른쪽 끝 = 다음 면의 왼쪽 끝).
- 면 외곽 = 3D 모델에 찍힌 면 범위를 0.1 m 단위로 맞춘 깔끔한 직사각형. 안쪽 회색 = 사진에 찍힌 곳, 빗금 = 사진이
  없던 곳 (멀리 떨어진 지형 조각은 뺌). 사진을 다 찍어 넣으면 빗금이 사라지고 면 전체가 회색이 된다.
- 전체 망도를 그릴 때 QGIS 입면 보기용 <부재>_외관조사망도.gpkg (faces·coverage·cracks, 전개 좌표 m)도 만든다.
- 면 범위에서 크게 벗어난 소수의 검출(지형·통로 오탐 등)은 그리지 않고 개수만 적는다 (균열목록.xlsx 에는 그대로 있음).
- PDF 1쪽: 전체 전개도 + 면 배치도 + 물량표, 2쪽부터: 면별 확대 (모든 균열 번호). DXF: 레이어별 (CAD 편집용, 단위 m).
"""
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
FACE_KO = {"N": "북측면", "NE": "북동측면", "E": "동측면", "SE": "남동측면", "S": "남측면", "SW": "남서측면",
           "W": "서측면", "NW": "북서측면", "T": "상면", "B": "하면"}
FACE_AZ = {"N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SW": 225, "W": 270, "NW": 315}
SCALES = [50, 75, 100, 150, 200, 250, 300, 400, 500, 750, 1000]
RED, ORANGE, GRAY, INK, MUTED = "#D62728", "#F28C28", "#E3E5E8", "#1F2328", "#5F6670"
A3 = (16.54, 11.69)
DRAW = [0.03, 0.2, 0.94, 0.68]  # 그림 영역 (시트 비율)


# ---------------------------------------------------------------- 자료 읽기
def load(work):
    work = Path(work)
    elem = work.name
    c3 = json.load(open(work / "2d" / "3d" / f"{elem}_cracks_3d.json", encoding="utf-8"))
    proj = Path((work / "odm_project.txt").read_text(encoding="utf-8").strip())
    photos = json.load(open(work / "photos.json", encoding="utf-8"))
    rp = work / "결과" / "report.json"
    rep = json.load(open(rp, encoding="utf-8")) if rp.exists() else {}
    return elem, c3, proj, photos, rep


def shot_date(photos):
    """촬영일: DJI 파일 이름의 현지 시각(DJI_YYYYMMDDhhmmss_...). UTCAtExposure 는 UTC 라 날짜가 하루 어긋날 수 있음."""
    days = sorted({m.group(1) for p in photos for m in [re.search(r"_(\d{8})\d{6}_", p["name"])] if m})
    if not days:
        return "-"
    f = lambda d: f"{d[:4]}-{d[4:6]}-{d[6:]}"  # noqa: E731
    return f(days[0]) if len(days) == 1 else f"{f(days[0])} ~ {f(days[-1])}"


def orientation(c3, proj, photos, folder):
    """면 판정에 쓴 회전. 새 결과는 3D 결과 파일에 저장돼 있고, 예전 결과는 project_to_3d 와 같은 계산으로 다시 구한다."""
    o = c3.get("orient") or {}
    if o.get("R"):
        return np.array(o["R"], float), o.get("wall_axis_deg")
    sys.path.insert(0, str(HERE))
    import project_to_3d as P
    rec = json.load(open(proj / "opensfm" / "reconstruction.json"))[0]
    off = 180.0 if "오프셋 +180" in c3["summary"].get("면 판정 방향", "") else 0.0
    R, _ = P.orientation_fix(rec, folder, bool(photos[0].get("cam_reverse")), off)
    return (np.eye(3) if R is None else R), None


def load_mesh(proj, R):
    import open3d as o3d
    mesh = o3d.io.read_triangle_mesh(str(proj / "odm_meshing" / "odm_mesh.ply"))
    mesh.compute_triangle_normals()
    V = np.asarray(mesh.vertices) @ R.T
    F = np.asarray(mesh.triangles)
    return V, F, np.asarray(mesh.triangle_normals) @ R.T


def mesh_wall_axis(V, F, Fn, pts):
    """균열 주변(±1 m) 메쉬 표면 중 벽(수평 법선)의 방향을 4배각 평균으로 (사각 교각은 벽 방향이 90° 마다 반복)."""
    lo, hi = pts.min(0) - 1, pts.max(0) + 1
    Fc = V[F].mean(1)
    sel = np.all((Fc >= lo) & (Fc <= hi), 1) & (np.abs(Fn[:, 2]) < 0.5)
    if sel.sum() < 50:
        return None
    az = np.arctan2(Fn[sel, 0], Fn[sel, 1])
    a = math.atan2(np.sin(4 * az).mean(), np.cos(4 * az).mean()) / 4
    return math.degrees(a) % 90


# ---------------------------------------------------------------- 면마다 정면 좌표계
def frames(cracks, R, axis_deg):
    """면 -> 좌표계 {kind, r(오른쪽), s(위), n(앞), p0, az}. 벽 법선 = 벽 방향(axis + k·90°) 중 면 이름 방위에 가장 가까운 것."""
    by = {}
    for c in cracks:
        by.setdefault(c["face"], []).append(np.asarray(c["pts"], float) @ R.T)
    out = {}
    for f, parts in by.items():
        P = np.vstack(parts)
        if f in FACE_AZ:
            az = FACE_AZ[f]
            if axis_deg is not None:
                cands = [(axis_deg + 90 * k) % 360 for k in range(4)]
                az = min(cands, key=lambda a: abs((a - FACE_AZ[f] + 180) % 360 - 180))
            a = math.radians(az)
            n = np.array([math.sin(a), math.cos(a), 0.0])
            r = np.array([-n[1], n[0], 0.0])  # 면을 바라볼 때 오른쪽 = (-n) x 위
            p0 = np.array([P[:, 0].mean(), P[:, 1].mean(), 0.0])  # 세로는 절대 높이(공통 기준)로 쓰려고 z=0
            out[f] = {"kind": "wall", "r": r, "s": np.array([0, 0, 1.0]), "n": n, "p0": p0, "az": round(az) % 360}
        else:  # 상면·하면: 그 면 균열 점들로 평면을 맞춤(경간은 길이 방향으로 기울 수 있음), 긴 방향을 가로로
            nz, a = np.array([0, 0, 1.0]), np.array([1.0, 0, 0])
            if len(P) >= 3:
                w = np.linalg.svd(P - P.mean(0), full_matrices=False)[2]
                if abs(w[2][2]) > math.cos(math.radians(25)):  # 평면이 거의 수평일 때만 믿음
                    nz = w[2] * (np.sign(w[2][2]) or 1)
                a = w[0] - (w[0] @ nz) * nz
                a /= np.linalg.norm(a) + 1e-12
            if axis_deg is not None:  # 거더·슬래브는 교량 축(= 벽 방향 중 하나)을 따라가므로 가장 가까운 벽 방향으로 맞춤
                az_a = math.degrees(math.atan2(a[0], a[1]))
                t = math.radians(min(((axis_deg + 90 * k) for k in range(4)),
                                     key=lambda b: abs((b - az_a + 180) % 360 - 180)))
                h = np.array([math.sin(t), math.cos(t), 0.0])
                a = h - (h @ nz) * nz
                a /= np.linalg.norm(a) + 1e-12
            a *= np.sign(a[0]) or 1
            # 하면은 아래에서 올려다본 그림(앞 = 위쪽), 상면은 위에서 내려다본 그림: 오른쪽 = a 가 되게 위 방향을 정함
            s = np.cross(a, nz) if f == "B" else np.cross(nz, a)
            out[f] = {"kind": f, "r": a, "s": s, "n": -nz if f == "B" else nz, "p0": P.mean(0)}
    return out


def to2d(pts, fr):
    d = pts - fr["p0"]
    return np.column_stack([d @ fr["r"], d @ fr["s"]])


def chains(uv, k=4.0):
    """그릴 때 점 순서를 다시: 한쪽 끝에서 가장 가까운 점을 차례로 잇고, 멀리 뛰는 곳은 끊는다.
    3D 결과의 점은 주축 방향으로만 정렬돼 있어서, 가지 친(Y자) 균열은 그대로 이으면 두 가지 사이를 지그재그로 오가며
    칠한 쐐기처럼 보인다."""
    n = len(uv)
    if n <= 2:
        return [uv]
    left = np.ones(n, bool)
    cur = int(np.argmax(((uv - uv.mean(0)) ** 2).sum(1)))  # 중심에서 가장 먼 점 = 한쪽 끝
    order = [cur]
    left[cur] = False
    for _ in range(n - 1):
        d = ((uv - uv[cur]) ** 2).sum(1)
        d[~left] = np.inf
        cur = int(np.argmin(d))
        order.append(cur)
        left[cur] = False
    p = uv[order]
    step = np.linalg.norm(np.diff(p, axis=0), axis=1)
    cut = np.flatnonzero(step > max(k * float(np.median(step)), 0.05)) + 1
    return [s for s in np.split(p, cut) if len(s) >= 2]


# ---------------------------------------------------------------- 면 범위 (회색) + 범위 밖 검출
def footprints(V, F, Fn, frs, c2d, res=0.03):
    """면마다: 정면을 향한 표면을 그 면 평면에 래스터로 칠하고, 균열과 이어진 조각만 남김. 반환 면 -> (마스크, 원점, 해상도)."""
    import cv2
    Fc = V[F].mean(1)
    out = {}
    for f, fr in frs.items():
        allp = np.vstack(c2d[f])
        lo_c, hi_c = np.percentile(allp, 2, 0), np.percentile(allp, 98, 0)
        uv = to2d(Fc, fr)
        # 면에서 앞뒤로 떨어진 거리: 벽은 균열 점들의 앞뒤 위치(중앙값) 기준, 상·하면은 균열 평균 높이 기준
        depth = np.abs((Fc - fr["p0"]) @ fr["n"] - fr.get("depth0", 0.0))
        win = 1.5 if fr["kind"] == "wall" else 1.0  # 벽은 코핑처럼 앞으로 나온 부분도 정면에서 보이므로 넉넉히
        sel = (np.abs(Fn @ fr["n"]) > 0.7) & (depth < win) & \
              (uv[:, 0] > lo_c[0] - 2) & (uv[:, 0] < hi_c[0] + 2) & (uv[:, 1] > lo_c[1] - 3) & (uv[:, 1] < hi_c[1] + 2)
        if sel.sum() < 20:
            continue
        tri = to2d(V[F[sel]].reshape(-1, 3), fr).reshape(-1, 3, 2)
        lo = tri.reshape(-1, 2).min(0) - 0.2
        hi = tri.reshape(-1, 2).max(0) + 0.2
        W, H = (np.ceil((hi - lo) / res).astype(int) + 2)
        if W * H > 40_000_000:
            continue
        m = np.zeros((H, W), np.uint8)
        cv2.fillPoly(m, list(np.round((tri - lo) / res).astype(np.int32)), 1)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        # 균열과 이어진 조각만: 균열 선을 0.3 m 굵기로 칠한 것과 겹치는 연결 요소
        cm = np.zeros_like(m)
        for q in c2d[f]:
            cv2.polylines(cm, [np.round((q - lo) / res).astype(np.int32)], False, 1, thickness=max(1, int(0.3 / res)))
        n_lab, lab = cv2.connectedComponents(m)
        keep = np.unique(lab[(cm > 0) & (m > 0)])
        keep = keep[keep > 0]
        if len(keep):
            m = np.isin(lab, keep).astype(np.uint8)
        out[f] = (m, lo, res)
    return out


def boxes(frs, c2d, margin=0.6):
    """면 그림 범위 = 균열 점의 2~98% 범위 + 여유. 회색 면(교량 상판·지면까지 이어질 수 있음)은 이 범위로 잘라 그림.
    중심이 범위에서 0.3 m 넘게 벗어난 검출(지형·통로 오탐 등)은 그리지 않고 개수만 적음."""
    box, inside = {}, {}
    for f in frs:
        allp = np.vstack(c2d[f])
        lo, hi = np.percentile(allp, 2, 0) - margin, np.percentile(allp, 98, 0) + margin
        box[f] = (lo, hi)
        inside[f] = [bool(np.all((q.mean(0) >= lo - 0.3) & (q.mean(0) <= hi + 0.3))) for q in c2d[f]]
    return box, inside


def face_rects(fps, box, c2d, snap=0.1, need=0.9):
    """면 외곽 = 3D 모델에 찍힌 면(회색)의 1~99% 범위를 0.1 m 단위로 맞춘 직사각형. 들쭉날쭉한 촬영 범위 대신 부재
    외곽처럼 깔끔하게 그리고, 그 안에서 사진이 없던 곳은 빗금으로 둔다. 회색이 없거나, 회색 범위가 그 면 균열 점의
    90%를 담지 못하면 (상·하면처럼 정면을 향한 표면이 조금만 잡힌 경우) 균열 범위를 그대로 씀."""
    out = {}
    for f, (lo, hi) in box.items():
        if f in fps:
            m, flo, res = fps[f]
            ys, xs = np.nonzero(m)
            if len(xs) > 50:
                clo = np.array([np.percentile(xs, 1), np.percentile(ys, 1)]) * res + flo
                chi = np.array([np.percentile(xs, 99), np.percentile(ys, 99)]) * res + flo
                P = np.vstack(c2d[f])
                if np.mean(np.all((P >= clo - 0.1) & (P <= chi + 0.1), axis=1)) >= need:
                    lo, hi = clo, chi
        out[f] = (np.floor(np.asarray(lo) / snap) * snap, np.ceil(np.asarray(hi) / snap) * snap)
    return out


def text_mm(s, pt):
    """글자 폭 어림 (mm): 한글 1em, 그 밖 0.58em."""
    return sum(1.0 if ord(ch) > 0x2E80 else 0.58 for ch in s) * pt * 0.3528


# ---------------------------------------------------------------- 배치
def layout(frs, box, slot=None, gap=1.0, title_h=0.0, bt_right=False):
    """시트 위치: 벽은 한 줄로(이웃 순서), 상면·하면은 그 아래 줄(bt_right 면 벽 오른쪽). slot = 면별 최소 칸 폭(m,
    제목이 들어가게), title_h = 제목 두 줄 높이(m). 반환: 벽 순서, 면 -> (가로 이동, 세로 이동)."""
    slot = slot or {}
    walls = [f for f in frs if frs[f]["kind"] == "wall"]
    walls.sort(key=lambda f: -frs[f]["az"])  # 오른쪽으로 갈수록 방위가 줄어드는 쪽이 이웃 면
    if walls:  # 북쪽에 가장 가까운 면부터 (같으면 서쪽 것)
        k = min(range(len(walls)), key=lambda i: (min(frs[walls[i]]["az"], 360 - frs[walls[i]]["az"]), -frs[walls[i]]["az"]))
        walls = walls[k:] + walls[:k]
    base = min((box[f][0][1] for f in walls), default=0.0)  # 벽 높이 기준 = 가장 낮은 곳
    off, x = {}, 0.0
    for f in walls:
        off[f] = (x - box[f][0][0], -base)
        x += max(box[f][1][0] - box[f][0][0], slot.get(f, 0)) + gap
    x2 = x + gap if (bt_right and walls) else 0.0  # 오른쪽에 둘 때는 벽 다음에 한 칸 더 띄움
    for f in [f for f in ("B", "T") if f in frs]:
        h = box[f][1][1] - box[f][0][1]
        y = 0.0 if (bt_right or not walls) else -(gap * 1.5) - title_h - h
        off[f] = (x2 - box[f][0][0], y - box[f][0][1])
        x2 += max(box[f][1][0] - box[f][0][0], slot.get(f, 0)) + gap
    return walls, off


# ---------------------------------------------------------------- 그리기 (PDF/PNG)
def setup_mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = "Malgun Gothic"
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def face_title(f, frs):
    return f"{FACE_KO.get(f, f)} {frs[f]['az']}°" if frs[f]["kind"] == "wall" else FACE_KO.get(f, f)


def face_counts(f, frs, cracks_by, inside):
    n_real = sum(c["status"] == "균열" for c, ok in zip(cracks_by[f], inside[f]) if ok)
    n_rev = sum(c["status"] != "균열" for c, ok in zip(cracks_by[f], inside[f]) if ok)
    out_n = sum(not ok for ok in inside[f])
    view = "" if frs[f]["kind"] == "wall" else ("아래에서 본 그림 · " if f == "B" else "위에서 본 그림 · ")
    return f"{view}균열 {n_real} · 검토필요 {n_rev}" + (f" · 범위 밖 {out_n}" if out_n else "")


def draw_faces(ax, faces, frs, c2d, cracks_by, inside, fps, off, box, labels, fs, rect):
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Rectangle
    cmap = ListedColormap([GRAY])
    for f in faces:
        dx, dy = off[f]
        lo, hi = box[f]
        rlo, rhi = rect[f]
        # 면 외곽 = 깔끔한 직사각형(부재 외곽선). 안쪽 회색 = 사진에 찍힌 곳, 빗금 = 사진이 없던 곳
        frame = Rectangle((rlo[0] + dx, rlo[1] + dy), rhi[0] - rlo[0], rhi[1] - rlo[1], transform=ax.transData,
                          facecolor="white", edgecolor="#C9CDD2", hatch="////", lw=0, zorder=0.8)
        ax.add_patch(frame)
        if f in fps:
            m, flo, res = fps[f]
            H, W = m.shape
            im = ax.imshow(np.ma.masked_where(m == 0, m), cmap=cmap, origin="lower", interpolation="nearest", zorder=1,
                           extent=(flo[0] + dx, flo[0] + dx + W * res, flo[1] + dy, flo[1] + dy + H * res))
            im.set_clip_path(frame)
        ax.add_patch(Rectangle((rlo[0] + dx, rlo[1] + dy), rhi[0] - rlo[0], rhi[1] - rlo[1], facecolor="none",
                               edgecolor=INK, lw=0.8, zorder=2))
        for i in range(math.ceil(rlo[0]), math.floor(rhi[0]) + 1):  # 1 m 격자 (면 외곽 안)
            ax.plot([i + dx, i + dx], [rlo[1] + dy, rhi[1] + dy], color="#D5D8DC", lw=0.25, zorder=1.5)
        for j in range(math.ceil(rlo[1]), math.floor(rhi[1]) + 1):
            ax.plot([rlo[0] + dx, rhi[0] + dx], [j + dy, j + dy], color="#D5D8DC", lw=0.25, zorder=1.5)
        for c, uv, ok in zip(cracks_by[f], c2d[f], inside[f]):
            if not ok:
                continue
            real = c["status"] == "균열"
            for seg in chains(uv):
                ax.plot(seg[:, 0] + dx, seg[:, 1] + dy, color=RED if real else ORANGE, lw=0.9 if real else 0.5,
                        alpha=1 if real else .85, zorder=4 if real else 3, solid_capstyle="round")
            show = labels == "all" or (labels == "real" and real and c["length_m"] >= 0.5)
            if show:
                k = int(np.argmax(uv[:, 1]))
                ax.text(uv[k, 0] + dx + 0.04, uv[k, 1] + dy + 0.03, c["id"].split("-")[-1], fontsize=fs,
                        color=RED if real else "#B5651D", zorder=5, clip_on=True)
        # 제목·개수는 종이 위 간격(pt)으로 띄움 (축척이 달라도 겹치지 않게)
        ax.annotate(face_title(f, frs), (lo[0] + dx, hi[1] + dy), xytext=(0, 3 + fs * 1.7 * 1.25), textcoords="offset points",
                    fontsize=fs * 2.3, fontweight="bold", color=INK, va="bottom", annotation_clip=False)
        ax.annotate(face_counts(f, frs, cracks_by, inside), (lo[0] + dx, hi[1] + dy), xytext=(0, 3),
                    textcoords="offset points", fontsize=fs * 1.7, color=MUTED, va="bottom", annotation_clip=False)


def key_plan(fig, frs, walls, axis_deg, rect=(0.80, 0.885, 0.17, 0.1)):
    """면 배치도: 교각을 위에서 본 사각형에 면 이름 + 북쪽 화살표."""
    ax = fig.add_axes(rect)
    ax.set_xlim(-2.6, 2.6)
    ax.set_ylim(-1.5, 1.5)
    ax.set_aspect("equal")
    ax.axis("off")
    a = math.radians(axis_deg or 0)
    corners = []
    for k in range(4):  # 벽 법선 방향 k·90° + axis, 꼭짓점은 그 사이
        t = a + math.radians(45 + 90 * k)
        corners.append((math.sin(t) * 0.85, math.cos(t) * 0.85))
    corners.append(corners[0])
    ax.plot(*zip(*corners), color=INK, lw=1.2)
    for f in walls:
        t = math.radians(frs[f]["az"])
        ax.text(math.sin(t) * 1.25, math.cos(t) * 1.15, FACE_KO[f].replace("측면", ""), ha="center", va="center",
                fontsize=8, color=RED, fontweight="bold")
    ax.annotate("", xy=(2.1, 1.3), xytext=(2.1, 0.3), arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.2))
    ax.text(2.1, -0.05, "N", ha="center", va="top", fontsize=9, fontweight="bold", color=INK)
    ax.text(-2.6, -1.5, "면 배치 (위에서 봄)", fontsize=7.5, color=MUTED, va="bottom")


def fit_scale(ax_w_mm, ax_h_mm, W_m, H_m):
    need = max(W_m * 1000 / ax_w_mm, H_m * 1000 / ax_h_mm)
    return next((s for s in SCALES if s >= need), SCALES[-1])


def set_scale(ax, ax_w_mm, ax_h_mm, scale, lo, hi):
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    w, h = ax_w_mm * scale / 1000, ax_h_mm * scale / 1000
    ax.set_xlim(cx - w / 2, cx + w / 2)
    ax.set_ylim(cy - h / 2, cy + h / 2)
    ax.set_aspect("equal")
    ax.axis("off")


SHEET = {  # 종이 방향별 자리 (그림 영역, 범례, 표제란, 주의글 위치)
    "land": {"size": A3, "draw": DRAW, "legend": [0.03, 0.035, 0.2, 0.13], "block": [0.70, 0.035, 0.27, 0.13],
             "notes": (0.25, 0.165, 0.035), "title": (0.03, 0.955, 0.93)},
    "port": {"size": (A3[1], A3[0]), "draw": [0.05, 0.215, 0.9, 0.685], "legend": [0.05, 0.025, 0.3, 0.085],
             "block": [0.52, 0.025, 0.43, 0.085], "notes": (0.05, 0.19, 0.125), "title": (0.05, 0.965, 0.945)},
}


def sheet(plt, title, sub, orient="land"):
    L = SHEET[orient]
    fig = plt.figure(figsize=L["size"])
    fig.text(L["title"][0], L["title"][1], title, fontsize=17, fontweight="bold", color=INK)
    fig.text(L["title"][0], L["title"][2], sub, fontsize=10, color=MUTED)
    return fig


def draw_mm(orient):
    L = SHEET[orient]
    return L["draw"][2] * L["size"][0] * 25.4, L["draw"][3] * L["size"][1] * 25.4


def legend_and_block(fig, elem, meta, scale, notes=None, orient="land"):
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    L = SHEET[orient]
    lg = fig.add_axes(L["legend"])
    lg.axis("off")
    lg.legend(handles=[Line2D([], [], color=RED, lw=1.6, label="균열 (AI 확신 또는 전문가 확인)"),
                       Line2D([], [], color=ORANGE, lw=1.0, label="검토필요 (전문가가 볼 것)"),
                       Patch(facecolor=GRAY, edgecolor="#9AA0A8", label="3D 모델에 찍힌 면")],
              loc="upper left", frameon=False, fontsize=9, title="범례", title_fontsize=10)
    tb = fig.add_axes(L["block"])
    tb.axis("off")
    rows = [("교량 / 부재", f"{elem.split('-')[0]} / {elem}"), ("촬영일", meta.get("shot", "-")),
            ("작성일", datetime.now().strftime("%Y-%m-%d")), ("축척", f"1:{scale} (A3)"), ("작성", "bridgecrack 자동 생성")]
    t = tb.table(cellText=[[a, b] for a, b in rows], colWidths=[0.32, 0.68], loc="upper left", cellLoc="left")
    t.auto_set_font_size(False)
    t.set_fontsize(9)
    for (i, j), cell in t.get_celld().items():
        cell.set_edgecolor("#9AA0A8")
        cell.set_height(0.18)
        if j == 0:
            cell.set_facecolor("#F1F2F4")
    if notes:  # 첫 쪽은 이 자리에 물량표가 들어감
        x, y_head, y_body = L["notes"]
        fig.text(x, y_head, "주의", fontsize=9, fontweight="bold", color=INK, va="top")
        fig.text(x, y_body, "\n".join(notes), fontsize=8, color=MUTED, va="bottom", linespacing=1.5)


def quantity_table(fig, faces, cracks_by, inside, rect=(0.25, 0.035, 0.42, 0.11)):
    ax = fig.add_axes(rect)
    ax.axis("off")
    rows, total = [], 0.0
    for f in faces:
        cs = [c for c, ok in zip(cracks_by[f], inside[f]) if ok]
        total += sum(c["length_m"] for c in cs)
        rows.append([FACE_KO.get(f, f), sum(c["status"] == "균열" for c in cs), sum(c["status"] != "균열" for c in cs),
                     f"{sum(c['length_m'] for c in cs):.1f}", len(cracks_by[f]) - len(cs)])
    # 합계는 반올림 전 길이로 (면별 반올림 값을 더하면 Excel·보고서 합계와 0.1 m 어긋남)
    rows.append(["합계", sum(r[1] for r in rows), sum(r[2] for r in rows), f"{total:.1f}", sum(r[4] for r in rows)])
    t = ax.table(cellText=rows, colLabels=["면", "균열", "검토필요", "총 길이 (m)", "범위 밖 (안 그림)"],
                 loc="upper left", cellLoc="center")
    t.auto_set_font_size(False)
    t.set_fontsize(8.5)
    for (i, j), cell in t.get_celld().items():
        cell.set_edgecolor("#C9CDD2")
        if i == 0 or i == len(rows):
            cell.set_facecolor("#F1F2F4")
            cell.set_text_props(fontweight="bold")


# ---------------------------------------------------------------- DXF (CAD)
def coverage_polys(fps, f, rect, dx=0.0, dy=0.0):
    """사진에 찍힌 곳(회색)의 외곽 다각형들 (면 외곽 직사각형 안으로 자른 좌표 목록)."""
    import cv2
    if f not in fps:
        return []
    m, flo, res = fps[f]
    (x0, y0), (x1, y1) = rect[f]
    out = []
    for c in cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        if len(c) >= 3 and cv2.contourArea(c) * res * res > 0.05:
            p = np.clip(c[:, 0, :] * res + flo, [x0, y0], [x1, y1])
            out.append(p + [dx, dy])
    return out


def write_dxf(path, faces, frs, c2d, cracks_by, inside, fps, off, box, rect):
    import ezdxf
    doc = ezdxf.new("R2018", setup=True)
    doc.units = ezdxf.units.M
    doc.styles.new("KOR", dxfattribs={"font": "malgun.ttf"})
    for name, color in (("면외곽", 7), ("촬영범위", 8), ("격자", 9), ("균열", 1), ("검토필요", 30), ("번호", 7), ("면이름", 7)):
        doc.layers.add(name, color=color)
    msp = doc.modelspace()
    for f in faces:
        dx, dy = off[f]
        lo, hi = box[f]
        (x0, y0), (x1, y1) = rect[f]
        msp.add_lwpolyline([(x0 + dx, y0 + dy), (x1 + dx, y0 + dy), (x1 + dx, y1 + dy), (x0 + dx, y1 + dy)], close=True,
                           dxfattribs={"layer": "면외곽"})
        for p in coverage_polys(fps, f, rect, dx, dy):
            msp.add_lwpolyline(p.tolist(), close=True, dxfattribs={"layer": "촬영범위"})
        for i in range(math.ceil(x0), math.floor(x1) + 1):
            msp.add_line((i + dx, y0 + dy), (i + dx, y1 + dy), dxfattribs={"layer": "격자"})
        for j in range(math.ceil(y0), math.floor(y1) + 1):
            msp.add_line((x0 + dx, j + dy), (x1 + dx, j + dy), dxfattribs={"layer": "격자"})
        for c, uv, ok in zip(cracks_by[f], c2d[f], inside[f]):
            if not ok:
                continue
            for seg in chains(uv):
                msp.add_lwpolyline((seg + [dx, dy]).tolist(), dxfattribs={"layer": "균열" if c["status"] == "균열" else "검토필요"})
            k = int(np.argmax(uv[:, 1]))
            msp.add_text(c["id"], height=0.05, dxfattribs={"layer": "번호", "style": "KOR"}).set_placement(
                (uv[k, 0] + dx + 0.04, uv[k, 1] + dy + 0.03))
        msp.add_text(face_title(f, frs), height=0.3, dxfattribs={"layer": "면이름", "style": "KOR"}).set_placement(
            (lo[0] + dx, hi[1] + dy + 0.4))
    doc.saveas(path)


# ---------------------------------------------------------------- GeoPackage (QGIS 입면 보기)
def write_gpkg(path, work, faces, frs, c2d, cracks_by, inside, fps, off, rect):
    """망도와 같은 전개 좌표(미터, 지도 좌표계 없음)를 QGIS 용 레이어로: faces(면 외곽 직사각형), coverage(사진에 찍힌
    곳), cracks(균열 선 + 주요 균열·사람 판정·사진 경로). 위성 지도 대신 면 위에 균열을 보여 주는 데 쓴다."""
    import geopandas as gpd
    from shapely.geometry import LineString, MultiLineString, Polygon, box as sbox
    sys.path.insert(0, str(HERE))
    import critical
    crit = critical.pick(work)
    kind = {**{c["id"]: "주요" for c in crit["main"]}, **{c["id"]: "후보" for c in crit["cand"]}}
    human = {c["id"]: c.get("human") for c in crit["main"] + crit["cand"] + crit["removed"]}
    face_rows, cov_rows, crack_rows = [], [], []
    for f in faces:
        dx, dy = off[f]
        (x0, y0), (x1, y1) = rect[f]
        cs = [c for c, ok in zip(cracks_by[f], inside[f]) if ok]
        face_rows.append({"face": f, "name": FACE_KO.get(f, f), "azimuth": frs[f].get("az"),
                          "view": {"wall": "정면", "B": "아래에서 봄", "T": "위에서 봄"}[frs[f]["kind"]],
                          "width_m": round(x1 - x0, 1), "height_m": round(y1 - y0, 1), "cracks": len(cs),
                          "critical": sum(kind.get(c["id"]) == "주요" for c in cs),
                          "length_m": round(sum(c["length_m"] for c in cs), 2),
                          "geometry": sbox(x0 + dx, y0 + dy, x1 + dx, y1 + dy)})
        for p in coverage_polys(fps, f, rect, dx, dy):
            cov_rows.append({"face": f, "geometry": Polygon(p).buffer(0)})
        for c, uv, ok in zip(cracks_by[f], c2d[f], inside[f]):
            if not ok:
                continue
            segs = [LineString(s + [dx, dy]) for s in chains(uv)]
            crack_rows.append({"id": c["id"], "face": f, "status": c["status"], "critical": kind.get(c["id"], ""),
                               "human": {"yes": "균열 맞음", "no": "아님"}.get(human.get(c["id"]), ""),
                               "length_m": round(c["length_m"], 3), "width_max_mm": round(c["width_max_mm"], 2),
                               "width_est_max_mm": None if c.get("width_est_max_mm") is None else round(c["width_est_max_mm"], 2),
                               "photos": c.get("photos"), "photo": f"photos/{c['id']}.jpg",
                               "geometry": segs[0] if len(segs) == 1 else MultiLineString(segs)})
    import warnings
    warnings.filterwarnings("ignore", message="'crs' was not provided")  # 전개 좌표라 지도 좌표계가 원래 없음
    Path(path).unlink(missing_ok=True)
    for name, rows in (("faces", face_rows), ("coverage", cov_rows), ("cracks", crack_rows)):
        if rows:
            gpd.GeoDataFrame(rows, geometry="geometry").to_file(path, layer=name, driver="GPKG")
    return path


# ---------------------------------------------------------------- 메인
def build(work, out=None, qa=None, only=None, suffix=""):
    """only = 그릴 균열 번호 집합 (예: 주요 균열만), suffix = 파일 이름 꼬리 (예: '_주요균열')."""
    from matplotlib.backends.backend_pdf import PdfPages
    work = Path(work)
    elem, c3, proj, photos, rep = load(work)
    out = Path(out) if out else work / "결과"
    out.mkdir(parents=True, exist_ok=True)
    cracks = c3["cracks"] if only is None else [c for c in c3["cracks"] if c["id"] in only]
    if not cracks:
        raise SystemExit("균열이 없어 망도를 그리지 않습니다")
    # 사람이 '균열'이라 한 것(검수·판정 이어받기)은 검증기가 확신하지 않았어도 균열로 그리고 센다 (주요 균열 목록과 같은 기준)
    import critical
    import joint_lines
    hv = critical.human(elem, c3["cracks"], work)
    # 곧은 가로·세로 이음선(시공·거푸집 이음, 11/26 교수님 피드백)은 균열이 아니라 그리지 않음 - 사람이 '균열'로 본 것만 그림
    jl = joint_lines.find(c3["cracks"], (c3.get("orient") or {}).get("wall_axis_deg") or 0.0, critical.rules(),
                          joint_lines.saved_rough(work))
    cracks = [c for c in cracks if not (c["id"] in jl and hv.get(c["id"]) != "yes")]
    if not cracks:
        raise SystemExit("곧은 이음선을 빼고 나니 그릴 균열이 없습니다")
    cracks = [{**c, "status": "균열"} if hv.get(c["id"]) == "yes" else c for c in cracks]
    import paths
    folder = paths.photo_dir(rep.get("folder") or c3["summary"].get("사진폴더"))  # 데이터 폴더가 옮겨졌으면 지금 위치 (2026-11-17)
    R, axis_deg = orientation(c3, proj, photos, folder)
    # 측량 태그 보정 축척 (project_to_3d 가 orient.georef 에 저장, 11/15): 모델 좌표에 곱해 망도의 m 를 실제 크기로
    gs = float(((c3.get("orient") or {}).get("georef") or {}).get("scale", 1.0))
    if gs != 1.0:
        cracks = [{**c, "pts": (np.asarray(c["pts"], float) * gs).tolist()} for c in cracks]
    V, F, Fn = load_mesh(proj, R)
    V = V * gs
    allpts = np.vstack([np.asarray(c["pts"], float) for c in cracks]) @ R.T
    if axis_deg is None:
        axis_deg = mesh_wall_axis(V, F, Fn, allpts)
    frs = frames(cracks, R, axis_deg)
    cracks_by = {f: [c for c in cracks if c["face"] == f] for f in frs}
    c2d = {f: [to2d(np.asarray(c["pts"], float) @ R.T, frs[f]) for c in cracks_by[f]] for f in frs}
    for f, fr in frs.items():  # 벽 균열들의 앞뒤 위치 (회색 범위를 그 근처 표면만 칠하려고)
        if fr["kind"] == "wall":
            P = np.vstack([np.asarray(c["pts"], float) @ R.T for c in cracks_by[f]])
            fr["depth0"] = float(np.median((P - fr["p0"]) @ fr["n"]))
    fps = footprints(V, F, Fn, frs, c2d)
    box, inside = boxes(frs, c2d)
    # 주요 균열(only 를 주면 그 균열들)은 면 범위(균열 점의 2~98 %) 밖이어도 빼지 않고 범위를 넓혀 그린다 (11/10: S1 하면의
    # 사람 확정 주요 균열 3.2 m 가 범위 밖으로 빠져 전체 망도·QGIS 입면도의 주요 균열이 목록보다 1개 적었고, P2 주요 균열
    # 망도는 2개를 '범위 밖'으로 안 그렸음)
    main_ids = set(only) if only is not None else {c["id"] for c in critical.pick(work)["main"]}
    for f in frs:
        for k, c in enumerate(cracks_by[f]):
            if not inside[f][k] and c["id"] in main_ids:
                inside[f][k] = True
                q = c2d[f][k]
                box[f] = (np.minimum(box[f][0], q.min(0) - 0.3), np.maximum(box[f][1], q.max(0) + 0.3))
    for f, (m, flo, res) in fps.items():  # 회색 면을 그림 범위(+0.3 m)로 잘라 냄 (외곽선·DXF 도 같이 잘림)
        lo, hi = box[f]
        i0, j0 = np.floor((lo - 0.3 - flo) / res).astype(int)
        i1, j1 = np.ceil((hi + 0.3 - flo) / res).astype(int)
        keep = np.zeros_like(m)
        keep[max(j0, 0):max(j1, 0), max(i0, 0):max(i1, 0)] = 1
        m &= keep
    rect = face_rects(fps, box, c2d)
    for f, (rlo, rhi) in rect.items():  # 그림 범위가 면 외곽 직사각형을 다 담도록
        box[f] = (np.minimum(box[f][0], rlo), np.maximum(box[f][1], rhi))
    meta = {"shot": shot_date(photos)}
    FS = 4.2  # 전체 시트의 번호 글자 크기(pt). 제목은 2.3배, 개수 줄은 1.7배

    def room(scale, fs=FS):
        """그 축척에서 제목 두 줄이 차지하는 높이(m)와 면별 제목 폭(m)."""
        m = scale / 1000 * 0.3528  # pt -> m
        h = (3 + fs * 1.7 * 1.25 + fs * 2.3 * 1.3) * m
        w = {f: max(text_mm(face_title(f, frs), fs * 2.3), text_mm(face_counts(f, frs, cracks_by, inside), fs * 1.7))
             * scale / 1000 + 0.3 for f in frs}
        return w, h

    def extent(faces, off, title_h):
        a = np.array([p for f in faces for p in (box[f][0] + off[f], box[f][1] + off[f] + [0, title_h])])
        return a.min(0) - 0.4, a.max(0) + 0.4

    # 배치 -> 축척 -> 그 축척에서 제목이 들어가게 칸을 넓혀 다시 배치 (몇 번이면 같은 축척으로 수렴).
    # 상면·하면을 벽 아래 줄에 둘 때와 오른쪽에 둘 때 중 더 크게(축척 숫자가 작게) 그려지는 쪽을 고름
    aw, ah = draw_mm("land")

    def arrange(bt_right):
        slot, title_h, scale = {}, 1.0, None
        for _ in range(4):
            walls, off = layout(frs, box, slot, title_h=title_h, bt_right=bt_right)
            faces = walls + [f for f in ("B", "T") if f in frs]
            lo_all, hi_all = extent(faces, off, title_h)
            s = fit_scale(aw, ah, *(hi_all - lo_all))
            if s == scale:
                break
            scale = s
            slot, title_h = room(scale)
        return scale, walls, off, faces, lo_all, hi_all

    scale, walls, off, faces, lo_all, hi_all = min((arrange(False), arrange(True)), key=lambda r: r[0])
    px = rep.get("pixel_mm")
    n_out = sum(not ok for f in faces for ok in inside[f])
    notes = ["· 균열 위치·모양은 3D 모델 기준. 절대 좌표는 드론 GPS 오차(수 m)가 있어 참고용",
             "· 면 이름은 사진 수평선·드론 나침반 기준 (현장에서 한 번 확인 권장)",
             f"· 폭은 사진 해상도 한계로 약 {2 * px:.1f} mm 미만은 신뢰 낮음" if px else "· 폭은 사진 해상도 한계가 있음",
             "· 균열별 길이·폭: 균열목록.xlsx. 번호는 면별 순번 (예: SW-C012 → C012)"
             + (f" · 면 범위 밖 검출 {n_out}개는 안 그림" if n_out else "")]

    plt = setup_mpl()
    pdf_path, png_path, dxf_path = (out / f"{elem}_외관조사망도{suffix}.{e}" for e in ("pdf", "png", "dxf"))
    with PdfPages(pdf_path) as pdf:
        n_real = sum(c["status"] == "균열" for c in cracks)
        if only is None:
            title, sub, lab = f"{elem}  외관조사망도 (전개도)", (
                f"벽면은 교각을 돌며 이웃한 순서로 펼침 (앞 면의 오른쪽 끝 = 다음 면의 왼쪽 끝) · 격자 1 m · "
                f"통합 균열 {len(cracks)}개 (균열 {n_real}) · 번호는 0.5 m 이상 '균열'만 (전체 번호는 다음 쪽부터)"), "real"
        else:  # 주요 균열만: 개수가 적으니 첫 쪽부터 모든 번호
            title, sub, lab = f"{elem}  외관조사망도 - 주요 균열만", (
                f"주요 균열 {len(cracks)}개만 표시 (아주 작은 균열·확신 낮은 검출은 뺌, 기준은 주요균열.xlsx) · "
                f"벽면은 교각을 돌며 이웃한 순서로 펼침 · 격자 1 m"), "all"
        fig = sheet(plt, title, sub)
        ax = fig.add_axes(SHEET["land"]["draw"])
        draw_faces(ax, faces, frs, c2d, cracks_by, inside, fps, off, box, lab, FS, rect)
        set_scale(ax, aw, ah, scale, lo_all, hi_all)
        key_plan(fig, frs, walls, axis_deg)
        quantity_table(fig, faces, cracks_by, inside)
        legend_and_block(fig, elem, meta, scale)
        fig.savefig(png_path, dpi=130)
        pdf.savefig(fig)
        plt.close(fig)
        for i, f in enumerate(faces):  # 면별 확대: 세로로 긴 면은 A3 세로
            lo, hi = box[f]
            fs = 4.5 if len(cracks_by[f]) < 300 else 3.8
            w_m, h_m = hi - lo
            orient = "port" if h_m > w_m * 1.1 else "land"
            faw, fah = draw_mm(orient)
            sc = None
            for _ in range(3):  # 제목 높이도 축척에 따라 달라지므로 두세 번 맞춤
                th = room(sc, fs)[1] if sc else 1.0
                s = fit_scale(faw, fah, w_m + 0.6, h_m + th + 0.6)
                if s == sc:
                    break
                sc = s
            th = room(sc, fs)[1]
            dx, dy = off[f]
            flo, fhi = lo + [dx, dy] - 0.3, hi + [dx, dy + th] + 0.3
            fig = sheet(plt, f"{elem}  {face_title(f, frs)}" + (" - 주요 균열" if only is not None else ""),
                        "모든 균열 번호 표시 · 빨강 = 균열, 주황 = 검토필요 · 격자 1 m", orient)
            ax = fig.add_axes(SHEET[orient]["draw"])
            draw_faces(ax, [f], frs, c2d, cracks_by, inside, fps, off, box, "all", fs, rect)
            set_scale(ax, faw, fah, sc, flo, fhi)
            legend_and_block(fig, elem, meta, sc, notes, orient)
            if qa:
                fig.savefig(Path(qa) / f"{elem}{suffix}_face{i + 1}_{f}.png", dpi=90)
            pdf.savefig(fig)
            plt.close(fig)
    write_dxf(dxf_path, faces, frs, c2d, cracks_by, inside, fps, off, box, rect)
    gpkg = ""
    if only is None:  # QGIS 입면 보기용 (전체 균열 기준 좌표, 주요 균열은 critical 필드로 구분)
        gpkg = ", " + write_gpkg(out / f"{elem}_외관조사망도.gpkg", work, faces, frs, c2d, cracks_by, inside, fps, off,
                                 rect).name
    print(f"외관조사망도: {pdf_path.name} ({1 + len(faces)}쪽), {dxf_path.name}, {png_path.name}{gpkg} - 축척 1:{scale}, "
          f"면 {', '.join(face_title(f, frs) for f in faces)}, 범위 밖 {n_out}개")
    return pdf_path, png_path, dxf_path


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    qa = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--qa=")), None)
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    build(args[0], args[1] if len(args) > 1 else None, qa)
