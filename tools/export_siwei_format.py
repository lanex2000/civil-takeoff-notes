# -*- coding: utf-8 -*-
"""export_siwei_format.py — 按斯维尔清单版式(参照 泰运荣达-措施费清单.xlsx)出两项目分账表

做什么: 读 参考资料/PJ-AB五栋IFC4新口径造价汇总表.csv 的汇总段与分部分项明细段,
        按 单体 出工作表, 每表三节: 分部分项 -> 总价措施 -> 单价措施, 末尾合计;
        列位沿用参照件: A 序号(C段/C目/C计) C 编码 D 名称 E 工程量 G 单位/费率 H 单价 I 合价 U 备注
入口: python -X utf8 tools/export_siwei_format.py
判据: 每表 合计 == 分部分项小计 + 总价措施小计 + 单价措施小计; 与 CSV 汇总段该栋含税前的(分部分项+措施)勾稽
变更: 2026-12-09 建立. 起因: 大人要求版式对齐泰运荣达那份, 便于直接导计价软件
踩过: 参照件里 C计 行用 G 列存费率(0.0011)、安全文明拆成 4 个计行; 本表沿用该写法, 计行 E 列放计算式
"""
import argparse
import csv
import io
import json
import os

import openpyxl
from openpyxl.styles import Font

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = [
    ("PJ-A-三栋造价汇总.xlsx", ["1#厂房", "2#综合楼", "3#门卫室及设备用房"], "PJ-A"),
    ("PJ-B-两栋造价汇总.xlsx", ["8#门卫室", "9#门卫室"], "PJ-B"),
]


def read_sections(path):
    sections, title, rows = [], None, []
    with io.open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if line.startswith("==="):
                if title is not None:
                    sections.append((title, rows))
                title, rows = line.strip("= ").strip(), []
            elif line.strip():
                rows.append(next(csv.reader([line])))
    if title is not None:
        sections.append((title, rows))
    return sections


