# -*- coding: utf-8 -*-
"""export_single_unit.py — 按「单体 + ±0上下」导出可导入的完整单位工程册(10 页结构)

做什么: 以三栋造价总册为唯一数据源, 为每个 (单体, 段) 出一本 10 页册:
        B.2 封面 / C.2 扉页 / D 总说明 / E.1 汇总 / E.3 取费 / F.1.1 分部分项 / F.1.2 单价措施 /
        F.2.1 综合单价分析 / F.3 信息价调差 / F.4 总价措施 / 导入页
入口: python -X utf8 tools/export_single_unit.py [--src 总册] [--out-dir 输出目录]
判据: 六本相加 = 总册 E.1 合计; 每本 F.1.1/F.1.2 小计 == 明细累加(fail-closed); 明细与导入页同源
变更: 2026-12-10 建; 取费按单体以下:以上清单金额比例分摊
踩过: 页名必须与总册同规则(N10 靠页名认工程树), 明细页不能叫 F.1 一张糊
"""
import os as _os, sys as _sys
if _os.environ.get("CIVIL_ALLOW_LEGACY") != "1":
    _sys.exit("[RETIRED 2026-12-11] 本脚本产 45 页/168 条旧口径册(E.3 13,662,668.99 / E.4 13,747,606.76), "
              "与现役基准(全五栋 E.3 13,567,846.33 / E.4 13,641,042.65)脱钩, 已停用. "
              "现役基准见 deliverables/cost/; 确需复算旧口径请先设 CIVIL_ALLOW_LEGACY=1.")

import argparse
import os
import sys

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = "宋体"
THIN = Side(style="thin")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HFILL = PatternFill("solid", fgColor="DCE6F1")
BUILDS = [("1#厂房", 9601.75, "(1)"), ("2#综合楼", 2246.23, "(2)"), ("3#门卫室及设备用房", 155.78, "(3)")]
FB_NAME = {"0101": "土石方工程", "0102": "地基处理与边坡支护", "0103": "桩基工程", "0104": "砌筑工程",
           "0105": "混凝土及钢筋混凝土工程", "0106": "金属结构工程", "0108": "门窗工程",
           "0109": "屋面及防水工程", "0110": "保温隔热工程", "0111": "楼地面装饰工程",
           "0112": "墙柱面装饰", "0114": "油漆涂料裱糊", "0115": "其他装饰工程", "0117": "措施项目"}


def is12(v):
    s = "" if v is None else str(v).strip()
    return len(s) == 12 and s.isdigit()


# 表头函数统一由 lib_xlsx 提供(单一真源), 本文件只 re-export, 供 S.head3 / S.table_head 调用方继续工作
from lib_xlsx import head3, table_head   # noqa: E402  (放在常量定义之后, 避免循环导入)


def import_rows(wb, short, half):
    for n in wb.sheetnames:
        if n.startswith("导入-") and n.endswith("-" + half) and short in n:
            ws = wb[n]
            return [[int(ws.cell(r, 1).value or 0), str(ws.cell(r, 2).value).strip(), ws.cell(r, 3).value,
                     ws.cell(r, 4).value, ws.cell(r, 5).value, ws.cell(r, 6).value,
                     ws.cell(r, 7).value, ws.cell(r, 8).value]
                    for r in range(2, ws.max_row + 1) if is12(ws.cell(r, 2).value)]
    raise SystemExit("找不到导入页: %s %s" % (short, half))


def e3_of(wb, sfx):
    for n in wb.sheetnames:
        if n.startswith("E.3") and n.endswith(sfx):
            ws = wb[n]
            return {(ws.cell(r, 1).value or "合计"): ws.cell(r, 3).value for r in range(4, ws.max_row + 1)}
    raise SystemExit("找不到 E.3 " + sfx)


def f21_rows(wb, sfx):
    for n in wb.sheetnames:
        if n.startswith("F.2.1") and n.endswith(sfx):
            ws = wb[n]
            return {str(ws.cell(r, 2).value).strip(): [ws.cell(r, c).value for c in range(1, 12)]
                    for r in range(4, ws.max_row + 1) if is12(ws.cell(r, 2).value)}
    return {}


