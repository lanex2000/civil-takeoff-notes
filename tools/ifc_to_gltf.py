# -*- coding: utf-8 -*-
"""ifc_to_gltf.py — IFC4 → glTF2.0 二进制(.glb) + Wavefront OBJ/MTL

做什么: 用 ifcopenshell.geom 迭代器取带世界坐标的三角面, 按材质(C30/砌块/Glass70)分组,
       每件构件出一个 glTF mesh + node, 另写一份 OBJ/MTL
入口: python tools/ifc_to_gltf.py --ifc <in.ifc> --out-dir <dir> --stem <名>
判据: GLB meshes 数 == IFC 里出几何的构件数 | 三角面数入账 | 单文件 <=60MB | 写完自校验回读
变更: 2026-12-08 建立(大人令: 四栋 IFC 转可读格式); 手写 GLB 容器, 不引第三方库
踩过: 本机无 trimesh/pygltflib, 也不许装; 法线按三角面逐面算, 顶点非索引(面数大但稳)
"""
import argparse
import json
import os
import struct
import sys

import numpy as np
import ifcopenshell
import ifcopenshell.geom

GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

# 材质名 -> (显示名, baseColorFactor RGBA)
MAT_TABLE = {
    "C30": ("C30混凝土", (0.48, 0.52, 0.56, 1.0)),
    "砌块": ("砌块", (0.86, 0.82, 0.72, 1.0)),
    "Glass70": ("Glass70钢化玻璃", (0.30, 0.72, 0.90, 0.30)),
}


def material_key(ifc_mat_name, ifc_class):
    """IFC 材质名归一到大人口径的三类; 缺材质按构件类型兜底"""
    nm = (ifc_mat_name or "")
    if "玻璃" in nm or "Glass" in nm or "glass" in nm:
        return "Glass70"
    if "砌块" in nm or "砌体" in nm or "Masonry" in nm:
        return "砌块"
    if nm:
        return "C30"
    if ifc_class in ("IfcWall",):
        return "砌块"
    return "C30"


def element_material(f, prod):
    for rel in getattr(prod, "HasAssociations", []) or []:
        if rel.is_a("IfcRelAssociatesMaterial"):
            m = rel.RelatingMaterial
            return getattr(m, "Name", None)
    return None


def element_style_name(prod):
    """取构件几何上的表现样式名: 老交付件没写材质, 幕墙玻璃只能从 WindowGlass 样式认"""
    rep = getattr(prod, "Representation", None)
    if not rep:
        return None
    for r in rep.Representations or []:
        for item in r.Items or []:
            for si in getattr(item, "StyledByItem", []) or []:
                for s in getattr(si, "Styles", []) or []:
                    nm = getattr(s, "Name", None)
                    if nm:
                        return nm
    return None


def collect(ifc_path):
    f = ifcopenshell.open(ifc_path)
    st = ifcopenshell.geom.settings()
    st.set("use-world-coords", True)
    it = ifcopenshell.geom.iterator(st, f, 1)
    meshes = []
    mats_seen = {}
    real_mat = 0
    styled = 0
    if not it.initialize():
        return meshes, mats_seen, real_mat, styled
    while True:
        shape = it.get()
        verts = np.array(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)
        faces = np.array(shape.geometry.faces, dtype=np.int64).reshape(-1, 3)
        prod = f.by_id(shape.id)
        if verts.size and faces.size:
            tri = verts[faces]                      # (n,3,3)
            nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            ln = np.linalg.norm(nrm, axis=1, keepdims=True)
            ln[ln == 0.0] = 1.0
            nrm = nrm / ln
            pos = tri.reshape(-1, 3).astype(np.float32)
            nor = np.repeat(nrm, 3, axis=0).astype(np.float32)
            _mat_name = element_material(f, prod)
            key = material_key(_mat_name, prod.is_a())
            if _mat_name:
                real_mat += 1
            elif key == "砌块" and (element_style_name(prod) or "").find("Glass") >= 0:
                # 仅老交付件(无 IfcMaterial)才走表现样式兜底; 有真材质时一律以 IfcMaterial 为准
                key = "Glass70"
                styled += 1
            mats_seen[key] = mats_seen.get(key, 0) + 1
            meshes.append({
                "name": getattr(prod, "Name", None) or prod.is_a(),
                "cls": prod.is_a(),
                "mat": key,
                "pos": pos,
                "nor": nor,
                "tris": int(faces.shape[0]),
            })
        if not it.next():
            break
    return meshes, mats_seen, real_mat, styled


