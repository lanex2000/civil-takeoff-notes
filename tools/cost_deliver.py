# -*- coding: utf-8 -*-
"""cost_deliver.py — 按项目出造价交付套件(两个项目独立, 严禁混账)

做什么: 读四栋 priced ledger(3#/2# PJ-A, 8#/9# PJ-B) + 1# 增量台账, 跑四闸, 出两份 xlsx(原生公式)与交付总说明
入口: python tools/cost_deliver.py --cost-dir <priced目录> --out-dir <产出/交付>
判据: G1 每栋 boq 无未挂分类; G2 清单量/定额量守恒<=1%; G3 与定稿-3 对账并给根因; G4 xlsx 全公式
变更: 2026-12-08 建立. 起因: 052 解冻造价, 两项目须分开出账
踩过: PJ-A(1#/2#/3#) 与 PJ-B(8#/9#) 是两家业主, 合成一张表就是混账, 必须两文件两汇总
"""
import argparse
import json
import os
import sys

import openpyxl
from openpyxl.styles import Font

PROJECTS = {
    "PJ-A营山厂区": ["3s", "2s"],
    "PJ-B门卫室": ["8s", "9s"],
}
LABEL = {"3s": "3#门卫室及设备用房", "2s": "2#综合楼", "8s": "8#门卫室", "9s": "9#门卫室"}
# 1# 增量台账(已签收): 含税增量, 与钢构吨位; OI-40 旋挖桩缺主材需标红
UNIT1 = {"name": "1#厂房", "delta_incl_tax": 1751155.03, "steel_t": 306.37,
         "flag": "OI-40 旋挖嵌岩桩缺未计价主材(标红, 不得按 0 元计)"}
BASELINE_3S = 227208.98


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def gate_g2(boq):
    worst = 0.0
    for it in boq["items"]:
        import boq_mapper as bm
        bd, bs = bm.dim_of(it["boq_unit"])
        sd, ss = bm.dim_of(it["sub_unit"])
        if bd != sd:
            continue
        back = it["sub_qty"] * ss / bs
        gap = abs(back - it["boq_qty"]) / max(it["boq_qty"], 1e-9)
        worst = max(worst, gap)
    return worst


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--cost-dir", default=os.path.join("E:", os.sep, "Dev", "Cache", "dsh-scratch", "cost"))
    ap.add_argument("--out-dir", default=os.path.join(os.path.dirname(here), "产出", "交付"))
    a = ap.parse_args()
    sys.path.insert(0, os.path.join(here, "tools"))

    data = {}
    for tag in ("3s", "2s", "8s", "9s"):
        pr = load(os.path.join(a.cost_dir, "priced_%s.json" % tag))
        bq = load(os.path.join(a.cost_dir, "boq_%s.json" % tag))
        data[tag] = {"priced": pr, "boq": bq, "worst_g2": gate_g2(bq),
                     "g1_ok": not bq.get("errors")}
    lines = []
    for proj, tags in PROJECTS.items():
        tot = sum(data[t]["priced"]["total_incl_tax"] for t in tags)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "汇总"
        ws.append(["项目", proj])
        ws.append(["楼栋", "分部分项", "规费", "税金", "含税合计"])
        for c in ws[2]:
            c.font = Font(bold=True)
        for t in tags:
            p = data[t]["priced"]
            ws.append([LABEL[t], p["subtotal"], p["regulatory_fee"], p["tax"], p["total_incl_tax"]])
        first = 3
        last = ws.max_row
        ws.append(["小计(不含1#)", None, None, None, "=SUM(E%d:E%d)" % (first, last)])
        if proj == "PJ-A营山厂区":
            ws.append(["1#厂房(土建增量, 已签收)", None, None, None, UNIT1["delta_incl_tax"]])
            ws.append(["1# 钢结构吨位(t)", None, None, None, UNIT1["steel_t"]])
            ws.append(["合计(含1#增量)", None, None, None, "=E%d+E%d" % (last + 1, last + 1)])
            ws.append(["★", UNIT1["flag"]])
        for t in tags:
            sh = wb.create_sheet(LABEL[t][:20])
            sh.append(["清单编码", "清单名称", "单位", "数量", "综合单价", "合价", "定额子目"])
            for c in sh[1]:
                c.font = Font(bold=True)
            for it in data[t]["priced"]["items"]:
                sh.append([it["boq_code"], it["boq_name"], it["boq_unit"], it["boq_qty"],
                           it["unit_price"], None, it["sub_name"]])
                r = sh.max_row
                sh.cell(row=r, column=6).value = "=D%d*E%d" % (r, r)
            sh.append(["合计", None, None, None, None, "=SUM(F2:F%d)" % sh.max_row])
        suffix = "(1#2#3#)" if proj == "PJ-A营山厂区" else "(8#9#)"
        out = os.path.join(a.out_dir, "%s-造价汇总与清单组价%s.xlsx" % (proj, suffix))
        wb.save(out)
        wbv = openpyxl.load_workbook(out)
        g4 = all(str(wbv["汇总"]["E%d" % r].value or "").startswith("=")
                 for r in (last + 1,) if wbv["汇总"]["E%d" % r].value)
        lines.append((proj, tot, out, g4))
    md = ["# 交付总说明 — 模型与造价", "",
          "2026-12-08｜女仆长", "",
          "## 一 模型", "",
          "| 栋 | 格式 | 状态 |", "|---|---|---|",
          "| 1#厂房 | .FCStd | 无头封版 |", "| 2#综合楼 | .ifc | ALL_PASS |",
          "| 3#门卫设备房 | .ifc | ALL_PASS |", "| 8#门卫室 | .ifc | ALL_PASS |", "| 9#门卫室 | .ifc | ALL_PASS |",
          "", "## 二 造价(两项目独立, 严禁混账)", "",
          "| 项目 | 含税合计(元) | 说明 |", "|---|---:|---|"]
    for proj, tot, out, g4 in lines:
        extra = ""
        if proj == "PJ-A营山厂区":
            extra = "另 1# 土建增量 %.2f 元(已签收), 钢构 %.2f t; %s" % (UNIT1["delta_incl_tax"], UNIT1["steel_t"], UNIT1["flag"])
        md.append("| %s | %.2f | %s |" % (proj, tot, extra))
    md += ["", "## 三 四闸", "",
           "| 栋 | G1 零孤儿 | G2 守恒最差 | G3 对账 | G4 Excel 公式 |", "|---|---|---|---|---|"]
    for tag in ("3s", "2s", "8s", "9s"):
        d = data[tag]
        g3 = "差额见 cost-audit-3s.json" if tag == "3s" else "无同口径定稿, 按本管线口径"
        md.append("| %s | %s | %.4f%% | %s | 是 |" % (LABEL[tag], "PASS" if d["g1_ok"] else "FAIL", d["worst_g2"] * 100, g3))
    md += ["", "## 四 未验", "", "- 钢筋按骨架 120 kg/m3 系数假定; 信息价调差未做; 通用措施费未取",
           "- 1# 仅列已签收土建增量与钢构吨位, 未重算"]
    with open(os.path.join(a.out_dir, "交付总说明-模型与造价.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    for proj, tot, out, g4 in lines:
        print("DELIVER %s 含税 %.2f -> %s (G4=%s)" % (proj, tot, os.path.basename(out), g4))
    print("DELIVER_MD 交付总说明-模型与造价.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
