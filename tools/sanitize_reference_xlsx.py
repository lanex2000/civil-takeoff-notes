# -*- coding: utf-8 -*-
"""sanitize_reference_xlsx.py — 外部参照件去空页与脱敏后入仓

做什么: 读入外部 Excel 参照件, 删掉无信息页(有值行 <= 阈值), 把真实项目名替换为中性词,
        另存到指定位置入仓; 原文件不动
入口: python -X utf8 tools/sanitize_reference_xlsx.py --src "path.xlsx" --out "参考资料/xxx.xlsx"
判据: 输出页数 = 原页数 - 删页数; 全簿检索真实名零命中; 每页有值行 > 阈值
变更: 2026-12-09 建立. 起因: 大人要求把国标招标控制价表式参照件去空页后入仓
踩过: 页名也带真实项目名(11 页), 只改单元格不够; openpyxl 另存会丢掉页眉页脚与部分打印设置
"""
import argparse
import io
import os
import re

import openpyxl

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 真实名一律由调用方通过 --replace 传入, 代码里不写死, 免得公开仓里留下来源项目名
# 例: --replace "某项目全称=参照项目" --replace "某简称=参照"


def value_rows(ws):
    return sum(1 for row in ws.iter_rows() if any(c.value not in (None, "") for c in row))


def is_blank(ws, min_rows):
    """无信息页判据: 有值行不超过阈值 + 无非零数值 + 无超长说明文本
    总说明页只有三格却整段编制说明(len>60) => 保留; G.4/G.6/K.1 只有工程名称行与表头 => 删
    """
    if value_rows(ws) > min_rows:
        return False
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, (int, float)) and c.value not in (0, None):
                return False
            if isinstance(c.value, str) and len(c.value) > 60:
                return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--min-rows", type=int, default=4, help="有值行数 <= 该值的页视为无信息页")
    ap.add_argument("--replace", action="append", default=[], help="真实名=替换词, 可多次")
    a = ap.parse_args()
    if not a.replace:
        raise SystemExit("必须用 --replace 给出脱敏对照(真实名=中性词), 代码内不内置真名")
    pairs = [tuple(x.split("=", 1)) for x in a.replace]
    wb = openpyxl.load_workbook(a.src)
    total = len(wb.sheetnames)
    dropped = []
    for ws in list(wb.worksheets):
        if is_blank(ws, a.min_rows):
            dropped.append(ws.title)
            wb.remove(ws)
    hits = 0
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str):
                    old = c.value
                    for real, neutral in pairs:
                        if real in c.value:
                            c.value = c.value.replace(real, neutral)
                    if c.value != old:
                        hits += 1
    renamed = 0
    for ws in wb.worksheets:
        t = ws.title
        for real, neutral in pairs:
            t = t.replace(real, neutral)
        if t != ws.title:
            ws.title = t[:31]
            renamed += 1
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    wb.save(a.out)
    # 判据
    chk = openpyxl.load_workbook(a.out)
    left = 0
    for ws in chk.worksheets:
        if is_blank(ws, a.min_rows):
            left += 1
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and any(r in c.value for r, _ in pairs):
                    left += 1000
    print("原页数 %d -> 输出 %d 页, 删空页 %d, 改名 %d 页, 改单元格 %d" %
          (total, len(chk.sheetnames), len(dropped), renamed, hits))
    print("删掉的页: " + ", ".join(x[:26] for x in dropped))
    print("校验: 残留真名/空页计数 %d -> %s" % (left, "OK" if left == 0 else "FAIL"))
    return 0 if left == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