def _pad4(b, filler=b"\x00"):
    return b + filler * ((4 - len(b) % 4) % 4)


def write_glb(path, meshes):
    keys = [k for k in ("C30", "砌块", "Glass70") if any(m["mat"] == k for m in meshes)]
    mat_index = {k: i for i, k in enumerate(keys)}
    blob = bytearray()
    views = []
    accessors = []
    gl_meshes = []
    nodes = []

    def add_view(arr):
        nonlocal blob
        raw = arr.tobytes()
        while len(blob) % 4:
            blob += b"\x00"
        off = len(blob)
        blob += raw
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw), "target": 34962})
        return len(views) - 1

    for m in meshes:
        pos = m["pos"]
        nverts = pos.shape[0]
        vi = add_view(pos)
        ni = add_view(m["nor"])
        accessors.append({"bufferView": vi, "componentType": 5126, "count": nverts, "type": "VEC3",
                          "min": [float(x) for x in pos.min(axis=0)], "max": [float(x) for x in pos.max(axis=0)]})
        pa = len(accessors) - 1
        accessors.append({"bufferView": ni, "componentType": 5126, "count": nverts, "type": "VEC3"})
        na = len(accessors) - 1
        gl_meshes.append({"name": m["name"], "primitives": [
            {"attributes": {"POSITION": pa, "NORMAL": na}, "material": mat_index[m["mat"]], "mode": 4}]})
        nodes.append({"mesh": len(gl_meshes) - 1, "name": m["name"]})

    materials = []
    for k in keys:
        disp, rgba = MAT_TABLE[k]
        mat = {"name": disp, "pbrMetallicRoughness": {"baseColorFactor": list(rgba),
                                                      "metallicFactor": 0.0, "roughnessFactor": 0.75}}
        if rgba[3] < 1.0:
            mat["alphaMode"] = "BLEND"
        materials.append(mat)

    while len(blob) % 4:
        blob += b"\x00"
    gltf = {
        "asset": {"version": "2.0", "generator": "ifc_to_gltf.py (IFC4 -> glTF2.0)"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": gl_meshes,
        "materials": materials,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    jb = _pad4(json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), b" ")
    total = 12 + 8 + len(jb) + 8 + len(blob)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", GLB_MAGIC, 2, total))
        fh.write(struct.pack("<II", len(jb), CHUNK_JSON))
        fh.write(jb)
        fh.write(struct.pack("<II", len(blob), CHUNK_BIN))
        fh.write(bytes(blob))
    return {"meshes": len(gl_meshes), "materials": keys, "bytes": total}


def verify_glb(path):
    """回读自校验: 魔数/版本/块长/JSON 可解析/accessor 不越界"""
    with open(path, "rb") as fh:
        data = fh.read()
    magic, ver, total = struct.unpack("<III", data[:12])
    errs = []
    if magic != GLB_MAGIC:
        errs.append("magic 不是 glTF")
    if ver != 2:
        errs.append("版本不是 2")
    if total != len(data):
        errs.append(f"header 声明 {total} 字节, 实读 {len(data)}")
    jlen, jtype = struct.unpack("<II", data[12:20])
    if jtype != CHUNK_JSON:
        errs.append("首块不是 JSON")
    gltf = json.loads(data[20:20 + jlen].decode("utf-8"))
    off = 20 + jlen
    blen, btype = struct.unpack("<II", data[off:off + 8])
    if btype != CHUNK_BIN:
        errs.append("次块不是 BIN")
    binlen = len(data) - off - 8
    if blen != binlen:
        errs.append(f"BIN 块声明 {blen}, 实读 {binlen}")
    for i, bv in enumerate(gltf.get("bufferViews", [])):
        if bv["byteOffset"] + bv["byteLength"] > blen:
            errs.append(f"bufferView#{i} 越界")
    for i, ac in enumerate(gltf.get("accessors", [])):
        bv = gltf["bufferViews"][ac["bufferView"]]
        if ac["count"] * 12 > bv["byteLength"]:
            errs.append(f"accessor#{i} 元素数超出视图")
    return {"ok": not errs, "errs": errs, "meshes": len(gltf.get("meshes", [])),
            "materials": [m["name"] for m in gltf.get("materials", [])], "json_bytes": jlen, "bin_bytes": blen}


def write_obj(path, meshes):
    mtl_path = os.path.splitext(path)[0] + ".mtl"
    keys = [k for k in ("C30", "砌块", "Glass70") if any(m["mat"] == k for m in meshes)]
    with open(mtl_path, "w", encoding="utf-8") as mf:
        for k in keys:
            disp, rgba = MAT_TABLE[k]
            mf.write(f"newmtl {disp}\nKd {rgba[0]:.3f} {rgba[1]:.3f} {rgba[2]:.3f}\n")
            mf.write(f"d {rgba[3]:.3f}\nillum 2\n\n")
    vbase = 0
    tris = 0
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"# ifc_to_gltf.py 导出于 IFC4\nmtllib {os.path.basename(mtl_path)}\n")
        for m in meshes:
            fh.write(f"o {m['name']}\nusemtl {MAT_TABLE[m['mat']][0]}\n")
            for p, n in zip(m["pos"], m["nor"]):
                fh.write(f"v {p[0]:.3f} {p[1]:.3f} {p[2]:.3f}\n")
            for n in m["nor"]:
                fh.write(f"vn {n[0]:.4f} {n[1]:.4f} {n[2]:.4f}\n")
            nv = m["pos"].shape[0]
            for i in range(nv // 3):
                a, b, c = vbase + i * 3 + 1, vbase + i * 3 + 2, vbase + i * 3 + 3
                fh.write(f"f {a}//{a} {b}//{b} {c}//{c}\n")
            vbase += nv
            tris += m["tris"]
    return {"tris": tris, "obj_bytes": os.path.getsize(path), "mtl_bytes": os.path.getsize(mtl_path)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ifc", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--stem", default=None)
    ap.add_argument("--skip-obj", action="store_true")
    args = ap.parse_args()

    stem = args.stem or os.path.splitext(os.path.basename(args.ifc))[0]
    os.makedirs(args.out_dir, exist_ok=True)
    meshes, mats_seen, real_mat, styled = collect(args.ifc)
    glb = os.path.join(args.out_dir, stem + ".glb")
    info = write_glb(glb, meshes)
    chk = verify_glb(glb)
    tris = sum(m["tris"] for m in meshes)
    obj_info = {} if args.skip_obj else write_obj(os.path.join(args.out_dir, stem + ".obj"), meshes)
    lines = [
        f"IFC 源: {args.ifc}",
        f"出几何构件数: {len(meshes)} | 三角面数: {tris}",
        f"材质分组件数: " + ", ".join(f"{k}={v}" for k, v in sorted(mats_seen.items())),
        (f"材质来源: IfcMaterial 命中 {real_mat} 件" + (f", 表现样式兜底 {styled} 件" if styled else ""))
        if real_mat else "源 IFC 无 IfcMaterial, 材质按表现样式归组",
        f"GLB: {glb} | meshes={info['meshes']} | materials={info['materials']} | {info['bytes']} B",
        f"GLB 自校验: {'PASS' if chk['ok'] else 'FAIL ' + ';'.join(chk['errs'])}"
        f" (json={chk['json_bytes']}B, bin={chk['bin_bytes']}B)",
        f"GLB 体积判据(<=60MB): {'PASS' if info['bytes'] <= 60 * 1024 * 1024 else 'FAIL'}",
    ]
    if obj_info:
        lines.append(f"OBJ: {stem}.obj | tris={obj_info['tris']} | {obj_info['obj_bytes']} B | "
                     f"MTL {obj_info['mtl_bytes']} B")
    txt = "\n".join(lines) + "\n"
    with open(os.path.join(args.out_dir, stem + "-转换自核.txt"), "w", encoding="utf-8") as fh:
        fh.write(txt)
    print(txt)
    return 0 if (chk["ok"] and len(meshes) > 0) else 2


if __name__ == "__main__":
    sys.exit(main())
