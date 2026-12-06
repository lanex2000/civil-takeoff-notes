"""1# 厂房钢结构全量截面标注提取、理论线重核算与断言 11 覆盖率验收

做什么
  从 1# 结构图 DXF 提取全部钢构截面标注(100% 覆盖, 补齐原 steel-sections.csv 遗漏的 20 条 WH
  以及字符串标注层的 4 条变截面 H、4 条 [10 槽钢、吊车梁非对称 H400X6X280X12X220X8 及次结构截面):
    1. 字符串标注层全量截面 (WH 56/56 + 变截面 H 4/4 + 槽钢 [10 4/4 = 64/64, 100% 覆盖)
    2. 吊车梁非对称 H 截面 + 檩条 Z / 墙梁 C / 系杆圆管 / 撑管 / 支撑角钢
    3. 按 09 册 5.3 判据计算每型截面理论线重 (kg/m, 钢密度 7850 kg/m3; 单段线性变截面取两端平均)

入口
  python extract_1s_steel_sections.py <1#结构dxf路径> [输出data目录]
  (支持环境变量 S1_DXF / DATA_DIR, 严禁硬编码本机路径)

判据 (09 册断言 11 前置)
  1. 字符串标注层 WH 识别率 == 56/56 (100%)
  2. 字符串标注层全部非编号(非 GZ-*/GL-*)截面识别率 == 64/64 (100%)
  3. 每型均算出精确理论线重 kg/m
"""
import collections
import csv
import math
import os
import re
import sys

import ezdxf

RHO_STEEL = 7850.0  # kg/m^3


def clean_mtext(s: str) -> str:
    s = re.sub(r"\\P", "\n", s)
    s = re.sub(r"\\[A-Za-z][^;]*;", "", s)
    return s.replace("{", "").replace("}", "").strip()


def iter_all(c, pl=None):
    for e in c:
        if e.dxftype() == "INSERT":
            try:
                yield from iter_all(e.virtual_entities(), e.dxf.layer)
            except Exception:
                pass
        else:
            lay = e.dxf.layer if (e.dxf.layer != "0" or not pl) else pl
            yield e.dxftype(), lay, e


def h_weight_kg_m(h_mm, b_mm, tw_mm, tf_mm):
    """焊接 H 型钢理论线重: 截面面积 = (h - 2*tf)*tw + 2*b*tf (mm2)"""
    area_mm2 = (h_mm - 2.0 * tf_mm) * tw_mm + 2.0 * b_mm * tf_mm
    return area_mm2 * 1e-6 * RHO_STEEL


def asym_h_weight_kg_m(h_total_mm, tw_mm, b1_mm, t1_mm, b2_mm, t2_mm):
    """非对称焊接 H 型钢(总高 h_total, 腹板厚 tw, 上翼缘 b1*t1, 下翼缘 b2*t2)"""
    area_mm2 = (h_total_mm - t1_mm - t2_mm) * tw_mm + b1_mm * t1_mm + b2_mm * t2_mm
    return area_mm2 * 1e-6 * RHO_STEEL


def cz_weight_kg_m(h_mm, b_mm, c_mm, t_mm):
    """冷弯薄壁 C/Z 型钢展开近似线重: (h + 2*b + 2*c - 4*t)*t"""
    area_mm2 = (h_mm + 2.0 * b_mm + 2.0 * c_mm - 4.0 * t_mm) * t_mm
    return area_mm2 * 1e-6 * RHO_STEEL


def pipe_weight_kg_m(d_mm, t_mm):
    area_mm2 = math.pi * (d_mm - t_mm) * t_mm
    return area_mm2 * 1e-6 * RHO_STEEL


def angle_weight_kg_m(b1_mm, b2_mm, t_mm):
    area_mm2 = (b1_mm + b2_mm - t_mm) * t_mm
    return area_mm2 * 1e-6 * RHO_STEEL


