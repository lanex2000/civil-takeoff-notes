# -*- coding: utf-8 -*-
"""finish_core.py — 054 第七节构造层派生(8#/9#首用)
做什么: 从 spec 的 walls/openings/wing_footprints 派生 干挂石材外皮(扣门窗洞) / 幕墙明框龙骨 / 止水反坎(让门) / 吊顶与地坪面层 / 东侧挑檐收口
入口: build_finishes(spec) -> {kind: [item]}
判据: 石材按洞口分 z 带裁切; 反坎贴内隔墙中线并在门洞处断开; 挑檐只取外廓向东挑出段; 面层不做 20mm 重叠
变更: 2026-12-08 新建; 同日按 N1 复核修 4 处(石材封门/反坎偏位堵门/挑檐叠屋面板/吊顶漏卫生间)
踩过: 幕墙在 footprint 外(9100 vs 9140), 派生一律按墙自身中心线取法向, 不信 footprint 边
"""
import math

from shapely.geometry import Polygon, box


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
    ux, uy, L = _norm(p0, p1)
    nx, ny = n
    a = (p0[0] - ux * extend, p0[1] - uy * extend)
    b = (p1[0] + ux * extend, p1[1] + uy * extend)
    return Polygon([
        (a[0] + nx * off, a[1] + ny * off),
        (b[0] + nx * off, b[1] + ny * off),
        (b[0] + nx * (off + thick), b[1] + ny * (off + thick)),
        (a[0] + nx * (off + thick), a[1] + ny * (off + thick)),
    ])


def _along_rect(p0, p1, n, d0, d1, half):
    """沿墙线 dist d0..d1, 法向 ±half 的矩形(用于洞口)"""
    ux, uy, L = _norm(p0, p1)
    nx, ny = n
    a = (p0[0] + ux * d0, p0[1] + uy * d0)
    b = (p0[0] + ux * d1, p0[1] + uy * d1)
    return Polygon([
        (a[0] - nx * half, a[1] - ny * half),
        (b[0] - nx * half, b[1] - ny * half),
        (b[0] + nx * half, b[1] + ny * half),
        (a[0] + nx * half, a[1] + ny * half),
    ])


def _rect_along(center, ux, uy, length, n, depth):
    half_l, half_d = length / 2.0, depth / 2.0
    nx, ny = n
    ax, ay = center[0] - ux * half_l, center[1] - uy * half_l
    bx, by = center[0] + ux * half_l, center[1] + uy * half_l
    return Polygon([
        (ax - nx * half_d, ay - ny * half_d),
        (bx - nx * half_d, by - ny * half_d),
        (bx + nx * half_d, by + ny * half_d),
        (ax + nx * half_d, ay + ny * half_d),
    ])


def _stone_pieces(poly, wall, openings, n, z_base, z_top, half_cut):
    """按宿主墙洞口把石材切成若干 z 带: 洞带挖空, 洞上下实心"""
    p0, p1 = tuple(wall["p0_world"]), tuple(wall["p1_world"])
    ops = sorted([o for o in openings if o.get("wall_id") == wall["id"]],
                 key=lambda o: float(o.get("sill_z", 0.0)))
    pieces, z = [], z_base
    for o in ops:
        s0 = float(o.get("sill_z", 0.0))
        s1 = s0 + float(o.get("h", 0.0))
        if s0 > z + 1.0:
            pieces.append((poly, z, s0))
        hole = _along_rect(p0, p1, n, float(o.get("dist", 0.0)),
                           float(o.get("dist", 0.0)) + float(o.get("w", 0.0)), half_cut)
        pieces.append((poly.difference(hole), s0, min(s1, z_top)))
        z = max(z, min(s1, z_top))
    if z < z_top - 1.0:
        pieces.append((poly, z, z_top))
    return [(p, a, b) for p, a, b in pieces if (not p.is_empty) and (b - a > 1.0)]


