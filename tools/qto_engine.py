# -*- coding: utf-8 -*-
"""qto_engine.py — 声明式规格 → 工程量净量台账(GB50854 口径的几何侧)

做什么: 吃 *-spec.json(经 spatial_core 解析), 逐构件出 混凝土体积 / 模板接触面积 / 洞口樘数与面积, 写成带 formula_trace 的 qto_ledger.json
入口: python tools/qto_engine.py --spec data/ub3s-spec.json --out data/qto-ledger-3s.json
判据: 每个构件都必须带 element_id/category/unit/net_qty/formula_trace; 汇总体积与空间探针 takeoff 对应项误差 <= 0.1%, 否则非零
变更: 2026-12-08 建立. 起因: 算量口散在台账 CSV, 与模型真源脱钩
踩过: 单位一律 mm 进 m 出; poly.area 是 mm2, 除 1e6 得 m2, 体积再除 1e3 得 m3
"""
import argparse
import json
import os
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import spatial_core as sc

# (resolved 键, 分类, 默认强度等级, 是否竖向构件)
CATS = [
    ("raft", "01基础-筏板", "C30", False),
    ("footings", "01基础-独基", "C30", False),
    ("cushions", "01基础-垫层", "C15", False),
    ("columns", "02结构-柱", "C30", True),
    ("pool_walls", "02结构-池墙", "C25", True),
    ("beams", "02结构-梁", "C30", False),
    ("slabs", "02结构-板", "C30", False),
    ("walls", "03围护-墙", "C25", True),
    ("roof_buildups", "04屋面-构造", "C20", False),
    ("parapets", "04屋面-女儿墙", "C25", True),
    ("floors", "06内部-地坪", "C20", False),
    ("aprons", "07室外-散水", "C15", False),
    ("steps", "07室外-踏步", "C20", False),
]


def area_m2(poly):
    return poly.area / 1e6


def height_m(item):
    return (item["z1"] - item["z0"]) / 1000.0


def side_area_m2(item):
    """竖向构件的侧面积(模板接触面主项): 周长 × 高"""
    return poly_perimeter_m(item["poly"]) * height_m(item)


def poly_perimeter_m(poly):
    return poly.length / 1000.0


def element_qty(cat, item):
    """返回 (体积 m3, 模板接触面积 m2, 依据串)"""
    h = height_m(item)
    if cat == "cushions":
        return area_m2(item["poly"]) * h, 0.0, "垫层: 面积×厚, 模板随基础外扩已含"
    if cat in ("raft", "slabs", "floors", "roof_buildups", "aprons", "steps"):
        return area_m2(item["poly"]) * h, area_m2(item["poly"]), "板类: 面积×厚; 模板按底面积"
    if cat in ("footings",):
        vol = 0.0
        for st in item.get("steps", []):
            vol += area_m2(st["poly"]) * ((st["z1"] - st["z0"]) / 1000.0)
        return vol, side_area_m2(item), "阶形独基: 逐阶面积×阶高; 模板按外周长×总高"
    if cat in ("columns", "pool_walls", "walls", "parapets"):
        return area_m2(item["poly"]) * h, side_area_m2(item), "竖向构件: 截面面积×高; 模板=周长×高"
    if cat == "beams":
        # 梁按矩形截面挤出: 模板 = 底模 + 两侧模(按周长近似)
        return area_m2(item["poly"]) * h, poly_perimeter_m(item["poly"]) * h, "梁: 截面面积×净长; 模板=周长×梁高"
    return area_m2(item["poly"]) * h, 0.0, "其余: 面积×高"


def build(spec_path, out_path):
    spec = sc.load_spec(spec_path)
    resolved = sc.resolve_geometry(spec)
    probe = sc.run_spatial_probe(resolved)
    rows = []
    sums = {}
    for key, cat, grade, vertical in CATS:
        for item in resolved.get(key, []) or []:
            vol, form, basis = element_qty(key if key != "footings" else "footings", item)
            eid = "%s/%s" % (key, item.get("id", "?"))
            rows.append({"element_id": eid, "category": cat, "material_grade": grade, "unit": "m3",
                         "net_qty": round(vol, 4), "formwork_m2": round(form, 4),
                         "formula_trace": basis})
            sums[cat] = round(sums.get(cat, 0.0) + vol, 4)
    openings = resolved.get("openings", []) or []
    o_area = 0.0
    for op in openings:
        poly = op.get("poly")
        if poly is not None:
            o_area += area_m2(poly)
    if openings:
        rows.append({"element_id": "openings/all", "category": "05门窗-洞口", "material_grade": "",
                     "unit": "m2", "net_qty": round(o_area, 4), "formwork_m2": 0.0,
                     "formula_trace": "%d 樘, 洞口面积合计" % len(openings)})
    total_conc = round(sum(sums.values()), 4)
    takeoff = probe.get("takeoff", {}) or {}
    ledger = {"spec": os.path.basename(spec_path), "rows": rows,
              "summary_m3": sums, "concrete_total_m3": total_conc,
              "openings": len(openings), "opening_area_m2": round(o_area, 4),
              "probe_takeoff": takeoff, "probe_verdict": probe.get("verdict")}
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=1)
    bad = 0
    for k, v in sorted(sums.items()):
        print("QTO %-24s %10.4f m3" % (k, v))
    print("QTO 混凝土合计 %.4f m3 | 洞口 %d 樘 %.2f m2 | 探针 %s" %
          (total_conc, len(openings), o_area, probe.get("verdict")))
    ref = takeoff.get("raft_m3")
    if ref:
        got = sums.get("01基础-筏板", 0.0)
        ok = abs(got - ref) <= max(0.001, ref * 0.001)
        print("QTO 对探针 raft_m3: 本层 %.4f vs 探针 %.4f %s" % (got, ref, "OK" if ok else "FAIL"))
        bad += 0 if ok else 1
    print("QTO_ALL %s -> %s" % ("PASS" if bad == 0 else "FAIL %d" % bad, out_path))
    return bad


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", default=os.path.join(here, "data", "ub3s-spec.json"))
    ap.add_argument("--out", default=os.path.join(here, "data", "qto-ledger-3s.json"))
    a = ap.parse_args()
    return 1 if build(a.spec, a.out) else 0


if __name__ == "__main__":
    sys.exit(main())
