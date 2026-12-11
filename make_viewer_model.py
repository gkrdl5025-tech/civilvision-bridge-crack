"""ODM 텍스처 메쉬에서 균열이 있는 구조물 주변만 잘라 뷰어용 GLB 로 저장."""
import argparse
import io
import json
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("odm_project")
    ap.add_argument("cracks_3d_json")
    ap.add_argument("out_glb")
    ap.add_argument("--margin", type=float, default=4.0, help="균열 범위 바깥으로 남길 여유(m)")
    ap.add_argument("--tex-max", type=int, default=2048, help="텍스처 최대 크기(px)")
    args = ap.parse_args()

    cracks = json.load(open(args.cracks_3d_json, encoding="utf-8"))["cracks"]
    pts = np.vstack([np.array(c["pts"]) for c in cracks])
    lo = np.percentile(pts, 1, 0) - args.margin
    hi = np.percentile(pts, 99, 0) + args.margin

    obj = Path(args.odm_project) / "odm_texturing" / "odm_textured_model_geo.obj"
    scene = trimesh.load(obj, process=False)
    meshes = scene.geometry.values() if isinstance(scene, trimesh.Scene) else [scene]
    out = trimesh.Scene()
    for i, m in enumerate(meshes):
        c = m.triangles_center
        keep = np.all((c >= lo) & (c <= hi), axis=1)
        if not keep.any():
            continue
        sub = m.submesh([np.nonzero(keep)[0]], append=True)
        mat = getattr(sub.visual, "material", None)
        img = getattr(mat, "image", None) or getattr(mat, "baseColorTexture", None)
        if img is not None:
            img = img.convert("RGB")
            img.thumbnail((args.tex_max, args.tex_max))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=85)  # PNG -> JPEG 로 용량 축소
            sub.visual.material = trimesh.visual.material.PBRMaterial(
                baseColorTexture=Image.open(io.BytesIO(buf.getvalue())), metallicFactor=0.0, roughnessFactor=1.0,
                doubleSided=True)
        out.add_geometry(sub, geom_name=f"part{i}")
    out.export(args.out_glb)
    n = sum(len(g.faces) for g in out.geometry.values())
    print(f"범위 {lo.round(1)} ~ {hi.round(1)}, 삼각형 {n:,}개, {Path(args.out_glb).stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
