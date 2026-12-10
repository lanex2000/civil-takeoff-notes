# -*- coding: utf-8 -*-
"""check_text_hygiene.py — 名称/项目特征/计量单位 三列空格与标点自检(fail-closed)

做什么: 扫总册里 F.1.1 / F.1.2 / 导入-* 六页 的 名称(C)、项目特征(H/D)、计量单位(E) 三列,
        命中 中文-字母数字夹空格 / 双空格 / 行首行尾空格 / 全角括号逗号斜杠 任一条即报, 命中数非 0 退出码 1
入口: python -X utf8 tools/check_text_hygiene.py [xlsx 路径]
判据: 打印每类命中数与总命中数, 总数为 0 才算过
变更: 2026-12-10 建; 起因 大人「各种毫无意义的空格也收了」
踩过: 空格正则只能吃空格与制表符, 不能用 \s —— 特征是多行编号文本, \s 会把换行也并掉
"""
import re
import sys

import openpyxl

PATTERNS = [
    ("中文-字母数字夹空格", re.compile(r"[\u4e00-\u9fa5][ \t\u00a0]+[A-Za-z0-9]")),
    ("字母数字-中文夹空格", re.compile(r"[A-Za-z0-9][ \t\u00a0]+[\u4e00-\u9fa5]")),
    ("双空格", re.compile(r"[ \t\u00a0]{2,}")),
    ("行首行尾空格", re.compile(r"^[ \t\u00a0]+|[ \t\u00a0]+$", re.M)),
    ("全角括号", re.compile(r"[（）]")),
    ("全角逗号", re.compile(r"，")),
    ("全角斜杠", re.compile(r"／")),
    ("逗号后空格", re.compile(r",[ \t\u00a0]+")),
    ("括号内首尾空格", re.compile(r"\([ \t\u00a0]+|[ \t\u00a0]+\)")),
]


def check(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    hits = {name: 0 for name, _ in PATTERNS}
    samples = []
    cells = 0
    for ws in wb.worksheets:
        head = ws.title[:6]
        if not (head.startswith("F.1.1") or head.startswith("F.1.2") or head.startswith("导入-")):
            continue
        cols = [3, 4, 5, 8]
        for r in range(4, ws.max_row + 1):
            for c in cols:
                v = ws.cell(r, c).value
                if not isinstance(v, str):
                    continue
                cells += 1
                for name, pat in PATTERNS:
                    if pat.search(v):
                        hits[name] += 1
                        if len(samples) < 12:
                            samples.append((ws.title, ws.cell(r, c).coordinate, name, v[:40]))
    total = sum(hits.values())
    for name, _ in PATTERNS:
        print("  %-16s %d" % (name, hits[name]))
    print("扫描单元格 %d | 命中合计 %d" % (cells, total))
    for s in samples:
        print("   样本:", s)
    return total


if __name__ == "__main__":
    p = sys.argv[1] if len(sys.argv) > 1 else r"deliverables/cost/四川优邦智能科技有限公司营山厂区项目-三栋造价总册.xlsx"
    n = check(p)
    sys.exit(0 if n == 0 else 1)