def line(seq=None, code=None, name=None, qty=None, unit=None, price=None, money=None, note=None):
    """按参照件列位落值: A序号 C编码 D名称 E工程量 G单位 H单价 I合价 U备注
    踩过: 原先用 zip 位置映射, 元组长度不一致时整体错列(名称跑到 D、编码跑到 C 前一格)
    """
    r = [None] * 21
    r[0], r[2], r[3], r[4], r[6], r[7], r[8], r[20] = seq, code, name, qty, unit, price, money, note
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=os.path.join(HERE, "参考资料", "PJ-AB五栋IFC4新口径造价汇总表.csv"))
    ap.add_argument("--rates", default=os.path.join(HERE, "data", "measure-rates.json"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()

    sections = read_sections(a.csv)
    summ_rows = sections[0][1][1:]
    detail_rows = sections[1][1][1:] if len(sections) > 1 else []
    with io.open(a.rates, encoding="utf-8") as f:
        rates = json.load(f)

    head_sum = sections[0][1][0]
    i_area, i_fbfx, i_gen, i_unit, i_fee, i_tax, i_total = (
        head_sum.index("建筑面积(m2)"), head_sum.index("分部分项(元)"),
        head_sum.index("总价措施6.35%(元)"), head_sum.index("单价措施(元)"),
        head_sum.index("规费23%(元)"), head_sum.index("税金9%(元)"), head_sum.index("含税合计(元)"))
    meta = {r[0]: r for r in summ_rows if r}

    os.makedirs(a.out_dir, exist_ok=True)
    rc = 0
    for fn, blds, tag in PROJECTS:
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        ws0 = wb.create_sheet("汇总")
        ws0.append(["单体", "建筑面积(m2)", "分部分项(元)", "总价措施(元)", "单价措施(元)",
                    "规费(元)", "税金(元)", "含税合计(元)", "单方(元/m2)"])
        for c in ws0[1]:
            c.font = Font(bold=True)
        for b in blds:
            ws0.append([b, float(meta[b][i_area]), float(meta[b][i_fbfx]), float(meta[b][i_gen]),
                        float(meta[b][i_unit]), float(meta[b][i_fee]), float(meta[b][i_tax]),
                        float(meta[b][i_total]),
                        round(float(meta[b][i_total]) / float(meta[b][i_area]), 2)])
        for col, w in zip("ABCDEFGHI", (24, 14, 16, 16, 14, 12, 14, 18, 14)):
            ws0.column_dimensions[col].width = w

        for b in blds:
            ws = wb.create_sheet(b[:28])
            rows = []
            # 段0 分部分项
            rows.append(line(seq="C段0", name="分部分项工程", note="分部分项"))
            n = 0
            sub_total = 0.0
            for d in detail_rows:
                if not d or d[0] != b:
                    continue
                n += 1
                name, code, unit, qty, price, money = d[1], d[2], d[3], d[4], d[5], d[6]
                sub_total += float(money)
                rows.append(line(seq="C目%d" % n, code=code, name=name, qty=float(qty), unit=unit,
                                  price=float(price), money=float(money), note=d[7] if len(d) > 7 else ""))
            rows.append(line(seq="C段0", name="小计", money=round(sub_total, 2)))
            # 段1 总价措施(安全文明拆 4 计行, 沿用参照件写法)
            rows.append(line(seq="C段1", name="总价措施项目清单", note="总价措施项目"))
            general = [g for g in rates.get("general", [])]
            safe = [g for g in general if "安全" in g["name"] or "文明" in g["name"] or "环境" in g["name"] or "临时" in g["name"]]
            others = [g for g in general if g not in safe]
            gen_total = 0.0
            if safe:
                amt = round(sum(sub_total * float(g["rate"]) for g in safe), 2)
                gen_total += amt
                rows.append(line(seq="C目%d" % (n + 1), code="11707001001", name="安全文明施工费", qty=1, unit="项", price=amt, money=amt, note="安全文明施工费"))
                for k, g in enumerate(safe, 1):
                    sub_amt = round(sub_total * float(g["rate"]), 2)
                    rows.append(line(seq="C计%d" % k, code="①②③④"[k - 1], name=g["name"],
                                      qty="不含总价措施税前工程造价*费率", unit=float(g["rate"]),
                                      price=sub_amt, money=sub_amt, note=g["name"]))
                n += 1
            for g in others:
                amt = round(sub_total * float(g["rate"]), 2)
                gen_total += amt
                n += 1
                rows.append(line(seq="C目%d" % n, code=g["code"], name=g["name"], qty=1, unit="项", price=amt, money=amt, note=g["name"]))
            rows.append(line(seq="C段1", name="小计", money=round(gen_total, 2)))
            # 段2 单价措施
            rows.append(line(seq="C段2", name="单价措施项目清单", note="单价措施项目"))
            unit_total = 0.0
            area = float(meta[b][i_area])
            eave = {"1#厂房": 12.0, "2#综合楼": 18.85, "3#门卫室及设备用房": 3.0,
                    "8#门卫室": 3.8, "9#门卫室": 3.8}[b]
            for si, u in enumerate(rates.get("unit_priced", []), 1):
                rate = float(u.get("rate") or 0)
                sub = u.get("sub", "")
                if u.get("tiers"):
                    tiers = sorted(u["tiers"], key=lambda x: float(x["max_eave_m"]))
                    hit = [t for t in tiers if eave <= float(t["max_eave_m"])] or tiers[-1:]
                    rate, sub = float(hit[0]["rate"]), hit[0].get("sub", "")
                amt = round(area * rate, 2)
                unit_total += amt
                rows.append(line(seq="C段2.%d" % si, name=u["name"]))
                n += 1
                rows.append(line(seq="C目%d" % n, code=u["code"], name=u["name"], qty=area, unit="m2",
                                  price=rate, money=amt, note="檐高 %.2f m, 定额 %s" % (eave, sub)))
                rows.append(line(seq="C段2.%d" % si, name="小计", money=round(amt, 2)))
            rows.append(line(seq="C段2", name="小计", money=round(unit_total, 2)))
            grand = round(sub_total + gen_total + unit_total, 2)
            rows.append(line(name="合计", money=grand))
            for r in rows:
                ws.append(r)
            for c in ws[1]:
                c.font = Font(bold=True)
            for col, w in zip("ACDEGHIU", (10, 16, 30, 12, 10, 12, 14, 26)):
                ws.column_dimensions[col].width = w
            # 判据: 合计 == 三段之和, 且与 CSV 汇总段对齐(容差 1 元)
            csv_grand = float(meta[b][i_fbfx]) + float(meta[b][i_gen]) + float(meta[b][i_unit])
            ok = abs(grand - csv_grand) < 1.0
            print("%-20s 合计 %12.2f | CSV %12.2f | %s" % (b, grand, csv_grand, "OK" if ok else "DIFF"))
            if not ok:
                rc = 1
        out = os.path.join(a.out_dir, fn)
        wb.save(out)
        print("WRITTEN", out, wb.sheetnames)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