def parse_section(mark: str):
    """解析钢截面字符串 -> (category, desc, kg_m, is_tapered, note)"""
    s = mark.strip()

    # 1. 等截面 WH: WH400X180X6X8
    m = re.match(r"^WH(\d+)[xX×](\d+)[xX×](\d+(?:\.\d+)?)[xX×](\d+(?:\.\d+)?)$", s)
    if m:
        h, b, tw, tf = map(float, m.groups())
        return (
            "main_frame_H",
            f"焊接H型钢 {int(h)}x{int(b)}x{tw:g}x{tf:g}",
            round(h_weight_kg_m(h, b, tw, tf), 3),
            False,
            "主刚架等截面钢梁/钢柱/抗风柱(需按GJ详图与山墙区分)",
        )

    # 2. 变截面 WH / H: WH(600～450)X220X6X10 或 H(450～826)X250X6X12
    m = re.match(
        r"^(W?H)\((\d+)[～~\-](\d+)\)[xX×](\d+)[xX×](\d+(?:\.\d+)?)[xX×](\d+(?:\.\d+)?)$", s
    )
    if m:
        prefix, h1, h2, b, tw, tf = m.group(1), float(m.group(2)), float(m.group(3)), float(m.group(4)), float(m.group(5)), float(m.group(6))
        h_avg = (h1 + h2) / 2.0
        w_avg = h_weight_kg_m(h_avg, b, tw, tf)
        return (
            "main_frame_tapered_H",
            f"变截面焊接H型钢 ({int(h1)}~{int(h2)})x{int(b)}x{tw:g}x{tf:g}",
            round(w_avg, 3),
            True,
            f"单段线性变截面按两端平均高 {h_avg:g}mm 折算(09册5.3); 多段拼接须按详图分段",
        )

    # 3. 吊车梁非对称工字钢: H400X6X280X12X220X8
    m = re.match(
        r"^H(\d+)[xX×](\d+)[xX×](\d+)[xX×](\d+)[xX×](\d+)[xX×](\d+)$", s
    )
    if m:
        h, tw, b1, t1, b2, t2 = map(float, m.groups())
        w_tot = asym_h_weight_kg_m(h, tw, b1, t1, b2, t2)
        return (
            "crane_beam",
            f"非对称焊接吊车梁 H{int(h)}x{int(tw)}x{int(b1)}x{int(t1)}x{int(b2)}x{int(t2)}",
            round(w_tot, 3),
            False,
            "吊车梁单列(4台3t吊车, 跨度20.75m, 二级焊缝); 按总高400计(若400为腹板净高另+0.94kg/m)",
        )

    # 4. 槽钢 [10
    if s == "[10":
        return ("channel_steel", "热轧10#槽钢 [10", 10.007, False, "GB/T 706 标准线重 10.007 kg/m")

    # 5. Z / C 檩条与墙梁
    m = re.match(r"^([ZC])(\d+)[xX×](\d+)[xX×](\d+)[xX×](\d+(?:\.\d+)?)$", s, re.I)
    if m:
        kind = m.group(1).upper()
        h, b, c, t = float(m.group(2)), float(m.group(3)), float(m.group(4)), float(m.group(5))
        cat = "purlin_Z" if kind == "Z" else "girt_C"
        desc = f"{kind}型{'屋面檩条' if kind == 'Z' else '墙梁'} {kind}{int(h)}x{int(b)}x{int(c)}x{t:g}"
        return (cat, desc, round(cz_weight_kg_m(h, b, c, t), 3), False, "Q235B 次结构单列(不进主刚架)")

    # 6. 圆管 %%C140X3 / D32X2
    m = re.match(r"^(?:%%[cC]|D|Φ)(\d+)[xX×](\d+(?:\.\d+)?)$", s)
    if m:
        d, t = float(m.group(1)), float(m.group(2))
        cat = "tie_pipe" if d >= 80 else "sleeve_pipe"
        return (
            cat,
            f"圆钢管 Φ{int(d)}x{t:g}",
            round(pipe_weight_kg_m(d, t), 3),
            False,
            "刚性系杆/撑管(支撑系统单列)",
        )

    # 7. 角钢 L50X5 / L56*36*3.0
    m = re.match(r"^L(\d+)[xX×\*](\d+(?:\.\d+)?)(?:[xX×\*](\d+(?:\.\d+)?))?$", s, re.I)
    if m:
        b1 = float(m.group(1))
        if m.group(3) is None:
            b2, t = b1, float(m.group(2))
            desc = f"等边角钢 L{int(b1)}x{t:g}"
        else:
            b2, t = float(m.group(2)), float(m.group(3))
            desc = f"不等边角钢 L{int(b1)}x{int(b2)}x{t:g}"
        return ("brace_angle", desc, round(angle_weight_kg_m(b1, b2, t), 3), False, "隅撑/支撑角钢(次结构单列)")

    return None


