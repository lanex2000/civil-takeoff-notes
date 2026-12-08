# -*- coding: utf-8 -*-
"""export_glb.py — IFC4 → .glb 轻量看图件（0.2 秒肉眼验收第一入口）
用法: python export_glb.py --ifc <in.ifc> --out <out.glb>
判据: 出的 .glb 能被任意 glTF 查看器直接打开, 构件按专业分色, 玻璃半透明
变更: 2026-12-08 新建(054 M1 缺件), 颜色按构件类型固定表, 不做材质继承
踩过: ifcopenshell.geom 返回的 faces 是扁平索引, trimesh 需 reshape(-1,3)
"""
import argparse
import os
import sys

import ifcopenshell
import ifcopenshell.geom
import numpy as np
import trimesh

# 构件类型 -> (RGBA) 颜色, 0..255
PALETTE = {
    "IfcWall": ((232, 220, 190, 255), "砌体米白"),
    "IfcWallStandardCase": ((232, 220, 190, 255), "砌体米白"),
    "IfcSlab": ((150, 160, 170, 255), "混凝土灰"),
    "IfcBeam": ((150, 160, 170, 255), "混凝土灰"),
    "IfcColumn": ((150, 160, 170, 255), "混凝土灰"),
    "IfcFooting": ((120, 128, 136, 255), "基础深灰"),
    "IfcStair": ((150, 160, 170, 255), "混凝土灰"),
    "IfcCurtainWall": ((120, 170, 220, 120), "玻璃幕墙半透明"),
    "IfcPlate": ((120, 170, 220, 120), "玻璃半透明"),
    "IfcWindow": ((120, 170, 220, 120), "窗半透明"),
    "IfcDoor": ((150, 105, 70, 255), "门木色"),
    "IfcRoof": ((110, 130, 160, 255), "屋面蓝灰"),
    "IfcCovering": ((200, 190, 170, 255), "饰面米色"),
    "IfcMember": ((47, 74, 107, 255), "铝合金龙骨深蓝"),
    "IfcCurtainWall": ((120, 170, 220, 110), "玻璃幕墙半透明"),
}
DEFAULT = ((170, 170, 170, 255), "其它灰")


def color_of(product):
    # ifcopenshell 0.9 的 is_a() 无参返回字符串; 逐字符遍历是坑, 直接查表
    return PALETTE.get(product.is_a(), DEFAULT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ifc", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    if not os.path.exists(args.ifc):
        sys.exit("IFC 不存在: " + args.ifc)

    f = ifcopenshell.open(args.ifc)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    it = ifcopenshell.geom.iterator(settings, f)
    if not it.initialize():
        sys.exit("IFC 无几何可导出")

    meshes, n_shape, skipped = [], 0, 0
    while True:
        shape = it.get()
        n_shape += 1
        try:
            verts = np.array(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)
            faces = np.array(shape.geometry.faces, dtype=np.int64).reshape(-1, 3)
        except Exception:
            skipped += 1
        else:
            if len(verts) and len(faces):
                rgba, _ = color_of(shape.product)
                m = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
                m.visual.face_colors = np.tile(np.array(rgba, dtype=np.uint8), (len(faces), 1))
                meshes.append(m)
        if not it.next():
            break

    if not meshes:
        sys.exit("未收集到任何网格")
    scene = trimesh.Scene(meshes)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    scene.export(args.out, file_type="glb")
    print("IFC 构件 %d | 成网格 %d | 跳过 %d" % (n_shape, len(meshes), skipped))
    print("GLB 输出: %s (%.2f MB)" % (args.out, os.path.getsize(args.out) / 1048576.0))


if __name__ == "__main__":
    main()
