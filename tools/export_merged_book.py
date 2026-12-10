# -*- coding: utf-8 -*-
"""export_merged_book.py — 三栋 × ±0上下 六个单位工程合成一本合订本(46 页)

做什么: 复用 export_single_unit 的取数与出页逻辑, 把六段拼进一本:
        前言 3 页(封面/扉页/总说明) + E.1(六行+合计) + 六段各 7 页(E.3/F.1.1/F.1.2/F.2.1/F.3/F.4/导入)
入口: python -X utf8 tools/export_merged_book.py [--src 总册] [--out-dir 输出目录]
判据: E.1 六行相加 = 9,402,909.20; 明细行合计 160; 每段 F.1.1+F.1.2 == 该段 E.3 第 1 项(逐段 [CHECK][MERGE])
变更: 2026-12-10 建; 六本拆分件保留不动
踩过: 页名后缀必须带【单体-段】, 否则六段同名页打不开
"""
import argparse
import os

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

import export_single_unit as S

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = S.FONT
BOX = S.BOX
HFILL = S.HFILL


def build(src, out_dir):
    wb = openpyxl.load_workbook(src, data_only=True)
    merged = openpyxl.Workbook()
    merged.remove(merged.active)
    segs = []
    for bld, area, sfx in S.BUILDS:
        e3 = S.e3_of(wb, sfx)
        f21 = S.f21_rows(wb, sfx)
        base = round((e3.get("1.1") or 0) + (e3.get("1.2") or 0), 2)
        other = sum((e3.get(k) or 0) for k in ("2", "3", "4", "5", "6"))
        short = bld.split("及")[0]
        for half in ("以下", "以上"):
            rows = S.import_rows(wb, short, half)
            amt = round(sum(x[7] or 0 for x in rows), 2)
            ratio = (amt / base) if base else 0.0
            segs.append(dict(bld=bld, short=short, half=half, area=area, sfx=sfx, e3=e3, f21=f21,
                             rows=rows, amt=amt, ratio=ratio, alloc=round(amt + other * ratio, 2),
                             label="%s-±0%s" % (short, half)))
    # 前言 3 页
    s1 = merged.create_sheet("B.2 工程项目招标控制价封面(封-2)")
    s1["A1"] = "四川优邦智能科技有限公司营山厂区项目"; s1.merge_cells("A1:E1")
    s1["A1"].font = Font(name=FONT, size=16, bold=True); s1["A1"].alignment = Alignment(horizontal="center")
    s1["B2"] = "招标控制价(六单位工程合订本)"; s1.merge_cells("B2:E2")
    s1["B2"].font = Font(name=FONT, size=16, bold=True); s1["B2"].alignment = Alignment(horizontal="center")
    s2 = merged.create_sheet("C.2 工程项目招标控制价扉页(扉-2)")
    s2["A1"] = "招标控制价"; s2["A1"].font = Font(name=FONT, size=16, bold=True)
    s2["A3"] = "工程名称：四川优邦智能科技有限公司营山厂区项目(六单位工程合订本)"
    s2["A4"] = "招标控制价(小写):"
    tot = round(sum(x["alloc"] for x in segs), 2)
    s2["C4"] = tot; s2["C4"].number_format = "#,##0.00"
    s3 = merged.create_sheet("D 工程计价总说明")
    notes = ["1.工程概况", "  本册含六个单位工程: 1#厂房/2#综合楼/3#门卫室及设备用房, 各分 ±0 以下/以上。",
             "2.计价依据", "  定额: 四川省2020计价定额(DE_SC21), 单价 = jj+glf+lr; 清单: 2013 规范工程量清单项目。",
             "3.取费口径", "  总价措施 3.30%(安全文明 3.08% + 其他 0.22%); 规费单列 1.73%; 税金 9%+0.26%; 不设暂列金额。",
             "4.拆分口径", "  明细直取三栋造价总册导入页; 各段取费按本单体以下:以上清单金额比例分摊, 非软件分段计算。"]
    for i, t in enumerate(notes, 1):
        s3.cell(i, 1, t).font = Font(name=FONT, size=10)
    s3.column_dimensions["A"].width = 120
    # E.1 六行
    s4 = merged.create_sheet("E.1 建设项目汇总(表-02)")
    S.head3(s4, "建设项目招标控制价汇总表", "六单位工程合订本", 4)
    S.table_head(s4, ["序号", "单项工程名称", "工程规模(㎡)", "金额(元)"], 3)
    r = 4
    for i, x in enumerate(segs, 1):
        for c, v in enumerate([i, "%s（±0%s）" % (x["short"], x["half"]), x["area"], x["alloc"]], 1):
            cell = s4.cell(r, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
        s4.cell(r, 3).number_format = "0.00"; s4.cell(r, 4).number_format = "#,##0.00"
        r += 1
    s4.cell(r, 1, "合　计").font = Font(name=FONT, size=10, bold=True)
    s4.cell(r, 4, tot).number_format = "#,##0.00"; s4.cell(r, 4).font = Font(name=FONT, size=10, bold=True)
    s4.cell(r + 2, 1, "注：取费按各单体以下/以上清单金额比例分摊, 非软件分段计算")
    s4.cell(r + 2, 1).font = Font(name=FONT, size=9)
    for col, w in zip("ABCD", [8, 34, 16, 18]): s4.column_dimensions[col].width = w
    # E.2 单项工程汇总: 每单体一张(N10 靠它认工程树), 内容为该单体两个单位工程 + 合计
    for bld in ("1#厂房", "2#综合楼", "3#门卫室"):
        mine = [y for y in segs if y["short"] == bld]
        s2e = merged.create_sheet(("E.2 单项工程汇总(表-03)【%s】" % bld)[:31])
        S.head3(s2e, "单项工程招标控制价汇总表", bld, 4)
        S.table_head(s2e, ["序号", "单位工程名称", "金额（元）", "其中：暂估价(元)"], 3)
        rr2 = 4
        sub = 0.0
        for i, y in enumerate(mine, 1):
            for c, v in enumerate([i, "%s（±0%s）" % (y["short"], y["half"]), y["alloc"], None], 1):
                cell = s2e.cell(rr2, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            s2e.cell(rr2, 3).number_format = "#,##0.00"
            sub += y["alloc"]; rr2 += 1
        s2e.cell(rr2, 2, "合　计").font = Font(name=FONT, size=10, bold=True)
        s2e.cell(rr2, 3, round(sub, 2)).number_format = "#,##0.00"
        s2e.cell(rr2, 3).font = Font(name=FONT, size=10, bold=True)
        print("[CHECK][E.2] %s 单项合计 %.2f" % (bld, round(sub, 2)))
        for col, w in zip("ABCD", [8, 32, 18, 18]): s2e.column_dimensions[col].width = w
    # 六段各 7 页
    total_detail = 0
    for x in segs:
        lb = x["label"]; rows = x["rows"]; ratio = x["ratio"]; e3 = x["e3"]; sfx = x["sfx"]
        lbn = "%s-±0%s" % (x["short"], x["half"])   # 页名后缀用短名, 长名会顶过 31 字被截断
        s5 = merged.create_sheet(("E.3 单位工程汇总(表-04-1)【%s】" % lb)[:31])
        S.head3(s5, "单位工程招标控制价汇总表", lb, 3)
        S.table_head(s5, ["序号", "汇总内容", "金额（元）"], 3)
        p11 = round(sum(y[7] or 0 for y in rows if not y[1].startswith("0117")), 2)
        p12 = round(sum(y[7] or 0 for y in rows if y[1].startswith("0117")), 2)
        lines = [("1", "分部分项及单价措施项目", round(p11 + p12, 2)), ("1.1", "分部分项工程", p11),
                 ("1.2", "单价措施项目", p12),
                 ("2", "总价措施项目(3.30%)", round((e3.get("2") or 0) * ratio, 2)),
                 ("2.1", "其中：安全文明施工费(3.08%)", round((e3.get("2.1") or 0) * ratio, 2)),
                 ("3", "其他项目", round((e3.get("3") or 0) * ratio, 2)),
                 ("4", "规费(1.73%)", round((e3.get("4") or 0) * ratio, 2)),
                 ("5", "地区人工费调整(5.47%)", round((e3.get("5") or 0) * ratio, 2)),
                 ("6", "税金(9%+0.26%)", round((e3.get("6") or 0) * ratio, 2)),
                 ("", "含税合计", x["alloc"])]
        rr = 4
        for no, nm, val in lines:
            for c, v in enumerate([no, nm, val], 1):
                cell = s5.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            s5.cell(rr, 3).number_format = "#,##0.00"; rr += 1
        w11 = merged.create_sheet(("F.1.1 分部分项(表-08)【%s】" % lbn)[:31])
        t11 = S.detail_page(w11, "分部分项工程清单与计价表", lb,
                            [y for y in rows if not y[1].startswith("0117")], "分部%s")
        w12 = merged.create_sheet(("F.1.2 单价措施(表-08)【%s】" % lbn)[:31])
        t12 = S.detail_page(w12, "单价措施项目清单与计价表", lb,
                            [y for y in rows if y[1].startswith("0117")], "分部%s")
        total_detail += len(rows)
        if abs(round(t11 + t12, 2) - round(p11 + p12, 2)) > 0.01:
            raise SystemExit("[FAIL][MERGE] %s F.1.1+F.1.2 %.2f != E.3 第1项 %.2f" % (lb, t11 + t12, p11 + p12))
        print("[CHECK][MERGE] %s F.1.1 %.2f + F.1.2 %.2f = %.2f == E.3 第1项" % (lb, t11, t12, t11 + t12))
        s8 = merged.create_sheet(("F.2.1 综合单价分析表(表-09)【%s】" % lb)[:31])
        S.head3(s8, "分部分项及单价措施项目综合单价分析表", lb, 11)
        S.table_head(s8, ["序号", "编码", "名称", "单位", "工程量", "综合单价", "人工费", "材料费", "机械费", "管理费", "利润"], 3)
        rr = 4; n = 0
        for y in rows:
            src21 = x["f21"].get(y[1])
            if not src21:
                continue
            n += 1
            for c, v in enumerate([n, y[1], y[2], y[4], y[5], y[6]] + list(src21[6:11]), 1):
                cell = s8.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            for c in range(6, 12): s8.cell(rr, c).number_format = "0.00"
            rr += 1
        for col, w in zip("ABCDEFGHIJK", [5, 15, 28, 8, 11, 11, 11, 11, 11, 11, 11]):
            s8.column_dimensions[col].width = w
        s9 = merged.create_sheet(("F.3 信息价调差【%s】" % lb)[:31])
        S.head3(s9, "主材信息价调差表(本段按清单金额比例分摊)", lb, 5)
        S.table_head(s9, ["序号", "材料", "单位", "本段用量", "调差额(元)"], 3)
        rr = 4
        for nn in wb.sheetnames:
            if nn.startswith("F.3") and nn.endswith(sfx):
                f3 = wb[nn]
                for r2 in range(4, f3.max_row + 1):
                    lab = f3.cell(r2, 2).value; q = f3.cell(r2, 4).value; adj = f3.cell(r2, 7).value
                    if not lab or "合" in str(lab) or not isinstance(q, (int, float)):
                        continue
                    for c, v in enumerate([rr - 3, lab, f3.cell(r2, 3).value, round(q * ratio, 3),
                                           round((adj or 0) * ratio, 2)], 1):
                        cell = s9.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                    rr += 1
        for col, w in zip("ABCDE", [6, 30, 8, 14, 16]): s9.column_dimensions[col].width = w
        s10 = merged.create_sheet(("F.4 总价措施(表-11)【%s】" % lb)[:31])
        S.head3(s10, "总价措施项目清单与计价表", lb, 6)
        S.table_head(s10, ["序号", "项目编码", "项目名称", "计算基础", "费率(%)", "金额(元)"], 3)
        rr = 4
        for nn in wb.sheetnames:
            if nn.startswith("F.4") and nn.endswith(sfx):
                f4 = wb[nn]
                for r2 in range(4, f4.max_row + 1):
                    nm = f4.cell(r2, 3).value
                    if not nm:
                        continue
                    a4 = f4.cell(r2, 6).value
                    val = round((a4 or 0) * ratio, 2) if isinstance(a4, (int, float)) else a4
                    for c, v in enumerate([f4.cell(r2, 1).value, f4.cell(r2, 2).value, nm,
                                           f4.cell(r2, 4).value, f4.cell(r2, 5).value, val], 1):
                        cell = s10.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                    s10.cell(rr, 6).number_format = "0.00"; rr += 1
        for col, w in zip("ABCDEF", [6, 15, 30, 30, 9, 14]): s10.column_dimensions[col].width = w
        si = merged.create_sheet(("导入-%s-%s" % (x["short"], x["half"]))[:31])
        for c, t in enumerate(["序号", "项目编码", "项目名称", "项目特征描述", "计量单位", "工程量", "综合单价", "合价"], 1):
            cell = si.cell(1, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
        for i, y in enumerate(rows, 2):
            for c, v in enumerate([i - 1, y[1], y[2], y[3], y[4], y[5], y[6], y[7]], 1):
                cell = si.cell(i, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            si.cell(i, 2).number_format = "@"
        for col, w in zip("ABCDEFGH", [6, 16, 34, 44, 10, 12, 11, 14]): si.column_dimensions[col].width = w
    name = "四川优邦智能科技有限公司营山厂区项目-六单位工程合订本.xlsx"
    merged.save(os.path.join(out_dir, name))
    print("页数 %d | E.1 合计 %.2f | 明细 %d 行 | %s" % (len(merged.sheetnames), tot, total_detail, name))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "deliverables", "cost",
                                                  "四川优邦智能科技有限公司营山厂区项目-三栋造价总册.xlsx"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()
    build(a.src, a.out_dir)
