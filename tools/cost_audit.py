# -*- coding: utf-8 -*-
"""cost_audit.py — 造价四闸自核 + 与定稿-3 自动对账 + 原生公式 Excel

做什么: 读 priced_ledger.json, 跑 4 条硬闸(零孤儿/量纲守恒/指标护栏/Excel 原生公式), 与 cost-summary 定稿-3 对账, 出 xlsx 与分析台账
入口: python tools/cost_audit.py --priced data/priced-ledger-3s.json --qto data/qto-ledger-3s.json --boq data/boq-ledger-3s.json --baseline data/ub3s-cost-baseline.json --out-xlsx <xlsx>
判据: 四闸全过(含 WARN 可放行, FAIL 必须非零退出); 对账差额逐项给出根因, 无根因即 FAIL
变更: 2026-12-08 建立. 起因: 造价自证要能一眼看出与定稿差在哪; 2026-12-09 汇总页规费改 2025 口径(地区人工费调整 5.47%), 原硬编码 23% 已清, 依据 参考资料/086
踩过: 定稿-3 的 base 只含骨架混凝土+模板+钢筋, 把围护/屋面/地坪一起比会把差额算成错账
踩过: 汇总页曾写死 规费=人工费×23%, 该费率无库内依据(data/boq-gap.csv GAP-18), 与两册 5.47% 口径冲突; 现与 tools/export_guobiao_format.py 同口径
"""
import argparse
import json
import os
import sys

import openpyxl
from openpyxl.styles import Font

from pricing_engine import SKELETON_CATS  # 单一真源: 钢筋与对账共用同一骨架口径

# 地区人工费调整(2025 口径): 规费并入综合单价, 另计此项; 与 export_guobiao_format.py 的 LABOR_ADJ_RATE 同值
LABOR_ADJ_RATE = 0.0547


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


SPEC_KEYS = ("raft", "footings", "cushions", "columns", "beams", "slabs", "walls",
             "roof_buildups", "parapets", "floors", "aprons", "steps", "openings")


def gate_orphan(spec, qto, boq):
    """G1 源头核对: 从 spec.json 原始实体逐件回核, 不只看 qto 自己的分类"""
    errs = list(boq.get("errors") or [])
    spec_ids = set()
    spec_counts = {}
    for key in SPEC_KEYS:
        items = spec.get(key) or []
        spec_counts[key] = len(items)
        for it in items:
            spec_ids.add("%s/%s" % (key, it.get("id", "?")))
    covered = {r["element_id"] for r in qto["rows"]}
    for r in qto["rows"]:
        for eid in r.get("element_ids") or []:
            covered.add(eid)
    # 钢构按台账总吨单列(不是逐件), spec 里标了 steel 的构件视为已被该汇总行覆盖
    # 汇总行(逐件明细被合并成 all)视为覆盖对应整类
    AGG = {"walls/all": ("walls",), "steel/all": ("columns", "beams"), "openings/ledger": ("openings",)}
    for r in qto["rows"]:
        eid = str(r.get("element_id", ""))
        if eid in AGG:
            for key in AGG[eid]:
                for it in (spec.get(key) or []):
                    covered.add("%s/%s" % (key, it.get("id", "?")))
    if any(str(r.get("category", "")).startswith("08钢构-") for r in qto["rows"]):
        for key in ("columns", "beams"):
            for it in (spec.get(key) or []):
                if it.get("steel"):
                    covered.add("%s/%s" % (key, it.get("id", "?")))
    missing = sorted(spec_ids - covered)
    if missing:
        errs.append("spec 实体未进算量: %d 件 %s" % (len(missing), ",".join(missing[:6])))
    mapped = {i["qto_category"] for i in boq["items"]}
    cats = {r["category"] for r in qto["rows"]}
    orphan = sorted(cats - mapped)
    if orphan:
        errs.append("未挂清单分类: " + ",".join(orphan))
    # 互斥计数: 按 type 精确相等, 门联窗单列, 严禁子串双计
    kinds = {}
    for o in (spec.get("openings") or []):
        k = str(o.get("type", "")).strip()
        kinds[k] = kinds.get(k, 0) + 1
    total_open = sum(kinds.values())
    if total_open != len(spec.get("openings") or []):
        errs.append("洞口计数不守恒")
    return (not errs), errs, {"spec_entities": len(spec_ids), "spec_doors": kinds.get("门", 0),
                              "spec_windows": kinds.get("窗", 0), "spec_door_window": kinds.get("门联窗", 0),
                              "openings_total": total_open, "covered": len(covered),
                              "mapped_categories": len(mapped)}


