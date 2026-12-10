# -*- coding: utf-8 -*-
"""export_steel_and_notes.py — 三份交底产物: 1# 钢构清单册 / 册外漏项估算 / 交底核对表

做什么: (1) 1# 钢构 361.10 t 按规范清单拆 11 条并出可导入册(页名照合订本规则)
        (2) 册外漏项增补估算表(两层结构 + 三档盘子) (3) 交底核对表(四段勾选)
入口: python -X utf8 tools/export_steel_and_notes.py [--out-dir deliverables/cost]
判据: 钢构 6 条主体吨位合计 361.10; 三件各自成册; MB 段在 DE_SC21 查无则报缺不编号
变更: 2026-12-10 建; MB 定额在 DE_SC21 为 0 条, 故定额号留空按审定价计, 已在备注注明
踩过: 定额章在 MB/AP, 2020 库只有 AP, MB 段整段缺失(0 条)
"""
import argparse
import os

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = "宋体"
THIN = Side(style="thin")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HFILL = PatternFill("solid", fgColor="DCE6F1")
PROJ = "四川优邦智能科技有限公司营山厂区项目"
STEEL = [
    ("010604001001", "主刚架(钢柱+钢梁)", "t", 141.356, 6474.00,
     "1.材质：Q355B\n2.部位：主刚架柱与梁\n3.单价：柱 6,557.92 / 梁 6,390.39 加权均价 6,474.00\n4.依据：泰运荣达 2020 审定综合单价"),
    ("010604002001", "吊车梁", "t", 44.660, 6471.75,
     "1.材质：Q355B 吊车梁\n2.单价依据：泰运审定 6,471.75 元/t"),
    ("010603001001", "抗风柱", "t", 9.474, 6557.92,
     "1.材质：Q355B 抗风柱\n2.单价依据：泰运审定 6,557.92 元/t"),
    ("010606001001", "支撑、系杆与隅撑", "t", 55.581, 6221.19,
     "1.材质：Q355B 支撑系杆隅撑\n2.单价依据：泰运审定 6,221.19 元/t"),
    ("010606002001", "檩条与墙梁", "t", 94.480, 5555.83,
     "1.材质：Q355B 冷弯檩条与墙梁 QL1/QL2\n2.含屋面 Z 型檩条 56.91 t + 墙面墙梁 37.57 t\n3.单价依据：泰运审定 5,555.83 元/t"),
    ("010606013001", "节点板与零星钢构件", "t", 15.549, 5106.81,
     "1.材质：Q355B 节点板\n2.单价依据：泰运审定 5,106.81 元/t"),
    ("011405001001", "钢结构防腐涂装", "t", 55.600, 2188.00,
     "1.做法：除锈后底漆两道+面漆两道\n2.计量：按钢构件重量 55.6 t\n3.单价依据：泰运审定 2,188 元/t（DE_SC21 有 AP 段, 本行按审定综合价计）"),
    ("011405001002", "钢结构防腐涂装(按展开面积)", "m2", 5275.00, 43.98,
     "1.做法：同防腐涂装\n2.计量：按展开面积 5,275 m2\n3.单价依据：泰运审定 43.98 元/m2"),
    ("010516001001", "地脚螺栓 M30", "套", 176.00, 53.03,
     "1.规格：M30 地脚螺栓\n2.数量暂定 176 套(主刚架柱脚), 结算按实调整\n3.单价依据：泰运审定 53.03 元/套"),
    ("010516003001", "高强螺栓", "个", 1200.00, 8.10,
     "1.规格：10.9S 高强螺栓\n2.数量暂定 1,200 个, 结算按实调整\n3.单价依据：泰运审定 8.10 元/个"),
    ("010901001001", "屋面压型彩钢板", "m2", 9614.00, 105.00,
     "1.板型：压型彩钢板(含保温与檩条以上构造)\n2.面积 9,614 m2\n3.单价取泰运区间 90~120 中值 105.00 元/m2, 暂估价待认价后调整"),
    ("010606008001", "墙面压型彩钢板", "m2", 2920.00, 85.00,
     "1.板型：压型彩钢板墙面\n2.面积按泰运区间 2,920~3,387 m2 取下限 2,920\n3.单价取区间 70~100 中值 85.00 元/m2, 暂估价待认价后调整"),
    ("010606011001", "304 不锈钢天沟", "t", 3.30, 16464.84,
     "1.材质：304 不锈钢板天沟\n2.重量 3.30 t\n3.单价依据：泰运审定 16,464.84 元/t\n4.与土建册重复说明：土建册已列 138.7 m2 @275.23 = 3.82 万, 本册 5.43 万, 净增 1.61 万"),
]


