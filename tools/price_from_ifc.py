# -*- coding: utf-8 -*-
"""price_from_ifc.py — 用 Neon 064 的 IFC4 精确实体算量重建五栋清单组价

做什么: 读 参考资料/PJ-AB五栋IFC4精确算量汇总表.csv(单体×IFC类×材质 净体积/面积),
        按 data/ifc-quantity-map.json 映射到清单项+定额子目, 到 data/quota.db 取 基价+管理费+利润,
        加 单价措施(脚手架按檐高分档/垂直运输) 与 总价措施(data/measure-rates.json 官方率),
        出 priced JSON 与原生数值 Excel
入口: python -X utf8 tools/price_from_ifc.py --out-xlsx deliverables/cost/PJ-AB-五栋清单组价.xlsx
判据: 每条清单项都能指到 CSV 的一行; 套不到定额的进缺价清单并计 0 元; 合计 = 分部分项+措施+地区人工费调整+税
变更: 2026-12-09 建立. 起因: 模型与算量已改以 Neon 064 为准, 旧口径台账按令清出, 需按新量重算
变更: 2026-12-09 规费 23% 改地区人工费调整 5.47%(2025 口径), 与 cost_audit/pricing_engine 同源; 依据 参考资料/089
踩过: 定额单位多是 10m3/100m2, 折算按 单位系数 除, 不是乘; 面积类清单(地坪/屋面/门窗)必须取 CSV 的"截面/底面积累计"列
"""
import argparse
import csv
import io
import json
import os
import sqlite3

import openpyxl
from openpyxl.styles import Font

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LABOR_ADJ_RATE = 0.0547   # 2025 口径: 地区人工费调整, 旧 23% 规费已清, 见 参考资料/089
TAX_RATE = 0.09


def unit_scale(u):
    """定额单位 -> 折算系数(基本单位/定额单位)"""
    u = (u or "").strip()
    for p, k in (("100", 100.0), ("10", 10.0)):
        if u.startswith(p):
            return k
    return 1.0


def sub_row(con, year, code):
    r = con.execute("SELECT code,name,unit,base_price,labor,mgmt,profit FROM subitems "
                    "WHERE year=? AND code=?", (str(year), code)).fetchone()
    if not r:
        raise SystemExit("定额子目未命中: %s/%s" % (year, code))
    return r


def load_rules():
    with io.open(os.path.join(HERE, "data", "ifc-quantity-map.json"), encoding="utf-8") as f:
        m = json.load(f)
    rules = {}
    for r in m["rules"]:
        if r.get("skip"):
            continue
        rules[r["key"]] = r
    return rules, m


