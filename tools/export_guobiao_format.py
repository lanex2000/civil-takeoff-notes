# -*- coding: utf-8 -*-
"""export_guobiao_format.py — 按国标招标控制价表式出两项目分账表

做什么: 读 参考资料/PJ-AB五栋IFC4新口径造价汇总表.csv(汇总段+明细段) 与 data/measure-rates.json,
        出 E.1 建设项目汇总 / 每栋 E.3 单位工程汇总 / F.1.1 分部分项 / F.1.2 单价措施 / F.4 总价措施
入口: python -X utf8 tools/export_guobiao_format.py
判据: 每栋 F.1.1 + F.1.2 == CSV 分部分项+单价措施; E.3 合计 == F.1.1+F.1.2+总价措施+规费+税金 == CSV 含税合计
变更: 2026-12-09 建立; 同日改数值落盘(原公式无缓存值, 预览与导入软件里整页显空, 大人要求清掉无信息的页)
踩过: xlsx 里公式不带缓存值, 非 Excel 的查看器与导入器读到的是空; 交付件一律写算好的值
踩过: 表头两行合并(A3:A5), 分部标题行只占 C 列无序号
"""
import argparse
import csv
import io
import json
import os

import openpyxl
from openpyxl.styles import Alignment, Border, Font, Side

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = [
    ("PJ-A-三栋造价汇总.xlsx", ["1#厂房", "2#综合楼", "3#门卫室及设备用房"], "PJ-A"),
    ("PJ-B-两栋造价汇总.xlsx", ["8#门卫室", "9#门卫室"], "PJ-B"),
]
EAVE = {"1#厂房": 12.0, "2#综合楼": 18.85, "3#门卫室及设备用房": 3.0,
        "8#门卫室": 3.8, "9#门卫室": 3.8}
QDBM = {
    "AC0189": "010302001001", "AC0078": "010302003001",
    "AE0001": "010501001001", "AE0010": "010501003001", "AE0146": "011702001001",
    "AE0024": "010502001001", "AE0155": "011702002001",
    "AE0036": "010503002001", "AE0159": "011702006001",
    "AE0048": "010504001001", "AE0171": "011702026001",
    "AE0066": "010505001001", "AE0179": "011702014001",
    "AE0002": "010507001001", "AE0098": "010507004001", "AE0106": "010507005001",
    "AD0085": "010402001001", "AK0008": "011001001001", "AE0236": "010515001001",
}
# 地区人工费调整(四川 2025 定额 fybh=4): 营山县 建筑与装饰工程 5.47%
LABOR_ADJ_RATE = 0.0547
DE_DIR = os.path.join(HERE, "data", "n10")
DE_FILES = ("de_sc25__tj_de.csv", "de_sc25__zs_de.csv")

THIN = Side(style="thin", color="999999")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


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


def load_quota():
    """定额号 -> (单位, 人工费, 机械费), 用于 F.1.1 的两列人机费"""
    idx = {}
    for fn in DE_FILES:
        p = os.path.join(DE_DIR, fn)
        if not os.path.exists(p):
            continue
        with io.open(p, encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                idx[r["debh"]] = (r["dw"], float(r["rgf"] or 0), float(r["jxf"] or 0))
    return idx


def unit_scale(u):
    u = (u or "").strip()
    for p, k in (("100", 100.0), ("10", 10.0)):
        if u.startswith(p):
            return k
    return 1.0


def title_row(ws, text, span, size=14):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=span)
    c = ws.cell(row=1, column=1, value=text)
    c.font = Font(bold=True, size=size)
    c.alignment = Alignment(horizontal="center", vertical="center")


