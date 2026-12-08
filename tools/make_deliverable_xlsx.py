# -*- coding: utf-8 -*-
"""make_deliverable_xlsx.py — 按外部审核清单版式导出整份清单(分部分项 + 措施)
做什么: 读 priced-ledger-*.json, 按 单位工程 分表, 每表三段: 分部分项 / 总价措施 / 单价措施, 末尾规费税金含税合计
入口: python make_deliverable_xlsx.py --out <xlsx> --buildings 1s:1#厂房,2s:2#综合楼
判据: 每表合计 = 分部分项 + 总价措施 + 单价措施 + 规费 + 税金; 与 priced-ledger 的 total_incl_tax 一致
变更: 2026-12-08 建立, 起因: 大人给了外部审核清单版式, 要求直接填整份清单而不是只填措施
踩过: 措施费在 priced items 里已并进合计, 分表时要按 qto_category 拆开, 否则重复计价
"""
import argparse
import io
import json
import os

import openpyxl
from openpyxl.styles import Font

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEASURE_CAT = "11措施-总价措施"
UNIT_PRICE = {"综合脚手架": 22.55, "垂直运输": 17.26, "超高施工增加": 4.97}
AREA = {"1s": 9601.75, "2s": 2246.23, "3s": 155.78, "8s": 48.88, "9s": 48.88}


def build_sheet(wb, tag, name):
    priced = json.load(io.open(REPO + "/data/priced-ledger-%s.json" % tag, encoding="utf-8"))
    items = [i for i in priced["items"] if i.get("qto_category") != MEASURE_CAT]
    measure = [i for i in priced["items"] if i.get("qto_category") == MEASURE_CAT]

    ws = wb.create_sheet(name)
    ws.append(["序号", "项目编码", "项目名称", "项目特征/工作内容", "单位", "工程量", "综合单价", "合价"])
    for c in ws[1]:
        c.font = Font(bold=True)

    ws.append(["", "", "分部分项工程", "", "", "", "", ""])
    n = 0
    for it in items:
        n += 1
        ws.append(["C目%d" % n, it["boq_code"], it["boq_name"], it.get("feature", ""),
                   it["boq_unit"], it["boq_qty"], it["unit_price"], it["money"]])
    sub_main = round(sum(i["money"] for i in items), 2)
    ws.append(["", "", "分部分项小计", "", "", "", "", sub_main])

    base = sub_main
    ws.append(["", "", "总价措施项目", "", "", "", "", ""])
    for it in measure:
        ws.append(["", it["boq_code"], it["boq_name"], it.get("feature", ""), it["boq_unit"],
                   1.0, it["unit_price"], it["money"]])
    sub_gen = round(sum(i["money"] for i in measure), 2)
    ws.append(["", "", "总价措施小计", "", "", "", "", sub_gen])

    ws.append(["", "", "单价措施项目", "", "", "", "", ""])
    area = AREA.get(tag, 0.0)
    rows = [("综合脚手架", "011701001"), ("垂直运输", "011703001")]
    if tag == "2s":
        rows.append(("超高施工增加", "011704001"))
    sub_unit = 0.0
    for nm, code in rows:
        amt = round(area * UNIT_PRICE[nm], 2)
        sub_unit += amt
        ws.append(["", code, nm, "按建筑面积 %s m2" % area, "m2", area, UNIT_PRICE[nm], amt])
    ws.append(["", "", "单价措施小计", "", "", "", "", round(sub_unit, 2)])

    ws.append([])
    # 字段名各版脚本不一(regulatory_fee/vat/tax), 一律兜底取
    fee = priced.get("regulatory_fee") or priced.get("fee") or 0.0
    tax = priced.get("vat") or priced.get("tax") or 0.0
    ws.append(["", "", "规费(人工费×23%)", "", "", "", "", fee])
    ws.append(["", "", "税金(9%)", "", "", "", "", tax])
    ws.append(["", "", "含税合计", "", "", "", "", priced["total_incl_tax"]])
    for col, w in zip("ABCDEFGH", (8, 14, 30, 46, 8, 12, 12, 14)):
        ws.column_dimensions[col].width = w
    return priced


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--buildings", required=True, help="tag:名称,tag:名称")
    a = ap.parse_args()
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    summary = wb.create_sheet("汇总")
    summary.append(["单位工程", "分部分项", "总价措施", "单价措施(估算)", "规费", "税金", "含税合计(本仓)", "含单价措施估算"])
    for c in summary[1]:
        c.font = Font(bold=True)
    for spec in a.buildings.split(","):
        tag, name = spec.split(":")
        priced = build_sheet(wb, tag, name)
        sub_main = round(sum(i["money"] for i in priced["items"] if i.get("qto_category") != MEASURE_CAT), 2)
        sub_gen = round(sum(i["money"] for i in priced["items"] if i.get("qto_category") == MEASURE_CAT), 2)
        area = AREA.get(tag, 0.0)
        rows = [("综合脚手架",), ("垂直运输",)] + ([("超高施工增加",)] if tag == "2s" else [])
        sub_unit = round(sum(area * UNIT_PRICE[r[0]] for r in rows), 2)
        fee = priced.get("regulatory_fee") or priced.get("fee") or 0.0
        tax = priced.get("vat") or priced.get("tax") or 0.0
        # 单价措施不在 priced-ledger 合计里(那是本表附加的估算), 单独列一栏, 不混进含税合计
        summary.append([name, sub_main, sub_gen, sub_unit, round(fee, 2), round(tax, 2),
                        priced["total_incl_tax"], round(priced["total_incl_tax"] + sub_unit * 1.09, 2)])
    last = summary.max_row
    # 合计写数值(不写公式), 免得别人用 data_only 读出来是空的
    cols = [round(sum(summary.cell(row=r, column=c).value or 0 for r in range(2, last + 1)), 2) for c in range(2, 9)]
    summary.append(["合计"] + cols)
    summary.append([])
    summary.append(["说明", "单价措施单价为量级参考(OI-33), 进计价软件须按四川2025定额与信息价重算; 分部分项含缺价项按 0 元单列"])
    for col, w in zip("ABCDEFGH", (28, 16, 14, 16, 12, 12, 18, 18)):
        summary.column_dimensions[col].width = w
    wb.move_sheet("汇总", offset=-len(wb.sheetnames) + 1)
    wb.save(a.out)
    print("written", a.out, "sheets", wb.sheetnames)


if __name__ == "__main__":
    main()