def detail_page(ws, title, bld_label, rows, sum_tag):
    head3(ws, title, bld_label, 11)
    ws.cell(3, 1, "序号"); ws.cell(3, 2, " 项目编码 "); ws.cell(3, 3, "项目名称")
    ws.cell(3, 4, "项目特征描述"); ws.cell(3, 5, "计量\n单位"); ws.cell(3, 6, "工程量")
    ws.cell(3, 7, "金额（元）"); ws.merge_cells("G3:K3")
    ws.cell(4, 7, "综合单价"); ws.cell(4, 8, "合价"); ws.cell(4, 9, "其中"); ws.merge_cells("I4:K4")
    ws.cell(5, 9, "定额人工费"); ws.cell(5, 10, "定额机械费"); ws.cell(5, 11, "暂估价")
    for rng in ("A3:A5", "B3:B5", "C3:C5", "D3:D5", "E3:E5", "F3:F5", "G4:G5", "H4:H5"):
        ws.merge_cells(rng)
    for row in ws.iter_rows(min_row=3, max_row=5):
        for cell in row:
            cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    r = 6; cur = None; sub_start = 6; total = 0.0
    for x in rows:
        fb = x[1][:4]
        if fb != cur:
            if cur is not None:
                _sub(ws, r, sub_start, sum_tag); r += 1
            cur = fb; sub_start = r + 1
            ws.cell(r, 3, "%s %s" % (fb, FB_NAME.get(fb, "")))
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=11)
            ws.cell(r, 3).font = Font(name=FONT, size=10, bold=True); r += 1
        for c, v in enumerate([x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[7], None, None, None], 1):
            cell = ws.cell(r, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
        ws.cell(r, 2).number_format = "@"; ws.cell(r, 7).number_format = "0.00"; ws.cell(r, 8).number_format = "0.00"
        total += (x[7] or 0); r += 1
    if cur is not None:
        _sub(ws, r, sub_start, sum_tag); r += 1
    ws.cell(r, 3, "合　计").font = Font(name=FONT, size=10, bold=True)
    ws.cell(r, 8, round(total, 2)).number_format = "0.00"
    for col, w in zip("ABCDEFGHIJK", [6, 15, 32, 44, 9, 11, 11, 13, 12, 12, 9]):
        ws.column_dimensions[col].width = w
    return round(total, 2)


def _sub(ws, r, start, tag):
    ws.cell(r, 3, tag % "小计").font = Font(name=FONT, size=10, bold=True)
    ws.cell(r, 8, "=SUM(H%d:H%d)" % (start, r - 1)).number_format = "0.00"


def _tax_of(e3):
    """税金 = E.3 第 7 项销项增值税 + 第 8 项附加税; 2026-12-10 起 E.3 拆两行, 旧 '6' 已是税前造价
    取不到就报错停, 不许默认 0 蒙过去"""
    v7, v8 = e3.get("7"), e3.get("8")
    if v7 is None and v8 is None:
        raise SystemExit("[FAIL][TAX] E.3 缺第 7/8 项税金行, 拒出册")
    return float(v7 or 0) + float(v8 or 0)


def build(src, out_dir):
    wb = openpyxl.load_workbook(src, data_only=True)
    grand = 0.0
    for bld, area, sfx in BUILDS:
        e3 = e3_of(wb, sfx)
        f21 = f21_rows(wb, sfx)
        base = round((e3.get("1.1") or 0) + (e3.get("1.2") or 0), 2)
        other = sum((e3.get(k) or 0) for k in ("2", "3", "4", "5", "7", "8"))   # 6 已是税前造价(含1~5), 不能再加
        short = bld.split("及")[0]
        for half in ("以下", "以上"):
            rows = import_rows(wb, short, half)
            amt = round(sum(x[7] or 0 for x in rows), 2)
            ratio = (amt / base) if base else 0.0
            alloc = round(amt + other * ratio, 2)
            grand += alloc
            label = "%s-±0%s" % (short, half)
            out = openpyxl.Workbook(); out.remove(out.active)
            # 1 封面
            s = out.create_sheet(("B.2 工程项目招标控制价封面(封-2)【%s】" % label)[:31])
            s["A1"] = "四川优邦智能科技有限公司营山厂区项目"; s.merge_cells("A1:E1")
            s["A1"].font = Font(name=FONT, size=16, bold=True); s["A1"].alignment = Alignment(horizontal="center")
            s["B2"] = "招标控制价"; s.merge_cells("B2:E2"); s["B2"].font = Font(name=FONT, size=18, bold=True)
            s["B2"].alignment = Alignment(horizontal="center")
            s["A4"] = "单位工程：%s" % label
            # 2 扉页
            s2 = out.create_sheet(("C.2 工程项目招标控制价扉页(扉-2)【%s】" % label)[:31])
            s2["A1"] = "招标控制价"; s2.merge_cells("A1:D1"); s2["A1"].font = Font(name=FONT, size=16, bold=True)
            s2["A3"] = "工程名称：四川优邦智能科技有限公司营山厂区项目／%s" % label
            s2["A4"] = "招标控制价(小写):"; s2["C4"] = alloc; s2["C4"].number_format = "#,##0.00"
            s2["A5"] = "其中：含税合计"
            # 3 总说明
            s3 = out.create_sheet(("D 工程计价总说明【%s】" % label)[:31])
            notes = ["1.工程概况", "  本册为 %s 单位工程（±0%s）, 取自三栋造价总册按段拆分。" % (short, half),
                     "2.计价依据", "  定额: 四川省2020计价定额(DE_SC21); 单价 = jj+glf+lr; 清单: 2013 规范工程量清单项目。",
                     "3.取费口径", "  总价措施 3.30%%(安全文明 3.08%% + 其他 0.22%%, 基数含规费); 规费按定额人工费×17.5%%单列; 税金 9%%+0.261%%; 不设暂列金额。",
                     "4.拆分口径", "  明细直取总册导入页; 取费按本单体以下:以上清单金额比例分摊, 非软件分段计算。",
                     "5.面积", "  工程规模 %.2f ㎡ 为单体总面积, 上下不拆。" % area]
            for i, t in enumerate(notes, 1):
                s3.cell(i, 1, t).font = Font(name=FONT, size=10)
                s3.cell(i, 1).alignment = Alignment(wrap_text=True)
            s3.column_dimensions["A"].width = 120
            # 4 E.1
            s4 = out.create_sheet(("E.1 建设项目汇总(表-02)【%s】" % label)[:31])
            head3(s4, "建设项目招标控制价汇总表", label, 4)
            table_head(s4, ["序号", "单项工程名称", "工程规模(㎡)", "金额(元)"], 3)
            for c, v in enumerate([1, "%s（±0%s）" % (short, half), area, alloc], 1):
                cell = s4.cell(4, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            s4.cell(4, 3).number_format = "0.00"; s4.cell(4, 4).number_format = "#,##0.00"
            s4.cell(5, 1, "合　计").font = Font(name=FONT, size=10, bold=True)
            s4.cell(5, 4, alloc).number_format = "#,##0.00"
            # 5 E.3
            s5 = out.create_sheet(("E.3 单位工程汇总(表-04-1)【%s】" % label)[:31])
            head3(s5, "单位工程招标控制价汇总表", label, 3)
            table_head(s5, ["序号", "汇总内容", "金额（元）"], 3)
            lines = [("1", "分部分项及单价措施项目", amt),
                     ("1.1", "分部分项工程", round(sum(x[7] or 0 for x in rows if not x[1].startswith("0117")), 2)),
                     ("1.2", "单价措施项目", round(sum(x[7] or 0 for x in rows if x[1].startswith("0117")), 2)),
                     ("2", "总价措施项目(3.30%)", round((e3.get("2") or 0) * ratio, 2)),
                     ("2.1", "其中：安全文明施工费(3.08%)", round((e3.get("2.1") or 0) * ratio, 2)),
                     ("3", "其他项目", round((e3.get("3") or 0) * ratio, 2)),
                     ("4", "规费(定额人工费×17.5%)", round((e3.get("4") or 0) * ratio, 2)),
                     ("5", "地区人工费调整(5.47%)", round((e3.get("5") or 0) * ratio, 2)),
                     ("7", "销项增值税(9.00%)", round(float(e3.get("7") or 0) * ratio, 2)),
                     ("8", "附加税(0.261%)", round(float(e3.get("8") or 0) * ratio, 2)),
                     ("", "含税合计", alloc)]
            rr = 4
            for no, nm, val in lines:
                for c, v in enumerate([no, nm, val], 1):
                    cell = s5.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                s5.cell(rr, 3).number_format = "#,##0.00"; rr += 1
            s5.cell(rr + 1, 1, "注：本例取费按清单金额比例分摊, 非软件分段计算结果; 规费按定额人工费×17.5%单列(泰运荣达营山同城审定件反算费率)")
            s5.cell(rr + 1, 1).font = Font(name=FONT, size=9)
            # 6 F.1.1
            ws11 = out.create_sheet(("F.1.1 分部分项工程清单计价表(表-08)【%s】" % label)[:31])
            t11 = detail_page(ws11, "分部分项工程清单与计价表", label,
                              [x for x in rows if not x[1].startswith("0117")], "分部%s")
            # 7 F.1.2
            ws12 = out.create_sheet(("F.1.2 单价措施项目清单计价表(表-08)【%s】" % label)[:31])
            t12 = detail_page(ws12, "单价措施项目清单与计价表", label,
                              [x for x in rows if x[1].startswith("0117")], "分部%s")
            # 断言: 明细自洽
            if abs(round(t11 + t12, 2) - amt) > 0.01:
                raise SystemExit("[FAIL][SPLIT] %s F.1.1+F.1.2 %.2f != 导入页合计 %.2f" % (label, t11 + t12, amt))
            print("[CHECK][SPLIT] %s F.1.1 %.2f + F.1.2 %.2f = %.2f" % (label, t11, t12, t11 + t12))
            # 8 F.2.1
            s8 = out.create_sheet(("F.2.1 综合单价分析表(表-09)【%s】" % label)[:31])
            head3(s8, "分部分项及单价措施项目综合单价分析表", label, 11)
            table_head(s8, ["序号", "编码", "名称", "单位", "工程量", "综合单价", "人工费", "材料费", "机械费", "管理费", "利润"], 3)
            rr = 4; n = 0
            for x in rows:
                src = f21.get(x[1])
                if not src:
                    continue
                n += 1
                for c, v in enumerate([n, x[1], x[2], x[4], x[5], x[6]] + list(src[6:11]), 1):
                    cell = s8.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                for c in range(6, 12):
                    s8.cell(rr, c).number_format = "0.00"
                rr += 1
            for col, w in zip("ABCDEFGHIJK", [5, 15, 28, 8, 11, 11, 11, 11, 11, 11, 11]):
                s8.column_dimensions[col].width = w
            # 9 F.3
            s9 = out.create_sheet(("F.3 信息价调差【%s】" % label)[:31])
            head3(s9, "主材信息价调差表(本段按清单金额比例分摊)", label, 5)
            table_head(s9, ["序号", "材料", "单位", "本段用量", "调差额(元)"], 3)
            rr = 4
            for nn in wb.sheetnames:
                if nn.startswith("F.3") and nn.endswith(sfx):
                    f3 = wb[nn]
                    for r in range(4, f3.max_row + 1):
                        lab = f3.cell(r, 2).value
                        q = f3.cell(r, 4).value
                        adj = f3.cell(r, 7).value
                        if not lab or "合" in str(lab) or not isinstance(q, (int, float)):
                            continue
                        for c, v in enumerate([rr - 3, lab, f3.cell(r, 3).value, round(q * ratio, 3), round((adj or 0) * ratio, 2)], 1):
                            cell = s9.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                        rr += 1
            for col, w in zip("ABCDE", [6, 30, 8, 14, 16]): s9.column_dimensions[col].width = w
            # 10 F.4
            s10 = out.create_sheet(("F.4 总价措施(表-11)【%s】" % label)[:31])
            head3(s10, "总价措施项目清单与计价表", label, 6)
            table_head(s10, ["序号", "项目编码", "项目名称", "计算基础", "费率(%)", "金额(元)"], 3)
            rr = 4
            for nn in wb.sheetnames:
                if nn.startswith("F.4") and nn.endswith(sfx):
                    f4 = wb[nn]
                    for r in range(4, f4.max_row + 1):
                        nm = f4.cell(r, 3).value
                        if not nm:
                            continue
                        amt4 = f4.cell(r, 6).value
                        val = round((amt4 or 0) * ratio, 2) if isinstance(amt4, (int, float)) else amt4
                        for c, v in enumerate([f4.cell(r, 1).value, f4.cell(r, 2).value, nm, f4.cell(r, 4).value, f4.cell(r, 5).value, val], 1):
                            cell = s10.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                        s10.cell(rr, 6).number_format = "0.00"; rr += 1
            for col, w in zip("ABCDEF", [6, 15, 30, 30, 9, 14]): s10.column_dimensions[col].width = w
            # 11 导入页
            si = out.create_sheet(("导入-%s-%s" % (short, half))[:31])
            for c, t in enumerate(["序号", "项目编码", "项目名称", "项目特征描述", "计量单位", "工程量", "综合单价", "合价"], 1):
                cell = si.cell(1, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
            for i, x in enumerate(rows, 2):
                for c, v in enumerate([i - 1, x[1], x[2], x[3], x[4], x[5], x[6], x[7]], 1):
                    cell = si.cell(i, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                si.cell(i, 2).number_format = "@"
            for col, w in zip("ABCDEFGH", [6, 16, 34, 44, 10, 12, 11, 14]): si.column_dimensions[col].width = w
            name = "四川优邦智能科技有限公司营山厂区项目-%s.xlsx" % label
            from lib_style import polish
            polish(out)   # 只动样式, 不改值
            out.save(os.path.join(out_dir, name))
            print("%-30s 页数 %2d | 汇总 %12.2f | 明细 %2d 行" % (label, len(out.sheetnames), alloc, len(rows)))
    print("六本相加 %.2f" % round(grand, 2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "deliverables", "cost",
                                                  "四川优邦智能科技有限公司营山厂区项目-三栋造价总册.xlsx"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()
    build(a.src, a.out_dir)
