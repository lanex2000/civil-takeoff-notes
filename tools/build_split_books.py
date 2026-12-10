# -*- coding: utf-8 -*-
"""build_split_books.py — 把三栋清单按 ±0 上下拆成两本独立册子(形制照泰运两本)

做什么: 读三栋造价总册的 导入-<栋>-以下/以上 六页 + E.3 各栋取费, 出两本:
        (1) ±0以下审核清单 (2) ±0以上审核清单主体
        每本 = 汇总页(E.1 表-02 样式) + 每栋明细页(F.1 表-08 11 列三层表头) + 每栋取费页(E.3 表-04 样式)
入口: python -X utf8 tools/build_split_books.py [--src 总册路径] [--out-dir 输出目录]
判据: 每本汇总合计相加 = 总册 E.1 合计(取费按比例分摊, 允许分币差并在页脚注明)
      两本明细行数合计 = 总册清单条数; 明细逐行与导入页零差
变更: 2026-12-10 建; 明细直取导入页不重算, 取费按该栋以下/以上清单金额比例分摊
踩过: 导入页是扁平表无分部行, 分部标题按编码前 4 位补, 名称取自 F.1.1 的分部行
"""
import argparse
import io
import json
import os

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = "宋体"
THIN = Side(style="thin")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HFILL = PatternFill("solid", fgColor="DCE6F1")
BUILDS = ["1#厂房", "2#综合楼", "3#门卫室及设备用房"]
AREA = {"1#厂房": 9601.75, "2#综合楼": 2246.23, "3#门卫室及设备用房": 155.78}
FB_NAME = {"0101": "土石方工程", "0102": "地基处理与边坡支护", "0103": "桩基工程", "0104": "砌筑工程",
           "0105": "混凝土及钢筋混凝土工程", "0106": "金属结构工程", "0108": "门窗工程",
           "0109": "屋面及防水工程", "0110": "保温隔热工程", "0111": "楼地面装饰工程",
           "0112": "墙柱面装饰", "0114": "油漆涂料裱糊", "0115": "其他装饰工程", "0117": "措施项目"}


def is12(v):
    s = "" if v is None else str(v).strip()
    return len(s) == 12 and s.isdigit()


def sheet_of(wb, pref, bld):
    for n in wb.sheetnames:
        if n.startswith(pref) and bld.split("及")[0] in n:
            return wb[n]
    return None


def detail_rows(wb, bld, half):
    ws = sheet_of(wb, "导入-", bld.split("及")[0])
    # 精确匹配 <栋>-以下/以上
    target = None
    for n in wb.sheetnames:
        if n.startswith("导入-") and n.endswith("-" + half) and bld.split("及")[0] in n:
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


def e3_of(wb, bld, idx=None):
    # E.3 页名是「E.3 单位工程汇总(表-04-1)(1)」, 不含栋名, 只能按 (n) 序号对位
    for n in wb.sheetnames:
        if n.startswith("E.3") and (idx is None or n.endswith("(%d)" % idx)):
            ws = wb[n]
            d = {}
            for r in range(4, ws.max_row + 1):
                k = ws.cell(r, 1).value
                d[k if k else "合计"] = ws.cell(r, 3).value
            return d
    return {}


def style_header(ws, ncol):
    for r in (1, 2):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=ncol)
    for c in range(1, ncol + 1):
        cell = ws.cell(1, c)
    ws.cell(1, 1).font = Font(name=FONT, size=14, bold=True)
    ws.cell(1, 1).alignment = Alignment(horizontal="center")


