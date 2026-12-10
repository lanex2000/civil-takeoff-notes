# -*- coding: utf-8 -*-
"""audit_grade.py — 全量核对「设计标号 vs 现套标号」, 只出表不改册

做什么: 从总册 F.1.1 逐条读清单行与其紧随的定额行, 比设计标号(项目特征)与现套标号(定额名), 按每档 15 元/m3 算应为单价
入口: python -X utf8 tools/audit_grade.py
判据: 覆盖全部 m3 混凝土清单行; 特征没写或判不出标号者标「待定」单列, 不猜
变更: 2026-12-10 建(首版误用 F.2.1, F.2.1 只有清单级汇总无定额子行); 同日改读 F.1.1 紧随定额行
踩过: 定额行名称前有全角空格+　定额 前缀; 定额名里的标号才是现套标号
"""
import argparse
import os
import re

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = "宋体"
THIN = Side(style="thin")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HFILL = PatternFill("solid", fgColor="DCE6F1")
STEP = 15.0
IDX = {"C15": 0, "C20": 1, "C25": 2, "C30": 3, "C35": 4, "C40": 5, "C45": 6}
SEGS = {1: "1#-以下", 2: "1#-以上", 3: "2#-以下", 4: "2#-以上", 5: "3#-以下", 6: "3#-以上"}


def is12(v):
    s = "" if v is None else str(v).strip()
    return len(s) == 12 and s.isdigit()


def build(src, out_path):
    wb = openpyxl.load_workbook(src, data_only=True)
    rows = []
    for sn in wb.sheetnames:
        m = re.search(r"\((\d)\)$", sn)
        if not (sn.startswith("F.1.1") and m):
            continue
        seg = SEGS.get(int(m.group(1)), "?")
        ws = wb[sn]
        cur = None
        for r in range(4, ws.max_row + 1):
            c2 = ws.cell(r, 2).value
            nm = str(ws.cell(r, 3).value or "").replace("\u3000", "").strip()
            if is12(c2):
                cur = dict(seg=seg, code=str(c2).strip(), name=nm, feat=str(ws.cell(r, 8).value or ""),
                           unit=str(ws.cell(r, 5).value or ""), qty=ws.cell(r, 4).value,
                           price=ws.cell(r, 6).value, subs=[])
                rows.append(cur)
            elif cur is not None and c2 and str(c2).strip() and len(str(c2).strip()) != 12:
                cur["subs"].append((str(c2).strip(), nm))
    tall = []
    for x in rows:
        if x["unit"] != "m3" or not x["subs"]:
            continue
        qcode, qname = x["subs"][0]
        q_grade = re.findall(r"C\d\d", qname)
        d_grade = re.findall(r"强度等级[：:]\s*(C\d\d)", x["feat"])
        design = d_grade[0] if d_grade else "待定"
        applied = q_grade[0] if q_grade else "待定"
        price = float(x["price"] or 0)
        qty = float(x["qty"] or 0)
        if design in IDX and applied in IDX:
            should = round(price + (IDX[design] - IDX[applied]) * STEP, 2)
            diff = round((should - price) * qty, 2)
        else:
            should = diff = None
        tall.append(dict(seg=x["seg"], code=x["code"], name=x["name"], design=design, qcode=qcode,
                         qname=qname.replace("定额", "").strip(), applied=applied, qty=qty,
                         price=price, should=should, diff=diff))
    out = openpyxl.Workbook()
    ws = out.active
    ws.title = "标号对照"
    ws.cell(1, 1, "混凝土清单「设计标号 vs 现套标号」全量对照表（只出表，不改册）")
    ws.merge_cells("A1:L1")
    ws.cell(1, 1).font = Font(name=FONT, size=14, bold=True)
    ws.cell(1, 1).alignment = Alignment(horizontal="center")
    head = ["单体", "段", "清单码", "名称", "设计标号", "定额号", "定额名(含标号)", "现套标号",
            "工程量", "现单价", "应为单价", "偏高(+)/偏低(-)"]
    for c, t in enumerate(head, 1):
        cell = ws.cell(3, c, t)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.fill = HFILL
        cell.border = BOX
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    r = 4
    for x in tall:
        vals = [x["seg"].split("-")[0], x["seg"].split("-")[1], x["code"], x["name"], x["design"],
                x["qcode"], x["qname"], x["applied"], round(x["qty"], 3), x["price"], x["should"], x["diff"]]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(r, c, v)
            cell.font = Font(name=FONT, size=9)
            cell.border = BOX
            cell.alignment = Alignment(horizontal="right" if isinstance(v, (int, float)) else "center",
                                       vertical="center", wrap_text=True)
        ws.cell(r, 3).number_format = "@"
        r += 1
    hi = round(sum(x["diff"] for x in tall if x["diff"] and x["diff"] > 0), 2)
    lo = round(sum(x["diff"] for x in tall if x["diff"] and x["diff"] < 0), 2)
    und = [x for x in tall if x["diff"] is None]
    for txt, val, fmt in (("偏低合计(现套低于设计, 需增)", hi, "#,##0.00"),
                          ("偏高合计(现套高于设计, 需减)", lo, "#,##0.00"),
                          ("净额", round(hi + lo, 2), "#,##0.00"),
                          ("待定行数(未计入金额)", len(und), "0")):
        ws.cell(r, 4, txt).font = Font(name=FONT, size=10, bold=True)
        ws.cell(r, 12, val).number_format = fmt
        ws.cell(r, 12).font = Font(name=FONT, size=10, bold=True)
        r += 1
    ws.cell(r + 1, 1, "注：设计标号取自项目特征「强度等级」；现套标号取自定额名；应为单价按每档 15 元/m3 折算。"
                      "待定行请人工判定, 本表不给结论。")
    ws.merge_cells(start_row=r + 1, start_column=1, end_row=r + 1, end_column=12)
    ws.cell(r + 1, 1).font = Font(name=FONT, size=9)
    for col, w in zip("ABCDEFGHIJKL", [8, 8, 15, 38, 10, 11, 30, 10, 11, 10, 11, 14]):
        ws.column_dimensions[col].width = w
    out.save(out_path)
    print("混凝土清单行 %d 条 | 待定 %d | 偏低合计 +%.2f | 偏高合计 %.2f | 净额 %+.2f"
          % (len(tall), len(und), hi, lo, hi + lo))
    return tall, hi, lo, und


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "deliverables", "cost",
                                                  "四川优邦智能科技有限公司营山厂区项目-三栋造价总册.xlsx"))
    ap.add_argument("--out", default=os.path.join(HERE, "deliverables", "cost", "标号对照表.xlsx"))
    a = ap.parse_args()
    build(a.src, a.out)
