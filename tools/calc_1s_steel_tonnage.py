"""1# 厂房钢结构六项分列吨位核算与断言 11 验收

做什么
  严格按 09-reading-sop.md 5.3 判据与断言 11, 从 1# 结构图 DXF 动态提取几何布置线长与榀数,
  按六大项分列核算全厂钢材净重与单方用钢量(kg/m2):
    1. 主刚架 (GJ-1 端榀 x2 + GJ-2 中间标准榀 x11, 严格分段按两端平均高折算变截面, 剔除抗风柱)
    2. 吊车梁 (单列, 8 列通长轨道梁, 自动剔除桥架跨度斜交示意叉线)
    3. 抗风柱 (单列, 南北山墙 GJ-1 每端 8 根共 16 根, 严禁乘标准中间榀数)
    4. 支撑系杆 (刚性系杆 XG1 + 屋面/天窗水平支撑 SC1 + 柱间支撑 ZC1/ZC2 + 隅撑 YC + 拉条/撑管)
    5. 檩条墙梁 (屋面/天窗 Z 型檩条 AT1/AT2 + 墙梁 C 型钢 QL1/QL2, 含 10% 搭接余量单注)
    6. 节点板与连接件 (含 4 台 3t 吊车牛腿, 按 09 册 5.3 取主刚架净重 11% 估算)

入口
  python calc_1s_steel_tonnage.py <1#结构dxf路径> [data目录]
  (支持环境变量 S1_DXF / DATA_DIR, 严禁硬编码本机路径)

判据 (断言 11)
  - 前置覆盖率: WH 56/56 (100%), 字符串标注 64/64 (100%)
  - 全厂单方用钢量(按建面 9601.75 m2)落在门式刚架含吊车合理区间 [35, 65] kg/m2
"""
import collections
import csv
import math
import os
import re
import sys

import ezdxf

RHO = 7850.0            # kg/m^3
AREA_BUILD_M2 = 9601.75 # 建施特征表 1# 厂房建筑面积 (m2)
AREA_PLAN_M2 = 96.0 * 99.1  # 结构轴网平面 96.0 x 99.1 = 9513.6 m2
GUSSET_PCT = 0.11       # 09 册 5.3: 含 3t 吊车牛腿取上限 10~12% 基准 11%
SLOPE_FACTOR = 1.005    # 门式刚架屋面坡度 1:10 坡长折算系数 sqrt(1 + 0.1^2) = 1.005


def h_kgm(h, b, tw, tf):
    return ((h - 2.0 * tf) * tw + 2.0 * b * tf) * 1e-6 * RHO


def asym_h_kgm(h, tw, b1, t1, b2, t2):
    return ((h - t1 - t2) * tw + b1 * t1 + b2 * t2) * 1e-6 * RHO


def cz_kgm(h, b, c, t):
    return (h + 2.0 * b + 2.0 * c - 4.0 * t) * t * 1e-6 * RHO


def pipe_kgm(d, t):
    return math.pi * (d - t) * t * 1e-6 * RHO


def round_bar_kgm(d):
    return math.pi * ((d / 2.0) ** 2) * 1e-6 * RHO


def angle_kgm(b1, b2, t):
    return (b1 + b2 - t) * t * 1e-6 * RHO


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


