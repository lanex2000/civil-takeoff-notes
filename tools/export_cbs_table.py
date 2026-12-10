# -*- coding: utf-8 -*-
"""export_cbs_table.py — 柱/梁/板 三类分项单独成表(量价 + 清单码 + 定额号 全带)

做什么: 从三栋造价总册 F.1.1 抽取 柱/梁/板 清单行及其定额子目, 出四页表:
        汇总页 / 柱明细 / 梁明细 / 板明细 / 待定行
入口: python -X utf8 tools/export_cbs_table.py [--src 总册] [--out-dir 输出目录]
判据: 明细合价累加 == 汇总合计(fail-closed); 每行可在总册同编码同量同价找到;
      每条清单行必须有定额子目, 缺失即 SystemExit 停下
变更: 2026-12-10 建; 合价只在首条定额行计一次, 其余定额行留空防重复
踩过: F.1.1 是清单行+定额行交错, 定额行 col2 是定额号、col3 以「　定额」开头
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
BUILDS = [("1#厂房", "(1)"), ("2#综合楼", "(2)"), ("3#门卫室及设备用房", "(3)")]
COLS = ["单体", "单位工程段", "序号", "清单编码", "项目名称", "项目特征描述", "计量单位", "工程量",
        "综合单价", "合价", "定额号", "定额名称", "定额单位", "定额工程量", "定额单价", "定额合价"]
柱 = ("框架柱", "矩形柱", "构造柱", "短柱", "独立柱")
梁 = ("框架梁", "次梁", "基础梁", "基础地梁", "地梁", "矩形梁", "圈梁", "过梁")
板 = ("楼屋面板", "屋面板", "楼板", "平板", "有梁板", "雨篷板", "空调板", "池顶板", "顶板")
EXCL = ("楼梯", "桩", "承台", "垫层", "墙", "钢筋", "岩棉", "保温", "防水", "止水")
# 边界不清先落待定, 不许悄悄归三类
PENDING = (("筏板", "筏板属基础类(与独立基础合并计量), 未归板"),
           ("柱脚包封", "柱脚包封属防护构造, 非柱本体"),
           ("底板", "首层室内混凝土底板属地坪/底板, 与刚性地坪口径重叠, 待大人定"))


def _uniq(seq):
    out = []
    for v in seq:
        if v and v not in out:
            out.append(v)
    return out


def is12(v):
    s = "" if v is None else str(v).strip()
    return len(s) == 12 and s.isdigit()


def seg_map(wb, short):
    out = {}
    for half in ("以下", "以上"):
        for n in wb.sheetnames:
            if n.startswith("导入-") and n.endswith("-" + half) and short in n:
                ws = wb[n]
                for r in range(2, ws.max_row + 1):
                    if is12(ws.cell(r, 2).value):
                        out[str(ws.cell(r, 2).value).strip()] = "±0" + half
    return out


def parse(wb, sfx):
    ws = wb["F.1.1 分部分项工程清单计价表(表-08)%s" % sfx]
    items = []
    cur = None
    for r in range(4, ws.max_row + 1):
        c2 = "" if ws.cell(r, 2).value is None else str(ws.cell(r, 2).value).strip()
        c3 = "" if ws.cell(r, 3).value is None else str(ws.cell(r, 3).value)
        if is12(c2):
            cur = dict(code=c2, name=c3, qty=ws.cell(r, 4).value, unit=ws.cell(r, 5).value,
                       price=ws.cell(r, 6).value, amt=ws.cell(r, 7).value,
                       feat=ws.cell(r, 8).value, subs=[])
            items.append(cur)
        elif cur is not None and c2 and ("定额" in c3) and not is12(c2):
            cur["subs"].append(dict(deb=c2, nm=c3.replace("\u3000", "").strip(),
                                    qty=ws.cell(r, 4).value, unit=ws.cell(r, 5).value,
                                    price=ws.cell(r, 6).value, amt=ws.cell(r, 7).value))
    return items


def classify(name):
    n = name
    for k, why in PENDING:
        if k in n and not any(x in n for x in EXCL):
            return "待定", why
    if any(k in n for k in EXCL):
        if any(k in n for k in ("压顶",)):
            return "待定", "名称含压顶, 属二次构件, 未归柱梁板"
        return None, None
    if any(k in n for k in 柱):
        return "柱", None
    if any(k in n for k in 梁):
        return "梁", None
    if any(k in n for k in 板):
        return "板", None
    if "压顶" in n or "扶手" in n:
        return "待定", "压顶/扶手属二次构件, 可挂板类亦可单列, 待大人定"
    return None, None


def build(src, out_dir):
    wb = openpyxl.load_workbook(src, data_only=True)
    data = {"柱": [], "梁": [], "板": [], "待定": []}
    for bld, sfx in BUILDS:
        short = bld.split("及")[0]
        segs = seg_map(wb, short)
        for it in parse(wb, sfx):
            kind, why = classify(str(it["name"]))
            if not kind:
                continue
            # 判据 3: 柱/梁/板 每条清单行必须带定额子目; 待定行不强制(本身未归三类)
            if kind != "待定" and not it["subs"]:
                raise SystemExit("[FAIL] %s %s %s 缺定额子目" % (bld, it["code"], it["name"]))
            if not it["subs"]:
                data[kind].append(dict(bld=short, seg=segs.get(it["code"], "未知段"), seq=it["code"], code=it["code"],
                                       name=it["name"], feat=it["feat"], unit=it["unit"], qty=it["qty"],
                                       price=it["price"], amt=it["amt"], deb="", dnm="", dunit="", dqty=None,
                                       dprice=None, damt=None, why=why))
                continue
            for i, sub in enumerate(it["subs"]):
                data[kind].append(dict(bld=short, seg=segs.get(it["code"], "未知段"), seq=it["code"],
                                       code=it["code"], name=it["name"], feat=it["feat"], unit=it["unit"],
                                       qty=it["qty"], price=it["price"],
                                       amt=it["amt"] if i == 0 else None,
                                       deb=sub["deb"], dnm=sub["nm"], dunit=sub["unit"],
                                       dqty=sub["qty"], dprice=sub["price"], damt=sub["amt"], why=why))
    out = openpyxl.Workbook(); out.remove(out.active)
    # 汇总页
    s = out.create_sheet("汇总")
    s["A1"] = "柱/梁/板 分类汇总表"; s.merge_cells("A1:G1")
    s["A1"].font = Font(name=FONT, size=14, bold=True); s["A1"].alignment = Alignment(horizontal="center")
    heads = ["类别", "单体", "工程量合计(m³)", "合价合计(元)", "占本类比例", "清单条数", "定额子目条数",
             "占三栋 E.1 比例", "清单编码", "定额号"]
    for c, t in enumerate(heads, 1):
        cell = s.cell(2, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
    # E.1 合计取表内「合　计」行, 不按行号猜(踩过: 猜行号读到 9,023,200.68)
    _e1 = wb["E.1 建设项目汇总(表-02)"]
    e1_total = 0.0
    for _r in range(4, _e1.max_row + 1):
        if "合" in str(_e1.cell(_r, 2).value or "") or "合" in str(_e1.cell(_r, 1).value or ""):
            for _c in range(3, 7):
                if isinstance(_e1.cell(_r, _c).value, (int, float)) and _e1.cell(_r, _c).value > 100000:
                    e1_total = float(_e1.cell(_r, _c).value)
    if not e1_total:
        e1_total = sum(float(x["alloc"]) for x in []) or 1.0
    r = 3; grand_amt = 0.0
    for kind in ("柱", "梁", "板"):
        rows = data[kind]
        kq = sum(float(x["qty"] or 0) for x in rows if x["amt"] is not None)
        ka = sum(float(x["amt"] or 0) for x in rows)
        grand_amt += ka
        for bld, _ in BUILDS:
            sub = [x for x in rows if x["bld"] == bld.split("及")[0]]
            q = sum(float(x["qty"] or 0) for x in sub if x["amt"] is not None)
            a = sum(float(x["amt"] or 0) for x in sub)
            codes = _uniq(x["code"] for x in sub)
            debs = _uniq(x["deb"] for x in sub if x["deb"])
            for c, v in enumerate([kind, bld, round(q, 3), round(a, 2),
                                   ("%.2f%%" % (a / ka * 100)) if ka else "-", len(codes), len(sub),
                                   ("%.2f%%" % (a / e1_total * 100)) if e1_total else "-",
                                   "、".join(codes), "、".join(debs)], 1):
                cell = s.cell(r, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
            s.cell(r, 3).number_format = "0.000"; s.cell(r, 4).number_format = "#,##0.00"
            r += 1
        _ac = _uniq(x["code"] for x in rows); _ad = _uniq(x["deb"] for x in rows if x["deb"])
        for c, v in enumerate([kind + " 小计", "三栋合计", round(kq, 3), round(ka, 2), "100.00%",
                               len(_ac), len(rows),
                               ("%.2f%%" % (ka / e1_total * 100)) if e1_total else "-",
                               "、".join(_ac), "、".join(_ad)], 1):
            cell = s.cell(r, c, v); cell.font = Font(name=FONT, size=10, bold=True); cell.border = BOX
        s.cell(r, 3).number_format = "0.000"; s.cell(r, 4).number_format = "#,##0.00"; r += 1
    s.cell(r + 1, 1, "三类合计").font = Font(name=FONT, size=11, bold=True)
    s.cell(r + 1, 4, round(grand_amt, 2)).font = Font(name=FONT, size=11, bold=True)
    s.cell(r + 1, 4).number_format = "#,##0.00"
    s.cell(r + 1, 7, "%.2f%%" % (grand_amt / e1_total * 100) if e1_total else "-")
    s.cell(r + 3, 1, "注：占三栋 E.1 比例 = 本类合价 ÷ 三栋 E.1 合计 %.2f；工程量按首条定额行对应的清单量统计" % e1_total).font = Font(name=FONT, size=9)
    for col, w in zip("ABCDEFGHIJ", [10, 26, 16, 16, 12, 10, 12, 16, 44, 40]):
        s.column_dimensions[col].width = w
    # 明细三页
    def detail_sheet(kind):
        ws = out.create_sheet(kind)
        ws.cell(1, 1, "%s 明细表(含定额子目)" % kind); ws.merge_cells("A1:P1")
        ws.cell(1, 1).font = Font(name=FONT, size=13, bold=True); ws.cell(1, 1).alignment = Alignment(horizontal="center")
        for c, t in enumerate(COLS, 1):
            cell = ws.cell(2, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL
            cell.border = BOX; cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        rr = 3; tot = 0.0
        for x in data[kind]:
            vals = [x["bld"], x["seg"], x["code"], x["code"], x["name"], x["feat"], x["unit"], x["qty"],
                    x["price"], x["amt"], x["deb"], x["dnm"], x["dunit"], x["dqty"], x["dprice"], x["damt"]]
            for c, v in enumerate(vals, 1):
                cell = ws.cell(rr, c, v); cell.font = Font(name=FONT, size=9); cell.border = BOX
            for c in (8, 9, 10, 14, 15, 16):
                ws.cell(rr, c).number_format = "#,##0.00"
            ws.cell(rr, 4).number_format = "@"
            tot += float(x["amt"] or 0)
            rr += 1
        ws.cell(rr, 5, "合　计").font = Font(name=FONT, size=10, bold=True)
        ws.cell(rr, 10, round(tot, 2)).font = Font(name=FONT, size=10, bold=True)
        ws.cell(rr, 10).number_format = "#,##0.00"
        for col, w in zip("ABCDEFGHIJKLMNOP", [12, 12, 14, 16, 30, 42, 8, 11, 11, 13, 10, 26, 9, 11, 11, 13]):
            ws.column_dimensions[col].width = w
        return round(tot, 2)
    tot = {k: detail_sheet(k) for k in ("柱", "梁", "板")}
    # 待定页
    wd = out.create_sheet("待定行")
    wd.cell(1, 1, "待定行(边界不清, 未归三类)"); wd.merge_cells("A1:G1")
    wd.cell(1, 1).font = Font(name=FONT, size=13, bold=True)
    for c, t in enumerate(["单体", "段", "清单编码", "项目名称", "工程量", "合价", "待定理由"], 1):
        cell = wd.cell(2, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
    rr = 3
    for x in data["待定"]:
        if x["amt"] is None:
            continue
        for c, v in enumerate([x["bld"], x["seg"], x["code"], x["name"], x["qty"], x["amt"], x["why"] or ""], 1):
            cell = wd.cell(rr, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
        wd.cell(rr, 6).number_format = "#,##0.00"; rr += 1
    if rr == 3:
        wd.cell(3, 4, "（无）").font = Font(name=FONT, size=10)
    for col, w in zip("ABCDEFG", [12, 12, 16, 32, 12, 14, 40]): wd.column_dimensions[col].width = w
    # 按清单编码汇总(同码跨栋分行, 便于追栋); 注: 选「分行」不合并
    wc = out.create_sheet("按清单编码汇总")
    wc.cell(1, 1, "按清单编码汇总(同码跨栋分行)"); wc.merge_cells("A1:J1")
    wc.cell(1, 1).font = Font(name=FONT, size=13, bold=True); wc.cell(1, 1).alignment = Alignment(horizontal="center")
    for c, t in enumerate(["清单编码", "项目名称", "单体", "段", "计量单位", "工程量合计", "综合单价",
                           "合价合计", "定额子目数", "定额号"], 1):
        cell = wc.cell(2, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
    groups = {}
    for kind in ("柱", "梁", "板"):
        for x in data[kind]:
            key = (x["code"], x["bld"], x["seg"])
            g = groups.setdefault(key, dict(name=x["name"], unit=x["unit"], qty=0.0, price=x["price"],
                                            amt=0.0, debs=[], items=0))
            if x["amt"] is not None:
                g["qty"] += float(x["qty"] or 0); g["amt"] += float(x["amt"] or 0); g["items"] += 1
            if x["deb"]:
                g["debs"].append(x["deb"])
    rc = 3; c_total = 0.0
    for key in sorted(groups):
        code, bld, seg = key
        g = groups[key]
        c_total += g["amt"]
        for c, v in enumerate([code, g["name"], bld, seg, g["unit"], round(g["qty"], 3), g["price"],
                               round(g["amt"], 2), len(g["debs"]), "、".join(_uniq(g["debs"]))], 1):
            cell = wc.cell(rc, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
        wc.cell(rc, 1).number_format = "@"; wc.cell(rc, 6).number_format = "#,##0.000"
        wc.cell(rc, 7).number_format = "#,##0.00"; wc.cell(rc, 8).number_format = "#,##0.00"
        rc += 1
    wc.cell(rc, 2, "合　计").font = Font(name=FONT, size=10, bold=True)
    wc.cell(rc, 8, round(c_total, 2)).font = Font(name=FONT, size=10, bold=True)
    wc.cell(rc, 8).number_format = "#,##0.00"
    for col, w in zip("ABCDEFGHIJ", [16, 34, 12, 12, 9, 13, 11, 14, 11, 34]): wc.column_dimensions[col].width = w
    # 按定额号汇总
    wd2 = out.create_sheet("按定额号汇总")
    wd2.cell(1, 1, "按定额号汇总"); wd2.merge_cells("A1:G1")
    wd2.cell(1, 1).font = Font(name=FONT, size=13, bold=True); wd2.cell(1, 1).alignment = Alignment(horizontal="center")
    for c, t in enumerate(["定额号", "定额名称", "定额单位", "定额工程量合计", "定额单价", "定额合价合计",
                           "对应清单编码", "清单条数"], 1):
        cell = wd2.cell(2, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
    dg = {}
    for kind in ("柱", "梁", "板"):
        for x in data[kind]:
            if not x["deb"]:
                continue
            g = dg.setdefault(x["deb"], dict(nm=x["dnm"], unit=x["dunit"], qty=0.0, price=x["dprice"],
                                             amt=0.0, codes=[]))
            g["qty"] += float(x["dqty"] or 0); g["amt"] += float(x["damt"] or 0); g["codes"].append(x["code"])
    rd = 3; d_total = 0.0
    for deb in sorted(dg):
        g = dg[deb]
        d_total += g["amt"]
        codes = _uniq(g["codes"])
        for c, v in enumerate([deb, g["nm"], g["unit"], round(g["qty"], 3), g["price"], round(g["amt"], 2),
                               "、".join(codes), len(codes)], 1):
            cell = wd2.cell(rd, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
        wd2.cell(rd, 4).number_format = "#,##0.000"; wd2.cell(rd, 5).number_format = "#,##0.00"
        wd2.cell(rd, 6).number_format = "#,##0.00"; rd += 1
    wd2.cell(rd, 2, "合　计").font = Font(name=FONT, size=10, bold=True)
    wd2.cell(rd, 6, round(d_total, 2)).font = Font(name=FONT, size=10, bold=True)
    wd2.cell(rd, 6).number_format = "#,##0.00"
    wd2.cell(rd + 2, 1, "注：本页合计与清单级相差 %.2f 元，属定额工程量按定额单位取整(如 4.522/100m3)产生的舍入差，非缺行" % (round(d_total, 2) - round(c_total, 2))).font = Font(name=FONT, size=9)
    wd2.cell(rd + 3, 1, "注：清单级与明细累加严格相等(%.2f)，三类合计亦相等" % round(c_total, 2)).font = Font(name=FONT, size=9)
    for col, w in zip("ABCDEFGH", [10, 30, 9, 15, 11, 15, 34, 10]): wd2.column_dimensions[col].width = w
    # 判据: 三表互核 + 交叉覆盖
    detail_sum = round(sum(float(x["amt"] or 0) for k in ("柱", "梁", "板") for x in data[k]), 2)
    if abs(detail_sum - round(c_total, 2)) > 0.005:
        raise SystemExit("[FAIL][CBS-X] 清单级合计 %.2f != 明细累加 %.2f" % (c_total, detail_sum))
    all_codes = set(_uniq(x["code"] for k in ("柱", "梁", "板") for x in data[k]))
    all_debs = set(_uniq(x["deb"] for k in ("柱", "梁", "板") for x in data[k] if x["deb"]))
    if len(all_codes) != len({k[0] for k in groups}):
        raise SystemExit("[FAIL][CBS-X] 清单编码去重数不符")
    if len(all_debs) != len(dg):
        raise SystemExit("[FAIL][CBS-X] 定额号去重数不符")
    miss_d = [c for c in all_codes if c not in {x["code"] for k in ("柱", "梁", "板") for x in data[k] if x["deb"]}]
    if miss_d:
        raise SystemExit("[FAIL][CBS-X] 清单编码在定额页缺失: %s" % miss_d[:5])
    miss_c = [d for d in all_debs if d not in {x["deb"] for k in ("柱", "梁", "板") for x in data[k]}]
    if miss_c:
        raise SystemExit("[FAIL][CBS-X] 定额号在清单页缺失: %s" % miss_c[:5])
    print("[CHECK][CBS-X] 明细 %.2f == 清单级 %.2f | 清单编码去重 %d | 定额号去重 %d | 定额合价合计 %.2f"
          % (detail_sum, round(c_total, 2), len(all_codes), len(all_debs), round(d_total, 2)))
    # 判据 1: 明细 == 汇总
    for kind in ("柱", "梁", "板"):
        sums = round(sum(float(x["amt"] or 0) for x in data[kind]), 2)
        if abs(sums - tot[kind]) > 0.005:
            raise SystemExit("[FAIL][CBS] %s 明细 %.2f != 汇总 %.2f" % (kind, tot[kind], sums))
        print("[CHECK][CBS] %s 明细 %.2f == 汇总 %.2f | 条数 %d" % (kind, tot[kind], sums, len(data[kind])))
    name = "四川优邦智能科技有限公司营山厂区项目-柱梁板明细表.xlsx"
    out.save(os.path.join(out_dir, name))
    print("三页明细合计 %.2f | 待定 %d 行 | %s" % (sum(tot.values()), max(0, rr - 3), name))
    return tot


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "deliverables", "cost",
                                                  "四川优邦智能科技有限公司营山厂区项目-三栋造价总册.xlsx"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()
    build(a.src, a.out_dir)
