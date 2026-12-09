# -*- coding: utf-8 -*-
"""export_siwei_format.py — 按斯维尔标准措施费清单模板出两项目分账表

【已退役 2026-12-09, 勿用】表式已被 tools/export_guobiao_format.py 取代(国标表式, 2025 口径: 规费并入综合单价, 另计地区人工费调整 5.47%)
退役原因: 本脚本读的 参考资料/PJ-AB五栋IFC4新口径造价汇总表.csv 仍是 23% 规费旧口径(列名「规费23%(元)」), 再跑只会出 23% 口径错表; 保留仅为对照 065 旧表, 依据 参考资料/086

做什么: 读 参考资料/PJ-AB五栋IFC4新口径造价汇总表.csv(汇总段+明细段) 与 data/measure-rates.json,
        按 单体 出工作表: 分部分项 -> 总价措施 -> 单价措施 -> 合计; 列位与斯维尔清单模板一致
        (A 段/目序号, C 编码, D 名称, E 工程量或计算式, G 单位或费率, H 单价, I 合价, U 备注)
导入口径: 分部分项段 C 列是 6 位 2025 定额子目号, 计价软件里请选「定额导入」; 措施段 C 列是 12 位国标清单码(文本格式, 防前导 0 被吞), 请选「清单导入」
入口: python -X utf8 tools/export_siwei_format.py
判据: 每栋 合计(公式) == 分部分项小计 + 总价措施小计 + 单价措施小计, 且与 CSV 汇总段该栋(分部分项+措施)对齐
变更: 2026-12-09 建立; 同日 065 复核后修四条: 脱敏措辞、费率基数文案与实算统一、全表改原生公式并补项目合计行、措施编码补足 12 位
踩过: ① 首版用 zip 位置映射导致整体错列, 改具名落位; ② C 列分部分项放 6 位定额号、措施放 11 位清单码, 混用会被导入器拦, 现措施统一 12 位
踩过: 费率基数: 官方口径的"不含总价措施税前工程造价"在本表取 分部分项合价(与 065 金额一致), E 列文案必须照此写, 不能写成含单价措施
"""
import argparse
import csv
import io
import json
import os

import openpyxl
from openpyxl.styles import Font

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = [
    ("PJ-A-三栋造价汇总.xlsx", ["1#厂房", "2#综合楼", "3#门卫室及设备用房"], "PJ-A"),
    ("PJ-B-两栋造价汇总.xlsx", ["8#门卫室", "9#门卫室"], "PJ-B"),
]
EAVE = {"1#厂房": 12.0, "2#综合楼": 18.85, "3#门卫室及设备用房": 3.0,
        "8#门卫室": 3.8, "9#门卫室": 3.8}


def read_sections(path):
    sections, title, rows = [], None, []
    with io.open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if line.startswith("==="):
                if title is not None:
                    sections.append((title, rows))
                title, rows = line.strip("= ").strip(), []
            elif line.strip():
                rows.append(next(csv.reader([line])))
    if title is not None:
        sections.append((title, rows))
    return sections


def line(seq=None, code=None, name=None, qty=None, unit=None, price=None, money=None, note=None):
    """按模板列位落值: A序号 C编码 D名称 E工程量 G单位 H单价 I合价 U备注"""
    r = [None] * 21
    r[0], r[2], r[3], r[4], r[6], r[7], r[8], r[20] = seq, code, name, qty, unit, price, money, note
    return r


