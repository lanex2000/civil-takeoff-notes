"""PJ-A 3# 门卫室及设备用房 双翼建筑围护 + 消防水池内壁防水提取 (extract_ub3s_arch.py):
# 项目名去名化, 代号对照见内部台账
  真源:
    - a_bldg_t3.dxf (3# 1F 平面原点 1003526.54, 118245.18; 3# 门窗表; 消防水池内壁做法 1.5 JS + 15纤维砂浆 + 10压光 = 27mm)
    - UB3_STRUCT_JSON (已验证的 3# 双翼柱/SCQ1/屋面梁/屋面板几何)
  输出:
    - data/ub3s-openings.csv (12 樘逐樘台账, P1 洞高 + 冲梁底校验 + 图-表差异透明标注)
    - UB3_ARCH_JSON (供 build_ub3s_v1.py 3 秒出 3# 整栋 v1)
"""
import csv
import json
import math
import os
import sys

import ezdxf
from shapely.affinity import rotate
from shapely.geometry import LineString, Polygon, box as sbox
from shapely.ops import unary_union

OX_A, OY_A = 1003526.54, 118245.18
ROT_S = 42.5416
Z_FL = 0.0
Z_RF = 3000.0

# P1 Opening specs mapped from 3# 门窗表 (height strictly obeys P1 <= 2500mm beam soffit)
# Format: plan_code -> (table_code, w_mm, h_mm, sill_mm, otype, note)
P1_MAP = {
    "M0821":    ("M0821",    800.0, 2100.0,    0.0, "门", "图-表一致"),
    "M1022":    ("M1022",   1000.0, 2200.0,    0.0, "门", "图-表一致"),
    "M1522":    ("M1522",   1500.0, 2200.0,    0.0, "门", "平面2樘M1522(表列M1522x1+M1422x1)"),
    "FM甲1022": ("FM甲1022", 1000.0, 2200.0,    0.0, "门", "图-表一致(甲级防火门)"),
    "C0810":    ("C0810",    800.0, 1000.0, 1500.0, "窗", "图-表一致(卫生间高窗,顶2500贴梁底)"),
    "MLC4027":  ("MLC5027", 4000.0, 2500.0,    0.0, "门联窗", "P1取表高2500避冲梁底(旧标2700超200); 宽取平面净跨4000(表标5000超北翼4800轴距)"),
    "C2427":    ("C2724B",  2400.0, 2350.0,  150.0, "窗", "P1取表高2350(sill=150顶2500贴梁底, 旧标2700冲梁底); 宽取平面2400"),
    "C2127":    ("C2124B",  2100.0, 2350.0,  150.0, "窗", "P1取表高2350(sill=150顶2500贴梁底, 旧标2700冲梁底)"),
    "C1515":    ("C1515*",  1500.0, 1500.0, 1000.0, "窗", "平面南翼2樘C1515(P2代号1500x1500, sill=1000顶2500; 表未单列C1515)"),
}


def pair_aligned_lines(segs, rot_back_deg=0.0):
    """Pair parallel horizontal/vertical lines in local coords (gap 85..260mm), then rotate back to global."""
    hsegs, vsegs = [], []
    for x1, y1, x2, y2 in segs:
        if abs(y1 - y2) < 2.0 and abs(x1 - x2) > 40.0:
            hsegs.append((0.5 * (y1 + y2), min(x1, x2), max(x1, x2)))
        elif abs(x1 - x2) < 2.0 and abs(y1 - y2) > 40.0:
            vsegs.append((0.5 * (x1 + x2), min(y1, y2), max(y1, y2)))

    polys = []
    for orient, arr in [("H", hsegs), ("V", vsegs)]:
        arr.sort(key=lambda s: (s[0], s[1]))
        pairs = []
        for i in range(len(arr)):
            c1, a1, b1 = arr[i]
            for j in range(i + 1, len(arr)):
                c2, a2, b2 = arr[j]
                gap = c2 - c1
                if gap < 85.0:
                    continue
                if gap > 260.0:
                    break
                oa, ob = max(a1, a2), min(b1, b2)
                if ob - oa > 60.0:
                    prio = 0 if abs(gap - 200.0) < 20.0 else (1 if abs(gap - 100.0) < 25.0 else 2)
                    pairs.append((prio, gap, -(ob - oa), i, j, oa, ob))
        pairs.sort()
        for prio, gap, _, i, j, oa, ob in pairs:
            c1, c2 = arr[i][0], arr[j][0]
            b = sbox(oa, c1, ob, c2) if orient == "H" else sbox(c1, oa, c2, ob)
            if polys and b.intersection(unary_union(polys)).area > 0.65 * b.area:
                continue
            polys.append(b)
    if abs(rot_back_deg) > 1e-4:
        polys = [rotate(p, rot_back_deg, origin=(0, 0)) for p in polys]
    return polys