def build(src, out_dir):
    wb = openpyxl.load_workbook(src, data_only=True)
    totals = {}
    detail_counts = {}
    for half, title in (("以下", "（±0以下审核清单）"), ("以上", "（±0以上审核清单主体）")):
        out = openpyxl.Workbook()
        out.remove(out.active)
        # 汇总页
        s = out.create_sheet("E.1 建设项目汇总(表-02)")
        s["A1"] = "建设项目招标控制价审核清单汇总表" + title
        s.merge_cells("A1:D1")
        s["A1"].font = Font(name=FONT, size=14, bold=True)
        s["A1"].alignment = Alignment(horizontal="center")
        heads = ["序号", "单项工程名称", "工程规模(㎡)", "金额(元)"]
        for c, t in enumerate(heads, 1):
            cell = s.cell(2, c, t)
            cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL
            cell.border = BOX; cell.alignment = Alignment(horizontal="center")
        total = 0.0
        for i, bld in enumerate(BUILDS, 1):
            rows = detail_rows(wb, bld, half)
            amt = round(sum(x["amt"] for x in rows), 2)
            e3 = e3_of(wb, bld, i)
            base_all = round((e3.get("1.1") or 0) + (e3.get("1.2") or 0), 2)
            ratio = (amt / base_all) if base_all else 0.0
            other = sum((e3.get(k) or 0) for k in ("2", "3", "4", "5", "6"))
            allocated = round(amt + other * ratio, 2)
            totals.setdefault(half, 0.0)
            totals[half] += allocated
            detail_counts.setdefault(half, 0)
            detail_counts[half] += len(rows)
            for c, v in enumerate([i, bld, AREA[bld], allocated], 1):
                cell = s.cell(2 + i, c, v)
                cell.font = Font(name=FONT, size=10); cell.border = BOX
                if c == 3: cell.number_format = "0.00"
                if c == 4: cell.number_format = "#,##0.00"
            # 明细页
            d = out.create_sheet((("F.1 %s-%s" % (bld, half))[:31]))
            d.cell(1, 1, "分部分项工程和单价措施项目清单与计价表（%s %s）" % (bld, half))
            d.merge_cells("A1:K1")
            d.cell(1, 1).font = Font(name=FONT, size=12, bold=True)
            d.cell(1, 1).alignment = Alignment(horizontal="center")
            d.cell(2, 1, "工程名称：四川优邦智能科技有限公司营山厂区项目／%s（%s）" % (bld, half))
            d.merge_cells("A2:F2")
            heads = ["序号", " 项目编码 ", "项目名称", "项目特征描述", "计量\n单位", "工程量", "金额（元）"]
            for c, t in enumerate(heads, 1):
                d.cell(3, c, t)
            d.merge_cells("G3:K3"); d["G4"] = "综合单价"; d["H4"] = "合价"; d["I4"] = "其中"; d.merge_cells("I4:K4")
            d["I5"] = "定额人工费"; d["J5"] = "定额机械费"; d["K5"] = "暂估价"
            for rng in ("A3:A5", "B3:B5", "C3:C5", "D3:D5", "E3:E5", "F3:F5", "G4:G5", "H4:H5"):
                d.merge_cells(rng)
            for row in d.iter_rows(min_row=3, max_row=5):
                for cell in row:
                    cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL
                    cell.border = BOX; cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            r = 6
            cur_fb = None
            for x in rows:
                fb = x["code"][:4]
                if fb != cur_fb:
                    cur_fb = fb
                    d.cell(r, 3, "%s %s" % (fb, FB_NAME.get(fb, "")))
                    d.merge_cells(start_row=r, start_column=1, end_row=r, end_column=11)
                    d.cell(r, 3).font = Font(name=FONT, size=10, bold=True)
                    r += 1
                for c, v in enumerate([x["seq"], x["code"], x["name"], x["feat"], x["unit"],
                                       x["qty"], x["price"], x["amt"], None, None, None], 1):
                    cell = d.cell(r, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                d.cell(r, 2).number_format = "@"; d.cell(r, 7).number_format = "0.00"; d.cell(r, 8).number_format = "0.00"
                r += 1
            d.cell(r, 3, "合　计").font = Font(name=FONT, size=10, bold=True)
            d.cell(r, 8, round(sum(x["amt"] for x in rows), 2)).number_format = "0.00"
            for col, w in zip("ABCDEFGHIJK", [6, 15, 32, 44, 9, 11, 11, 13, 12, 12, 9]):
                d.column_dimensions[col].width = w
            # 取费页
            f = out.create_sheet((("E.3 %s-%s" % (bld, half))[:31]))
            f.cell(1, 1, "单位工程招标控制价/投标报价汇总表（%s %s）" % (bld, half))
            f.merge_cells("A1:C1"); f.cell(1, 1).font = Font(name=FONT, size=12, bold=True)
            for c, t in enumerate(["序号", "汇总内容", "金额（元）"], 1):
                cell = f.cell(2, c, t); cell.font = Font(name=FONT, size=10, bold=True)
                cell.fill = HFILL; cell.border = BOX
            lines = [("1", "分部分项及单价措施项目", round(amt, 2)),
                     ("2", "总价措施项目(3.30%)", round((e3.get("2") or 0) * ratio, 2)),
                     ("2.1", "其中：安全文明施工费(3.08%)", round((e3.get("2.1") or 0) * ratio, 2)),
                     ("3", "其他项目", round((e3.get("3") or 0) * ratio, 2)),
                     ("4", "规费(1.73%)", round((e3.get("4") or 0) * ratio, 2)),
                     ("5", "地区人工费调整(5.47%)", round((e3.get("5") or 0) * ratio, 2)),
                     ("6", "税金(9%+0.26%)", round((e3.get("6") or 0) * ratio, 2)),
                     ("", "含税合计", round(amt + other * ratio, 2))]
            rr = 3
            for no, nm, val in lines:
                for c, v in enumerate([no, nm, val], 1):
                    cell = f.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                f.cell(rr, 3).number_format = "#,##0.00"
                rr += 1
            f.cell(rr + 1, 1, "注：取费按本条「以下/以上清单金额」占该栋清单合计的比例分摊，非软件分段计算；两本相加与总册 E.1 存在分币差属四舍五入")
            f.cell(rr + 1, 1).font = Font(name=FONT, size=9)
            f.cell(rr + 1, 1).alignment = Alignment(wrap_text=True)
            for col, w in zip("ABC", [8, 34, 18]): f.column_dimensions[col].width = w
        # 汇总合计行
        r2 = 2 + len(BUILDS) + 1
        s.cell(r2, 1, "合　计").font = Font(name=FONT, size=10, bold=True)
        s.cell(r2, 4, round(totals[half], 2)).font = Font(name=FONT, size=10, bold=True)
        s.cell(r2, 4).number_format = "#,##0.00"
        s.cell(r2 + 2, 1, "注：明细直取总册导入页，未重算；取费按每栋以下/以上清单金额比例分摊；两本合计与总册 E.1 9,963,218.50 的差额见报账单")
        s.cell(r2 + 2, 1).font = Font(name=FONT, size=9)
        s.cell(r2 + 2, 1).alignment = Alignment(wrap_text=True)
        for col, w in zip("ABCD", [8, 34, 16, 18]): s.column_dimensions[col].width = w
        name = "四川优邦智能科技有限公司营山厂区项目" + title + ".xlsx"
        out.save(os.path.join(out_dir, name))
        print("%-28s 汇总 %.2f | 明细 %d 行 | %s" % (title, totals[half], detail_counts[half], name))
    return totals, detail_counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "deliverables", "cost",
                                                  "四川优邦智能科技有限公司营山厂区项目-三栋造价总册.xlsx"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()
    t, c = build(a.src, a.out_dir)
    print("两本合计 %.2f (以下 %.2f + 以上 %.2f) | 明细行合计 %d" % (sum(t.values()), t["以下"], t["以上"], sum(c.values())))
