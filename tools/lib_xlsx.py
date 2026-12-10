# -*- coding: utf-8 -*-
"""lib_xlsx.py — 册子类脚本共用的表头/样式工具(单一真源)

做什么: 提供 head3(11 列三层表头)、table_head、head8(总册式 8 列表头)、head4 四个表头函数
入口: from lib_xlsx import head3, table_head, head8
判据: 调用方一律 import, 不得再在各自脚本里复制一份; 改样式只改这里
变更: 2026-12-10 建, 收编 export_single_unit / export_cbs_book / export_merged_book / export_steel_and_notes 的重复表头函数
踩过: 四份同名表头各写一遍, 改一处忘三处; 页名与表头必须与总册一致, 否则导入器认不出
"""
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

FONT = "宋体"
THIN = Side(style="thin")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HFILL = PatternFill("solid", fgColor="DCE6F1")


def head3(ws, title, proj_bld, width):
    """11 列三层表头: 标题 / 工程名称 / 三行表头"""
    ws.cell(1, 1, title)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=width)
    ws.cell(1, 1).font = Font(name=FONT, size=13, bold=True)
    ws.cell(1, 1).alignment = Alignment(horizontal="center")
    ws.cell(2, 1, "工程名称：四川优邦智能科技有限公司营山厂区项目／%s" % proj_bld)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=4)


def table_head(ws, cols, row=3):
    for c, t in enumerate(cols, 1):
        cell = ws.cell(row, c, t)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.fill = HFILL
        cell.border = BOX
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def head8(ws, title, cap):
    """总册式 8 列: r1 标题(A1:G1) r2 工程名称(A2:E2) r3 八列表头"""
    ws.cell(1, 1, title)
    ws.merge_cells("A1:G1")
    ws.cell(1, 1).font = Font(name=FONT, size=13, bold=True)
    ws.cell(1, 1).alignment = Alignment(horizontal="center")
    ws.cell(2, 1, "工程名称：四川优邦智能科技有限公司营山厂区项目／%s" % cap)
    ws.merge_cells("A2:E2")
    for c, t in enumerate(["序号", "编码", "名称", "工程量", "单位", "单价", "合价", "项目特征描述"], 1):
        cell = ws.cell(3, c, t)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.fill = HFILL
        cell.border = BOX
        cell.alignment = Alignment(horizontal="center")

def is12(v):
    """12 位清单编码判定(全仓单一真源)"""
    s = "" if v is None else str(v).strip()
    return len(s) == 12 and s.isdigit()


def seg_map(wb, short):
    """清单编码 -> ±0 段; 按 导入-<栋>-<段> 页扫 12 位行"""
    out = {}
    for half in ("以下", "以上"):
        for n in wb.sheetnames:
            if n.startswith("导入-") and n.endswith("-" + half) and short in n:
                ws = wb[n]
                for r in range(2, ws.max_row + 1):
                    if is12(ws.cell(r, 2).value):
                        out[str(ws.cell(r, 2).value).strip()] = "±0" + half
    return out

def col_of(ws, name, header_row=None):
    """按表头名取列号(1 基); 找不到返回 0

    为什么要有它: 下游脚本原先按固定列位取 工程量/单价/合价, 一旦总册改列序就静默读错列
    (踩过两次: E.3 税金取到税前造价、F.1.1 列序翻新)。以后一律按表头名取列。
    header_row 省略时在 1~8 行内找含「序号」的行。
    """
    if header_row is None:
        for r in range(1, 9):
            for c in range(1, min(ws.max_column, 16) + 1):
                if str(ws.cell(r, c).value or "").strip() == "序号":
                    header_row = r
                    break
            if header_row:
                break
    if not header_row:
        return 0
    for c in range(1, ws.max_column + 1):
        if str(ws.cell(header_row, c).value or "").strip() == name:
            return c
    return 0
