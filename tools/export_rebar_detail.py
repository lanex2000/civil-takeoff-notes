# -*- coding: utf-8 -*-
"""export_rebar_detail.py — 按栋×直径档导出钢筋量明细(桌面交付用)

做什么: 从合订本 F.1.1 抽全部钢筋清单行, 按 单体/段/直径档 列表, 末尾给吨位、合价、单方含量
入口: python -X utf8 tools/export_rebar_detail.py [--src 合订本] [--out 输出]
判据: 各栋吨位合计 == 清单行吨位之和; 单方 = 吨位 / 建筑面积; 钢筋笼吊装与二次结构单列不并入
变更: 2026-12-10 建
踩过: 合订本 F 页 8 列; 钢筋笼吊装吨位不是钢筋量, 二次结构钢筋不在基础范围, 两者单列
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
AREA = {"1#厂房": 9601.75, "2#综合楼": 2246.23, "3#门卫室": 155.78}
SEG = {1: "1#厂房-±0以下", 2: "1#厂房-±0以上", 3: "2#综合楼-±0以下",
       4: "2#综合楼-±0以上", 5: "3#门卫室-±0以下", 6: "3#门卫室-±0以上"}


def is12(v):
    s = "" if v is None else str(v).strip()
    return len(s) == 12 and s.isdigit()


def grade(nm):
    if ">" in nm or "＞" in nm:
        return ">φ16"
    if "φ12" in nm or "φ12~16" in nm:
        return "φ12~16"
    if "≤φ10" in nm or "φ≤10" in nm:
        return "≤φ10"
    return "综合"


def build(src, out_path):
    wb = openpyxl.load_workbook(src, data_only=True)
    rows = []
    for sn in wb.sheetnames:
        m = re.search(r"\((\d)\)$", sn)
        if not (sn.startswith("F.1.1") and m):
            continue
        seg = SEG[int(m.group(1))]
        bld = seg.split("-")[0]
        ws = wb[sn]
        for r in range(4, ws.max_row + 1):
            c = ws.cell(r, 2).value
            nm = str(ws.cell(r, 3).value or "")
            if not (is12(c) and "钢筋" in nm):
                continue
            unit = str(ws.cell(r, 5).value or "")
            is_rebar = unit == "t" and "吊装" not in nm and "二次结构" not in nm
            # 地坪钢筋网属钢筋但不属主体结构, 单列且不计入单方含量
            # 只认真正的地坪钢筋网行(名称以「地坪」开头); φ≤10 档名字里也带「钢筋网」, 不能误判
            is_slab = is_rebar and (nm.startswith("地坪") or "地坪Φ" in nm)
            rows.append(dict(bld=bld, seg=seg, code=str(c).strip(), name=nm, grade=grade(nm),
                             unit=unit, qty=float(ws.cell(r, 4).value or 0),
                             price=ws.cell(r, 6).value, amt=float(ws.cell(r, 7).value or 0),
                             is_rebar=is_rebar, is_slab=is_slab))
    out = openpyxl.Workbook()
    ws = out.active
    ws.title = "钢筋量明细"
    ws.cell(1, 1, "三栋钢筋量明细表(按栋×直径档)")
    ws.merge_cells("A1:H1")
    ws.cell(1, 1).font = Font(name=FONT, size=16, bold=True)
    ws.cell(1, 1).alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 33
    for c, t in enumerate(["单体", "段", "清单码", "名称", "钢筋档", "吨位(t)", "单价(元/t)", "合价(元)"], 1):
        cell = ws.cell(3, c, t)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.fill = HFILL
        cell.border = BOX
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    r = 4
    for x in rows:
        vals = [x["bld"], x["seg"].split("-")[1], x["code"], x["name"], x["grade"] if x["is_rebar"] else "—",
                round(x["qty"], 3) if x["is_rebar"] else None, x["price"],
                round(x["amt"], 2)]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(r, c, v)
            cell.font = Font(name=FONT, size=10)
            cell.border = BOX
            cell.alignment = Alignment(horizontal="right" if isinstance(v, (int, float)) else "center",
                                       vertical="center", wrap_text=True)
        ws.cell(r, 3).number_format = "@"
        ws.cell(r, 6).number_format = "#,##0.000"
        ws.cell(r, 7).number_format = "#,##0.00"
        ws.cell(r, 8).number_format = "#,##0.00"
        r += 1
    ws.cell(r, 4, "合　计").font = Font(name=FONT, size=10, bold=True)
    ws.cell(r, 6, round(sum(x["qty"] for x in rows if x["is_rebar"]), 3)).number_format = "#,##0.000"
    ws.cell(r, 8, round(sum(x["amt"] for x in rows), 2)).number_format = "#,##0.00"
    rr = r + 2
    ws.cell(rr, 1, "按栋汇总").font = Font(name=FONT, size=11, bold=True)
    for c, t in enumerate(["单体", "吨位(t)", "合价(元)", "单方含量(kg/㎡)", "建筑面积(㎡)"], 1):
        cell = ws.cell(rr + 1, c, t)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.fill = HFILL
        cell.border = BOX
    k = rr + 2
    for bld, area in AREA.items():
        q_main = round(sum(x["qty"] for x in rows if x["bld"] == bld and x["is_rebar"] and not x["is_slab"]), 3)
        q_slab = round(sum(x["qty"] for x in rows if x["bld"] == bld and x["is_slab"]), 3)
        a = round(sum(x["amt"] for x in rows if x["bld"] == bld and x["is_rebar"]), 2)
        for c, v in enumerate(["%s 主体结构钢筋" % bld, q_main, a, round(q_main * 1000 / area, 1), area], 1):
            cell = ws.cell(k, c, v)
            cell.font = Font(name=FONT, size=10)
            cell.border = BOX
            cell.alignment = Alignment(horizontal="right" if isinstance(v, (int, float)) else "center")
        ws.cell(k, 2).number_format = "#,##0.000"; ws.cell(k, 3).number_format = "#,##0.00"
        ws.cell(k, 5).number_format = "#,##0.00"
        k += 1
        if q_slab:
            for c, v in enumerate(["%s 地坪钢筋网(不计单方)" % bld, q_slab, None, None, None], 1):
                cell = ws.cell(k, c, v)
                cell.font = Font(name=FONT, size=10)
                cell.border = BOX
                cell.alignment = Alignment(horizontal="right" if isinstance(v, (int, float)) else "center")
            ws.cell(k, 2).number_format = "#,##0.000"
            k += 1
    tq = round(sum(x["qty"] for x in rows if x["is_rebar"]), 3)
    tq_main = round(sum(x["qty"] for x in rows if x["is_rebar"] and not x["is_slab"]), 3)
    tq_slab = round(sum(x["qty"] for x in rows if x["is_slab"]), 3)
    ta = round(sum(x["amt"] for x in rows), 2)
    for c, v in enumerate(["三栋主体结构钢筋合计", tq_main, None, None, None], 1):
        cell = ws.cell(k, c, v)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.border = BOX
    ws.cell(k, 2).number_format = "#,##0.000"
    k += 1
    for c, v in enumerate(["三栋钢筋总量(含地坪网 %.3f t)" % tq_slab, tq, ta, None, round(sum(AREA.values()), 2)], 1):
        cell = ws.cell(k, c, v)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.border = BOX
    ws.cell(k, 2).number_format = "#,##0.000"
    ws.cell(k, 3).number_format = "#,##0.00"
    if False:
        cell = ws.cell(k, c, v)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.border = BOX
    ws.cell(k, 2).number_format = "#,##0.000"
    ws.cell(k, 3).number_format = "#,##0.00"
    nk = k + 2
    ws.cell(nk, 1, "以下单列, 不并入钢筋量").font = Font(name=FONT, size=10, bold=True)
    for c, t in enumerate(["项", "吨位(t)", "合价(元)", "说明"], 1):
        cell = ws.cell(nk + 1, c, t)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.fill = HFILL
        cell.border = BOX
    extra = [(x["bld"], x["name"], x["qty"], x["amt"]) for x in rows
             if not x["is_rebar"]]
    kk = nk + 2
    for bld, nm, q, a in extra:
        for c, v in enumerate(["%s %s" % (bld, nm), round(q, 3), round(a, 2), "吨位非钢筋量或不在基础范围"],
                              1):
            cell = ws.cell(kk, c, v)
            cell.font = Font(name=FONT, size=10)
            cell.border = BOX
        ws.cell(kk, 2).number_format = "#,##0.000"
        ws.cell(kk, 3).number_format = "#,##0.00"
        kk += 1
    ws.cell(kk + 1, 1, "注：数据源为交付总册《六单位工程合订本》各段 F.1.1；单方含量 = 吨位÷建筑面积；"
                       "取数日期 2026-12-10。").font = Font(name=FONT, size=9)
    for col, w in zip("ABCDEFGH", [14, 18, 16, 40, 10, 12, 12, 14]):
        ws.column_dimensions[col].width = w
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = 9
    out.save(out_path)
    print("钢筋行 %d 条 | 合计 %.3f t / %.2f 元 | %.1f KB" % (len(rows), tq, ta, os.path.getsize(out_path) / 1024))
    for bld, area in AREA.items():
        q = sum(x["qty"] for x in rows if x["bld"] == bld and x["is_rebar"])
        print("  %-8s %9.3f t  单方 %6.1f kg/㎡" % (bld, q, q * 1000 / area))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "deliverables", "cost",
                                                  "四川优邦智能科技有限公司营山厂区项目-六单位工程合订本.xlsx"))
    # 只写仓内; 桌面件由大人点名再拷(2026-12-10 定规矩, 不许脚本直接落桌面)
    ap.add_argument("--out", default=os.path.join(HERE, "deliverables", "cost", "钢筋量明细.xlsx"))
    a = ap.parse_args()
    build(a.src, a.out)
