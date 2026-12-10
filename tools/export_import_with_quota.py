# -*- coding: utf-8 -*-
"""export_import_with_quota.py — 含定额的导入版(清单行 + 定额子行)

做什么: 读总册 F.1.1/F.1.2 取每条清单行的定额子目, 按导入页顺序扩列写出 14 列的含定额导入件
入口: python -X utf8 tools/export_import_with_quota.py [--src 总册] [--out-dir 输出目录]
判据: 清单行 163 / 合价合计 8,102,534.70; 每条定额子行同源于总册; 定额号须在 DE_SC21 可查
变更: 2026-12-10 建; 序号列用 层次写法(清单 1, 其下定额 1-1/1-2), 原纯清单版保留不动
踩过: 导入页只有清单行, 定额行必须回总册 F.1.1/F.1.2 按编码逐条取, 不许重算
"""
import argparse
import os
import sqlite3

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = "宋体"
THIN = Side(style="thin")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HFILL = PatternFill("solid", fgColor="DCE6F1")
DB = "D:/清单计价专家N10/DATABASE/DE_SC21.DB3"
COLS = ["序号", "项目编码", "项目名称", "项目特征描述", "计量单位", "工程量", "综合单价", "合价",
        "定额号", "定额名称", "定额单位", "定额工程量", "定额单价", "定额合价"]
SEGS = [("1#厂房", "以下"), ("1#厂房", "以上"), ("2#综合楼", "以下"), ("2#综合楼", "以上"),
        ("3#门卫室", "以下"), ("3#门卫室", "以上")]
BUILD_SFX = {"1#厂房": "(1)", "2#综合楼": "(2)", "3#门卫室": "(3)"}


def is12(v):
    s = "" if v is None else str(v).strip()
    return len(s) == 12 and s.isdigit()


def parse_quota(wb, sfx):
    """总册 F.1.1/F.1.2 -> {(清单码, 名称): [定额行], 清单码: [定额行]}"""
    out = {}
    for pref in ("F.1.1", "F.1.2"):
        for sn in wb.sheetnames:
            if sn.startswith(pref) and sn.endswith(sfx):
                ws = wb[sn]
                cur = None
                for r in range(4, ws.max_row + 1):
                    c2 = "" if ws.cell(r, 2).value is None else str(ws.cell(r, 2).value).strip()
                    c3 = "" if ws.cell(r, 3).value is None else str(ws.cell(r, 3).value)
                    if is12(c2):
                        cur = (c2, c3)
                        out.setdefault(cur, [])
                    elif cur and c2 and "定额" in c3:
                        out[cur].append(dict(deb=c2, nm=c3.replace("\u3000", "").strip(),
                                             unit=ws.cell(r, 5).value, qty=ws.cell(r, 4).value,
                                             price=ws.cell(r, 6).value, amt=ws.cell(r, 7).value))
    return out


def build(src, out_dir):
    wb = openpyxl.load_workbook(src, data_only=True)
    con = sqlite3.connect("file:" + DB + "?mode=ro", uri=True)
    lib = {r[0] for r in con.execute("select debh from tj_de")}
    con.close()
    out = openpyxl.Workbook()
    out.remove(out.active)
    total_list = total_quota = 0
    sum_list = 0.0
    diffs = []
    missing = []
    for short, half in SEGS:
        qmap = parse_quota(wb, BUILD_SFX[short])
        src_name = None
        for sn in wb.sheetnames:
            if sn.startswith("导入-") and sn.endswith("-" + half) and short in sn:
                src_name = sn
        ws0 = wb[src_name]
        ws = out.create_sheet(src_name[:31])
        for c, t in enumerate(COLS, 1):
            cell = ws.cell(1, c, t)
            cell.font = Font(name=FONT, size=10, bold=True)
            cell.fill = HFILL
            cell.border = BOX
            cell.alignment = Alignment(horizontal="center")
        r = 2
        n = 0
        for rr in range(2, ws0.max_row + 1):
            if not is12(ws0.cell(rr, 2).value):
                continue
            code = str(ws0.cell(rr, 2).value).strip()
            name = ws0.cell(rr, 3).value
            n += 1
            vals = [n, code, name, ws0.cell(rr, 4).value, ws0.cell(rr, 5).value, ws0.cell(rr, 6).value,
                    ws0.cell(rr, 7).value, ws0.cell(rr, 8).value, None, None, None, None, None, None]
            for c, v in enumerate(vals, 1):
                cell = ws.cell(r, c, v)
                cell.font = Font(name=FONT, size=10)
                cell.border = BOX
            ws.cell(r, 2).number_format = "@"
            ws.cell(r, 8).number_format = "#,##0.00"
            total_list += 1
            sum_list += float(ws0.cell(rr, 8).value or 0)
            r += 1
            subs = qmap.get((code, str(name)), [])
            if not subs:
                diffs.append((short, half, code, str(name), float(ws0.cell(rr, 8).value or 0), 0.0))
            qsum = 0.0
            for k, sb in enumerate(subs, 1):
                if sb["deb"] not in lib:
                    missing.append((code, sb["deb"]))
                qvals = ["%d-%d" % (n, k), sb["deb"], sb["nm"], None, sb["unit"], None, None, None,
                         sb["deb"], sb["nm"], sb["unit"], sb["qty"], sb["price"], sb["amt"]]
                for c, v in enumerate(qvals, 1):
                    cell = ws.cell(r, c, v)
                    cell.font = Font(name=FONT, size=9)
                    cell.border = BOX
                ws.cell(r, 9).number_format = "@"
                ws.cell(r, 13).number_format = "#,##0.00"
                ws.cell(r, 14).number_format = "#,##0.00"
                qsum += float(sb["amt"] or 0)
                total_quota += 1
                r += 1
            d = round(float(ws0.cell(rr, 8).value or 0) - qsum, 2)
            if abs(d) > 1.0:
                diffs.append((short, half, code, str(name), float(ws0.cell(rr, 8).value or 0), round(qsum, 2)))
        for col, w in zip("ABCDEFGHIJKLMN", [7, 15, 34, 40, 9, 11, 11, 13, 10, 26, 9, 11, 11, 13]):
            ws.column_dimensions[col].width = w
        print("  %-22s 清单 %2d 行 | 定额 %3d 行" % (src_name, n, sum(len(qmap.get((str(ws0.cell(rr,2).value).strip(), str(ws0.cell(rr,3).value)), []))
                                                     for rr in range(2, ws0.max_row+1) if is12(ws0.cell(rr,2).value))))
    if missing:
        raise SystemExit("[FAIL][QT] 定额号不在 DE_SC21: %s" % missing[:5])
    if total_list != 163:
        raise SystemExit("[FAIL][QT] 清单行 %d != 163" % total_list)
    if abs(round(sum_list, 2) - 8102534.70) > 0.05:
        raise SystemExit("[FAIL][QT] 清单合价 %.2f != 8,102,534.70" % sum_list)
    name = "四川优邦智能科技有限公司营山厂区项目-三栋造价总册-导入版(含定额).xlsx"
    out.save(os.path.join(out_dir, name))
    print("清单行 %d | 定额行 %d | 清单合价合计 %.2f" % (total_list, total_quota, round(sum_list, 2)))
    print("合价与定额和差异 >1 元的清单行: %d 条" % len(diffs))
    for d in diffs[:15]:
        print("   %s-%s %s %s 清单 %.2f vs 定额和 %.2f" % d)
    return total_list, total_quota, sum_list


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "deliverables", "cost",
                                                  "四川优邦智能科技有限公司营山厂区项目-三栋造价总册.xlsx"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()
    build(a.src, a.out_dir)