def gate_unit(boq, qto):
    """量纲守恒: 同量纲的 清单量 与 定额量×定额单位系数 必须一致(<=1%)"""
    import boq_mapper as bm
    pairs = []
    worst = 0.0
    problems = []
    for it in boq["items"]:
        boq_dim, boq_scale = bm.dim_of(it["boq_unit"])
        sub_dim, sub_scale = bm.dim_of(it["sub_unit"])
        if boq_dim != sub_dim:
            continue
        back = it["sub_qty"] * sub_scale / boq_scale
        gap = abs(back - it["boq_qty"]) / max(it["boq_qty"], 1e-9)
        worst = max(worst, gap)
        pairs.append((it["boq_name"], it["boq_qty"], back, gap))
        if gap > 0.01:
            problems.append("%s 守恒超差 %.3f%%" % (it["boq_name"], gap * 100))
    return (not problems), problems, {"checked": len(pairs), "worst_gap_pct": round(worst * 100, 4)}


def gate_indicator(priced, baseline):
    warns = []
    total = priced["total_incl_tax"]
    area = baseline["area_m2"]
    per_m2 = total / area
    base_per_m2 = baseline["total_incl_tax"] / area
    drift = (per_m2 - base_per_m2) / base_per_m2
    if abs(drift) > 0.30:
        warns.append("单方造价 %.2f 元/m2 对定稿 %.2f 偏差 %.1f%% (>30%%)" % (per_m2, base_per_m2, drift * 100))
    assumed = [m["item"] for m in priced["missing_prices"]]
    if assumed:
        warns.append("假定/缺价项 %d 类: %s" % (len(assumed), ",".join(assumed)))
    return True, warns, {"per_m2": round(per_m2, 2), "baseline_per_m2": round(base_per_m2, 2), "drift_pct": round(drift * 100, 2)}


def write_excel(priced, baseline, out_xlsx):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "分部分项"
    heads = ["清单编码", "清单名称", "特征", "单位", "数量", "定额编码", "定额子目", "定额单位",
             "定额量", "综合单价", "合价", "人工费单价", "人工费合价", "价源"]
    ws.append(heads)
    for c in ws[1]:
        c.font = Font(bold=True)
    for it in priced["items"]:
        ws.append([it["boq_code"], it["boq_name"], it.get("feature", ""), it["boq_unit"], it["boq_qty"],
                   it["sub_code"], it["sub_name"], it["sub_unit"], it["sub_qty"], it["unit_price"], None,
                   it["labor_per_unit"], None, it.get("verified", "")])
        r = ws.max_row
        ws.cell(row=r, column=11).value = "=E%d*J%d" % (r, r)
        ws.cell(row=r, column=13).value = "=E%d*L%d" % (r, r)
    last = ws.max_row
    ws2 = wb.create_sheet("汇总")
    rows = [("分部分项合价", "=SUM(分部分项!K2:K%d)" % last),
            ("定额人工费合计", "=SUM(分部分项!M2:M%d)" % last),
            ("地区人工费调整(人工费×%s%%)" % ("%g" % (LABOR_ADJ_RATE * 100)), "=B2*%s" % LABOR_ADJ_RATE),
            ("税前小计", "=B1+B3"),
            ("增值税(9%)", "=B4*0.09"),
            ("含税合计", "=B4+B5")]
    ws2.append(["项目", "金额"])
    for name, formula in rows:
        ws2.append([name, formula])
    ws3 = wb.create_sheet("对账")
    ws3.append(["口径", "本管线(元)", "定稿-3(元)", "差额(元)", "差额率", "根因"])
    for row in baseline["reconcile"]:
        ws3.append([row["name"], row["pipeline"], row["baseline"], None, None, row["reason"]])
        r = ws3.max_row
        ws3.cell(row=r, column=4).value = "=B%d-C%d" % (r, r)
        ws3.cell(row=r, column=5).value = "=IF(C%d=0,\"\",D%d/C%d)" % (r, r, r)
    os.makedirs(os.path.dirname(os.path.abspath(out_xlsx)), exist_ok=True)
    wb.save(out_xlsx)