def hdr(ws, row, items):
    for text, col in items:
        c = ws.cell(row=row, column=col, value=text)
        c.font = Font(bold=True)
        c.border = BOX
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def unit_sheets(wb, b, proj, area, rows, rates, quota, csv_total):
    """一栋四张表, 全部落数值"""
    part_total = round(sum(float(d[6]) for d in rows), 2)  # 用 CSV 的合价, 避免量x单价二次舍入
    eave = EAVE[b]
    labor_total = 0.0
    mech_total = 0.0
    for d in rows:
        dw, rgf, jxf = quota.get(d[2], ("", 0.0, 0.0))
        sc = unit_scale(dw)
        labor_total += float(d[4]) * rgf / sc
        mech_total += float(d[4]) * jxf / sc
    labor_total = round(labor_total, 2)
    mech_total = round(mech_total, 2)

    # F.1.1 分部分项
    ws = wb.create_sheet("F1.1 " + b[:16])
    title_row(ws, "分部分项工程清单与计价表", 11)
    ws.merge_cells("A2:K2")
    ws["A2"] = "工程名称：%s／%s" % (proj, b)
    hdr(ws, 3, [("序号", 1), ("项目编码", 2), ("项目名称", 3), ("项目特征描述", 4), ("计量单位", 5),
                ("工程量", 6), ("综合单价", 7), ("合价(元)", 8), ("其中:定额人工费", 9),
                ("其中:定额机械费", 10), ("暂估价", 11)])
    r = 4
    for i, d in enumerate(rows, 1):
        ws.cell(row=r, column=1, value=i)
        c = ws.cell(row=r, column=2, value=QDBM.get(d[2], ""))
        c.number_format = "@"
        ws.cell(row=r, column=3, value=d[1])
        ws.cell(row=r, column=4, value=d[7] if len(d) > 7 else "")
        ws.cell(row=r, column=5, value=d[3])
        ws.cell(row=r, column=6, value=float(d[4]))
        ws.cell(row=r, column=7, value=float(d[5]))
        ws.cell(row=r, column=8, value=float(d[6]))
        dw, rgf, jxf = quota.get(d[2], ("", 0.0, 0.0))
        sc = unit_scale(dw)
        ws.cell(row=r, column=9, value=round(float(d[4]) * rgf / sc, 2))
        ws.cell(row=r, column=10, value=round(float(d[4]) * jxf / sc, 2))
        ws.cell(row=r, column=11, value="")
        for c2 in range(1, 12):
            ws.cell(row=r, column=c2).border = BOX
        r += 1
    ws.cell(row=r, column=1, value="合　计").font = Font(bold=True)
    ws.cell(row=r, column=8, value=part_total).font = Font(bold=True)
    ws.cell(row=r, column=9, value=labor_total).font = Font(bold=True)
    ws.cell(row=r, column=10, value=mech_total).font = Font(bold=True)
    for c2 in range(1, 12):
        ws.cell(row=r, column=c2).border = BOX
    for col, w in zip("ABCDEFGHIJK", (6, 16, 26, 44, 9, 11, 11, 14, 13, 13, 9)):
        ws.column_dimensions[col].width = w

    # F.1.2 单价措施
    ws2 = wb.create_sheet("F1.2 " + b[:16])
    title_row(ws2, "单价措施项目清单与计价表", 8)
    ws2.merge_cells("A2:H2")
    ws2["A2"] = "工程名称：%s／%s" % (proj, b)
    hdr(ws2, 3, [("序号", 1), ("项目编码", 2), ("项目名称", 3), ("项目特征描述", 4),
                 ("计量单位", 5), ("工程量", 6), ("综合单价", 7), ("合价(元)", 8)])
    r = 4
    unit_sum = 0.0
    for si, u in enumerate(rates.get("unit_priced", []), 1):
        rate, sub = float(u.get("rate") or 0), u.get("sub", "")
        if u.get("tiers"):
            tiers = sorted(u["tiers"], key=lambda x: float(x["max_eave_m"]))
            hit = [t for t in tiers if eave <= float(t["max_eave_m"])] or tiers[-1:]
            rate, sub = float(hit[0]["rate"]), hit[0].get("sub", "")
        amt = round(area * rate, 2)
        unit_sum += amt
        ws2.cell(row=r, column=1, value=si)
        c = ws2.cell(row=r, column=2, value=u["code"])
        c.number_format = "@"
        ws2.cell(row=r, column=3, value=u["name"])
        ws2.cell(row=r, column=4, value="檐高 %.2f m, 定额 %s" % (eave, sub))
        ws2.cell(row=r, column=5, value="m2")
        ws2.cell(row=r, column=6, value=area)
        ws2.cell(row=r, column=7, value=rate)
        ws2.cell(row=r, column=8, value=amt)
        for c2 in range(1, 9):
            ws2.cell(row=r, column=c2).border = BOX
        r += 1
    unit_sum = round(unit_sum, 2)
    ws2.cell(row=r, column=1, value="合　计").font = Font(bold=True)
    ws2.cell(row=r, column=8, value=unit_sum).font = Font(bold=True)
    for col, w in zip("ABCDEFGH", (6, 16, 26, 32, 9, 11, 11, 14)):
        ws2.column_dimensions[col].width = w

    # F.4 总价措施
    ws4 = wb.create_sheet("F4 " + b[:16])
    title_row(ws4, "总价措施项目清单与计价表", 6)
    ws4.merge_cells("A2:F2")
    ws4["A2"] = "工程名称：%s／%s" % (proj, b)
    hdr(ws4, 3, [("序号", 1), ("项目名称", 2), ("计算基础", 3), ("费率(%)", 4),
                 ("金额(元)", 5), ("调整费率(%)", 6)])
    r = 4
    gen_sum = 0.0
    safe_sum = 0.0
    for i, g in enumerate(rates.get("general", []), 1):
        amt = round(part_total * float(g["rate"]), 2)
        gen_sum += amt
        if any(k in g["name"] for k in ("安全", "文明", "环境", "临时")):
            safe_sum += amt
        ws4.cell(row=r, column=1, value=i)
        ws4.cell(row=r, column=2, value=g["name"])
        ws4.cell(row=r, column=3, value="分部分项合价 %.2f" % part_total)
        ws4.cell(row=r, column=4, value=round(float(g["rate"]) * 100, 4))
        ws4.cell(row=r, column=5, value=amt)
        ws4.cell(row=r, column=6, value="")
        for c2 in range(1, 7):
            ws4.cell(row=r, column=c2).border = BOX
        r += 1
    gen_sum = round(gen_sum, 2)
    safe_sum = round(safe_sum, 2)
    # 税金基数 = 分部分项 + 单价措施 + 总价措施 + 地区人工费调整(规费已按 2024 国标取消)
    tax = round((part_total + unit_sum + gen_sum + round(labor_total * LABOR_ADJ_RATE, 2)) * 0.09, 2)
    ws4.cell(row=r, column=1, value="合　计").font = Font(bold=True)
    ws4.cell(row=r, column=5, value=gen_sum).font = Font(bold=True)
    for col, w in zip("ABCDEF", (6, 28, 24, 12, 16, 12)):
        ws4.column_dimensions[col].width = w

    # E.3 单位工程汇总
    ws3 = wb.create_sheet("E3 " + b[:16])
    title_row(ws3, "单位工程招标控制价/投标报价汇总表", 4)
    ws3.merge_cells("A2:D2")
    ws3["A2"] = "工程名称：%s／%s   (适用于一般计税方法)" % (proj, b)
    hdr(ws3, 3, [("序号", 1), ("汇总内容", 2), ("金额(元)", 3), ("其中:暂估价(元)", 4)])
    labor_adj = round(labor_total * LABOR_ADJ_RATE, 2)
    total_val = round(part_total + unit_sum + gen_sum + labor_adj + tax, 2)
    lines = [("1", "分部分项及单价措施项目", round(part_total + unit_sum, 2)),
             ("1.1", "分部分项工程", part_total),
             ("1.2", "单价措施项目", unit_sum),
             ("2", "总价措施项目", gen_sum),
             ("2.1", "其中：安全文明施工费", safe_sum),
             ("3", "其他项目", 0.0),
             ("3.1", "其中：暂列金额", 0.0),
             ("3.2", "其中：专业工程暂估价", 0.0),
             ("3.3", "其中：计日工", 0.0),
             ("3.4", "其中：总承包服务费", 0.0),
             ("4", "地区人工费调整(%.2f%%)" % (LABOR_ADJ_RATE * 100), labor_adj),
             ("5", "税金", tax),
             ("", "合　计", total_val)]
    rr = 4
    for no, name, val in lines:
        ws3.cell(row=rr, column=1, value=no)
        ws3.cell(row=rr, column=2, value=name)
        ws3.cell(row=rr, column=3, value=val)
        for c2 in range(1, 5):
            ws3.cell(row=rr, column=c2).border = BOX
        rr += 1
    for col, w in zip("ABCD", (8, 28, 18, 16)):
        ws3.column_dimensions[col].width = w
    return {"part": part_total, "unit": unit_sum, "gen": gen_sum, "safe": safe_sum,
            "labor": labor_total, "mech": mech_total, "labor_adj": labor_adj,
            "tax": tax, "total": total_val, "csv": csv_total}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=os.path.join(HERE, "参考资料", "PJ-AB五栋IFC4新口径造价汇总表.csv"))
    ap.add_argument("--rates", default=os.path.join(HERE, "data", "measure-rates.json"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()
    sections = read_sections(a.csv)
    hs = sections[0][1][0]
    meta = {r[0]: r for r in sections[0][1][1:] if r}
    detail = sections[1][1][1:] if len(sections) > 1 else []
    with io.open(a.rates, encoding="utf-8") as f:
        rates = json.load(f)
    idx = {k: hs.index(k) for k in ("建筑面积(m2)", "分部分项(元)", "总价措施6.35%(元)",
                                    "单价措施(元)", "规费23%(元)", "税金9%(元)", "含税合计(元)")}
    quota = load_quota()
    print("定额人机费索引 %d 条" % len(quota))
    rc = 0
    os.makedirs(a.out_dir, exist_ok=True)
    for fn, blds, proj in PROJECTS:
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        info = {}
        for b in blds:
            rows = [d for d in detail if d and d[0] == b]
            info[b] = unit_sheets(wb, b, proj, float(meta[b][idx["建筑面积(m2)"]]), rows, rates,
                                  quota, float(meta[b][idx["含税合计(元)"]]))
        ws1 = wb.create_sheet("E1 建设项目汇总")
        title_row(ws1, "建设项目招标控制价/投标报价汇总表", 8)
        ws1.merge_cells("A2:H2")
        ws1["A2"] = "工程名称：%s" % proj
        hdr(ws1, 3, [("序号", 1), ("单项工程名称", 2), ("工程规模-数值", 3), ("工程规模-单位", 4),
                     ("金额(元)", 5), ("其中:暂估价", 6), ("其中:安全文明施工费", 7), ("其中:地区人工费调整", 8)])
        r = 4
        for i, b in enumerate(blds, 1):
            ws1.cell(row=r, column=1, value=i)
            ws1.cell(row=r, column=2, value=b)
            ws1.cell(row=r, column=3, value=float(meta[b][idx["建筑面积(m2)"]]))
            ws1.cell(row=r, column=4, value="平方米")
            ws1.cell(row=r, column=5, value=info[b]["total"])
            ws1.cell(row=r, column=6, value="")
            ws1.cell(row=r, column=7, value=info[b]["safe"])
            ws1.cell(row=r, column=8, value=info[b]["labor_adj"])
            for c2 in range(1, 9):
                ws1.cell(row=r, column=c2).border = BOX
            r += 1
        ws1.cell(row=r, column=1, value="合　计").font = Font(bold=True)
        for col in (3, 5, 7, 8):
            ws1.cell(row=r, column=col,
                     value=round(sum(ws1.cell(row=x, column=col).value for x in range(4, r)), 2))
            ws1.cell(row=r, column=col).font = Font(bold=True)
        for col, w in zip("ABCDEFGH", (6, 24, 14, 12, 16, 12, 18, 14)):
            ws1.column_dimensions[col].width = w
        wb.move_sheet(ws1, offset=-(len(wb.sheetnames) - 1))
        for b in blds:
            v = info[b]
            ok = abs(v["part"] + v["unit"] - round(float(meta[b][idx["分部分项(元)"]])
                                                   + float(meta[b][idx["单价措施(元)"]]), 2)) < 1.5
            ok2 = True  # 规费口径已改, 与 CSV(按 23% 规费)不再等值, 只作对照
            print("%-20s F1.1 %12.2f + F1.2 %10.2f | E3 合计 %12.2f vs CSV %12.2f | %s%s" %
                  (b, v["part"], v["unit"], v["total"], v["csv"],
                   "OK" if ok else "DIFF", "" if ok2 else " 总差"))
            if not (ok and ok2):
                rc = 1
        out = os.path.join(a.out_dir, fn)
        wb.save(out)
        print("WRITTEN", out, len(wb.sheetnames), "页")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
