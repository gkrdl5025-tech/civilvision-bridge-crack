r"""
교수님 iTwin 성과품(.3sm, ContextCapture / iTwin Capture)에서 한 부재 자리만 꺼내 관리 화면 3D(/v4)용 GLB 로 만든다
(2026-11-30, 사용자 "3D 모델링된 성과품 보내줬잖아 ... 그거 활용해" - 우리 SfM 모델은 성긴 점으로 만든 면이라 알아볼 수 없었음).

  python tools\ref3d_from_sm.py <.3sm> runs_full\HC-P2-BR [--max-faces 2500000] [--tex-max 1024] [--margin 4]
  -> runs_full\<부재>\결과\ref3d\model.glb, info.json   (관리 화면 /v4 가 있으면 이것을 먼저 보여 줌)

- 자리: 그 부재 균열(결과\<부재>_균열.gpkg 의 cracks_tm, EPSG:5187)의 1~99 % 범위 ± margin.
- 좌표: 성과품은 Korea 2000 / East Belt (EPSG:5187 정의). 관리 화면 3D 는 우리 모델 좌표(viewer\cracks.json 의 pts)를 쓰므로,
  같은 균열의 두 좌표(cracks_3d.json pts ↔ cracks_tm)로 닮음 변환을 맞추고 그 역으로 성과품 점을 옮긴다 (P2 교량부: 축척 1.000286,
  회전 0°, 잔차 최대 2 mm - 우리 결과를 측량 좌표로 바꾼 식 그대로이므로 거의 정확).
- 단계: 범위에 걸치는 노드만, 면 수 합이 max_faces 이하인 가장 깊은 단계 (그보다 얕은 잎은 그대로). 범위 밖 면(무게중심)은 뺌.
- 텍스처: 노드마다 JPEG 하나, 긴 변 tex_max 픽셀 이하. UV 는 .3sm 그대로 (v=0 이 그림 아래 = OBJ 규칙, trimesh 가 glTF 로 쓸 때 뒤집음).
- 확인: 우리 균열 점(전체·주요)에서 성과품 표면까지 거리 (open3d) - 가까우면 균열 선이 표면에 얹혀 보임. 성과품이 덮지 않는 곳은 info.json 의
  'coverage' 에. .3sm 은 읽기 전용으로 엶.
"""
import argparse
import io
import json
import struct
import sys
import time
import zlib
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tools"))


def fit_model_to_tm(work):
    """우리 모델 좌표 -> EPSG:5187 닮음 변환 (s, R, t) 과 잔차(m). 같은 균열의 cracks_3d.json pts 와 cracks_tm 꼭짓점을 짝지음."""
    import geopandas as gpd
    elem = work.name
    pts = {c["id"]: np.asarray(c["pts"], float)
           for c in json.load(open(work / "2d" / "3d" / f"{elem}_cracks_3d.json", encoding="utf-8"))["cracks"]}
    g = gpd.read_file(work / "결과" / f"{elem}_균열.gpkg", layer="cracks_tm")
    assert g.crs and g.crs.to_epsg() == 5187, f"cracks_tm 좌표계가 EPSG:5187 이 아님: {g.crs}"
    A, B = [], []
    for cid, geom in zip(g["id"], g.geometry):
        if geom is None or geom.is_empty or not geom.has_z or cid not in pts:
            continue
        Q = np.vstack([np.asarray(ln.coords, float) for ln in ([geom] if geom.geom_type == "LineString" else list(geom.geoms))])
        if len(Q) == len(pts[cid]):
            A.append(pts[cid])
            B.append(Q)
    A, B = np.vstack(A), np.vstack(B)
    ma, mb = A.mean(0), B.mean(0)
    a, b = A - ma, B - mb
    U, S, Vt = np.linalg.svd(b.T @ a / len(A))
    D = np.eye(3)
    D[2, 2] = np.sign(np.linalg.det(U @ Vt))
    R = U @ D @ Vt
    s = float(np.trace(np.diag(S) @ D) / ((a ** 2).sum() / len(A)))
    t = mb - s * R @ ma
    res = np.linalg.norm(B - (s * (R @ A.T).T + t), axis=1)
    return s, R, t, res, B


def box_hit(e, lo, hi):
    return all(e[i] <= hi[i] and e[i + 3] >= lo[i] for i in range(3))


