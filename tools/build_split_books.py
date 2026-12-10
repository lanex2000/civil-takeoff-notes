# -*- coding: utf-8 -*-
"""build_split_books.py — 把优邦三栋清单按「单体 + ±0 上下」拆成 6 本独立册子

做什么: 读三栋造价总册的 导入-<栋>-以下/以上 六页(明细) 与 E.3(取费), 出 6 本:
        每本 = 汇总页(E.1 表-02 样式, 本单体本段一行+合计) + 明细页(F.1 表-08 11 列三层表头) + 取费页(E.3 表-04 样式)
入口: python -X utf8 tools/build_split_books.py [--src 总册] [--out-dir 输出目录]
判据: 6 本汇总相加 = 总册 E.1 合计; 每本明细行数 = 对应导入页 12 位清单行数; 明细直取不重算
变更: 2026-12-10 建(两本版) / 同日改 6 本版(单体×上下)
踩过: E.3 页名不含栋名, 只能按 (n) 序号对位; 取费按该单体以下:以上清单金额比例分摊, 页脚注明非软件分段
"""
import argparse
import os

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


def detail_rows(wb, bld, half):
    short = bld.split("及")[0]
    target = None
    for n in wb.sheetnames:
        if n.startswith("导入-") and n.endswith("-" + half) and short in n:
            target = n
    ws = wb[target]
    out = []
    for r in range(2, ws.max_row + 1):
        if is12(ws.cell(r, 2).value):
            out.append({"seq": len(out) + 1, "code": str(ws.cell(r, 2).value).strip(),
                        "name": ws.cell(r, 3).value, "feat": ws.cell(r, 4).value,
                        "unit": ws.cell(r, 5).value, "qty": ws.cell(r, 6).value,
                        "price": ws.cell(r, 7).value, "amt": ws.cell(r, 8).value or 0})
    return out


def e3_of(wb, sfx):
    for n in wb.sheetnames:
        if n.startswith("E.3") and n.endswith(sfx):
            ws = wb[n]
            return {(ws.cell(r, 1).value or "合计"): ws.cell(r, 3).value for r in range(4, ws.max_row + 1)}
    return {}


