# -*- coding: utf-8 -*-
"""finish_core.py — 054 第七节构造层派生(8#/9#首用)
做什么: 从 spec 的 walls/wing_footprints 派生 干挂石材外皮 / 幕墙明框龙骨 / 止水反坎 / 吊顶与地坪面层 / 挑檐收口
入口: build_finishes(spec) -> {kind: [item]}
判据: 石材沿墙外侧偏移生成; 龙骨间距 <=1500mm; 反坎 200 高; 吊顶/面层在室内轮廓内
变更: 2026-12-08 新建, 服务 M2 样板(8#)
踩过: 幕墙与外墙贴合面在 footprint 外(9100 vs 9140), 派生一律按墙自身中心线取法向, 不信 footprint 边
"""
import math

from shapely.geometry import Polygon, box
from shapely.ops import unary_union


def _norm(p0, p1):
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dy)
    if L < 1e-6:
        return (0.0, 0.0, 0.0)
    return (dx / L, dy / L, L)


def _outward(p0, p1, centroid):
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dy)
    nx, ny = -dy / L, dx / L
    mx, my = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0
    if (mx - centroid[0]) * nx + (my - centroid[1]) * ny < 0:
        nx, ny = -nx, -ny
    return (nx, ny)


def _strip(p0, p1, n, off, thick, extend=0.0):
    """沿墙线外法向 n 偏移 off..off+thick 的矩形条带"""
    ux, uy, L = _norm(p0, p1)
    nx, ny = n
    a = (p0[0] - ux * extend, p0[1] - uy * extend)
    b = (p1[0] + ux * extend, p1[1] + uy * extend)
    pts = [
        (a[0] + nx * off, a[1] + ny * off),
        (b[0] + nx * off, b[1] + ny * off),
        (b[0] + nx * (off + thick), b[1] + ny * (off + thick)),
        (a[0] + nx * (off + thick), a[1] + ny * (off + thick)),
    ]
    return Polygon(pts)


def _rect_along(center, ux, uy, length, n, depth):
    """以 center 为心, 沿墙向长 length、法向深 depth 的矩形"""
    half_l, half_d = length / 2.0, depth / 2.0
    nx, ny = n
    ax, ay = center[0] - ux * half_l, center[1] - uy * half_l
    bx, by = center[0] + ux * half_l, center[1] + uy * half_l
    pts = [
        (ax - nx * half_d, ay - ny * half_d),
        (bx - nx * half_d, by - ny * half_d),
        (bx + nx * half_d, by + ny * half_d),
        (ax + nx * half_d, ay + ny * half_d),
    ]
    return Polygon(pts)


