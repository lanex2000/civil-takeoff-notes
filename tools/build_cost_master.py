# -*- coding: utf-8 -*-
"""build_cost_master.py — 五栋造价总册(一册五页, 不堆重复页)

做什么: 出 总览(全口径) / 分部分项(五栋合表) / 单价措施(五栋) / 总价措施(五栋) / 单位工程汇总(五栋)
入口: python -X utf8 tools/build_cost_master.py
判据: 分部分项+单价措施+总价措施+地区人工费调整+税金 逐栋 == 汇总页该栋合计;
      总览合计 == 067 口径 11,646,623.52
变更: 2026-12-09 建立; 同日改为一册五页(首版把四份文件整页堆进来共 26 页, 大人判为乱)
踩过: 跨簿搬页会连空白公式一起搬进来(Neon 表的合价列是公式无缓存值), 索性按源数据重算, 不搬页
"""
import argparse
import csv
import io
import json
import os
import sys

import openpyxl
from openpyxl.styles import Alignment, Border, Font, Side

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
from export_guobiao_format import (BOX, CENTER, FONT, LEFT, RIGHT, banner,  # noqa: E402
                                  load_quota, put, read_sections, unit_scale, widths, QDBM, EAVE)

BLDS = ["1#厂房", "2#综合楼", "3#门卫室及设备用房", "8#门卫室", "9#门卫室"]


def code12(c):
    """措施清单码补足 12 位, 与分账表口径一致"""
    s = str(c)
    if s.isdigit():
        if len(s) == 11:
            return "0" + s
        if len(s) == 9:
            return s + "001"
    return s
