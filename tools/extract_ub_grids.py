"""PJ-A第 0 步: 提取并校验 3# 门卫室及设备用房 + 2# 综合楼 的跨图轴网与锁原点
# 项目名去名化, 代号对照见内部台账
输出:
  - 模型/data/ub-grid-3s.csv (北正交段 1-2 x F-J + 南斜交段 42.54deg/132.54deg 1-2-3 x A-E)
  - 模型/data/ub-grid-2s.csv (2# 综合楼结构各层 + 建施各层, X 1-6 = 45000, Y = 13300 / 9600)
"""
import csv
import math
import os
import sys

import ezdxf


def iter_lines_and_nums(msp, axis_layers, num_layers):
    def walk(e, parent_lay=None):
        t = e.dxftype()
        lay = e.dxf.layer
        if lay == "0" and parent_lay:
            lay = parent_lay
        if t == "INSERT":
            if lay in num_layers:
                p = e.dxf.insert
                txts = [a.dxf.text.strip() for a in getattr(e, "attribs", []) if a.dxf.text.strip()]
                if not txts:
                    txts = [ve.dxf.text.strip() for ve in e.virtual_entities()
                            if ve.dxftype() == "TEXT" and ve.dxf.text.strip()]
                if txts:
                    yield ("NUM", lay, p.x, p.y, 0.0, 0.0, txts[0])
            for ve in e.virtual_entities():
                yield from walk(ve, lay)
            return
        if lay in axis_layers:
            if t == "LINE":
                yield ("LINE", lay, e.dxf.start.x, e.dxf.start.y, e.dxf.end.x, e.dxf.end.y, "")
            elif t == "LWPOLYLINE":
                pts = list(e.get_points())
                for a, b in zip(pts, pts[1:]):
                    yield ("LINE", lay, a[0], a[1], b[0], b[1], "")
        elif lay in num_layers and t in ("TEXT", "MTEXT"):
            p = e.dxf.insert
            txt = (e.dxf.text if t == "TEXT" else e.plain_text()).strip()
            if txt and len(txt) <= 5:
                yield ("NUM", lay, p.x, p.y, 0.0, 0.0, txt)

    for e in msp:
        yield from walk(e)


def dedup_1d(vals, tol=5.0):
    vals = sorted(vals)
    if not vals:
        return []
    out = [vals[0]]
    for v in vals[1:]:
        if v - out[-1] > tol:
            out.append(v)
    return out


