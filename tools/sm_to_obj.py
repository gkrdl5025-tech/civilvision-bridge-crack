r"""
벤틀리 ScalableMesh(.3sm, ContextCapture / iTwin Capture 결과물)를 텍스처 있는 OBJ 로 바꾼다 (2026-11-24, 교수님 모델용).

  python tools\sm_to_obj.py <.3sm> <출력 폴더> [--origin 164300,608050,0] [--max-faces 5000000] [--tex-max 512]
  -> <출력 폴더>\<이름>.obj, <이름>.mtl, <이름>_원점.json, textures\t<번호>.jpg
  확인: python tools\check_obj.py <이름>.obj --src <.3sm> --preview <그림.png>

- 기본 = 원본 해상도: 자식이 없는 노드(잎)를 모두 씀.
  --max-faces N: 가벼운 판 - 면 수가 N 이하가 되는 가장 깊은 단계에서 자름 (그 깊이의 노드 + 더 얕은 잎, 빈 노드면 그 아래로).
  --tex-max P: 텍스처 긴 변을 P 픽셀 이하로 줄여 다시 저장 (JPEG 품질 90). 기본은 다시 압축하지 않고 그대로 꺼냄.
  textures 폴더 이름이 같으므로 판마다 출력 폴더를 따로.
- 좌표: 원래 좌표계(.3sm 의 GCS, 후천교 모델은 Korea 2000 / East Belt = EPSG:5187 정의)에서 --origin 을 뺀 값. x = 동, y = 북, z = 높이 (m, Z 가 위).
  60만 m 대 좌표를 그대로 쓰면 float32 로 읽는 프로그램(Blender 등)에서 6 cm 단위로 뭉개져서. 원점은 <이름>_원점.json 에.
  Blender 로 가져올 때는 Up 축 = Z, Forward 축 = Y (기본값 Y-up 이면 눕혀 보임). CloudCompare·MeshLab 은 그대로.
- 텍스처: 노드의 TexID 번호로 SMTexture 를 찾음 (SMTexture 의 'NodeId' 칸은 사실 텍스처 번호 - 노드 번호와 다름, 11/24 확인).
  TexData = 16바이트 머리(가로·세로·채널·0) + JPEG. TexID 가 -1 인 노드는 회색 재질.
- UV: SMUVs 의 8바이트 실수 (u, v) + 면 꼭짓점마다 UV 번호(1부터) = OBJ 의 'f 점/UV' 와 같은 구조. v 는 그대로 씀 - .3sm 의 v=0 은 그림 아래
  (OBJ 규칙과 같음): 무작위 노드 25개에서 UV 삼각형이 텍스처 내용과 겹치는 정도(IoU) 가운데값이 이 방향 0.95, 뒤집으면 0.33 (11/24).
  만든 OBJ 를 check_obj.py 로 다시 읽어 OBJ 규칙대로 색을 찍은 그림으로도 확인.
- .3sm 은 읽기 전용으로 엶 (원본을 바꾸지 않음). 노드 하나씩 풀어 바로 쓰므로 4 GB 모델도 메모리를 적게 씀.
- 노드마다 '# node <번호>' 주석 (check_obj.py 가 원본과 맞춰 볼 때 씀). 물체(o)는 하나, 재질은 노드(텍스처)마다.
"""
import argparse
import io
import json
import re
import sqlite3
import struct
import sys
import time
import zlib
from collections import defaultdict
from pathlib import Path

import numpy as np


def open_ro(path):
    return sqlite3.connect(f"file:{Path(path).resolve().as_posix()}?mode=ro&immutable=1", uri=True)