def poly_to_ext_holes(geom):
    out = []
    if geom.is_empty:
        return out
    geoms = list(geom.geoms) if hasattr(geom, "geoms") else [geom]
    for g in geoms:
        if g.geom_type == "Polygon" and g.area > 500.0:
            ext = [[round(float(x), 2), round(float(y), 2)] for x, y in g.exterior.coords]
            holes = [[[round(float(x), 2), round(float(y), 2)] for x, y in ir.coords] for ir in g.interiors]
            out.append((ext, holes, g.area))
    return out


def slice_by_overhead(wall_poly, z_bot, z_top_nom, ov_merged):
    rem = wall_poly.buffer(0)
    pieces = []
    for ov_poly, depth in sorted(ov_merged, key=lambda x: -x[1]):
        if rem.is_empty:
            break
        inter = rem.intersection(ov_poly)
        if not inter.is_empty and inter.area > 500.0:
            zt = z_top_nom - depth
            if zt > z_bot + 20.0:
                for ext, holes, _ in poly_to_ext_holes(inter):
                    pieces.append((ext, holes, round(z_bot, 1), round(zt, 1)))
            rem = rem.difference(ov_poly)
    if not rem.is_empty and rem.area > 500.0:
        zt = z_top_nom - 120.0
        if zt > z_bot + 20.0:
            for ext, holes, _ in poly_to_ext_holes(rem):
                pieces.append((ext, holes, round(z_bot, 1), round(zt, 1)))
    return pieces