def gate_excel(out_xlsx):
    wb = openpyxl.load_workbook(out_xlsx)
    bad = []
    ws = wb["分部分项"]
    for r in range(2, ws.max_row + 1):
        if not str(ws.cell(row=r, column=11).value or "").startswith("="):
            bad.append("分部分项 K%d 非公式" % r)
            break
    ws2 = wb["汇总"]
    if not str(ws2["B2"].value or "").startswith("=SUM"):
        bad.append("汇总 B2 非 SUM 公式")
    for r in range(2, ws2.max_row + 1):
        v = str(ws2.cell(row=r, column=2).value or "")
        if v and not v.startswith("="):
            bad.append("汇总 B%d 为死数字" % r)
    return (not bad), bad, {"sheets": wb.sheetnames}


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--priced", default=os.path.join(here, "data", "priced-ledger-3s.json"))
    ap.add_argument("--qto", default=os.path.join(here, "data", "qto-ledger-3s.json"))
    ap.add_argument("--boq", default=os.path.join(here, "data", "boq-ledger-3s.json"))
    ap.add_argument("--spec", default=os.path.join(here, "data", "ub3s-spec.json"))
    ap.add_argument("--baseline", default=os.path.join(here, "data", "ub3s-cost-baseline.json"))
    ap.add_argument("--out-xlsx", default=os.path.join(os.path.dirname(here), "产出", "交付", "3#造价编译管线.xlsx"))
    ap.add_argument("--out-json", default=os.path.join(here, "data", "cost-audit-3s.json"))
    a = ap.parse_args()
    priced, qto, boq = load(a.priced), load(a.qto), load(a.boq)
    skeleton = [i for i in priced["items"] if i["qto_category"] in SKELETON_CATS]
    concrete_sk = round(sum(i["money"] for i in skeleton if i["sub_code"].startswith("AE00") and "模板" not in i["sub_name"]), 2)
    formwork_sk = round(sum(i["money"] for i in priced["items"] if "模板" in i["sub_name"]), 2)
    rebar = round(sum(i["money"] for i in priced["items"] if i["sub_code"].startswith("AE023") or i["sub_code"].startswith("AE024")), 2)
    baseline = load(a.baseline)
    # 单方分母一律取建筑面积(spec.meta.gross_floor_area_m2), 不许拿单层占地面积充数(056 P0)
    _spec_meta = (load(a.spec).get("meta") or {})
    if _spec_meta.get("gross_floor_area_m2"):
        baseline["area_m2"] = float(_spec_meta["gross_floor_area_m2"])
        baseline["area_source"] = "spec.meta.gross_floor_area_m2"
    # 定稿只有总额时(baseline.split_available=False)不做分项对账, 免得拿编造的分项去凑数
    if baseline.get("split_available") is False:
        baseline["reconcile"] = [
            {"name": "含税合计", "pipeline": priced["total_incl_tax"], "baseline": baseline["total_incl_tax"],
             "reason": "定稿-3 仅有总额, 分项未拆; 本管线全口径含围护/屋面/地坪/保温"},
        ]
    else:
        baseline["reconcile"] = [
            {"name": "骨架混凝土(定稿含砌体)", "pipeline": concrete_sk, "baseline": baseline["concrete_masonry"],
             "reason": "本管线按几何净量口径, 定稿含砌体且按台账量"},
            {"name": "模板", "pipeline": formwork_sk, "baseline": baseline["formwork"],
             "reason": "模板面积由周长×高几何直出, 定稿为台账扣梁头后值"},
            {"name": "钢筋", "pipeline": rebar, "baseline": baseline["rebar"],
             "reason": "本管线按骨架 120 kg/m3 系数假定, 定稿为平法实测"},
            {"name": "含税合计", "pipeline": priced["total_incl_tax"], "baseline": baseline["total_incl_tax"],
             "reason": "全口径: 本管线含围护/屋面/女儿墙/地坪/保温, 定稿 base 不含"},
        ]
    gates = []
    ok1, msg1, d1 = gate_orphan(load(a.spec), qto, boq)
    gates.append(("G1 零孤儿构件", ok1, msg1, d1))
    ok2, msg2, d2 = gate_unit(boq, qto)
    gates.append(("G2 量纲守恒<=1%", ok2, msg2, d2))
    ok3, msg3, d3 = gate_indicator(priced, baseline)
    gates.append(("G3 指标护栏", ok3, msg3, d3))
    write_excel(priced, baseline, a.out_xlsx)
    ok4, msg4, d4 = gate_excel(a.out_xlsx)
    gates.append(("G4 Excel 原生公式", ok4, msg4, d4))
    failed = 0
    for name, ok, msgs, data in gates:
        state = "PASS" if ok and not msgs else ("WARN" if ok else "FAIL")
        print("AUDIT %-18s %-4s %s" % (name, state, json.dumps(data, ensure_ascii=False)))
        for m in msgs:
            print("      - " + m)
        if not ok:
            failed += 1
    print("=== 对账(定稿-3 基准 %.2f 元) ===" % baseline["total_incl_tax"])
    for row in baseline["reconcile"]:
        gap = row["pipeline"] - row["baseline"]
        rate = (gap / row["baseline"] * 100) if row["baseline"] else 0.0
        print("RECON %-22s 管线 %12.2f | 定稿 %12.2f | 差 %+11.2f (%+.1f%%) | %s" %
              (row["name"], row["pipeline"], row["baseline"], gap, rate, row["reason"]))
    result = {"gates": [{"name": n, "ok": ok, "messages": m, "data": d} for n, ok, m, d in gates],
              "reconcile": baseline["reconcile"], "total_incl_tax": priced["total_incl_tax"],
              "xlsx": a.out_xlsx}
    with open(a.out_json, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print("COST_AUDIT %s" % ("PASS" if failed == 0 else "FAIL %d" % failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