def build(src, out_dir):
    wb = openpyxl.load_workbook(src, data_only=True)
    grp_total = 0.0
    for bld, area, sfx in BUILDS:
        e3 = e3_of(wb, sfx)
        base_all = round((e3.get("1.1") or 0) + (e3.get("1.2") or 0), 2)
        other_all = sum((e3.get(k) or 0) for k in ("2", "3", "4", "5", "6"))
        for half in ("以下", "以上"):
            rows = detail_rows(wb, bld, half)
            amt = round(sum(x["amt"] for x in rows), 2)
            ratio = (amt / base_all) if base_all else 0.0
            allocated = round(amt + other_all * ratio, 2)
            grp_total += allocated
            out = openpyxl.Workbook(); out.remove(out.active)
            s = out.create_sheet("E.1 建设项目汇总(表-02)")
            s["A1"] = "建设项目招标控制价审核清单汇总表（%s ±0%s）" % (bld, half)
            s.merge_cells("A1:D1"); s["A1"].font = Font(name=FONT, size=14, bold=True)
            for c, t in enumerate(["序号", "单项工程名称", "工程规模(㎡)", "金额(元)"], 1):
                cell = s.cell(2, c, t); cell.font = Font(name=FONT, size=10, bold=True)
                cell.fill = HFILL; cell.border = BOX; cell.alignment = Alignment(horizontal="center")
            for c, v in enumerate([1, "%s（±0%s）" % (bld, half), area, allocated], 1):
                cell = s.cell(3, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            s.cell(3, 3).number_format = "0.00"; s.cell(3, 4).number_format = "#,##0.00"
            s.cell(4, 1, "合　计").font = Font(name=FONT, size=10, bold=True)
            s.cell(4, 4, allocated).font = Font(name=FONT, size=10, bold=True)
            s.cell(4, 4).number_format = "#,##0.00"
            s.cell(6, 1, "注：明细直取总册导入页未重算；取费按本单体「以下:以上」清单金额比例分摊（非软件分段计算）；面积为单体总面积, 上下不拆")
            s.cell(6, 1).font = Font(name=FONT, size=9); s.cell(6, 1).alignment = Alignment(wrap_text=True)
            for col, w in zip("ABCD", [8, 40, 16, 18]): s.column_dimensions[col].width = w
            d = out.create_sheet("F.1 分部分项及单价措施(表-08)")
            d.cell(1, 1, "分部分项工程和单价措施项目清单与计价表（%s ±0%s）" % (bld, half))
            d.merge_cells("A1:K1"); d.cell(1, 1).font = Font(name=FONT, size=12, bold=True)
            d.cell(1, 1).alignment = Alignment(horizontal="center")
            d.cell(2, 1, "工程名称：四川优邦智能科技有限公司营山厂区项目／%s（%s）" % (bld, half))
            d.merge_cells("A2:F2")
            for c, t in enumerate(["序号", " 项目编码 ", "项目名称", "项目特征描述", "计量\n单位", "工程量", "金额（元）"], 1):
                d.cell(3, c, t)
            d.merge_cells("G3:K3"); d["G4"] = "综合单价"; d["H4"] = "合价"; d["I4"] = "其中"; d.merge_cells("I4:K4")
            d["I5"] = "定额人工费"; d["J5"] = "定额机械费"; d["K5"] = "暂估价"
            for rng in ("A3:A5", "B3:B5", "C3:C5", "D3:D5", "E3:E5", "F3:F5", "G4:G5", "H4:H5"):
                d.merge_cells(rng)
            for row in d.iter_rows(min_row=3, max_row=5):
                for cell in row:
                    cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            r = 6; cur = None
            for x in rows:
                fb = x["code"][:4]
                if fb != cur:
                    cur = fb
                    d.cell(r, 3, "%s %s" % (fb, FB_NAME.get(fb, "")))
                    d.merge_cells(start_row=r, start_column=1, end_row=r, end_column=11)
                    d.cell(r, 3).font = Font(name=FONT, size=10, bold=True); r += 1
                for c, v in enumerate([x["seq"], x["code"], x["name"], x["feat"], x["unit"], x["qty"],
                                       x["price"], x["amt"], None, None, None], 1):
                    cell = d.cell(r, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                d.cell(r, 2).number_format = "@"; d.cell(r, 7).number_format = "0.00"; d.cell(r, 8).number_format = "0.00"
                r += 1
            d.cell(r, 3, "合　计").font = Font(name=FONT, size=10, bold=True)
            d.cell(r, 8, amt).number_format = "0.00"
            for col, w in zip("ABCDEFGHIJK", [6, 15, 32, 44, 9, 11, 11, 13, 12, 12, 9]): d.column_dimensions[col].width = w
            f = out.create_sheet("E.3 单位工程汇总(表-04)")
            f.cell(1, 1, "单位工程招标控制价/投标报价汇总表（%s ±0%s）" % (bld, half))
            f.merge_cells("A1:C1"); f.cell(1, 1).font = Font(name=FONT, size=12, bold=True)
            for c, t in enumerate(["序号", "汇总内容", "金额（元）"], 1):
                cell = f.cell(2, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
            lines = [("1", "分部分项及单价措施项目", amt),
                     ("2", "总价措施项目(3.30%)", round((e3.get("2") or 0) * ratio, 2)),
                     ("2.1", "其中：安全文明施工费(3.08%)", round((e3.get("2.1") or 0) * ratio, 2)),
                     ("3", "其他项目", round((e3.get("3") or 0) * ratio, 2)),
                     ("4", "规费(1.73%)", round((e3.get("4") or 0) * ratio, 2)),
                     ("5", "地区人工费调整(5.47%)", round((e3.get("5") or 0) * ratio, 2)),
                     ("6", "税金(9%+0.26%)", round((e3.get("6") or 0) * ratio, 2)),
                     ("", "含税合计", allocated)]
            rr = 3
            for no, nm, val in lines:
                for c, v in enumerate([no, nm, val], 1):
                    cell = f.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                f.cell(rr, 3).number_format = "#,##0.00"; rr += 1
            f.cell(rr + 1, 1, "注：取费按本单体以下/以上清单金额比例分摊, 非软件分段计算; 规费单列 1.73%(泰运荣达营山同城审定件实测), 综合单价不含规费")
            f.cell(rr + 1, 1).font = Font(name=FONT, size=9); f.cell(rr + 1, 1).alignment = Alignment(wrap_text=True)
            for col, w in zip("ABC", [8, 34, 18]): f.column_dimensions[col].width = w
            name = "四川优邦智能科技有限公司营山厂区项目-%s-±0%s.xlsx" % (bld.split("及")[0], half)
            out.save(os.path.join(out_dir, name))
            print("%-34s 汇总 %12.2f | 明细 %2d 行 | %.1f KB" % (name[-30:], allocated, len(rows),
                  os.path.getsize(os.path.join(out_dir, name)) / 1024))
    print("六本相加 %.2f" % round(grp_total, 2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "deliverables", "cost",
                                                  "四川优邦智能科技有限公司营山厂区项目-三栋造价总册.xlsx"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()
    build(a.src, a.out_dir)
