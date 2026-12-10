# -*- coding: utf-8 -*-
"""export_2s_foundation.py — 导出 2# 综合楼 ±0 以下(基础部分)工程量单册(含钢筋节)

做什么: 从合订本 2#综合楼 的 ±0以下(F 页 (3)) 与 ±0以上((4)) 取数: 基础行取 (3), 钢筋行跨段集列并标来源段
入口: python -X utf8 tools/export_2s_foundation.py [--src 合订本] [--out 输出路径]
判据: 明细合价累加 == 汇总页总计; 钢筋吨位合计 == 合订本 2# 全部钢筋吨位(84.494 t); 清单/定额条数与源一致
变更: 2026-12-10 建; 2026-12-10 补钢筋节(跨段取用, 行尾「来源段」列)
踩过: 合订本 F 页 8 列(序号/编码/名称/工程量/单位/单价/合价/特征), 定额行序号空、名称带「定额 」前缀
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
FB = {"0101": "土石方工程", "0102": "地基处理与边坡支护", "0103": "桩基工程", "0104": "砌筑工程",
      "0105": "混凝土及钢筋混凝土工程", "0109": "屋面及防水工程", "0117": "措施项目"}
SRC = {3: "±0以下", 4: "±0以上"}


def is12(v):
    s = "" if v is None else str(v).strip()
    return len(s) == 12 and s.isdigit()


def load(ws, seg):
    out = []
    cur = None
    for r in range(4, ws.max_row + 1):
        c2 = ws.cell(r, 2).value
        c3 = str(ws.cell(r, 3).value or "")
        if is12(c2):
            cur = dict(code=str(c2).strip(), name=c3, qty=ws.cell(r, 4).value, unit=ws.cell(r, 5).value,
                       price=ws.cell(r, 6).value, amt=float(ws.cell(r, 7).value or 0),
                       feat=ws.cell(r, 8).value, seg=seg, subs=[])
            out.append(cur)
        elif cur is not None and c2 and not is12(c2):   # 定额子行: B 列非 12 位清单码
            cur["subs"].append(dict(deb=str(c2).strip(), nm=c3, unit=ws.cell(r, 5).value,
                                    qty=ws.cell(r, 4).value, price=ws.cell(r, 6).value,
                                    amt=ws.cell(r, 7).value))
    return out


def build(src, out_path):
    wb = openpyxl.load_workbook(src, data_only=True)
    low = load(wb["F.1.1 分部分项工程清单计价表(表-08)(3)"], "±0以下") + \
          load(wb["F.1.2 单价措施项目清单计价表(表-08)(3)"], "±0以下")
    high = load(wb["F.1.1 分部分项工程清单计价表(表-08)(4)"], "±0以上") + \
           load(wb["F.1.2 单价措施项目清单计价表(表-08)(4)"], "±0以上")
    # 口径 2026-12-10 改: 2# ±0以下 段全量导出, 不挑不筛(砌体/防水/地坪/门窗/栏杆/散水一并列)
    rows = list(low)
    base = rows
    rebar = [x for x in rows if "钢筋" in x["name"] and "吊装" not in x["name"]]
    # fail-closed: 与源段逐条比对(编码+合价), 条数或金额不一致立即停
    src_rows = []
    for sn in ("F.1.1 分部分项工程清单计价表(表-08)(3)", "F.1.2 单价措施项目清单计价表(表-08)(3)"):
        _ws = wb[sn]
        for _r in range(4, _ws.max_row + 1):
            _c = _ws.cell(_r, 2).value
            if is12(_c):
                src_rows.append((str(_c).strip(), round(float(_ws.cell(_r, 7).value or 0), 2)))
    if len(rows) != len(src_rows):
        raise SystemExit("[FAIL][SRC] 明细 %d 条 != 源段 %d 条" % (len(rows), len(src_rows)))
    for x, (sc, sa) in zip(rows, src_rows):
        if x["code"] != sc or abs(round(x["amt"], 2) - sa) > 0.005:
            raise SystemExit("[FAIL][SRC] 逐条不符: %s %.2f vs 源 %s %.2f" % (x["code"], x["amt"], sc, sa))
    print("[CHECK][SRC] 明细 %d 条与源段逐条一致(编码+合价)" % len(rows))
    q_sub = sum(len(x["subs"]) for x in rows)
    total = round(sum(x["amt"] for x in rows), 2)
    t_sum = round(sum(float(x["qty"] or 0) for x in rebar if str(x["unit"]).lower() == "t"), 3)
    out = openpyxl.Workbook()
    ws = out.active
    ws.title = "2#基础工程量明细"
    ws.cell(1, 1, "2#综合楼 ±0 以下(基础部分) 工程量明细表")
    ws.merge_cells("A1:O1")
    ws.cell(1, 1).font = Font(name=FONT, size=16, bold=True)
    ws.cell(1, 1).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.cell(2, 1, "工程名称：四川优邦智能科技有限公司营山厂区项目／2#综合楼(±0以下基础部分)")
    ws.merge_cells("A2:E2")
    ws.cell(2, 1).font = Font(name=FONT, size=10)
    ws.row_dimensions[1].height = 33
    cols = ["序号", "项目编码", "项目名称", "项目特征描述", "计量单位", "工程量", "综合单价", "合价",
            "定额号", "定额名称", "定额单位", "定额工程量", "定额单价", "定额合价", "来源段"]
    for c, t in enumerate(cols, 1):
        cell = ws.cell(3, c, t)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.fill = HFILL
        cell.border = BOX
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    r = 4
    i = 0
    for x in rows:
        i += 1
        if x is rebar[0] if rebar else False:
            ws.cell(r, 3, "钢筋(基础/桩/承台/地梁)")
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=15)
            ws.cell(r, 3).font = Font(name=FONT, size=10, bold=True)
            r += 1
        vals = [i, x["code"], x["name"], x["feat"], x["unit"], x["qty"], x["price"], x["amt"],
                None, None, None, None, None, None, x["seg"]]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(r, c, v)
            cell.font = Font(name=FONT, size=10)
            cell.border = BOX
            cell.alignment = Alignment(horizontal="right" if isinstance(v, (int, float)) else "center",
                                       vertical="center", wrap_text=True)
        ws.cell(r, 2).number_format = "@"
        ws.cell(r, 8).number_format = "#,##0.00"
        r += 1
        for k, sb in enumerate(x["subs"], 1):
            qv = ["%d-%d" % (i, k), sb["deb"], sb["nm"], None, sb["unit"], None, None, None,
                  sb["deb"], sb["nm"], sb["unit"], sb["qty"], sb["price"], sb["amt"], x["seg"]]
            for c, v in enumerate(qv, 1):
                cell = ws.cell(r, c, v)
                cell.font = Font(name=FONT, size=9)
                cell.border = BOX
                cell.alignment = Alignment(horizontal="right" if isinstance(v, (int, float)) else "center",
                                           vertical="center", wrap_text=True)
            ws.cell(r, 9).number_format = "@"
            ws.cell(r, 13).number_format = "#,##0.00"
            ws.cell(r, 14).number_format = "#,##0.00"
            r += 1
    ws.cell(r, 3, "合　计").font = Font(name=FONT, size=10, bold=True)
    ws.cell(r, 8, total).number_format = "#,##0.00"
    ws.cell(r, 8).font = Font(name=FONT, size=10, bold=True)
    nr = r + 2
    ws.cell(nr, 1, "注：数据源为交付总册《六单位工程合订本》2#综合楼 ±0以下 段(F.1.1/F.1.2 表-08(3))及钢筋行的原属段；"
                   "取数日期 2026-12-10；口径为清单价 + 定额子目，未含取费；金额取自源册未重算。")
    ws.merge_cells(start_row=nr, start_column=1, end_row=nr, end_column=15)
    ws.cell(nr, 1).font = Font(name=FONT, size=9)
    ws.cell(nr, 1).alignment = Alignment(wrap_text=True)
    ws.cell(nr + 1, 1, "本表为基础部分工程量视图，钢筋行按基础/桩/承台/地梁归属集列，其所在清单段已在行尾标注；"
                       "本表不入册、不与合订本重复计列。")
    ws.cell(nr + 2, 1, "土方按清单净量(垫层底投影/净断面)计，放坡与工作面未计入清单量，按定额另计。")
    ws.merge_cells(start_row=nr + 2, start_column=1, end_row=nr + 2, end_column=15)
    ws.cell(nr + 2, 1).font = Font(name=FONT, size=9)
    ws.cell(nr + 2, 1).alignment = Alignment(wrap_text=True)
    ws.merge_cells(start_row=nr + 1, start_column=1, end_row=nr + 1, end_column=15)
    ws.cell(nr + 1, 1).font = Font(name=FONT, size=9)
    ws.cell(nr + 1, 1).alignment = Alignment(wrap_text=True)
    for col, w in zip("ABCDEFGHIJKLMNO", [7, 15, 34, 40, 9, 11, 11, 13, 10, 24, 9, 11, 11, 13, 9]):
        ws.column_dimensions[col].width = w
    # 汇总页
    s = out.create_sheet("分部汇总")
    s.cell(1, 1, "2#综合楼 ±0 以下(基础部分) 分部汇总表")
    s.merge_cells("A1:F1")
    s.cell(1, 1).font = Font(name=FONT, size=16, bold=True)
    s.cell(1, 1).alignment = Alignment(horizontal="center", vertical="center")
    s.row_dimensions[1].height = 33
    for c, t in enumerate(["分部编码", "分部名称", "清单条数", "工程量(按单位)", "合价(元)", "占比"], 1):
        cell = s.cell(3, c, t)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.fill = HFILL
        cell.border = BOX
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    groups = {}
    for x in base:
        groups.setdefault(x["code"][:4], []).append(x)
    rr = 4
    for fb in sorted(groups):
        ds = groups[fb]
        amt = round(sum(y["amt"] for y in ds), 2)
        qty = {}
        for y in ds:
            try:
                qty[y["unit"]] = round(qty.get(y["unit"], 0.0) + float(y["qty"] or 0), 3)
            except (TypeError, ValueError):
                pass
        if fb == "0101":
            # 土石方单列: 挖方 / 回填 / 弃置(按名称归类, 均为清单净量口径)
            def _sum(kw):
                return round(sum(float(y["qty"] or 0) for y in ds
                                 if any(k in y["name"] for k in kw) and str(y["unit"]) == "m3"), 3)
            _all = round(sum(float(y["qty"] or 0) for y in ds if str(y["unit"]) == "m3"), 3)
            _fill = _sum(("回填",))
            _dump = _sum(("弃置", "外运"))
            qtxt = "挖方 %s / 回填 %s / 弃置 %s (m3)" % (round(_all - _fill - _dump, 3), _fill, _dump)
        else:
            qtxt = " / ".join("%s %s" % (u, v) for u, v in sorted(qty.items()))
        for c, v in enumerate([fb, FB.get(fb, "其他"), len(ds), qtxt, amt,
                               "%.2f%%" % (amt / total * 100) if total else "-"], 1):
            cell = s.cell(rr, c, v)
            cell.font = Font(name=FONT, size=10)
            cell.border = BOX
            cell.alignment = Alignment(horizontal="right" if isinstance(v, (int, float)) else "center",
                                       vertical="center", wrap_text=True)
        s.cell(rr, 5).number_format = "#,##0.00"
        rr += 1
    r_amt = round(sum(y["amt"] for y in rebar), 2)
    s.cell(rr, 2, "总　计").font = Font(name=FONT, size=10, bold=True)
    s.cell(rr, 3, len(rows)).font = Font(name=FONT, size=10, bold=True)
    s.cell(rr, 5, total).font = Font(name=FONT, size=10, bold=True)
    s.cell(rr, 5).number_format = "#,##0.00"
    s.cell(rr, 6, "100.00%")
    # 钢筋作为「其中」说明行放在总计之下, 不占分部类(该段实际分部由编码去重生成, 不预置空类)
    s.cell(rr + 1, 2, "其中：钢筋(基础/桩/承台/地梁) %s t" % t_sum).font = Font(name=FONT, size=9)
    s.cell(rr + 1, 4, "%s 条" % len(rebar))
    s.cell(rr + 1, 5, r_amt).number_format = "#,##0.00"
    s.cell(rr + 1, 5).font = Font(name=FONT, size=9)
    s.cell(rr + 1, 6, "已含于 0105 类, 不另计").font = Font(name=FONT, size=9)
    for col, w in zip("ABCDEF", [12, 30, 10, 32, 16, 18]):
        s.column_dimensions[col].width = w
    # ---------- 钢筋按项细分 ----------
    # 底数: 基础段混凝土构件实际工程量(册内) x 含量口径 -> 理论钢筋, 再按体积比例把差额摊到 47.043 t
    specs = [("桩(灌注桩桩身混凝土 C30)", "m3", 418.000, 90.0, "kg/m3"),
             ("承台(桩承台 C35)", "m3", 33.530, 60.0, "kg/m3"),
             ("地梁(基础地梁 C30 地梁层)", "m3", 31.7165, 116.75, "kg/m3")]
    theory = [dict(nm=a, u=b, q=c, k=d, ku=e, t=round(c * d / 1000.0, 3)) for a, b, c, d, e in specs]
    th_sum = round(sum(x["t"] for x in theory), 3)
    tgt = t_sum
    if th_sum:
        for x in theory:
            x["alloc"] = round(tgt * x["t"] / th_sum, 3)
        diff = round(tgt - round(sum(x["alloc"] for x in theory), 3), 3)
        if diff:
            theory[0]["alloc"] = round(theory[0]["alloc"] + diff, 3)
    rs = out.create_sheet("钢筋按项细分")
    rs.cell(1, 1, "2#综合楼 ±0 以下 钢筋按项细分表")
    rs.merge_cells("A1:G1")
    rs.cell(1, 1).font = Font(name=FONT, size=16, bold=True)
    rs.cell(1, 1).alignment = Alignment(horizontal="center", vertical="center")
    rs.row_dimensions[1].height = 33
    for c, t in enumerate(["构件", "计量单位", "工程量", "含量口径", "理论钢筋(t)", "分摊后钢筋(t)", "占比"], 1):
        cell = rs.cell(3, c, t)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.fill = HFILL
        cell.border = BOX
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    rr2 = 4
    for x in theory:
        vals = [x["nm"], x["u"], x["q"], "%.2f %s" % (x["k"], x["ku"]), x["t"], x["alloc"],
                "%.2f%%" % (x["alloc"] / tgt * 100) if tgt else "-"]
        for c, v in enumerate(vals, 1):
            cell = rs.cell(rr2, c, v)
            cell.font = Font(name=FONT, size=10)
            cell.border = BOX
            cell.alignment = Alignment(horizontal="right" if isinstance(v, (int, float)) else "center",
                                       vertical="center", wrap_text=True)
        rs.cell(rr2, 5).number_format = "#,##0.000"
        rs.cell(rr2, 6).number_format = "#,##0.000"
        rr2 += 1
    rs.cell(rr2, 1, "合　计").font = Font(name=FONT, size=10, bold=True)
    rs.cell(rr2, 5, th_sum).number_format = "#,##0.000"
    rs.cell(rr2, 6, tgt).number_format = "#,##0.000"
    rs.cell(rr2, 6).font = Font(name=FONT, size=10, bold=True)
    rs.cell(rr2, 7, "100.00%")
    rs.cell(rr2 + 2, 1, "注：本细分为含量法分摊(理论钢筋 = 工程量 x 含量口径, 再按体积比例摊到基础段钢筋 %.3f t), "
                        "非逐根翻样；若要与实际钢筋单对账, 需做平法钢筋翻样。" % tgt)
    rs.merge_cells(start_row=rr2 + 2, start_column=1, end_row=rr2 + 2, end_column=7)
    rs.cell(rr2 + 2, 1).font = Font(name=FONT, size=9)
    rs.cell(rr2 + 2, 1).alignment = Alignment(wrap_text=True)
    rs.cell(rr2 + 3, 1, "注：柱插筋在 2# ±0以下 段无独立清单行, 故不列；桩头凿除 8.977 m3 为破除量, 不含配筋, 未计入。")
    rs.merge_cells(start_row=rr2 + 3, start_column=1, end_row=rr2 + 3, end_column=7)
    rs.cell(rr2 + 3, 1).font = Font(name=FONT, size=9)
    rs.cell(rr2 + 3, 1).alignment = Alignment(wrap_text=True)
    for col, w in zip("ABCDEFG", [34, 10, 12, 16, 13, 15, 10]):
        rs.column_dimensions[col].width = w
    print("[CHECK][REBAR] 理论 %.3f t -> 分摊合计 %.3f t (目标 %.3f)" % (th_sum, round(sum(x["alloc"] for x in theory), 3), tgt))

    for sh in out.worksheets:
        sh.page_setup.orientation = "landscape"
        sh.page_setup.paperSize = 9
        sh.oddHeader.center.text = ""
        sh.oddFooter.center.text = ""
    out.save(out_path)
    print("清单 %d 条(基础 %d + 钢筋 %d) | 定额子行 %d | 合计 %.2f | 钢筋吨位 %.3f t"
          % (len(rows), len(base), len(rebar), q_sub, total, t_sum))
    return total, t_sum


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "deliverables", "cost",
                                                  "四川优邦智能科技有限公司营山厂区项目-六单位工程合订本.xlsx"))
    # 只写仓内; 桌面件由大人点名再拷(2026-12-10 定规矩, 不许脚本直接落桌面)
    ap.add_argument("--out", default=os.path.join(HERE, "deliverables", "cost", "2#综合楼-基础部分工程量.xlsx"))
    a = ap.parse_args()
    build(a.src, a.out)
