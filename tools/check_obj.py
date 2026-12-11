r"""
tools\sm_to_obj.py 로 만든 OBJ 를 다시 읽어 확인한다 (2026-11-24).

  python tools\check_obj.py <obj> [--src <.3sm>] [--sample 30] [--preview <그림.png>] [--flip-preview <그림.png>]
  -> 결과 줄 (json), <이름>_확인.json (OBJ 옆)

- 줄 수 (v / vt / f), 면 번호가 그 노드의 점·UV 범위 안인지, usemtl 이 .mtl 에 있는지, 텍스처 파일이 있는지, UV 가 0~1 안인지.
- --src: 무작위 노드 --sample 개를 원본 .3sm 과 맞춰 봄 (점 좌표 차, 면·UV 번호가 같은지).
- --preview: 면 가운데의 텍스처 색을 OBJ 규칙(v=0 이 그림 아래 - trimesh·Blender 와 같음)으로 찍은 정사영 그림 6장 (위·아래·동서남북).
  --flip-preview: 같은 그림을 v 를 뒤집어 찍은 것 (텍스처 방향 확인용). 검은 빈 곳에 떨어진 면 비율도 둘 다 셈.
  그림은 보통 3D 프로그램처럼 보는 쪽을 등진 면(뒷면)을 뺌 (--no-cull 이면 뒷면도 - 속이 빈 껍데기라 구멍 너머 안쪽 면이 거울상으로 보임).
- 노드 경계는 sm_to_obj.py 가 쓴 '# node <번호>' 주석으로 나눔 (다른 프로그램이 만든 OBJ 에는 맞지 않음).
"""
import argparse
import json
import random
import sqlite3
import sys
import time
import zlib
from pathlib import Path

import numpy as np

# 이름, (가로 축, 부호), (세로 축, 부호: -1 이면 큰 값이 위), (깊이 축, 부호: 작을수록 가까움)
VIEWS = [("위에서", (0, 1), (1, -1), (2, -1)), ("남쪽에서", (0, 1), (2, -1), (1, 1)), ("동쪽에서", (1, 1), (2, -1), (0, -1)),
         ("아래에서", (0, -1), (1, -1), (2, 1)), ("북쪽에서", (0, -1), (2, -1), (1, -1)), ("서쪽에서", (1, -1), (2, -1), (0, 1))]
PANEL = 900


def blocks(path, chunk=1 << 26):
    """'\n# node ' 로 나눈 조각 (첫 조각은 머리)."""
    with open(path, "rb") as fh:
        buf = b""
        while True:
            data = fh.read(chunk)
            if not data:
                break
            buf += data
            parts = buf.split(b"\n# node ")
            buf = parts.pop()
            yield from parts
        yield buf


def table(sec, head, ncol):
    """'v x y z' 같은 줄 묶음 -> 숫자 표 (머리 글자·칸 수가 다르면 오류)."""
    if not sec:
        return np.empty((0, ncol))
    a = np.array(sec.replace(b"/", b" ").split()).reshape(-1, ncol + 1)
    if not (a[:, 0] == head).all():
        raise ValueError(f"'{head.decode()}' 줄 모양이 다름")
    return a[:, 1:]


def read_mtl(path):
    mats, cur = {}, None
    for line in path.read_text(encoding="ascii").splitlines():
        p = line.split()
        if p and p[0] == "newmtl":
            cur = p[1]
            mats[cur] = None
        elif p and p[0] == "map_Kd" and cur:
            mats[cur] = path.parent / p[1]
    return mats