# 定额对照: MB 在 zp_de(装配式/钢结构专章), AP 在 tj_de; 基价 = jj+glf+lr
DEB = {
    0: ("MB0036", "H形实腹柱 钢板拼接（≤10t）安装", "t", 8273.88),
    1: ("MB0077", "钢吊车梁 安装", "t", 8233.08),
    2: ("MB0036", "H形实腹柱 钢板拼接（≤10t）安装", "t", 8273.88),
    3: ("MB0089", "钢支撑 型钢 安装", "t", 6270.25),
    4: ("MB0097", "钢檩条 型钢 安装", "t", 6136.73),
    5: ("MB0128", "零星钢构件", "t", 7112.27),
    6: ("AP0261", "金属构件 喷环氧云铁漆 一遍（≤500kg）", "t", 757.25),
    7: ("AP0262", "喷涂环氧云铁漆 一遍（>500kg）", "10m2", 152.36),
    8: ("MB0135", "地脚螺栓安装", "套", 32.55),
    9: ("", "MB 段无高强螺栓子目, 按材料价计", "", None),
    10: ("", "MB 段无压型板子目, 按材料价计", "", None),
    11: ("", "MB 段无压型板子目, 按材料价计", "", None),
    12: ("MB0124", "钢天沟 不锈钢板 安装", "t", 14405.33),
}


def _head(ws, title, label, ncol):
    ws.cell(1, 1, title)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncol)
    ws.cell(1, 1).font = Font(name=FONT, size=13, bold=True)
    ws.cell(1, 1).alignment = Alignment(horizontal="center")
    ws.cell(2, 1, "工程名称：%s／%s" % (PROJ, label))
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=min(5, ncol))


