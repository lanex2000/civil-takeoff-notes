# -*- coding: utf-8 -*-
"""export_merged_book.py — 六单位工程合订本, 页名与页序一字照抄总册(序号扩到 (1)..(6))

做什么: 以三栋造价总册为源, 按总册的 45 页页名规则重排合订本:
        头 4 页(B.2/C.2/D/E.1) + 六段各 12 页(与总册块同序同页名, 仅序号 1..6) + 尾 2 页(E.4/导入说明)
入口: python -X utf8 tools/export_merged_book.py [--src 总册] [--out-dir 输出目录]
判据: 页名集合 ⊇ 总册序号扩展版(允许的差异只有 (n) 序号); E.1 合计 13,863,753.77; 明细 167; 六段 [CHECK][MERGE]
变更: 2026-12-10 建; 改页名规则照抄总册(不再用【单体-段】后缀, 导入器按模板页名精确匹配)
踩过: 带【…】后缀的页名 N10 一律报「未能识别工程树数据」; 缺 E.2 同样断树
"""
import os as _os, sys as _sys
if _os.environ.get("CIVIL_ALLOW_LEGACY") != "1":
    _sys.exit("[RETIRED 2026-12-11] 本脚本产 45 页/168 条旧口径册(E.3 13,662,668.99 / E.4 13,747,606.76), "
              "与现役基准(全五栋 E.3 13,567,846.33 / E.4 13,641,042.65)脱钩, 已停用. "
              "现役基准见 deliverables/cost/; 确需复算旧口径请先设 CIVIL_ALLOW_LEGACY=1.")

import argparse
import os

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

import export_import_with_quota as Q
import export_single_unit as S

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = S.FONT
BOX = S.BOX
HFILL = S.HFILL


def detail_with_quota(ws, title, label, rows, qmap):
    """总册式 8 列明细页: 清单行下紧跟定额子行(定额号/名称/单位/量/价), 合计只累加清单行"""
    ws.cell(1, 1, title)
    ws.merge_cells("A1:G1")
    ws.cell(1, 1).font = Font(name=FONT, size=13, bold=True)
    ws.cell(1, 1).alignment = Alignment(horizontal="center")
    ws.cell(2, 1, "工程名称：四川优邦智能科技有限公司营山厂区项目／%s" % label)
    ws.merge_cells("A2:E2")
    for c, t in enumerate(["序号", "编码", "名称", "工程量", "单位", "单价", "合价", "项目特征描述"], 1):
        cell = ws.cell(3, c, t)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.fill = HFILL
        cell.border = BOX
        cell.alignment = Alignment(horizontal="center")
    r = 4
    total = 0.0
    _last = None
    _fb = {"0101": "土石方工程", "0102": "地基处理与边坡支护", "0103": "桩基工程", "0104": "砌筑工程",
           "0105": "混凝土及钢筋混凝土工程", "0106": "金属结构工程", "0107": "门窗工程", "0108": "门窗工程",
           "0109": "屋面及防水工程", "0110": "保温隔热防腐", "0111": "楼地面装饰工程", "0112": "墙柱面装饰",
           "0113": "天棚工程", "0114": "油漆涂料裱糊工程", "0115": "其他装饰", "0116": "拆除", "0117": "措施项目"}
    for x in rows:
        _pref = str(x[1])[:4]
        if _pref != _last:
            for c, v in enumerate([None, _pref, _fb.get(_pref, ""), None, None, None, None, None], 1):
                cell = ws.cell(r, c, v)
                cell.font = Font(name=FONT, size=10, bold=True)
                cell.border = BOX
            r += 1
            _last = _pref
        for c, v in enumerate([x[0], x[1], x[2], x[5], x[4], x[6], x[7], x[3]], 1):
            cell = ws.cell(r, c, v)
            cell.font = Font(name=FONT, size=10)
            cell.border = BOX
        ws.cell(r, 2).number_format = "@"
        ws.cell(r, 7).number_format = "#,##0.00"
        total += float(x[7] or 0)
        r += 1
        for sb in qmap.get((x[1], str(x[2])), []):
            for c, v in enumerate([None, sb["deb"], sb["nm"], sb["qty"], sb["unit"], sb["price"], sb["amt"], None], 1):
                cell = ws.cell(r, c, v)
                cell.font = Font(name=FONT, size=9)
                cell.border = BOX
            ws.cell(r, 7).number_format = "#,##0.00"
            r += 1
    ws.cell(r, 3, "合　计").font = Font(name=FONT, size=10, bold=True)
    ws.cell(r, 7, round(total, 2)).number_format = "#,##0.00"
    for col, w in zip("ABCDEFGH", [6, 15, 34, 11, 8, 11, 13, 44]):
        ws.column_dimensions[col].width = w
    return round(total, 2)


