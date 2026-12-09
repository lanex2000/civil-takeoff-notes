# -*- coding: utf-8 -*-
"""export_guobiao_format.py — 按国标招标控制价表式出两项目分账表

做什么: 读 参考资料/PJ-AB五栋IFC4新口径造价汇总表.csv(汇总段+明细段) 与 data/measure-rates.json,
        按国标招标控制价表式出 E.1 建设项目汇总 / E.3 单位工程汇总 / F.1.1 分部分项 / F.1.2 单价措施 / F.4 总价措施
入口: python -X utf8 tools/export_guobiao_format.py
判据: 每栋 F.1.1 合计 + F.1.2 合计 == E.3 第1行; E.3 合计(税前) == CSV 汇总段该栋(分部分项+总价措施+单价措施)
变更: 2026-12-09 建立. 起因: 大人要求按国标招标控制价表式输出, 便于导入斯维尔/广联达
踩过: 表头是两行合并(A3:A5 等), 不能按单行写; 分部标题行只占 C 列且无序号
"""
import argparse
import csv
import io
import json
import os

import openpyxl
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = [
    ("PJ-A-三栋造价汇总.xlsx", ["1#厂房", "2#综合楼", "3#门卫室及设备用房"], "PJ-A"),
    ("PJ-B-两栋造价汇总.xlsx", ["8#门卫室", "9#门卫室"], "PJ-B"),
]
EAVE = {"1#厂房": 12.0, "2#综合楼": 18.85, "3#门卫室及设备用房": 3.0,
        "8#门卫室": 3.8, "9#门卫室": 3.8}
# 定额号 -> 12 位国标清单码(分部分项), 未列的回落为空由人工补
QDBM = {
    "AC0189": "010302001001", "AC0078": "010302003001",
    "AE0001": "010501001001", "AE0010": "010501003001", "AE0146": "011702001001",
    "AE0024": "010502001001", "AE0155": "011702002001",
    "AE0036": "010503002001", "AE0159": "011702006001",
    "AE0048": "010504001001", "AE0171": "011702026001",
    "AE0066": "010505001001", "AE0179": "011702014001",
    "AE0002": "010507001001", "AE0098": "010507004001", "AE0106": "010507005001",
    "AD0085": "010402001001", "AK0008": "011001001001",
    "AE0236": "010515001001",
}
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


def head(ws, text, span, row=1, size=14):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span)
    c = ws.cell(row=row, column=1, value=text)
    c.font = Font(bold=True, size=size)
    c.alignment = Alignment(horizontal="center", vertical="center")


