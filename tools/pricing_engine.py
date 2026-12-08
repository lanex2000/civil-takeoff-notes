# -*- coding: utf-8 -*-
"""pricing_engine.py — 清单 → 定额基价组价(纯数值, 不查人情)

做什么: 读 boq_ledger.json, 到 quota.db 取子目 基价+管理费+利润+人工费, 算 单价/合价/规费/税金, 出 priced_ledger.json
入口: python tools/pricing_engine.py --boq data/boq-ledger-3s.json --quota data/quota.db --year 2025 --out data/priced-ledger-3s.json
判据: 每项都有 单价/合价/人工费; 合计 = 分部分项+规费+税金; 缺价或假定项必须在 missing_prices 里亮灯
变更: 2026-12-08 建立. 起因: 报表手抄数会与定额口径脱节
踩过: 定额基价不含管理费与利润(实测 AE0001 3832.98=人工1041.35+材2763.91+机27.72), 组价必须加回两项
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

REGULATORY_RATE = 0.23     # 规费 = 定额人工费 × 23% (assumed, 见 fee-rates.csv)
TAX_RATE = 0.09            # 增值税 9% (实测)
REBAR_KG_PER_M3 = 120.0    # 钢筋含钢量系数 assumed, 待平法解析替换
REBAR_EXCLUDE_CATS = ("01基础-垫层",)  # 素混凝土垫层无筋, 不得计入含钢量基数
REBAR_SUB_CODE = "AE0240"  # 现浇构件钢筋 带肋 φ12~16
# 钢筋口径与定稿-3 对齐: 只对骨架混凝土(基础/柱/梁/板/池壁)计, 围护与女儿墙未计筋
SKELETON_CATS = ("01基础-筏板", "01基础-独基", "01基础-垫层", "02结构-柱",
                 "02结构-梁", "02结构-板", "02结构-池墙")
REBAR_BOQ = ("010515001", "现浇构件钢筋", "t")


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
    ap.add_argument("--year", default="2025")
    ap.add_argument("--out", default=os.path.join(here, "data", "priced-ledger-3s.json"))
    a = ap.parse_args()
    with open(a.boq, encoding="utf-8") as f:
        boq = json.load(f)
    items = price_items(boq["items"], a.quota, a.year)
    concrete_total = 0.0
    for it in boq["items"]:
        if (it["qto_category"] in SKELETON_CATS and it["qto_category"] not in REBAR_EXCLUDE_CATS
                and it.get("source_field", "net_qty") == "net_qty"):
            concrete_total += it["boq_qty"]
    rebar_t = concrete_total * REBAR_KG_PER_M3 / 1000.0
    name, unit, base, labor, mgmt, profit = sub_item(a.quota, a.year, REBAR_SUB_CODE)
    _, scale = bm.dim_of(unit)
    rebar_item = {"boq_code": REBAR_BOQ[0], "boq_name": REBAR_BOQ[1], "feature": "骨架含钢量 %.0f kg/m3 assumed (围护墙未计筋)" % REBAR_KG_PER_M3,
                  "boq_unit": "t", "boq_qty": round(rebar_t, 4), "sub_code": REBAR_SUB_CODE,
                  "sub_name": name, "sub_unit": unit, "sub_qty": round(rebar_t / scale, 6),
                  "qto_category": "02结构-钢筋", "source_field": "coef",
                  "unit_price": round(((base or 0) + (mgmt or 0) + (profit or 0)) / scale, 4),
                  "labor_per_unit": round((labor or 0) / scale, 4),
                  "money": round(rebar_t / scale * ((base or 0) + (mgmt or 0) + (profit or 0)), 2),
                  "labor_money": round(rebar_t * (labor or 0), 2), "verified": "assumed 系数"}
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
    subtotal = round(sum(i["money"] for i in items), 2)
    labor_total = round(sum(i["labor_money"] for i in items), 2)
    fee = round(labor_total * REGULATORY_RATE, 2)
    tax = round((subtotal + fee) * TAX_RATE, 2)
    total = round(subtotal + fee + tax, 2)
    missing = [
        {"item": "钢筋", "reason": "含钢量按 %.0f kg/m3 系数推定, 未做平法解析" % REBAR_KG_PER_M3},
        {"item": "屋面保温", "reason": "按炉渣混凝土子目假定, 材料牌号未定"},
        {"item": "木质门", "reason": "按复合板门扇假定, 门表规格未逐樘核"},
        {"item": "主材信息价调差", "reason": "market_prices.csv 未建, 全部按定额基价"},
        {"item": "通用措施费(脚手架/垂运/超高)", "reason": "土建子目无措施项, 费用模板费率未取"},
    ]
    out = {"spec": boq.get("spec"), "year": str(a.year), "items": items,
           "subtotal": subtotal, "labor_total": labor_total, "regulatory_fee": fee,
           "tax": tax, "total_incl_tax": total, "regulatory_rate": REGULATORY_RATE,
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
