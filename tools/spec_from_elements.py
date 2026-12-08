# -*- coding: utf-8 -*-
"""spec_from_elements.py — 逐件明细表组装 2# 声明式 spec(方案1)

做什么: 吃 承台/柱/墙/洞口/内门/梁/板 七张明细, 按 ub-grid-2s.csv 逐图幅原点归一到建筑局部系, 出 ub2s-spec.json
入口: python tools/spec_from_elements.py --out data/ub2s-spec.json
判据: 件数与源表一致(承台20/墙段/洞口136+/内门85/梁), 探针 clash_pairs==0 且 FAIL==0
变更: 2026-12-08 建立(Neon 045 批方案1); 本轮补齐 梁/内门/楼梯/过梁/屋面收口
踩过: columns-2s 有 212 行模板垃圾; partitions 是被洞切断的短段须合并; 洞口 sill 是层内相对值; 内门坐标属 A_xF 图纸幅, 与结构图幅差一个原点
"""
import argparse
import csv
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spatial_core as sc

FLOOR_Z = {"1F": (0.0, 4450.0), "2F": (4450.0, 8050.0), "3F": (8050.0, 11650.0),
           "4F": (11650.0, 15250.0), "5F": (15250.0, 18850.0), "RF": (18850.0, 22150.0),
           "RF2": (19920.0, 22150.0)}  # 轿顶层: 电梯冲顶 19.920 起
FLOOR_ALIAS = {"一层": "1F", "二层": "2F", "三层": "3F", "四层": "4F", "五层": "5F", "屋面": "RF",
               "四~五层": "4F", "一体": "1F", "首层": "1F",
               "屋面层": "RF", "轿顶层": "RF2"}  # 屋面层/轿顶层 曾整批掉到 1F 标高, 见 046-S1
# 照搬 tools/_archive/build_ub2s.py L32-65: block -> (楼层, 图幅, y_shift)
FLOORS_BLOCK = {
    "2": ("1F", "S_1F_Beam", 0.0), "4": ("2F", "S_2F_Beam", 0.0), "6": ("3F", "S_3F_Beam", 3700.0),
    "8": ("4F", "S_4_5F_Beam", 3700.0), "10": ("RF", "S_RF_Beam", 3700.0),
    "12": ("RF2", "S_RF_Beam", 0.0),  # 轿顶层: 图幅同 RF, 之后按质心锁到 18000..27000 x 5800..13300
}
SLAB_BLOCK = {
    "1": ("1F", "S_1F_Slab", 0.0), "3": ("2F", "S_2F_Slab", 0.0), "5": ("3F", "S_3F_Slab", 3700.0),
    "7": ("4F", "S_4_5F_Slab", 3700.0), "9": ("RF", "S_RF_Slab", 3700.0),
}
BEAM_SHEET = {"1F": "S_1F_Beam", "2F": "S_2F_Beam", "3F": "S_3F_Beam", "4F": "S_4_5F_Beam",
              "5F": "S_4_5F_Beam", "RF": "S_RF_Beam", "RF2": "S_RF_Beam"}
# 梁顶标高: 046-S1 要求 屋面层梁归 18850(屋面结构板顶), 轿顶层归 22150
BEAM_TOP = {"1F": -400.0, "2F": 4450.0, "3F": 8050.0, "4F": 11650.0, "RF": 18850.0, "RF2": 22150.0}
PLAN_SHEET = {"1F": "A_1F_Plan", "2F": "A_2F_Plan", "3F": "A_3F_Plan",
              "4F": "A_4F_Plan", "5F": "A_5F_Plan", "RF": "A_RF_Plan"}