def tree(con):
    """뿌리 번호, 자식 목록, 노드별 (깊이, 면 수, 텍스처 번호)."""
    kids, node = defaultdict(list), {}
    for nid, par, res, nfi, tid in con.execute(
            "select NodeId, ParentNodeId, Resolution, NbFaceIndexes, TexID from SMNodeHeader"):
        kids[par].append(nid)
        node[nid] = (res, (nfi or 0) // 3, tid)
    for k in kids.values():
        k.sort()
    return con.execute("select RootNodeId from SMMasterHeader").fetchone()[0], kids, node


def cut(root, kids, node, depth=None):
    """depth 없음: 잎 전부. depth: 그 깊이의 (면 있는) 노드 + 더 얕은 잎 (빈 노드는 그 아래로 내려감)."""
    out, stack = [], [root]
    while stack:
        n = stack.pop()
        ch = kids.get(n, [])
        if not ch or (depth is not None and node[n][0] >= depth and node[n][1] > 0):
            out.append(n)
        else:
            stack.extend(reversed(ch))
    return out


def pick(root, kids, node, max_faces=None):
    """(노드 목록, 자른 깊이 - 잎 전부면 None)."""
    leaves = cut(root, kids, node)
    if max_faces is None or sum(node[n][1] for n in leaves) <= max_faces:
        return leaves, None
    best = (cut(root, kids, node, 0), 0)
    for d in sorted({v[0] for v in node.values()}):
        c = cut(root, kids, node, d)
        if sum(node[n][1] for n in c) > max_faces:
            break
        best = (c, d)
    return best


def save_texture(blob, path, tex_max=None):
    """blob = TexData. 돌려줌 (가로, 세로) 또는 None (JPEG 아님)."""
    if not blob or len(blob) <= 16 or blob[16:18] != b"\xff\xd8":
        return None
    w, h = struct.unpack("<2i", blob[:8])
    if tex_max and max(w, h) > tex_max:
        from PIL import Image
        im = Image.open(io.BytesIO(blob[16:]))
        s = tex_max / max(im.size)
        size = (max(1, round(im.width * s)), max(1, round(im.height * s)))
        im.draft("RGB", size)  # JPEG 를 1/2·1/4·1/8 로 바로 풀기 (빠름)
        im.convert("RGB").resize(size, Image.LANCZOS).save(path, "JPEG", quality=90)
        return size
    path.write_bytes(blob[16:])
    return (w, h)


def convert(src, out_dir, origin=None, max_faces=None, tex_max=None, log=print):
    src, out_dir = Path(src), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tex_dir = out_dir / "textures"
    tex_dir.mkdir(exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9_.-]", "_", src.stem)  # OBJ·MTL 안에 쓰는 이름은 영문만
    name = stem + ("_light" if (max_faces or tex_max) else "")
    con = open_ro(src)
    gcs = con.execute("select GCS from SMMasterHeader").fetchone()[0] or ""
    crs = (re.search(r'PROJCS\["([^"]+)"', gcs) or re.search(r'^[A-Z_]+\["([^"]+)"', gcs))
    crs = crs.group(1) if crs else "(확인 전)"
    root, kids, node = tree(con)
    nodes, depth = pick(root, kids, node, max_faces)
    if origin is None:  # 뿌리 범위 가운데를 100 m 로 반올림, 높이는 0
        e = struct.unpack("<6d", con.execute("select Extent from SMNodeHeader where NodeId=?", (root,)).fetchone()[0])
        origin = [round((e[0] + e[3]) / 2, -2), round((e[1] + e[4]) / 2, -2), 0.0]
    origin = np.asarray(origin, float)
    t0 = time.time()
    nv = nvt = nf = written = 0
    tex_size, mats, skipped, uv_dropped = {}, [], [], 0
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    obj_path = out_dir / f"{name}.obj"
    with open(obj_path, "w", encoding="ascii", newline="\n", buffering=1 << 24) as fh:
        fh.write(f"# {src.name.encode('ascii', 'replace').decode()} (Bentley ScalableMesh .3sm) -> OBJ by tools/sm_to_obj.py, "
                 f"{time.strftime('%Y-%m-%d %H:%M')}\n")
        fh.write(f"# units m; x = Easting, y = Northing, z = height (Z up); original = these + origin "
                 f"({origin[0]:.3f}, {origin[1]:.3f}, {origin[2]:.3f})\n")
        fh.write(f"# source CRS: {crs.encode('ascii', 'replace').decode()}; details in the json next to this file\n")
        fh.write(f"mtllib {name}.mtl\no {name}\n")
        for k, nid in enumerate(nodes):
            r = con.execute("select PointData, IndexData from SMPoint where NodeId=?", (nid,)).fetchone()
            if not r or not r[0] or not r[1]:
                continue
            P = np.frombuffer(zlib.decompress(r[0]), "<f8").reshape(-1, 3) - origin
            F = np.frombuffer(zlib.decompress(r[1]), "<i4").reshape(-1, 3).astype(np.int64)
            if not len(P) or not len(F):
                continue
            if F.min() < 1 or F.max() > len(P):
                skipped.append([nid, "면 번호가 점 수를 넘음"])
                log(f"  노드 {nid} 건너뜀: 면 번호가 점 수를 넘음")
                continue
            u = con.execute("select UVData, UVIndexData from SMUVs where NodeId=?", (nid,)).fetchone()
            UV = FT = None
            if u and u[0] and u[1]:
                UV = np.frombuffer(zlib.decompress(u[0]), "<f8").reshape(-1, 2)
                FT = np.frombuffer(zlib.decompress(u[1]), "<i4").reshape(-1, 3).astype(np.int64)
                if len(FT) != len(F) or FT.min() < 1 or FT.max() > len(UV):
                    UV = FT = None  # 면과 맞지 않는 UV 는 버리고 면만
                    uv_dropped += 1
            tid = node[nid][2]
            mat = "untextured"
            if UV is not None and tid is not None and tid >= 0:
                if tid not in tex_size:
                    t = con.execute("select TexData from SMTexture where NodeId=?", (tid,)).fetchone()  # 'NodeId' 칸 = 텍스처 번호
                    tex_size[tid] = save_texture(t[0] if t else None, tex_dir / f"t{tid}.jpg", tex_max)
                if tex_size[tid]:
                    mat = f"m{tid}"
            fh.write(f"# node {nid}\nusemtl {mat}\n")
            fh.write(("v %.4f %.4f %.4f\n" * len(P)) % tuple(P.ravel()))
            lo, hi = np.minimum(lo, P.min(0)), np.maximum(hi, P.max(0))
            if UV is not None:
                fh.write(("vt %.6f %.6f\n" * len(UV)) % tuple(UV.ravel()))
                a = np.empty((len(F), 6), np.int64)
                a[:, 0::2] = F + nv
                a[:, 1::2] = FT + nvt
                fh.write(("f %d/%d %d/%d %d/%d\n" * len(F)) % tuple(a.ravel()))
                nvt += len(UV)
            else:
                fh.write(("f %d %d %d\n" * len(F)) % tuple((F + nv).ravel()))
            nv += len(P)
            nf += len(F)
            written += 1
            if mat not in mats:
                mats.append(mat)
            if (k + 1) % 1000 == 0:
                log(f"  {src.name}: 노드 {k + 1}/{len(nodes)}, 면 {nf:,}, {time.time() - t0:.0f}초")
    with open(out_dir / f"{name}.mtl", "w", encoding="ascii", newline="\n") as fm:
        for m in mats:
            fm.write(f"newmtl {m}\nKa 1 1 1\nKs 0 0 0\nd 1\nillum 1\n")
            fm.write("Kd 0.7 0.7 0.7\n\n" if m == "untextured" else f"Kd 1 1 1\nmap_Kd textures/t{m[1:]}.jpg\n\n")
    sizes = [s for s in tex_size.values() if s]
    info = {"source": src.name, "obj": obj_path.name, "made": time.strftime("%Y-%m-%d %H:%M"),
            "level": ("원본 해상도 (잎 노드 전부)" if depth is None else f"가벼운 판: 깊이 {depth} 에서 자름 (면 {max_faces:,} 개 이하)")
            + ("" if not tex_max else f", 텍스처 긴 변 {tex_max} 픽셀 이하로 줄임"),
            "origin_xyz": origin.tolist(), "source_crs": crs,
            "axes": "x = 동(Easting), y = 북(Northing), z = 높이 - 단위 m, Z 가 위 (Blender 가져오기: Up 축 = Z, Forward 축 = Y)",
            "how_to_get_original": "원래 좌표 = OBJ 좌표 + origin_xyz",
            "nodes_selected": len(nodes), "nodes_written": written, "vertices": nv, "uv": nvt, "faces": nf,
            "textures": len(sizes), "texture_megapixels": round(sum(w * h for w, h in sizes) / 1e6, 1),
            "texture_bytes": sum(p.stat().st_size for p in tex_dir.glob("t*.jpg")),
            "uv_dropped_nodes": uv_dropped, "skipped_nodes": skipped,
            "bbox_local": [lo.round(3).tolist(), hi.round(3).tolist()],
            "bbox_original": [(lo + origin).round(3).tolist(), (hi + origin).round(3).tolist()],
            "obj_bytes": obj_path.stat().st_size, "seconds": round(time.time() - t0, 1),
            "made_by": "tools/sm_to_obj.py"}
    (out_dir / f"{name}_원점.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    con.close()
    return info


def main():
    ap = argparse.ArgumentParser(description=".3sm (벤틀리 ScalableMesh) -> 텍스처 있는 OBJ")
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--origin", default=None, help="뺄 원점 'x,y,z' (기본: 모델 가운데를 100 m 로 반올림, 높이 0)")
    ap.add_argument("--max-faces", type=int, default=None, help="가벼운 판: 면 수 상한")
    ap.add_argument("--tex-max", type=int, default=None, help="가벼운 판: 텍스처 긴 변 상한 (픽셀)")
    a = ap.parse_args()
    origin = [float(v) for v in a.origin.split(",")] if a.origin else None
    info = convert(a.src, a.out, origin, a.max_faces, a.tex_max)
    print(json.dumps({k: v for k, v in info.items() if k not in ("axes", "how_to_get_original")}, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