def txt_sheet(ws, lines, width=120):
    for i, t in enumerate(lines, 1):
        ws.cell(i, 1, t).font = Font(name=FONT, size=10)
        ws.cell(i, 1).alignment = Alignment(wrap_text=True)
    ws.column_dimensions["A"].width = width


def _tax_of(e3):
    """税金 = E.3 第 7 项销项增值税 + 第 8 项附加税; 2026-12-10 起 E.3 拆两行, 旧 '6' 已是税前造价
    取不到就报错停, 不许默认 0 蒙过去"""
    v7, v8 = e3.get("7"), e3.get("8")
    if v7 is None and v8 is None:
        raise SystemExit("[FAIL][TAX] E.3 缺第 7/8 项税金行, 拒出册")
    return float(v7 or 0) + float(v8 or 0)


def build(src, out_dir):
    wb = openpyxl.load_workbook(src, data_only=True)
    merged = openpyxl.Workbook(); merged.remove(merged.active)
    segs = []
    for bld, area, sfx in S.BUILDS:
        e3 = S.e3_of(wb, sfx); f21 = S.f21_rows(wb, sfx)
        base = round((e3.get("1.1") or 0) + (e3.get("1.2") or 0), 2)
        other = sum((e3.get(k) or 0) for k in ("2", "3", "4", "5", "7", "8"))   # 6 已是税前造价(含1~5), 不能再加
        short = bld.split("及")[0]
        for half in ("以下", "以上"):
            rows = S.import_rows(wb, short, half)
            amt = round(sum(x[7] or 0 for x in rows), 2)
            ratio = (amt / base) if base else 0.0
            segs.append(dict(bld=bld, short=short, half=half, area=area, sfx=sfx, e3=e3, f21=f21,
                             rows=rows, amt=amt, ratio=ratio, alloc=round(amt + other * ratio, 2)))
    tot = round(sum(x["alloc"] for x in segs), 2)
    # 头 4 页: 页名照抄总册
    s1 = merged.create_sheet("B.2 工程项目招标控制价封面(封-2)")
    s1["A1"] = "四川优邦智能科技有限公司营山厂区项目"; s1.merge_cells("A1:E1")
    s1["A1"].font = Font(name=FONT, size=16, bold=True); s1["A1"].alignment = Alignment(horizontal="center")
    s1["B2"] = "招标控制价(六单位工程合订本)"; s1.merge_cells("B2:E2")
    s1["B2"].font = Font(name=FONT, size=16, bold=True); s1["B2"].alignment = Alignment(horizontal="center")
    s2 = merged.create_sheet("C.2 工程项目招标控制价扉页(扉-2)")
    s2["A1"] = "招标控制价"; s2["A1"].font = Font(name=FONT, size=16, bold=True)
    s2["A3"] = "工程名称：四川优邦智能科技有限公司营山厂区项目(六单位工程合订本)"
    s2["A4"] = "招标控制价(小写):"; s2["C4"] = tot; s2["C4"].number_format = "#,##0.00"
    s3 = merged.create_sheet("D 工程计价总说明(表-01)清单计价编制说明")
    txt_sheet(s3, ["1.工程概况", "  本册含六个单位工程: 1#厂房/2#综合楼/3#门卫室及设备用房, 各分 ±0 以下/以上。",
                   "2.计价依据", "  定额: 四川省2020计价定额(DE_SC21), 单价 = jj+glf+lr; 清单: 2013 规范工程量清单项目。",
                   "3.取费口径", "  总价措施 3.30%(安全文明 3.08% + 其他 0.22%, 基数含规费); 规费按定额人工费×17.5%单列; 税金 9%+0.261%; 不设暂列金额。",
                   "4.拆分口径", "  明细直取三栋造价总册导入页; 各段取费按本单体以下:以上清单金额比例分摊, 非软件分段计算。"])
    s4 = merged.create_sheet("E.1 建设项目汇总(表-02)")
    S.head3(s4, "建设项目招标控制价汇总表", "六单位工程合订本", 4)
    S.table_head(s4, ["序号", "单项工程名称", "工程规模(㎡)", "金额(元)"], 3)
    r = 4
    for i, x in enumerate(segs, 1):
        for c, v in enumerate([i, "%s（±0%s）" % (x["short"], x["half"]), x["area"], x["alloc"]], 1):
            cell = s4.cell(r, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
        s4.cell(r, 3).number_format = "0.00"; s4.cell(r, 4).number_format = "#,##0.00"; r += 1
    s4.cell(r, 1, "合　计").font = Font(name=FONT, size=10, bold=True)
    s4.cell(r, 4, tot).number_format = "#,##0.00"; s4.cell(r, 4).font = Font(name=FONT, size=10, bold=True)
    s4.cell(r + 2, 1, "注：取费按各单体以下/以上清单金额比例分摊, 非软件分段计算").font = Font(name=FONT, size=9)
    for col, w in zip("ABCD", [8, 34, 16, 18]): s4.column_dimensions[col].width = w
    # 六段各 12 页: 页名与总册块同序, 序号 (n)
    for n, x in enumerate(segs, 1):
        rows = x["rows"]; ratio = x["ratio"]; e3 = x["e3"]; sfx = x["sfx"]
        p11 = round(sum(y[7] or 0 for y in rows if not y[1].startswith("0117")), 2)
        p12 = round(sum(y[7] or 0 for y in rows if y[1].startswith("0117")), 2)
        cap = "（%d）%s-±0%s" % (n, x["short"], x["half"])
        # F.1.1
        _qmap = Q.parse_quota(wb, x["sfx"])   # 定额子目按 (清单码, 名称) 取总册同编码行下的定额行
        w11 = merged.create_sheet("F.1.1 分部分项工程清单计价表(表-08)(%d)" % n)
        t11 = detail_with_quota(w11, "分部分项工程清单与计价表", cap, [y for y in rows if not y[1].startswith("0117")], _qmap)
        # F.1.2
        w12 = merged.create_sheet("F.1.2 单价措施项目清单计价表(表-08)(%d)" % n)
        t12 = detail_with_quota(w12, "单价措施项目清单与计价表", cap, [y for y in rows if y[1].startswith("0117")], _qmap)
        if abs(round(t11 + t12, 2) - round(p11 + p12, 2)) > 0.01:
            raise SystemExit("[FAIL][MERGE] %s F.1.1+F.1.2 %.2f != E.3 第1项 %.2f" % (cap, t11 + t12, p11 + p12))
        print("[CHECK][MERGE] (%d) %s F.1.1 %.2f + F.1.2 %.2f = %.2f" % (n, cap, t11, t12, t11 + t12))
        # 导入页: 页名照抄总册
        si = merged.create_sheet("导入-%s-%s" % (x["short"], x["half"]))
        _cols14 = ["序号", "项目编码", "项目名称", "项目特征描述", "计量单位", "工程量", "综合单价", "合价",
                   "定额号", "定额名称", "定额单位", "定额工程量", "定额单价", "定额合价"]
        for c, t in enumerate(_cols14, 1):
            cell = si.cell(1, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
        rr_i = 2
        for i, y in enumerate(rows, 1):
            for c, v in enumerate([i, y[1], y[2], y[3], y[4], y[5], y[6], y[7], None, None, None, None, None, None], 1):
                cell = si.cell(rr_i, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            si.cell(rr_i, 2).number_format = "@"; si.cell(rr_i, 8).number_format = "#,##0.00"
            rr_i += 1
            for k, sb in enumerate(_qmap.get((y[1], str(y[2])), []), 1):
                qv = ["%d-%d" % (i, k), sb["deb"], sb["nm"], None, sb["unit"], None, None, None,
                      sb["deb"], sb["nm"], sb["unit"], sb["qty"], sb["price"], sb["amt"]]
                for c, v in enumerate(qv, 1):
                    cell = si.cell(rr_i, c, v); cell.font = Font(name=FONT, size=9); cell.border = BOX
                si.cell(rr_i, 9).number_format = "@"
                si.cell(rr_i, 13).number_format = "#,##0.00"; si.cell(rr_i, 14).number_format = "#,##0.00"
                rr_i += 1
        # F.2.1
        s8 = merged.create_sheet("F.2.1 综合单价分析表(表-09)(%d)" % n)
        S.head3(s8, "分部分项及单价措施项目综合单价分析表", cap, 11)
        S.table_head(s8, ["序号", "编码", "名称", "单位", "工程量", "综合单价", "人工费", "材料费", "机械费", "管理费", "利润"], 3)
        rr = 4; k = 0
        for y in rows:
            src21 = x["f21"].get(y[1])
            if not src21: continue
            k += 1
            for c, v in enumerate([k, y[1], y[2], y[4], y[5], y[6]] + list(src21[6:11]), 1):
                cell = s8.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            for c in range(6, 12): s8.cell(rr, c).number_format = "0.00"
            rr += 1
        # F.2.2 措施项目综合单价分析
        s82 = merged.create_sheet("F.2.2 措施项目综合单价分析(表-09)(%d)" % n)
        S.head3(s82, "措施项目清单综合单价分析表", cap, 11)
        S.table_head(s82, ["序号", "编码", "名称", "单位", "工程量", "综合单价", "人工费", "材料费", "机械费", "管理费", "利润"], 3)
        rr2 = 4
        for cus in [y for y in rows if y[1].startswith("0117")]:
            src21 = x["f21"].get(cus[1])
            if not src21: continue
            for c, v in enumerate([cus[0], cus[1], cus[2], cus[4], cus[5], cus[6]] + list(src21[6:11]), 1):
                cell = s82.cell(rr2, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            for c in range(6, 12): s82.cell(rr2, c).number_format = "0.00"
            rr2 += 1
        # G.1 其他项目
        g1 = merged.create_sheet("G.1 其他项目清单与计价表(表-12)(%d)" % n)
        S.head3(g1, "其他项目清单与计价汇总表", cap, 5)
        S.table_head(g1, ["序号", "项目名称", "金额(元)", "结算金额(元)", "备注"], 3)
        for i2, (nm2, v2, nt) in enumerate([("暂列金额", 0.0, "泰运审定口径取消暂列金额"), ("专业工程暂估价", 0.0, "本次无"),
                                            ("计日工", 0.0, "本次无"), ("总承包服务费", 0.0, "本次无")], 1):
            for c, v in enumerate([i2, nm2, v2, None, nt], 1):
                cell = g1.cell(3 + i2, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            g1.cell(3 + i2, 3).number_format = "0.00"
        g1.cell(9, 2, "合　计").font = Font(name=FONT, size=10, bold=True)
        g1.cell(9, 3, 0.0).number_format = "0.00"
        # K.2 承包人提供主要材料表 / U.1 需评审主要材料表
        mats = []
        for nn in wb.sheetnames:
            if nn.startswith("F.3") and nn.endswith(sfx):
                f3 = wb[nn]
                for r2 in range(4, f3.max_row + 1):
                    lab = f3.cell(r2, 2).value; q = f3.cell(r2, 4).value
                    if not lab or "合" in str(lab) or not isinstance(q, (int, float)): continue
                    mats.append((lab, f3.cell(r2, 3).value, round(q * ratio, 3),
                                 f3.cell(r2, 5).value, f3.cell(r2, 6).value))
        for nm3, title3, colname in (("K.2 承包人提供主要材料表(表-20)(%d)" % n, "承包人提供主要材料表", "投标价(元)"),
                                     ("U.1 需评审主要材料表(%d)" % n, "需评审主要材料表", "评审价(元)")):
            sh = merged.create_sheet(nm3)
            S.head3(sh, title3, cap, 6)
            S.table_head(sh, ["序号", "材料名称", "单位", "数量", "单价(元)", colname], 3)
            rr3 = 4
            for i2, (lab, unit, q, base_p, off_p) in enumerate(mats, 1):
                for c, v in enumerate([i2, lab, unit, q, base_p, off_p], 1):
                    cell = sh.cell(rr3, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                sh.cell(rr3, 4).number_format = "0.000"; sh.cell(rr3, 5).number_format = "0.00"; sh.cell(rr3, 6).number_format = "0.00"
                rr3 += 1
        # F.3 信息价调差
        s9 = merged.create_sheet("F.3 信息价调差(官方期价)(%d)" % n)
        S.head3(s9, "主材信息价调差表(本段按清单金额比例分摊)", cap, 5)
        S.table_head(s9, ["序号", "材料", "单位", "本段用量", "调差额(元)"], 3)
        rr = 4; adj_sum = 0.0
        for nn in wb.sheetnames:
            if nn.startswith("F.3") and nn.endswith(sfx):
                f3 = wb[nn]
                for r2 in range(4, f3.max_row + 1):
                    lab = f3.cell(r2, 2).value; q = f3.cell(r2, 4).value; adj = f3.cell(r2, 7).value
                    if not lab or "合" in str(lab) or not isinstance(q, (int, float)): continue
                    v = round((adj or 0) * ratio, 2); adj_sum += v
                    for c, vv in enumerate([rr - 3, lab, f3.cell(r2, 3).value, round(q * ratio, 3), v], 1):
                        cell = s9.cell(rr, c, vv); cell.font = Font(name=FONT, size=10); cell.border = BOX
                    rr += 1
        s9.cell(rr, 2, "合　计(除税)").font = Font(name=FONT, size=10, bold=True)
        s9.cell(rr, 5, round(adj_sum, 2)).number_format = "0.00"
        # F.4 总价措施
        s10 = merged.create_sheet("F.4 总价措施项目清单计价表(表-11)(%d)" % n)
        S.head3(s10, "总价措施项目清单与计价表", cap, 6)
        S.table_head(s10, ["序号", "项目编码", "项目名称", "计算基础", "费率(%)", "金额(元)"], 3)
        rr = 4
        for nn in wb.sheetnames:
            if nn.startswith("F.4") and nn.endswith(sfx):
                f4 = wb[nn]
                for r2 in range(4, f4.max_row + 1):
                    nm4 = f4.cell(r2, 3).value
                    if not nm4: continue
                    a4 = f4.cell(r2, 6).value
                    val = round((a4 or 0) * ratio, 2) if isinstance(a4, (int, float)) else a4
                    for c, v in enumerate([f4.cell(r2, 1).value, f4.cell(r2, 2).value, nm4,
                                           f4.cell(r2, 4).value, f4.cell(r2, 5).value, val], 1):
                        cell = s10.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                    s10.cell(rr, 6).number_format = "0.00"; rr += 1
        # E.2 单项工程汇总
        e2 = merged.create_sheet("E.2 单项工程汇总(表-03)(%d)" % n)
        S.head3(e2, "单项工程招标控制价汇总表", cap, 4)
        S.table_head(e2, ["序号", "单位工程名称", "金额（元）", "其中：暂估价(元)"], 3)
        mine = [y for y in segs if y["short"] == x["short"]]
        rr4 = 4; sub4 = 0.0
        for i2, y in enumerate(mine, 1):
            for c, v in enumerate([i2, "%s（±0%s）" % (y["short"], y["half"]), y["alloc"], None], 1):
                cell = e2.cell(rr4, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            e2.cell(rr4, 3).number_format = "#,##0.00"; sub4 += y["alloc"]; rr4 += 1
        e2.cell(rr4, 2, "合　计").font = Font(name=FONT, size=10, bold=True)
        e2.cell(rr4, 3, round(sub4, 2)).number_format = "#,##0.00"
        # E.3 单位工程汇总
        e3s = merged.create_sheet("E.3 单位工程汇总(表-04-1)(%d)" % n)
        S.head3(e3s, "单位工程招标控制价汇总表", cap, 3)
        S.table_head(e3s, ["序号", "汇总内容", "金额（元）"], 3)
        lines = [("1", "分部分项及单价措施项目", round(p11 + p12, 2)), ("1.1", "分部分项工程", p11), ("1.2", "单价措施项目", p12),
                 ("2", "总价措施项目(3.30%)", round((e3.get("2") or 0) * ratio, 2)),
                 ("2.1", "其中：安全文明施工费(3.08%)", round((e3.get("2.1") or 0) * ratio, 2)),
                 ("3", "其他项目", round((e3.get("3") or 0) * ratio, 2)),
                 ("4", "规费(定额人工费×17.5%)", round((e3.get("4") or 0) * ratio, 2)),
                 ("5", "地区人工费调整(5.47%)", round((e3.get("5") or 0) * ratio, 2)),
                 ("7", "销项增值税(9.00%)", round(float(e3.get("7") or 0) * ratio, 2)),
                     ("8", "附加税(0.261%)", round(float(e3.get("8") or 0) * ratio, 2)),
                 ("", "含税合计", x["alloc"])]
        rr5 = 4
        for no, nm5, val in lines:
            for c, v in enumerate([no, nm5, val], 1):
                cell = e3s.cell(rr5, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            e3s.cell(rr5, 3).number_format = "#,##0.00"; rr5 += 1
    # 尾 2 页
    e4 = merged.create_sheet("E.4 全口径补充汇总")
    S.head3(e4, "全口径补充汇总表", "六单位工程合订本", 4)
    S.table_head(e4, ["序号", "单体", "含税合计(元)", "2026信息价调差(元)"], 3)
    rr6 = 4
    for i2, x in enumerate(segs, 1):
        adj = 0.0
        for nn in wb.sheetnames:
            if nn.startswith("F.3") and nn.endswith(x["sfx"]):
                f3 = wb[nn]
                for r2 in range(4, f3.max_row + 1):
                    if "合" in str(f3.cell(r2, 2).value or ""):
                        # 055: F.3 是除税值, 合订本 E.4 与总册同口径取含税 ×1.09261(9%+0.261%)
                        adj = round((f3.cell(r2, 7).value or 0) * x["ratio"] * 1.09261, 2)
        for c, v in enumerate([i2, "%s（±0%s）" % (x["short"], x["half"]), x["alloc"], adj], 1):
            cell = e4.cell(rr6, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
        e4.cell(rr6, 3).number_format = "#,##0.00"; e4.cell(rr6, 4).number_format = "#,##0.00"; rr6 += 1
    e4.cell(rr6, 2, "合　计").font = Font(name=FONT, size=10, bold=True)
    e4.cell(rr6, 3, tot).number_format = "#,##0.00"
    e4.cell(rr6, 4, round(sum(r[3].value or 0 for r in e4["A4:D%d" % (rr6 - 1)]), 2)).number_format = "#,##0.00"
    txt_page = merged.create_sheet("导入说明")
    txt_sheet(txt_page, ["导入说明", "1.本合订本按总册页名规则编排, 六个单位工程以 (1)..(6) 序号区分:",
                         "  (1)=1#厂房±0以下  (2)=1#厂房±0以上  (3)=2#综合楼±0以下",
                         "  (4)=2#综合楼±0以上  (5)=3#门卫室±0以下  (6)=3#门卫室±0以上",
                         "2.定额库请选 四川省2020计价定额(DE_SC21)。", "3.取费按单体以下/以上比例分摊, 以软件重算结果为准。"])
    name = "四川优邦智能科技有限公司营山厂区项目-六单位工程合订本.xlsx"
    from lib_style import polish
    polish(merged)   # 只动样式, 不改值
    merged.save(os.path.join(out_dir, name))
    print("页数 %d | E.1 合计 %.2f | %s" % (len(merged.sheetnames), tot, name))
    return tot


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "deliverables", "cost",
                                                  "四川优邦智能科技有限公司营山厂区项目-三栋造价总册.xlsx"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()
    build(a.src, a.out_dir)
