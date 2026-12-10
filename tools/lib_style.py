# -*- coding: utf-8 -*-
"""lib_style.py — 册子统一样式后处理(只动样式, 不碰任何单元格值)

做什么: 对已生成的 workbook 统一列宽/行高/数字格式/对齐/小计底纹/打印布局/冻结窗格/字体
入口: from lib_style import polish; polish(wb)  # 在 wb.save() 之前调用
判据: 只在样式层动作; 单元格值一律不改(改完逐格比对必 0 差)
变更: 2026-12-10 建, 收编四项版面要求, 供总册/合订本/专项册/六本分册共用
踩过: 行高若写死 17.25 会把长特征压成一团; 这里对含换行的行清空行高交给 Excel 自适应
"""
from openpyxl.styles import Alignment, Font, PatternFill

FONT = "宋体"
SUB_FILL = PatternFill("solid", fgColor="DDEBF7")
CODE_W = {"编码": 14, "项目编码": 14, "清单码": 14}
NUM_W = {"工程量": 12, "定额工程量": 12, "单价": 12, "综合单价": 12, "合价": 13, "定额单价": 12,
         "定额合价": 13, "金额(元)": 13, "吨位(t)": 12, "单价(元/t)": 12, "合价(元)": 13}
NAME_W = {"名称": 32, "项目名称": 32, "定额名(含标号)": 32, "定额名": 28, "汇总内容": 32, "构件": 30}
FEAT_W = {"项目特征描述": 50}


def _col_width(header):
    h = str(header or "").strip()
    for k, w in FEAT_W.items():
        if h == k or "特征" in h:
            return w
    for k, w in NAME_W.items():
        if h == k or "名称" in h:
            return w
    for k, w in CODE_W.items():
        if "编码" in h or h == "清单码":
            return w
    for k, w in NUM_W.items():
        if h == k:
            return w
    if "单位" in h:
        return 8
    if "序号" in h:
        return 6
    return 11


def _num_fmt(header):
    h = str(header or "")
    if "工程量" in h or "吨位" in h or "定额量" in h:
        return "0.000"
    if "单价" in h or "合价" in h or "金额" in h:
        return "#,##0.00"
    if "数量" in h or h.strip() in ("根", "套", "个", "台次"):
        return "0"
    return None


def polish(wb, header_row=None, freeze_col=None):
    """统一套用版面样式; header_row 缺省自动取含「序号」的首行"""
    for ws in wb.worksheets:
        hr = header_row
        if hr is None:
            for r in range(1, min(ws.max_row, 8) + 1):
                if any(str(ws.cell(r, c).value or "").strip() == "序号" for c in range(1, min(ws.max_column, 12) + 1)):
                    hr = r
                    break
        # 列宽
        if hr:
            for c in range(1, ws.max_column + 1):
                from openpyxl.utils import get_column_letter
                ws.column_dimensions[get_column_letter(c)].width = _col_width(ws.cell(hr, c).value)
        # 表头对齐 + 冻结
        if hr:
            for c in range(1, ws.max_column + 1):
                cell = ws.cell(hr, c)
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.font = Font(name=FONT, size=10, bold=True)
            ws.freeze_panes = "A%d" % (hr + 1)
        # 正文: 对齐/格式/换行行高
        for r in range((hr or 1) + 1, ws.max_row + 1):
            first = str(ws.cell(r, 3).value or "") if ws.max_column >= 3 else ""
            is_sub = any(k in first for k in ("合　计", "合计", "小计", "总　计", "总计"))
            maxlen = 0
            for c in range(1, ws.max_column + 1):
                cell = ws.cell(r, c)
                v = cell.value
                if v is None:
                    continue
                h = str(ws.cell(hr, c).value or "") if hr else ""
                if isinstance(v, (int, float)):
                    fmt = _num_fmt(h)
                    if fmt:
                        cell.number_format = fmt
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                elif "特征" in h:
                    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                    maxlen = max(maxlen, len(str(v)) // 25 + 1)
                elif "编码" in h or h.strip() == "清单码":
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif "单位" in h or "序号" in h:
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                cell.font = Font(name=FONT, size=10, bold=is_sub)
                if is_sub:
                    cell.fill = SUB_FILL
            if maxlen > 1:
                ws.row_dimensions[r].height = round(13.5 * min(maxlen, 6), 2)
        # 打印布局
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = 9
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        if hr:
            ws.print_title_rows = "%d:%d" % (hr, hr)
        ws.oddFooter.center.text = "第 &P 页 / 共 &N 页"
        ws.oddFooter.center.size = 9