def extract_3s(out_dir, csv_path):
    # Define sheet boxes: (src_file, sheet_name, axis_lay, num_lay, xmin, xmax, ymin, ymax)
    sheets = [
        ("s3_t3.dxf", "S_Foundation", {"S-AXIS"}, {"S-AXIS_NUM"}, 195000, 229000, 48000, 88000),
        ("s3_t3.dxf", "S_ColWall", {"S-AXIS"}, {"S-AXIS_NUM"}, 255000, 300000, 48000, 92000),
        ("s3_t3.dxf", "S_1F_Slab", {"S-AXIS"}, {"S-AXIS_NUM"}, 392000, 440000, 45000, 92000),
        ("s3_t3.dxf", "S_1F_Beam", {"S-AXIS"}, {"S-AXIS_NUM"}, 446000, 495000, 45000, 92000),
        ("s3_t3.dxf", "S_RF_Slab", {"S-AXIS"}, {"S-AXIS_NUM"}, 512000, 560000, 45000, 92000),
        ("s3_t3.dxf", "S_RF_Beam", {"S-AXIS"}, {"S-AXIS_NUM"}, 565000, 615000, 45000, 92000),
        ("a_bldg_t3.dxf", "A_1F_Plan", {"C_轴网"}, {"C_轴网_标注"}, 990000, 1035000, 94000, 140000),
    ]
    docs = {}
    rows = []
    ref_north_x = 4800.0
    ref_north_y_base = 9862.0  # F..I
    ref_north_y_full = 11662.0  # F..J

    # Canonical oblique basis for South wing:
    # u_dir = 42.54 deg (along A-E horizontal-ish lines, perp to 1-2-3), v_dir = 132.54 deg (along 1-2-3 lines)
    ang_rad = math.radians(42.5416)
    ux, uy = math.cos(ang_rad), math.sin(ang_rad)
    vx, vy = -uy, ux  # 132.5416 deg

    ref_oblique_u = None
    ref_oblique_v = None

    for fn, sname, alays, nlays, xmin, xmax, ymin, ymax in sheets:
        if fn not in docs:
            docs[fn] = ezdxf.readfile(os.path.join(out_dir, fn))
        msp = docs[fn].modelspace()
        xs, ys, us, vs = [], [], [], []
        nums = []
        exact_angles = []
        for kind, lay, x1, y1, x2, y2, txt in iter_lines_and_nums(msp, alays, nlays):
            if kind == "NUM":
                if xmin <= x1 <= xmax and ymin <= y1 <= ymax:
                    nums.append((x1, y1, txt))
                continue
            if not (xmin <= min(x1, x2) and max(x1, x2) <= xmax and ymin <= min(y1, y2) and max(y1, y2) <= ymax):
                continue
            L = math.hypot(x2 - x1, y2 - y1)
            if L < 2000:
                continue
            ang = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
            if abs(ang - 90.0) < 0.5:
                xs.append(0.5 * (x1 + x2))
            elif ang < 0.5 or ang > 179.5:
                ys.append(0.5 * (y1 + y2))
            elif abs(ang - 132.54) < 1.0:
                # lines along 132.54 deg (axes 1, 2, 3 of south wing) -> constant u = x*ux + y*uy
                u = 0.5 * ((x1 * ux + y1 * uy) + (x2 * ux + y2 * uy))
                us.append(u)
                exact_angles.append(ang - 90.0)
            elif abs(ang - 42.54) < 1.0:
                # lines along 42.54 deg (axes A, B, C, D, E of south wing) -> constant v = x*vx + y*vy
                v = 0.5 * ((x1 * vx + y1 * vy) + (x2 * vx + y2 * vy))
                vs.append(v)
                exact_angles.append(ang)

        xs = dedup_1d(xs, 10.0)
        ys = dedup_1d(ys, 10.0)
        us = dedup_1d(us, 10.0)
        vs = dedup_1d(vs, 10.0)
        if not xs or not ys:
            continue

        ox, oy = xs[0], ys[0]  # Origin locked at North-wing Axis (1, F)
        ang_avg = round(sum(exact_angles) / len(exact_angles), 4) if exact_angles else 0.0

        # North X
        tot_nx = round(xs[-1] - xs[0], 2)
        err_nx = round(abs(tot_nx - ref_north_x), 2)
        for idx, x in enumerate(xs):
            cands = [t for nx, ny, t in nums if abs(nx - x) < 500 and ny > oy + 5000]
            ano = cands[0] if cands else f"X{idx+1}"
            span = 0.0 if idx == 0 else round(x - xs[idx - 1], 1)
            rows.append([fn, sname, "north_ortho", "X", ano, 0.0, round(x, 2), round(x - ox, 2),
                         span, round(ox, 2), round(oy, 2), tot_nx, err_nx])

        # North Y
        tot_ny = round(ys[-1] - ys[0], 2)
        ref_ny = ref_north_y_full if tot_ny > 10500 else ref_north_y_base
        err_ny = round(abs(tot_ny - ref_ny), 2)
        for idx, y in enumerate(ys):
            cands = [t for nx, ny, t in nums if abs(ny - y) < 500]
            ano = cands[0] if cands else f"Y{idx+1}"
            span = 0.0 if idx == 0 else round(y - ys[idx - 1], 1)
            rows.append([fn, sname, "north_ortho", "Y", ano, 0.0, round(y, 2), round(y - oy, 2),
                         span, round(ox, 2), round(oy, 2), tot_ny, err_ny])

        # South Oblique U (axes 1, 2, 3) & V (axes A..E)
        if us and vs:
            tot_su = round(us[-1] - us[0], 2)
            tot_sv = round(vs[-1] - vs[0], 2)
            if ref_oblique_u is None:
                ref_oblique_u = tot_su
            if ref_oblique_v is None:
                ref_oblique_v = tot_sv
            err_su = round(abs(tot_su - ref_oblique_u), 2)
            err_sv = round(abs(tot_sv - ref_oblique_v), 2)
            # Oblique wing origin = intersection of u[0] (South Axis 1) and v[0] (South Axis A)
            # Note: higher v means NW (towards E), lowest v is A (SE)
            # Let's sort vs ascending (SE -> NW = A -> E)
            sox = us[0] * ux + vs[0] * vx
            soy = us[0] * uy + vs[0] * vy
            for idx, u in enumerate(us):
                span = 0.0 if idx == 0 else round(u - us[idx - 1], 1)
                rows.append([fn, sname, "south_oblique", "U_42.54deg", f"S{idx+1}", ang_avg,
                             round(u, 2), round(u - us[0], 2), span, round(sox, 2), round(soy, 2), tot_su, err_su])
            for idx, v in enumerate(vs):
                span = 0.0 if idx == 0 else round(v - vs[idx - 1], 1)
                rows.append([fn, sname, "south_oblique", "V_132.54deg", f"SA{idx+1}", ang_avg,
                             round(v, 2), round(v - vs[0], 2), span, round(sox, 2), round(soy, 2), tot_sv, err_sv])

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["source_file", "sheet", "wing", "axis_dir", "axis_no", "rot_deg",
                    "raw_coord_mm", "rel_coord_mm", "span_mm", "origin_x", "origin_y", "total_span_mm", "chain_err_mm"])
        w.writerows(rows)
    return rows