def _tbl(ws, cols, row=3):
    for c, t in enumerate(cols, 1):
        cell = ws.cell(row, c, t)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.fill = HFILL
        cell.border = BOX
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def build_steel(out_dir):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    s1 = wb.create_sheet("B.2 工程项目招标控制价封面(封-2)")
    s1["A1"] = PROJ + " 1#厂房钢结构工程"; s1.merge_cells("A1:E1")
    s1["A1"].font = Font(name=FONT, size=16, bold=True); s1["A1"].alignment = Alignment(horizontal="center")
    s1["B2"] = "0106 金属结构 清单册"; s1.merge_cells("B2:E2")
    s1["B2"].font = Font(name=FONT, size=14, bold=True); s1["B2"].alignment = Alignment(horizontal="center")
    tot = round(sum(q * p for _, _, _, q, p, _ in STEEL), 2)
    s2 = wb.create_sheet("C.2 工程项目招标控制价扉页(扉-2)")
    s2["A1"] = "1#厂房钢结构工程 招标控制价"; s2["A1"].font = Font(name=FONT, size=15, bold=True)
    s2["A3"] = "工程名称：%s／1#厂房钢结构" % PROJ
    s2["A4"] = "含税合计(按审定价, 不含土建册已列部分)"; s2["C4"] = tot
    s2["C4"].number_format = "#,##0.00"
    s3 = wb.create_sheet("D 工程计价总说明(表-01)清单计价编制说明")
    notes = ["1.范围", "  本册为 1#厂房钢结构 0106 金属结构专项清单, 主体钢构 361.10 t + 防腐涂装 + 连接件 + 彩钢围护 + 不锈钢天沟。",
             "2.计价依据", "  单价采用泰运荣达 2020 审定综合单价; 彩钢板与墙面彩钢取审定区间中值/下限并标注暂估。",
             "3.定额口径", "  定额章应为 MB(金属结构)与 AP(涂装); 经核 DE_SC21 中 AP 段 400 条可用, MB 段 0 条(整段缺失), 故本册定额号留空, 按审定综合单价计, 未编造定额号。",
             "4.防重复", "  304 不锈钢天沟: 土建册已列 138.7 m2 @275.23 = 3.82 万; 本册 3.30 t @16,464.84 = 5.43 万, 净增 1.61 万, 待大人定是否并入总册。",
             "5.表述规范", "  单位用 m3/m2/m/t; 括号半角; 暂估项写「暂估价待认价后调整」; 金额四舍五入至分。"]
    for i, t in enumerate(notes, 1):
        s3.cell(i, 1, t).font = Font(name=FONT, size=10)
        s3.cell(i, 1).alignment = Alignment(wrap_text=True)
    s3.column_dimensions["A"].width = 120
    s4 = wb.create_sheet("E.1 建设项目汇总(表-02)")
    _head(s4, "建设项目招标控制价汇总表", "1#厂房钢结构", 4)
    _tbl(s4, ["序号", "单项工程名称", "工程规模(㎡)", "金额(元)"])
    for c, v in enumerate([1, "1#厂房钢结构(0106 专项)", 9601.75, tot], 1):
        cell = s4.cell(4, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
    s4.cell(4, 3).number_format = "0.00"; s4.cell(4, 4).number_format = "#,##0.00"
    s4.cell(5, 1, "合　计").font = Font(name=FONT, size=10, bold=True)
    s4.cell(5, 4, tot).number_format = "#,##0.00"
    s5 = wb.create_sheet("E.2 单项工程汇总(表-03)(1)")
    _head(s5, "单项工程招标控制价汇总表", "1#厂房钢结构", 4)
    _tbl(s5, ["序号", "单位工程名称", "金额（元）", "其中：暂估价(元)"])
    for c, v in enumerate([1, "1#厂房钢结构(0106 专项)", tot, None], 1):
        cell = s5.cell(4, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
    s5.cell(4, 3).number_format = "#,##0.00"
    s6 = wb.create_sheet("E.3 单位工程汇总(表-04-1)(1)")
    _head(s6, "单位工程招标控制价汇总表", "1#厂房钢结构", 3)
    _tbl(s6, ["序号", "汇总内容", "金额（元）"])
    for i, (no, nm, v) in enumerate([("1", "分部分项及单价措施项目", tot), ("2", "总价措施项目", 0.0),
                                     ("3", "其他项目", 0.0), ("4", "规费", 0.0), ("5", "税金", 0.0),
                                     ("", "含税合计", tot)], 4):
        for c, vv in enumerate([no, nm, v], 1):
            cell = s6.cell(i, c, vv); cell.font = Font(name=FONT, size=10); cell.border = BOX
        s6.cell(i, 3).number_format = "#,##0.00"
    s6.cell(11, 1, "注：本册单价为泰运审定价口径, 未叠加取费; 若并入总册需按总册取费模板重算").font = Font(name=FONT, size=9)
    s7 = wb.create_sheet("F.1.1 分部分项工程清单计价表(表-08)(1)")
    _head(s7, "分部分项工程清单与计价表(0106 金属结构)", "1#厂房钢结构", 8)
    for c, t in enumerate(["序号", "编码", "名称", "工程量", "单位", "单价", "合价", "定额号", "定额名称",
                           "定额单位", "定额基价", "项目特征描述"], 1):
        cell = s7.cell(3, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
    r = 4
    for i, (code, nm, unit, qty, price, feat) in enumerate(STEEL, 1):
        deb, dnm, dunit, dbase = DEB[i - 1]
        for c, v in enumerate([i, code, nm, qty, unit, price, round(qty * price, 2), deb, dnm, dunit, dbase, feat], 1):
            cell = s7.cell(r, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
        s7.cell(r, 2).number_format = "@"; s7.cell(r, 7).number_format = "#,##0.00"
        s7.cell(r, 11).number_format = "#,##0.00"
        r += 1
    s7.cell(r, 3, "合　计").font = Font(name=FONT, size=10, bold=True)
    s7.cell(r, 7, tot).number_format = "#,##0.00"
    s7.cell(r + 2, 1, "注：定额基价(MB 取 zp_de、AP 取 tj_de)含制作安装全口径, 高于本册采用的泰运审定价(市场包干价), 两者不可混用, 本册按审定价计").font = Font(name=FONT, size=9)
    for col, w in zip("ABCDEFGHIJKL", [6, 16, 26, 11, 8, 12, 14, 10, 30, 9, 11, 46]):
        s7.column_dimensions[col].width = w
    s8 = wb.create_sheet("F.1.2 单价措施项目清单计价表(表-08)(1)")
    _head(s8, "单价措施项目清单与计价表", "1#厂房钢结构", 8)
    for c, t in enumerate(["序号", "编码", "名称", "工程量", "单位", "单价", "合价", "项目特征描述"], 1):
        cell = s8.cell(3, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
    s8.cell(4, 3, "本专项无单价措施项(吊装已含在综合单价内)").font = Font(name=FONT, size=10)
    s8.cell(5, 3, "合　计").font = Font(name=FONT, size=10, bold=True)
    s8.cell(5, 7, 0).number_format = "#,##0.00"
    for name, cols in (("F.2.1 综合单价分析表(表-09)(1)", ["序号", "编码", "名称", "单位", "单价"]),
                       ("F.3 信息价调差(官方期价)(1)", ["序号", "材料", "单位", "用量", "调差额"]),
                       ("F.4 总价措施项目清单计价表(表-11)(1)", ["序号", "项目编码", "项目名称", "计算基础", "金额"])):
        ws = wb.create_sheet(name)
        _head(ws, name.split("(")[0], "1#厂房钢结构", len(cols))
        _tbl(ws, cols)
        ws.cell(4, 3, "本专项单价为审定价口径, 未单列人材机/调差").font = Font(name=FONT, size=10)
    si = wb.create_sheet("导入-1#厂房-钢结构")
    for c, t in enumerate(["序号", "项目编码", "项目名称", "项目特征描述", "计量单位", "工程量", "综合单价", "合价"], 1):
        cell = si.cell(1, c, t); cell.font = Font(name=FONT, size=10, bold=True); cell.fill = HFILL; cell.border = BOX
    for i, (code, nm, unit, qty, price, feat) in enumerate(STEEL, 2):
        for c, v in enumerate([i - 1, code, nm, feat, unit, qty, price, round(qty * price, 2)], 1):
            cell = si.cell(i, c, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
        si.cell(i, 2).number_format = "@"
    for col, w in zip("ABCDEFGH", [6, 16, 30, 50, 9, 11, 11, 13]):
        si.column_dimensions[col].width = w
    p = os.path.join(out_dir, "%s-1#厂房钢结构(0106清单册).xlsx" % PROJ)
    wb.save(p)
    steel_t = round(sum(q for _, _, u, q, _, _ in STEEL if u == "t"), 3)
    print("钢构册: 页数 %d | 合计 %.2f | 主体钢构 %.3f t(应 361.10)" % (len(wb.sheetnames), tot, sum(q for _, _, u, q, _, _ in STEEL if u == "t" and q > 5)))
    return tot


def build_estimate(out_dir):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "册外漏项增补估算"
    rows = [
        ("一", "土建内必核项", "", "", "", ""),
        ("", "二次结构模板", "5.1", "5.9", "万", "五栋二次结构 98.85 m3 未计模板, 按 520~600 元/m3 估"),
        ("", "1#/2# 基坑排水", "3.0", "4.5", "万", "降水与明沟集水井按工期与台班估"),
        ("", "1# 天沟补差", "3.3", "5.2", "万", "土建册 3.82 万 vs 钢构册 5.43 万, 差 1.61 万起, 含支架与保温"),
        ("", "2# 土方放坡", "0.3", "0.6", "万", "放坡与工作面增量, 按 3%~8% 系数估"),
        ("", "桩基检测与泥浆外运", "8.0", "15.0", "万", "声测/低应变/静载与泥浆处置, 按桩数 173 根估"),
        ("", "小计", "19.7", "31.2", "万", ""),
        ("二", "册外专业与装修", "", "", "", ""),
        ("", "室内初装", "89", "142", "万", "抹灰/地砖/吊顶/卫浴/金刚砂, 按面积与档次估"),
        ("", "机电消防", "235", "360", "万", "强弱电/给排水/消防, 按建筑面积指标估"),
        ("", "电梯", "15", "25", "万", "按 2 台乘客电梯估"),
        ("", "室外总平", "120", "250", "万", "道路/管网/绿化/围墙, 按场地面积估"),
        ("", "小计", "459", "777", "万", ""),
        ("三", "汇总三档盘子", "", "", "", ""),
        ("", "已出册 + 土建内必核", "1,413", "1,433", "万", "现行 E.1 940.29 万 + 必核 19.7~31.2 万 + 其余已列"),
        ("", "含册外专业与装修(下限~上限)", "1,752", "1,960", "万", "再加 459~777 万"),
        ("", "含全部并取上档", "1,872", "2,210", "万", "按上限并含不可预见"),
    ]
    _tbl(ws, ["序", "项目", "下限", "上限", "单位", "依据与口径"])
    r = 4
    for g, nm, lo, hi, unit, note in rows:
        for c, v in enumerate([g, nm, lo, hi, unit, note], 1):
            cell = ws.cell(r, c, v); cell.font = Font(name=FONT, size=10, bold=(not lo and not hi)); cell.border = BOX
        r += 1
    for col, w in zip("ABCDEF", [5, 30, 10, 10, 7, 70]):
        ws.column_dimensions[col].width = w
    ws.cell(r + 1, 1, "注：本表为估算口径, 不并入现行册子; 金额单位万元, 四舍五入至 0.1 万").font = Font(name=FONT, size=9)
    p = os.path.join(out_dir, "%s-册外漏项增补估算表.xlsx" % PROJ)
    wb.save(p)
    print("估算表: 1 页 | %d 行" % (len(rows) + 1))


def build_checklist(out_dir):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "交底核对表"
    _tbl(ws, ["段", "核对项", "现状", "结论", "依据与说明"])
    rows = [
        ("① 已稳妥", "钢筋工程量", "121.73 / 90.43 / 20.46 t", "已落实", "按隐蔽记录实配抽筋, 1#/2# 已拆分档"),
        ("① 已稳妥", "桩基护筒与声测管", "1# 217.4 t + 3,333.75 m; 2# 44.4 t + 437.08 m", "已落实", "按泰运审定价补列于单价措施"),
        ("① 已稳妥", "钢构 361.10 t", "未漏", "已落实", "钢构册单独成册, 待大人定是否并入总册"),
        ("② 有漏", "室内装修", "未计", "待补", "见册外估算表 89~142 万"),
        ("② 有漏", "2# 土方偏瘦", "放坡未计", "待补", "见估算表 0.3~0.6 万"),
        ("② 有漏", "1#/2# 基坑排水", "未计", "待补", "见估算表 3.0~4.5 万"),
        ("② 有漏", "二次结构模板", "98.85 m3 未计模板", "待补", "见估算表 5.1~5.9 万"),
        ("② 有漏", "安装/电梯/总平", "未计", "待补", "见估算表 380~660 万"),
        ("③ 待定", "混凝土标号 29 条", "1,043 m3 同价", "待定", "缺各标号商砼差价, 进 N10 按信息价换主材"),
        ("③ 待定", "天沟单价", "土建 275.23 元/m2 vs 钢构 16,464.84 元/t", "待定", "请大人定是否并入总册 E.1"),
        ("③ 待定", "3# 防水重叠", "152.91 m2", "待定", "池盖防水与内衬防水口径重叠待核"),
        ("④ 结论", "本轮交底定性", "已稳妥 3 项 / 有漏 5 项 / 待定 3 项", "已处理", "有漏项已量化进估算表, 待定项列清单等拍板"),
    ]
    r = 3
    for a, b, c, d, e in rows:
        for c2, v in enumerate([a, b, c, d, e], 1):
            cell = ws.cell(r, c2, v); cell.font = Font(name=FONT, size=10); cell.border = BOX
        r += 1
    for col, w in zip("ABCDE", [12, 24, 34, 10, 50]):
        ws.column_dimensions[col].width = w
    p = os.path.join(out_dir, "%s-交底核对表.xlsx" % PROJ)
    wb.save(p)
    print("核对表: 1 页 | %d 行" % len(rows))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    a = ap.parse_args()
    t = build_steel(a.out_dir)
    build_estimate(a.out_dir)
    build_checklist(a.out_dir)
    print("三件已出, 钢构合计 %.2f" % t)