def build_finishes(spec):
    lv = spec["levels"]
    z_base, z_top = -150.0, lv.get("wall_top", 3800.0)
    roof_bot, roof_top = lv.get("roof_bot", 3670.0), lv.get("roof_top", 4010.0)
    walls = spec.get("walls", [])
    fp = spec["wing_footprints"]["Main"]["poly_local"]
    footprint = Polygon([(float(x), float(y)) for x, y in fp])
    cx, cy = footprint.centroid.x, footprint.centroid.y

    out = {"stone": [], "mullion": [], "upstand": [], "ceiling": [], "floor_finish": [], "eave": []}

    # 1. 干挂石材外皮: 砌体外墙(outer) 外偏 60, 厚 30, 只取西/南两面(图纸 60.05 m2)
    for w in walls:
        if w.get("kind") != "outer":
            continue
        p0, p1 = tuple(w["p0_world"]), tuple(w["p1_world"])
        n = _outward(p0, p1, (cx, cy))
        thk = float(w["thk"])
        poly = _strip(p0, p1, n, thk / 2.0 + 60.0, 30.0, extend=thk / 2.0)
        ux, uy, wlen = _norm(p0, p1)
        out["stone"].append({
            "id": "STONE_" + w["id"], "poly": poly, "z0": z_base, "z1": z_top,
            "cls": "IfcCovering", "name": "干挂石材外皮_" + w["id"],
            "area_m2": (wlen + thk) * (z_top - z_base) / 1e6,
        })

    # 2. 幕墙明框龙骨: 立柱间距 <=1500, 横梁间距 <=1600
    for w in walls:
        if w.get("kind") != "glass":
            continue
        p0, p1 = tuple(w["p0_world"]), tuple(w["p1_world"])
        ux, uy, L = _norm(p0, p1)
        n = _outward(p0, p1, (cx, cy))
        ncol = int(math.ceil(L / 1500.0)) + 1
        for i in range(ncol):
            t = L * i / (ncol - 1)
            c = (p0[0] + ux * t, p0[1] + uy * t)
            out["mullion"].append({
                "id": "MUL_%s_%02d" % (w["id"], i + 1),
                "poly": _rect_along(c, ux, uy, 60.0, n, 130.0),
                "z0": z_base, "z1": z_top, "cls": "IfcMember", "name": "幕墙立柱",
            })
        nrow = int(math.ceil((z_top - z_base) / 1600.0))
        for j in range(nrow + 1):
            z = z_base + (z_top - z_base) * j / float(nrow)
            out["mullion"].append({
                "id": "TRA_%s_%02d" % (w["id"], j + 1),
                "poly": _strip(p0, p1, n, -65.0, 130.0),
                "z0": z - 30.0, "z1": z + 30.0, "cls": "IfcMember", "name": "幕墙横梁",
            })

    # 3. 卫生间止水反坎: 沿内隔墙墙根 100 宽 200 高
    for w in walls:
        if w.get("kind") != "inner":
            continue
        p0, p1 = tuple(w["p0_world"]), tuple(w["p1_world"])
        n = _outward(p0, p1, (cx, cy))
        out["upstand"].append({
            "id": "UP_" + w["id"], "poly": _strip(p0, p1, n, float(w["thk"]) / 2.0, 100.0, extend=float(w["thk"]) / 2.0),
            "z0": 0.0, "z1": 200.0, "cls": "IfcWall", "name": "止水反坎_" + w["id"],
        })

    # 4. 室内轮廓: 外墙内皮缓冲 -100
    inner = footprint.buffer(-100.0)
    wc = [w for w in walls if w.get("kind") == "inner"]
    room = None
    if wc:
        xmax = None
        ymax = None
        for w in wc:
            dx = abs(w["p1_world"][0] - w["p0_world"][0])
            dy = abs(w["p1_world"][1] - w["p0_world"][1])
            thk = float(w["thk"]) / 2.0
            if dy > dx:
                x_c = w["p0_world"][0] - thk
                xmax = x_c if xmax is None else min(xmax, x_c)
            else:
                y_c = w["p0_world"][1] - thk
                ymax = y_c if ymax is None else min(ymax, y_c)
        b = inner.bounds
        if xmax and ymax:
            room = inner.intersection(box(b[0], b[1], xmax, ymax))
    hall = inner.difference(room) if room is not None else inner

    out["ceiling"].append({"id": "CEIL_HALL", "poly": hall, "z0": 3300.0, "z1": 3320.0,
                           "cls": "IfcCovering", "name": "值班大厅吊顶"})
    out["floor_finish"].append({"id": "FLOOR_FIN", "poly": hall, "z0": 0.0, "z1": 30.0,
                                "cls": "IfcCovering", "name": "室内地坪面层"})
    if room is not None:
        out["floor_finish"].append({"id": "FLOOR_FIN_WC", "poly": room.intersection(inner), "z0": -20.0, "z1": 0.0,
                                    "cls": "IfcCovering", "name": "卫生间降板面层"})

    # 5. 屋面挑檐收口: 外廓 200 宽环带, 屋顶底到顶
    ring = footprint.buffer(0).difference(footprint.buffer(-200.0))
    out["eave"].append({"id": "EAVE", "poly": ring, "z0": roof_bot, "z1": roof_top,
                        "cls": "IfcSlab", "name": "屋面挑檐收口"})

    return out


def finish_readings(fin):
    stone_area = sum(p["area_m2"] for p in fin["stone"])
    mullions = len([m for m in fin["mullion"] if m["id"].startswith("MUL_")])
    transoms = len([m for m in fin["mullion"] if m["id"].startswith("TRA_")])
    wc = None
    for f in fin["floor_finish"]:
        if f["id"] == "FLOOR_FIN_WC":
            wc = f["poly"].area / 1e6
    return {
        "stone_area_m2": round(stone_area, 2),
        "mullion_count": mullions,
        "transom_count": transoms,
        "wc_room_m2": round(wc, 2) if wc else None,
        "eave_m2": round(fin["eave"][0]["poly"].area / 1e6, 2),
    }