def build_rows(csv_path, rules, m):
    """CSV 每行 -> 清单项; 未命中映射的按材质关键字判缺价"""
    out, missing = [], []
    with io.open(csv_path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            bld = r["单体"]
            key = "%s|%s" % (r["IFC构件类"], r["材质名称"])
            vol = float(r["实测净体积(m3)"] or 0)
            area = float(r["截面/底面积累计(m2)"] or 0)
            steel = float(r["折算钢材重量(t,按7.85t/m3)"] or 0) if r["折算钢材重量(t,按7.85t/m3)"] else 0.0
            rule = rules.get(key)
            if rule is None:
                # 065 更正: CSV 末列是 实体体积x7.85 的粗折算, 与第 9 条铁律相悖(檩条虚胖近 20 倍)
                # 钢构吨位一律不用它, 改由 map.steel_override 按台账/线重给
                mm = "钢材" if steel else ("面积" if area and not vol else "体积")
                missing.append({"building": bld, "key": key, "kind": mm,
                                "steel_t": 0.0, "vol": vol, "area": area})
                continue
            qty = vol if rule["field"] == "vol" else area
            out.append({"building": bld, "key": key, "rule": rule, "qty": qty, "steel_t": steel})
    return out, missing


def price(rows, missing, con, year, m):
    items = []
    for it in rows:
        rule = it["rule"]
        bld = it["building"]
        if rule.get("material_only"):
            items.append({"building": bld, "boq_code": rule["boq_code"], "boq_name": rule["boq_name"],
                          "feature": "缺价待询: %s" % it["key"], "unit": rule["unit"],
                          "qty": round(it["qty"], 4), "sub_code": "MARKET", "sub_name": "市场价项(待询价)",
                          "unit_price": 0.0, "money": 0.0, "labor_money": 0.0, "verified": "缺价"})
            continue
        code, name, unit, base, labor, mgmt, profit = sub_row(con, year, rule["sub_code"])
        full = (base or 0) + (mgmt or 0) + (profit or 0)
        sc = unit_scale(unit)
        sub_qty = it["qty"] / sc
        items.append({"building": bld, "boq_code": rule["boq_code"], "boq_name": rule["boq_name"],
                      "feature": rule.get("note", "") or it["key"], "unit": rule["unit"],
                      "qty": round(it["qty"], 4), "sub_code": code, "sub_name": name,
                      "unit_price": round(full / sc, 4), "money": round(sub_qty * full, 2),
                      "labor_money": round(sub_qty * (labor or 0), 2), "verified": "定额基价实测"})
    # 钢构吨位: 有 steel_override 的栋一律按台账/线重(单一真源), 其余栋才回落到 CSV 折算列
    for bld, rows_ in (m.get("steel_override") or {}).items():
        for r in rows_:
            items.append({"building": bld, "boq_code": "01B001", "boq_name": "钢材(%s)" % r["name"].split("(")[0],
                          "feature": "缺价待询: " + r["name"], "unit": "t",
                          "qty": round(float(r["t"]), 4), "sub_code": "STEEL",
                          "sub_name": "钢材制作安装(待询价)", "unit_price": 0.0, "money": 0.0,
                          "labor_money": 0.0, "verified": "缺价(台账口径)"})
    by_steel = {}
    for x in missing:
        if x["steel_t"] > 0 and x["building"] not in (m.get("steel_override") or {}):
            b = by_steel.setdefault(x["building"], [0.0, []])
            b[0] += x["steel_t"]
            b[1].append(x["key"].split("|")[1])
    for bld, (t, names) in by_steel.items():
        items.append({"building": bld, "boq_code": "01B001", "boq_name": "钢材(钢构/檩条/骨架)",
                      "feature": "缺价待询: " + "、".join(sorted(set(names))), "unit": "t",
                      "qty": round(t, 4), "sub_code": "STEEL", "sub_name": "钢材制作安装(待询价)",
                      "unit_price": 0.0, "money": 0.0, "labor_money": 0.0, "verified": "缺价"})
    # 其余缺价(构件/门/石板等)按原始单位单列
    for x in missing:
        if x["steel_t"] > 0:
            continue
        unit = "m3" if x["vol"] else "m2"
        qty = x["vol"] if x["vol"] else x["area"]
        items.append({"building": x["building"], "boq_code": "01B002", "boq_name": "其他缺价项",
                      "feature": "缺价待询: %s" % x["key"], "unit": unit,
                      "qty": round(qty, 4), "sub_code": "MARKET", "sub_name": "市场价项(待询价)",
                      "unit_price": 0.0, "money": 0.0, "labor_money": 0.0, "verified": "缺价"})
    # 补录项: CSV 未建但台账/图纸明确的量(1# 地坪垫层、桩成孔)
    for s in (m.get("supplements") or []):
        code, name, unit, base, labor, mgmt, profit = sub_row(con, year, s["sub_code"])
        full = (base or 0) + (mgmt or 0) + (profit or 0)
        sc = unit_scale(unit)
        sub_qty = float(s["qty"]) / sc
        items.append({"building": s["building"], "boq_code": s["boq_code"], "boq_name": s["boq_name"],
                      "feature": s.get("note", "台账补录"), "unit": s["unit"], "qty": round(float(s["qty"]), 4),
                      "sub_code": code, "sub_name": name, "unit_price": round(full / sc, 4),
                      "money": round(sub_qty * full, 2), "labor_money": round(sub_qty * (labor or 0), 2),
                      "verified": "台账补录"})
    return items


def measures(items, m, bld_area):
    """单价措施(脚手架按檐高/垂直运输) + 总价措施(官方费率, 基数为分部分项合价)"""
    out = []
    mr = m
    with io.open(os.path.join(HERE, "data", "measure-rates.json"), encoding="utf-8") as f:
        rates = json.load(f)
    for bld, area in bld_area.items():
        eave = m["buildings"][bld]["eave_m"]
        sub_total = sum(i["money"] for i in items if i["building"] == bld)
        for u in rates.get("unit_priced", []):
            rate = float(u.get("rate") or 0)
            sub = u.get("sub", "")
            if u.get("tiers"):
                tiers = sorted(u["tiers"], key=lambda x: float(x["max_eave_m"]))
                hit = [t for t in tiers if eave <= float(t["max_eave_m"])] or tiers[-1:]
                rate, sub = float(hit[0]["rate"]), hit[0].get("sub", "")
            amt = round(area * rate, 2)
            out.append({"building": bld, "boq_code": u["code"], "boq_name": u["name"],
                        "feature": "按建筑面积 %.2f m2 × %.2f 元/m2 (%s)" % (area, rate, sub),
                        "unit": "m2", "qty": area, "sub_code": "MEASURE_UNIT", "sub_name": u["name"],
                        "unit_price": rate, "money": amt, "labor_money": 0.0, "verified": "四川2025措施库"})
        for g in rates.get("general", []):
            amt = round(sub_total * float(g["rate"]), 2)
            out.append({"building": bld, "boq_code": g["code"], "boq_name": g["name"],
                        "feature": "费率 %.4f%% × 分部分项 %.2f" % (float(g["rate"]) * 100, sub_total),
                        "unit": "项", "qty": 1.0, "sub_code": "MEASURE", "sub_name": g["name"],
                        "unit_price": amt, "money": amt, "labor_money": 0.0, "verified": "官方费率 6.35%"})
    return out


def write_xlsx(items, meas, bld_area, out_path, missing):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "分部分项"
    head = ["单体", "清单编码", "清单名称", "特征", "单位", "工程量", "定额编码", "定额名称", "综合单价", "合价"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
    for it in items:
        ws.append([it["building"], it["boq_code"], it["boq_name"], it["feature"], it["unit"],
                   it["qty"], it["sub_code"], it["sub_name"], it["unit_price"], it["money"]])
    ws2 = wb.create_sheet("措施项目")
    ws2.append(["单体", "清单编码", "名称", "特征", "单位", "工程量", "单价", "合价"])
    for c in ws2[1]:
        c.font = Font(bold=True)
    for it in meas:
        ws2.append([it["building"], it["boq_code"], it["boq_name"], it["feature"], it["unit"],
                    it["qty"], it["unit_price"], it["money"]])
    ws3 = wb.create_sheet("汇总")
    ws3.append(["单体", "分部分项", "单价+总价措施", "小计", "地区人工费调整(人工×5.47%)", "税金(9%)", "含税合计", "建筑面积", "单方"])
    for c in ws3[1]:
        c.font = Font(bold=True)
    tot = [0.0] * 6
    for bld, area in bld_area.items():
        a = round(sum(i["money"] for i in items if i["building"] == bld), 2)
        b = round(sum(i["money"] for i in meas if i["building"] == bld), 2)
        labor = round(sum(i["labor_money"] for i in items if i["building"] == bld), 2)
        fee = round(labor * LABOR_ADJ_RATE, 2)
        tax = round((a + b + fee) * TAX_RATE, 2)
        total = round(a + b + fee + tax, 2)
        ws3.append([bld, a, b, round(a + b, 2), fee, tax, total, area, round(total / area, 2) if area else 0])
        for k, v in enumerate([a, b, round(a + b, 2), fee, tax, total]):
            tot[k] += v
    ws3.append(["合计"] + [round(x, 2) for x in tot] + ["", ""])
    ws4 = wb.create_sheet("缺价清单")
    ws4.append(["单体", "IFC类|材质", "单位", "工程量", "说明"])
    for x in missing:
        ws4.append([x["building"], x["key"], "t" if x["steel_t"] else ("m3" if x["vol"] else "m2"),
                    round(x["steel_t"] or x["vol"] or x["area"], 4), "库内无成品价, 计 0 元待询价"])
    for c, w in zip("ABCDEFGHI", (22, 14, 26, 46, 8, 12, 12, 26, 12)):
        for s in (ws, ws2, ws3, ws4):
            s.column_dimensions[c].width = w
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    wb.save(out_path)
    return tot


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=os.path.join(HERE, "参考资料", "PJ-AB五栋IFC4精确算量汇总表.csv"))
    ap.add_argument("--quota", default=os.path.join(HERE, "data", "quota.db"))
    ap.add_argument("--year", default="2025")
    ap.add_argument("--out-xlsx", default=os.path.join(HERE, "deliverables", "cost", "PJ-AB-五栋清单组价.xlsx"))
    ap.add_argument("--out-json", default=os.path.join(HERE, "data", "priced-from-ifc.json"))
    a = ap.parse_args()
    rules, m = load_rules()
    rows, missing = build_rows(a.csv, rules, m)
    con = sqlite3.connect(a.quota)
    items = price(rows, missing, con, a.year, m)
    bld_area = {b: v["area_m2"] for b, v in m["buildings"].items()}
    meas = measures(items, m, bld_area)
    tot = write_xlsx(items, meas, bld_area, a.out_xlsx, missing)
    with io.open(a.out_json, "w", encoding="utf-8") as f:
        json.dump({"items": items, "measures": meas, "missing": missing,
                   "totals": {"分部分项": round(tot[0], 2), "措施": round(tot[1], 2),
                              "规费": round(tot[3], 2), "税金": round(tot[4], 2),
                              "含税合计": round(tot[5], 2)}}, f, ensure_ascii=False, indent=1)
    print("清单项 %d | 措施项 %d | 缺价 %d" % (len(items), len(meas), len(missing)))
    print("分部分项 %.2f | 措施 %.2f | 规费 %.2f | 税金 %.2f | 含税合计 %.2f" %
          (tot[0], tot[1], tot[3], tot[4], tot[5]))
    print("WRITTEN", a.out_xlsx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
