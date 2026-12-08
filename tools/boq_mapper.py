# -*- coding: utf-8 -*-
"""boq_mapper.py — 工程量台账 → 清单项 + 定额子目(规则表驱动)

做什么: 读 qto_ledger.json 与 mapping_rules.json, 按规则把每个分类绑到 清单编码 + 定额子目 + 单位折算系数, 出 boq_ledger.json; 量纲不兼容直接报错阻断
入口: python tools/boq_mapper.py --qto <ledger.json> --rules data/mapping_rules.json --quota data/quota.db --year 2025 --out data/boq-ledger-3s.json
      python tools/boq_mapper.py --list 独立基础 --quota data/quota.db --year 2025
判据: 每条清单项都能在 quota.db 命中子目; 折算系数由 单位量纲 推出且与规则声明一致; 否则非零
变更: 2026-12-08 建立. 起因: 临场手填定额号会抄错, 规则表沉淀一次可复用
踩过: 定额单位多为 10m3/100m2, 折算是 0.1/0.01 而不是 1; 体积→面积必须显式给厚度, 不许默认
"""
import argparse
import json
import os
import sqlite3
import sys

# 定额单位 → (量纲, 折算到基本单位的系数)
UNIT_DIM = {
    "m3": ("volume", 1.0), "10m3": ("volume", 10.0), "100m3": ("volume", 100.0),
    "m2": ("area", 1.0), "10m2": ("area", 10.0), "100m2": ("area", 100.0),
    "m": ("length", 1.0), "10m": ("length", 10.0), "100m": ("length", 100.0),
    "t": ("mass", 1.0), "kg": ("mass", 0.001), "10t": ("mass", 10.0),
    "樘": ("count", 1.0), "个": ("count", 1.0), "套": ("count", 1.0),
}


def dim_of(unit):
    key = (unit or "").strip().lower()
    if key not in UNIT_DIM:
        raise SystemExit("未知单位: %r" % unit)
    return UNIT_DIM[key]


def quota_row(db, year, code):
    con = sqlite3.connect(db)
    try:
        return con.execute(
            "SELECT code,name,unit,base_price,labor,material,machine,mgmt,profit FROM subitems WHERE year=? AND code=?",
            (str(year), code)).fetchone()
    finally:
        con.close()


def search(db, year, kw, limit=12):
    con = sqlite3.connect(db)
    try:
        return con.execute(
            "SELECT code,name,unit,base_price,labor FROM subitems WHERE year=? AND (code LIKE ? OR name LIKE ?) ORDER BY code LIMIT ?",
            (str(year), "%" + kw + "%", "%" + kw + "%", limit)).fetchall()
    finally:
        con.close()


def build(qto_path, rules_path, db, year, out_path):
    with open(qto_path, encoding="utf-8") as f:
        qto = json.load(f)
    with open(rules_path, encoding="utf-8") as f:
        rules = json.load(f)["rules"]
    by_cat = {}
    for r in qto["rows"]:
        by_cat.setdefault(r["category"], []).append(r)
    used = set()
    items = []
    errs = []
    for rule in rules:
        cat = rule["qto_category"]
        field = rule.get("qto_field", "net_qty")
        qty = sum(float(r.get(field) or 0.0) for r in by_cat.get(cat, []))
        if qty <= 0:
            continue  # 该栋没有这个分类(如 8# 无筏板/池墙), 属正常; 未挂清单的分类由 orphan 检查兜底
        used.add(cat)
        sub = quota_row(db, year, rule["sub_code"])
        if not sub:
            errs.append("定额子目未命中 %s/%s (%s)" % (year, rule["sub_code"], cat))
            continue
        boq_dim, boq_scale = dim_of(rule["boq_unit"])
        sub_dim, sub_scale = dim_of(sub[2])
        if boq_dim != sub_dim:
            if not rule.get("thickness_m"):
                errs.append("量纲不兼容且未声明厚度: %s %s -> 定额 %s" % (cat, rule["boq_unit"], sub[2]))
                continue
            qty = qty * float(rule["thickness_m"])
            boq_dim = sub_dim
        # 定额工程量 = 基本单位量 / 定额单位系数
        sub_qty = qty * boq_scale / sub_scale
        items.append({"boq_code": rule["boq_code"], "boq_name": rule["boq_name"],
                      "feature": rule.get("feature", ""), "boq_unit": rule["boq_unit"],
                      "boq_qty": round(qty, 4), "sub_code": sub[0], "sub_name": sub[1],
                      "sub_unit": sub[2], "sub_qty": round(sub_qty, 6),
                      "base_price": sub[3], "labor": sub[4], "qto_category": cat,
                      "source_field": field})
    # 钢构与非结构装饰量: 有量无定额子目(或需市场询价), 单列并亮缺价
    MATERIAL_ONLY_PREFIX = ("08钢构-", "05装饰-", "04屋面-防水", "06内部-地坪面层", "05门窗-门窗合计")
    for cat in list(by_cat):
        if cat in used or not cat.startswith(MATERIAL_ONLY_PREFIX):
            continue
        qty = sum(float(r.get("net_qty") or 0.0) for r in by_cat[cat])
        if qty <= 0:
            continue
        used.add(cat)
        unit = by_cat[cat][0].get("unit", "t")
        items.append({"boq_code": "01B001", "boq_name": cat, "feature": "%s, 按市场价询价" % cat,
                      "boq_unit": unit, "boq_qty": round(qty, 4), "sub_code": "STEEL" if unit == "t" else "MARKET",
                      "sub_name": "钢构材料与安装(待询价)" if unit == "t" else "市场价项(待询价)",
                      "sub_unit": unit, "sub_qty": round(qty, 4),
                      "base_price": 0.0, "labor": 0.0, "qto_category": cat,
                      "source_field": "net_qty", "material_only": True})

    orphan = [c for c in by_cat if c not in used]
    if orphan:
        errs.append("孤儿分类(未挂清单): " + ",".join(sorted(orphan)))
    out = {"spec": qto.get("spec"), "year": str(year), "items": items, "errors": errs}
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    for it in items:
        print("BOQ %-12s %-28s %10.4f %-6s -> %s %-22s %10.4f %s" %
              (it["boq_code"], it["boq_name"], it["boq_qty"], it["boq_unit"],
               it["sub_code"], it["sub_name"], it["sub_qty"], it["sub_unit"]))
    for e in errs:
        print("BOQ_FAIL " + e)
    print("BOQ_ALL %s 项=%d -> %s" % ("PASS" if not errs else "FAIL %d" % len(errs), len(items), out_path))
    return len(errs)


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--qto", default=os.path.join(here, "data", "qto-ledger-3s.json"))
    ap.add_argument("--rules", default=os.path.join(here, "data", "mapping_rules.json"))
    ap.add_argument("--quota", default=os.path.join(here, "data", "quota.db"))
    ap.add_argument("--year", default="2025")
    ap.add_argument("--out", default=os.path.join(here, "data", "boq-ledger-3s.json"))
    ap.add_argument("--list", default=None)
    ap.add_argument("--code", default=None)
    a = ap.parse_args()
    if a.code:
        row = quota_row(a.quota, a.year, a.code)
        print("code=%s name=%s unit=%s base=%s labor=%s mat=%s mach=%s mgmt=%s profit=%s" % (row if row else ("未命中",) * 9))
        return 0
    if a.list:
        for row in search(a.quota, a.year, a.list):
            print("%-8s %-30s %-6s %9.2f 人工 %8.2f" % row)
        return 0
    return 1 if build(a.qto, a.rules, a.quota, a.year, a.out) else 0


if __name__ == "__main__":
    sys.exit(main())
