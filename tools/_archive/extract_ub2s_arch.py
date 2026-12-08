"""PJ-A 2# 综合楼建筑围护提取与 Z 向冲梁底校验 (extract_ub2s_arch.py):
# 项目名去名化, 代号对照见内部台账
  真源:
    - a_bldg_t3.dxf (PROXY=0, 2# 1F~RF 6 张建筑平面图 + 门窗表 + 1:50 大样图实测窗台高)
    - data/openings.csv (2# 18 型 140 樘主表, P1 优先级)
    - data/ub-grid-2s.csv (建施 6 层锁原点, 误差 0.00mm; 全局 Y = rel_y + 3700.0)
    - data/beam-volume-2s.csv + beam-centerline-2s.csv (逐樘校验洞顶是否冲撞上方框架梁底)
  输出:
    - data/ub2s-openings.csv (141 樘逐樘台账与冲梁底校验)
    - ARCH_GEOM_JSON (供 FreeCAD 建 2# 整栋 v1 围护)
"""
import csv
import json
import math
import os
import sys
from collections import Counter

import ezdxf
from shapely.geometry import LineString, Polygon, box as sbox
from shapely.ops import unary_union

# 2# Arch plan Y-bands in a_bldg_t3.dxf: (floor, y0, y1, ox, oy, z_floor_mm, z_top_mm, beam_block_above, beam_y_shift)
ARCH_BANDS = [
    ("1F", 110000, 145000, 669538.64, 123863.42, 0.0, 4450.0, "4", 0.0),
    ("2F", 68000, 102000, 669538.64, 81863.42, 4450.0, 8050.0, "6", 3700.0),
    ("3F", 26000, 60000, 669538.64, 39863.42, 8050.0, 11650.0, "8", 3700.0),
    ("4F", -16000, 18000, 669538.64, -2136.58, 11650.0, 15250.0, "8", 3700.0),
    ("5F", -58000, -24000, 669538.64, -44136.58, 15250.0, 18850.0, "10", 3700.0),
    ("RF", -104000, -70000, 669538.64, -90050.15, 18850.0, 22150.0, "12", 0.0),
]

# P1 measured sill heights (mm) from 1:50 detail drawings in a_bldg_t3.dxf
SILL_P1 = {
    "M0821": 0.0, "M1022": 0.0, "M1122": 0.0, "M1522": 0.0,
    "FM乙1522": 0.0, "FM丙0920": 0.0, "MLC8038B": 0.0,
    "C5138B": 0.0, "C8038B": 0.0,
    "C1515": 1200.0, "C2115": 1200.0, "C3215A": 1200.0,
    "C1526B": 300.0,
    "C0820B": 900.0, "C3620B": 900.0, "C2420C": 900.0, "C3220C": 900.0, "C43220B": 900.0,
}

BEAM_SHEET_NAME = {"2": "S_1F_Beam", "4": "S_2F_Beam", "6": "S_3F_Beam", "8": "S_4_5F_Beam", "10": "S_RF_Beam"}


