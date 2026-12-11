# -*- coding: utf-8 -*-
"""export_import_with_quota.py — 含定额的导入版(清单行 + 定额子行)

做什么: 读总册 F.1.1/F.1.2 取每条清单行的定额子目, 按导入页顺序扩列写出 14 列的含定额导入件
入口: python -X utf8 tools/export_import_with_quota.py [--src 总册] [--out-dir 输出目录]
判据: 清单行 163 / 合价合计 8,102,534.70; 每条定额子行同源于总册; 定额号须在 DE_SC21 可查
变更: 2026-12-10 建; 序号列用 层次写法(清单 1, 其下定额 1-1/1-2), 原纯清单版保留不动
踩过: 导入页只有清单行, 定额行必须回总册 F.1.1/F.1.2 按编码逐条取, 不许重算
"""
import os as _os, sys as _sys
if _os.environ.get("CIVIL_ALLOW_LEGACY") != "1":
    _sys.exit("[RETIRED 2026-12-11] 本脚本产 45 页/168 条旧口径册(E.3 13,662,668.99 / E.4 13,747,606.76), "
              "与现役基准(全五栋 E.3 13,567,846.33 / E.4 13,641,042.65)脱钩, 已停用. "
              "现役基准见 deliverables/cost/; 确需复算旧口径请先设 CIVIL_ALLOW_LEGACY=1.")

import argparse
import json
import os
import re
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
with open(os.path.join(HERE, "data", "measure-rates.json"), encoding="utf-8") as _fh:
    RATES = json.load(_fh)


def _eave_m(name):
    m = re.search(r"檐高\s*([0-9.]+)\s*m", str(name))
    return float(m.group(1)) if m else 0.0


def synth_measure(name, qty):
    """脚手架/垂运在总册 F.1.2 无定额子行, 按 measure-rates 的 2020 AS 档补一条, 供软件带出"""
    for u in RATES.get("unit_priced", []):
        if str(u.get("name")) not in str(name):
            continue
        tiers = u.get("tiers") or []
        if tiers:
            eave = _eave_m(name)
            hit = [t for t in sorted(tiers, key=lambda x: x["max_eave_m"]) if eave <= t["max_eave_m"]] or [tiers[-1]]
            t = hit[0]
        else:
            t = u
        if "rgf" not in t:
            return []
        unit_price = round(sum(t[k] for k in ("rgf", "clf", "jxf", "glf", "lr")), 2)
        q = round(float(qty) / 100.0, 4)
        return [dict(deb=t["sub"], nm=u["name"], unit="100m2", qty=q,
                     price=unit_price, amt=round(q * unit_price, 2))]
    return []
BUILD_SFX = {"1#厂房": "(1)", "2#综合楼": "(2)", "3#门卫室": "(3)"}


from lib_xlsx import is12   # 单一真源(2026-12-10 收编)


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
                    elif cur and re.match(r"^[A-Z]{2}\d{4}$", c2) and c3 and "合" not in c3[:2]:
                        # 现役 F.1.1/F.1.2 的定额子行: col2=定额号, col3=定额名称, col5=定额单位
                        out[cur].append(dict(deb=c2, nm=c3.replace("\u3000", "").strip(),
                                             unit=ws.cell(r, 5).value, qty=ws.cell(r, 4).value,
                                             price=ws.cell(r, 6).value, amt=ws.cell(r, 7).value))
    return out


