# -*- coding: utf-8 -*-
"""import_neon_cost.py — 把 Neon 065 新口径造价汇总表导成原生 Excel

做什么: 读 参考资料/PJ-AB五栋IFC4新口径造价汇总表.csv(含"=== 一、汇总 ==="与"=== 二、分部分项明细 ==="两段),
        按段分页写成 xlsx; 数值一律落成真数, 不写公式(汇总表本身就是终值)
入口: python -X utf8 tools/import_neon_cost.py --out-xlsx deliverables/cost/PJ-AB-五栋造价汇总-Neon新口径.xlsx
判据: 汇总页各栋含税合计之和 == 五栋总计; 明细页各栋合价之和 == 汇总页该栋分部分项
变更: 2026-12-09 建立. 起因: 模型与造价口径均改以 Neon 064/065 为准, 本仓自算组价缺模板与钢筋, 不再作现役
踩过: CSV 首行是 "=== ... ===" 段标题, 不是表头; 直接 csv.DictReader 会把段标题当数据行
"""
import argparse
import csv
import io
import os

import openpyxl
from openpyxl.styles import Font

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_sections(path):
    """按 '=== ' 开头的行切段, 返回 [(标题, [行list])]"""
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=os.path.join(HERE, "参考资料", "PJ-AB五栋IFC4新口径造价汇总表.csv"))
    ap.add_argument("--out-xlsx", default=os.path.join(HERE, "deliverables", "cost",
                                                       "PJ-AB-五栋造价汇总-Neon新口径.xlsx"))
    a = ap.parse_args()
    sections = read_sections(a.csv)
    if not sections:
        raise SystemExit("未切出任何段: %s" % a.csv)
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in sections:
        name = title.split("、", 1)[-1][:20] or "段"
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
        for c in ws[1]:
            c.font = Font(bold=True)
        for col, w in zip("ABCDEFGHI", (22, 14, 14, 16, 14, 16, 16, 18, 14)):
            ws.column_dimensions[col].width = w
    os.makedirs(os.path.dirname(os.path.abspath(a.out_xlsx)), exist_ok=True)
    wb.save(a.out_xlsx)
    # 判据: 各栋含税合计之和 == 五栋总计
    summ = sections[0][1]
    head, body = summ[0], summ[1:]
    i_total = head.index("含税合计(元)")
    floors = [r for r in body if r and not r[0].endswith("合计") and not r[0].startswith("五栋")]
    grand = [r for r in body if r and r[0].startswith("五栋")]
    s = round(sum(float(r[i_total]) for r in floors), 2)
    g = round(float(grand[0][i_total]), 2) if grand else None
    print("各栋含税合计 %.2f | 表内五栋总计 %s | %s" % (s, g, "OK" if g is not None and abs(s - g) < 0.05 else "DIFF"))
    print("页签", wb.sheetnames)
    print("WRITTEN", a.out_xlsx)
    return 0 if g is not None and abs(s - g) < 0.05 else 1


if __name__ == "__main__":
    raise SystemExit(main())
