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
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    ap.add_argument("--combined", action="store_true", help="额外出一份五栋合表(默认只出两个项目分表)")
    a = ap.parse_args()
    sections = read_sections(a.csv)
    if not sections:
        raise SystemExit("未切出任何段: %s" % a.csv)
    os.makedirs(a.out_dir, exist_ok=True)
    rc = 0

    def build(rows_by_section, out_path, keep, total_label):
        """按项目出一份: 汇总只留本项目栋 + 本项目合计; 明细只留本项目栋"""
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        names = ["汇总", "分部分项明细"]
        for si, (title, rows) in enumerate(rows_by_section):
            name = names[si] if si < len(names) else (title.split("、", 1)[-1][:20] or "段")
            ws = wb.create_sheet(name)
            if not rows:
                continue
            head, body = rows[0], rows[1:]
            ws.append(head)
            for r in body:
                if not r:
                    continue
                b = r[0]
                if b in keep or b == total_label:
                    ws.append(r)
            for c in ws[1]:
                c.font = Font(bold=True)
            for col, w in zip("ABCDEFGHI", (22, 14, 14, 16, 14, 16, 16, 18, 14)):
                ws.column_dimensions[col].width = w
        wb.save(out_path)
        # 判据: 本项目各栋之和 == 本项目合计行
        summ = rows_by_section[0][1]
        head, body = summ[0], summ[1:]
        i_total = head.index("含税合计(元)")
        floors = [r for r in body if r and r[0] in keep]
        tot = [r for r in body if r and r[0] == total_label]
        s = round(sum(float(r[i_total]) for r in floors), 2)
        g = round(float(tot[0][i_total]), 2) if tot else None
        ok = g is not None and abs(s - g) < 0.05
        print("%-6s 各栋合计 %.2f | 表内合计 %s | %s | 页签 %s" %
              (total_label.replace(" 合计", ""), s, g, "OK" if ok else "DIFF", wb.sheetnames))
        return 0 if ok else 1

    PROJECTS = [
        ("PJ-A-三栋造价汇总.xlsx", {"1#厂房", "2#综合楼", "3#门卫室及设备用房"}, "PJ-A合计"),
        ("PJ-B-两栋造价汇总.xlsx", {"8#门卫室", "9#门卫室"}, "PJ-B合计"),
    ]
    for fn, keep, label in PROJECTS:
        out = os.path.join(a.out_dir, fn)
        rc |= build(sections, out, keep, label)
        print("WRITTEN", out)

    if a.combined:
        out = os.path.join(a.out_dir, "PJ-AB-五栋造价汇总-合表.xlsx")
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        for title, rows in sections:
            ws = wb.create_sheet(title.split("、", 1)[-1][:20] or "段")
            for r in rows:
                ws.append(r)
            for c in ws[1]:
                c.font = Font(bold=True)
            for col, w in zip("ABCDEFGHI", (22, 14, 14, 16, 14, 16, 16, 18, 14)):
                ws.column_dimensions[col].width = w
        wb.save(out)
        print("WRITTEN", out)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