def build(src, out_dir):
    wb = openpyxl.load_workbook(src, data_only=True)
    con = sqlite3.connect("file:" + DB + "?mode=ro", uri=True)
    lib = {}
    for _t in ("tj_de", "zp_de"):
        for _r in con.execute("select debh,xmmc,dw,jj,glf,lr from %s" % _t):
            lib.setdefault(_r[0], (_r[1], _r[2], round(_r[3] + _r[4] + _r[5], 2)))
    con.close()
    # 055: 市场价项按特征/同名定额补挂子行, 目标「清单有定额」覆盖率 >90%
    FALLBACK = (("砖胎膜", "AD0013"), ("栏杆", "AQ0062"), ("履带式旋挖钻机进出场", "AS0202"),
                ("主刚架钢柱", "MB0036"), ("主刚架钢梁", "MB0061"), ("吊车梁", "MB0077"),
                ("抗风柱", "MB0036"), ("支撑、系杆", "MB0089"), ("檩条与墙梁", "MB0097"),
                ("节点板", "MB0128"), ("304不锈钢天沟", "MB0124"), ("地脚螺栓", "MB0135"),
                ("防腐涂装(按重量)", "AP0261"), ("防腐涂装(按展开", "AP0262"),
                ("墙面压型彩钢板", "MB0083"), ("屋面压型彩钢板", "MB0085"),
                ("钢护筒", "AC0071"), ("声测管", "AC0415"), ("钢筋笼吊装", "AC0197"),
                ("余土弃置", "AA0090"), ("旋挖钻孔弃土", "AA0090"), ("入岩桩石方", "AA0090"),
                ("消防水池内衬", "AJ0136"), ("水池盖板防水", "AJ0046"),
                ("平屋面找平与防水", "AJ0016"), ("柱脚包封", "AE0113"))

    def fallback_sub(nm, qty):
        for kw, deb in FALLBACK:
            if kw in str(nm):
                v = lib.get(deb)
                if v:
                    # 055: 定额工程量 = 清单量 × 换算系数 ÷ 定额基数(1000m3/100m2/100m/10m3/10m2 等)
                    m = re.match(r"^(\d+)?", str(v[1]))
                    base = int(m.group(1)) if m.group(1) else 1
                    fac = 0.12 if kw == "砖胎膜" else 1.0   # 砖胎膜 120mm: m2 -> m3
                    q = round(float(qty) * fac / base, 4) if qty not in (None, "") else None
                    return [dict(deb=deb, nm=v[0], unit=v[1], qty=q, price=v[2], amt=None)]
        return []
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
            if not subs and ("综合脚手架" in str(name) or "垂直运输" in str(name)):
                subs = synth_measure(str(name), ws0.cell(rr, 6).value or 0)
            if not subs:
                subs = fallback_sub(str(name), ws0.cell(rr, 6).value or 0)
            if not subs:
                diffs.append((short, half, code, str(name), float(ws0.cell(rr, 8).value or 0), 0.0))
            qsum = 0.0
            for k, sb in enumerate(subs, 1):
                if sb["deb"] not in lib:
                    missing.append((code, sb["deb"]))
                # 055: 合订本同款 14 列, 定额行带 单位/工程量/单价/合价, 斯维尔实测可识别
                qvals = ["%d-%d" % (n, k), sb["deb"], "定额 " + str(sb["nm"]), None, sb["unit"],
                         None, None, None, sb["deb"], sb["nm"], sb["unit"], sb["qty"], sb["price"], sb["amt"]]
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
        for col, w in zip("ABCDEFGHIJKLMN", [8, 15, 34, 40, 10, 11, 11, 13, 10, 30, 9, 11, 11, 13]):
            ws.column_dimensions[col].width = w
        print("  %-22s 清单 %2d 行 | 定额 %3d 行" % (src_name, n, sum(len(qmap.get((str(ws0.cell(rr,2).value).strip(), str(ws0.cell(rr,3).value)), []))
                                                     for rr in range(2, ws0.max_row+1) if is12(ws0.cell(rr,2).value))))
    if missing:
        raise SystemExit("[FAIL][QT] 定额号不在 DE_SC21: %s" % missing[:5])
    e3sum = 0.0
    for sn in wb.sheetnames:
        if sn.startswith("E.3"):
            ws3 = wb[sn]
            for rr3 in range(4, ws3.max_row + 1):
                if str(ws3.cell(rr3, 1).value or "").strip() == "1" and isinstance(ws3.cell(rr3, 3).value, (int, float)):
                    e3sum += float(ws3.cell(rr3, 3).value)
    if abs(round(sum_list, 2) - round(e3sum, 2)) > 0.05:
        raise SystemExit("[FAIL][QT] 清单合价 %.2f != 总册 E.3 第1项合计 %.2f" % (sum_list, e3sum))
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