def code12(c):
    """措施清单码补足 12 位(11 位补前导 0, 9 位补尾 001), 分部分项 6 位定额号原样保留"""
    s = str(c)
    if len(s) == 6:
        return s
    if s.isdigit():
        if len(s) == 11:
            return "0" + s
        if len(s) == 9:
            return s + "001"
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=os.path.join(HERE, "参考资料", "PJ-AB五栋IFC4新口径造价汇总表.csv"))
    ap.add_argument("--rates", default=os.path.join(HERE, "data", "measure-rates.json"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()

    sections = read_sections(a.csv)
    head_sum = sections[0][1][0]
    summ_rows = sections[0][1][1:]
    detail_rows = sections[1][1][1:] if len(sections) > 1 else []
    with io.open(a.rates, encoding="utf-8") as f:
        rates = json.load(f)

    idx = {k: head_sum.index(k) for k in ("建筑面积(m2)", "分部分项(元)", "总价措施6.35%(元)",
                                          "单价措施(元)", "规费23%(元)", "税金9%(元)", "含税合计(元)")}
    meta = {r[0]: r for r in summ_rows if r}

    os.makedirs(a.out_dir, exist_ok=True)
    rc = 0
    for fn, blds, _tag in PROJECTS:
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        ws0 = wb.create_sheet("汇总")
        ws0.append(["单体", "建筑面积(m2)", "分部分项(元)", "总价措施(元)", "单价措施(元)",
                    "规费(元)", "税金(元)", "含税合计(元)", "单方(元/m2)"])
        for c in ws0[1]:
            c.font = Font(bold=True)
        r = 2
        for b in blds:
            ws0.append([b, float(meta[b][idx["建筑面积(m2)"]]), float(meta[b][idx["分部分项(元)"]]),
                        float(meta[b][idx["总价措施6.35%(元)"]]), float(meta[b][idx["单价措施(元)"]]),
                        float(meta[b][idx["规费23%(元)"]]), float(meta[b][idx["税金9%(元)"]]),
                        float(meta[b][idx["含税合计(元)"]]), None])
            ws0.cell(row=r, column=9).value = "=ROUND(H%d/B%d,2)" % (r, r)
            r += 1
        first, last = 2, r - 1
        ws0.append(["项目合计"] + ["=SUM(%s%d:%s%d)" % (col, first, col, last) for col in "BCDEFGH"] + [None])
        ws0.cell(row=r, column=9).value = "=ROUND(H%d/B%d,2)" % (r, r)
        for col, w in zip("ABCDEFGHI", (24, 14, 16, 16, 14, 12, 14, 18, 14)):
            ws0.column_dimensions[col].width = w

        for b in blds:
            ws = wb.create_sheet(b[:28])
            area = float(meta[b][idx["建筑面积(m2)"]])

            def emit(seq=None, code=None, name=None, qty=None, unit=None, price=None, money=None, note=None,
                     formula=None):
                """append 一行; formula 给出时写 I 列原生公式"""
                ws.append(line(seq=seq, code=code12(code) if code else None, name=name, qty=qty,
                               unit=unit, price=price, money=money, note=note))
                if formula:
                    ws.cell(row=ws.max_row, column=9).value = formula
                return ws.max_row

            # 段0 分部分项
            emit(seq="C段0", name="分部分项工程", note="分部分项")
            n, sub_lo = 0, ws.max_row + 1
            for d in detail_rows:
                if not d or d[0] != b:
                    continue
                n += 1
                emit(seq="C目%d" % n, code=d[2], name=d[1], qty=float(d[4]), unit=d[3],
                     price=float(d[5]), money=float(d[6]), note=d[7] if len(d) > 7 else "",
                     formula="=ROUND(E%d*H%d,2)" % (ws.max_row + 1, ws.max_row + 1))
            sub_hi = ws.max_row
            sub_row = emit(seq="C段0", name="小计", formula="=SUM(I%d:I%d)" % (sub_lo, sub_hi))
            sub_total = round(sum(float(d[6]) for d in detail_rows if d and d[0] == b), 2)

            # 段1 总价措施(基数 = 分部分项小计, 与 E 列文案一致)
            emit(seq="C段1", name="总价措施项目清单", note="总价措施项目")
            general = rates.get("general", [])
            safe = [g for g in general if any(k in g["name"] for k in ("安全", "文明", "环境", "临时"))]
            others = [g for g in general if g not in safe]
            gen_lo = ws.max_row + 1
            gen_total = 0.0
            if safe:
                amt = round(sum(sub_total * float(g["rate"]) for g in safe), 2)
                gen_total += amt
                n += 1
                emit(seq="C目%d" % n, code="11707001001", name="安全文明施工费", qty=1, unit="项",
                     price=amt, money=amt, note="安全文明施工费")
                for k, g in enumerate(safe, 1):
                    s_amt = round(sub_total * float(g["rate"]), 2)
                    emit(seq="C计%d" % k, code="①②③④"[k - 1], name=g["name"],
                         qty="分部分项合价*费率", unit=float(g["rate"]), price=s_amt, money=s_amt, note=g["name"])
            for g in others:
                amt = round(sub_total * float(g["rate"]), 2)
                gen_total += amt
                n += 1
                emit(seq="C目%d" % n, code=g["code"], name=g["name"], qty=1, unit="项",
                     price=amt, money=amt, note=g["name"])
            gen_hi = ws.max_row
            gen_sub = emit(seq="C段1", name="小计", formula="=SUM(I%d:I%d)" % (gen_lo, gen_hi))

            # 段2 单价措施
            emit(seq="C段2", name="单价措施项目清单", note="单价措施项目")
            unit_lo = ws.max_row + 1
            eave = EAVE[b]
            sub_lines = []
            for si, u in enumerate(rates.get("unit_priced", []), 1):
                rate, sub = float(u.get("rate") or 0), u.get("sub", "")
                if u.get("tiers"):
                    tiers = sorted(u["tiers"], key=lambda x: float(x["max_eave_m"]))
                    hit = [t for t in tiers if eave <= float(t["max_eave_m"])] or tiers[-1:]
                    rate, sub = float(hit[0]["rate"]), hit[0].get("sub", "")
                emit(seq="C段2.%d" % si, name=u["name"])
                n += 1
                r1 = emit(seq="C目%d" % n, code=u["code"], name=u["name"], qty=area, unit="m2", price=rate,
                          note="檐高 %.2f m, 定额 %s" % (eave, sub))
                ws.cell(row=r1, column=9).value = "=ROUND(E%d*H%d,2)" % (r1, r1)
                sub_lines.append(r1)
                emit(seq="C段2.%d" % si, name="小计", formula="=I%d" % r1)
            unit_hi = ws.max_row - 1
            unit_sub = emit(seq="C段2", name="小计",
                            formula="=" + "+".join("I%d" % x for x in sub_lines) if sub_lines else "=0")
            unit_total = round(area * sum(float(u.get("rate") or 0) if not u.get("tiers") else
                                          [t for t in sorted(u["tiers"], key=lambda x: float(x["max_eave_m"]))
                                           if eave <= float(t["max_eave_m"])][0]["rate"]
                                          for u in rates.get("unit_priced", [])), 2)
            emit(name="合计", formula="=I%d+I%d+I%d" % (sub_row, gen_sub, unit_sub))
            for c in ws[1]:
                c.font = Font(bold=True)
            for col, w in zip("ACDEGHIU", (10, 16, 30, 12, 10, 12, 14, 26)):
                ws.column_dimensions[col].width = w
            # C 列存编码, 一律文本格式, 防导入时把措施码前导 0 吞掉
            for r_ in range(1, ws.max_row + 1):
                ws.cell(row=r_, column=3).number_format = "@"

            csv_grand = round(float(meta[b][idx["分部分项(元)"]]) + float(meta[b][idx["总价措施6.35%(元)"]])
                              + float(meta[b][idx["单价措施(元)"]]), 2)
            mine = round(sub_total + gen_total + unit_total, 2)
            ok = abs(mine - csv_grand) < 1.0
            print("%-20s 合计 %12.2f | CSV %12.2f | %s" % (b, mine, csv_grand, "OK" if ok else "DIFF"))
            if not ok:
                rc = 1
        out = os.path.join(a.out_dir, fn)
        wb.save(out)
        print("WRITTEN", out, wb.sheetnames)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