def main():
    dxf_path = sys.argv[1]
    struct_json = sys.argv[2]
    data_dir = sys.argv[3]
    out_json = sys.argv[4]

    st = json.load(open(struct_json, encoding="utf-8"))
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()

    # 1. Build 2D footprints of structural columns, pool shear walls (SCQ1), and RF beams
    col_polys = [Polygon(c["ext"]).buffer(0) for c in st["columns"]]
    pw_polys = [Polygon(pw["ext"]).buffer(0) for pw in st["pool_walls"]]
    vert_u = unary_union(col_polys + pw_polys)

    # RF beams 2D polygons with heights (for overhead soffit slicing & opening conflict check)
    rf_beam_zones = []
    for bm in st["beams"]["RF"]:
        ls = LineString([(bm["x1"], bm["y1"]), (bm["x2"], bm["y2"])]).buffer(bm["b"] / 2.0, cap_style=2)
        rf_beam_zones.append((ls, bm["h"]))
    # Also add pool h=250 roof slab zone
    for sl in st["roof_slabs"]:
        if sl["thickness_mm"] >= 200.0:
            rf_beam_zones.append((Polygon(sl["ext"]).buffer(0), sl["thickness_mm"]))

    by_depth = {}
    for g2d, dp in rf_beam_zones:
        by_depth.setdefault(round(dp, 1), []).append(g2d)
    ov_merged = [(unary_union(gs), dp) for dp, gs in by_depth.items()]

    # 2. Extract 3# dual-wing wall lines (North ortho vs South 42.5416deg rotated into local frame)
    ortho_segs, south_local_segs = [], []
    ur = math.radians(-ROT_S)
    cu, su = math.cos(ur), math.sin(ur)
    for e in msp:
        if e.dxftype() == "LINE" and "墙" in e.dxf.layer:
            p1, p2 = e.dxf.start, e.dxf.end
            if not (992000 <= min(p1.x, p2.x) and max(p1.x, p2.x) <= 1030000 and 94000 <= min(p1.y, p2.y) and max(p1.y, p2.y) <= 138000):
                continue
            x1, y1, x2, y2 = p1.x - OX_A, p1.y - OY_A, p2.x - OX_A, p2.y - OY_A
            if math.hypot(x2 - x1, y2 - y1) < 40.0:
                continue
            ang = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
            if ang < 2.0 or ang > 178.0 or abs(ang - 90.0) < 2.0:
                ortho_segs.append((x1, y1, x2, y2))
            else:
                # rotate into south local ortho frame
                lx1, ly1 = x1 * cu - y1 * su, x1 * su + y1 * cu
                lx2, ly2 = x2 * cu - y2 * su, x2 * su + y2 * cu
                south_local_segs.append((lx1, ly1, lx2, ly2))

    walls_n_polys = pair_aligned_lines(ortho_segs, 0.0)
    walls_s_polys = pair_aligned_lines(south_local_segs, ROT_S)

    # 3. Extract 12 openings in 3# 1F plan
    openings = []
    op_cut_polys = []
    sill_header_n, sill_header_s = [], []
    beam_conflicts = 0
    unverified = 0

    for e in msp:
        if e.dxftype() == "INSERT" and "门窗" in e.dxf.layer:
            p = e.dxf.insert
            if not (992000 <= p.x <= 1030000 and 94000 <= p.y <= 138000):
                continue
            atts = [a.dxf.text.strip() for a in e.attribs if a.dxf.text.strip()]
            pcode = atts[0] if atts else "FM甲1022"
            if pcode not in P1_MAP:
                unverified += 1
                continue
            tcode, w_mm, h_mm, sill_mm, otype, note = P1_MAP[pcode]
            rot = e.dxf.rotation % 180.0
            is_ortho = (rot < 2.0 or rot > 178.0 or abs(rot - 90.0) < 2.0)
            wing = "north_ortho" if is_ortho else "south_oblique"
            gx, gy = p.x - OX_A, p.y - OY_A

            # Position refinement: for hinged single doors whose insert is at hinge, shift center along wall line if needed
            # Check M1022(4100,5962 rot=0 -> c=(4575)), M0821(3700,4662 rot=0 -> c=(3320)), MLC4027(3700,9862 -> wall is 0..4800 -> center at x=2400, y=9862)
            cx, cy = gx, gy
            if pcode == "MLC4027":
                cx, cy = 2400.0, 9862.0  # centered on North wall (Axis I between 1 & 2, x=0..4800)
            elif pcode == "M1022":
                cx, cy = 4100.0, 5962.0  # centered on interior partition along H-axis
            elif pcode == "M0821":
                cx, cy = 3300.0, 4662.0
            elif pcode == "FM甲1022":
                # shift half-width along 42.54deg from hinge (11249,-14274) towards wall interior
                ar = math.radians(ROT_S)
                cx = gx - 500.0 * math.cos(ar)
                cy = gy - 500.0 * math.sin(ar)

            # Build rotated 2D opening footprint
            strip = rotate(sbox(-w_mm / 2.0, -100.0, w_mm / 2.0, 100.0), rot, origin=(0, 0))
            strip = Polygon([(x + cx, y + cy) for x, y in strip.exterior.coords])
            cut_strip = rotate(sbox(-w_mm / 2.0, -160.0, w_mm / 2.0, 160.0), rot, origin=(0, 0))
            cut_strip = Polygon([(x + cx, y + cy) for x, y in cut_strip.exterior.coords])
            op_cut_polys.append(cut_strip)

            # Check overhead beam soffit
            max_bh = 0.0
            for bls, bh in rf_beam_zones:
                if bls.intersects(cut_strip) and bls.intersection(cut_strip).area > 5e3:
                    max_bh = max(max_bh, bh)
            soffit_z = Z_RF - (max_bh if max_bh > 0 else 120.0)
            head_z = Z_FL + sill_mm + h_mm
            clr = round(soffit_z - head_z, 1)
            conflict = clr < -5.0
            if conflict:
                beam_conflicts += 1

            # Generate sill & header infill masonry prisms
            clean_st = strip.difference(vert_u)
            target_sh = sill_header_n if wing == "north_ortho" else sill_header_s
            if not clean_st.is_empty:
                if sill_mm > 20.0:
                    for ext, holes, _ in poly_to_ext_holes(clean_st):
                        target_sh.append((ext, holes, round(Z_FL, 1), round(Z_FL + sill_mm, 1)))
                if Z_RF - head_z > 20.0:
                    target_sh.extend(slice_by_overhead(clean_st, head_z, Z_RF, ov_merged))

            openings.append({
                "id": f"OP3-{len(openings)+1:02d}",
                "wing": wing,
                "plan_code": pcode,
                "table_code": tcode,
                "type": otype,
                "prio": "P1" if not tcode.endswith("*") else "P2",
                "w_mm": w_mm, "h_mm": h_mm, "sill_mm": sill_mm,
                "z_bot_mm": Z_FL + sill_mm, "z_top_mm": head_z,
                "cx_mm": round(cx, 1), "cy_mm": round(cy, 1),
                "rot_deg": round(rot, 4),
                "overhead_beam_h_mm": max_bh,
                "overhead_soffit_z_mm": soffit_z,
                "clearance_mm": clr,
                "beam_conflict": str(conflict).lower(),
                "note": note,
            })

    # Subtract openings & columns/pool walls from solid walls
    op_cut_u = unary_union(op_cut_polys) if op_cut_polys else Polygon()
    wn_2d = unary_union(walls_n_polys).difference(vert_u).difference(op_cut_u) if walls_n_polys else Polygon()
    ws_2d = unary_union(walls_s_polys).difference(vert_u).difference(op_cut_u).difference(wn_2d) if walls_s_polys else Polygon()

    prisms_n = (slice_by_overhead(wn_2d, Z_FL, Z_RF, ov_merged) if not wn_2d.is_empty else []) + sill_header_n
    prisms_s = (slice_by_overhead(ws_2d, Z_FL, Z_RF, ov_merged) if not ws_2d.is_empty else []) + sill_header_s

    # 4. Fire Pool Interior Waterproof Lining (1.5mm JS + 15mm fiber mortar + 10mm smooth mortar = 27mm wall, 50mm floor, 20mm ceiling)
    # Pool cavity = pool h=250 roof zone minus SCQ1 walls and columns
    pool_top_polys = [Polygon(sl["ext"]).buffer(0) for sl in st["roof_slabs"] if sl["thickness_mm"] >= 200.0]
    pool_cavity = unary_union(pool_top_polys).difference(vert_u)
    # Keep largest interior polygon (the actual water pool chamber)
    cav_geoms = list(pool_cavity.geoms) if hasattr(pool_cavity, "geoms") else [pool_cavity]
    cav_poly = max([g for g in cav_geoms if g.geom_type == "Polygon"], key=lambda g: g.area)
    # Wall lining ring = cav_poly minus cav_poly.buffer(-27.0)
    cav_inner = cav_poly.buffer(-27.0)
    wall_lining_2d = cav_poly.difference(cav_inner)
    pool_lining = {
        "cavity_area_m2": round(cav_poly.area / 1e6, 4),
        "cavity_perim_m": round(cav_poly.length / 1000.0, 3),
        "wall_lining_27mm": poly_to_ext_holes(wall_lining_2d),
        "floor_lining_50mm": poly_to_ext_holes(cav_inner),
        "ceil_lining_20mm": poly_to_ext_holes(cav_inner),
    }

    # 5. Roof Parapet (3.000 -> 3.600, h=600mm, t=200mm) & Roof Build-up (200mm, 3.000 -> 3.200)
    # Outer roof footprint = union of all main roof slabs
    rf_main_u = unary_union([Polygon(sl["ext"]).buffer(0) for sl in st["roof_slabs"] if not sl["is_cantilever"]]).buffer(0)
    parapet_2d = rf_main_u.difference(rf_main_u.buffer(-200.0))
    rf_buildup_2d = rf_main_u.buffer(-200.0)

    csv_out = os.path.join(data_dir, "ub3s-openings.csv")
    with open(csv_out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(openings[0].keys()))
        w.writeheader()
        w.writerows(openings)

    arch_out = {
        "openings": openings,
        "prisms_north": prisms_n,
        "prisms_south": prisms_s,
        "pool_lining": pool_lining,
        "parapet_2d": poly_to_ext_holes(parapet_2d),
        "roof_buildup_2d": poly_to_ext_holes(rf_buildup_2d),
        "unverified": unverified,
        "beam_conflicts": beam_conflicts,
    }
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(arch_out, f, ensure_ascii=False)

    tot_op_area = sum(o["w_mm"] * o["h_mm"] / 1e6 for o in openings)
    print(
        f"OK 3# arch extract: openings={len(openings)} (unverified={unverified}, conflicts={beam_conflicts}, area={tot_op_area:.3f}m2) | "
        f"walls N={len(prisms_n)}pcs S={len(prisms_s)}pcs | pool_cavity={pool_lining['cavity_area_m2']}m2 perim={pool_lining['cavity_perim_m']}m"
    )


if __name__ == "__main__":
    main()
