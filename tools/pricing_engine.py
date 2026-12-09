# -*- coding: utf-8 -*-
"""pricing_engine.py — 清单 → 定额基价组价(纯数值, 不查人情)

做什么: 读 boq_ledger.json, 到 quota.db 取子目 基价+管理费+利润+人工费, 算 单价/合价/规费/税金, 出 priced_ledger.json
入口: python tools/pricing_engine.py --boq data/boq-ledger-3s.json --quota data/quota.db --year 2025 --out data/priced-ledger-3s.json
判据: 每项都有 单价/合价/人工费; 合计 = 分部分项+规费+税金; 缺价或假定项必须在 missing_prices 里亮灯
变更: 2026-12-08 建立; 2026-12-09 单价措施(脚手架/垂直运输/超高)由交付脚本的硬编码估算改为按 measure-rates.json 计入本台账
踩过: 定额基价不含管理费与利润(实测 AE0001 3832.98=人工1041.35+材2763.91+机27.72), 组价必须加回两项
踩过: 超高施工增加原在 make_deliverable_xlsx 里按"2# 一律加 4.97 元/m2"硬判, 2# 檐高实为 18.85m 未达 20m 阈值, 属多计; 现改由檐高规则判定
踩过: 单价措施金额必须进 subtotal 才会被 9% 税金覆盖, 挂在 Excel 侧只加 money*1.09 是重复近似
变更: 2026-12-09 规费 23% 改 2025 口径地区人工费调整 5.47%(规费并入综合单价), 与 cost_audit 同源; 依据 参考资料/089
"""
import argparse
import json
import os
import sqlite3
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)
import boq_mapper as bm

LABOR_ADJ_RATE = 0.0547    # 地区人工费调整 = 定额人工费 × 5.47% (2025 口径: 规费并入综合单价; 旧 23% 无库内依据, 见 参考资料/089)
TAX_RATE = 0.09            # 增值税 9% (实测)
REBAR_KG_PER_M3 = 120.0    # 钢筋含钢量系数 assumed, 待平法解析替换
REBAR_EXCLUDE_CATS = ("01基础-垫层",)  # 素混凝土垫层无筋, 不得计入含钢量基数
REBAR_SUB_CODE = "AE0240"  # 现浇构件钢筋 带肋 φ12~16
# 钢筋口径与定稿-3 对齐: 只对骨架混凝土(基础/柱/梁/板/池壁)计, 围护与女儿墙未计筋
SKELETON_CATS = ("01基础-筏板", "01基础-独基", "01基础-垫层", "02结构-柱",
                 "02结构-梁", "02结构-板", "02结构-池墙",
                 # 1# 直录的基础部位: 承台/短柱/灌注桩都带筋, 漏在外面钢筋会算成 0(2026-12-09 Neon 复核点出)
                 "01基础-承台", "01基础-短柱", "01基础-灌注桩")
REBAR_BOQ = ("010515001", "现浇构件钢筋", "t")
UNIT_MEASURE_CAT = "11措施-单价措施"
GENERAL_MEASURE_CAT = "11措施-总价措施"


def eave_height_m(spec):
    """檐高(m): 取 levels 的 rf_top/eave/wall_top/roof_top(出屋面楼梯间不计檐高)
    3# 实体的 z0/z1 存的是标高名而不是数值, 所以不能一律拿实体最高点当檐高
    """
    lv = spec.get("levels") or {}
    if isinstance(lv, dict):
        for k in ("rf_top", "eave", "wall_top", "roof_top"):
            v = lv.get(k)
            if isinstance(v, (int, float)):
                return float(v) / 1000.0
    tops = [e.get("z1") for k in ("walls", "slabs", "beams") for e in (spec.get(k) or [])
            if isinstance(e.get("z1"), (int, float))]
    return round(max(tops) / 1000.0, 3) if tops else 0.0


def sub_item(db, year, code):
    con = sqlite3.connect(db)
    try:
        row = con.execute("SELECT name,unit,base_price,labor,mgmt,profit FROM subitems WHERE year=? AND code=?",
                          (str(year), code)).fetchone()
    finally:
        con.close()
    if not row:
        raise SystemExit("定额子目未命中: %s/%s" % (year, code))
    return row


