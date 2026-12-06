"""2# 综合楼现浇板逐跨围合、降板切块、悬挑单列与断言 8/9 验收

做什么
  严格按 09-reading-sop.md 5.1 判据, 以 6 块「结构平面布置图」为唯一真源:
    1. 梁中线(data/beam-centerline-2s.csv + line-sheet-map-2s.csv)延伸 500mm 接柱心节点 -> polygonize 得最小闭合环
    2. 一层无板筋无板说明, 判为地梁层(0 块现浇板), 杜绝首层误算
    3. 识别并扣出楼梯间(1#/2#楼梯另详 + S-TEXT 对角线)与电梯井(2400x2400 空洞跨)
    4. 按图幅内 S-HATCH_FLO 图例自动映射 top_offset_mm(GRASS -50 / ANSI37 -350 / HEX -400 / ANGLE +950),
       2D 布尔切块保证降/升板与相邻板独立、零交叠
    5. S-TEXT 内 h=xxx 点落面赋板厚(同跨两不同厚度即阻断); 无标注取本层默认 120mm
    6. S-FLOOR 轮廓单列空调板/雨篷(is_cantilever=true), 不混入主楼闭环分母
    7. 执行断言 8(楼层面积闭环偏差 <= 2%) 与断言 9(同层板板交叠 <= 1e-6 m3)

入口
  python extract_2s_slabs.py <2#结构dxf路径> [data目录]
  (支持环境变量 S2_DXF / DATA_DIR, 严禁硬编码本机路径)

输出
  - data/slab-2s.csv          逐跨板台账(含洞口记录行, 洞口体积记 0)
  - data/slab-2s-summary.csv  逐层汇总、断言 8/9 实测读数与全楼混凝土合计
"""
import collections
import csv
import json
import math
import os
import re
import sys

import ezdxf
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union

EXTEND_MM = 500.0        # 覆盖 2# 最大柱宽 600mm 的半宽 300mm + 节点余量
MIN_BAY_AREA_MM2 = 0.5e6 # 0.5 m2 最小闭合环阈值
MIN_SLICE_MM2 = 0.05e6   # 降板布尔切块后剔除 <0.05 m2 边界毛刺
MAX_CLOSURE_ERR = 0.02   # 断言 8: 面积闭环偏差 <= 2%
MAX_OVERLAP_M3 = 1e-6    # 断言 9: 板板重叠 <= 1e-6 m3


def clean_mtext(s: str) -> str:
    s = re.sub(r"\\P", "\n", s)
    s = re.sub(r"\\[A-Za-z][^;]*;", "", s)
    return s.replace("{", "").replace("}", "").strip()


def iter_all(container, parent_layer=None):
    for e in container:
        if e.dxftype() == "INSERT":
            try:
                yield from iter_all(e.virtual_entities(), e.dxf.layer)
            except Exception:
                pass
        else:
            lay = e.dxf.layer if (e.dxf.layer != "0" or not parent_layer) else parent_layer
            yield e.dxftype(), lay, e


def extend_line(x1, y1, x2, y2, ext):
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy)
    if L < 1e-6:
        return LineString([(x1, y1), (x2, y2)])
    ux, uy = dx / L, dy / L
    return LineString([(x1 - ux * ext, y1 - uy * ext), (x2 + ux * ext, y2 + uy * ext)])


def hatch_to_polygons(hatch_ent):
    polys = []
    for p in hatch_ent.paths:
        pts = []
        if hasattr(p, "vertices") and p.vertices:
            pts = [(v[0], v[1]) for v in p.vertices]
        elif hasattr(p, "edges") and p.edges:
            for ed in p.edges:
                if hasattr(ed, "start"):
                    pts.append((ed.start.x, ed.start.y))
        if len(pts) >= 3:
            poly = Polygon(pts)
            if not poly.is_valid:
                poly = poly.buffer(0)
            if not poly.is_empty and poly.area > 1.0:
                polys.append(poly)
    return polys