def choose_nodes(con, lo, hi, max_faces, flo=None, fhi=None, focus_faces=None):
    """범위(lo~hi)에 걸치는 노드 가운데, 면 수 합이 max_faces 이하인 가장 깊은 단계의 노드 (+ 그보다 얕은 잎).
    flo~fhi (균열 둘레)를 주면 그 상자에 걸치는 노드는 더 깊이: 그 노드들의 면 수 합이 focus_faces 이하인 가장 깊은 단계까지
    (균열을 가까이 볼 때 선명하게, 멀리 있는 교각 아래쪽·바닥은 거칠게 - 화면 그래픽카드 메모리를 아끼려고).
    돌려줌: (노드 목록, 바깥 깊이, 균열 둘레 깊이, 노드 정보)."""
    kids, info = defaultdict(list), {}
    for nid, par, res, nfi, tid, ext in con.execute(
            "select NodeId, ParentNodeId, Resolution, NbFaceIndexes, TexID, Extent from SMNodeHeader"):
        kids[par].append(nid)
        info[nid] = (res, (nfi or 0) // 3, tid, struct.unpack("<6d", ext))
    root = con.execute("select RootNodeId from SMMasterHeader").fetchone()[0]

    def cut(depth, fdepth=None):
        out, stack = [], [root]
        while stack:
            n = stack.pop()
            e = info[n][3]
            if not box_hit(e, lo, hi):
                continue
            ch = kids.get(n, [])
            want = fdepth if (fdepth is not None and box_hit(e, flo, fhi)) else depth
            if not ch or (info[n][0] >= want and info[n][1] > 0):
                out.append(n)
            else:
                stack.extend(ch)
        return out

    depths = sorted({v[0] for v in info.values()})
    best, depth = cut(0), 0
    for d in depths:
        c = cut(d)
        if sum(info[n][1] for n in c) > max_faces:
            break
        best, depth = c, d
    fdepth = depth
    if flo is not None and focus_faces:
        for d in [x for x in depths if x > depth]:
            c = cut(depth, d)
            if sum(info[n][1] for n in c if box_hit(info[n][3], flo, fhi)) > focus_faces:
                break
            best, fdepth = c, d
    return best, depth, fdepth, info


def pad_texture(im, UV, FT, tex_max):
    """텍스처의 빈 곳(검정)을 둘레 색으로 메운 뒤 줄인다 -> JPEG 바이트.
    그냥 줄이면(그리고 화면이 멀리서 작게 그릴 때) 조각 가장자리에 검정이 섞여 타일 경계마다 어두운 줄이 생긴다 (11/30 화면에서 확인).
    쓰인 곳 = 이 노드의 UV 삼각형을 칠한 곳 (어두운 진짜 화소를 빈 곳으로 잘못 보지 않게 색이 아니라 UV 로 가림)."""
    import cv2
    from PIL import Image
    a = np.asarray(im.convert("RGB"), np.float32)
    H, W = a.shape[:2]
    tri = UV[FT]  # (n, 3, 2), v=0 이 그림 아래
    px = np.empty_like(tri)
    px[..., 0] = tri[..., 0] * W - 0.5
    px[..., 1] = (1.0 - tri[..., 1]) * H - 0.5
    m = np.zeros((H, W), np.uint8)
    cv2.fillPoly(m, np.round(px).astype(np.int32), 1)
    # 조각 가장자리 한 줄은 믿지 않는다 (그림에 여백 없이 검정과 맞닿아 있으면 그 줄에 검정이 섞여 있음 - 시험 33 의 장난감 그림에서 확인):
    # 한 화소 깎고 안쪽 색으로 다시 메움. 깎으면 통째로 없어지는 가는 조각은 그대로 둠
    k3 = np.ones((3, 3), np.uint8)
    core = cv2.erode(m, k3)
    m = core | (m & (1 - cv2.dilate(core, k3)))
    w = m.astype(np.float32)
    fill = a * w[..., None]
    for k in (3, 5, 9, 17, 33, 65, 129):  # 가까운 곳부터 차례로 번져 나가게
        if w.min() > 0.5:
            break
        num, den = cv2.blur(fill, (k, k)), cv2.blur(w, (k, k))
        upd = (w < 0.5) & (den > 1e-4)
        fill[upd] = num[upd] / den[upd][:, None]
        w[upd] = 1.0
    if w.min() < 0.5:  # 아주 먼 빈 곳은 쓰인 곳의 평균 색
        fill[w < 0.5] = a[m > 0].mean(0) if m.any() else 128.0
    out = Image.fromarray(np.clip(np.where(m[..., None] > 0, a, fill), 0, 255).astype(np.uint8))
    if max(out.size) > tex_max:
        k = tex_max / max(out.size)
        out = out.resize((max(1, round(out.width * k)), max(1, round(out.height * k))), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def node_mesh(con, nid, tid, lo, hi, S2M, tex_max, cache):
    """노드 하나 -> trimesh (우리 모델 좌표, 텍스처 있으면 TextureVisuals). 범위 밖이거나 비면 None.
    lo~hi = 우리 모델 좌표의 상자, S2M = 성과품 좌표 -> 우리 모델 좌표 (4x4, 축척 포함)."""
    import trimesh
    from PIL import Image
    r = con.execute("select PointData, IndexData from SMPoint where NodeId=?", (nid,)).fetchone()
    if not r or not r[0] or not r[1]:
        return None
    P = np.frombuffer(zlib.decompress(r[0]), "<f8").reshape(-1, 3)
    F = np.frombuffer(zlib.decompress(r[1]), "<i4").reshape(-1, 3).astype(np.int64) - 1
    if not len(F) or F.min() < 0 or F.max() >= len(P):
        return None
    A3, b3 = S2M[:3, :3], S2M[:3, 3]
    c = P[F].mean(1) @ A3.T + b3
    keep = np.all((c >= lo) & (c <= hi), axis=1)
    if not keep.any():
        return None
    u = con.execute("select UVData, UVIndexData from SMUVs where NodeId=?", (nid,)).fetchone()
    UV = FT = None
    if u and u[0] and u[1]:
        UV = np.frombuffer(zlib.decompress(u[0]), "<f8").reshape(-1, 2)
        FT = np.frombuffer(zlib.decompress(u[1]), "<i4").reshape(-1, 3).astype(np.int64) - 1
        if len(FT) != len(F) or FT.min() < 0 or FT.max() >= len(UV):
            UV = FT = None
    F = F[keep]
    img = None
    if UV is not None and tid is not None and tid >= 0:
        if tid not in cache:
            row = con.execute("select TexData from SMTexture where NodeId=?", (tid,)).fetchone()  # 'NodeId' 칸 = 텍스처 번호
            blob = row[0] if row else None
            cache[tid] = None
            if blob and len(blob) > 16 and blob[16:18] == b"\xff\xd8":
                # 빈 곳을 메우고 줄인 JPEG 바이트로 들고 있다가 쓸 때 연다 (메모리 적게, glb 에도 JPEG 로). 텍스처는 노드마다 하나라
                # 이 노드의 UV 전체(범위 밖으로 잘린 면 포함)로 쓰인 곳을 가린다
                cache[tid] = pad_texture(Image.open(io.BytesIO(blob[16:])), UV, FT, tex_max)
        if cache[tid] is not None:
            img = Image.open(io.BytesIO(cache[tid]))
    if img is not None:
        FT = FT[keep]
        key = F.ravel() * (len(UV) + 1) + FT.ravel()  # 꼭짓점 + UV 짝마다 점 하나 (OBJ 의 f v/vt 를 glTF 로)
        uk, inv = np.unique(key, return_inverse=True)
        V = P[uk // (len(UV) + 1)]
        T = UV[uk % (len(UV) + 1)]
        faces = inv.reshape(-1, 3)
    else:
        used, inv = np.unique(F.ravel(), return_inverse=True)
        V, T, faces = P[used], None, inv.reshape(-1, 3)
    Vm = V @ A3.T + b3  # 성과품 좌표 -> 우리 모델 좌표
    if img is not None:
        vis = trimesh.visual.texture.TextureVisuals(uv=T, material=trimesh.visual.material.PBRMaterial(
            baseColorTexture=img, metallicFactor=0.0, roughnessFactor=1.0, doubleSided=True))
        return trimesh.Trimesh(vertices=Vm, faces=faces, visual=vis, process=False)
    m = trimesh.Trimesh(vertices=Vm, faces=faces, process=False)
    m.visual.face_colors = [150, 150, 150, 255]
    return m


def main():
    ap = argparse.ArgumentParser(description="교수님 iTwin 성과품(.3sm)에서 부재 자리만 꺼내 /v4 3D 용 GLB")
    ap.add_argument("sm")
    ap.add_argument("work", help=r"부재 결과 폴더 (예: runs_full\HC-P2-BR)")
    ap.add_argument("--max-faces", type=int, default=300000, help="바깥(교각 아래쪽·바닥 등)의 면 수 상한 -> 그 단계")
    ap.add_argument("--focus-faces", type=int, default=600000, help="균열 둘레(균열 범위 ± focus-margin)의 면 수 상한 -> 더 깊은 단계")
    ap.add_argument("--focus-margin", type=float, default=1.5)
    ap.add_argument("--tex-max", type=int, default=512, help="텍스처 긴 변 (픽셀). 화면 그래픽카드 메모리: 장수 x 변^2 x 4바이트 x 1.33")
    ap.add_argument("--focus-tex-max", type=int, default=None, help="균열 둘레 텍스처 긴 변 (기본: tex-max 와 같게, 그래픽카드가 비면 1024)")
    ap.add_argument("--margin", type=float, default=4.0, help="균열 범위 바깥으로 남길 가로 여유 (m)")
    ap.add_argument("--crop-z", action="store_true", help="높이도 균열 범위 ± margin 으로 자름 (기본: 바닥부터 꼭대기까지 - 교각이 통째로 보이게)")
    ap.add_argument("--fill-gap", type=float, default=0.35, help="우리 사진 모델 면 가운데 성과품 표면에서 이보다 먼 것만 fill.glb 로 (m)")
    ap.add_argument("--local-align", default=None,
                    help=r"측량 좌표가 없는 성과품(임의 지역 좌표)일 때: tools\ref3d_register_local.py 가 만든 local_align.json (성과품 좌표 -> 우리 모델 좌표)")
    ap.add_argument("--name", default="model", help="출력 이름 (<이름>.glb). 다른 성과품을 같이 둘 때 바꿈 - model 이 아니면 <이름>_info.json·<이름>_fill.glb")
    ap.add_argument("--label", default=None, help="info.json 의 source_note (화면에는 안 나옴)")
    ap.add_argument("--out", default=None, help=r"기본: <work>\결과\ref3d")
    a = ap.parse_args()
    import trimesh
    import sm_to_obj as SM
    t0 = time.time()
    work = Path(a.work).resolve()
    out = Path(a.out) if a.out else work / "결과" / "ref3d"
    out.mkdir(parents=True, exist_ok=True)
    cracks = json.load(open(work / "2d" / "3d" / f"{work.name}_cracks_3d.json", encoding="utf-8"))["cracks"]
    Pm = np.vstack([np.asarray(c["pts"], float) for c in cracks])  # 우리 모델 좌표
    S2M, how = np.eye(4), {}
    if a.local_align:  # 임의 지역 좌표 성과품: 모양으로 맞춘 닮음 변환
        la = json.load(open(a.local_align, encoding="utf-8"))
        if not la.get("ok"):
            raise SystemExit(f"local_align.json 이 '믿을 만함'이 아님 ({a.local_align}) - 쓰지 않음")
        S2M = np.array(la["T"], float)
        how = {"local_align": {k: la.get(k) for k in ("source", "anchor", "scale", "chosen", "fit_pct", "rmse_cm", "anchor_fit_pct", "anchor_rmse_cm")}}
        print(f"임의 좌표 성과품 -> 우리 모델 좌표: 축척 {la['scale']:.4f} ({la['chosen']}, 겹치는 교각에서 남은 거리 {la['anchor_rmse_cm']} cm)", flush=True)
    else:  # 측량 좌표(EPSG:5187) 성과품: 우리 결과를 측량 좌표로 바꾼 식의 역
        s, R, t, res, _ = fit_model_to_tm(work)
        S2M[:3, :3], S2M[:3, 3] = R.T / s, -(R.T @ t) / s
        how = {"model_to_tm": {"scale": s, "R": R.round(9).tolist(), "t": t.round(4).tolist(),
                               "residual_mm": {"max": round(float(res.max()) * 1000, 2), "median": round(float(np.median(res)) * 1000, 3)}}}
        print(f"우리 모델 -> EPSG:5187: 축척 {s:.6f}, z축 회전 {np.degrees(np.arctan2(R[1, 0], R[0, 0])):.4f}°, 잔차 최대 {res.max() * 1000:.1f} mm",
              flush=True)
    assert np.linalg.det(S2M[:3, :3]) > 0, "거울상 변환 (면 앞뒤가 뒤집힘)"
    M2S = np.linalg.inv(S2M)
    lo_m, hi_m = np.percentile(Pm, 1, 0) - a.margin, np.percentile(Pm, 99, 0) + a.margin
    if not a.crop_z:
        lo_m[2], hi_m[2] = -1e4, 1e4
    flo_m, fhi_m = np.percentile(Pm, 1, 0) - a.focus_margin, np.percentile(Pm, 99, 0) + a.focus_margin

    def src_box(lo, hi):  # 우리 모델 좌표 상자 -> 성과품 좌표에서 그것을 감싸는 상자 (노드 범위와 견줄 때)
        c = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]) @ M2S[:3, :3].T + M2S[:3, 3]
        return c.min(0), c.max(0)

    lo, hi = src_box(lo_m, hi_m)
    flo, fhi = src_box(flo_m, fhi_m)
    ftex = a.focus_tex_max or a.tex_max
    con = SM.open_ro(a.sm)
    nodes, depth, fdepth, info = choose_nodes(con, lo, hi, a.max_faces, flo, fhi, a.focus_faces)
    n_focus = sum(box_hit(info[n][3], flo, fhi) for n in nodes)
    print(f"노드 {len(nodes)}개 (바깥 깊이 {depth}, 균열 둘레 깊이 {fdepth} - {n_focus}개), 면 합 {sum(info[n][1] for n in nodes):,} (자르기 전)",
          flush=True)
    scene, cache, nf = trimesh.Scene(), {}, 0
    for k, nid in enumerate(nodes):
        m = node_mesh(con, nid, info[nid][2], lo_m, hi_m, S2M, ftex if box_hit(info[nid][3], flo, fhi) else a.tex_max, cache)
        if m is not None:
            scene.add_geometry(m, geom_name=f"n{nid}")
            nf += len(m.faces)
        if (k + 1) % 200 == 0:
            print(f"  {k + 1}/{len(nodes)} 노드, 면 {nf:,}, {time.time() - t0:.0f}초", flush=True)
    con.close()
    glb = out / f"{a.name}.glb"
    scene.export(glb)
    print(f"GLB {glb.stat().st_size / 1e6:.1f} MB, 면 {nf:,}, 텍스처 {sum(v is not None for v in cache.values())}장", flush=True)

    # 확인: 우리 균열 점 -> 성과품 표면 거리 (우리 모델 좌표)
    import open3d as o3d
    import critical
    mesh = trimesh.util.concatenate([g for g in scene.geometry.values()])
    o = mesh.vertices.mean(0)
    tm = o3d.t.geometry.TriangleMesh()
    tm.vertex.positions = o3d.core.Tensor((mesh.vertices - o).astype(np.float32))
    tm.triangle.indices = o3d.core.Tensor(np.asarray(mesh.faces, np.int32))
    rs = o3d.t.geometry.RaycastingScene()
    rs.add_triangles(tm)
    pick = critical.pick(work)
    main_ids = {c["id"] for c in pick["main"]}
    cand_ids = {c["id"] for c in pick["cand"]}

    def dist(ids=None):
        P = np.vstack([np.asarray(c["pts"], float) for c in cracks if ids is None or c["id"] in ids] or [np.zeros((0, 3))])
        if not len(P):
            return {}
        d = rs.compute_distance(o3d.core.Tensor((P - o).astype(np.float32))).numpy()
        return {"points": int(len(P)), "median_cm": round(float(np.median(d)) * 100, 1),
                "within5cm_pct": round(float((d < 0.05).mean()) * 100, 1), "within10cm_pct": round(float((d < 0.10).mean()) * 100, 1),
                "over30cm_pct": round(float((d > 0.30).mean()) * 100, 1)}

    def crack_cover(ids):
        n_in = 0
        for c in cracks:
            if c["id"] in ids:
                d = rs.compute_distance(o3d.core.Tensor((np.asarray(c["pts"], float) - o).astype(np.float32))).numpy()
                n_in += float(np.median(d)) < 0.10
        return n_in

    cov = {"all": dist(), "main": dist(main_ids), "cand": dist(cand_ids),
           "main_on_surface": f"{crack_cover(main_ids)}/{len(main_ids)}", "cand_on_surface": f"{crack_cover(cand_ids)}/{len(cand_ids)}"}

    # 성과품이 덮지 않는 곳: 우리 사진 모델(viewer\model.glb) 면 가운데 성과품 표면에서 먼 것만 모양만 남김 (화면에서 흐린 껍데기로)
    fill_faces, fill_ctr = 0, None
    own = work / "결과" / "viewer" / "model.glb"
    if own.exists():
        om = trimesh.load(own, process=False)
        om = trimesh.util.concatenate([g for g in om.geometry.values()]) if isinstance(om, trimesh.Scene) else om
        c = om.triangles_center
        d = rs.compute_distance(o3d.core.Tensor((c - o).astype(np.float32))).numpy()
        far = d > a.fill_gap
        if far.any():
            fm = om.submesh([np.nonzero(far)[0]], append=True)
            col = None
            try:  # 우리 사진 모델은 성긴 SfM 점으로 만든 면에 점 색만 있음 (사진 질감 없음) - 색은 회색 쪽으로 눌러 둠 (성과품과 구별되게)
                c4 = np.asarray(fm.visual.vertex_colors, np.float32)[:, :3]
                lum = c4 @ np.array([0.299, 0.587, 0.114], np.float32)
                col = np.clip(0.35 * c4 + 0.65 * lum[:, None], 0, 255).astype(np.uint8)
            except Exception:  # noqa: BLE001 - 색이 없으면 모양만
                col = None
            fm = trimesh.Trimesh(vertices=fm.vertices, faces=fm.faces, process=False)
            if col is not None and len(col) == len(fm.vertices):
                fm.visual.vertex_colors = np.column_stack([col, np.full(len(col), 255, np.uint8)])
            fm.export(out / ("fill.glb" if a.name == "model" else f"{a.name}_fill.glb"))
            fill_faces, fill_ctr = int(len(fm.faces)), fm.vertices.mean(0)
    if not fill_faces and a.name == "model" and (out / "fill.glb").exists():
        (out / "fill.glb").unlink()

    # 처음 보여 줄 방향 (우리 모델 좌표, 물체 -> 카메라): 다리 축에 거의 수직으로, 성과품이 있는 쪽에서 (껍데기는 뒤로), 눈높이는 가운데보다 조금 아래
    V2 = mesh.vertices[::max(1, len(mesh.vertices) // 200000), :2]
    ax = np.linalg.svd(V2 - V2.mean(0), full_matrices=False)[2][0]
    nrm = np.array([-ax[1], ax[0]])
    P_cr = np.vstack([np.asarray(c["pts"], float) for c in cracks])[:, :2].mean(0)
    side = (mesh.vertices[:, :2].mean(0) - (fill_ctr[:2] if fill_ctr is not None else P_cr)) @ nrm
    if abs(side) < 0.3:  # 한쪽으로 치우치지 않았으면 남쪽에서 (화면 기본 방향과 비슷하게)
        side = -nrm[1]
    nrm = nrm * (1.0 if side >= 0 else -1.0)
    vdir = np.array([*(0.94 * nrm + 0.34 * ax), -0.10])
    vdir /= np.linalg.norm(vdir)
    inf = {"made": time.strftime("%Y-%m-%d %H:%M"), "made_by": "tools/ref3d_from_sm.py", "source": Path(a.sm).name,
           "source_note": a.label or "교수님 제공 iTwin(ContextCapture) 성과품",
           "label": "3D: iTwin 성과품", "model": glb.name,
           "crs": ("임의 지역 좌표 -> 우리 모델 좌표 (모양으로 맞춤)" if a.local_align else "EPSG:5187 -> 우리 모델 좌표") + r" (viewer\cracks.json 과 같음)",
           **how,
           "bbox_model": [lo_m.round(2).tolist(), hi_m.round(2).tolist()], "depth": depth,
           "focus_depth": fdepth, "focus_bbox_model": [flo_m.round(2).tolist(), fhi_m.round(2).tolist()], "focus_nodes": int(n_focus),
           "nodes": len(nodes), "faces": nf,
           "textures": sum(v is not None for v in cache.values()), "tex_max": a.tex_max, "focus_tex_max": ftex,
           "glb_mb": round(glb.stat().st_size / 1e6, 1),
           "fill": bool(fill_faces), "fill_faces": fill_faces, "fill_gap_m": a.fill_gap,
           "fill_note": "성과품이 덮지 않는 곳 - 우리 사진 모델(viewer\\model.glb)에서 성과품 표면보다 fill_gap_m 넘게 먼 면만 (화면에서 흐린 껍데기)",
           "view_dir": vdir.round(4).tolist(), "coverage": cov, "seconds": round(time.time() - t0, 1)}
    (out / ("info.json" if a.name == "model" else f"{a.name}_info.json")).write_text(json.dumps(inf, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(cov, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
