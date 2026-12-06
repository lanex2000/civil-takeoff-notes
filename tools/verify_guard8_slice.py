"""8# 门卫室 2D 切片回叠验证 (Assertion 6):
将 FreeCAD 3D 模型的 2D 水平切片回叠到实测 DXF:
  1. z=+1200mm (柱+砌体墙+幕墙) 回叠到 g8_exp.dxf 首层平面 (A-Wall/A-Cols/A-Curt)
  2. z=-350mm (一层框架梁 6 根) 回叠到 zd_struct.dxf 一层结构平面 (BEAM/BEAM_CON)
  3. z=+3750mm/+4050mm (屋面框架梁 6 根) 回叠到 zd_struct.dxf 屋面梁平法图 (BEAM/BEAM_CON)
输出命中率、最大/P95 边界偏差 (mm)、门洞 M1224 净空核验。
"""
import json
import math
import os
import sys

import ezdxf
from shapely.geometry import LineString, Point
from shapely.ops import unary_union


def _extract_entity_segs(e, layers, xmin, xmax, ymin, ymax, ox, oy, out_segs, parent_layer=None):
    t = e.dxftype()
    lay = e.dxf.layer
    if lay == "0" and parent_layer:
        lay = parent_layer
    if t == "INSERT":
        p = e.dxf.insert
        if xmin - 5000 <= p.x <= xmax + 5000 and ymin - 5000 <= p.y <= ymax + 5000:
            for ve in e.virtual_entities():
                _extract_entity_segs(ve, layers, xmin, xmax, ymin, ymax, ox, oy, out_segs, parent_layer=lay)
        return
    if lay not in layers:
        return
    if t == "LINE":
        p1, p2 = e.dxf.start, e.dxf.end
        if xmin <= min(p1.x, p2.x) and max(p1.x, p2.x) <= xmax and ymin <= min(p1.y, p2.y) and max(p1.y, p2.y) <= ymax:
            ls = LineString([(p1.x - ox, p1.y - oy), (p2.x - ox, p2.y - oy)])
            if ls.length > 1.0:
                out_segs.append(ls)
    elif t == "LWPOLYLINE":
        pts = [(p[0], p[1]) for p in e.get_points()]
        if not pts:
            return
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if xmin <= min(xs) and max(xs) <= xmax and ymin <= min(ys) and max(ys) <= ymax:
            if e.closed and len(pts) > 2:
                pts.append(pts[0])
            for a, b in zip(pts, pts[1:]):
                ls = LineString([(a[0] - ox, a[1] - oy), (b[0] - ox, b[1] - oy)])
                if ls.length > 1.0:
                    out_segs.append(ls)


def load_dxf_segments(dxf_path, layers, xmin, xmax, ymin, ymax, ox, oy):
    doc = ezdxf.readfile(dxf_path)
    segs = []
    for e in doc.modelspace():
        _extract_entity_segs(e, layers, xmin, xmax, ymin, ymax, ox, oy, segs)
    return segs