def pair_wall_lines(hsegs, vsegs):
    """Pair parallel wall boundary lines (gap 90..260mm) into wall rectangles (x0, y0, x1, y1, thk)."""
    rects = []
    # Horizontal walls: pair lines with same y-gap in [90, 260] (prefer 200 then 100/120)
    for orientation, segs in [("H", hsegs), ("V", vsegs)]:
        # Sort by primary coord
        segs = sorted(segs, key=lambda s: (s[0], s[1]))
        used_intervals = [list() for _ in range(len(segs))]
        # Candidate pairs sorted by gap preference (closest to 200, then 100/120, then small gap)
        pairs = []
        for i in range(len(segs)):
            c1, a1, b1 = segs[i]
            for j in range(i + 1, len(segs)):
                c2, a2, b2 = segs[j]
                gap = c2 - c1
                if gap < 85.0:
                    continue
                if gap > 260.0:
                    break
                ov_a = max(a1, a2)
                ov_b = min(b1, b2)
                if ov_b - ov_a > 60.0:
                    prio = 0 if abs(gap - 200.0) < 15.0 else (1 if abs(gap - 100.0) < 25.0 else 2)
                    pairs.append((prio, gap, -(ov_b - ov_a), i, j, ov_a, ov_b))
        pairs.sort()
        polys = []
        for prio, gap, _, i, j, oa, ob in pairs:
            c1, c2 = segs[i][0], segs[j][0]
            if orientation == "H":
                b = sbox(oa, c1, ob, c2)
            else:
                b = sbox(c1, oa, c2, ob)
            # Avoid duplicating already-covered area
            if polys:
                u = unary_union(polys)
                if b.intersection(u).area > 0.65 * b.area:
                    continue
            polys.append(b)
            rects.append((round(b.bounds[0], 1), round(b.bounds[1], 1),
                          round(b.bounds[2], 1), round(b.bounds[3], 1), round(gap, 0), orientation))
    return rects


