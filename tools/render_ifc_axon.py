# -*- coding: utf-8 -*-
"""render_ifc_axon.py — IFC4 轴测渲染(含构造层), 供肉眼验收
做什么: 读 .ifc, 取三角网格, matplotlib 3D 等轴测渲染, 按构件类型配色
入口: python render_ifc_axon.py --ifc <in.ifc> --out <png>
判据: 输出的 PNG 能看到石材外皮/幕墙龙骨/女儿墙压顶等构造层
变更: 2026-12-08 新建(054 肉眼验收步)
踩过: ifcopenshell.geom 默认局部坐标, 必须开 use-world-coords 否则各构件叠在原点
"""
import argparse

import ifcopenshell
import ifcopenshell.geom
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
import numpy as np
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

COLORS = {
    "IfcWall": "#c8b48c",
    "IfcSlab": "#96a0aa",
    "IfcBeam": "#96a0aa",
    "IfcColumn": "#96a0aa",
    "IfcFooting": "#788088",
    "IfcCovering": "#d8cfb8",
    "IfcMember": "#2f4a6b",
    "IfcWindow": "#78aae0",
    "IfcDoor": "#96694a",
    "IfcCurtainWall": "#78aae0",
}


def _cls_of(p):
    # ifcopenshell 0.9 的 is_a() 无参返回字符串, 带参会返回布尔; 两种都兼容
    c = p.is_a()
    return c if isinstance(c, str) else (c[0] if c else "")


def color_of(p):
    c = _cls_of(p)
    return COLORS.get(c, "#b8b8b8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ifc", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="")
    ap.add_argument("--elev", type=float, default=28.0)
    ap.add_argument("--azim", type=float, default=-58.0)
    a = ap.parse_args()

    f = ifcopenshell.open(a.ifc)
    st = ifcopenshell.geom.settings()
    st.set("use-world-coords", True)
    it = ifcopenshell.geom.iterator(st, f)
    if not it.initialize():
        raise SystemExit("无几何")
    tris, cols = [], []
    seen = {}
    while True:
        s = it.get()
        try:
            v = np.array(s.geometry.verts).reshape(-1, 3) * 1000.0  # geom 按 SI 米返回, 回成 mm 画图
            fc = np.array(s.geometry.faces).reshape(-1, 3)
        except Exception:
            if not it.next():
                break
            continue
        if len(fc):
            tris.append(v[fc])
            cols.append(color_of(s.product))
            _c = _cls_of(s.product)
            seen[_c] = seen.get(_c, 0) + 1
        if not it.next():
            break

    if not tris:
        raise SystemExit("未收集到网格")
    _b = np.vstack([t.reshape(-1, 3) for t in tris])
    print("构件 %d | 顶点 %d | X %.0f..%.0f Y %.0f..%.0f Z %.0f..%.0f" % (
        len(tris), len(_b), _b[:, 0].min(), _b[:, 0].max(), _b[:, 1].min(), _b[:, 1].max(), _b[:, 2].min(), _b[:, 2].max()))
    allv = np.vstack([t.reshape(-1, 3) for t in tris])
    fig = plt.figure(figsize=(14, 11))
    ax = fig.add_subplot(111, projection="3d")
    for t, c in zip(tris, cols):
        pc = Poly3DCollection(t, facecolor=c, edgecolor="#333333", linewidths=0.15, alpha=0.92)
        ax.add_collection3d(pc)
    lo, hi = allv.min(axis=0), allv.max(axis=0)
    pad = 500.0
    ax.set_xlim(lo[0] - pad, hi[0] + pad)
    ax.set_ylim(lo[1] - pad, hi[1] + pad)
    ax.set_zlim(lo[2] - pad, hi[2] + pad)
    ax.set_box_aspect((hi[0] - lo[0], hi[1] - lo[1], (hi[2] - lo[2]) * 1.6))
    ax.view_init(elev=a.elev, azim=a.azim)
    ax.set_xlabel("X (mm)")
    ax.set_ylabel("Y (mm)")
    ax.set_zlabel("Z (mm)")
    ax.set_title(a.title or "IFC 轴测全貌", fontsize=14)
    plt.tight_layout()
    fig.savefig(a.out, dpi=110)
    print("配色分布:", seen)
    print("三角面 %d | 构件 %d | 输出 %s" % (int(sum(len(t) for t in tris)), len(tris), a.out))


if __name__ == "__main__":
    main()