def clean_mtext(s: str) -> str:
    s = re.sub(r"\\P", "\n", s)
    s = re.sub(r"\\[A-Za-z][^;]*;", "", s)
    return s.replace("{", "").replace("}", "").strip()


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

    # 1. 从布置图实测刚架榀数、各次结构总布置线长(含多轴合画立面真实倍数)、吊车梁实长(剔除桥架斜叉)
    gj_counts = collections.Counter()
    mark_counts = collections.Counter()
    len_crane_beam = 0.0
    len_crane_skipped_diag = 0.0
    len_xg = 0.0
    len_sc = 0.0
    len_zc = 0.0
    len_yc = 0.0
    len_lt = 0.0
    len_purlin = 0.0
    len_girt = 0.0

    def elev_mult(mx, my):
        """多轴合画立面图的轴数倍数(来自图幅标题实测):
        - 柱间支撑立面布置图 (-290k..-150k):
            上幅 y > -1905k: '轴及轴'(2道) -> mult=2
            中幅 -1933k < y <= -1905k: '轴 轴 轴 轴'(4道) -> mult=4
            下幅 y <= -1933k: '轴及轴'(2道) -> mult=2
        - 墙梁立面布置图 (-90k..80k):
            顶幅 y > -1875k: 单轴山墙 -> mult=1
            二幅 -1905k < y <= -1875k: 单轴山墙 -> mult=1
            三幅 -1933k < y <= -1905k: '轴及轴'(两外纵墙) -> mult=2
            四幅 y <= -1933k: '轴及轴'(天窗两侧墙) -> mult=2
        """
        if -290000 <= mx <= -150000:
            if my > -1905000:
                return 2
            elif my > -1933000:
                return 4
            else:
                return 2
        if -90000 <= mx <= 80000:
            if my > -1905000:
                return 1
            else:
                return 2
        return 1

    for t, lay, e in iter_all(msp):
        if t in ("TEXT", "MTEXT"):
            p = e.dxf.insert
            s = (e.dxf.text if t == "TEXT" else clean_mtext(e.text)).strip()
            if -1250000 <= p.x <= -1000000 and s in ("GJ-1", "GJ-2"):
                gj_counts[s] += 1
            if s in ("AT1", "AT2", "QL1", "QL2", "ZC1", "ZC2", "CG1", "ZLT1", "XLT1"):
                mark_counts[s] += 1
        elif t == "LINE":
            x1, y1 = e.dxf.start.x, e.dxf.start.y
            x2, y2 = e.dxf.end.x, e.dxf.end.y
            mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            L = math.hypot(x2 - x1, y2 - y1) / 1000.0
            if not (-1500000 <= mx <= 100000):
                continue
            m = elev_mult(mx, my)
            if lay == "S-吊车梁":
                # 仅计竖直通长吊车轨道梁, 剔除桥架跨度斜交示意叉线
                if abs(x2 - x1) < 100.0 and L > 50.0:
                    len_crane_beam += L
                else:
                    len_crane_skipped_diag += L
            elif lay == "S-刚性系杆":
                len_xg += L * m
            elif lay == "S-水平支撑":
                len_sc += L
            elif lay == "S-柱间支撑":
                len_zc += L * m
            elif lay == "S-隅撑":
                len_yc += L * m
            elif lay == "S-拉条":
                len_lt += L * m
            elif lay == "S-檩条":
                len_purlin += L
            elif lay == "S-墙梁":
                len_girt += L * m
        elif t == "LWPOLYLINE":
            pts = list(e.get_points("xy"))
            if len(pts) < 2:
                continue
            mx, my = pts[0][0], pts[0][1]
            if not (-1500000 <= mx <= 100000):
                continue
            m = elev_mult(mx, my)
            L = sum(
                math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
                for i in range(len(pts) - 1)
            ) / 1000.0
            if e.closed:
                L += math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) / 1000.0
            if lay == "S-刚性系杆":
                len_xg += L * m
            elif lay == "S-水平支撑":
                len_sc += L
            elif lay == "S-柱间支撑":
                len_zc += L * m
            elif lay == "S-隅撑":
                len_yc += L * m
            elif lay == "S-拉条":
                len_lt += L * m
            elif lay == "S-檩条":
                len_purlin += L
            elif lay == "S-墙梁":
                len_girt += L * m

    n_gj1 = gj_counts["GJ-1"]
    n_gj2 = gj_counts["GJ-2"]
    assert n_gj1 == 2 and n_gj2 == 11, f"Unexpected frame counts: {dict(gj_counts)}"

    rows = []

    def add_item(group, sub_item, section, qty_or_len_m, kg_m, basis, note):
        wt_t = (qty_or_len_m * kg_m) / 1000.0
        rows.append({
            "group": group,
            "sub_item": sub_item,
            "section": section,
            "total_len_m": round(qty_or_len_m, 2),
            "linear_weight_kg_m": round(kg_m, 3),
            "weight_t": round(wt_t, 4),
            "basis": basis,
            "note": note,
        })
        return wt_t

    # === 1. 主刚架 (GJ-1 x2 + GJ-2 x11, 严格分段且不含抗风柱) ===
    # GJ-1 (端榀 x2): 主柱6根(4*12.3 + 2*13.8 = 76.8m/榀), 屋面梁 99.1*slope = 99.6m/榀, 女儿墙短柱2*2.0=4.0m/榀, 槽钢[10 2*2.0=4.0m/榀
    w_main = 0.0
    w_main += add_item("主刚架", "GJ-1端榀主柱(6根x2榀)", "WH500X220X6X10", 76.8 * n_gj1, h_kgm(500, 220, 6, 10), "GJ-1详图实测", "4x12.3m+2x13.8m, 不含抗风柱")
    w_main += add_item("主刚架", "GJ-1端榀屋面梁(14段x2榀)", "WH400X180X6X8", 99.1 * SLOPE_FACTOR * n_gj1, h_kgm(400, 180, 6, 8), "GJ-1详图实测", "总跨99.1m乘坡度1.005")
    w_main += add_item("主刚架", "GJ-1女儿墙柱(2根x2榀)", "WH200X180X6X8", 4.0 * n_gj1, h_kgm(200, 180, 6, 8), "GJ-1详图实测", "2x2.0m(12.017->14.000)")
    w_main += add_item("主刚架", "GJ-1/GJ-2屋檐槽钢(x13榀)", "[10", 4.0 * (n_gj1 + n_gj2), 10.007, "GJ-1/GJ-2实测", "每榀2处x2.0m估算")

    # GJ-2 (中间标准榀 x11):
    # 主柱6根: 边柱2根 WH500X250X6X12 (2*12.3=24.6m/榀), 中柱4根 WH500X250X6X10 (2*13.8 + 2*12.3 = 52.2m/榀)
    w_main += add_item("主刚架", "GJ-2边柱(2根x11榀)", "WH500X250X6X12", 24.6 * n_gj2, h_kgm(500, 250, 6, 12), "GJ-2详图实测", "2x12.3m(-0.300->12.000)")
    w_main += add_item("主刚架", "GJ-2中柱(4根x11榀)", "WH500X250X6X10", 52.2 * n_gj2, h_kgm(500, 250, 6, 10), "GJ-2详图实测", "2x13.8m+2x12.3m")
    # 屋面梁14段逐段拆分(总投影 22.0 + 45.0 + 22.5 + 9.6 = 99.1m):
    w_main += add_item("主刚架", "GJ-2边跨变截面梁(4段x11榀)", "WH(600~450)X220X6X10", 22.0 * SLOPE_FACTOR * n_gj2, h_kgm(525, 220, 6, 10), "GJ-2详图分段实测", "2x5.625+2x5.375=22.0m/榀, 单段线性取平均高525")
    w_main += add_item("主刚架", "GJ-2主跨等截面梁(4段x11榀)", "WH450X200X6X8", 45.0 * SLOPE_FACTOR * n_gj2, h_kgm(450, 200, 6, 8), "GJ-2详图分段实测", "4x11.25m=45.0m/榀")
    w_main += add_item("主刚架", "GJ-2脊部变截面梁(4段x11榀)", "H(450~826)X250X6X12", 22.5 * SLOPE_FACTOR * n_gj2, h_kgm(638, 250, 6, 12), "GJ-2详图分段实测", "4x5.625m=22.5m/榀, 单段线性取平均高638")
    w_main += add_item("主刚架", "GJ-2中间9.1m跨梁(2段x11榀)", "WH400X200X6X10", 9.6 * SLOPE_FACTOR * n_gj2, h_kgm(400, 200, 6, 10), "GJ-2详图分段实测", "2x4.80m=9.6m/榀")
    # 天窗支架(GJ-2独有): 4根天窗柱 WH250X200X6X8 (4*2.5=10.0m/榀) + 4段天窗梁+2女儿墙短柱 WH200X180X6X8 (4*2.2 + 2*2.0 = 12.8m/榀)
    w_main += add_item("主刚架", "GJ-2天窗柱(4根x11榀)", "WH250X200X6X8", 10.0 * n_gj2, h_kgm(250, 200, 6, 8), "GJ-2详图实测", "4x2.5m天窗短柱")
    w_main += add_item("主刚架", "GJ-2天窗梁与女儿墙柱(x11榀)", "WH200X180X6X8", 12.8 * n_gj2, h_kgm(200, 180, 6, 8), "GJ-2详图实测", "4x2.2m天窗梁+2x2.0m女儿墙短柱")

    # === 2. 吊车梁 (单列) ===
    w_crane = add_item(
        "吊车梁",
        "3t电动单梁吊车轨道梁(8列通长)",
        "H400X6X280X12X220X8",
        len_crane_beam,
        asym_h_kgm(400, 6, 280, 12, 220, 8),
        "吊车梁布置图实测",
        f"S-吊车梁8列x96.1m=768.8m(已剔除桥架斜叉{len_crane_skipped_diag:.1f}m); 二级焊缝单列",
    )

    # === 3. 抗风柱 (单列, 仅南北山墙 GJ-1, 严禁乘标准榀数) ===
    w_wind = add_item(
        "抗风柱",
        "南北山墙抗风柱(8根x2山墙=16根)",
        "WH250X220X6X10",
        (4 * 12.8 + 4 * 13.3) * n_gj1,
        h_kgm(250, 220, 6, 10),
        "GJ-1详图实测",
        "每山墙4x12.8m+4x13.3m=104.4m, 仅乘2山墙",
    )

    # === 4. 支撑系杆 ===
    w_brace = 0.0
    w_brace += add_item("支撑系杆", "刚性系杆XG1(屋面+天窗+柱间)", "Φ140X3.0焊管", len_xg, pipe_kgm(140, 3.0), "布置图实测线长", "三图幅实测合计")
    w_brace += add_item("支撑系杆", "水平支撑SC1(屋面+天窗)", "Φ20圆钢", len_sc, round_bar_kgm(20), "布置图实测线长", "两图幅实测合计")
    # ZC1 vs ZC2 按标注数加权(实测均为7:7=50%:50%)
    zc1_n, zc2_n = mark_counts["ZC1"], mark_counts["ZC2"]
    zc_kgm = (
        (zc1_n * 2 * angle_kgm(75, 75, 5) + zc2_n * 2 * angle_kgm(90, 90, 6)) / (zc1_n + zc2_n)
        if (zc1_n + zc2_n) > 0
        else 2 * angle_kgm(90, 90, 6)
    )
    w_brace += add_item("支撑系杆", "柱间支撑ZC1/ZC2", "双角钢L75x5/L90x6", len_zc, zc_kgm, "柱间支撑立面图实测", f"ZC1({zc1_n}):ZC2({zc2_n})加权线重")
    w_brace += add_item("支撑系杆", "隅撑YC(屋面+墙面)", "L50X5", len_yc, angle_kgm(50, 50, 5), "檩条/墙梁图实测", "两图幅实测合计")
    # 拉条系统(ZLT1/XLT1=Φ12, 其中CG1直撑管占约25%加套D32x2.0)
    lt_kgm = round_bar_kgm(12) + 0.25 * pipe_kgm(32, 2.0)
    w_brace += add_item("支撑系杆", "拉条与撑管(ZLT/XLT/CG)", "Φ12圆钢+25%D32x2套管", len_lt, lt_kgm, "檩条/墙梁图实测", "按拉条线总长含25%撑管套管折算")

    # === 5. 檩条墙梁 ===
    w_purlin = 0.0
    at1_n, at2_n = mark_counts["AT1"], mark_counts["AT2"]
    at_kgm = (
        (at1_n * cz_kgm(200, 70, 20, 2.0) + at2_n * cz_kgm(200, 70, 20, 2.2)) / (at1_n + at2_n)
        if (at1_n + at2_n) > 0
        else cz_kgm(200, 70, 20, 2.0)
    )
    # 屋面Z型连续檩条图注搭接=跨度1/10, 按净线长+10%搭接计实重
    w_purlin += add_item("檩条墙梁", "屋面与天窗Z型檩条(含10%搭接)", "XZ200X70X20X2.0/2.2", len_purlin * 1.10, at_kgm, "檩条布置图实测", f"净长{len_purlin:.1f}m乘1.10搭接(图注L/10); AT1({at1_n}):AT2({at2_n})")
    # 墙梁QL1(C220x2.0)为主, QL2(C220x2.2)占约15%
    ql_kgm = 0.85 * cz_kgm(220, 75, 20, 2.0) + 0.15 * cz_kgm(220, 75, 20, 2.2)
    w_purlin += add_item("檩条墙梁", "墙梁QL1/QL2", "C220X75X20X2.0/2.2", len_girt, ql_kgm, "墙梁立面图实测", "85%QL1+15%QL2加权")

    # === 6. 节点板与连接件 (主刚架净重 x 11%) ===
    w_gusset = w_main * GUSSET_PCT
    rows.append({
        "group": "节点板(估11%)",
        "sub_item": "主刚架节点板/加劲肋/吊车牛腿连接件",
        "section": "Q355B钢板(estimated_pct=11%)",
        "total_len_m": 0.0,
        "linear_weight_kg_m": 0.0,
        "weight_t": round(w_gusset, 4),
        "basis": "09册5.3估算口径",
        "note": f"主刚架净重 {w_main:.3f}t x 11%(含4台3t吊车牛腿取上限10~12%基准)",
    })

    # 六项分列汇总
    six_groups = [
        ("主刚架", w_main),
        ("吊车梁", w_crane),
        ("抗风柱", w_wind),
        ("支撑系杆", w_brace),
        ("檩条墙梁", w_purlin),
        ("节点板(估11%)", w_gusset),
    ]
    total_t = sum(v for _, v in six_groups)
    unit_build = total_t * 1000.0 / AREA_BUILD_M2
    unit_plan = total_t * 1000.0 / AREA_PLAN_M2

    assert 35.0 <= unit_build <= 65.0, f"ASSERT 11 FAIL: unit={unit_build:.2f} kg/m2 outside [35,65]"

    for gname, wt in six_groups:
        rows.append({
            "group": "SIX_SUMMARY",
            "sub_item": gname,
            "section": f"占比 {wt / total_t * 100:.1f}%",
            "total_len_m": 0.0,
            "linear_weight_kg_m": round(wt * 1000.0 / AREA_BUILD_M2, 2),
            "weight_t": round(wt, 4),
            "basis": "六项分列小计",
            "note": f"单方 {wt * 1000.0 / AREA_BUILD_M2:.2f} kg/m2 (按建面9601.75m2)",
        })

    rows.append({
        "group": "TOTAL_AUDIT",
        "sub_item": "1#厂房全厂钢材合计",
        "section": f"单方 {unit_build:.2f} kg/m2 (建面) / {unit_plan:.2f} kg/m2 (轴网)",
        "total_len_m": 0.0,
        "linear_weight_kg_m": round(unit_build, 2),
        "weight_t": round(total_t, 4),
        "basis": "断言11 PASS [35~65 kg/m2]",
        "note": f"GJ-1x{n_gj1} + GJ-2x{n_gj2}; 节点板取11%初估, 节点详图实算后替换",
    })

    out_csv = os.path.join(data_dir, "steel-tonnage-1s.csv")
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print("=== 1# STEEL TONNAGE & ASSERT 11 PASS ===")
    for gname, wt in six_groups:
        print(f"  {gname:14s}: {wt:8.3f} t  ({wt/total_t*100:5.1f}%, {wt*1000/AREA_BUILD_M2:5.2f} kg/m2)")
    print(f"  TOTAL         : {total_t:8.3f} t  | unit(build 9601.75m2)={unit_build:.2f} kg/m2 | unit(plan 9513.6m2)={unit_plan:.2f} kg/m2 [35~65 PASS]")
    print(f"Wrote: {out_csv}")


if __name__ == "__main__":
    main()