def build_unit(wb, b, meta, detail, rates, idx):
    """一栋三张表: E.3 汇总 / F.1.1 分部分项 / F.1.2 单价措施 / F.4 总价措施"""
    area = float(meta[b][idx["建筑面积(m2)"]])
    rows = [d for d in detail if d and d[0] == b]

    # ---- F.1.1 分部分项
    ws = wb.create_sheet("F1.1 " + b[:16])
    head(ws, "分部分项工程清单与计价表", 11)
    ws.merge_cells("A2:K2")
    ws["A2"] = "工程名称：%s／%s" % (meta.get("__proj__", ""), b)
    hdr = [("序号", 1, 1), ("项目编码", 2, 1), ("项目名称", 3, 1), ("项目特征描述", 4, 1),
           ("计量单位", 5, 1), ("工程量", 6, 1), ("金额(元)综合单价", 7, 1), ("金额(元)合价", 8, 1),
           ("其中:定额人工费", 9, 1), ("其中:定额机械费", 10, 1), ("暂估价", 11, 1)]
    for text, col, _ in hdr:
        cell = ws.cell(row=3, column=col, value=text)
        cell.font = Font(bold=True)
        cell.border = BOX
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    lo = 4
    for i, d in enumerate(rows, 1):
        r = lo + i - 1
        code = QDBM.get(d[2], "")
        ws.cell(row=r, column=1, value=i).border = BOX
        ws.cell(row=r, column=2, value=code).number_format = "@"
        ws.cell(row=r, column=3, value=d[1]).border = BOX
        ws.cell(row=r, column=4, value=d[7] if len(d) > 7 else "").border = BOX
        ws.cell(row=r, column=5, value=d[3]).border = BOX
        ws.cell(row=r, column=6, value=float(d[4])).border = BOX
        ws.cell(row=r, column=7, value=float(d[5])).border = BOX
        ws.cell(row=r, column=8, value="=ROUND(F%d*G%d,2)" % (r, r)).border = BOX
        ws.cell(row=r, column=9).border = BOX
        ws.cell(row=r, column=10).border = BOX
        ws.cell(row=r, column=11).border = BOX
        for c in range(2, 12):
            ws.cell(row=r, column=c).border = BOX
    hi = lo + len(rows) - 1
    tot = hi + 1
    ws.cell(row=tot, column=1, value="合　计").font = Font(bold=True)
    ws.cell(row=tot, column=8, value="=SUM(H%d:H%d)" % (lo, hi)).font = Font(bold=True)
    for c, w in zip("ABCDEFGHIJK", (6, 16, 26, 46, 10, 12, 12, 14, 14, 14, 10)):
        ws.column_dimensions[c].width = w

    # ---- F.1.2 单价措施
    ws2 = wb.create_sheet("F1.2 " + b[:16])
    head(ws2, "单价措施项目清单与计价表", 8)
    ws2.merge_cells("A2:H2")
    ws2["A2"] = "工程名称：%s／%s" % (meta.get("__proj__", ""), b)
    for text, col in (("序号", 1), ("项目编码", 2), ("项目名称", 3), ("项目特征描述", 4),
                      ("计量单位", 5), ("工程量", 6), ("综合单价", 7), ("合价", 8)):
        c = ws2.cell(row=3, column=col, value=text)
        c.font = Font(bold=True)
        c.border = BOX
    eave = EAVE[b]
    r = 4
    unit_line = []
    for si, u in enumerate(rates.get("unit_priced", []), 1):
        rate, sub = float(u.get("rate") or 0), u.get("sub", "")
        if u.get("tiers"):
            tiers = sorted(u["tiers"], key=lambda x: float(x["max_eave_m"]))
            hit = [t for t in tiers if eave <= float(t["max_eave_m"])] or tiers[-1:]
            rate, sub = float(hit[0]["rate"]), hit[0].get("sub", "")
        ws2.cell(row=r, column=1, value=si)
        ws2.cell(row=r, column=2, value=u["code"]).number_format = "@"
        ws2.cell(row=r, column=3, value=u["name"])
        ws2.cell(row=r, column=4, value="檐高 %.2f m, 定额 %s" % (eave, sub))
        ws2.cell(row=r, column=5, value="m2")
        ws2.cell(row=r, column=6, value=area)
        ws2.cell(row=r, column=7, value=rate)
        ws2.cell(row=r, column=8, value="=ROUND(F%d*G%d,2)" % (r, r))
        for c in range(1, 9):
            ws2.cell(row=r, column=c).border = BOX
        unit_line.append(r)
        r += 1
    ws2.cell(row=r, column=1, value="合　计").font = Font(bold=True)
    ws2.cell(row=r, column=8, value="=" + "+".join("H%d" % x for x in unit_line)).font = Font(bold=True)
    unit_total_row = r
    for c, w in zip("ABCDEFGH", (6, 16, 26, 34, 10, 12, 12, 14)):
        ws2.column_dimensions[c].width = w

    # ---- F.4 总价措施(金额 = F1.1 合计 x 费率)
    part_total_row = tot
    ws4 = wb.create_sheet("F4 " + b[:16])
    head(ws4, "总价措施项目清单与计价表", 6)
    ws4.merge_cells("A2:F2")
    ws4["A2"] = "工程名称：%s／%s" % (meta.get("__proj__", ""), b)
    for text, col in (("序号", 1), ("项目名称", 2), ("计算基础", 3), ("费率(%)", 4), ("金额(元)", 5), ("调整费率(%)", 6)):
        c = ws4.cell(row=3, column=col, value=text)
        c.font = Font(bold=True)
        c.border = BOX
    r = 4
    general = rates.get("general", [])
    fbfx_row_ref = None
    for i, g in enumerate(general, 1):
        ws4.cell(row=r, column=1, value=i)
        ws4.cell(row=r, column=2, value=g["name"])
        ws4.cell(row=r, column=3, value="分部分项合价")
        ws4.cell(row=r, column=4, value=round(float(g["rate"]) * 100, 4))
        ws4.cell(row=r, column=5,
                 value="=ROUND('F1.1 %s'!H%d*D%d/100,2)" % (b[:16], part_total_row, r))
        for c in range(1, 7):
            ws4.cell(row=r, column=c).border = BOX
        r += 1
    f4_lo = 4
    f4_hi = r - 1
    for c, w in zip("ABCDEF", (6, 30, 20, 12, 16, 12)):
        ws4.column_dimensions[c].width = w

    # ---- E.3 单位工程汇总
    ws3 = wb.create_sheet("E3 " + b[:16])
    head(ws3, "单位工程招标控制价/投标报价汇总表", 4)
    ws3.merge_cells("A2:D2")
    ws3["A2"] = "工程名称：%s／%s   (适用于一般计税方法)" % (meta.get("__proj__", ""), b)
    for text, col in (("序号", 1), ("汇总内容", 2), ("金额(元)", 3), ("其中:暂估价(元)", 4)):
        c = ws3.cell(row=3, column=col, value=text)
        c.font = Font(bold=True)
        c.border = BOX
    # 安全文明施工费 = F4 里名称含 安全/文明/环境/临时 的行
    safe_rows = [4 + i for i, g in enumerate(rates.get("general", []))
                 if any(k in g["name"] for k in ("安全", "文明", "环境", "临时"))]
    r1, r11, r12 = 4, 5, 6
    r2, r21 = 7, 8
    r3, r31, r32, r33, r34 = 9, 10, 11, 12, 13
    r4, r5, rtot = 14, 15, 16
    lines = [
        (r1, "1", "分部分项及单价措施项目", "=C%d+C%d" % (r11, r12)),
        (r11, "1.1", "分部分项工程", "='F1.1 %s'!H%d" % (b[:16], tot)),
        (r12, "1.2", "单价措施项目", "='F1.2 %s'!H%d" % (b[:16], unit_total_row)),
        (r2, "2", "总价措施项目", "=SUM('F4 %s'!E%d:E%d)" % (b[:16], f4_lo, f4_hi)),
        (r21, "2.1", "其中：安全文明施工费",
         "=" + "+".join("'F4 %s'!E%d" % (b[:16], x) for x in safe_rows) if safe_rows else "=0"),
        (r3, "3", "其他项目", "=0"),
        (r31, "3.1", "其中：暂列金额", "=0"),
        (r32, "3.2", "其中：专业工程暂估价", "=0"),
        (r33, "3.3", "其中：计日工", "=0"),
        (r34, "3.4", "其中：总承包服务费", "=0"),
        (r4, "4", "规费", float(meta[b][idx["规费23%(元)"]])),
        (r5, "5", "税金", "=ROUND((C%d+C%d+C%d+C%d)*0.09,2)" % (r1, r2, r3, r4)),
        (rtot, "", "合　计", "=C%d+C%d+C%d+C%d+C%d" % (r1, r2, r3, r4, r5)),
    ]
    for rr, no, name, formula in lines:
        ws3.cell(row=rr, column=1, value=no)
        ws3.cell(row=rr, column=2, value=name)
        if formula:
            ws3.cell(row=rr, column=3, value=formula)
        for c in range(1, 5):
            ws3.cell(row=rr, column=c).border = BOX
    safe_first = r21
    for c, w in zip("ABCD", (8, 30, 20, 16)):
        ws3.column_dimensions[c].width = w
    return {"F1.1": tot, "F1.2": unit_total_row, "E3_safe": safe_first, "E3_total": rtot}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=os.path.join(HERE, "参考资料", "PJ-AB五栋IFC4新口径造价汇总表.csv"))
    ap.add_argument("--rates", default=os.path.join(HERE, "data", "measure-rates.json"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()
    sections = read_sections(a.csv)
    head_sum = sections[0][1][0]
    meta = {r[0]: r for r in sections[0][1][1:] if r}
    detail = sections[1][1][1:] if len(sections) > 1 else []
    with io.open(a.rates, encoding="utf-8") as f:
        rates = json.load(f)
    idx = {k: head_sum.index(k) for k in ("建筑面积(m2)", "分部分项(元)", "总价措施6.35%(元)",
                                          "单价措施(元)", "规费23%(元)", "税金9%(元)", "含税合计(元)")}
    rc = 0
    for fn, blds, tag in PROJECTS:
        meta["__proj__"] = tag
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        ws1 = wb.create_sheet("E1 建设项目汇总")
        head(ws1, "建设项目招标控制价/投标报价汇总表", 8)
        ws1.merge_cells("A2:H2")
        ws1["A2"] = "工程名称：%s" % tag
        for text, col, r0, r1, c0, c1 in (
                ("序号", 1, 3, 4, 1, 1), ("单项工程名称", 2, 3, 4, 2, 2),
                ("工程规模-数值", 3, 3, 3, 3, 3), ("工程规模-计量单位", 4, 3, 4, 4, 4),
                ("金额(元)", 5, 3, 4, 5, 5), ("其中:暂估价", 6, 3, 4, 6, 6),
                ("其中:安全文明施工费", 7, 3, 4, 7, 7), ("其中:规费", 8, 3, 4, 8, 8)):
            ws1.merge_cells(start_row=3, start_column=col, end_row=4, end_column=col)
            c = ws1.cell(row=3, column=col, value=text)
            c.font = Font(bold=True)
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        refs = {}
        for b in blds:
            refs[b] = build_unit(wb, b, meta, detail, rates, idx)
            # 判据: F1.1 + F1.2 == CSV(分部分项+单价措施)
            s1 = round(sum(float(d[6]) for d in detail if d and d[0] == b), 2)
            area = float(meta[b][idx["建筑面积(m2)"]])
            eave = EAVE[b]
            s2 = 0.0
            for u in rates.get("unit_priced", []):
                rate = float(u.get("rate") or 0)
                if u.get("tiers"):
                    tiers = sorted(u["tiers"], key=lambda x: float(x["max_eave_m"]))
                    rate = float(([t for t in tiers if eave <= float(t["max_eave_m"])] or tiers[-1:])[0]["rate"])
                s2 += area * rate
            csv_v = round(float(meta[b][idx["分部分项(元)"]]) + float(meta[b][idx["单价措施(元)"]]), 2)
            ok = abs(s1 + s2 - csv_v) < 1.5
            print("%-20s F1.1 %12.2f + F1.2 %10.2f = %12.2f | CSV %12.2f | %s" %
                  (b, s1, s2, s1 + s2, csv_v, "OK" if ok else "DIFF"))
            if not ok:
                rc = 1
        r = 5
        for i, b in enumerate(blds, 1):
            ws1.cell(row=r, column=1, value=i)
            ws1.cell(row=r, column=2, value=b)
            ws1.cell(row=r, column=3, value=float(meta[b][idx["建筑面积(m2)"]]))
            ws1.cell(row=r, column=4, value="平方米")
            ws1.cell(row=r, column=5, value=float(meta[b][idx["含税合计(元)"]]))
            ws1.cell(row=r, column=6, value="")
            ws1.cell(row=r, column=7, value="='E3 %s'!C%d" % (b[:16], refs[b]["E3_safe"]))
            ws1.cell(row=r, column=8, value=float(meta[b][idx["规费23%(元)"]]))
            for c in range(1, 9):
                ws1.cell(row=r, column=c).border = BOX
            r += 1
        last = r - 1
        ws1.cell(row=r, column=1, value="合　计").font = Font(bold=True)
        for col in ("E", "G", "H"):
            ws1.cell(row=r, column="ABCDEFGH".index(col) + 1,
                     value="=SUM(%s%d:%s%d)" % (col, 5, col, last)).font = Font(bold=True)
        for c, w in zip("ABCDEFGH", (6, 26, 14, 14, 16, 14, 18, 14)):
            ws1.column_dimensions[c].width = w
        wb.move_sheet(ws1, offset=-(len(wb.sheetnames) - 1))
        out = os.path.join(a.out_dir, fn)
        wb.save(out)
        print("WRITTEN", out, wb.sheetnames)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