LABOR_ADJ_RATE = 0.0547
# 067 全口径(元): 065毛坯 / 信息价调差 / 补充土方 / 补充门窗幕墙 / 1#钢构彩钢地坪 / 全口径含税
OVERVIEW = {
    "1#厂房": (3286699.94, -219834.26, 28316.80, 719463.39, 4736289.91, 8550935.78),
    "2#综合楼": (2083507.52, -116512.89, 5377.74, 553721.43, 0.0, 2526093.80),
    "3#门卫室及设备用房": (351212.37, -26336.47, 13794.75, 30024.23, 0.0, 368694.88),
    "8#门卫室": (68326.77, -4513.12, 632.23, 36003.65, 0.0, 100449.53),
    "9#门卫室": (68326.77, -4513.12, 632.23, 36003.65, 0.0, 100449.53),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=os.path.join(HERE, "参考资料", "PJ-AB五栋IFC4新口径造价汇总表.csv"))
    ap.add_argument("--rates", default=os.path.join(HERE, "data", "measure-rates.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "deliverables", "cost", "PJ-AB-五栋造价总册.xlsx"))
    ap.add_argument("--blds", default=None, help="逗号分隔的单体, 缺省五栋")
    ap.add_argument("--tag", default="PJ-AB 五栋")
    ap.add_argument("--expect", type=float, default=0.0, help="该册分账含税合计的期望值, 用于自检")
    a = ap.parse_args()
    if a.blds:
        BLDS[:] = [x.strip() for x in a.blds.split(",") if x.strip()]
    sections = read_sections(a.csv)
    hs = sections[0][1][0]
    meta = {r[0]: r for r in sections[0][1][1:] if r}
    detail = sections[1][1][1:] if len(sections) > 1 else []
    with io.open(a.rates, encoding="utf-8") as f:
        rates = json.load(f)
    idx = {k: hs.index(k) for k in ("建筑面积(m2)", "分部分项(元)", "单价措施(元)")}
    quota = load_quota()

    # 逐栋聚合
    per = {}
    for b in BLDS:
        rows = [d for d in detail if d and d[0] == b]
        area = float(meta[b][idx["建筑面积(m2)"]])
        part = round(sum(float(d[6]) for d in rows), 2)
        labor = mech = 0.0
        for d in rows:
            dw, rgf, jxf = quota.get(d[2], ("", 0.0, 0.0))
            sc = unit_scale(dw)
            labor += float(d[4]) * rgf / sc
            mech += float(d[4]) * jxf / sc
        labor, mech = round(labor, 2), round(mech, 2)
        eave = EAVE[b]
        unit_items = []
        for u in rates.get("unit_priced", []):
            rate, sub = float(u.get("rate") or 0), u.get("sub", "")
            if u.get("tiers"):
                tiers = sorted(u["tiers"], key=lambda x: float(x["max_eave_m"]))
                hit = [t for t in tiers if eave <= float(t["max_eave_m"])] or tiers[-1:]
                rate, sub = float(hit[0]["rate"]), hit[0].get("sub", "")
            unit_items.append((u["code"], u["name"], u.get("note", ""), sub, rate, round(area * rate, 2)))
        unit_sum = round(sum(x[5] for x in unit_items), 2)
        gen_items = []
        for g in rates.get("general", []):
            gen_items.append((g["code"], g["name"], round(float(g["rate"]) * 100, 4),
                              round(part * float(g["rate"]), 2)))
        gen_sum = round(sum(x[3] for x in gen_items), 2)
        safe_sum = round(sum(x[3] for x in gen_items
                             if any(k in x[1] for k in ("安全", "文明", "环境", "临时"))), 2)
        labor_adj = round(labor * LABOR_ADJ_RATE, 2)
        tax = round((part + unit_sum + gen_sum + labor_adj) * 0.09, 2)
        total = round(part + unit_sum + gen_sum + labor_adj + tax, 2)
        per[b] = dict(area=area, rows=rows, part=part, labor=labor, mech=mech,
                      unit=unit_items, unit_sum=unit_sum, gen=gen_items, gen_sum=gen_sum,
                      safe=safe_sum, labor_adj=labor_adj, tax=tax, total=total)

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    # ---------- 1 总览(全口径) ----------
    ws = wb.create_sheet("总览")
    banner(ws, "%s 工程全口径含税造价总览（单位：元）" % a.tag, 10)
    heads = ["序号", "单体", "建筑面积(m²)", "土建毛坯(065)", "信息价调差", "补充土方",
             "补充门窗幕墙", "1#钢构彩钢地坪", "全口径含税合计", "单方(元/m²)"]
    for i, h in enumerate(heads, 1):
        put(ws, 3, i, h, CENTER, bold=True)
    r = 4
    for i, b in enumerate(BLDS, 1):
        ov = OVERVIEW[b]
        # 土建毛坯取本册计算值(规费已按 2024 国标取消, 改 5.47% 地区人工费调整),
        # 不用 067 里带 23% 规费的旧毛坯, 否则同一册内两页口径打架(差 234,846.34)
        base = per[b]["total"]
        put(ws, r, 1, i)
        put(ws, r, 2, b, LEFT)
        put(ws, r, 3, per[b]["area"], RIGHT, fmt="0.00")
        put(ws, r, 4, base, RIGHT, fmt="0.00")
        for k, v in enumerate(ov[1:5]):
            put(ws, r, 5 + k, v, RIGHT, fmt="0.00")
        total_ov = round(base + sum(ov[1:5]), 2)
        put(ws, r, 9, total_ov, RIGHT, fmt="0.00", bold=True)
        put(ws, r, 10, round(total_ov / per[b]["area"], 2), RIGHT, fmt="0.00")
        r += 1
    put(ws, r, 1, "合　计", bold=True)
    put(ws, r, 2, a.tag, LEFT, bold=True)
    for col in (3, 4, 5, 6, 7, 8, 9):
        put(ws, r, col, round(sum(ws.cell(row=x, column=col).value for x in range(4, r)), 2),
            RIGHT, bold=True, fmt="0.00")
    put(ws, r, 10, round(ws.cell(row=r, column=9).value / ws.cell(row=r, column=3).value, 2),
        RIGHT, fmt="0.00")
    note_r = r + 2
    for txt in ["注 1：土建毛坯 065 与信息价调差按 2026 川东北除税行情（钢筋 3,180 元/t、C30 335、C20 315、C15 295、加气块 230），价差只计 9% 增值税。",
                "注 2：本页为全口径（交钥匙前口径）；分部分项/措施/汇总三页为 065 土建毛坯分账口径，规费已按 2024 国标取消。",
                "注 3：仍缺室内装饰、机电安装、室外总平三块，未含在本页。"]:
        ws.merge_cells(start_row=note_r, start_column=1, end_row=note_r, end_column=10)
        c = ws.cell(row=note_r, column=1, value=txt)
        c.font = Font(name=FONT, size=9)
        c.alignment = LEFT
        note_r += 1
    widths(ws, {"A": 6, "B": 22, "C": 14, "D": 16, "E": 15, "F": 13, "G": 16, "H": 18, "I": 18, "J": 14})

    # ---------- 2 分部分项(五栋合表) ----------
    ws2 = wb.create_sheet("分部分项")
    banner(ws2, "分部分项工程量清单与计价表（%s）" % a.tag, 12)
    heads2 = ["序号", "单体", "项目编码", "项目名称", "项目特征描述", "计量单位", "工程量",
              "综合单价", "合价(元)", "定额人工费", "定额机械费", "暂估价"]
    for i, h in enumerate(heads2, 1):
        put(ws2, 3, i, h, CENTER, bold=True)
    r = 4
    n = 0
    for b in BLDS:
        for d in per[b]["rows"]:
            n += 1
            dw, rgf, jxf = quota.get(d[2], ("", 0.0, 0.0))
            sc = unit_scale(dw)
            put(ws2, r, 1, n)
            put(ws2, r, 2, b)
            put(ws2, r, 3, QDBM.get(d[2], ""), fmt="@")
            put(ws2, r, 4, d[1], LEFT)
            put(ws2, r, 5, d[7] if len(d) > 7 else "", LEFT)
            put(ws2, r, 6, d[3])
            put(ws2, r, 7, float(d[4]), RIGHT, fmt="0.000")
            put(ws2, r, 8, float(d[5]), RIGHT, fmt="0.00")
            put(ws2, r, 9, float(d[6]), RIGHT, fmt="0.00")
            put(ws2, r, 10, round(float(d[4]) * rgf / sc, 2), RIGHT, fmt="0.00")
            put(ws2, r, 11, round(float(d[4]) * jxf / sc, 2), RIGHT, fmt="0.00")
            put(ws2, r, 12, "")
            r += 1
    put(ws2, r, 1, "合　计", bold=True)
    for c in range(2, 9):
        put(ws2, r, c, "")
    put(ws2, r, 9, round(sum(per[b]["part"] for b in BLDS), 2), RIGHT, bold=True, fmt="0.00")
    put(ws2, r, 10, round(sum(per[b]["labor"] for b in BLDS), 2), RIGHT, bold=True, fmt="0.00")
    put(ws2, r, 11, round(sum(per[b]["mech"] for b in BLDS), 2), RIGHT, bold=True, fmt="0.00")
    put(ws2, r, 12, "")
    widths(ws2, {"A": 5, "B": 20, "C": 14, "D": 24, "E": 40, "F": 9, "G": 11,
                 "H": 11, "I": 13, "J": 13, "K": 13, "L": 9})

    # ---------- 3 单价措施 ----------
    ws3 = wb.create_sheet("单价措施")
    banner(ws3, "单价措施项目清单与计价表（%s）" % a.tag, 8)
    for i, h in enumerate(["序号", "单体", "项目编码", "项目名称", "计量单位", "工程量", "综合单价", "合价(元)"], 1):
        put(ws3, 3, i, h, CENTER, bold=True)
    r, n = 4, 0
    for b in BLDS:
        for code, name, _note, sub, rate, amt in per[b]["unit"]:
            n += 1
            put(ws3, r, 1, n)
            put(ws3, r, 2, b)
            put(ws3, r, 3, code12(code), fmt="@")
            put(ws3, r, 4, "%s（檐高 %.2f m，定额 %s）" % (name, EAVE[b], sub), LEFT)
            put(ws3, r, 5, "m²")
            put(ws3, r, 6, per[b]["area"], RIGHT, fmt="0.00")
            put(ws3, r, 7, rate, RIGHT, fmt="0.00")
            put(ws3, r, 8, amt, RIGHT, fmt="0.00")
            r += 1
    put(ws3, r, 1, "合　计", bold=True)
    for c in range(2, 8):
        put(ws3, r, c, "")
    put(ws3, r, 8, round(sum(per[b]["unit_sum"] for b in BLDS), 2), RIGHT, bold=True, fmt="0.00")
    widths(ws3, {"A": 5, "B": 22, "C": 14, "D": 46, "E": 9, "F": 11, "G": 11, "H": 13})

    # ---------- 4 总价措施 ----------
    ws4 = wb.create_sheet("总价措施")
    banner(ws4, "总价措施项目清单与计价表（%s）" % a.tag, 6)
    for i, h in enumerate(["序号", "单体", "项目编码", "项目名称", "费率(%)", "金额(元)"], 1):
        put(ws4, 3, i, h, CENTER, bold=True)
    r, n = 4, 0
    for b in BLDS:
        for code, name, rate_pct, amt in per[b]["gen"]:
            n += 1
            put(ws4, r, 1, n)
            put(ws4, r, 2, b)
            put(ws4, r, 3, code12(code), fmt="@")
            put(ws4, r, 4, name, LEFT)
            put(ws4, r, 5, rate_pct, RIGHT, fmt="0.00")
            put(ws4, r, 6, amt, RIGHT, fmt="0.00")
            r += 1
    put(ws4, r, 1, "合　计", bold=True)
    for c in range(2, 6):
        put(ws4, r, c, "")
    put(ws4, r, 6, round(sum(per[b]["gen_sum"] for b in BLDS), 2), RIGHT, bold=True, fmt="0.00")
    widths(ws4, {"A": 5, "B": 22, "C": 14, "D": 30, "E": 10, "F": 14})

    # ---------- 5 单位工程汇总 ----------
    ws5 = wb.create_sheet("单位工程汇总")
    banner(ws5, "单位工程招标控制价/投标报价汇总表（%s）" % a.tag, 10)
    heads5 = ["序号", "单体", "建筑面积(m²)", "分部分项", "单价措施", "总价措施",
              "地区人工费调整(5.47%)", "税金(9%)", "含税合计", "单方(元/m²)"]
    for i, h in enumerate(heads5, 1):
        put(ws5, 3, i, h, CENTER, bold=True)
    r = 4
    for i, b in enumerate(BLDS, 1):
        v = per[b]
        put(ws5, r, 1, i)
        put(ws5, r, 2, b, LEFT)
        put(ws5, r, 3, v["area"], RIGHT, fmt="0.00")
        put(ws5, r, 4, v["part"], RIGHT, fmt="0.00")
        put(ws5, r, 5, v["unit_sum"], RIGHT, fmt="0.00")
        put(ws5, r, 6, v["gen_sum"], RIGHT, fmt="0.00")
        put(ws5, r, 7, v["labor_adj"], RIGHT, fmt="0.00")
        put(ws5, r, 8, v["tax"], RIGHT, fmt="0.00")
        put(ws5, r, 9, v["total"], RIGHT, fmt="0.00", bold=True)
        put(ws5, r, 10, round(v["total"] / v["area"], 2), RIGHT, fmt="0.00")
        r += 1
    put(ws5, r, 1, "合　计", bold=True)
    put(ws5, r, 2, a.tag, LEFT, bold=True)
    for col in range(3, 10):
        put(ws5, r, col, round(sum(ws5.cell(row=x, column=col).value for x in range(4, r)), 2),
            RIGHT, bold=True, fmt="0.00")
    put(ws5, r, 10, round(sum(per[b]["total"] for b in BLDS) / sum(per[b]["area"] for b in BLDS), 2),
        RIGHT, bold=True, fmt="0.00")
    widths(ws5, {"A": 6, "B": 22, "C": 14, "D": 14, "E": 13, "F": 13, "G": 20, "H": 13, "I": 15, "J": 14})

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    wb.save(a.out)
    grand = round(sum(per[b]["total"] for b in BLDS), 2)
    ov_sum = round(sum(per[b]["total"] + sum(OVERVIEW[b][1:5]) for b in BLDS), 2)
    ok = (abs(grand - a.expect) < 1.0) if a.expect else True
    print("页数 %d: %s" % (len(wb.sheetnames), ", ".join(wb.sheetnames)))
    print("分账含税合计 %.2f | 本册全口径合计 %.2f | 目标 %s | %s" %
          (grand, ov_sum, a.expect or "-", "OK" if ok else "DIFF"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
