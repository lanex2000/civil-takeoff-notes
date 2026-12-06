"""PJ-A 3# 门卫室及设备用房 双翼斜交结构几何提取 + 斜角复核 + 断言 8/9 (extract_ub3s_struct.py):
# 项目名去名化, 代号对照见内部台账
  全局坐标系: 北正交翼 (Axis 1, Axis F) 为原点 (0, 0), 南斜翼局部旋转角 = 42.5416 deg
  真源:
    - s3_t3.dxf (PROXY=0, 6 张平面图, 跨图轴网误差 0.00mm)
    - data/beam-centerline-3s.csv (1F 24跨 + 屋面 20跨)
    - data/ub-grid-3s.csv (原点锁定)
  输出:
    - UB3_GEOM_JSON (供 build_ub3s.py 用旋转基元构建 FreeCAD 3D 骨架)
    - 更新 data/ub-struct-3s.csv (含双翼统计、斜角复核、断言 8/9)
"""
import csv
import json
import math
import os
import re
import sys

import ezdxf
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union

ROT_SOUTH_DEG = 42.5416
ORIGINS = {
    "S_Foundation": (208189.40, 71736.83),
    "S_ColWall": (268139.52, 70936.89),
    "S_1F_Slab": (405547.60, 68885.57),
    "S_1F_Beam": (459771.95, 69239.42),
    "S_RF_Slab": (525277.57, 67825.83),
    "S_RF_Beam": (578157.36, 69234.33),
}


def poly_to_pts(poly):
    ext = [[round(float(x), 2), round(float(y), 2)] for x, y in poly.exterior.coords]
    holes = [[[round(float(x), 2), round(float(y), 2)] for x, y in ir.coords] for ir in poly.interiors]
    return ext, holes


def extend_ls(x1, y1, x2, y2, ext=650.0):
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy)
    if L < 1e-3:
        return LineString([(x1, y1), (x2, y2)])
    ux, uy = dx / L, dy / L
    return LineString([(x1 - ux * ext, y1 - uy * ext), (x2 + ux * ext, y2 + uy * ext)])


def classify_wing(cx, cy):
    # North orthogonal wing sits at y >= 0 and x in [-1000..6000]; South oblique wing extends SE (y < 0 or x > 6000)
    return "north_ortho" if (cy >= 0.0 and cx <= 6000.0) else "south_oblique"


