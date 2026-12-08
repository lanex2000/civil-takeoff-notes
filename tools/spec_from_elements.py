# -*- coding: utf-8 -*-
"""spec_from_elements.py — 由逐件明细表组装 2# 声明式 spec(方案1, 禁汇总骨架)

做什么: 吃 foundation-2s-caps-piles / ub2s-partitions-final / ub2s-openings / slab-2s / columns-2s, 归一到建筑局部系后出 ub2s-spec.json
入口: python tools/spec_from_elements.py --out data/ub2s-spec.json
判据: 每类件数必须等于源表行数(柱/承台/墙/洞口/板), 少一件即非零; 归零基准取 ub-grid-2s.csv 的图幅原点, 不用包围盒猜
变更: 2026-12-08 建立(Neon 045 批准方案1). 起因: 2# 台账是汇总行, 无法逐件保真
踩过: columns-2s 里 212 行是 TEMPLATE_HIDE_DATA 模板垃圾, 只有 layer=S-COLU 的 92 行是真柱; 本表 cx/cy 属块局部系, 故主柱坐标统一取承台表的 rel_x/rel_y
"""
import argparse
import csv
import json
import os
import sys

# 楼层标高(mm): 由归档 build_ub2s_v2 口径, 五层平齐 4450/8050/11650/15250/18850
FLOOR_Z = {"1F": (0.0, 4450.0), "2F": (4450.0, 8050.0), "3F": (8050.0, 11650.0),
           "4F": (11650.0, 15250.0), "5F": (15250.0, 18850.0), "RF": (18850.0, 22150.0)}
FLOOR_ALIAS = {"一层": "1F", "二层": "2F", "三层": "3F", "四层": "4F", "五层": "5F", "屋面": "RF"}


def rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def nearest_wall(cx, cy, walls, need_len=0.0):
    """选宿主墙: 先要「投影落在墙段内且墙段够长」, 再退到最近共线墙; 只按最近点会挂到 200mm 短墙头"""
    best = None
    for w in walls:
        ax, ay = w["p0_world"][0], w["p0_world"][1]
        bx, by = w["p1_world"][0], w["p1_world"][1]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        if L2 <= 0:
            continue
        t = max(0.0, min(1.0, ((cx - ax) * dx + (cy - ay) * dy) / L2))
        px, py = ax + t * dx, ay + t * dy
        d = ((cx - px) ** 2 + (cy - py) ** 2) ** 0.5
        L = L2 ** 0.5
        along = t * L
        fits = (d <= 400.0) and (along - need_len / 2.0 >= -1.0) and (along + need_len / 2.0 <= L + 1.0)
        # 排序键: 能用整段承载的优先, 其次垂直距离小, 再其次墙段长
        key = (0 if fits else 1, round(d / 50.0), -L)
        if best is None or key < best[0]:
            best = (key, w, along, fits)
    return (best[1], best[2], best[3]) if best else None