def build_finishes(spec):
    lv = spec["levels"]
    z_base, z_top = -150.0, lv.get("wall_top", 3800.0)
    roof_bot = lv.get("roof_bot", 3670.0)
    walls = spec.get("walls", [])
    openings = spec.get("openings", [])
    fp = spec["wing_footprints"]["Main"]["poly_local"]
    footprint = Polygon([(float(x), float(y)) for x, y in fp])
    cx, cy = footprint.centroid.x, footprint.centroid.y

    out = {"stone": [], "mullion": [], "upstand": [], "ceiling": [], "floor_finish": [], "eave": []}

    # 1. 干挂石材外皮: 砌体外墙外偏 60 厚 30, 按洞口分带裁切(门洞镂空, 门上留过梁面)
    for w in walls:
        if w.get("kind") != "outer":
            continue
        p0, p1 = tuple(w["p0_world"]), tuple(w["p1_world"])
        n = _outward(p0, p1, (cx, cy))
        thk = float(w["thk"])
        poly = _strip(p0, p1, n, thk / 2.0 + 60.0, 30.0, extend=thk / 2.0)
        ux, uy, wlen = _norm(p0, p1)
        half_cut = thk / 2.0 + 60.0 + 30.0 + 20.0
        for i, (pp, za, zb) in enumerate(_stone_pieces(poly, w, openings, n, z_base, z_top, half_cut)):
            out["stone"].append({
                "id": "STONE_%s_%d" % (w["id"], i + 1), "poly": pp, "z0": za, "z1": zb,
                "cls": "IfcCovering", "name": "干挂石材外皮_%s" % w["id"],
                "area_m2": pp.area * (zb - za) / 3.0e7,  # 条带宽 30mm: mm2 * mm / (30 * 1e6) = m2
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

    # 3. 卫生间止水反坎: 贴内隔墙中线(墙根底 200 高 100 宽), 门洞处断开
    for w in walls:
        if w.get("kind") != "inner":
            continue
        p0, p1 = tuple(w["p0_world"]), tuple(w["p1_world"])
        n = _outward(p0, p1, (cx, cy))
        poly = _strip(p0, p1, n, -float(w["thk"]) / 2.0, float(w["thk"]), extend=float(w["thk"]) / 2.0)
        for o in openings:
            if o.get("wall_id") != w["id"]:
                continue
            poly = poly.difference(_along_rect(p0, p1, n, float(o.get("dist", 0.0)),
                                              float(o.get("dist", 0.0)) + float(o.get("w", 0.0)),
                                              float(w["thk"]) / 2.0 + 10.0))
        if not poly.is_empty:
            out["upstand"].append({
                "id": "UP_" + w["id"], "poly": poly,
                "z0": 0.0, "z1": 200.0, "cls": "IfcWall", "name": "止水反坎_" + w["id"],
            })

    # 4. 室内轮廓与卫生间
    inner = footprint.buffer(-100.0)
    wc = [w for w in walls if w.get("kind") == "inner"]
    room = None
    if wc:
        xmax = None
        ymax = None
        for w in wc:
            dx = abs(w["p1_world"][0] - w["p0_world"][0])
            dy = abs(w["p1_world"][1] - w["p0_world"][1])
            half = float(w["thk"]) / 2.0
            if dy > dx:
                x_c = w["p0_world"][0] - half
                xmax = x_c if xmax is None else min(xmax, x_c)
            else:
                y_c = w["p0_world"][1] - half
                ymax = y_c if ymax is None else min(ymax, y_c)
        b = inner.bounds
        if xmax and ymax:
            room = inner.intersection(box(b[0], b[1], xmax, ymax))
    hall = inner.difference(room) if room is not None else inner

    out["ceiling"].append({"id": "CEIL_HALL", "poly": hall, "z0": 3300.0, "z1": 3320.0,
                           "cls": "IfcCovering", "name": "值班大厅吊顶"})
    if room is not None and not room.is_empty:
        out["ceiling"].append({"id": "CEIL_WC", "poly": room, "z0": 2900.0, "z1": 2920.0,
                               "cls": "IfcCovering", "name": "卫生间铝方板吊顶"})
        out["floor_finish"].append({"id": "FLOOR_FIN_WC", "poly": room, "z0": -50.0, "z1": -20.0,
                                    "cls": "IfcCovering", "name": "卫生间降板面层"})
    out["floor_finish"].append({"id": "FLOOR_FIN", "poly": hall, "z0": -50.0, "z1": -20.0,
                                "cls": "IfcCovering", "name": "室内地坪面层"})

    # 5. 东侧挑檐收口: 外廓向东挑出的真实一段(不入屋面板体内)
    b = footprint.bounds
    eave = box(b[2], b[1], b[2] + 2000.0, b[3])
    out["eave"].append({"id": "EAVE_E", "poly": eave, "z0": roof_bot, "z1": lv.get("roof_top", 4010.0),
                        "cls": "IfcSlab", "name": "东侧挑檐收口"})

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
        "eave_m2": round(sum(e["poly"].area for e in fin["eave"]) / 1e6, 2),
    }