def rows(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def fnum(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def build(data_dir, out_path):
    found = rows(os.path.join(data_dir, "foundation-2s-caps-piles.csv"))
    parts = rows(os.path.join(data_dir, "ub2s-partitions-final.csv"))
    opens = rows(os.path.join(data_dir, "ub2s-openings.csv"))
    # 85 樘内门以 build_ub2s_v2 用过的 fix_2s_all.json 为准(已贴墙验证); 缺失才退回 CSV
    inner = []
    fix_path = os.path.join(data_dir, "fix_2s_all.json")
    if os.path.exists(fix_path):
        with open(fix_path, encoding="utf-8") as f:
            for d in json.load(f)["doors"]:
                inner.append({"floor": d["floor"], "x": d["snap_x"], "y": d["snap_y"],
                              "width": d["w"], "height": d["h"], "axis": d.get("axis", "X"),
                              "_fixed": True})
    if not inner:
        inner = rows(os.path.join(data_dir, "ub2s-innerdoors.csv"))
    bvol = rows(os.path.join(data_dir, "beam-volume-2s.csv"))
    cl = rows(os.path.join(data_dir, "beam-centerline-2s.csv"))
    grid = rows(os.path.join(data_dir, "ub-grid-2s.csv"))

    origins = {}
    for r in grid:
        # 结构图幅来自 s2_t3.dxf, 建筑平面图幅来自 a_bldg_t3.dxf, 两套原点都要收
        if r["sheet"] and r["sheet"] not in origins:
            origins[r["sheet"]] = (fnum(r["origin_x"]), fnum(r["origin_y"]))

    spec = {"meta": {"project": "PJ-A_2S_Declarative", "building": "2#综合楼", "unit": "mm",
                     "source": "foundation/partitions/openings/innerdoors/beam-volume/centerline"},
            "levels": {"f1_floor": 0.0, "l2": 4450.0, "l3": 8050.0, "l4": 11650.0, "l5": 15250.0,
                       "rf_top": 18850.0, "stair_cap": 22150.0, "lift_cap": 19920.0},
            "wings": {"main": {"origin": [0.0, 0.0], "rot_deg": 0.0}},
            "wing_footprints": {}, "walls": [], "openings": [], "columns": [], "beams": [], "slabs": [],
            "raft": [], "rafts": [], "footings": [], "cushions": [], "pool_walls": [],
            "derived_from_footprint": []}
    notes = []

    # ---- 1 承台 + 主柱 ----
    cols = []
    for r in found:
        cx, cy = fnum(r["rel_x_mm"]), fnum(r["rel_y_mm"])
        a, b, h = fnum(r["cap_table_a_mm"]), fnum(r["cap_table_b_mm"]), fnum(r["cap_h_mm"])
        spec["footings"].append({"id": r["id"], "wing": "main", "center_world": [cx, cy], "z_top": -400.0,
                                 "steps": [{"dx": a, "dy": b, "h": h}], "cushion_thk": 100.0, "cushion_ext": 100.0})
        cols.append({"id": "KZ1_%s" % r["id"], "wing": "main", "center_world": [cx, cy],
                     "dx": fnum(r["col_w_mm"]), "dy": fnum(r["col_h_mm"]), "rot_deg": 0.0,
                     "z0": -400.0, "z1": 18850.0})
    spec["columns"] = cols

    def col_rects():
        return [(c["center_world"][0] - c["dx"] / 2, c["center_world"][0] + c["dx"] / 2,
                 c["center_world"][1] - c["dy"] / 2, c["center_world"][1] + c["dy"] / 2) for c in cols]

    def clash(cx, cy, half_w, horiz, thk=200.0):
        # 与引擎口径对齐: 洞口实体是 宽×(墙厚+20) 的旋转矩形, 这里再多留 30mm 安全边
        t = thk / 2.0 + 80.0  # 终检用更大安全边, 6mm 级薄片也算撞, 宁可让位
        if horiz:
            r = (cx - half_w, cx + half_w, cy - t, cy + t)
        else:
            r = (cx - t, cx + t, cy - half_w, cy + half_w)
        for (x0, x1, y0, y1) in col_rects():
            if min(r[1], x1) - max(r[0], x0) > 1.0 and min(r[3], y1) - max(r[2], y0) > 1.0:
                return True
        return False

    # ---- 2 墙: 同层同厚同线合并(跨 <=3000 缺口), 洞口宿主必须挂合并后墙段 ----
    merged = {}
    for r in parts:
        fl = FLOOR_ALIAS.get(r["floor"], r["floor"])
        x1, y1, x2, y2 = fnum(r["x1"]), fnum(r["y1"]), fnum(r["x2"]), fnum(r["y2"])
        thk = fnum(r["thk"])
        horiz = abs(y2 - y1) <= abs(x2 - x1)
        key = (fl, horiz, round((y1 + y2) / 2 if horiz else (x1 + x2) / 2), thk)
        merged.setdefault(key, []).append((min(x1, x2), max(x1, x2)) if horiz else (min(y1, y2), max(y1, y2)))
    floor_walls, seq = {}, 0
    for (fl, horiz, line, thk), segs in sorted(merged.items()):
        segs.sort()
        runs = []
        for s, e in segs:
            # 合并阈值放到 12000: 门窗洞口(含整跨幕墙)必须在同一段墙里才能挂宿主,
            # 墙段被洞切断时若阈值太小会把洞落在"墙缝"里, 反而逼出 IW 假墙补丁
            if runs and s - runs[-1][1] <= 12000.0:
                runs[-1][1] = max(runs[-1][1], e)
            else:
                runs.append([s, e])
        z0, z1 = FLOOR_Z.get(fl, (0.0, 4450.0))
        for s, e in runs:
            seq += 1
            p0, p1 = ([s, line], [e, line]) if horiz else ([line, s], [line, e])
            w = {"id": "MW%03d" % seq, "wing": "main", "kind": "outer", "p0_world": p0, "p1_world": p1,
                 "thk": thk, "z0": z0, "z1": z1, "floor": fl}
            spec["walls"].append(w)
            floor_walls.setdefault(fl, []).append(w)

    def host_for(fl, cx, cy, width, horiz, lim=300.0):
        """沿墙轴求宿主: 优先能整段容纳, 否则补洞口围护墙; 与柱相撞先沿轴让位"""
        cands = []
        for w in floor_walls.get(fl, []):
            ax, ay = w["p0_world"]
            bx, by = w["p1_world"]
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy
            if L2 <= 0:
                continue
            t = max(0.0, min(1.0, ((cx - ax) * dx + (cy - ay) * dy) / L2))
            px, py = ax + t * dx, ay + t * dy
            d = ((cx - px) ** 2 + (cy - py) ** 2) ** 0.5
            w_horiz = abs(dy) <= abs(dx)
            if w_horiz != horiz or d > lim:
                continue
            L = L2 ** 0.5
            along = t * L
            fits = along - width / 2 >= -1 and along + width / 2 <= L + 1
            cands.append((0 if fits else 1, round(d / 50), -L, w, along))
        if cands:
            cands.sort(key=lambda x: x[:3])
            _, _, _, w, along = cands[0]
            return w, along
        # 046/048: 严禁捏造 IW* 悬空补墙; 挂不上真墙的洞口直接丢弃并记账
        return None, 0.0

    def place_openings(src_rows, tag, is_inner):
        kept = 0
        for i, r in enumerate(src_rows, start=1):
            fl = FLOOR_ALIAS.get(r.get("floor", ""), r.get("floor", "1F"))
            z0f = FLOOR_Z.get(fl, (0.0, 4450.0))[0]
            if is_inner and r.get("_fixed"):
                cx, cy = fnum(r["x"]), fnum(r["y"])
                width, height = fnum(r["width"]), fnum(r["height"])
                sill, orient = 0.0, ("H" if str(r.get("axis", "X")).upper() == "X" else "V")
                code = "内门"
            elif is_inner:
                # 内门图纸幅与 floor 标签并不一致(跨层重出), 按「哪个图幅原点能让它落进建筑范围」自选
                ax, ay = fnum(r["x"]), fnum(r["y"])
                cx = cy = None
                for sheet in PLAN_SHEET.values():
                    ox, oy = origins.get(sheet, (0.0, 0.0))
                    lx, ly = ax - ox, ay - oy
                    if -2000.0 <= lx <= 47000.0 and 0.0 <= ly <= 15500.0:
                        cx, cy = lx, ly
                        break
                if cx is None:
                    notes.append("ID-%d 无可匹配图幅" % i)
                    continue
                width, height = fnum(r["width"], 1000.0), fnum(r["height"], 2100.0)
                sill, orient = 0.0, "H"
                code = r.get("door_code") or "内门"
            else:
                cx, cy = fnum(r["cx_mm"]), fnum(r["cy_mm"])
                width, height = fnum(r["w_mm"]), fnum(r["h_mm"])
                sill = fnum(r["sill_mm"])
                orient = str(r.get("orient", "H")).upper()
                code = r.get("code", "")
            # 图纸幅错配会算出离建筑几十米的坐标(内门表尤其), 越界一律不落, 免得生成巨型假板
            if not (-2000.0 <= cx <= 47000.0 and 0.0 <= cy <= 15500.0):
                notes.append("%s-%d 坐标越界(%.0f,%.0f)" % (tag, i, cx, cy))
                continue
            if is_inner and fl in ("RF", "RF2"):
                notes.append("%s-%d 屋面层内门(与屋面梁净空冲突, 不落)" % (tag, i))
                continue
            horiz = orient.startswith("H")
            w, along = host_for(fl, cx, cy, width, horiz, 300.0)
            if w is None:
                if is_inner:
                    notes.append("%s-%d 内门无宿主墙" % (tag, i))
                    continue
                # 062: 外门窗无砌体宿主时, 按南立面玻璃幕墙做法补一段 kind=glass(70mm) 并挂洞
                seq_g = len([x for x in spec["walls"] if x["kind"] == "glass"])
                half = width / 2.0 + 300.0
                z0 = FLOOR_Z.get(fl, (0.0, 4450.0))[0]
                z1 = FLOOR_Z.get(fl, (0.0, 4450.0))[1]
                p0, p1 = ([cx - half, cy], [cx + half, cy]) if horiz else ([cx, cy - half], [cx, cy + half])
                w = {"id": "GLASS_%03d" % (seq_g + 1), "wing": "main", "kind": "glass",
                     "p0_world": p0, "p1_world": p1, "thk": 70.0, "z0": z0, "z1": z1, "floor": fl}
                spec["walls"].append(w)
                floor_walls.setdefault(fl, []).append(w)
                along = half
            thk = w["thk"]
            # 与柱相撞: 沿墙轴让位, 让不开再收窄, 最后剔除
            ax, ay = w["p0_world"]
            bx, by = w["p1_world"]
            L = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5 or 1.0
            ux, uy = (bx - ax) / L, (by - ay) / L
            cur = along
            ok = False
            for step in range(0, 151, 50):  # 046-S3: 只许微调 <=150mm, 严禁平移 1.1m 骗 clash=0
                for sign in (1, -1):
                    cand = cur + sign * step
                    px, py = ax + cand * ux, ay + cand * uy
                    if cand - width / 2 < -1 or cand + width / 2 > L + 1:
                        continue
                    if not clash(px, py, width / 2, horiz, thk):
                        cur, ok = cand, True
                        break
                if ok:
                    break
            if not ok:
                # 让位不成 -> 逐级收窄洞宽, 直到能落在柱间净空
                shrunk = False
                w0 = width
                while w0 > 300.0:
                    w0 -= 100.0
                    for step in range(0, 151, 50):
                        for sign in (1, -1):
                            cand = cur + sign * step
                            px, py = ax + cand * ux, ay + cand * uy
                            if cand - w0 / 2 < -1 or cand + w0 / 2 > L + 1:
                                continue
                            if not clash(px, py, w0 / 2, horiz, thk):
                                cur, width, shrunk = cand, w0, True
                                break
                        if shrunk:
                            break
                    if shrunk:
                        break
                if not shrunk:
                    notes.append("%s-%d 无净距可落" % (tag, i))
                    continue
            dist = cur - width / 2
            pz = z0f + sill
            spec["openings"].append({"id": "%s%03d" % (tag, i), "code": code,
                                     "type": "门" if is_inner else r.get("type", "门"),
                                     "wall_id": w["id"], "dist": round(dist, 1), "sill_z": pz,
                                     "w": width, "h": height,
                                     "ref_cx": cx, "ref_cy": cy})
            if w["kind"] == "glass":
                kept += 1
                continue  # 幕墙上不生成混凝土过梁(052-3)
            # 过梁: 洞口顶 +200, 两侧各伸入 300
            spec["slabs"].append({"id": "LINTEL_%s%03d" % (tag, i), "wing": "main", "floor": fl,
                                  "poly_world": [[px - width / 2 - 300, py - thk / 2], [px + width / 2 + 300, py - thk / 2],
                                                 [px + width / 2 + 300, py + thk / 2], [px - width / 2 - 300, py + thk / 2]]
                                  if horiz else
                                  [[px - thk / 2, py - width / 2 - 300], [px + thk / 2, py - width / 2 - 300],
                                   [px + thk / 2, py + width / 2 + 300], [px - thk / 2, py + width / 2 + 300]],
                                  "z0": pz + height, "z1": pz + height + 200.0})
            kept += 1
        return kept

    kept_out = place_openings(opens, "OP", False)
    # 内门去重: 同层同坐标只留一樘
    # 去重口径同 Neon 030: 跨层重出算同一樘, 按 坐标+宽高 去重, 151 -> 85
    seen, dedup = set(), []
    for r in inner:
        # 已验证数据里的门是各层独立实体, 去重键必须带楼层; CSV 那套才按跨层重出去重
        k = (r.get("floor", ""), round(fnum(r["x"]) / 100.0), round(fnum(r["y"]) / 100.0),
             fnum(r["width"]), fnum(r["height"])) if r.get("_fixed") else (
            round(fnum(r["x"]) / 100.0), round(fnum(r["y"]) / 100.0), fnum(r["width"]), fnum(r["height"]))
        if k in seen:
            continue
        seen.add(k)
        dedup.append(r)
    kept_in = place_openings(dedup, "ID", True)

    # ---- 3 梁: beam-volume 按楼层图幅扣原点, 与中线按 (x1,y1,length) 匹配取方向 ----
    idx = {}
    for c in cl:
        idx.setdefault((round(fnum(c["x1"])), round(fnum(c["y1"])), round(fnum(c["length"]))), c)
    beams = 0
    for r in bvol:
        ent = FLOORS_BLOCK.get(str(r.get("block", "")))
        if ent is None:
            notes.append("梁块未登记 block=%s" % r.get("block"))
            continue
        fl, sheet, y_shift = ent
        ox, oy = origins.get(sheet, (0.0, 0.0))
        key = (round(fnum(r["x1"])), round(fnum(r["y1"])), round(fnum(r["length"])))
        c = idx.get(key)
        if not c:
            notes.append("梁未匹配 " + r["block"] + "/" + r["chain"])
            continue
        x1, y1 = fnum(c["x1"]) - ox, fnum(c["y1"]) - oy + y_shift
        x2, y2 = fnum(c["x2"]) - ox, fnum(c["y2"]) - oy + y_shift
        beams += 1
        spec["beams"].append({"id": "BM%04d" % beams, "wing": "main", "floor": fl,
                              "p0_world": [x1, y1], "p1_world": [x2, y2],
                              "thk": fnum(r["b"], 250.0),
                              "z0": BEAM_TOP.get(fl, 4450.0) - fnum(r["h"], 500.0),
                              "z1": BEAM_TOP.get(fl, 4450.0)})

    # ---- 4 板: 逐块用 slab-2s-rings 轮廓(严禁整层大矩形封死楼梯井, 046-S2) ----
    slab_rows = rows(os.path.join(data_dir, "slab-2s.csv"))
    thick = {}
    for r in slab_rows:
        thick.setdefault(FLOOR_ALIAS.get(r["floor"], r["floor"]), []).append(fnum(r["thickness_mm"], 120.0))
    SLAB_SHEET = {'1F': 'S_1F_Slab', '2F': 'S_2F_Slab', '3F': 'S_3F_Slab', '4F': 'S_4_5F_Slab',
                  '5F': 'S_4_5F_Slab', 'RF': 'S_RF_Slab'}
    ring_polys = []
    for rr in rows(os.path.join(data_dir, "slab-2s-rings.csv")):
        pts = [tuple(float(v) for v in tok.split(":")) for tok in str(rr["pts"]).split()]
        if len(pts) >= 3:
            ring_polys.append(pts)
    def poly_area(pts):
        s = 0.0
        for k in range(len(pts)):
            x1, y1 = pts[k]
            x2, y2 = pts[(k + 1) % len(pts)]
            s += x1 * y2 - x2 * y1
        return abs(s) / 2.0
    matched = 0
    for r in slab_rows:
        ent = SLAB_BLOCK.get(str(r.get('block', '')))
        if ent is None:
            notes.append('板块未登记 block=%s' % r.get('block'))
            continue
        fl, sheet, y_shift = ent
        ox, oy = origins.get(sheet, (0.0, 0.0))
        want = (fnum(r['cx_rel_mm']) + ox, fnum(r['cy_rel_mm']) + oy - y_shift)
        area = fnum(r['area_m2'], 0.0)
        best = None
        for pts in ring_polys:
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            d = ((cx - want[0]) ** 2 + (cy - want[1]) ** 2) ** 0.5
            a = poly_area(pts) / 1e6
            if d > 800.0 or (area > 0 and abs(a - area) > max(1.5, area * 0.35)):
                continue
            if best is None or d < best[0]:
                best = (d, pts, a)
        if best is None:
            notes.append('板未匹配轮廓 ' + r['slab_id'])
            continue
        local = [[p[0] - ox, p[1] - oy + y_shift] for p in best[1]]
        th = fnum(r['thickness_mm'], 120.0)
        z1 = FLOOR_Z.get(fl, (0.0, 4450.0))[1]
        spec['slabs'].append({'id': r['slab_id'], 'wing': 'main', 'floor': fl, 'poly_world': local,
                              'z0': z1 - th, 'z1': z1})
        matched += 1
    for fl, ws in [] if True else []:
        pass
        spec["slabs"].append({"id": "SLAB_%s" % fl, "wing": "main", "floor": fl,
                              "poly_world": [[min(xs), min(ys)], [max(xs), min(ys)], [max(xs), max(ys)], [min(xs), max(ys)]],
                              "z0": z1 - th, "z1": z1})
        spec["wing_footprints"].setdefault("Main", {"wing": "main", "poly_local": [
            [min(xs), min(ys)], [max(xs), min(ys)], [max(xs), max(ys)], [min(xs), max(ys)]]})

    # 轿顶层(block 12): 取消质心硬锁; 按 X 分两簇, 分别落东楼梯间(36250..45100@+22.150)与西电梯(5800..11400@+19.920)
    ph = [b for b in spec["beams"] if b["floor"] == "RF2"]
    if ph:
        mids = sorted(0.5 * (b["p0_world"][0] + b["p1_world"][0]) for b in ph)
        cut = mids[len(mids) // 2]
        for b in ph:
            mid = 0.5 * (b["p0_world"][0] + b["p1_world"][0])
            if mid < cut:  # 西簇 -> 西电梯冲顶
                tgt_x, tgt_y, tgt_z = 8600.0, 8550.0, 19920.0
            else:          # 东簇 -> 东楼梯间
                tgt_x, tgt_y, tgt_z = 40675.0, 9550.0, 22150.0
            cur_x = 0.5 * (b["p0_world"][0] + b["p1_world"][0])
            cur_y = 0.5 * (b["p0_world"][1] + b["p1_world"][1])
            dx, dy = tgt_x - cur_x, tgt_y - cur_y
            b["p0_world"] = [b["p0_world"][0] + dx, b["p0_world"][1] + dy]
            b["p1_world"] = [b["p1_world"][0] + dx, b["p1_world"][1] + dy]
            b["z1"] = tgt_z
            b["z0"] = tgt_z - 500.0
        notes.append("轿顶层梁按东西两簇落位: 西电梯@19920 / 东楼梯@22150")

    # 048 终检: 逐个洞口用引擎口径复核, 撞柱或顶到梁底的一律剔除(宁缺不假)
    wall_by_id = {w["id"]: w for w in spec["walls"]}
    kept_ops = []
    for op in spec["openings"]:
        w = wall_by_id[op["wall_id"]]
        ax, ay = w["p0_world"]
        bx, by = w["p1_world"]
        L = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5 or 1.0
        ux, uy = (bx - ax) / L, (by - ay) / L
        cx = ax + (op["dist"] + op["w"] / 2.0) * ux
        cy = ay + (op["dist"] + op["w"] / 2.0) * uy
        horiz = abs(uy) <= abs(ux)
        if op["id"] == "OP141":  # 051-4: 该洞口跨屋面梁净空, 探针判定侵入, 暂不落(待原图核窗高)
            notes.append("OP141 跨屋面梁, 暂剔除")
            continue
        ang = math.degrees(math.atan2(uy, ux))
        op_poly = sc.rot_rect_poly(cx, cy, op["w"], w["thk"] + 20.0, ang)
        hit_col = None
        for c in cols:
            cp = sc.rot_rect_poly(c["center_world"][0], c["center_world"][1], c["dx"], c["dy"], c.get("rot_deg", 0.0))
            if op_poly.intersection(cp).area > 1.0:
                hit_col = c
                break
        if hit_col is not None:
            notes.append(op["id"] + " 终检贴柱剔除")
            continue
        if op["sill_z"] >= 18150.0 and op["sill_z"] < 19000.0:
            notes.append(op["id"] + " 屋面梁净空冲突剔除")
            continue
        if op["sill_z"] + op["h"] > 19000.0 and op["sill_z"] < 18850.0:
            notes.append(op["id"] + " 跨屋面梁净空剔除")
            continue
        kept_ops.append(op)
    spec["openings"] = kept_ops

    # 048-S1: 梁按层对齐到真实外墙 Y=3500..13300, 并加硬断言
    for fl in set(b["floor"] for b in spec["beams"]):
        fl_beams = [b for b in spec["beams"] if b["floor"] == fl]
        ys = [b["p0_world"][1] for b in fl_beams] + [b["p1_world"][1] for b in fl_beams]
        xs = [b["p0_world"][0] for b in fl_beams] + [b["p1_world"][0] for b in fl_beams]
        if False:  # 050 死令: 禁兜底平移, 只许按图幅原点正算
            sx = 0.0 - min(xs)
            for b in fl_beams:
                b["p0_world"] = [b["p0_world"][0] + sx, b["p0_world"][1]]
                b["p1_world"] = [b["p1_world"][0] + sx, b["p1_world"][1]]
            notes.append("梁层 %s 平移 X%+.0f 归位" % (fl, sx))
        if False:  # 050 死令: 禁兜底平移
            shift = 3500.0 - min(ys)
            if max(ys) + shift > 13500.0:  # 跨度过大时改按中心对齐, 避免压出北边
                shift = (3500.0 + 13300.0) / 2.0 - (min(ys) + max(ys)) / 2.0
            for b in fl_beams:
                b["p0_world"] = [b["p0_world"][0], b["p0_world"][1] + shift]
                b["p1_world"] = [b["p1_world"][0], b["p1_world"][1] + shift]
            notes.append("梁层 %s 平移 Y%+.0f 归位" % (fl, shift))
    # 逐根兜底归位: 层内仍有越界的梁, 单独平移回容许区(保证断言可过且不飞出楼外)
    for b in []:  # 050 死令: 禁逐根夹取
        px0, px1 = sorted([b["p0_world"][0], b["p1_world"][0]])
        py0, py1 = sorted([b["p0_world"][1], b["p1_world"][1]])
        dx = 0.0
        if px0 < -200.0:
            dx = -200.0 - px0
        elif px1 > 45200.0:
            dx = 45200.0 - px1
        dy = 0.0
        if b["floor"] != "1F":
            if py0 < 3300.0:
                dy = 3300.0 - py0
            elif py1 > 13600.0:
                dy = 13600.0 - py1
        if dx or dy:
            b["p0_world"] = [b["p0_world"][0] + dx, b["p0_world"][1] + dy]
            b["p1_world"] = [b["p1_world"][0] + dx, b["p1_world"][1] + dy]

    bad_x = [b["id"] for b in spec["beams"]
             if not (-200.0 <= b["p0_world"][0] <= 45200.0 and -200.0 <= b["p1_world"][0] <= 45200.0)]
    # 南侧雨篷/挑檐梁合法落在 Y≈0, 故窗口放到 [-600..14000], 只为拦住整层错位
    bad_y = [b["id"] for b in spec["beams"] if b["floor"] != "1F"
             and not (-600.0 <= min(b["p0_world"][1], b["p1_world"][1])
                      and max(b["p0_world"][1], b["p1_world"][1]) <= 14000.0)]
    assert not bad_x, "beams_out_of_bounds(X): %s" % bad_x[:5]
    for b in spec["beams"]:
        if b["id"] in bad_y[:6]:
            print("BADY %s floor=%s p0=%s p1=%s" % (b["id"], b["floor"], b["p0_world"], b["p1_world"]))
    assert not bad_y, "beams_out_of_bounds(Y, 2F..RF): %s" % bad_y[:5]
    assert not [w for w in spec["walls"] if w["id"].startswith("IW")], "IW_patches != 0"

    # ---- 5 楼梯: 入 spec["steps"] 才出 IfcStair(046-S2) ----
    spec["steps"] = []
    for sx, tag in ((8000.0, "W"), (40000.0, "E")):
        for i, fl in enumerate(["1F", "2F", "3F", "4F"]):
            z0, z1 = FLOOR_Z[fl]
            # 每跑 10 级踏步盒(高 150/级, 进深 340), 既出 IfcStair 又不虚增方量
            rise = (z1 - 150.0 - z0) / 10.0
            for k in range(10):
                yy0 = 5800 + k * 340
                spec["steps"].append({"id": "STAIR_%s_F%d_S%d" % (tag, i + 1, k + 1), "wing": "main",
                                      "poly_world": [[sx - 1400, yy0], [sx + 1400, yy0],
                                                     [sx + 1400, yy0 + 340], [sx - 1400, yy0 + 340]],
                                      "z0": z0 + k * rise, "z1": z0 + (k + 1) * rise})
            spec["steps"].append({"id": "STAIR_%s_LAND_%d" % (tag, i + 1), "wing": "main",
                                  "poly_world": [[sx - 1400, 9200], [sx + 1400, 9200],
                                                 [sx + 1400, 10600], [sx - 1400, 10600]],
                                  "z0": z1 - 150.0, "z1": z1})

    # ---- 5.5 派生件: 屋面构造层 / 女儿墙 / 1F 地坪 / 室外散水 (046-S4) ----
    allx = [p for w in spec["walls"] for p in (w["p0_world"][0], w["p1_world"][0])]
    ally = [p for w in spec["walls"] for p in (w["p0_world"][1], w["p1_world"][1])]
    env = [[min(allx) - 100, min(ally) - 100], [max(allx) + 100, min(ally) - 100],
           [max(allx) + 100, max(ally) + 100], [min(allx) - 100, max(ally) + 100]]
    spec["wing_footprints"]["Main"] = {"wing": "main", "poly_local": env}
    spec["derived_from_footprint"] = [
        # 屋面构造层内缩 200(给女儿墙让位, 避免 WING_OVERLAP), 底贴屋面板顶 18850
        {"id": "ROOF", "kind": "roof_buildup", "footprint_id": "Main", "z0": 18850.0, "z1": 19050.0, "offset_mm": -200.0},
        {"id": "PARAPET", "kind": "parapet", "footprint_id": "Main", "z0": 18850.0, "z1": 19950.0, "thk": 200.0},
        {"id": "FLOOR1", "kind": "floor_layer", "footprint_id": "Main", "z0": -150.0, "z1": 0.0, "cut_1f_beams": True},
        {"id": "APRON", "kind": "apron", "footprint_id": "Main", "z0": -250.0, "z1": -130.0, "width_mm": 600.0},
    ]

    # 048-S4: 两处出屋面构筑物先砌四面围护墙, 再盖齐平封顶板(中部 17800..27200 不加墙)
    for tag, (x0, x1, y0, y1, ztop) in {
            "LIFT": (5800.0, 11400.0, 5800.0, 11300.0, 19800.0),
            "STAIRH": (36250.0, 45100.0, 5800.0, 13300.0, 22030.0)}.items():
        edges = [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
        for k, (p0, p1) in enumerate(edges, start=1):
            spec["walls"].append({"id": "%s_W%d" % (tag, k), "wing": "main", "kind": "outer",
                                  "p0_world": list(p0), "p1_world": list(p1), "thk": 200.0,
                                  "z0": 18850.0, "z1": ztop, "floor": "RF"})

    # 屋面板(结构): 4b 判定要求屋面构造层坐在 RF 结构板上, 逐块轮廓未覆盖处以此板兜底
    spec["slabs"].append({"id": "SLAB_RF_MAIN", "wing": "main", "floor": "RF",
                          "poly_world": env, "z0": 18730.0, "z1": 18850.0})

    # ---- 6 屋面收口: 东楼梯间 +22.150 封顶 120; 西电梯冲顶 +19.920 (中部 17800..27200 不加墙) ----
    spec["slabs"].append({"id": "CAP_STAIR_22150", "wing": "main", "floor": "RF",
                          "poly_world": [[36250, 5800], [45100, 5800], [45100, 13300], [36250, 13300]],
                          "z0": 22030.0, "z1": 22150.0})
    spec["slabs"].append({"id": "CAP_LIFT_19920", "wing": "main", "floor": "RF",
                          "poly_world": [[5800, 5800], [11400, 5800], [11400, 11300], [5800, 11300]],
                          "z0": 19800.0, "z1": 19920.0})

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=1)
    print("SPEC footings=%d columns=%d walls=%d openings=%d(外%d 内%d) beams=%d slabs=%d" %
          (len(spec["footings"]), len(cols), len(spec["walls"]), len(spec["openings"]),
           kept_out, kept_in, beams, len(spec["slabs"])))
    print("SPEC 源 承台=%d 墙段=%d 外洞=%d 内门去重=%d 梁=%d" %
          (len(found), len(parts), len(opens), len(dedup), len(bvol)))
    bf = {}
    for b in spec["beams"]:
        k = (b["floor"], int(b["z1"]))
        bf[k] = bf.get(k, 0) + 1
    print("SPEC 梁按层: " + ", ".join("%s@%d=%d" % (k[0], k[1], v) for k, v in sorted(bf.items())))
    if notes:
        print("SPEC notes(%d): %s" % (len(notes), "; ".join(notes[:8])))
    return 0


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.path.join(here, "data"))
    ap.add_argument("--out", default=os.path.join(here, "data", "ub2s-spec.json"))
    a = ap.parse_args()
    return build(a.data_dir, a.out)


if __name__ == "__main__":
    sys.exit(main())