def eval_overlay(model_segs, dxf_segs, tol_mm=5.0, sample_step=200.0):
    ref_union = unary_union(dxf_segs)
    dists = []
    hit_len = 0.0
    tot_len = 0.0
    for s in model_segs:
        ls = LineString([(s["x1"], s["y1"]), (s["x2"], s["y2"])])
        L = ls.length
        if L < 5.0:
            continue
        n = max(2, int(math.ceil(L / sample_step)) + 1)
        seg_dists = []
        for i in range(n):
            pt = ls.interpolate(i / (n - 1), normalized=True)
            seg_dists.append(ref_union.distance(pt))
        avg_d = sum(seg_dists) / len(seg_dists)
        dists.extend(seg_dists)
        tot_len += L
        if max(seg_dists) <= tol_mm:
            hit_len += L
    dists.sort()
    n_pts = len(dists)
    max_d = dists[-1] if dists else 9999.0
    p95_d = dists[int(0.95 * (n_pts - 1))] if dists else 9999.0
    med_d = dists[n_pts // 2] if dists else 9999.0
    hit_pts = sum(1 for d in dists if d <= tol_mm)
    return {
        "n_segs": len(model_segs),
        "n_pts": n_pts,
        "tot_len_m": round(tot_len / 1000.0, 3),
        "pt_hit_rate": round(100.0 * hit_pts / max(1, n_pts), 2),
        "len_hit_rate": round(100.0 * hit_len / max(1e-6, tot_len), 2),
        "med_mm": round(med_d, 3),
        "p95_mm": round(p95_d, 3),
        "max_mm": round(max_d, 3),
    }


def main():
    slice_json = sys.argv[1]
    g8_exp_dxf = sys.argv[2]
    zd_struct_dxf = sys.argv[3]
    out_txt = sys.argv[4] if len(sys.argv) > 4 else ""

    sdata = json.load(open(slice_json, encoding="utf-8"))

    # 1. z=+1200mm arch overlay vs g8_exp.dxf
    ox_a, oy_a = 668399.6, 151032.3
    arch_ref = load_dxf_segments(
        g8_exp_dxf, {"A-Wall", "A-Cols", "A-Curt", "A-Wind"},
        ox_a - 2000, ox_a + 12000, oy_a - 1000, oy_a + 6000, ox_a, oy_a
    )
    # Exclude internal cut-seam shared edges inside wall-col junctions? Keep ALL boundary edges of z1200_arch
    # Separate columns vs walls+curtain for diagnostic clarity
    col_segs = [s for s in sdata["z1200_arch"] if s["obj"].startswith("Col")]
    wall_segs = [s for s in sdata["z1200_arch"] if s["obj"].startswith("Wall")]
    curt_segs = [s for s in sdata["z1200_arch"] if s["obj"].startswith("Curtain")]

    r_col = eval_overlay(col_segs, arch_ref, tol_mm=2.0)
    r_wall = eval_overlay(wall_segs, arch_ref, tol_mm=2.0)
    r_curt = eval_overlay(curt_segs, arch_ref, tol_mm=2.0)
    r_arch_all = eval_overlay(sdata["z1200_arch"], arch_ref, tol_mm=2.0)

    # Door M1224 gap check in z1200 WallS: no WallS segment should cover x in (7005..8195) on y in (-100..100)
    door_intrusion = 0
    for s in wall_segs:
        if s["obj"] == "WallS":
            mx = 0.5 * (s["x1"] + s["x2"])
            if 7005.0 < mx < 8195.0:
                door_intrusion += 1

    # 2. 1F beams z=-350mm vs zd_struct.dxf 1F plan
    b1f_ref = load_dxf_segments(
        zd_struct_dxf, {"BEAM", "BEAM_CON", "COLU"},
        62000, 86000, 16000, 32000, 69326.1, 23336.4
    )
    r_b1f = eval_overlay(sdata["zm350_beam1f"], b1f_ref, tol_mm=2.0)

    # 3. Roof beams z=+3750mm & +4050mm vs zd_struct.dxf Roof plan
    brf_ref = load_dxf_segments(
        zd_struct_dxf, {"BEAM", "BEAM_CON", "COLU"},
        36000, 60000, -9000, 8000, 43041.6, -1538.4
    )
    r_brf_lo = eval_overlay(sdata["z3750_beamrf"], brf_ref, tol_mm=2.0)
    r_brf_hi = eval_overlay(sdata["z4050_beamrf_up"], brf_ref, tol_mm=2.0)

    lines = [
        "=== Assertion 6: 8# Guardhouse 2D Slice Overlay Audit (tol=2.0mm) ===",
        f"z=+1200 Cols    : pts={r_col['n_pts']} hit={r_col['pt_hit_rate']}% len_hit={r_col['len_hit_rate']}% med={r_col['med_mm']}mm p95={r_col['p95_mm']}mm max={r_col['max_mm']}mm",
        f"z=+1200 Walls   : pts={r_wall['n_pts']} hit={r_wall['pt_hit_rate']}% len_hit={r_wall['len_hit_rate']}% med={r_wall['med_mm']}mm p95={r_wall['p95_mm']}mm max={r_wall['max_mm']}mm (M1224 intrusion={door_intrusion})",
        f"z=+1200 Curtain : pts={r_curt['n_pts']} hit={r_curt['pt_hit_rate']}% len_hit={r_curt['len_hit_rate']}% med={r_curt['med_mm']}mm p95={r_curt['p95_mm']}mm max={r_curt['max_mm']}mm",
        f"z=+1200 ALL     : pts={r_arch_all['n_pts']} hit={r_arch_all['pt_hit_rate']}% len_hit={r_arch_all['len_hit_rate']}% med={r_arch_all['med_mm']}mm p95={r_arch_all['p95_mm']}mm max={r_arch_all['max_mm']}mm",
        f"z=-350  1F Beam : pts={r_b1f['n_pts']} hit={r_b1f['pt_hit_rate']}% len_hit={r_b1f['len_hit_rate']}% med={r_b1f['med_mm']}mm p95={r_b1f['p95_mm']}mm max={r_b1f['max_mm']}mm",
        f"z=+3750 RF Beam : pts={r_brf_lo['n_pts']} hit={r_brf_lo['pt_hit_rate']}% len_hit={r_brf_lo['len_hit_rate']}% med={r_brf_lo['med_mm']}mm p95={r_brf_lo['p95_mm']}mm max={r_brf_lo['max_mm']}mm",
        f"z=+4050 RF Up   : pts={r_brf_hi['n_pts']} hit={r_brf_hi['pt_hit_rate']}% len_hit={r_brf_hi['len_hit_rate']}% med={r_brf_hi['med_mm']}mm p95={r_brf_hi['p95_mm']}mm max={r_brf_hi['max_mm']}mm",
    ]
    report = "\n".join(lines)
    print(report)
    if out_txt:
        with open(out_txt, "w", encoding="utf-8") as f:
            f.write(report + "\n")


if __name__ == "__main__":
    main()
