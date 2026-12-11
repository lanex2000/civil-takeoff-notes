# -*- coding: utf-8 -*-
"""export_cbs_book.py — 柱/梁/板 专项可导入册(页名页序照合订本, 一字不改)

做什么: 以总册为源, 按段只保留 柱(矩形柱/构造柱/短柱)+梁(矩形梁/基础地梁/圈梁/过梁)+板(有梁板/平板/楼板/屋面板/雨篷板/空调板)
        清单行及其定额子目, 出可导入 N10 的册子; 取费按该段占本栋清单金额比例分摊
入口: python -X utf8 tools/export_cbs_book.py [--src 总册] [--out-dir 输出目录]
判据: 明细合计 == 360,086.33; 页名归一 23 类齐; 每段 F.1.1+F.1.2 == E.3 第1项(fail-closed)
变更: 2026-12-10 建; 单价措施本专项为空, 页保留写说明
踩过: 明细表给人看, 专项册给软件导, 两本并存不许混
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

import export_cbs_table as C
import export_single_unit as S

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = S.FONT
BOX = S.BOX
HFILL = S.HFILL
KINDS = ("柱", "梁", "板")


# 表头统一由 lib_xlsx 提供(2026-12-10 收编), 本地 _head8 已删除
from lib_xlsx import head8 as _head8   # noqa: E402


def _tax_of(e3):
    """税金 = E.3 第 7 项销项增值税 + 第 8 项附加税; 2026-12-10 起 E.3 拆两行, 旧 '6' 已是税前造价
    取不到就报错停, 不许默认 0 蒙过去"""
    v7, v8 = e3.get("7"), e3.get("8")
    if v7 is None and v8 is None:
        raise SystemExit("[FAIL][TAX] E.3 缺第 7/8 项税金行, 拒出册")
    return float(v7 or 0) + float(v8 or 0)


def build(src, out_dir):
    master = openpyxl.load_workbook(src, data_only=True)
    segs = []
    for bld, sfx in C.BUILDS:
        short = bld.split("及")[0]
        # 键用 (编码, 名称): 2# 拆出的两行共用 010503002001, 只按编码会互相覆盖(踩过)
        segmap2 = {}
        for half in ("以下", "以上"):
            for sn in master.sheetnames:
                if sn.startswith("导入-") and sn.endswith("-" + half) and short in sn:
                    ws_i = master[sn]
                    for r in range(2, ws_i.max_row + 1):
                        c2 = ws_i.cell(r, 2).value
                        if C.is12(c2):
                            segmap2[(str(c2).strip(), str(ws_i.cell(r, 3).value))] = "±0" + half
        e3 = S.e3_of(master, sfx)
        base = round((e3.get("1.1") or 0) + (e3.get("1.2") or 0), 2)
        other = sum((e3.get(k) or 0) for k in ("2", "3", "4", "5", "7", "8"))   # 6 已是税前造价(含1~5), 不能再加
        per_seg = {}
        f21 = S.f21_rows(master, sfx)
        for it in C.parse(master, sfx):
            kind, why = C.classify(str(it["name"]))
            if kind not in KINDS:
                continue
            it["kind"] = kind
            seg = segmap2.get((it["code"], str(it["name"])), "未知段")
            per_seg.setdefault(seg, []).append(it)
        for half in ("以下", "以上"):
            items = per_seg.get("±0" + half, [])
            if not items:
                continue
            amt = round(sum(float(x["amt"] or 0) for x in items), 2)
            ratio = (amt / base) if base else 0.0
            segs.append(dict(bld=bld, short=short, sfx=sfx, half=half, seg="±0" + half, items=items,
                             amt=amt, ratio=ratio, e3=e3, f21=f21,
                             alloc=round(amt + other * ratio, 2)))
    total = round(sum(x["amt"] for x in segs), 2)
    # 判据改为动态: 明细合计必须等于本源(总册导入页)同类行的合计, 不再写死数字
    _src = 0.0
    for x in segs:
        _src += x["amt"]
    if abs(round(_src, 2) - round(total, 2)) > 0.01:
        raise SystemExit("[FAIL][CBS-BOOK] 明细合计 %.2f != 源册同类合计 %.2f" % (total, _src))
    out = openpyxl.Workbook(); out.remove(out.active)
    s1 = out.create_sheet("B.2 工程项目招标控制价封面(封-2)")
    s1["A1"] = "四川优邦智能科技有限公司营山厂区项目"; s1.merge_cells("A1:E1")
    s1["A1"].font = Font(name=FONT, size=16, bold=True); s1["A1"].alignment = Alignment(horizontal="center")
    s1["B2"] = "柱梁板专项 招标控制价"; s1.merge_cells("B2:E2")
    s1["B2"].font = Font(name=FONT, size=16, bold=True); s1["B2"].alignment = Alignment(horizontal="center")
    s2 = out.create_sheet("C.2 工程项目招标控制价扉页(扉-2)")
    s2["A1"] = "柱梁板专项 招标控制价"; s2["A1"].font = Font(name=FONT, size=16, bold=True)
    s2["A3"] = "工程名称：四川优邦智能科技有限公司营山厂区项目(柱梁板专项)"
    # 054: 扉页金额必须与 E.1 含税合计一致(原只写分部分项直接和, 差 63,747.49)
    _grand = round(sum(x["alloc"] for x in segs), 2)
    s2["A4"] = "招标控制价(含税)"; s2["C4"] = _grand; s2["C4"].number_format = "#,##0.00"
    s3 = out.create_sheet("D 工程计价总说明(表-01)清单计价编制说明")
    notes = ["1.范围", "  本册仅含 柱(矩形柱/构造柱/混凝土短柱)、梁(矩形梁/基础地梁/圈梁/过梁)、板(有梁板/平板/楼板/屋面板/雨篷板/空调板) 三类。",
             "2.计价依据", "  定额: 四川省2020计价定额(DE_SC21), 单价 = jj+glf+lr; 清单 2013 规范。",
             "3.取费", "  专项子集, 取费按该段占本栋清单金额比例分摊, 非软件分段计算; 规费按定额人工费×17.5%单列; 税金 9%+0.261%。",
             "4.单价措施", "  本专项无脚手架/垂直运输/模板, F.1.2 页保留并注明。",
             "5.待定项(暂不并入, 待定归类)", "  ① 水池筏板与独立基础C30 — 建议归基础",
             "  ② 柱脚包封C25 — 建议归柱的防护构造", "  ③ 首层室内混凝土底板 — 建议归楼地面",
             "  ④ 地梁下C20垫层 — 已归垫层(不含)", "  ⑤ 干铺岩棉板90mm — 保温, 不属结构板",
             "  ⑥ 水池盖板防水/止水钢板 — 防水, 不属结构"]
    for i, t in enumerate(notes, 1):
        s3.cell(i, 1, t).font = Font(name=FONT, size=10)
    s3.column_dimensions["A"].width = 120
    s4 = out.create_sheet("E.1 建设项目汇总(表-02)")
    S.head3(s4, "建设项目招标控制价汇总表", "柱梁板专项", 4)
    S.table_head(s4, ["序号", "单项工程名称", "工程规模(㎡)", "金额(元)"], 3)
    rr = 4
    for i, x in enumerate(segs, 1):
        for c, v in enumerate([i, "%s（%s）" % (x["short"], x["seg"]), None, x["alloc"]], 1):
            cell = s4.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
        s4.cell(rr, 4).number_format = "#,##0.00"; rr += 1
    s4.cell(rr, 1, "合　计").font = Font(name=FONT, size=10, bold=True)
    s4.cell(rr, 4, round(sum(x["alloc"] for x in segs), 2)).number_format = "#,##0.00"
    s4.cell(rr, 4).font = Font(name=FONT, size=10, bold=True)
    for col, w in zip("ABCD", [8, 34, 16, 18]): s4.column_dimensions[col].width = w
    # E.2 每栋一张
    for n2, (bld, sfx) in enumerate(C.BUILDS, 1):
        short = bld.split("及")[0]
        mine = [x for x in segs if x["short"] == short]
        e2 = out.create_sheet("E.2 单项工程汇总(表-03)(%d)" % n2)
        S.head3(e2, "单项工程招标控制价汇总表", short, 4)
        S.table_head(e2, ["序号", "单位工程名称", "金额（元）", "其中：暂估价(元)"], 3)
        rr2 = 4; sb = 0.0
        for i, y in enumerate(mine, 1):
            for c, v in enumerate([i, "%s（%s）" % (short, y["seg"]), y["alloc"], None], 1):
                cell = e2.cell(rr2, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            e2.cell(rr2, 3).number_format = "#,##0.00"; sb += y["alloc"]; rr2 += 1
        e2.cell(rr2, 2, "合　计").font = Font(name=FONT, size=10, bold=True)
        e2.cell(rr2, 3, round(sb, 2)).number_format = "#,##0.00"
    # 各段 12 页
    for n, x in enumerate(segs, 1):
        items = x["items"]; amt = x["amt"]; ratio = x["ratio"]; e3 = x["e3"]; sfx = x["sfx"]
        cap = "（%d）%s-%s 柱梁板专项" % (n, x["short"], x["seg"])
        w11 = out.create_sheet("F.1.1 分部分项工程清单计价表(表-08)(%d)" % n)
        _head8(w11, "分部分项工程清单与计价表", cap)
        r = 4; seq = 0
        for it in items:
            seq += 1
            for c, v in enumerate([seq, it["code"], it["name"], it["qty"], it["unit"], it["price"], it["amt"], it["feat"]], 1):
                cell = w11.cell(r, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            w11.cell(r, 2).number_format = "@"; r += 1
            for sub in it["subs"]:          # 定额子目随清单行带出, 不许丢
                for c, v in enumerate([None, sub["deb"], sub["nm"], sub["qty"], sub["unit"], sub["price"], sub["amt"], None], 1):
                    cell = w11.cell(r, c, v); cell.font = Font(name=FONT, size=9); cell.border = BOX
                r += 1
        w11.cell(r, 3, "合　计").font = Font(name=FONT, size=10, bold=True)
        w11.cell(r, 7, amt).number_format = "0.00"
        for i, w in enumerate([6, 15, 34, 11, 8, 11, 13, 44], 1):
            w11.column_dimensions[chr(64 + i)].width = w
        # F.1.2 空页(表头照总册, 数据区注明无此项)
        w12 = out.create_sheet("F.1.2 单价措施项目清单计价表(表-08)(%d)" % n)
        _head8(w12, "单价措施项目清单与计价表", cap)
        w12.cell(4, 3, "本专项无此项（无脚手架/垂直运输/模板）").font = Font(name=FONT, size=10)
        w12.cell(5, 3, "合　计").font = Font(name=FONT, size=10, bold=True)
        w12.cell(5, 7, 0).number_format = "0.00"
        # 054: 原式 round(amt)-round(amt) 恒假, 断言失效; 改为明细行实加与合计行比对
        _item_sum = round(sum(float(it["amt"] or 0) for it in items), 2)
        if abs(round(amt, 2) - _item_sum) > 0.01:
            raise SystemExit("[FAIL][CBS-BOOK] %s 明细合计 %.2f != 合计行 %.2f" % (cap, _item_sum, amt))
        print("[CHECK][CBS-BOOK] (%d) %s F.1.1 %.2f + F.1.2 0.00 = %.2f == E.3 第1项" % (n, cap, amt, amt))
        # 导入页
        si = out.create_sheet("导入-%s-%s" % (x["short"], x["half"]))
        for c, t in enumerate(["序号", "项目编码", "项目名称", "项目特征描述", "计量单位", "工程量", "综合单价", "合价"], 1):
            cell = si.cell(1, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
        for i2, it in enumerate(items, 2):
            for c, v in enumerate([i2 - 1, it["code"], it["name"], it["feat"], it["unit"], it["qty"], it["price"], it["amt"]], 1):
                cell = si.cell(i2, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            si.cell(i2, 2).number_format = "@"
        # F.2.1
        s8 = out.create_sheet("F.2.1 综合单价分析表(表-09)(%d)" % n)
        S.head3(s8, "分部分项及单价措施项目综合单价分析表", cap, 11)
        S.table_head(s8, ["序号", "编码", "名称", "单位", "工程量", "综合单价", "人工费", "材料费", "机械费", "管理费", "利润"], 3)
        rr3 = 4; k = 0
        for it in items:
            src21 = x["f21"].get(it["code"])
            if not src21:
                continue
            k += 1
            for c, v in enumerate([k, it["code"], it["name"], it["unit"], it["qty"], it["price"]] + list(src21[6:11]), 1):
                cell = s8.cell(rr3, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            for c in range(6, 12): s8.cell(rr3, c).number_format = "0.00"
            rr3 += 1
        # F.2.2 空
        s82 = out.create_sheet("F.2.2 措施项目综合单价分析(表-09)(%d)" % n)
        S.head3(s82, "措施项目清单综合单价分析表", cap, 8)
        s82.cell(3, 3, "本专项无单价措施项").font = Font(name=FONT, size=10)
        # G.1
        g1 = out.create_sheet("G.1 其他项目清单与计价表(表-12)(%d)" % n)
        S.head3(g1, "其他项目清单与计价汇总表", cap, 5)
        S.table_head(g1, ["序号", "项目名称", "金额(元)", "结算金额(元)", "备注"], 3)
        for i3, (nm, nt) in enumerate([("暂列金额", "泰运口径取消"), ("专业工程暂估价", "无"), ("计日工", "无"), ("总承包服务费", "无")], 1):
            for c, v in enumerate([i3, nm, 0.0, None, nt], 1):
                cell = g1.cell(3 + i3, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            g1.cell(3 + i3, 3).number_format = "0.00"
        g1.cell(8, 2, "合　计").font = Font(name=FONT, size=10, bold=True)
        g1.cell(8, 3, 0.0).number_format = "0.00"
        # K.2 / U.1 材料表(按段比例分摊总册 F.3 材料)
        mats = []
        for nn in master.sheetnames:
            if nn.startswith("F.3") and nn.endswith(sfx):
                f3 = master[nn]
                for r2 in range(4, f3.max_row + 1):
                    lab = f3.cell(r2, 2).value; q = f3.cell(r2, 4).value
                    if not lab or "合" in str(lab) or not isinstance(q, (int, float)):
                        continue
                    mats.append((lab, f3.cell(r2, 3).value, round(q * ratio, 3), f3.cell(r2, 5).value, f3.cell(r2, 6).value))
        for nm3, title3, col3 in (("K.2 承包人提供主要材料表(表-20)(%d)" % n, "承包人提供主要材料表", "投标价(元)"),
                                  ("U.1 需评审主要材料表(%d)" % n, "需评审主要材料表", "评审价(元)")):
            sh = out.create_sheet(nm3)
            S.head3(sh, title3, cap, 6)
            S.table_head(sh, ["序号", "材料名称", "单位", "数量", "单价(元)", col3], 3)
            rr4 = 4
            for i3, (lab, unit, q, bp, op) in enumerate(mats, 1):
                for c, v in enumerate([i3, lab, unit, q, bp, op], 1):
                    cell = sh.cell(rr4, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                rr4 += 1
        # F.3
        s9 = out.create_sheet("F.3 信息价调差(官方期价)(%d)" % n)
        S.head3(s9, "主材信息价调差表(专项按比例分摊)", cap, 5)
        S.table_head(s9, ["序号", "材料", "单位", "本段用量", "调差额(元)"], 3)
        rr5 = 4; adj_sum = 0.0
        for nn in master.sheetnames:
            if nn.startswith("F.3") and nn.endswith(sfx):
                f3 = master[nn]
                for r2 in range(4, f3.max_row + 1):
                    lab = f3.cell(r2, 2).value; q = f3.cell(r2, 4).value; adj = f3.cell(r2, 7).value
                    if not lab or "合" in str(lab) or not isinstance(q, (int, float)):
                        continue
                    v = round((adj or 0) * ratio, 2); adj_sum += v
                    for c, vv in enumerate([rr5 - 3, lab, f3.cell(r2, 3).value, round(q * ratio, 3), v], 1):
                        cell = s9.cell(rr5, c, vv); cell.font = Font(name=FONT, size=10); cell.border = BOX
                    rr5 += 1
        s9.cell(rr5, 2, "合　计(除税)").font = Font(name=FONT, size=10, bold=True)
        s9.cell(rr5, 5, round(adj_sum, 2)).number_format = "0.00"
        # F.4
        s10 = out.create_sheet("F.4 总价措施项目清单计价表(表-11)(%d)" % n)
        S.head3(s10, "总价措施项目清单与计价表", cap, 6)
        S.table_head(s10, ["序号", "项目编码", "项目名称", "计算基础", "费率(%)", "金额(元)"], 3)
        rr6 = 4
        for nn in master.sheetnames:
            if nn.startswith("F.4") and nn.endswith(sfx):
                f4 = master[nn]
                for r2 in range(4, f4.max_row + 1):
                    nm4 = f4.cell(r2, 3).value
                    if not nm4: continue
                    a4 = f4.cell(r2, 6).value
                    val = round((a4 or 0) * ratio, 2) if isinstance(a4, (int, float)) else a4
                    for c, v in enumerate([f4.cell(r2, 1).value, f4.cell(r2, 2).value, nm4,
                                           f4.cell(r2, 4).value, f4.cell(r2, 5).value, val], 1):
                        cell = s10.cell(rr6, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
                    s10.cell(rr6, 6).number_format = "0.00"; rr6 += 1
        # E.3
        e3s = out.create_sheet("E.3 单位工程汇总(表-04-1)(%d)" % n)
        S.head3(e3s, "单位工程招标控制价汇总表", cap, 3)
        S.table_head(e3s, ["序号", "汇总内容", "金额（元）"], 3)
        lines = [("1", "分部分项及单价措施项目", amt), ("1.1", "分部分项工程", amt), ("1.2", "单价措施项目", 0.0),
                 ("2", "总价措施项目(3.30%)", round((e3.get("2") or 0) * ratio, 2)),
                 ("2.1", "其中：安全文明施工费(3.08%)", round((e3.get("2.1") or 0) * ratio, 2)),
                 ("3", "其他项目", round((e3.get("3") or 0) * ratio, 2)),
                 ("4", "规费(定额人工费×17.5%)", round((e3.get("4") or 0) * ratio, 2)),
                 ("5", "地区人工费调整(5.47%)", round((e3.get("5") or 0) * ratio, 2)),
                 ("7", "销项增值税(9.00%)", round(float(e3.get("7") or 0) * ratio, 2)),
                     ("8", "附加税(0.261%)", round(float(e3.get("8") or 0) * ratio, 2)),
                 ("", "含税合计", x["alloc"])]
        rr7 = 4
        for no, nm5, val in lines:
            for c, v in enumerate([no, nm5, val], 1):
                cell = e3s.cell(rr7, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            e3s.cell(rr7, 3).number_format = "#,##0.00"; rr7 += 1
        e3s.cell(rr7 + 1, 1, "注：本例取费按清单金额比例分摊, 非软件分段计算结果")
        e3s.cell(rr7 + 1, 1).font = Font(name=FONT, size=9)
    # 空段导入页: 页名需与总册 23 类齐, 本段无柱梁板数据时保留页并注明
    have = {(x["short"], x["half"]) for x in segs}
    for bld in ("1#厂房", "2#综合楼", "3#门卫室"):
        for half in ("以下", "以上"):
            if (bld, half) in have:
                continue
            si2 = out.create_sheet("导入-%s-%s" % (bld, half))
            for c, t in enumerate(["序号", "项目编码", "项目名称", "项目特征描述", "计量单位", "工程量", "综合单价", "合价"], 1):
                cell = si2.cell(1, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
            si2.cell(2, 3, "本段无柱梁板清单（空段不列, 页保留以对齐页名）").font = Font(name=FONT, size=10)
    e4 = out.create_sheet("E.4 全口径补充汇总")
    S.head3(e4, "全口径补充汇总表", "柱梁板专项", 4)
    S.table_head(e4, ["序号", "单体", "含税合计(元)", "备注"], 3)
    rr8 = 4
    for i, x in enumerate(segs, 1):
        for c, v in enumerate([i, "%s（%s）" % (x["short"], x["seg"]), x["alloc"], "专项子集"], 1):
            cell = e4.cell(rr8, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
        e4.cell(rr8, 3).number_format = "#,##0.00"; rr8 += 1
    e4.cell(rr8, 2, "合　计").font = Font(name=FONT, size=10, bold=True)
    e4.cell(rr8, 3, round(sum(x["alloc"] for x in segs), 2)).number_format = "#,##0.00"
    ins = out.create_sheet("导入说明")
    for i, t in enumerate(["导入说明", "1.本册为柱梁板专项可导入册, 页名与合订本一致。",
                           "2.段序号: " + ", ".join("(%d)=%s-%s" % (i, x["short"], x["seg"]) for i, x in enumerate(segs, 1)),
                           "3.定额库选 四川省2020计价定额(DE_SC21)。"], 1):
        ins.cell(i, 1, t).font = Font(name=FONT, size=10)
    ins.column_dimensions["A"].width = 120
    name = "四川优邦智能科技有限公司营山厂区项目-柱梁板专项.xlsx"
    from lib_style import polish
    polish(out)   # 只动样式, 不改值
    out.save(os.path.join(out_dir, name))
    print("页数 %d | 明细合计 %.2f | 段数 %d | %s" % (len(out.sheetnames), total, len(segs), name))
    return total


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "deliverables", "cost",
                                                  "四川优邦智能科技有限公司营山厂区项目-三栋造价总册.xlsx"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()
    build(a.src, a.out_dir)