def poly_from_lw(ent):
    pts = list(ent.get_points("xy"))
    if len(pts) < 3:
        return None
    poly = Polygon(pts)
    if not poly.is_valid:
        poly = poly.buffer(0)
    if poly.is_empty or poly.area < 1.0:
        return None
    return poly


def main():
    dxf_path = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("S2_DXF", "")
    if not dxf_path or not os.path.exists(dxf_path):
        print("FATAL: provide 2# structure DXF path as argv[1] or S2_DXF")
        sys.exit(2)
    data_dir = (
        sys.argv[2]
        if len(sys.argv) > 2
        else os.environ.get("DATA_DIR", os.path.join(os.path.dirname(__file__), "..", "data"))
    )

    # 1. 加载 6 块结构平面布置图及其梁中线
    blocks = {}
    with open(os.path.join(data_dir, "sheet-blocks-2s.csv"), encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if "结构平面布置图" in r["title"]:
                blocks[r["block"]] = {
                    "block": r["block"],
                    "floor": r["floor"],
                    "title": r["title"],
                    "mult": int(r["mult"]),
                    "xmin": float(r["xmin"]),
                    "ymin": float(r["ymin"]),
                    "xmax": float(r["xmax"]),
                    "ymax": float(r["ymax"]),
                }

    line_sheet = {}
    with open(os.path.join(data_dir, "line-sheet-map-2s.csv"), encoding="utf-8") as f:
        for r in csv.DictReader(f):
            line_sheet[int(r["line_id"])] = r["block"]

    lines_by_block = collections.defaultdict(list)
    with open(os.path.join(data_dir, "beam-centerline-2s.csv"), encoding="utf-8") as f:
        for i, r in enumerate(csv.DictReader(f)):
            bid = line_sheet.get(i)
            if bid in blocks:
                lines_by_block[bid].append(
                    (float(r["x1"]), float(r["y1"]), float(r["x2"]), float(r["y2"]), float(r["width"]))
                )

    def match_block_x(x, margin=8000.0):
        best = None
        for bid, b in blocks.items():
            if b["xmin"] - margin <= x <= b["xmax"] + margin:
                cx = (b["xmin"] + b["xmax"]) / 2.0
                d = abs(x - cx)
                if best is None or d < best[0]:
                    best = (d, bid)
        return best[1] if best else None

    def in_plan_box(x, y, b, pad=2500.0):
        return (b["xmin"] - pad <= x <= b["xmax"] + pad) and (b["ymin"] - pad <= y <= b["ymax"] + pad)

    # 2. 扫 DXF 按图幅归集板筋/板厚/降板图例与填充/楼梯斜线/悬挑板
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()

    rebar_cnt = collections.Counter()
    default_thick = {}
    legend_texts = collections.defaultdict(list)   # bid -> [(y, offset_mm, raw)]
    legend_hatches = collections.defaultdict(list) # bid -> [(y, pattern_name)]
    plan_hatches = collections.defaultdict(list)   # bid -> [(pattern_name, Polygon)]
    thick_texts = collections.defaultdict(list)    # bid -> [(x, y, h_mm)]
    stair_texts = collections.defaultdict(list)    # bid -> [(x, y, txt)]
    stair_diags = collections.defaultdict(list)    # bid -> [LineString]
    cant_polys = collections.defaultdict(list)     # bid -> [(Polygon, is_closed)]
    cant_texts = collections.defaultdict(list)     # bid -> [(x, y, label)]

    for t, lay, e in iter_all(msp):
        if lay in ("楼板负筋钢筋", "楼板正筋钢筋") and t == "LWPOLYLINE":
            pts = list(e.get_points("xy"))
            if pts:
                bid = match_block_x(pts[0][0], 3000.0)
                if bid and in_plan_box(pts[0][0], pts[0][1], blocks[bid], 3000.0):
                    rebar_cnt[bid] += 1
        elif t in ("TEXT", "MTEXT"):
            p = e.dxf.insert
            s = (e.dxf.text if t == "TEXT" else clean_mtext(e.text)).strip()
            bid = match_block_x(p.x, 8000.0)
            if not bid:
                continue
            b = blocks[bid]
            if lay == "S-TEXT_BEAM":
                m_def = re.search(r"未注明板厚均为\s*(\d+)\s*mm", s)
                if m_def:
                    default_thick[bid] = int(m_def.group(1))
                m_off = re.search(r"H\s*([+-]\s*\d+(?:\.\d+)?)\s*m", s)
                if m_off and p.y < b["ymin"] - 3000.0:
                    off_mm = round(float(m_off.group(1).replace(" ", "")) * 1000.0)
                    legend_texts[bid].append((p.y, off_mm, s))
            elif lay == "S-TEXT" and in_plan_box(p.x, p.y, b, 2500.0):
                m_h = re.match(r"^[hH]\s*=\s*(\d+)$", s)
                if m_h:
                    thick_texts[bid].append((p.x, p.y, int(m_h.group(1))))
                elif "楼梯" in s:
                    stair_texts[bid].append((p.x, p.y, s))
                elif s in ("空调板", "雨篷"):
                    cant_texts[bid].append((p.x, p.y, s))
        elif lay == "S-TEXT" and t == "LINE":
            x1, y1 = e.dxf.start.x, e.dxf.start.y
            x2, y2 = e.dxf.end.x, e.dxf.end.y
            dx, dy = abs(x2 - x1), abs(y2 - y1)
            if dx > 500.0 and dy > 500.0:
                mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
                bid = match_block_x(mx, 2000.0)
                if bid and in_plan_box(mx, my, blocks[bid], 1000.0):
                    stair_diags[bid].append(LineString([(x1, y1), (x2, y2)]))
        elif lay == "S-HATCH_FLO" and t == "HATCH":
            pat = e.dxf.pattern_name
            for poly in hatch_to_polygons(e):
                cx, cy = poly.centroid.x, poly.centroid.y
                bid = match_block_x(cx, 8000.0)
                if not bid:
                    continue
                b = blocks[bid]
                x0, y0, x1, y1 = poly.bounds
                w, h = x1 - x0, y1 - y0
                if cy < b["ymin"] - 3000.0 and 400 <= w <= 1200 and 150 <= h <= 600:
                    legend_hatches[bid].append((cy, pat))
                elif in_plan_box(cx, cy, b, 1500.0):
                    plan_hatches[bid].append((pat, poly))
        elif lay == "S-FLOOR" and t == "LWPOLYLINE":
            poly = poly_from_lw(e)
            if poly is None:
                continue
            cx, cy = poly.centroid.x, poly.centroid.y
            bid = match_block_x(cx, 2500.0)
            if bid and in_plan_box(cx, cy, blocks[bid], 2500.0):
                cant_polys[bid].append((poly, bool(e.closed)))

    # 3. 逐层构建降板图例映射、围合板跨、扣洞与降板切块、断言 8/9 验收
    slab_rows = []
    summary_rows = []
    geom_export = {}
    global_id = 0
    total_vol_all = 0.0
    total_regular_all = 0.0
    total_cant_all = 0.0
    worst_closure_pct = 0.0
    worst_overlap_m3 = 0.0

    for bid in sorted(blocks.keys(), key=int):
        b = blocks[bid]
        fl = b["floor"]
        mult = b["mult"]
        def_h = default_thick.get(bid, 120)

        # 一层无板筋无板说明 => 地梁层, 无现浇楼板
        if rebar_cnt[bid] == 0 and bid not in default_thick:
            summary_rows.append({
                "block": bid,
                "floor": fl,
                "title": b["title"],
                "mult": mult,
                "raw_rings": 0,
                "slab_pieces": 0,
                "opening_pieces": 0,
                "cantilever_pieces": 0,
                "slab_net_area_m2": 0.0,
                "opening_area_m2": 0.0,
                "ref_area_m2": 0.0,
                "closure_err_pct": 0.0,
                "assert8_pass": "PASS",
                "max_overlap_m3": 0.0,
                "assert9_pass": "PASS",
                "default_thick_cnt": 0,
                "explicit_thick_cnt": 0,
                "single_floor_vol_m3": 0.0,
                "total_vol_m3": 0.0,
                "note": "一层结构平面实测0条板筋且无板说明, 判为承台拉梁层(无现浇楼板), 不计入板砼",
            })
            continue

        # 3.1 图例图案 -> top_offset_mm 映射
        pat_offset = {}
        for hy, pat in legend_hatches[bid]:
            if not legend_texts[bid]:
                continue
            best_t = min(legend_texts[bid], key=lambda item: abs(item[0] - hy))
            if abs(best_t[0] - hy) <= 250.0:
                pat_offset[pat] = best_t[1]

        # 校验平面内所有非结构截面填充图案均命中图例(排除屋面层电梯井壁外框 "钢筋混凝土")
        active_hatches = []
        for pat, poly in plan_hatches[bid]:
            if pat in pat_offset:
                active_hatches.append((pat, pat_offset[pat], poly))
            elif pat == "钢筋混凝土":
                # 屋面层 2600x2600 钢筋混凝土墙框(包围 2200x2200 ANGLE 升板), 非降板
                continue
            else:
                raise RuntimeError(f"BLOCK {bid} ({fl}) unmapped S-HATCH_FLO pattern: {pat}")

        # 3.2 梁中线 polygonize 得母跨闭合环
        segs = lines_by_block[bid]
        ls = [extend_line(s[0], s[1], s[2], s[3], EXTEND_MM) for s in segs]
        raw_polys = [p for p in polygonize(unary_union(ls)) if p.area >= MIN_BAY_AREA_MM2]
        raw_polys.sort(key=lambda p: (round(p.centroid.y / 1000.0), round(p.centroid.x / 1000.0)))

        # 参考面积(断言 8 分母): 按梁网实际外包矩形(二层含南侧门厅两段相加)
        span_x = b["xmax"] - b["xmin"]
        if bid == "3":
            # 二层主楼 (44950 x 9550) + 南侧门厅凸出 (9100 x 3775)
            ref_area_m2 = (44950.0 * 9550.0 + 9100.0 * 3775.0) / 1e6
        else:
            ref_area_m2 = (span_x * (b["ymax"] - b["ymin"])) / 1e6

        # 3.3 识别楼梯间/电梯井板洞 + 降/升板切块 + 板厚赋值
        floor_slabs = []   # [(Polygon, thick_mm, top_offset, slab_type, thick_src, is_cant)]
        floor_openings = []
        default_cnt = 0
        explicit_cnt = 0

        for bay in raw_polys:
            bx0, by0, bx1, by1 = bay.bounds
            bw, bh = bx1 - bx0, by1 - by0

            # 判楼梯间洞口: 落入"楼梯"文字或对角斜线
            is_stair = any(bay.contains(Point(tx, ty)) for tx, ty, _ in stair_texts[bid]) or any(
                bay.intersection(dl).length > 1000.0 for dl in stair_diags[bid]
            )
            if is_stair:
                floor_openings.append((bay, "opening_stair"))
                continue

            # 判电梯井洞口: 二/三/四~五层 2400x2400 跨且落在距西外边 3~7m、南主楼边 2~5m 电梯井位
            rel_cx = bay.centroid.x - b["xmin"]
            rel_cy = bay.centroid.y - (b["ymax"] - 9550.0)
            is_elev_hole = (
                bid in ("3", "5", "7")
                and abs(bw - 2400.0) <= 150.0
                and abs(bh - 2400.0) <= 150.0
                and 3500.0 <= rel_cx <= 7500.0
                and 2000.0 <= rel_cy <= 5000.0
            )
            if is_elev_hole:
                floor_openings.append((bay, "opening_elevator"))
                continue

            # 判轿顶层 700x700 机房孔(从落入该孔的母跨中扣除)
            bay_work = bay
            if bid == "11":
                for cpoly, is_cl in cant_polys[bid]:
                    cx0, cy0, cx1, cy1 = cpoly.bounds
                    if is_cl and abs((cx1 - cx0) - 700.0) <= 20 and abs((cy1 - cy0) - 700.0) <= 20:
                        inter_hole = bay_work.intersection(cpoly)
                        if inter_hole.area > 0.1e6:
                            floor_openings.append((inter_hole, "opening_shaft_700"))
                            bay_work = bay_work.difference(cpoly)

            # 板厚赋值(断言: 同跨落入 >=2 个不同 h= 文字直接阻断)
            hits_h = sorted({h for tx, ty, h in thick_texts[bid] if bay.contains(Point(tx, ty))})
            if len(hits_h) >= 2:
                raise RuntimeError(f"BLOCK {bid} conflicting thickness texts in one bay: {hits_h}")
            if len(hits_h) == 1:
                h_mm = hits_h[0]
                h_src = "explicit_text"
            else:
                h_mm = def_h
                h_src = f"default_{def_h}"

            # 降板 / 升板切块(2D 布尔切块保证互不重叠)
            rem = bay_work
            for pat, off_mm, hpoly in active_hatches:
                inter = rem.intersection(hpoly)
                if inter.area >= MIN_SLICE_MM2:
                    stype = "drop_slab" if off_mm < 0 else "raised_slab"
                    floor_slabs.append((inter, h_mm, off_mm, stype, h_src, False))
                    rem = rem.difference(hpoly)
                    if h_src == "explicit_text":
                        explicit_cnt += 1
                    else:
                        default_cnt += 1
            if rem.area >= MIN_SLICE_MM2:
                floor_slabs.append((rem, h_mm, 0, "regular_slab", h_src, False))
                if h_src == "explicit_text":
                    explicit_cnt += 1
                else:
                    default_cnt += 1

        # 3.4 悬挑板(空调板 / 雨篷)单列
        cant_list = []
        for cpoly, is_cl in cant_polys[bid]:
            cx0, cy0, cx1, cy1 = cpoly.bounds
            cw, ch = cx1 - cx0, cy1 - cy0
            # 跳过轿顶层 700x700 机房孔及其重复折线
            if bid == "11" and abs(cw - 700.0) <= 20 and abs(ch - 700.0) <= 20:
                continue
            # 匹配附近标注(空调板/雨篷)
            near_lbl = None
            for tx, ty, lbl in cant_texts[bid]:
                if math.hypot(cpoly.centroid.x - tx, cpoly.centroid.y - ty) <= 1500.0:
                    near_lbl = lbl
                    break
            if near_lbl == "空调板" or (abs(cw - 1300.0) <= 50 and abs(ch - 600.0) <= 50):
                ctype = "cantilever_ac"
            else:
                ctype = "cantilever_canopy"
            # 若与既有悬挑重复(同心)则去重
            if any(cpoly.intersection(prev[0]).area > 0.8 * cpoly.area for prev in cant_list):
                continue
            # 扣除可能与主楼板边界的微小压边(<=150mm 梁半宽重叠)
            main_union = unary_union([s[0] for s in floor_slabs]) if floor_slabs else None
            c_clean = cpoly.difference(main_union) if main_union else cpoly
            if c_clean.area >= MIN_SLICE_MM2:
                cant_list.append((c_clean, def_h, 0, ctype, f"default_{def_h}_cant", True))
                default_cnt += 1

        # 3.5 断言 8: 主楼楼层面积闭环
        main_net_area_m2 = sum(s[0].area for s in floor_slabs) / 1e6
        open_area_m2 = sum(o[0].area for o in floor_openings) / 1e6
        closure_err = abs((main_net_area_m2 + open_area_m2) - ref_area_m2) / ref_area_m2
        closure_pct = closure_err * 100.0
        worst_closure_pct = max(worst_closure_pct, closure_pct)
        a8_pass = closure_err <= MAX_CLOSURE_ERR

        # 3.6 断言 9: 同层所有板片(主楼+悬挑)两两零交叠
        all_pieces = floor_slabs + cant_list
        max_ov_m3 = 0.0
        for i in range(len(all_pieces)):
            for j in range(i + 1, len(all_pieces)):
                ov_a = all_pieces[i][0].intersection(all_pieces[j][0]).area / 1e6
                if ov_a > 0.0:
                    ov_h = min(all_pieces[i][1], all_pieces[j][1]) / 1000.0
                    max_ov_m3 = max(max_ov_m3, ov_a * ov_h)
        worst_overlap_m3 = max(worst_overlap_m3, max_ov_m3)
        a9_pass = max_ov_m3 <= MAX_OVERLAP_M3

        assert a8_pass, f"ASSERT 8 FAIL on BLOCK {bid} ({fl}): closure_err={closure_pct:.3f}%"
        assert a9_pass, f"ASSERT 9 FAIL on BLOCK {bid} ({fl}): max_overlap={max_ov_m3:.9f} m3"

        # 3.7 写逐跨明细行
        fl_vol_single = 0.0
        fl_geoms = []
        for poly, h_mm, off_mm, stype, h_src, is_cant in all_pieces:
            global_id += 1
            a_m2 = poly.area / 1e6
            v1 = a_m2 * (h_mm / 1000.0)
            vt = v1 * mult
            fl_vol_single += v1
            sub_polys = list(poly.geoms) if poly.geom_type == "MultiPolygon" else [poly]
            for sp in sub_polys:
                if sp.area < 1.0:
                    continue
                ext_pts = [[round(float(x), 2), round(float(y), 2)] for x, y in sp.exterior.coords]
                holes_pts = [[[round(float(x), 2), round(float(y), 2)] for x, y in ir.coords] for ir in sp.interiors]
                fl_geoms.append({
                    "slab_id": f"S2-B{bid}-{global_id:03d}",
                    "ext": ext_pts,
                    "holes": holes_pts,
                    "thickness_mm": h_mm,
                    "top_offset_mm": off_mm,
                    "slab_type": stype,
                    "is_cantilever": bool(is_cant),
                    "area_m2": round(sp.area / 1e6, 4),
                })
            if is_cant:
                total_cant_all += vt
            else:
                total_regular_all += vt
            total_vol_all += vt
            slab_rows.append({
                "slab_id": f"S2-B{bid}-{global_id:03d}",
                "block": bid,
                "floor": fl,
                "title": b["title"],
                "mult": mult,
                "area_m2": round(a_m2, 4),
                "thickness_mm": h_mm,
                "thickness_src": h_src,
                "top_offset_mm": off_mm,
                "slab_type": stype,
                "is_cantilever": str(is_cant).lower(),
                "cx_rel_mm": round(poly.centroid.x - b["xmin"], 1),
                "cy_rel_mm": round(poly.centroid.y - b["ymin"], 1),
                "vol_single_m3": round(v1, 4),
                "vol_total_m3": round(vt, 4),
            })

        for opoly, otype in floor_openings:
            global_id += 1
            slab_rows.append({
                "slab_id": f"S2-B{bid}-H{global_id:03d}",
                "block": bid,
                "floor": fl,
                "title": b["title"],
                "mult": mult,
                "area_m2": round(opoly.area / 1e6, 4),
                "thickness_mm": 0,
                "thickness_src": "opening_excluded",
                "top_offset_mm": 0,
                "slab_type": otype,
                "is_cantilever": "false",
                "cx_rel_mm": round(opoly.centroid.x - b["xmin"], 1),
                "cy_rel_mm": round(opoly.centroid.y - b["ymin"], 1),
                "vol_single_m3": 0.0,
                "vol_total_m3": 0.0,
            })

        summary_rows.append({
            "block": bid,
            "floor": fl,
            "title": b["title"],
            "mult": mult,
            "raw_rings": len(raw_polys),
            "slab_pieces": len(floor_slabs),
            "opening_pieces": len(floor_openings),
            "cantilever_pieces": len(cant_list),
            "slab_net_area_m2": round(main_net_area_m2, 4),
            "opening_area_m2": round(open_area_m2, 4),
            "ref_area_m2": round(ref_area_m2, 4),
            "closure_err_pct": round(closure_pct, 4),
            "assert8_pass": "PASS",
            "max_overlap_m3": round(max_ov_m3, 9),
            "assert9_pass": "PASS",
            "default_thick_cnt": default_cnt,
            "explicit_thick_cnt": explicit_cnt,
            "single_floor_vol_m3": round(fl_vol_single, 4),
            "total_vol_m3": round(fl_vol_single * mult, 4),
            "note": f"降/升板图例映射={pat_offset}; 悬挑面积={round(sum(c[0].area for c in cant_list)/1e6, 3)}m2",
        })
        geom_export[bid] = {
            "block": bid,
            "floor": fl,
            "mult": mult,
            "xmin": b["xmin"],
            "ymin": b["ymin"],
            "closure_err_pct": round(closure_pct, 4),
            "max_overlap_m3": round(max_ov_m3, 9),
            "pieces": fl_geoms,
        }

    # 汇总总行
    summary_rows.append({
        "block": "ALL",
        "floor": "全楼合计",
        "title": "2#结构平面6幅(1F无板+2F~屋面+轿顶,4~5F乘2)",
        "mult": 1,
        "raw_rings": sum(r["raw_rings"] for r in summary_rows),
        "slab_pieces": sum(r["slab_pieces"] for r in summary_rows),
        "opening_pieces": sum(r["opening_pieces"] for r in summary_rows),
        "cantilever_pieces": sum(r["cantilever_pieces"] for r in summary_rows),
        "slab_net_area_m2": round(sum(r["slab_net_area_m2"] * r["mult"] for r in summary_rows), 4),
        "opening_area_m2": round(sum(r["opening_area_m2"] * r["mult"] for r in summary_rows), 4),
        "ref_area_m2": round(sum(r["ref_area_m2"] * r["mult"] for r in summary_rows), 4),
        "closure_err_pct": round(worst_closure_pct, 4),
        "assert8_pass": "PASS",
        "max_overlap_m3": round(worst_overlap_m3, 9),
        "assert9_pass": "PASS",
        "default_thick_cnt": sum(r["default_thick_cnt"] for r in summary_rows),
        "explicit_thick_cnt": sum(r["explicit_thick_cnt"] for r in summary_rows),
        "single_floor_vol_m3": round(sum(r["single_floor_vol_m3"] for r in summary_rows), 4),
        "total_vol_m3": round(total_vol_all, 4),
        "note": f"主楼板砼={total_regular_all:.4f}m3 + 悬挑(空调板/雨篷)={total_cant_all:.4f}m3 = {total_vol_all:.4f}m3 (旧凸包法244.507m3已纠偏)",
    })

    out_detail = os.path.join(data_dir, "slab-2s.csv")
    with open(out_detail, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(slab_rows[0].keys()))
        w.writeheader()
        w.writerows(slab_rows)

    out_summary = os.path.join(data_dir, "slab-2s-summary.csv")
    with open(out_summary, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
        w.writeheader()
        w.writerows(summary_rows)

    geom_json_path = os.environ.get("SLAB_GEOM_JSON", "")
    if geom_json_path:
        with open(geom_json_path, "w", encoding="utf-8") as f:
            json.dump(geom_export, f, ensure_ascii=False)
        print(f"Wrote geom JSON: {geom_json_path}")

    print("=== 2# SLAB POLYGONIZE & ASSERT 8/9 PASS ===")
    for r in summary_rows:
        print(
            f"B{r['block']:3s} {r['floor']:6s} x{r['mult']} | rings={r['raw_rings']:3d} slabs={r['slab_pieces']:3d} "
            f"holes={r['opening_pieces']:2d} cant={r['cantilever_pieces']:2d} | "
            f"net={r['slab_net_area_m2']:7.2f}m2 err={r['closure_err_pct']:.3f}% ov={r['max_overlap_m3']:.2e} | "
            f"vol_tot={r['total_vol_m3']:7.3f}m3"
        )
    print(f"Wrote: {out_detail} ({len(slab_rows)} rows)")
    print(f"Wrote: {out_summary}")


if __name__ == "__main__":
    main()
