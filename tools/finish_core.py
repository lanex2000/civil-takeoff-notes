# -*- coding: utf-8 -*-
"""finish_core.py — 054 第七节构造层派生(多翼区通用)
做什么: 由 spec 的 walls/openings/wings/wing_footprints 派生 干挂石材外皮(扣洞) / 幕墙明框龙骨 / 止水反坎 / 吊顶与地坪面层 / 挑檐收口
入口: build_finishes(spec) -> {kind: [item]}
判据: 翼区多边形按 origin/rot 转世界系再派生; 石材按洞口分 z 带裁切; 反坎仅对"两段内隔墙围合"的房间生成并让门洞
变更: 2026-12-08 新建; 同日按 N1 修 4 处; 再改多翼区(3# 双翼斜交), 不再写死 Main
踩过: 3# 的翼是旋转局部系, 直接拿 poly_local 当世界坐标会把石材甩飞
"""
import math

from shapely.geometry import Polygon, box
from shapely.affinity import rotate, translate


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


def _wall_world(w, wings):
    """墙端点: 优先 p0_world; 否则按翼区 origin/rot 把局部坐标转世界(3# 斜翼就是这种)"""
    # 已是世界坐标的直接返回, 只有局部坐标才做翼区变换(双重变换会把南翼甩到 28m 外)
    if w.get("p0_world") or w.get("p0"):
        a = w.get("p0_world") or w.get("p0")
        b = w.get("p1_world") or w.get("p1")
        return (float(a[0]), float(a[1])), (float(b[0]), float(b[1]))
    p0 = w.get("p0_local")
    p1 = w.get("p1_local")
    wg = wings.get(w.get("wing", ""), {})
    ox, oy = wg.get("origin", [0.0, 0.0])
    rot = math.radians(float(wg.get("rot_deg", 0.0)))

    def tf(pt):
        x, y = float(pt[0]), float(pt[1])
        return (ox + x * math.cos(rot) - y * math.sin(rot), oy + x * math.sin(rot) + y * math.cos(rot))

    return tf(p0), tf(p1)


def _wing_world_poly(wings, fp):
    poly = Polygon([(float(x), float(y)) for x, y in fp["poly_local"]])
    w = wings.get(fp.get("wing", ""), {})
    origin = w.get("origin", [0.0, 0.0])
    rot = float(w.get("rot_deg", 0.0))
    if rot:
        poly = rotate(poly, rot, origin=(0.0, 0.0), use_radians=False)
    return translate(poly, float(origin[0]), float(origin[1]))