class Views:
    def __init__(self, lo, hi):
        self.lo, self.hi, self.v = np.asarray(lo, float), np.asarray(hi, float), []
        self.res = None
        for name, (h, sh), (vv, sv), (d, sd) in VIEWS:
            a = sorted([sh * self.lo[h], sh * self.hi[h]])
            b = sorted([sv * self.lo[vv], sv * self.hi[vv]])
            res = max(a[1] - a[0], b[1] - b[0]) / PANEL
            W, H = int((a[1] - a[0]) / res) + 1, int((b[1] - b[0]) / res) + 1
            self.v.append(dict(name=name, h=h, sh=sh, h0=a[0], vv=vv, sv=sv, v0=b[0], d=d, sd=sd, res=res, W=W, H=H,
                               z=np.full(W * H, np.inf, np.float32), img=np.full((W * H, 3), 235, np.uint8),
                               flip=np.full((W * H, 3), 235, np.uint8)))
            self.res = res if self.res is None else min(self.res, res)

    def add(self, C, col, col_flip, N=None):
        """N(면 법선)를 주면 보는 쪽을 등진 면은 뺌 (보통 3D 프로그램의 뒷면 숨기기와 같음)."""
        for v in self.v:
            c = ((v["sh"] * C[:, v["h"]] - v["h0"]) / v["res"]).astype(np.int64)
            r = ((v["sv"] * C[:, v["vv"]] - v["v0"]) / v["res"]).astype(np.int64)
            ok = (c >= 0) & (c < v["W"]) & (r >= 0) & (r < v["H"])
            if N is not None:
                ok &= v["sd"] * N[:, v["d"]] < 0
            idx, dep = (r * v["W"] + c)[ok], (v["sd"] * C[:, v["d"]])[ok].astype(np.float32)
            if not len(idx):
                continue
            o = np.lexsort((dep, idx))
            first = np.ones(len(o), bool)
            first[1:] = idx[o][1:] != idx[o][:-1]
            s = o[first]
            i = idx[s]
            better = dep[s] < v["z"][i]
            v["z"][i[better]] = dep[s][better]
            v["img"][i[better]] = col[ok][s][better]
            v["flip"][i[better]] = col_flip[ok][s][better]

    def save(self, path, key, title):
        from PIL import Image, ImageDraw, ImageFont
        cell = 620
        try:
            font = ImageFont.truetype("malgun.ttf", 22)
        except OSError:
            font = ImageFont.load_default()
        canvas = Image.new("RGB", (cell * 3, (cell + 34) * 2 + 40), (255, 255, 255))
        dr = ImageDraw.Draw(canvas)
        dr.text((10, 8), title, fill=(20, 20, 20), font=font)
        for k, v in enumerate(self.v):
            im = Image.fromarray(v[key].reshape(v["H"], v["W"], 3))
            im.thumbnail((cell - 20, cell - 20), Image.LANCZOS)
            x0, y0 = (k % 3) * cell, 40 + (k // 3) * (cell + 34)
            dr.text((x0 + 10, y0 + 4), v["name"], fill=(20, 20, 20), font=font)
            canvas.paste(im, (x0 + (cell - im.width) // 2, y0 + 34 + (cell - 20 - im.height) // 2))
        canvas.save(path)


def bary(k):
    """삼각형을 k×k 로 나눈 작은 삼각형들의 가운데 (무게중심 좌표, k² 개) - 큰 면도 그림에 빈틈 없이 찍으려고."""
    pts = []
    for i in range(k):
        for j in range(k - i):
            l = k - 1 - i - j
            pts.append((i + 1 / 3, j + 1 / 3, l + 1 / 3))
            if l > 0:  # 뒤집힌 작은 삼각형
                pts.append((i + 2 / 3, j + 2 / 3, l - 1 / 3))
    return np.array(pts) / k


MAXK = 32
BARY = {k: bary(k) for k in range(1, MAXK + 1)}


def sample(tex, uv, flip=False):
    """OBJ 규칙: v=0 이 그림 아래 (행 = (1-v)(H-1)). flip 이면 반대."""
    H, W = tex.shape[:2]
    c = np.clip(np.rint(uv[:, 0] * (W - 1)), 0, W - 1).astype(np.int64)
    rv = uv[:, 1] if flip else 1 - uv[:, 1]
    r = np.clip(np.rint(rv * (H - 1)), 0, H - 1).astype(np.int64)
    return tex[r, c]


def check(obj, src=None, n_sample=30, preview=None, flip_preview=None, cull=True, seed=0, log=print):
    from PIL import Image
    obj = Path(obj)
    t0 = time.time()
    side = obj.with_name(obj.stem + "_원점.json")
    info = json.loads(side.read_text(encoding="utf-8")) if side.exists() else {}
    origin = np.asarray(info.get("origin_xyz", [0, 0, 0]), float)
    out = {"obj": obj.name, "checked": time.strftime("%Y-%m-%d %H:%M"), "errors": []}
    err = out["errors"]
    mats, used, mtl = {}, set(), None
    con = sqlite3.connect(f"file:{Path(src).resolve().as_posix()}?mode=ro&immutable=1", uri=True) if src else None
    views = Views(*info["bbox_local"]) if (preview or flip_preview) and info.get("bbox_local") else None
    nv = nvt = nf = nodes = uv_out = black = black_flip = sampled_faces = 0
    compared, rng = [], random.Random(seed)
    for k, b in enumerate(blocks(obj)):
        if k == 0:  # 머리
            for line in b.decode("ascii").splitlines():
                if line.startswith("mtllib "):
                    mtl = obj.parent / line.split(None, 1)[1].strip()
                    mats = read_mtl(mtl) if mtl.exists() else {}
                    if not mtl.exists():
                        err.append(f"mtl 없음: {mtl.name}")
            continue
        head, _, rest = b.partition(b"\n")
        nid = int(head)
        mline, _, body = rest.partition(b"\n")
        if not mline.startswith(b"usemtl "):
            err.append(f"노드 {nid}: usemtl 줄 없음")
            continue
        mat = mline[7:].strip().decode()
        used.add(mat)
        if not body.endswith(b"\n"):
            body += b"\n"
        i_vt, i_f = body.find(b"\nvt "), body.find(b"\nf ")
        if body.startswith(b"f ") or i_f < 0:
            err.append(f"노드 {nid}: 면 없음")
            continue
        v_sec = body[:(i_vt if i_vt >= 0 else i_f) + 1]
        vt_sec = body[i_vt + 1:i_f + 1] if i_vt >= 0 else b""
        f_sec = body[i_f + 1:]
        V = table(v_sec, b"v", 3).astype(np.float64)
        T = table(vt_sec, b"vt", 2).astype(np.float64)
        Fa = table(f_sec, b"f", 6 if len(T) else 3).astype(np.int64)
        Fv, Ft = (Fa[:, 0::2], Fa[:, 1::2]) if len(T) else (Fa, None)
        if Fv.min() < nv + 1 or Fv.max() > nv + len(V):
            err.append(f"노드 {nid}: 면의 점 번호가 이 노드 범위 밖")
        if Ft is not None and (Ft.min() < nvt + 1 or Ft.max() > nvt + len(T)):
            err.append(f"노드 {nid}: 면의 UV 번호가 이 노드 범위 밖")
        if len(T):
            uv_out += int(((T < -1e-6) | (T > 1 + 1e-6)).any(1).sum())
        if con is not None:  # 원본과 맞춰 볼 노드를 무작위로 (저수지 표본 - 앞쪽만 고르지 않게)
            item = (nid, nv, nvt, V, T, Fv, Ft)
            if len(compared) < n_sample:
                compared.append(item)
            else:
                j = rng.randrange(nodes + 1)
                if j < n_sample:
                    compared[j] = item
        if views is not None and len(T) and mats.get(mat):
            tex = Image.open(mats[mat])
            tex.draft("RGB", (max(1, tex.width // 2), max(1, tex.height // 2)))
            tex = np.asarray(tex.convert("RGB"))
            P3, U3 = V[Fv - nv - 1], T[Ft - nvt - 1]
            Nf = np.cross(P3[:, 1] - P3[:, 0], P3[:, 2] - P3[:, 0])
            edge = np.max([np.linalg.norm(P3[:, i] - P3[:, i - 1], axis=1) for i in range(3)], axis=0)
            kf = np.clip(np.ceil(edge / (0.7 * views.res)), 1, MAXK).astype(np.int64)  # 면이 그림 칸보다 크면 한 면에 여러 점
            C, uv, N = [], [], []
            for kk in np.unique(kf):
                s, B = kf == kk, BARY[int(kk)]
                C.append(np.einsum("sk,fkd->fsd", B, P3[s]).reshape(-1, 3))
                uv.append(np.einsum("sk,fkd->fsd", B, U3[s]).reshape(-1, 2))
                N.append(np.repeat(Nf[s], len(B), axis=0))
            C, uv, N = np.concatenate(C), np.concatenate(uv), np.concatenate(N)
            col, colf = sample(tex, uv), sample(tex, uv, flip=True)
            black += int((col.max(1) <= 10).sum())
            black_flip += int((colf.max(1) <= 10).sum())
            sampled_faces += len(uv)
            views.add(C, col, colf, N if cull else None)
        nv += len(V)
        nvt += len(T)
        nf += len(Fv)
        nodes += 1
        if nodes % 2000 == 0:
            log(f"  {obj.name}: 노드 {nodes}, 면 {nf:,}, {time.time() - t0:.0f}초")
    # 재질·텍스처 파일
    missing_mat = sorted(used - set(mats))
    if missing_mat:
        err.append(f".mtl 에 없는 재질 {len(missing_mat)}개 (예: {missing_mat[:3]})")
    missing_tex = [m for m, p in mats.items() if p is not None and not p.exists()]
    if missing_tex:
        err.append(f"텍스처 파일 없음 {len(missing_tex)}개 (예: {missing_tex[:3]})")
    out.update(nodes=nodes, vertices=nv, uv=nvt, faces=nf, materials=len(mats), textures_listed=sum(p is not None for p in mats.values()),
               uv_outside_0_1=uv_out)
    for k in ("vertices", "uv", "faces", "nodes_written"):
        kk = "nodes" if k == "nodes_written" else k
        if k in info and info[k] != out[kk]:
            err.append(f"{k}: json {info[k]} != 다시 센 값 {out[kk]}")
    if con is not None:
        dmax, dmax_uv, same = 0.0, 0.0, 0
        for nid, vb, tb, V, T, Fv, Ft in compared:
            r = con.execute("select PointData, IndexData from SMPoint where NodeId=?", (nid,)).fetchone()
            P = np.frombuffer(zlib.decompress(r[0]), "<f8").reshape(-1, 3)
            F = np.frombuffer(zlib.decompress(r[1]), "<i4").reshape(-1, 3)
            ok = P.shape == V.shape and np.array_equal(Fv - vb, F)
            if P.shape == V.shape:
                dmax = max(dmax, float(np.abs(V + origin - P).max()))
            if Ft is not None:
                u = con.execute("select UVData, UVIndexData from SMUVs where NodeId=?", (nid,)).fetchone()
                UV = np.frombuffer(zlib.decompress(u[0]), "<f8").reshape(-1, 2)
                FT = np.frombuffer(zlib.decompress(u[1]), "<i4").reshape(-1, 3)
                ok = ok and UV.shape == T.shape and np.array_equal(Ft - tb, FT)
                if UV.shape == T.shape:
                    dmax_uv = max(dmax_uv, float(np.abs(T - UV).max()))
            same += ok
        out["source_compare"] = {"nodes": len(compared), "same_faces_and_uv_index": same,
                                 "max_xyz_diff_m": round(dmax, 6), "max_uv_diff": round(dmax_uv, 7)}
        if same != len(compared) or dmax > 1e-4 or dmax_uv > 1e-6:
            err.append("원본과 다른 노드 있음")
        con.close()
    if views is not None:
        out["preview_samples"] = sampled_faces
        out["black_hit_obj_rule"] = round(black / max(sampled_faces, 1), 4)
        out["black_hit_v_flipped"] = round(black_flip / max(sampled_faces, 1), 4)
        if preview:
            views.save(preview, "img", f"{obj.name} - 면 가운데 텍스처 색 (OBJ 규칙, 정사영)")
        if flip_preview:
            views.save(flip_preview, "flip", f"{obj.name} - v 를 뒤집어 찍은 것 (확인용, 틀린 방향이면 이쪽이 맞아 보임)")
    out["seconds"] = round(time.time() - t0, 1)
    out["ok"] = not err
    obj.with_name(obj.stem + "_확인.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def main():
    ap = argparse.ArgumentParser(description="sm_to_obj.py 로 만든 OBJ 다시 읽어 확인")
    ap.add_argument("obj")
    ap.add_argument("--src", default=None)
    ap.add_argument("--sample", type=int, default=30)
    ap.add_argument("--preview", default=None)
    ap.add_argument("--flip-preview", default=None)
    ap.add_argument("--no-cull", action="store_true", help="뒷면도 그림 (기본은 보는 쪽을 등진 면을 뺌)")
    a = ap.parse_args()
    print(json.dumps(check(a.obj, a.src, a.sample, a.preview, a.flip_preview, not a.no_cull), ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
