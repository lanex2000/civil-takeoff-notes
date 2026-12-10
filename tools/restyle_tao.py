# -*- coding: utf-8 -*-
"""restyle_tao.py — 五件套样式统一为泰运荣达口径(只改样式, 不动数值与文字)

做什么: 逐页套用泰运 F.1 页实测样式: 标题 16 加粗居中 / 工程名称 10 左 / 表头 10 居中四框线折行 /
        数据 10 四框线(文字居中, 数值右对齐) / 行高 33-16.5-17.25 / 列宽 A4.4 B12.4 C15.5 D29.1 E6.1 F7.9 G8.1 H10.5 / A4 横向无页眉页脚
入口: python -X utf8 tools/restyle_tao.py <文件...>
判据: 抽页比对字体/字号/对齐/边框/列宽/行高/纸张方向与泰运一致; 金额与条数不变
变更: 2026-12-10 建
踩过: 只动样式属性, 不碰 cell.value; 合并单元格左右保留
"""
import sys

import openpyxl
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.worksheet.page import PageMargins

FONT = "宋体"
THIN = Side(style="thin")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
W = [4.4, 12.4, 15.5, 29.1, 6.1, 7.9, 8.1, 10.5]


def restyle(path):
    wb = openpyxl.load_workbook(path)
    for ws in wb.worksheets:
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = 9          # A4
        ws.page_setup.fitToWidth = 1
        ws.sheet_properties.pageSetUpPr.fitToPage = False
        ws.page_margins = PageMargins(left=0.4, right=0.4, top=0.5, bottom=0.5)
        ws.oddHeader.center.text = ""
        ws.oddFooter.center.text = ""
        ws.row_dimensions[1].height = 33
        ws.row_dimensions[2].height = 17.25
        ws.row_dimensions[3].height = 26
        ncol = max(ws.max_column, 8)
        for i in range(1, ncol + 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = W[(i - 1) % len(W)]
        for r in range(1, ws.max_row + 1):
            if r >= 4:
                ws.row_dimensions[r].height = 17.25
            for c in range(1, ncol + 1):
                cell = ws.cell(r, c)
                if r == 1:
                    cell.font = Font(name=FONT, size=16, bold=True)
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                elif r == 2:
                    cell.font = Font(name=FONT, size=10)
                    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                elif r == 3:
                    cell.font = Font(name=FONT, size=10, bold=True)
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                    if cell.value is not None:
                        cell.border = BOX
                else:
                    cell.font = Font(name=FONT, size=10)
                    numeric = isinstance(cell.value, (int, float))
                    cell.alignment = Alignment(horizontal="right" if numeric else "center",
                                               vertical="center", wrap_text=True)
                    if cell.value is not None:
                        cell.border = BOX
    wb.save(path)
    print("  已套样式 %s (%d 页)" % (path.split("\\")[-1], len(wb.sheetnames)))


if __name__ == "__main__":
    for p in sys.argv[1:]:
        restyle(p)