def extract_2s(out_dir, csv_path):
    # 2# struct sheets (exact x-ranges from s2_t3.dxf) + 2# arch floors in a_bldg_t3.dxf
    struct_sheets = [
        ("s2_t3.dxf", "S_Foundation", 230000, 290000, -1060000, -1025000),
        ("s2_t3.dxf", "S_ColPlan", 320000, 380000, -1060000, -1025000),
        ("s2_t3.dxf", "S_1F_Slab", 552000, 610000, -1050000, -1024000),
        ("s2_t3.dxf", "S_1F_Beam", 643000, 700000, -1050000, -1024000),
        ("s2_t3.dxf", "S_2F_Slab", 742000, 800000, -1050000, -1023000),
        ("s2_t3.dxf", "S_2F_Beam", 837000, 895000, -1050000, -1023000),
        ("s2_t3.dxf", "S_3F_Slab", 940000, 998000, -1046000, -1023000),
        ("s2_t3.dxf", "S_3F_Beam", 1054000, 1104000, -1041000, -1026000),
        ("s2_t3.dxf", "S_4_5F_Slab", 1158000, 1215000, -1046000, -1023000),
        ("s2_t3.dxf", "S_4_5F_Beam", 1262000, 1320000, -1046000, -1023000),
        ("s2_t3.dxf", "S_RF_Slab", 1366000, 1424000, -1046000, -1023000),
        ("s2_t3.dxf", "S_RF_Beam", 1470000, 1528000, -1046000, -1023000),
    ]
    doc2 = ezdxf.readfile(os.path.join(out_dir, "s2_t3.dxf"))
    all_s2 = list(iter_lines_and_nums(doc2.modelspace(), {"S-AXIS", "AXIS"}, {"S-AXIS_NUM", "AXIS_NUM"}))

    rows = []
    # Main X grid: 0, 9000, 18000, 27000, 36000, 45000 (tot=45000)
    # Main Y grid: 13300 (1F-2F/Found) or 9600 (3F-RF setback by 3700)
    for fn, sname, xmin, xmax, ymin, ymax in struct_sheets:
        xs, ys = [], []
        for kind, lay, x1, y1, x2, y2, txt in all_s2:
            if kind != "LINE":
                continue
            if not (xmin <= min(x1, x2) and max(x1, x2) <= xmax and ymin <= min(y1, y2) and max(y1, y2) <= ymax):
                continue
            L = math.hypot(x2 - x1, y2 - y1)
            if L < 5000:
                continue
            if abs(x1 - x2) < 2.0:
                xs.append(0.5 * (x1 + x2))
            elif abs(y1 - y2) < 2.0:
                ys.append(0.5 * (y1 + y2))
        xs = dedup_1d(xs, 10.0)
        ys = dedup_1d(ys, 10.0)
        if not xs or not ys:
            continue
        # Filter out ghost overlap in S_3F_Beam (1058871 block) by anchoring to sheet's primary 45000/9600 grid
        ox = xs[0]
        if round(xs[-1] - xs[0], 1) > 45010.0:
            for cand_x in xs:
                if any(abs((cx - cand_x) - 45000.0) < 2.0 for cx in xs):
                    ox = cand_x
                    xs = [x for x in xs if ox - 1.0 <= x <= ox + 45001.0 and min((x - ox) % 1500.0, 1500.0 - ((x - ox) % 1500.0)) < 2.0]
                    break
        oy = ys[0]
        if sname == "S_3F_Beam" and round(ys[-1] - ys[0], 1) > 9610.0:
            for cand_y in ys:
                if any(abs((cy - cand_y) - 9600.0) < 2.0 for cy in ys) and any(abs((cy - cand_y) - 2100.0) < 2.0 for cy in ys):
                    oy = cand_y
                    ys = [y for y in ys if oy - 1.0 <= y <= oy + 9601.0 and min((y - oy) % 300.0, 300.0 - ((y - oy) % 300.0)) < 2.0]
                    break
        tot_x = round(float(xs[-1] - xs[0]), 2)
        tot_y = round(float(ys[-1] - ys[0]), 2)
        err_x = round(abs(tot_x - 45000.0), 2)
        ref_y = 13300.0 if tot_y > 11000 else 9600.0
        err_y = round(abs(tot_y - ref_y), 2)
        # Keep main 6 X axes (multiples of 9000) for clean ledger, plus note sub-axes count
        main_xs = [x for x in xs if min((x - ox) % 9000.0, 9000.0 - ((x - ox) % 9000.0)) < 5.0]
        for idx, x in enumerate(main_xs):
            span = 0.0 if idx == 0 else round(x - main_xs[idx - 1], 1)
            rows.append([fn, sname, "X", str(idx + 1), round(x, 2), round(x - ox, 2), span,
                         round(ox, 2), round(oy, 2), tot_x, err_x])
        # Y axes
        y_labels_133 = ["1/A", "A", "B", "C"]
        y_labels_96 = ["A", "B", "C"]
        # Pick main Y axes matching 0, 3700, 5800, 13300 or 0, 2100, 9600
        targets_y = [0.0, 3700.0, 5800.0, 13300.0] if ref_y == 13300.0 else [0.0, 2100.0, 9600.0]
        ylbls = y_labels_133 if ref_y == 13300.0 else y_labels_96
        main_ys = []
        for ty, lbl in zip(targets_y, ylbls):
            cands = [y for y in ys if abs((y - oy) - ty) < 10.0]
            if cands:
                main_ys.append((lbl, cands[0]))
        for idx, (lbl, y) in enumerate(main_ys):
            span = 0.0 if idx == 0 else round(y - main_ys[idx - 1][1], 1)
            rows.append([fn, sname, "Y", lbl, round(y, 2), round(y - oy, 2), span,
                         round(ox, 2), round(oy, 2), tot_y, err_y])

    # Now scan a_bldg_t3.dxf for all 2# architectural floor plans (x in 655k..725k, stacked vertically)
    doc_a = ezdxf.readfile(os.path.join(out_dir, "a_bldg_t3.dxf"))
    arch_y_bands = [
        ("A_1F_Plan", 110000, 145000),
        ("A_2F_Plan", 68000, 102000),
        ("A_3F_Plan", 26000, 60000),
        ("A_4F_Plan", -16000, 18000),
        ("A_5F_Plan", -58000, -24000),
        ("A_RF_Plan", -104000, -70000),
    ]
    all_a2 = list(iter_lines_and_nums(doc_a.modelspace(), {"C_轴网"}, {"C_轴网_标注"}))
    for sname, y0, y1 in arch_y_bands:
        xs, ys = [], []
        nums = []
        for kind, lay, x1, yy1, x2, yy2, txt in all_a2:
            if kind == "NUM":
                if 655000 <= x1 <= 730000 and y0 <= yy1 <= y1:
                    nums.append((x1, yy1, txt))
                continue
            if not (655000 <= min(x1, x2) and max(x1, x2) <= 730000 and y0 <= min(yy1, yy2) and max(yy1, yy2) <= y1):
                continue
            L = math.hypot(x2 - x1, yy2 - yy1)
            if L < 4000:
                continue
            if abs(x1 - x2) < 2.0:
                xs.append(0.5 * (x1 + x2))
            elif abs(yy1 - yy2) < 2.0:
                ys.append(0.5 * (yy1 + yy2))
        xs = dedup_1d(xs, 10.0)
        ys = dedup_1d(ys, 10.0)
        if len(xs) < 2 or len(ys) < 2:
            continue
        ox, oy = xs[0], ys[0]
        tot_x = round(xs[-1] - xs[0], 2)
        tot_y = round(ys[-1] - ys[0], 2)
        err_x = round(abs(tot_x - 45000.0), 2)
        ref_y = 13300.0 if tot_y > 11000 else 9600.0
        err_y = round(abs(tot_y - ref_y), 2)
        for idx, x in enumerate(xs):
            cands = [t for nx, ny, t in nums if abs(nx - x) < 500]
            ano = cands[0] if cands else str(idx + 1)
            span = 0.0 if idx == 0 else round(x - xs[idx - 1], 1)
            rows.append(["a_bldg_t3.dxf", sname, "X", ano, round(x, 2), round(x - ox, 2), span,
                         round(ox, 2), round(oy, 2), tot_x, err_x])
        for idx, y in enumerate(ys):
            cands = [t for nx, ny, t in nums if abs(ny - y) < 500]
            ano = cands[0] if cands else f"Y{idx+1}"
            span = 0.0 if idx == 0 else round(y - ys[idx - 1], 1)
            rows.append(["a_bldg_t3.dxf", sname, "Y", ano, round(y, 2), round(y - oy, 2), span,
                         round(ox, 2), round(oy, 2), tot_y, err_y])

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["source_file", "sheet", "axis_dir", "axis_no",
                    "raw_coord_mm", "rel_coord_mm", "span_mm", "origin_x", "origin_y", "total_span_mm", "chain_err_mm"])
        w.writerows(rows)
    return rows


def main():
    out_dir = sys.argv[1]
    data_dir = sys.argv[2]
    r3 = extract_3s(out_dir, os.path.join(data_dir, "ub-grid-3s.csv"))
    r2 = extract_2s(out_dir, os.path.join(data_dir, "ub-grid-2s.csv"))
    print(f"3# grid rows: {len(r3)}, max_err={max(r[-1] for r in r3)}mm")
    for s in sorted(set((r[0], r[1], r[2], r[3], r[9], r[10], r[11], r[12]) for r in r3)):
        print("  3#", s)
    print(f"2# grid rows: {len(r2)}, max_err={max(r[-1] for r in r2)}mm")
    for s in sorted(set((r[0], r[1], r[2], r[7], r[8], r[9], r[10]) for r in r2)):
        print("  2#", s)


if __name__ == "__main__":
    main()