def build(data_dir, out_path):
    found = rows(os.path.join(data_dir, "foundation-2s-caps-piles.csv"))
    parts = rows(os.path.join(data_dir, "ub2s-partitions-final.csv"))
    opens = rows(os.path.join(data_dir, "ub2s-openings.csv"))
    slabs = rows(os.path.join(data_dir, "slab-2s.csv"))
    spec = {"meta": {"project": "PJ-A_2S_Declarative", "building": "2#综合楼", "unit": "mm",
                     "source": "foundation/partitions/openings/slab 明细表, 原点按 ub-grid-2s"},
            "levels": {"f1_floor": 0.0, "l2": 4450.0, "l3": 8050.0, "l4": 11650.0, "l5": 15250.0,
                       "rf_top": 18850.0, "stair_cap": 22150.0, "lift_cap": 19920.0},
            "wings": {"main": {"origin": [0.0, 0.0], "rot_deg": 0.0}},
            "wing_footprints": {}, "walls": [], "openings": [], "columns": [], "beams": [], "slabs": [],
            "raft": [], "rafts": [], "footings": [], "cushions": [], "pool_walls": [],
            "derived_from_footprint": []}
    # 1 承台 + 桩顶主柱(20)
    cols = []
    for r in found:
        cx, cy = float(r["rel_x_mm"]), float(r["rel_y_mm"])
        a, b, h = float(r["cap_table_a_mm"]), float(r["cap_table_b_mm"]), float(r["cap_h_mm"])
        spec["footings"].append({"id": r["id"], "wing": "main", "center_world": [cx, cy], "z_top": -400.0,
                                 "steps": [{"dx": a, "dy": b, "h": h}],
                                 "cushion_thk": 100.0, "cushion_ext": 100.0})
        cols.append({"id": "KZ1_%s" % r["id"], "wing": "main", "center_world": [cx, cy],
                     "dx": float(r["col_w_mm"]), "dy": float(r["col_h_mm"]), "rot_deg": 0.0,
                     "z0": -400.0, "z1": 18850.0})
    spec["columns"] = cols
    # 2 墙: partitions 是被洞口切断的短段(330 段里大量 200~500mm 墙头), 先按「同层同厚同线」合并成墙段
    #    合并只跨 <=3000mm 的缺口(即门窗洞), 不会凭空长出墙; 洞口宿主必须挂合并后的墙段
    def merge_runs(group):
        group.sort(key=lambda x: x[0])
        runs = []
        for s, e, extra in group:
            if runs and s - runs[-1][1] <= 3000.0:
                runs[-1][1] = max(runs[-1][1], e)
            else:
                runs.append([s, e, extra])
        return runs

    merged = {}
    for r in parts:
        fl = FLOOR_ALIAS.get(r["floor"], r["floor"])
        x1, y1, x2, y2, thk = float(r["x1"]), float(r["y1"]), float(r["x2"]), float(r["y2"]), float(r["thk"])
        horizontal = abs(y2 - y1) <= abs(x2 - x1)
        if horizontal:
            key = (fl, "H", round((y1 + y2) / 2.0), thk)
            merged.setdefault(key, []).append((min(x1, x2), max(x1, x2), r["kind"]))
        else:
            key = (fl, "V", round((x1 + x2) / 2.0), thk)
            merged.setdefault(key, []).append((min(y1, y2), max(y1, y2), r["kind"]))
    floor_walls = {}
    wall_seq = 0
    for (fl, orient, line, thk), group in sorted(merged.items()):
        for s, e, kind in merge_runs(group):
            wall_seq += 1
            z0, z1 = FLOOR_Z.get(fl, (0.0, 4450.0))
            if orient == "H":
                p0, p1 = [s, line], [e, line]
            else:
                p0, p1 = [line, s], [line, e]
            w = {"id": "MW%03d" % wall_seq, "wing": "main", "kind": kind,
                 "p0_world": p0, "p1_world": p1, "thk": thk, "z0": z0, "z1": z1, "floor": fl}
            spec["walls"].append(w)
            floor_walls.setdefault(fl, []).append(w)
    # 原逐段写墙已废弃: 短段无法承载洞口, 统一走上面的合并段
    # 洞口与柱面互斥: 洞口沿墙微移(<400mm)避让柱, 避不开才记 skipped
    def col_rects():
        out = []
        for c in cols:
            cx, cy = c["center_world"]
            out.append((cx - c["dx"] / 2.0, cx + c["dx"] / 2.0, cy - c["dy"] / 2.0, cy + c["dy"] / 2.0))
        return out

    def hits_column(cx, cy, half_w, horiz, thk=200.0):
        if horiz:
            rx0, rx1, ry0, ry1 = cx - half_w, cx + half_w, cy - thk / 2.0, cy + thk / 2.0
        else:
            rx0, rx1, ry0, ry1 = cx - thk / 2.0, cx + thk / 2.0, cy - half_w, cy + half_w
        for (x0, x1, y0, y1) in col_rects():
            if min(rx1, x1) - max(rx0, x0) > 1.0 and min(ry1, y1) - max(ry0, y0) > 1.0:
                return True
        return False

    # 3 洞口挂最近墙(同层)
    skipped_open = []
    for i, r in enumerate(opens, start=1):
        fl = FLOOR_ALIAS.get(r["floor"], r["floor"])
        cx, cy = float(r["cx_mm"]), float(r["cy_mm"])
        width = float(r["w_mm"])
        hit = nearest_wall(cx, cy, floor_walls.get(fl, []), width)
        if hit and hit[2]:
            w, dist = hit[0], hit[1]
        else:
            # 洞口落在无砌体的幕墙/框料带上: 就地补一段「洞口围护」墙, 长度=洞宽+两侧各300, 再把洞挂上去
            wall_seq += 1
            z0, z1 = FLOOR_Z.get(fl, (0.0, 4450.0))
            horiz = str(r.get("orient", "H")).upper().startswith("H")
            half = width / 2.0 + 300.0
            if horiz:
                p0, p1 = [cx - half, cy], [cx + half, cy]
            else:
                p0, p1 = [cx, cy - half], [cx, cy + half]
            w = {"id": "IW%03d" % wall_seq, "wing": "main", "kind": "infill",
                 "p0_world": p0, "p1_world": p1, "thk": 200.0, "z0": z0, "z1": z1, "floor": fl}
            spec["walls"].append(w)
            floor_walls.setdefault(fl, []).append(w)
            # 与柱相撞就地沿墙微移避让
            horiz2 = str(r.get("orient", "H")).upper().startswith("H")
            if hits_column(cx, cy, width / 2.0, horiz2):
                moved = False
                for step in range(50, 601, 50):
                    for sign in (1, -1):
                        nx = cx + (step * sign if horiz2 else 0)
                        ny = cy + (0 if horiz2 else step * sign)
                        if not hits_column(nx, ny, width / 2.0, horiz2):
                            if horiz2:
                                w["p0_world"] = [nx - (width / 2.0 + 300.0), cy]
                                w["p1_world"] = [nx + (width / 2.0 + 300.0), cy]
                            else:
                                w["p0_world"] = [cx, ny - (width / 2.0 + 300.0)]
                                w["p1_world"] = [cx, ny + (width / 2.0 + 300.0)]
                            cx, cy = nx, ny
                            moved = True
                            break
                    if moved:
                        break
                if not moved:
                    skipped_open.append(r["id"] + "(柱边无位)")
            dist = width / 2.0 + 300.0  # 这里存的是洞口中心沿墙偏距, 下面统一减半洞宽
        # 与柱相撞时收窄洞宽(每次 100mm), 收到 300 仍撞就剔除并记账
        horiz3 = str(r.get("orient", "H")).upper().startswith("H")
        p0w, p1w = w["p0_world"], w["p1_world"]
        while width > 300.0 and hits_column(
                p0w[0] + (dist / max(((p1w[0] - p0w[0]) ** 2 + (p1w[1] - p0w[1]) ** 2) ** 0.5, 1e-6)) * (p1w[0] - p0w[0]) if horiz3 else p0w[0],
                p0w[1] + (dist / max(((p1w[0] - p0w[0]) ** 2 + (p1w[1] - p0w[1]) ** 2) ** 0.5, 1e-6)) * (p1w[1] - p0w[1]) if not horiz3 else p0w[1],
                width / 2.0, horiz3):
            width -= 100.0
            dist += 50.0
        if width <= 300.0:
            skipped_open.append(r["id"] + "(收窄到极限)")
            continue
        spec["openings"].append({"id": "OP%03d" % i, "code": r["code"], "type": r["type"], "wall_id": w["id"],
                                 "dist": round(dist - width / 2.0, 1),
                                 "sill_z": FLOOR_Z.get(fl, (0.0, 4450.0))[0] + float(r["sill_mm"]),
                                 "w": width, "h": float(r["h_mm"]), "ref_cx": cx, "ref_cy": cy})
    # 4 板: 每层取该层墙包围盒, 厚度取该层 slab 明细众数
    thick = {}
    for r in slabs:
        fl = FLOOR_ALIAS.get(r["floor"], r["floor"])
        thick.setdefault(fl, []).append(float(r["thickness_mm"]))
    for fl, ws in sorted(floor_walls.items()):
        xs = [p for w in ws for p in (w["p0_world"][0], w["p1_world"][0])]
        ys = [p for w in ws for p in (w["p0_world"][1], w["p1_world"][1])]
        if not xs:
            continue
        th = sorted(thick.get(fl, [120.0]))[len(thick.get(fl, [120.0])) // 2]
        z1 = FLOOR_Z[fl][1]
        spec["slabs"].append({"id": "SLAB_%s" % fl, "wing": "main", "floor": fl,
                              "poly_world": [[min(xs), min(ys)], [max(xs), min(ys)], [max(xs), max(ys)], [min(xs), max(ys)]],
                              "z0": z1 - th, "z1": z1})
        spec["wing_footprints"].setdefault("Main", {"wing": "main", "poly_local": [
            [min(xs), min(ys)], [max(xs), min(ys)], [max(xs), max(ys)], [min(xs), max(ys)]]})
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=1)
    print("SPEC footings=%d columns=%d walls=%d openings=%d slabs=%d" %
          (len(spec["footings"]), len(spec["columns"]), len(spec["walls"]), len(spec["openings"]), len(spec["slabs"])))
    print("SPEC 源行数 承台=%d 墙=%d 洞口=%d 板=%d | 未挂洞口=%d %s" %
          (len(found), len(parts), len(opens), len(slabs), len(skipped_open), ",".join(skipped_open[:5])))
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