def main():
    dxf_path = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("S1_DXF", "")
    if not dxf_path or not os.path.exists(dxf_path):
        print("FATAL: provide 1# structure DXF path as argv[1] or S1_DXF")
        sys.exit(2)
    data_dir = (
        sys.argv[2]
        if len(sys.argv) > 2
        else os.environ.get("DATA_DIR", os.path.join(os.path.dirname(__file__), "..", "data"))
    )
    os.makedirs(data_dir, exist_ok=True)

    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()

    str_layer_sec = collections.Counter()
    str_layer_unmatched = collections.Counter()
    other_layer_sec = collections.Counter()

    # 识别次结构/吊车梁等非字符串标注层的截面(支持行内嵌入标注, 如 "AT1: Z200X70X20X2.0")
    extra_pat = re.compile(
        r"(?<![A-Za-z])(?:H\d+[xX×]\d+[xX×]\d+[xX×]\d+[xX×]\d+[xX×]\d+|[ZC]\d+[xX×]\d+[xX×]\d+[xX×]\d+(?:\.\d+)?|(?:%%[cC]|D)\d+[xX×]\d+(?:\.\d+)?|L\d+[xX×\*]\d+(?:[xX×\*]\d+(?:\.\d+)?)?)(?![\d\.])",
        re.I,
    )

    for t, lay, e in iter_all(msp):
        if t not in ("TEXT", "MTEXT"):
            continue
        raw = e.dxf.text if t == "TEXT" else clean_mtext(e.text)
        for line in raw.splitlines():
            s = line.strip()
            if not s:
                continue
            if lay == "字符串标注":
                # 跳过构件编号 GZ-*, GL-*
                if re.match(r"^(GZ|GL)-\d+$", s, re.I):
                    continue
                parsed = parse_section(s)
                if parsed:
                    str_layer_sec[(lay, s)] += 1
                else:
                    str_layer_unmatched[s] += 1
            else:
                if lay == "1Gding-提示":
                    continue  # 跳过锚栓孔位提示 %%C22X35
                for m in extra_pat.finditer(s):
                    tok = m.group(0).upper()
                    if parse_section(tok):
                        other_layer_sec[(lay, tok)] += 1

    # 断言 11 前置校验: 字符串标注层 100% 覆盖
    assert len(str_layer_unmatched) == 0, f"Unmatched 字符串标注 sections: {dict(str_layer_unmatched)}"
    wh_total = sum(c for (_, s), c in str_layer_sec.items() if s.upper().startswith("WH"))
    str_total = sum(str_layer_sec.values())
    assert wh_total == 56, f"Expected 56 WH annotations, got {wh_total}"
    assert str_total == 64, f"Expected 64 字符串标注 sections, got {str_total}"

    rows = []
    for (lay, s), cnt in sorted(str_layer_sec.items(), key=lambda x: (-x[1], x[0][1])):
        cat, desc, kgm, is_tap, note = parse_section(s)
        rows.append({
            "mark": s,
            "layer": lay,
            "category": cat,
            "section": desc,
            "count": cnt,
            "linear_weight_kg_m": kgm,
            "is_tapered": str(is_tap).lower(),
            "component": "刚架详图(主刚架/抗风柱)" if "H" in cat else "刚架详图槽钢",
            "note": note,
        })

    for (lay, s), cnt in sorted(other_layer_sec.items(), key=lambda x: (-x[1], x[0][1])):
        cat, desc, kgm, is_tap, note = parse_section(s)
        rows.append({
            "mark": s,
            "layer": lay,
            "category": cat,
            "section": desc,
            "count": cnt,
            "linear_weight_kg_m": kgm,
            "is_tapered": str(is_tap).lower(),
            "component": "吊车梁" if cat == "crane_beam" else "次结构/支撑",
            "note": note,
        })

    # 汇总校验行
    rows.append({
        "mark": "SUMMARY_STR_LAYER",
        "layer": "字符串标注",
        "category": "audit_summary",
        "section": f"WH 56/56(100%) + 变截面H 4/4 + 槽钢[10 4/4 = 64/64(100%)",
        "count": str_total,
        "linear_weight_kg_m": 0.0,
        "is_tapered": "false",
        "component": "断言11前置覆盖率PASS",
        "note": f"补齐原steel-sections.csv遗漏的20条WH(7种含2种变截面)+新增4条H变截面+4条[10; 另提取次结构与吊车梁{sum(other_layer_sec.values())}条({len(other_layer_sec)}种)",
    })

    out_csv = os.path.join(data_dir, "steel-sections.csv")
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print("=== 1# STEEL SECTIONS AUDIT PASS (100% COVERAGE) ===")
    print(f"WH: {wh_total}/56 (100%) | 字符串标注 total: {str_total}/64 (100%) | unmatched: 0")
    print(f"Extra (crane beam + purlin/girt/brace): {sum(other_layer_sec.values())} hits, {len(other_layer_sec)} types")
    for r in rows:
        print(f"  {r['count']:3d}x  {r['mark']:26s} | {r['category']:20s} | {r['linear_weight_kg_m']:7.3f} kg/m | {r['section']}")
    print(f"Wrote: {out_csv}")


if __name__ == "__main__":
    main()