def price_items(items, db, year):
    priced = []
    for it in items:
        if it.get("fee_only"):
            # 总价措施费: 金额已按费率算好, 不再查定额
            priced.append(dict(it, unit_price=round(it["money"], 4), labor_per_unit=0.0,
                               money=round(it["money"], 2), labor_money=0.0, verified="总价措施费率(外部口径)"))
            continue
        if it.get("material_only"):
            # 钢构按吨位单列, 无定额子目: 金额记 0 并亮缺价, 绝不套混凝土子目充数
            priced.append(dict(it, unit_price=0.0, labor_per_unit=0.0, money=0.0,
                               labor_money=0.0, verified="缺价: 钢构询价待定"))
            continue
        name, unit, base, labor, mgmt, profit = sub_item(db, year, it["sub_code"])
        _, scale = bm.dim_of(unit)
        full_per_sub = (base or 0.0) + (mgmt or 0.0) + (profit or 0.0)
        unit_price = full_per_sub / scale
        labor_per_unit = (labor or 0.0) / scale
        money = it["sub_qty"] * full_per_sub
        priced.append(dict(it, unit_price=round(unit_price, 4),
                           labor_per_unit=round(labor_per_unit, 4),
                           money=round(money, 2),
                           labor_money=round(it["sub_qty"] * (labor or 0.0), 2),
                           verified="定额基价实测"))
    return priced


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--boq", default=os.path.join(here, "data", "boq-ledger-3s.json"))
    ap.add_argument("--quota", default=os.path.join(here, "data", "quota.db"))
    ap.add_argument("--spec", default=os.path.join(here, "data", "ub3s-spec.json"))
    ap.add_argument("--year", default="2025")
    ap.add_argument("--out", default=os.path.join(here, "data", "priced-ledger-3s.json"))
    a = ap.parse_args()
    with open(a.boq, encoding="utf-8") as f:
        boq = json.load(f)
    items = price_items(boq["items"], a.quota, a.year)
    # spec 在钢筋口径与单价措施两处都要用, 统一在开头读一次
    with open(a.spec, encoding="utf-8") as _f:
        _spec = json.load(_f)
    concrete_total = 0.0
    for it in boq["items"]:
        if (it["qto_category"] in SKELETON_CATS and it["qto_category"] not in REBAR_EXCLUDE_CATS
                and it.get("source_field", "net_qty") == "net_qty"):
            concrete_total += it["boq_qty"]
    # 有平法/台账实测钢筋量的栋(meta.rebar_t)一律用台账, 系数只作无台账时的兜底
    _meta = _spec.get("meta") or {}
    if _meta.get("rebar_t"):
        rebar_t = float(_meta["rebar_t"])
        _rebar_src = "台账实测 %s" % (_meta.get("rebar_source") or "meta.rebar_t")
        _rebar_feat = "台账钢筋量 %.2f t (%s)" % (rebar_t, _meta.get("rebar_source") or "")
    else:
        rebar_t = concrete_total * REBAR_KG_PER_M3 / 1000.0
        _rebar_src = "assumed 系数"
        _rebar_feat = "骨架含钢量 %.0f kg/m3 assumed (围护墙未计筋)" % REBAR_KG_PER_M3
    name, unit, base, labor, mgmt, profit = sub_item(a.quota, a.year, REBAR_SUB_CODE)
    _, scale = bm.dim_of(unit)
    rebar_item = {"boq_code": REBAR_BOQ[0], "boq_name": REBAR_BOQ[1], "feature": _rebar_feat,
                  "boq_unit": "t", "boq_qty": round(rebar_t, 4), "sub_code": REBAR_SUB_CODE,
                  "sub_name": name, "sub_unit": unit, "sub_qty": round(rebar_t / scale, 6),
                  "qto_category": "02结构-钢筋", "source_field": "coef",
                  "unit_price": round(((base or 0) + (mgmt or 0) + (profit or 0)) / scale, 4),
                  "labor_per_unit": round((labor or 0) / scale, 4),
                  "money": round(rebar_t / scale * ((base or 0) + (mgmt or 0) + (profit or 0)), 2),
                  "labor_money": round(rebar_t * (labor or 0), 2), "verified": _rebar_src}
    items.append(rebar_item)

    # 总价措施费: 费率来自 data/measure-rates.json(外部审核清单反解), 基数为分部分项合价
    _meas_path = os.path.join(here, "data", "measure-rates.json")
    measure_items = []
    if os.path.exists(_meas_path):
        with open(_meas_path, encoding="utf-8") as f:
            _meas = json.load(f)
        _base = round(sum(i["money"] for i in items), 2)
        for m in _meas.get("general", []):
            _amt = round(_base * float(m["rate"]), 2)
            measure_items.append({"boq_code": m["code"], "boq_name": m["name"],
                                  "feature": "费率 %.4f%% × 分部分项 %.2f" % (float(m["rate"]) * 100, _base),
                                  "boq_unit": "项", "boq_qty": 1.0, "sub_code": "MEASURE",
                                  "sub_name": m["name"], "sub_unit": "项", "sub_qty": 1.0,
                                  "base_price": 0.0, "labor": 0.0, "qto_category": "11措施-总价措施",
                                  "source_field": "rate", "fee_only": True,
                                  "unit_price": _amt, "money": _amt,
                                  "labor_per_unit": 0.0, "labor_money": 0.0,
                                  "verified": "总价措施费率(外部口径)"})
    items.extend(measure_items)

    # 单价措施: 脚手架/垂直运输按建筑面积计取, 超高按檐高阈值判定
    # 单价一律来自 measure-rates.json 的 unit_priced(外部反解占位), 不在脚本里硬编码
    _area = float((_spec.get("meta") or {})["gross_floor_area_m2"])
    _eave = eave_height_m(_spec)
    unit_items = []
    for m in _meas.get("unit_priced", []):
        _rate = float(m.get("rate") or 0.0)
        _sub = m.get("sub", "AR_RATE")
        _desc = "统一单价"
        if m.get("tiers"):
            # 脚手架按檐高分档: 取第一个够用的档, 全不中取最高档
            _tiers = sorted(m["tiers"], key=lambda x: float(x["max_eave_m"]))
            _hit = [t for t in _tiers if _eave <= float(t["max_eave_m"])] or _tiers[-1:]
            _rate = float(_hit[0]["rate"])
            _sub = _hit[0].get("sub", _sub)
            _desc = _hit[0].get("desc", "")
        _amt = round(_area * _rate, 2)
        unit_items.append({"boq_code": m["code"], "boq_name": m["name"],
                           "feature": "按建筑面积 %.2f m2 × %.2f 元/m2 (%s, %s)" % (_area, _rate, _desc, _sub),
                           "boq_unit": m.get("unit", "m2"), "boq_qty": _area,
                           "sub_code": "MEASURE_UNIT", "sub_name": m["name"],
                           "sub_unit": m.get("unit", "m2"), "sub_qty": _area,
                           "base_price": 0.0, "labor": 0.0, "qto_category": UNIT_MEASURE_CAT,
                           "source_field": "area_rate", "fee_only": True,
                           "unit_price": _rate, "money": _amt,
                           "labor_per_unit": 0.0, "labor_money": 0.0,
                           "verified": "四川2025 措施库单价(%s)" % _sub})
    # 支模超高(模板支撑高度超 3.6m 的部分)要逐层模板面积才成立, 本管线没有楼层剖分, 一律计 0 并亮灯
    # 严禁用建筑面积 x 4.97 充数: 那是 PJ-C 里柱支模超高 1m 的模板单价, 乘总建面会凭空多出十几万
    _uh = _meas.get("ultra_high") or {}
    _uh_amt = 0.0
    items.extend(unit_items)
    subtotal = round(sum(i["money"] for i in items), 2)
    labor_total = round(sum(i["labor_money"] for i in items), 2)
    fee = round(labor_total * LABOR_ADJ_RATE, 2)
    tax = round((subtotal + fee) * TAX_RATE, 2)
    total = round(subtotal + fee + tax, 2)
    missing = [
        {"item": "钢筋", "reason": "含钢量按 %.0f kg/m3 系数推定, 未做平法解析" % REBAR_KG_PER_M3},
        {"item": "屋面保温", "reason": "按炉渣混凝土子目假定, 材料牌号未定"},
        {"item": "木质门", "reason": "按复合板门扇假定, 门表规格未逐樘核"},
        {"item": "主材信息价调差", "reason": "market_prices.csv 未建, 全部按定额基价"},
        {"item": "支模超高", "reason": "模板支撑超 3.6m 部分(2# 首层 4.45m)需逐层模板面积分组, 现计 0"},
        {"item": "木质内门", "reason": "1# 内门 4 樘按成品门询价; 装饰册只有门扇子目, 无成品门"},
    ]
    out = {"spec": boq.get("spec"), "year": str(a.year), "items": items,
           "gross_floor_area_m2": _area, "eave_height_m": _eave, "ultra_high_money": _uh_amt,
           "subtotal": subtotal, "labor_total": labor_total, "regulatory_fee": fee,  # 键名沿用: make_deliverable_xlsx 按此取人工费调整额
           "tax": tax, "total_incl_tax": total, "labor_adj_rate": LABOR_ADJ_RATE,
           "tax_rate": TAX_RATE, "missing_prices": missing,
           "price_basis": "2025 定额基价 + 管理费 + 利润 (商品/现拌按子目原文), 未做信息价调差"}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    for it in items:
        print("PRICE %-10s %-22s %10.4f × %9.2f = %12.2f" % (it["boq_code"], it["boq_name"], it["boq_qty"], it["unit_price"], it["money"]))
    print("PRICE 分部分项 %.2f | 定额人工费 %.2f | 规费(23%%) %.2f | 税金(9%%) %.2f" % (subtotal, labor_total, fee, tax))
    print("PRICE_TOTAL 含税 %.2f" % total)
    for m in missing:
        print("MISSING_PRICE %s: %s" % (m["item"], m["reason"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