def _stone_pieces(poly, wall, openings, n, z_base, z_top, half_cut, p0, p1):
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
    z_base = -150.0
    z_top = lv.get("wall_top") or lv.get("rf_top") or 3800.0
    roof_bot = lv.get("roof_bot", 3670.0)
    roof_top = lv.get("roof_top", 4010.0)
    walls = spec.get("walls", [])
    openings = spec.get("openings", [])
    wings = spec.get("wings", {})
    fps = spec.get("wing_footprints", {})

    # 哪些构造层要做由 spec.finishes 显式声明(默认只做通用内装, 石材/挑檐按栋开)
    cfg = {"stone": False, "mullion": True, "upstand": True, "ceiling": True,
           "floor_finish": True, "eave": False}
    cfg.update(spec.get("finishes", {}) or {})
    out = {"stone": [], "mullion": [], "upstand": [], "ceiling": [], "floor_finish": [], "eave": []}
    wing_polys = {}
    for wid, fp in fps.items():
        if "whole" in wid.lower():  # 合并外廓, 派生会与分翼重复
            continue
        wp = _wing_world_poly(wings, fp)
        wing_polys[wid] = wp
        cx, cy = wp.centroid.x, wp.centroid.y

        # 石材外皮: 该翼砌体外墙
        for w in (walls if cfg["stone"] else []):
            if w.get("kind") != "outer" or w.get("wing") != fp.get("wing"):
                continue
            p0, p1 = _wall_world(w, wings)
            n = _outward(p0, p1, (cx, cy))
            thk = float(w["thk"])
            strip = _strip(p0, p1, n, thk / 2.0 + 60.0, 30.0, extend=thk / 2.0)
            half_cut = thk / 2.0 + 60.0 + 30.0 + 20.0
            for i, (pp, za, zb) in enumerate(_stone_pieces(strip, w, openings, n, z_base, z_top, half_cut, p0, p1)):
                out["stone"].append({
                    "id": "STONE_%s_%d" % (w["id"], i + 1), "poly": pp, "z0": za, "z1": zb,
                    "cls": "IfcCovering", "name": "干挂石材外皮_%s" % w["id"],
                    "area_m2": pp.area * (zb - za) / 3.0e7,
                })

        # 幕墙龙骨
        for w in (walls if cfg["mullion"] else []):
            if w.get("kind") != "glass" or w.get("wing") != fp.get("wing"):
                continue
            p0, p1 = _wall_world(w, wings)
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

        # 室内轮廓与面层
        inner = wp.buffer(-100.0)
        if cfg["ceiling"]:
            out["ceiling"].append({"id": "CEIL_" + wid, "poly": inner, "z0": z_top - 500.0, "z1": z_top - 480.0,
                                   "cls": "IfcCovering", "name": "吊顶_" + wid})
        if cfg["floor_finish"]:
            out["floor_finish"].append({"id": "FLOOR_FIN_" + wid, "poly": inner, "z0": -50.0, "z1": -20.0,
                                        "cls": "IfcCovering", "name": "地坪面层_" + wid})

        # 挑檐: 该翼外廓东侧向外挑 2m 的一段(不铺满四周, 与图纸一致)
        if cfg["eave"]:
            b = wp.bounds
            eave = box(b[2], b[1], b[2] + 2000.0, b[3])
            out["eave"].append({"id": "EAVE_" + wid, "poly": eave, "z0": roof_bot, "z1": roof_top,
                                "cls": "IfcSlab", "name": "挑檐收口_" + wid})

    # 止水反坎: 仅当某翼恰有两段内隔墙(卫生间围合)时生成, 门洞处断开
    by_wing = {}
    for w in walls:
        if w.get("kind") == "inner":
            by_wing.setdefault(w.get("wing"), []).append(w)
    for wing_id, ws in (by_wing.items() if cfg["upstand"] else []):
        if len(ws) != 2:
            continue
        wid = next((k for k, fp in fps.items() if fp.get("wing") == wing_id), None)
        if wid is None or wid not in wing_polys:
            continue
        cx, cy = wing_polys[wid].centroid.x, wing_polys[wid].centroid.y
        for w in ws:
            p0, p1 = _wall_world(w, wings)
            n = _outward(p0, p1, (cx, cy))
            poly = _strip(p0, p1, n, -float(w["thk"]) / 2.0, float(w["thk"]), extend=float(w["thk"]) / 2.0)
            for o in openings:
                if o.get("wall_id") != w["id"]:
                    continue
                poly = poly.difference(_along_rect(p0, p1, n, float(o.get("dist", 0.0)),
                                                  float(o.get("dist", 0.0)) + float(o.get("w", 0.0)),
                                                  float(w["thk"]) / 2.0 + 10.0))
            if not poly.is_empty:
                out["upstand"].append({"id": "UP_" + w["id"], "poly": poly, "z0": 0.0, "z1": 200.0,
                                       "cls": "IfcWall", "name": "止水反坎_" + w["id"]})

    # spec 显式声明的反坎(3# 水泵房/卫生间等): 沿宿主墙中线贴根, 门洞处断开
    for up in (spec.get("upstands") or []):
        w = next((x for x in walls if x["id"] == up.get("wall_id")), None)
        if w is None:
            continue
        p0, p1 = _wall_world(w, wings)
        wg = wings.get(w.get("wing", ""), {})
        cx = float(wg.get("origin", [0.0, 0.0])[0])
        cy = float(wg.get("origin", [0.0, 0.0])[1])
        n = _outward(p0, p1, (cx, cy))
        poly = _strip(p0, p1, n, -float(w["thk"]) / 2.0, float(w["thk"]), extend=float(w["thk"]) / 2.0)
        for o in openings:
            if o.get("wall_id") != w["id"]:
                continue
            poly = poly.difference(_along_rect(p0, p1, n, float(o.get("dist", 0.0)),
                                              float(o.get("dist", 0.0)) + float(o.get("w", 0.0)),
                                              float(w["thk"]) / 2.0 + 10.0))
        if not poly.is_empty:
            out["upstand"].append({"id": up.get("id", "UP_" + w["id"]), "poly": poly,
                                   "z0": float(up.get("z0", 0.0)), "z1": float(up.get("z1", 200.0)),
                                   "cls": "IfcWall", "name": "止水反坎_" + w["id"]})

    return out


def finish_readings(fin):
    stone_area = sum(p["area_m2"] for p in fin["stone"])
    mullions = len([m for m in fin["mullion"] if m["id"].startswith("MUL_")])
    transoms = len([m for m in fin["mullion"] if m["id"].startswith("TRA_")])
    return {
        "stone_area_m2": round(stone_area, 2),
        "mullion_count": mullions,
        "transom_count": transoms,
        "ceiling_count": len(fin["ceiling"]),
        "floor_finish_count": len(fin["floor_finish"]),
        "upstand_count": len(fin["upstand"]),
        "eave_m2": round(sum(e["poly"].area for e in fin["eave"]) / 1e6, 2),
    }