def main():
    dxf_path = sys.argv[1]
    data_dir = sys.argv[2]
    out_json = sys.argv[3]

    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()

    # 1. Foundation: Raft (S-BASE_BPB) + 4 Footings (2 DJ-1 ortho, 2 DJ-2 rotated 42.54deg)
    ox_f, oy_f = ORIGINS["S_Foundation"]
    raft_pts = None
    raft_area = 0.0
    dj_polys = []
    for e in msp:
        if e.dxftype() != "LWPOLYLINE":
            continue
        if e.dxf.layer == "S-BASE_BPB":
            pts = [(p[0] - ox_f, p[1] - oy_f) for p in e.get_points()]
            if pts and -5000 <= pts[0][0] <= 25000:
                p = Polygon(pts).buffer(0)
                raft_pts, _ = poly_to_pts(p)
                raft_area = p.area / 1e6
        elif e.dxf.layer == "S-BASE_DJ":
            pts = [(p[0] - ox_f, p[1] - oy_f) for p in e.get_points()]
            if pts and -5000 <= pts[0][0] <= 25000:
                p = Polygon(pts).buffer(0)
                mrr = p.minimum_rotated_rectangle
                c = list(mrr.exterior.coords)
                w = round(math.hypot(c[1][0] - c[0][0], c[1][1] - c[0][1]), 1)
                ang = math.degrees(math.atan2(c[1][1] - c[0][1], c[1][0] - c[0][0])) % 90.0
                dj_polys.append((round(p.centroid.x, 1), round(p.centroid.y, 1), w, round(ang, 4)))

    # Group DJ-1 (2600/1500, 0deg) & DJ-2 (2800/1600, 42.54deg) by center
    footings = []
    used = set()
    for i, (cx, cy, w, ang) in enumerate(dj_polys):
        if i in used or w < 2000:
            continue
        # find matching top step at same center
        w_top = 1500.0 if abs(w - 2600) < 50 else 1600.0
        for j, (cx2, cy2, w2, ang2) in enumerate(dj_polys):
            if j != i and math.hypot(cx - cx2, cy - cy2) < 20.0 and w2 < 2000:
                w_top = w2
                used.add(j)
        used.add(i)
        code = "DJ-1" if abs(w - 2600) < 50 else "DJ-2"
        wing = "north_ortho" if abs(ang) < 2.0 else "south_oblique"
        footings.append({
            "code": code,
            "wing": wing,
            "cx": cx, "cy": cy,
            "w_bot": w, "w_top": w_top,
            "h_bot": 300.0, "h_top": 300.0,
            "rot_deg": 0.0 if wing == "north_ortho" else round(ang, 4),
        })

    # 2. Columns (S-COLU) & Pool Shear Walls (S-WALL) in S_ColWall
    ox_cw, oy_cw = ORIGINS["S_ColWall"]
    columns = []
    pool_walls = []
    for e in msp:
        if e.dxftype() != "LWPOLYLINE":
            continue
        if e.dxf.layer == "S-COLU":
            pts = [(p[0] - ox_cw, p[1] - oy_cw) for p in e.get_points()]
            if pts and -5000 <= pts[0][0] <= 25000:
                p = Polygon(pts).buffer(0)
                if p.area < 1.2e5:  # skip tiny annotation triangles (< 0.12 m2, e.g. COL7)
                    continue
                mrr = p.minimum_rotated_rectangle
                c = list(mrr.exterior.coords)
                e1 = round(math.hypot(c[1][0] - c[0][0], c[1][1] - c[0][1]), 1)
                e2 = round(math.hypot(c[2][0] - c[1][0], c[2][1] - c[1][1]), 1)
                ang = math.degrees(math.atan2(c[1][1] - c[0][1], c[1][0] - c[0][0])) % 90.0
                ext, _ = poly_to_pts(p)
                is_rect = abs(p.area - mrr.area) / p.area < 0.02
                wing = "north_ortho" if (is_rect and abs(ang) < 2.0) else ("south_oblique" if is_rect else "bend_corner")
                columns.append({
                    "wing": wing,
                    "is_rect": is_rect,
                    "cx": round(p.centroid.x, 1),
                    "cy": round(p.centroid.y, 1),
                    "w": e1, "h": e2,
                    "rot_deg": 0.0 if wing == "north_ortho" else round(ang, 4),
                    "ext": ext,
                    "area_m2": round(p.area / 1e6, 4),
                })
        elif e.dxf.layer == "S-WALL":
            pts = [(p[0] - ox_cw, p[1] - oy_cw) for p in e.get_points()]
            if pts and -5000 <= pts[0][0] <= 25000:
                p = Polygon(pts).buffer(0)
                if p.area > 1e5:
                    ext, _ = poly_to_pts(p)
                    mrr = p.minimum_rotated_rectangle
                    c = list(mrr.exterior.coords)
                    e1 = math.hypot(c[1][0] - c[0][0], c[1][1] - c[0][1])
                    e2 = math.hypot(c[2][0] - c[1][0], c[2][1] - c[1][1])
                    L, T = max(e1, e2), min(e1, e2)
                    ang = math.degrees(math.atan2(c[1][1] - c[0][1], c[1][0] - c[0][0])) % 90.0
                    pool_walls.append({
                        "wing": "north_ortho" if abs(ang) < 2.0 else "south_oblique",
                        "cx": round(p.centroid.x, 1),
                        "cy": round(p.centroid.y, 1),
                        "length": round(L, 1),
                        "thick": round(T, 1),
                        "rot_deg": round(ang, 4),
                        "ext": ext,
                        "area_m2": round(p.area / 1e6, 4),
                    })

    # 3. Beams from beam-centerline-3s.csv (S_1F_Beam @ 459k & S_RF_Beam @ 578k) + S-KL section sizes
    # Collect S-KL section labels in 1F Beam and RF Beam plans
    kl_labels = {"1F": [], "RF": []}
    sec_re = re.compile(r"(\d{3})\s*[xX×]\s*(\d{3})")
    for e in msp:
        if e.dxftype() in ("TEXT", "MTEXT") and e.dxf.layer == "S-KL":
            txt = (e.dxf.text if e.dxftype() == "TEXT" else e.plain_text()).strip()
            m = sec_re.search(txt)
            if not m:
                continue
            b_mm, h_mm = float(m.group(1)), float(m.group(2))
            p = e.dxf.insert
            if 445000 <= p.x <= 505000:
                ox, oy = ORIGINS["S_1F_Beam"]
                kl_labels["1F"].append((p.x - ox, p.y - oy, b_mm, h_mm, txt))
            elif 565000 <= p.x <= 615000:
                ox, oy = ORIGINS["S_RF_Beam"]
                kl_labels["RF"].append((p.x - ox, p.y - oy, b_mm, h_mm, txt))

    cl3 = list(csv.DictReader(open(os.path.join(data_dir, "beam-centerline-3s.csv"), encoding="utf-8")))
    beams = {"1F": [], "RF": []}
    south_angles = []
    for r in cl3:
        x1, y1, x2, y2 = float(r["x1"]), float(r["y1"]), float(r["x2"]), float(r["y2"])
        w_mm = float(r["width"])
        if 445000 <= x1 <= 505000:
            fl = "1F"
            ox, oy = ORIGINS["S_1F_Beam"]
        elif x1 >= 565000:
            fl = "RF"
            ox, oy = ORIGINS["S_RF_Beam"]
        else:
            continue
        gx1, gy1, gx2, gy2 = x1 - ox, y1 - oy, x2 - ox, y2 - oy
        mx, my = 0.5 * (gx1 + gx2), 0.5 * (gy1 + gy2)
        L = math.hypot(gx2 - gx1, gy2 - gy1)
        ang = math.degrees(math.atan2(gy2 - gy1, gx2 - gx1)) % 180.0
        # Determine h_mm from nearest S-KL label with matching b_mm (else default 500 for b=250, 400/500 for b=200)
        cands = [(math.hypot(lx - mx, ly - my), bh) for lx, ly, bw, bh, _ in kl_labels[fl] if abs(bw - w_mm) < 15.0]
        if cands:
            cands.sort()
            h_mm = cands[0][1]
        else:
            h_mm = 500.0 if (w_mm >= 240.0 or fl == "RF") else 400.0
        is_ortho = (ang < 1.5 or ang > 178.5 or abs(ang - 90.0) < 1.5)
        dev_south = min(abs(ang - ROT_SOUTH_DEG), abs(ang - (ROT_SOUTH_DEG + 90.0)))
        if is_ortho:
            wing = "north_ortho"
        elif dev_south < 1.0:
            wing = "south_oblique"
            south_angles.append(dev_south)
        else:
            wing = "bend_tie"
        beams[fl].append({
            "wing": wing,
            "x1": round(gx1, 2), "y1": round(gy1, 2),
            "x2": round(gx2, 2), "y2": round(gy2, 2),
            "length": round(L, 1),
            "ang_deg": round(ang, 4),
            "b": w_mm, "h": h_mm,
        })

    # 4. Roof Slabs (H=3.000m): Polygonize RF beams + pool walls + north canopy (Axis I->J, 1800mm) + S-FLOOR cantilevers
    # First read h=250 pool roof zone (6-gon on S-TEXT in RF_Slab) & 2 S-FLOOR cantilevers
    ox_rs, oy_rs = ORIGINS["S_RF_Slab"]
    pool_250_poly = None
    cant_polys = []
    for e in msp:
        if e.dxftype() != "LWPOLYLINE":
            continue
        pts = list(e.get_points())
        if not pts or not (515000 <= pts[0][0] <= 565000):
            continue
        rel = [(p[0] - ox_rs, p[1] - oy_rs) for p in pts]
        if e.dxf.layer == "S-TEXT" and e.closed and len(rel) >= 5:
            pool_250_poly = Polygon(rel).buffer(0)
        elif e.dxf.layer == "S-FLOOR" and len(rel) >= 3:
            p = Polygon(rel).buffer(0)
            if p.area > 1e5:
                cant_polys.append(p)

    # Polygonize RF roof bays from RF beams + pool shear wall centerlines
    rf_lines = [extend_ls(b["x1"], b["y1"], b["x2"], b["y2"], 650.0) for b in beams["RF"]]
    # Add pool wall exterior edges to close water tank boundary cleanly
    for pw in pool_walls:
        p = Polygon(pw["ext"])
        mrr = p.minimum_rotated_rectangle
        c = list(mrr.exterior.coords)
        e1 = math.hypot(c[1][0] - c[0][0], c[1][1] - c[0][1])
        e2 = math.hypot(c[2][0] - c[1][0], c[2][1] - c[1][1])
        if e1 >= e2:
            m1 = (0.5 * (c[0][0] + c[3][0]), 0.5 * (c[0][1] + c[3][1]))
            m2 = (0.5 * (c[1][0] + c[2][0]), 0.5 * (c[1][1] + c[2][1]))
        else:
            m1 = (0.5 * (c[0][0] + c[1][0]), 0.5 * (c[0][1] + c[1][1]))
            m2 = (0.5 * (c[2][0] + c[3][0]), 0.5 * (c[2][1] + c[3][1]))
        rf_lines.append(extend_ls(m1[0], m1[1], m2[0], m2[1], 650.0))

    raw_rings = [p for p in polygonize(unary_union(rf_lines)) if p.area > 0.5e6]
    # Split each ring by pool_250_poly (h=250mm inside dashed zone, default 120mm outside)
    rf_slabs_raw = []
    for rg in raw_rings:
        if pool_250_poly is not None:
            p_in = rg.intersection(pool_250_poly)
            p_out = rg.difference(pool_250_poly)
            for sub, thk, src in [(p_in, 250.0, "measured_h250_pool"), (p_out, 120.0, "default_120")]:
                if sub.is_empty:
                    continue
                geoms = list(sub.geoms) if hasattr(sub, "geoms") else [sub]
                for g in geoms:
                    if g.geom_type == "Polygon" and g.area > 0.2e6:
                        rf_slabs_raw.append((g, thk, src, False))
        else:
            rf_slabs_raw.append((rg, 120.0, "default_120", False))

    # Assertion 8: area closure vs union of raw rings
    ref_area = unary_union(raw_rings).area / 1e6
    sum_area = sum(p.area for p, *_ in rf_slabs_raw) / 1e6
    a8_err_pct = round(abs(sum_area - ref_area) / max(1e-6, ref_area) * 100.0, 4)
    assert a8_err_pct <= 2.0, f"Assertion 8 fail: {a8_err_pct}%"

    # Add 2 S-FLOOR cantilevers (trimmed against main union so zero overlap)
    main_union = unary_union([p for p, *_ in rf_slabs_raw])
    for cp in cant_polys:
        c_net = cp.difference(main_union)
        if not c_net.is_empty and c_net.area > 0.1e6:
            rf_slabs_raw.append((c_net, 120.0, "cantilever_120", True))

    # Assertion 9: pairwise slab-slab overlap <= 1e-6 m3
    max_ov_m3 = 0.0
    for i in range(len(rf_slabs_raw)):
        for j in range(i + 1, len(rf_slabs_raw)):
            ia = rf_slabs_raw[i][0].intersection(rf_slabs_raw[j][0]).area / 1e6
            ov = ia * min(rf_slabs_raw[i][1], rf_slabs_raw[j][1]) / 1000.0
            if ov > max_ov_m3:
                max_ov_m3 = ov
    assert max_ov_m3 <= 1e-6, f"Assertion 9 fail: {max_ov_m3}"

    rf_slabs = []
    for idx, (poly, thk, src, is_cant) in enumerate(rf_slabs_raw, 1):
        ext, holes = poly_to_pts(poly)
        cx, cy = poly.centroid.x, poly.centroid.y
        rf_slabs.append({
            "id": f"S3-RF-{idx:02d}",
            "wing": classify_wing(cx, cy),
            "ext": ext, "holes": holes,
            "thickness_mm": thk,
            "src": src,
            "is_cantilever": is_cant,
            "area_m2": round(poly.area / 1e6, 4),
        })

    # Oblique angle verification summary
    all_south_devs = list(south_angles)
    for f in footings:
        if f["wing"] == "south_oblique":
            all_south_devs.append(abs(f["rot_deg"] - ROT_SOUTH_DEG))
    for c in columns:
        if c["wing"] == "south_oblique":
            all_south_devs.append(abs(c["rot_deg"] - ROT_SOUTH_DEG))
    max_ang_dev = round(max(all_south_devs), 4) if all_south_devs else 0.0

    geom_out = {
        "rot_south_deg": ROT_SOUTH_DEG,
        "max_south_angle_dev_deg": max_ang_dev,
        "raft": {"ext": raft_pts, "area_m2": round(raft_area, 4), "thick_mm": 500.0},
        "footings": footings,
        "columns": columns,
        "pool_walls": pool_walls,
        "beams": beams,
        "roof_slabs": rf_slabs,
        "assert8_err_pct": a8_err_pct,
        "assert9_ov_m3": round(max_ov_m3, 9),
        "roof_main_area_m2": round(sum_area, 4),
        "roof_ref_area_m2": round(ref_area, 4),
    }
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(geom_out, f, ensure_ascii=False, indent=2)

    print(
        f"OK 3# extract: footings={len(footings)} cols={len(columns)} pool_walls={len(pool_walls)} "
        f"beams_1F={len(beams['1F'])} beams_RF={len(beams['RF'])} rf_slabs={len(rf_slabs)} "
        f"(main_area={sum_area:.2f}m2, A8={a8_err_pct:.4f}%, A9={max_ov_m3:.1e}, max_ang_dev={max_ang_dev:.4f}deg)"
    )


if __name__ == "__main__":
    main()