def load_beams_global(data_dir):
    """Return {block: [(sbox_2d, z_soffit_offset_from_floor_top_mm, h_mm)]} in global 2# coords."""
    sheet_origins = {}
    with open(os.path.join(data_dir, "ub-grid-2s.csv"), encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["source_file"] == "s2_t3.dxf":
                sheet_origins[r["sheet"]] = (float(r["origin_x"]), float(r["origin_y"]))
    cl = list(csv.DictReader(open(os.path.join(data_dir, "beam-centerline-2s.csv"), encoding="utf-8")))
    lsm = list(csv.DictReader(open(os.path.join(data_dir, "line-sheet-map-2s.csv"), encoding="utf-8")))
    bv = list(csv.DictReader(open(os.path.join(data_dir, "beam-volume-2s.csv"), encoding="utf-8")))
    cl_by_b = {}
    for r in lsm:
        cl_by_b.setdefault(r["block"], []).append(cl[int(r["line_id"])])
    out = {}
    raw12 = []
    for r in bv:
        blk = r["block"]
        bx1, by1, bL = float(r["x1"]), float(r["y1"]), float(r["length"])
        b_mm, h_mm = float(r["b"]), float(r["h"])
        for c in cl_by_b.get(blk, []):
            if abs(float(c["x1"]) - bx1) + abs(float(c["y1"]) - by1) < 5.0 and abs(float(c["length"]) - bL) < 5.0:
                x1, y1, x2, y2 = float(c["x1"]), float(c["y1"]), float(c["x2"]), float(c["y2"])
                if blk == "12":
                    raw12.append((x1, y1, x2, y2, b_mm, h_mm))
                else:
                    ox, oy = sheet_origins[BEAM_SHEET_NAME[blk]]
                    ysh = 0.0 if blk in ("2", "4") else 3700.0
                    gx1, gy1 = x1 - ox, y1 - oy + ysh
                    gx2, gy2 = x2 - ox, y2 - oy + ysh
                    ls = LineString([(gx1, gy1), (gx2, gy2)]).buffer(b_mm / 2.0, cap_style=2)
                    out.setdefault(blk, []).append((ls, h_mm))
                break
    if raw12:
        xs = [p[0] for p in raw12] + [p[2] for p in raw12]
        ys = [p[1] for p in raw12] + [p[3] for p in raw12]
        dx = 22500.0 - 0.5 * (min(xs) + max(xs))
        dy = 9550.0 - 0.5 * (min(ys) + max(ys))
        for x1, y1, x2, y2, b_mm, h_mm in raw12:
            ls = LineString([(x1 + dx, y1 + dy), (x2 + dx, y2 + dy)]).buffer(b_mm / 2.0, cap_style=2)
            out.setdefault("12", []).append((ls, h_mm))
    return out


def main():
    dxf_path = sys.argv[1]
    data_dir = sys.argv[2]
    geom_json_out = sys.argv[3]

    # Load P1 schedule from openings.csv
    sched = {}
    for r in csv.DictReader(open(os.path.join(data_dir, "openings.csv"), encoding="utf-8")):
        if r["tower"] == "2#综合楼":
            sched[r["code"]] = {
                "w": float(r["width_mm"]),
                "h": float(r["height_mm"]),
                "count": int(r["count"]),
                "type": r["type"],
                "sill": SILL_P1[r["code"]],
            }

    beams_global = load_beams_global(data_dir)
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()

    # Collect per-floor entities in one pass
    floor_walls_h = {b[0]: [] for b in ARCH_BANDS}
    floor_walls_v = {b[0]: [] for b in ARCH_BANDS}
    floor_fm_txts = {b[0]: [] for b in ARCH_BANDS}
    floor_inserts = {b[0]: [] for b in ARCH_BANDS}

    for e in msp:
        t = e.dxftype()
        lay = e.dxf.layer
        if t == "LINE" and lay == "A_墙体-砖墙":
            p1, p2 = e.dxf.start, e.dxf.end
            if not (662000 <= min(p1.x, p2.x) and max(p1.x, p2.x) <= 724000):
                continue
            for fl, y0, y1, ox, oy, *_ in ARCH_BANDS:
                if y0 <= min(p1.y, p2.y) and max(p1.y, p2.y) <= y1:
                    gx1, gy1 = p1.x - ox, p1.y - oy + 3700.0
                    gx2, gy2 = p2.x - ox, p2.y - oy + 3700.0
                    if abs(gy1 - gy2) < 1.5 and abs(gx1 - gx2) > 40:
                        floor_walls_h[fl].append((0.5 * (gy1 + gy2), min(gx1, gx2), max(gx1, gx2)))
                    elif abs(gx1 - gx2) < 1.5 and abs(gy1 - gy2) > 40:
                        floor_walls_v[fl].append((0.5 * (gx1 + gx2), min(gy1, gy2), max(gy1, gy2)))
                    break
        elif t == "TEXT" and lay == "A_门窗-编号-防火":
            p = e.dxf.insert
            if 662000 <= p.x <= 724000:
                for fl, y0, y1, ox, oy, *_ in ARCH_BANDS:
                    if y0 <= p.y <= y1:
                        floor_fm_txts[fl].append((p.x - ox, p.y - oy + 3700.0, e.dxf.text.strip()))
                        break
        elif t == "INSERT" and "门窗" in lay:
            p = e.dxf.insert
            if 662000 <= p.x <= 724000:
                for fl, y0, y1, ox, oy, *_ in ARCH_BANDS:
                    if y0 <= p.y <= y1:
                        floor_inserts[fl].append((e, p.x - ox, p.y - oy + 3700.0))
                        break

    # Load 20 main columns + 4 penthouse columns 2D footprints for exact wall-column subtraction
    col_polys_by_floor = {}
    found_rows = list(csv.DictReader(open(os.path.join(data_dir, "foundation-2s-caps-piles.csv"), encoding="utf-8")))
    main_cols_1f = []
    main_cols_up = []
    ph_cols = []
    for r in found_rows:
        cx, cy = float(r["rel_x_mm"]), float(r["rel_y_mm"])
        cw, ch = float(r["col_w_mm"]), float(r["col_h_mm"])
        cb = sbox(cx - cw / 2.0, cy - ch / 2.0, cx + cw / 2.0, cy + ch / 2.0)
        main_cols_1f.append(cb)
        if cy >= 500.0:
            main_cols_up.append(cb)
        if 17000 <= cx <= 28000 and 5000 <= cy <= 14000:
            ph_cols.append(sbox(cx - 200.0, cy - 200.0, cx + 200.0, cy + 200.0))
    col_u_1f = unary_union(main_cols_1f)
    col_u_up = unary_union(main_cols_up)
    col_u_ph = unary_union(ph_cols)

    # Load slab drop offsets per block from SLAB_GEOM_JSON if available (to respect drop-slab soffits)
    slab_drop_by_blk = {}
    slab_json = os.environ.get("SLAB_GEOM_JSON", "")
    if slab_json and os.path.exists(slab_json):
        sg_all = json.load(open(slab_json, encoding="utf-8"))
        # map sheet origins for slabs
        s_orig = {}
        for r in csv.DictReader(open(os.path.join(data_dir, "ub-grid-2s.csv"), encoding="utf-8")):
            if r["source_file"] == "s2_t3.dxf":
                s_orig[r["sheet"]] = (float(r["origin_x"]), float(r["origin_y"]))
        sname_map = {"3": ("S_2F_Slab", 0.0), "5": ("S_3F_Slab", 3700.0), "7": ("S_4_5F_Slab", 3700.0), "9": ("S_RF_Slab", 3700.0)}
        for blk, (sn, ysh) in sname_map.items():
            ox_s, oy_s = s_orig[sn]
            drops = []
            for pc in sg_all[blk]["pieces"]:
                thk = float(pc["thickness_mm"])
                off = float(pc["top_offset_mm"])
                drop_depth = thk - off  # distance below nominal floor z_top
                if drop_depth > 125.0:
                    pts = [(p[0] - ox_s, p[1] - oy_s + ysh) for p in pc["ext"]]
                    p2d = Polygon(pts).buffer(0)
                    if not p2d.is_empty:
                        drops.append((p2d, drop_depth))
            slab_drop_by_blk[blk] = drops

    slab_blk_above = {"1F": "3", "2F": "5", "3F": "7", "4F": "7", "5F": "9", "RF": "11"}

    def poly_to_ext_holes(geom):
        out_p = []
        if geom.is_empty:
            return out_p
        geoms = list(geom.geoms) if hasattr(geom, "geoms") else [geom]
        for g in geoms:
            if g.geom_type == "Polygon" and g.area > 500.0:
                ext = [[round(float(x), 2), round(float(y), 2)] for x, y in g.exterior.coords]
                holes = [[[round(float(x), 2), round(float(y), 2)] for x, y in ir.coords] for ir in g.interiors]
                out_p.append((ext, holes, g.area))
        return out_p

    def slice_wall_by_overhead(wall_poly, z_bot, z_top_nom, overhead_list):
        """Split a 2D wall polygon by overhead soffit depths (deepest first), returning [(ext, holes, z_bot, z_top)]."""
        rem = wall_poly.buffer(0)
        pieces = []
        # Sort overhead zones by depth descending (deepest beam/drop-slab first)
        for ov_poly, depth in sorted(overhead_list, key=lambda x: -x[1]):
            if rem.is_empty:
                break
            inter = rem.intersection(ov_poly)
            if not inter.is_empty and inter.area > 500.0:
                zt = z_top_nom - depth
                if zt > z_bot + 20.0:
                    for ext, holes, _ in poly_to_ext_holes(inter):
                        pieces.append((ext, holes, round(z_bot, 1), round(zt, 1)))
                rem = rem.difference(ov_poly)
        # Remaining wall stops at nominal slab soffit (z_top_nom - 120.0)
        if not rem.is_empty and rem.area > 500.0:
            zt = z_top_nom - 120.0
            if zt > z_bot + 20.0:
                for ext, holes, _ in poly_to_ext_holes(rem):
                    pieces.append((ext, holes, round(z_bot, 1), round(zt, 1)))
        return pieces

    opening_rows = []
    geom_out = {"floors": {}}
    tot_open_cnt = 0
    unverified_cnt = 0
    beam_conflict_cnt = 0
    code_counter = Counter()

    for fl, y0, y1, ox, oy, z_fl, z_top, b_blk, _ in ARCH_BANDS:
        # 1. Walls
        w_rects = pair_wall_lines(floor_walls_h[fl], floor_walls_v[fl])
        # 2. Openings
        fm_txts = floor_fm_txts[fl]
        fl_ops = []
        for e, gx, gy in floor_inserts[fl]:
            code = ""
            for a in e.attribs:
                if a.dxf.text.strip():
                    code = a.dxf.text.strip()
                    break
            if not code and e.dxf.layer == "A_门窗-防火":
                cands = [(math.hypot(tx - gx, ty - gy), txt) for tx, ty, txt in fm_txts if txt in ("1522", "0920")]
                if cands:
                    cands.sort()
                    code = "FM乙1522" if cands[0][1] == "1522" else "FM丙0920"
            if not code:
                continue
            if code not in sched:
                unverified_cnt += 1
                continue

            sp = sched[code]
            w_mm, h_mm, sill_mm, otype = sp["w"], sp["h"], sp["sill"], sp["type"]
            rot = e.dxf.rotation % 180.0
            orient = "H" if (rot < 45.0 or rot > 135.0) else "V"

            xs, ys = [], []
            for ve in e.virtual_entities():
                if ve.dxftype() == "LINE":
                    xs += [ve.dxf.start.x - ox, ve.dxf.end.x - ox]
                    ys += [ve.dxf.start.y - oy + 3700.0, ve.dxf.end.y - oy + 3700.0]
            cx, cy = gx, gy
            if xs and ys:
                if otype == "窗" or code == "MLC8038B":
                    cx = 0.5 * (min(xs) + max(xs))
                    cy = 0.5 * (min(ys) + max(ys))
                else:
                    if orient == "H":
                        cx = 0.5 * (min(xs) + max(xs))
                    else:
                        cy = 0.5 * (min(ys) + max(ys))

            if orient == "H":
                op_box = sbox(cx - w_mm / 2.0, cy - 130.0, cx + w_mm / 2.0, cy + 130.0)
            else:
                op_box = sbox(cx - 130.0, cy - w_mm / 2.0, cx + 130.0, cy + w_mm / 2.0)

            max_beam_h = 0.0
            for bls, bh in beams_global.get(b_blk, []):
                if bls.intersects(op_box) and bls.intersection(op_box).area > 1e4:
                    if bh > max_beam_h:
                        max_beam_h = bh
            overhead_soffit_z = z_top - (max_beam_h if max_beam_h > 0 else 120.0)
            head_z = z_fl + sill_mm + h_mm
            clearance = round(overhead_soffit_z - head_z, 1)
            is_conflict = clearance < -5.0
            if is_conflict:
                beam_conflict_cnt += 1

            tot_open_cnt += 1
            code_counter[code] += 1
            op_rec = {
                "id": f"OP2-{tot_open_cnt:03d}",
                "floor": fl,
                "code": code,
                "type": otype,
                "prio": "P1",
                "w_mm": w_mm,
                "h_mm": h_mm,
                "sill_mm": sill_mm,
                "z_bot_mm": z_fl + sill_mm,
                "z_top_mm": head_z,
                "cx_mm": round(cx, 1),
                "cy_mm": round(cy, 1),
                "orient": orient,
                "overhead_beam_h_mm": max_beam_h,
                "overhead_soffit_z_mm": overhead_soffit_z,
                "clearance_mm": clearance,
                "beam_conflict": str(is_conflict).lower(),
            }
            opening_rows.append(op_rec)
            fl_ops.append(op_rec)

        # 3. Pre-compute non-overlapping 3D masonry wall prisms in Shapely (zero OCCT multiFuse lag!)
        col_u = col_u_1f if fl == "1F" else (col_u_ph if fl == "RF" else col_u_up)
        ov_zones = list(beams_global.get(b_blk, [])) + list(slab_drop_by_blk.get(slab_blk_above[fl], []))
        # Group overhead zones by rounded depth for fast union
        by_depth = {}
        for g2d, dp in ov_zones:
            by_depth.setdefault(round(dp, 1), []).append(g2d)
        ov_merged = [(unary_union(gs), dp) for dp, gs in by_depth.items()]

        raw_w_polys = [sbox(x0, y0, x1, y1) for x0, y0, x1, y1, thk, _ in w_rects]
        wall_2d = unary_union(raw_w_polys).difference(col_u) if raw_w_polys else Polygon()

        # Subtract opening 2D strips from full-height wall, and create exact sill/header wall pieces
        op_strips = []
        sill_header_prisms = []
        for op in fl_ops:
            cx, cy, w_mm, h_mm, sill_mm = op["cx_mm"], op["cy_mm"], op["w_mm"], op["h_mm"], op["sill_mm"]
            if op["orient"] == "H":
                op_strip = sbox(cx - w_mm / 2.0, cy - 100.0, cx + w_mm / 2.0, cy + 100.0)
                op_cut_strip = sbox(cx - w_mm / 2.0, cy - 150.0, cx + w_mm / 2.0, cy + 150.0)
            else:
                op_strip = sbox(cx - 100.0, cy - w_mm / 2.0, cx + 100.0, cy + w_mm / 2.0)
                op_cut_strip = sbox(cx - 150.0, cy - w_mm / 2.0, cx + 150.0, cy + w_mm / 2.0)
            op_strips.append(op_cut_strip)
            clean_strip = op_strip.difference(col_u)
            if clean_strip.is_empty:
                continue
            if sill_mm > 20.0:
                for ext, holes, _ in poly_to_ext_holes(clean_strip):
                    sill_header_prisms.append((ext, holes, round(z_fl, 1), round(z_fl + sill_mm, 1)))
            head_z = z_fl + sill_mm + h_mm
            if z_top - head_z > 20.0:
                sill_header_prisms.extend(slice_wall_by_overhead(clean_strip, head_z, z_top, ov_merged))

        if op_strips and not wall_2d.is_empty:
            wall_2d = wall_2d.difference(unary_union(op_strips))

        full_wall_prisms = slice_wall_by_overhead(wall_2d, z_fl, z_top, ov_merged) if not wall_2d.is_empty else []
        all_wall_prisms = full_wall_prisms + sill_header_prisms

        geom_out["floors"][fl] = {
            "z_floor_mm": z_fl,
            "z_top_mm": z_top,
            "walls": w_rects,
            "wall_prisms": all_wall_prisms,
            "openings": fl_ops,
        }

    # Write CSV
    csv_out = os.path.join(data_dir, "ub2s-openings.csv")
    with open(csv_out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(opening_rows[0].keys()))
        w.writeheader()
        w.writerows(opening_rows)

    with open(geom_json_out, "w", encoding="utf-8") as f:
        json.dump(geom_out, f, ensure_ascii=False)

    # Summary print
    print(f"=== 2# Arch Extraction Done: total_openings={tot_open_cnt} (sched=140), unverified={unverified_cnt}, beam_conflicts={beam_conflict_cnt} ===")
    for fl, fd in geom_out["floors"].items():
        wlen = sum((max(w[2]-w[0], w[3]-w[1]))/1000.0 for w in fd["walls"])
        print(f"  {fl}: wall_segs={len(fd['walls']):3d} (len={wlen:6.1f}m) | openings={len(fd['openings']):2d}")
    # Check code reconciliation
    diffs = [(c, sched[c]["count"], code_counter[c]) for c in sorted(sched) if sched[c]["count"] != code_counter[c]]
    print("  Schedule diffs:", diffs)
    if beam_conflict_cnt > 0:
        print("  Beam conflicts:")
        for r in opening_rows:
            if r["beam_conflict"] == "true":
                print("   ", r["id"], r["floor"], r["code"], f"head={r['z_top_mm']} soffit={r['overhead_soffit_z_mm']} clr={r['clearance_mm']}")


if __name__ == "__main__":
    main()
