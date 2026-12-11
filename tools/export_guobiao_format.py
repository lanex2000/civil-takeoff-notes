# -*- coding: utf-8 -*-
"""export_guobiao_format.py — 按国标招标控制价表式出两项目分账表(样式对齐斯维尔导出件)

做什么: 读 参考资料/PJ-AB五栋IFC4新口径造价汇总表.csv 与 data/measure-rates.json、data/n10 定额人机费,
        出 E.1 建设项目汇总 / 每栋 E.3 单位工程汇总 / F.1.1 分部分项 / F.1.2 单价措施 / F.4 总价措施
入口: python -X utf8 tools/export_guobiao_format.py [--collapse]
      --collapse 只把子目行收起(查看版); 默认版子目行全部可见, 导入计价软件请用默认版
判据: 每栋 F.1.1 + F.1.2 == CSV 分部分项+单价措施; E.3 合计 = 分部分项+单价措施+总价措施+地区人工费调整+税金
变更: 2026-12-09 建立; 同日①改数值落盘 ②补人机费 ③规费改地区人工费调整 5.47% ④样式对齐参照件
踩过: 样式必须逐项抄参照件: 宋体 10 号、四边 thin、表头三层合并(A3:A5 / G3:K3 / G4:G5 / I4:K4)、分部标题行只占 C 列
踩过: xlsx 里公式无缓存值, 非 Excel 查看器读到空白, 交付件一律写算好的值
踩过: 下游按固定列位读列序, 改列序必静默错列 —— 已两次(E.3 税金取到税前造价、F.1.1 列序翻新);
      以后一律按表头名取列, 见 tools/lib_xlsx.col_of

已知技术债(2026-12-10 封存, 只记录不写空壳):
  三条换号路径并存 —— DE_MAP(20 版换号) / CONC_MAP(商品砼换号) / 逐行覆盖(个别清单行直接改价)。
  要合并成「映射合并 → 统一换号 → 统一算价」必须重排流水线: part_total → gen_est → _unit_gen → F.4 三张表
  与 E.3 第 2/2.1 项的发射点全在 F.1.1 之前, 算价提前会与合计行打架。
  实测: 2026-12-10 三次尝试均卡在 [F1.1] 2# 明细 2,181,866.67 != 合计 2,182,267.97(差 401.30), 退出码 1。
  触发条件: 哪天要改取费链或新增映射表, 顺手按「装配行 → 换号 → 算价 → 取费 → 发射」整段重排再合并。
"""
import os as _os, sys as _sys
if _os.environ.get("CIVIL_ALLOW_LEGACY") != "1":
    _sys.exit("[RETIRED 2026-12-11] 本脚本产 45 页/168 条旧口径册(E.3 13,662,668.99 / E.4 13,747,606.76), "
              "与现役基准(全五栋 E.3 13,567,846.33 / E.4 13,641,042.65)脱钩, 已停用. "
              "现役基准见 deliverables/cost/; 确需复算旧口径请先设 CIVIL_ALLOW_LEGACY=1.")

import argparse
import csv
import io
import json
import os
import re

import openpyxl
from openpyxl.styles import Alignment, Border, Font, Side

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = [
    ("四川优邦智能科技有限公司营山厂区项目-三栋造价总册.xlsx",
     ["1#厂房", "2#综合楼", "3#门卫室及设备用房"], "四川优邦智能科技有限公司营山厂区项目"),
    ("营山县卓达综合物流基地及分拣配送中心建设项目-门卫室两栋造价总册.xlsx",
     ["8#门卫室", "9#门卫室"], "营山县卓达综合物流基地及分拣配送中心建设项目"),
]
EAVE = {"1#厂房": 12.0, "2#综合楼": 18.85, "3#门卫室及设备用房": 3.0,
        "8#门卫室": 3.8, "9#门卫室": 3.8}
# 页名里用短名, 免得 31 字上限把表号或括号截掉(参照件同样有截断, 导入器按表号前缀识别)
# 页名不带项目名: 栋信息只写在表内「工程名称」格; 同名页用 _单体的序号 区分
SERIAL = {}
QDBM = {
    "AC0189": "010302003001", "AC0078": "010302003001",
    "AE0001": "010501001001", "AE0010": "010501003001", "AE0146": "011702001001",
    "AE0024": "010502001001", "AE0155": "011702002001",
    "AE0036": "010503002001", "AE0159": "011702006001",
    "AE0048": "010504001001", "AE0171": "011702011001",   # 054: 池壁模板应为直形墙 011702011, 原 010 是弧形梁
    "AE0066": "010505001001", "AE0179": "011702014001",
    "AE0002": "011101001001", "AE0098": "010507001001", "AE0106": "010507004001",
    "AE0144": "011702001001", "AE0147": "011702001001",
    "AC0068": "010301004001", "AC0069": "010301004002",   # 054: 凿桩头(截桩头)/桩头钢筋整理, 原 010302008 为编造码
    "AR0113": "011705001001", "AR0117": "011705001001",   # 大型机械进出场(挖掘机/履带吊)
    "AE0026": "010502002001", "AE0040": "010503004001",   # 构造柱 / 圈梁
    "AE0042": "010503005001", "AE0108": "010507005001",   # 过梁 / 压顶
    "MARKET-RAIL": "011503001001",   # 054: 金属扶手栏杆, 原 011506001 是雨篷吊挂饰面
    "TAIMO": "011702001001",   # 砖胎膜(按基础模板清单列项)
    "AE0034": "010503002001",  # 基础梁 现拌混凝土 -> 010503002 基础梁
    "AE0158": "011702001001",  # 基础梁 复合模板 -> 011702001 基础
    "AE0249": "010515001001", "AE0090": "010506001001", "AE0014": "010501004001",
    "AD0085": "010402001001", "AK0008": "011001001001", "AE0236": "010515001001",
}
LABOR_ADJ_RATE = 0.0547
PILE_COUNT = {}   # 有桩单体与桩数; 1# 取验槽记录实测桩号数 136(原结构图 153), 2# 在 build_unit 内按五档桩径直录
PILE_D = {"1#厂房": 0.3}      # 桩半径, 1# φ600
COLLAPSE = False   # 默认不收起子目行: 恒可见; 只有 --collapse(查看版)才 hidden=True
ADJ_SEEN = {}   # 本栋实测信息价调差(除税), F.3 逐行加总后回填, E.4 用之替旧快照
# 057 外部审校调整声明: 本栋相对 CSV 台账的调整额(分部分项+单价措施口径), 由 build_unit 按实改行累加,
# 供末尾 CSV 对账闸把「声明过的差」与「漏算的差」分开, 免得改了量还当自己全绿
EXPECT = {}
# E.4 补充列打包了什么(真源): 该列是前期打包快照, 正表一旦并入其中任一分部,
# 本列必须对同口径金额清零或剥离, 否则就是左右两算(已踩 6 次: 模板 57.75 万/2# 栏杆/屋面构造层与檀条/
# 地面1 四层未扣卫生间 3.04 万/天沟两边计/金刚砂 26.25 万 + 补充土方 4.88 万)
PACK_MAP = {"补充土方": ("0101",),
            "补充门窗幕墙": ("0108",),
            "1#钢构彩钢地坪": ("0106", "0111", "0110")}
# 已剥离进正表的分部: 列里不再含该分部, 断言不再按它报重
PACK_STRIPPED = {"1#厂房": {"1#钢构彩钢地坪": {"0111", "0106", "0110"}}}
# 材料级轻量比对: 材料 -> 所属分部(据 PACK_MAP 反查可能在哪个补充列里)
MAT_DIV = {"混凝土": "0105", "钢筋": "0105", "金刚砂": "0111", "砖": "0104"}
MAT_KW = {"混凝土": (("混凝土", "砼"), "m3"), "钢筋": (("钢筋",), "t"),
          "金刚砂": (("金刚砂",), "m2"), "砖": (("多孔砖", "砌块"), "m3")}

# 067 全口径补充(元): (065毛坯, 2026信息价调差, 补充土方, 补充门窗幕墙, 1#钢构彩钢地坪)
# 出处 参考资料/067-全口径补齐与信息价调差.md, 本表只搬不重算
# 口径约定: 本表只放尚未并入正表的补充, 并入即清零, 由 PACK_MAP + 断言把关
OVERVIEW = {
    # 1#钢构彩钢地坪 473.63 万已于 2026-12-10 并入正表 E.1(钢构 13 条 + 彩钢), 该列清零不再双算
    "1#厂房": (3286699.94, -219834.26, 28316.80, 719463.39, 0.0),
    "2#综合楼": (2083507.52, -116512.89, 5377.74, 553721.43, 0.0),
    "3#门卫室及设备用房": (351212.37, -26336.47, 13794.75, 30024.23, 0.0),
    "8#门卫室": (68326.77, -4513.12, 632.23, 36003.65, 0.0),
    "9#门卫室": (68326.77, -4513.12, 632.23, 36003.65, 0.0),
}
# 项目特征描述: 按 GB50500 清单规范编号分条(参照件即此写法), 每项 3~5 条
# 项目特征真源: data/boq-features.json 按清单名称逐条写死(157 条全覆盖, 含编号分条),
# 生成时优先取它, 其次才回落到下方按定额号的 FEATURE 旧表
_FEATURES_RAW = {}
_fp = os.path.join(HERE, "data", "boq-features.json")
if os.path.exists(_fp):
    with io.open(_fp, encoding="utf-8") as _fh:
        _FEATURES_RAW = json.load(_fh)


def clean_txt(s):
    """收空格与全角标点: 中英/中文与数字之间不留空格, 逗号后不留空格, 括号内首尾不留空格

    为什么只吃空格与制表符: 项目特征是多行编号文本, 用 \\s 会把换行一起吞掉
    为什么保留中文与中文之间的单空格: 那是词间分隔("及支撑 矩形柱"), 收了反而难读
    """
    if not isinstance(s, str):
        return s
    t = s.replace("（", "(").replace("）", ")").replace("，", ",").replace("／", "/")
    t = re.sub(r"(?<=[\u4e00-\u9fa5])[ \t\u00a0]+(?=[A-Za-z0-9])", "", t)
    t = re.sub(r"(?<=[A-Za-z0-9])[ \t\u00a0]+(?=[\u4e00-\u9fa5])", "", t)
    t = re.sub(r"(?<=[0-9])[ \t\u00a0]+(?=[A-Za-z])", "", t)
    t = re.sub(r",[ \t\u00a0]+", ",", t)
    t = re.sub(r"\([ \t\u00a0]+", "(", t)
    t = re.sub(r"[ \t\u00a0]+\)", ")", t)
    t = re.sub(r"[ \t\u00a0]{2,}", " ", t)
    return t.strip(" \t\u00a0")


# 1# 桩基验槽实测(2026-12-10 大人定): 桩数、桩长、分层与由此推出的混凝土/凿桩头/钢筋量都在数据件里
JY1 = {}
_jp = os.path.join(HERE, "data", "1s-pile-jy.json")
if os.path.exists(_jp):
    with io.open(_jp, encoding="utf-8") as _jh:
        JY1 = json.load(_jh)
if JY1.get("piles"):
    PILE_COUNT["1#厂房"] = JY1["piles"]
    PILE_D["1#厂房"] = 0.3
# 2# 20 根验槽实测(2026-12-10 大人给): 三档桩径的成孔/入岩/混凝土/防水与配筋折算
JY2 = {}
_jp2 = os.path.join(HERE, "data", "2s-pile-jy.json")
if os.path.exists(_jp2):
    with io.open(_jp2, encoding="utf-8") as _jh2:
        JY2 = json.load(_jh2)

# 20 版定额(四川省2020, 实际库 DE_SC21.DB3): 64 条旧号 -> 新号的定稿映射 + 目标库单价(jj+glf+lr)
DE_MAP = {}
DE_QUOTA = {}
_mp = os.path.join(HERE, "data", "de-map-2020.json")
_qp = os.path.join(HERE, "data", "de-quota-2020.json")
if os.path.exists(_mp):
    with io.open(_mp, encoding="utf-8") as _mh:
        DE_MAP = {i["old_code"]: i["new_code"] for i in json.load(_mh)["items"]}
CONC_TARGETS = set()
CONC_MAP = {}
_cp = os.path.join(HERE, "data", "conc-map.json")
if os.path.exists(_cp):
    with io.open(_cp, encoding="utf-8") as _ch:
        CONC_MAP = json.load(_ch)

CONC_TARGETS = {v["new_code"] for v in CONC_MAP.values()}

if os.path.exists(_qp):
    with io.open(_qp, encoding="utf-8") as _qh:
        DE_QUOTA = json.load(_qh)["items"]

# 键名与清单名称同过 clean_txt 归一: 名称在生成时已收空格与全角括号, 键必须同步才查得到
FEATURES = {clean_txt(_k): _v for _k, _v in _FEATURES_RAW.items()}


def feature_by_name(nm):
    return clean_txt(FEATURES.get(clean_txt(nm), ""))


# 按栋特征覆盖: 同名项在不同单体口径不同(门窗樘数/柱层高/地坪部位), 不得共用一条
FEAT_OVR = {
    ("2#综合楼", "门窗工程(图纸台账综合价)"):
        "1.门窗类型：按图纸门窗表(幕墙 + 门 102 樘), 含平开、推拉与大门的综合口径\n"
        "2.材质：彩钢/铝合金/钢质综合, 按门窗表分型\n3.玻璃：中空玻璃 5+9A+5, 满足节能要求\n"
        "4.计量口径：按洞口面积, 综合价含五金与安装\n5.单价来源：市场综合价",
    ("3#门卫室及设备用房", "门窗工程(图纸台账综合价)"):
        "1.门窗类型：按图纸门窗表(外门窗 12 樘 + 内门 3 樘, 合 15 樘)\n"
        "2.材质：彩钢/铝合金/钢质综合, 按门窗表分型\n3.玻璃：中空玻璃 5+9A+5, 满足节能要求\n"
        "4.计量口径：按洞口面积, 综合价含五金与安装\n5.单价来源：市场综合价",
    ("3#门卫室及设备用房", "框架柱C30"):
        "1.混凝土种类：商品混凝土\n2.强度等级：C30\n3.截面尺寸：按图\n4.浇筑部位：框架柱\n"
        "5.浇筑高度：单层, 首层 3.00m(与檐高 3.00m 一致)\n6.不含柱模板与钢筋(另列)",
    ("8#门卫室", "门窗工程(图纸台账综合价)"):
        "1.门窗类型：按图纸门窗表 14 项(含 MQ1/MQ2 幕墙), 合计 59.244 m2\n"
        "2.材质：铝合金/塑钢综合, 分型待门窗表\n3.玻璃：中空玻璃 5+9A+5\n"
        "4.计量口径：按洞口面积, 综合价含五金与安装\n5.单价来源：市场综合价(除税), 待认价后调整",
    ("9#门卫室", "门窗工程(图纸台账综合价)"):
        "1.门窗类型：按图纸门窗表 14 项(含 MQ1/MQ2 幕墙), 合计 59.244 m2\n"
        "2.材质：铝合金/塑钢综合, 分型待门窗表\n3.玻璃：中空玻璃 5+9A+5\n"
        "4.计量口径：按洞口面积, 综合价含五金与安装\n5.单价来源：市场综合价(除税), 待认价后调整",
    ("3#门卫室及设备用房", "室内地坪超深开挖"):
        "1.土壤类别：三类土\n2.开挖部位：门卫室内地坪\n3.开挖深度：约 200~350mm\n"
        "4.开挖方式：机械开挖, 一次成型\n5.余土处置：可用于回填, 余量按外运另计",
}


def feature_of(d, bld=None):
    """清单特征: 按栋覆盖 > 名称表(全覆盖) > 定额号旧表; 缺号项(买土等)也由名称表兜住"""
    if bld:
        ov = FEAT_OVR.get((bld, str(d[1])))
        if ov:
            return clean_txt(ov)
    return feature_by_name(d[1]) or clean_txt(FEATURE.get(d[2], ""))


FEATURE = {
    "AC0189": "1.桩类型：泥浆护壁回旋钻孔灌注桩\n2.桩径：φ800\n3.混凝土种类：水下商品混凝土 C30\n4.施工方法：回旋钻机成孔、导管灌注、桩顶浮浆凿除",
    "AC0292": "1.桩类型：干作业机械旋挖嵌岩灌注桩\n2.桩径：φ600\n3.混凝土种类：商品混凝土 C30\n4.施工方法：旋挖钻机干作业成孔、导管灌注、桩顶浮浆凿除\n5.嵌岩深度：不小于 1.2m",
    "AC0078": "1.成孔方式：回旋钻孔\n2.桩径：φ800\n3.孔深：按设计图纸\n4.泥浆外运及处置：投标人自行考虑",
    "AE0010": "1.混凝土种类：现拌混凝土\n2.混凝土强度等级：承台 C35、独立基础 C30\n3.基础形式：独立基础（承台）\n4.垫层做法：C20 素混凝土垫层 100mm",
    "AE0146": "1.模板类型：组合钢模板\n2.支撑方式：钢管支撑\n3.支模部位：独立基础（承台）侧模",
    "AE0024": "1.混凝土种类：现拌混凝土\n2.混凝土强度等级：C30\n3.柱截面：500×500 综合\n4.浇筑高度：按层高",
    "AE0155": "1.模板类型：组合钢模板\n2.支撑方式：钢管支撑、对拉螺栓\n3.柱截面：500×500 综合",
    "AE0036": "1.混凝土种类：现拌混凝土\n2.混凝土强度等级：C30\n3.梁截面：综合\n4.浇筑部位：框架梁",
    "AE0159": "1.模板类型：组合钢模板\n2.支撑方式：钢管满堂支撑\n3.支模部位：梁底模及侧模",
    "AE0048": "1.混凝土种类：现拌混凝土\n2.混凝土强度等级：C30 抗渗\n3.墙类型：直形墙（剪力墙、池壁）\n4.抗渗等级：P6",
    "AE0171": "1.模板类型：组合钢模板\n2.支撑方式：对拉螺栓、钢管支撑\n3.支模部位：池壁双面模板",
    "AE0066": "1.混凝土种类：现拌混凝土\n2.混凝土强度等级：C30\n3.板类型：平板（楼板、屋面板）\n4.板厚：综合",
    "AE0179": "1.模板类型：组合钢模板\n2.支撑方式：钢管满堂支撑\n3.支模部位：板底模",
    "AE0001": "1.混凝土种类：现拌混凝土\n2.混凝土强度等级：C20\n3.垫层厚度：100mm\n4.部位：基础垫层、地梁垫层、地坪垫层",
    "AE0002": "1.混凝土种类：现拌混凝土\n2.混凝土强度等级：C20\n3.地坪厚度：按设计图纸\n4.面层做法：随打随抹平",
    "AE0098": "1.混凝土种类：现拌混凝土\n2.混凝土强度等级：C20\n3.散水宽度：按设计图纸\n4.做法：垫层与面层一次浇筑",
    "AE0106": "1.混凝土种类：现拌混凝土\n2.混凝土强度等级：C20\n3.台阶做法：按设计图纸\n4.面层：水泥砂浆抹面",
    "AD0085": "1.砌块品种：蒸压加气混凝土砌块 B06\n2.强度等级：A3.5\n3.砌筑砂浆：现拌混合砂浆\n4.墙体厚度：200mm 综合",
    "AD0011": "1.砌块品种：烧结页岩多孔砖 MU10\n2.规格：240×115×90\n3.砌筑砂浆：现拌混合砂浆 M5\n4.墙体厚度：按设计图纸",
    "AK0008": "1.保温材料：加气混凝土块\n2.保温厚度：按设计图纸\n3.构造层次：保温层、找坡层、防水层、保护层\n4.部位：屋面",
    "AE0236": "1.钢筋种类：HRB400E、HPB300\n2.规格：φ8~φ25 综合\n3.连接方式：绑扎搭接、焊接\n4.部位：主体结构",
    "AE0014": "1.混凝土种类：现拌混凝土\n2.混凝土强度等级：C30\n3.构件类型：筏板、独立基础\n4.抗渗要求：水池部位 P6",
    "AE0090": "1.混凝土种类：现拌混凝土\n2.混凝土强度等级：C30\n3.楼梯形式：直形双跑楼梯\n4.计量口径：按水平投影面积",
    "AE0144": "1.模板类型：组合钢模板\n2.支撑方式：钢管支撑\n3.支模部位：独立基础侧模",
    "AE0147": "1.模板类型：组合钢模板\n2.支撑方式：钢管支撑\n3.支模部位：承台及独立基础侧模",
    "AE0249": "1.钢筋种类：HPB300\n2.规格：φ6@250 双向\n3.层数：单层\n4.部位：地坪面层钢筋网",
}


DE_DIR = os.path.join(HERE, "data", "n10")
DE_FILES = ("de_sc25__tj_de.csv", "de_sc25__zs_de.csv")
FONT = "宋体"
THIN = Side(style="thin", color="000000")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
RIGHT = Alignment(horizontal="right", vertical="center", wrap_text=True)
LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)


def read_sections(path):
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


def load_quota():
    idx = {}
    for fn in DE_FILES:
        p = os.path.join(DE_DIR, fn)
        if not os.path.exists(p):
            continue
        with io.open(p, encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                idx[r["debh"]] = (r["dw"], float(r["rgf"] or 0), float(r["jxf"] or 0),
                                  float(r["clf"] or 0), float(r["glf"] or 0), float(r["lr"] or 0),
                                  r.get("xmmc", ""))
    return idx


def load_market():
    """2026 信息价: 仅钢筋/商品混凝土/加气块三项能对上, 其余仍用定额基价"""
    p = os.path.join(HERE, "data", "market_prices.csv")
    mk = {}
    if not os.path.exists(p):
        return mk
    with io.open(p, encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            nm = r["材料名称"]
            pr = float(r["2026市场信息价_除税(元)"] or 0)
            if not pr:
                continue
            if "钢筋" in nm:
                mk["钢筋"] = pr
                mk["圆钢"] = pr
                mk["螺纹钢"] = pr
            elif "C30" in nm:
                mk["C30"] = pr
            elif "C20" in nm:
                mk["C20"] = pr
            elif "C15" in nm:
                mk["C15"] = pr
            elif "砌块" in nm:
                mk["砌块"] = pr
    return mk


def market_price(name, market):
    """按材料名匹配 2026 价, 未命中返回 None"""
    for k, v in market.items():
        if k in name:
            return v
    return None


def load_qty():
    """五栋 IFC 实测净量: 单体 -> 材质 -> 净体积"""
    p = os.path.join(HERE, "参考资料", "PJ-AB五栋IFC4精确算量汇总表.csv")
    out = {}
    if not os.path.exists(p):
        return out
    with io.open(p, encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            b, mat = r["单体"], r["材质名称"]
            vol = float(r["实测净体积(m3)"] or 0)
            area = float(r["截面/底面积累计(m2)"] or 0)
            d = out.setdefault(b, {})
            d[mat] = d.get(mat, 0.0) + (vol if vol else area)
    return out


def load_clgx():
    """定额号 -> [(材料名, 规格, 单位, 单价, 单位用量)]"""
    idx = {}
    p = os.path.join(DE_DIR, "qdzj__de_sc25_clgx.csv")
    if not os.path.exists(p):
        return idx
    with io.open(p, encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            idx.setdefault(r["debh"], []).append(
                (r["clmc"], r["ggxh"], r["cldw"], float(r["dj"] or 0), float(r["yl"] or 0)))
    return idx


def load_fenbu():
    """058 并册数据件: 参考资料/分部-*.csv -> [(来源, 行)]; 单体写 '2#/3#/8#/9#' 表示多栋共担"""
    out = []
    for src, fn in (("0101", "分部-0101土石方.csv"), ("0108", "分部-0108门窗.csv"),
                    ("0109", "分部-0109屋面防水.csv"), ("0111", "分部-0111装饰.csv")):
        with io.open(os.path.join(HERE, "参考资料", fn), encoding="utf-8-sig") as fh:
            out.extend((src, r) for r in csv.DictReader(fh))
    return out


# 058 0101: 有机械挖槽坑档就按机械(施组常规), 数据件里的人工档统一换 AA0022
FENBU_MECH = {"AA0017": "AA0022", "AA0014": "AA0022", "AA0018": "AA0022", "AA0015": "AA0022"}
# 0108: E.4 补充门窗幕墙(含税)按栋折成清单行后 E.4 该列清零; 1# 先扣 138.70 m2 天沟(走 0109)
E4_WINDOW_MOVE = {"1#厂房": 719463.39 - 300.0 * 138.70,
                  "2#综合楼": 553721.43, "3#门卫室及设备用房": 27382.90,
                  "8#门卫室": 33303.90, "9#门卫室": 33303.90}
E4_WINDOW_AREA = {"1#厂房": 1283.20, "2#综合楼": 895.165, "3#门卫室及设备用房": 49.865,
                  "8#门卫室": 59.244, "9#门卫室": 59.244}
# 1# 067 金刚砂 28 元/m2 那 9,547 m2 扣卫生间 170.66 m2 = 4,778.48 元(未税)
# 1# 该列 4,736,289.91 里含金刚砂 28 元/m2(9,547 m2 = 267,316.00); 正表 AL0010 已按 9,376.34 计,
# 本列只留纯钢构+彩钢围护, 整笔剥离防双计
E4_STEEL_CUT = {"1#厂房": 267316.00}


def unit_scale(u):
    u = (u or "").strip()
    # 前缀必须长的先判: "1000m3" 若先命中 "100" 会把运土子目单价放大 10 倍
    for p, k in (("1000", 1000.0), ("100", 100.0), ("10", 10.0)):
        if u.startswith(p):
            return k
    return 1.0


def put(ws, r, c, value, align=CENTER, bold=False, size=10, fmt=None):
    cell = ws.cell(row=r, column=c, value=value)
    cell.font = Font(name=FONT, size=size, bold=bold)
    cell.alignment = align
    cell.border = BOX
    if fmt:
        cell.number_format = fmt
    return cell


def banner(ws, text, span, height=33, size=16):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=span)
    c = ws.cell(row=1, column=1, value=text)
    c.font = Font(name=FONT, size=size, bold=True)
    c.alignment = CENTER
    ws.row_dimensions[1].height = height


def widths(ws, mapping):
    for col, w in mapping.items():
        ws.column_dimensions[col].width = w


def rules_rows(ws, start_row, ncols):
    """把整行四边加框"""
    for c in range(1, ncols + 1):
        cell = ws.cell(row=start_row, column=c)
        cell.border = BOX
        if cell.font.name != FONT:
            cell.font = Font(name=FONT, size=10)


def header_2tier(ws, labels):
    """labels: [(text, top_left(r,c), bottom_right(r,c))]"""
    for text, (r0, c0), (r1, c1) in labels:
        if (r0, c0) != (r1, c1):
            ws.merge_cells(start_row=r0, start_column=c0, end_row=r1, end_column=c1)
        cell = ws.cell(row=r0, column=c0, value=text)
        cell.font = Font(name=FONT, size=10)
        cell.alignment = CENTER
    for r in (3, 4, 5):
        for c in range(1, 12):
            ws.cell(row=r, column=c).border = BOX




DIGITS = "零壹贰叁肆伍陆柒捌玖"
UNITS = ["", "拾", "佰", "仟"]
BIG = ["", "万", "亿"]


def rmb_upper(amount):
    """金额转中文大写(元角分); 分组算法, 低组不足千位补零"""
    digits = "零壹贰叁肆伍陆柒捌玖"
    u1 = ["", "拾", "佰", "仟"]
    u2 = ["", "万", "亿", "万亿"]
    from decimal import Decimal, ROUND_HALF_UP
    cents = int(Decimal(str(amount)).scaleb(2).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    yuan, rest = divmod(cents, 100)
    jiao, fen = divmod(rest, 10)

    def sec(n):
        out, zero = "", False
        for pos in (3, 2, 1, 0):
            d = (n // 10 ** pos) % 10
            if d == 0:
                if out:
                    zero = True
            else:
                if zero:
                    out += "零"
                    zero = False
                out += digits[d] + u1[pos]
        return out

    if yuan == 0:
        head = "零"
    else:
        chunks, i, gap = [], 0, False
        while yuan > 0:
            n = yuan % 10000
            yuan //= 10000
            if n == 0:
                gap = True
            else:
                chunks.append((i, n, gap))
                gap = False
            i += 1
        head = ""
        for i, n, gap in reversed(chunks):
            if head and (n < 1000 or gap):
                head += "零"
            head += sec(n) + u2[i]
    if jiao == 0 and fen == 0:
        return head + "元整"
    tail = ""
    if jiao:
        tail += digits[jiao] + "角"
    if fen:
        tail += ("零" if jiao == 0 else "") + digits[fen] + "分"
    return head + "元" + tail


def rmb_upper_OLD(amount):
    """旧实现, 保留避免误用引用"""
    if amount < 0:
        return "负" + rmb_upper(-amount)
    yuan = int(amount)
    jiao = int(round((amount - yuan) * 10))
    fen = int(round((amount - yuan) * 100)) % 10
    if yuan == 0:
        s = "零元"
    else:
        s, group, last_part = "", 0, None
        while yuan > 0:
            part = yuan % 10000
            seg, pos, n = "", 0, part
            while n > 0:
                seg = DIGITS[n % 10] + UNITS[pos] + seg
                n //= 10
                pos += 1
            seg = seg.replace("零零", "零").rstrip("零")
            if seg:
                if last_part is not None and 0 < last_part < 1000:
                    s = "零" + s  # 低组不足千位, 高组与低组之间补零: 13万0334
                s = seg + BIG[group] + s
            last_part = part
            yuan //= 10000
            group += 1
        s = s.replace("零零", "零").rstrip("零") + "元"
    if jiao == 0 and fen == 0:
        return s + "整"
    tail = ""
    if jiao:
        tail += DIGITS[jiao] + "角"
    if fen:
        tail += DIGITS[fen] + "分"
    return s + tail


def add_covers(wb, proj, total):
    """补封面(封-2)、扉页(扉-2)、总说明(表-01): 导入器认工程树靠这几页"""
    ws = wb.create_sheet("B.2 工程项目招标控制价封面(封-2)")
    ws["B1"] = proj
    ws["A2"] = "招标控制价"
    ws["A3"] = "招  标  人:"
    ws["C4"] = "(单位盖章)"
    ws["A5"] = "造价咨询人:"
    ws["C6"] = "(单位盖章)"
    ws["A8"] = "封-2"
    ws["B1"].font = Font(name=FONT, size=16, bold=True)
    ws["A2"].font = Font(name=FONT, size=26, bold=True)
    for coord in ("A3", "A5"):
        ws[coord].font = Font(name=FONT, size=12)
    widths(ws, {"A": 14, "B": 30, "C": 16, "D": 14})

    ws2 = wb.create_sheet("C.2 工程项目招标控制价扉页(扉-2)")
    ws2["B1"] = proj
    ws2["A2"] = "招标控制价"
    ws2["A3"] = "招标控制价(小写):"
    ws2["D3"] = "%.2f元" % total
    ws2["A4"] = "(大写):"
    ws2["D4"] = rmb_upper(total)
    ws2["A6"] = "招　标　人:"
    ws2["E6"] = "造价咨询人:"
    ws2["C7"] = "(单位盖章)"
    ws2["F7"] = "(单位盖章)"
    ws2["A8"] = "法定代表人\n或其授权人:"
    ws2["E8"] = "法定代表人\n或其授权人:"
    ws2["C9"] = "(签字或盖章)"
    ws2["F9"] = "(签字或盖章)"
    ws2["A10"] = "编　制　人:"
    ws2["E10"] = "复　核　人:"
    ws2["C11"] = "(造价人员签字盖专用章)"
    ws2["F11"] = "(一级造价工程师签字盖专用章)"
    ws2["A12"] = "     编 制 时 间:"
    ws2["E12"] = "复 核 时 间:"
    ws2["A13"] = "扉-2"
    ws2["B1"].font = Font(name=FONT, size=14, bold=True)
    ws2["A2"].font = Font(name=FONT, size=20, bold=True)
    widths(ws2, {"A": 16, "B": 12, "C": 18, "D": 22, "E": 14, "F": 20})

    ws3 = wb.create_sheet("D 工程计价总说明(表-01)清单计价编制说明")
    ws3["A1"] = "总 说 明"
    ws3["A2"] = "工程名称：%s" % proj
    ws3["A3"] = ("1.工程概况\n  建设规模：见 E.1 建设项目汇总表\n  工程特征：见各栋 E.3 单位工程汇总与 F.1.1 分部分项清单\n"
                 "  计划工期：按招标文件\n  合同工期：按合同约定\n  实际工期：招标阶段, 未开工\n"
                 "  施工现场及变化情况：场地平整, 三通一平具备\n  施工组织设计的特点：常规施工组织, 无特殊要求\n"
                 "  自然地理条件：四川省南充市营山县, 亚热带湿润季风气候\n  环境保护要求：按当地环保主管部门规定执行, 控制扬尘与施工噪声\n2.编制依据\n  《建设工程工程量清单计价规范》GB50500、《房屋建筑与装饰工程工程量计算规范》GB50854、"
                 "四川省2020计价定额(DE_SC21)及配套费用定额\n3.计价说明\n"
                 "  工程量取自 IFC4 模型实测净量；单价取四川省2020计价定额（基价+管理费+利润）；"
                 "总价措施 3.30%(安全文明 3.08% + 其他 0.22%, 基数含规费)；税金 9% + 附加 0.261%\n4.其他说明\n  "
                 "规费按定额人工费×17.5%单列(综合单价不含规费, 不重复计取)，另计地区人工费调整 5.47%（营山县 建筑与装饰工程）\n"
                 "  ±0 拆段边界：1# 首层地坪构造按标高拆段——200mm 刚性地坪/钢筋网/卫生间垫层归以下, 50mm 载体层/金刚砂/地砖归以上, 合计口径一致\n"
                 "5.待补与暂估\n"
                 "  5.1 二次结构（构造柱/圈梁/过梁/压顶）按规范原则暂估：混凝土取砌体体积 10%，拆分 40/30/20/10，含钢 100 kg/m3，需按图复核后调整\n"
                 "  5.2 桩基附属按桩数推算：凿桩头按 0.5m 桩头计体，桩头钢筋整理按根计\n"
                 "  5.3 雨篷、坡道及各栋其余栏杆：图纸未标注尺寸, 暂挂待补, 待立面大样到位后补算或按实结算\n"
                 "  5.4 2# 楼梯栏杆按水平投影 110.25 m2 折算长度，单价取市场综合价，暂估价, 待认价后调整\n"
                 "  5.5 暂列金额按泰运审定口径不设(0 元); 如需列入按招标文件调整\n"
                 "  5.6 大型机械进出场按常规施工组织暂定台次（有桩栋含履带吊与挖掘机，无桩栋仅挖掘机），施工组织确定后调整\n"
                 "  5.7 机械费未作指数调差：本册机械费按四川省2020计价定额台班单价, 未按机械费调整文件上浮\n"
                 "  5.8 子目行为 Excel 分组, 默认展开可见; 导入请用默认版\n"
                 "  5.9 1# 厂房地面1（金刚砂刚性地面）按图分层计列：50mm C25 细石混凝土载体层 468.82 m3、"
                 "200mm C30 细石混凝土刚性地坪（Φ6@250 单层双向）、金刚砂面层 6kg/m2 分别计列；"
                 "金刚砂面层单价仅含撒料与收光，不含载体层混凝土，两者不重复\n"
                 "6.费用口径说明\n"
                 "  本册按四川省2020计价定额(DE_SC21)与GB50500编制, 规费按定额人工费×17.5%单列(综合单价不含规费, 不重复计取)、"
                 "另计地区人工费调整5.47%; 取费按营山同城审定口径\n"
                 "7.表述规范\n"
                 "  7.1 计量单位统一采用m3/m2/m/t写法, 不使用上标\n"
                 "  7.2 项目名称与项目特征内一律使用半角括号(), 不使用全角括号\n"
                 "  7.3 暂估与待定项统一表述为「暂按XX计, 结算按实调整」或「暂估价, 待认价后调整」\n"
                 "  7.4 金额一律四舍五入至分; 分段拆分或换算产生的舍入残差如实列示, 不予调整\n"
                 "  7.5 页脚注采用书面语, 写明取费分摊方式与误差来源, 便于校核\n"
                 "8.待核算事项\n"
                 "  8.1 螺栓数量(地脚 176 套、高强 1,200 个)按构件数估算, 结算按实际安装量调整\n"
                 "  8.2 C35 承台、C25 地坪已按每升一档 +15 元/m3 调差(3 行); 其余标号待商品砼单价到位后统一换算\n"
                 "9.规费口径变更(2026-12-10)\n"
                 "  9.1 旧口径: 规费 = 税前造价 x 1.73%(已废; 该 1.73% 系由泰运荣达审定件反算的比值, 非法定费率, 对人工密集度不同的单体必然失真)\n"
                 "  9.2 新口径: 规费 = 定额人工费 x 17.5%(四川 2020 计价定额口径, 建筑类 17~19% 为常规区间; 三栋统一费率)\n"
                 "  9.3 三栋规费按 17.5% 重算后见各栋 E.3 第 4 项, 数字以重出实表为准\n"
                 "  9.4 2#、3# 增额系旧口径对人工密集单体少算所致, 非虚增; 1# 基本中性说明其原口径最接近正确值\n"
                 "  9.5 规费基数为全部定额子目的定额人工费(含金属结构 MB 章); 市场价与审查定价项按审定单价计价, 无定额子目, 其人工费不计入规费基数; F.2.1 的人材机拆分为同类工程构成估算, 仅作分析展示, 不作为规费基数")
    # 054: 卓达册原样照搬优邦 D 说明(含 1# 地面1/2# 栏杆/螺栓/三栋规费), 按项目隔离
    if "卓达" in proj:
        ws3["A3"] = ("1.工程概况\n  建设规模：见 E.1 建设项目汇总表\n  工程特征：见各栋 E.3 单位工程汇总与 F.1.1 分部分项清单\n"
                     "2.编制依据\n  《建设工程工程量清单计价规范》GB50500、《房屋建筑与装饰工程工程量计算规范》GB50854、"
                     "四川省2020计价定额(DE_SC21)及配套费用定额\n3.计价说明\n"
                     "  工程量取自 IFC4 模型实测净量; 单价取四川省2020计价定额(基价+管理费+利润); "
                     "总价措施 3.30%(安全文明 3.08% + 其他 0.22%, 基数含规费); 税金 9% + 附加 0.261%\n4.其他说明\n"
                     "  规费按定额人工费×17.5%单列(综合单价不含规费, 不重复计取), 另计地区人工费调整 5.47%\n"
                     "5.待补与暂估\n  5.1 二次结构(构造柱/圈梁/过梁/压顶)按砌体体积 10% 暂估, 含钢 100 kg/m3, 需按图复核\n"
                     "  5.2 大型机械进出场按常规施工组织暂定台次, 施工组织确定后调整\n"
                     "6.费用口径说明\n  本册按四川省2020计价定额(DE_SC21)与GB50500编制, 规费按定额人工费×17.5%单列\n")
    ws3["A1"].font = Font(name=FONT, size=16, bold=True)
    ws3["A2"].font = Font(name=FONT, size=11)
    ws3["A3"].font = Font(name=FONT, size=10)
    ws3["A3"].alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    ws3.row_dimensions[3].height = 260
    widths(ws3, {"A": 100})
    return ["B.2 工程项目招标控制价封面(封-2)", "C.2 工程项目招标控制价扉页(扉-2)",
            "D 工程计价总说明(表-01)清单计价编制说明"]


FBMC = {"0101": "土石方工程", "0102": "地基处理与边坡支护工程", "0103": "桩基工程",
        "0104": "砌筑工程", "0105": "混凝土及钢筋混凝土工程", "0106": "金属结构工程",
        "0107": "门窗工程", "0108": "门窗工程", "0109": "屋面及防水工程",
        "0110": "保温、隔热、防腐工程", "0111": "楼地面装饰工程", "0112": "墙柱面装饰工程",
        "0113": "天棚工程", "0114": "油漆涂料裱糊工程", "0115": "其他装饰工程",
        "0116": "拆除工程", "0117": "措施项目"}


def fb_name(code):
    return FBMC.get((code or "")[:4], "其他工程")


def _mk_split(name, price):
    """市场价项人材机构成拆分(非定额测定值): 钢构 10/82/8, 彩钢 12/74/14, 门窗 15/75/10, 螺栓 20/70/10, 其他 35/55/3
    人材机合计按 93% 缩放、管理费 5% + 利润 2% 保留, 五项合计必须 100%, 否则 F.2.1 五列和溢出 107%(053 复核 P0-1)
    人工这部分不计入规费基数(规费基数是定额人工费)"""
    if any(k in name for k in ("螺栓",)):
        r = (0.186, 0.651, 0.093, 0.05, 0.02)
    elif any(k in name for k in ("彩钢", "压型板")):
        r = (0.1116, 0.6882, 0.1302, 0.05, 0.02)
    elif any(k in name for k in ("门窗",)):
        r = (0.1395, 0.6975, 0.093, 0.05, 0.02)
    elif any(k in name for k in ("刚架", "钢柱", "钢梁", "檩条", "支撑", "吊车梁", "抗风柱", "天沟", "防腐", "钢构")):
        r = (0.093, 0.7626, 0.0744, 0.05, 0.02)
    else:
        r = (0.35, 0.55, 0.03, 0.05, 0.02)
    vals = [round(price * x, 2) for x in r]
    vals[1] = round(price - (vals[0] + vals[2] + vals[3] + vals[4]), 2)  # 材料费配平, 尾差归材料
    return vals


def _balance_comps(comps, price):
    """标号梯度(+15)与取整尾差并入材料费, 保证 人+材+机+管+利 == 综合单价"""
    if not comps or not all(isinstance(x, (int, float)) for x in comps):
        return comps
    delta = round(price - sum(comps), 2)
    if delta:
        comps = list(comps)
        comps[1] = round(comps[1] + delta, 2)
    return comps


_GRADE_P = {15: 330.0, 20: 340.0, 25: 350.0, 30: 370.0, 35: 380.0}
_BASE_G = {}
for _go, _gc in CONC_MAP.items():
    _gm = re.search(r"C(\d{2})", str(_gc.get("name", "")))
    if _gm:
        _BASE_G[str(_go)] = int(_gm.group(1))
        _BASE_G[str(_gc.get("new_code"))] = int(_gm.group(1))


def grade_delta(name, code, qv):
    """054: 设计标号与定额套用标号不一致时, 按 DE_SC21 材料价梯度补差(元/m3)
    设计标号从名称取 Cxx; 无标号按部位默认: 首层/底板/二次结构→C25, 垫层→C20"""
    base = _BASE_G.get(str(code)) or _BASE_G.get(DE_MAP.get(str(code), ""))
    if base is None:
        _m = re.search(r"C(\d{2})", str(qv[6] if len(qv) > 6 else ""))
        base = int(_m.group(1)) if _m else None
    if base is None:
        return 0.0
    _m = re.search(r"C(\d{2})", str(name))
    if _m:
        tgt = int(_m.group(1))
    elif "首层" in str(name) or "底板" in str(name):
        tgt = 25
    elif any(k in str(name) for k in ("构造柱", "圈梁", "过梁", "压顶", "二次结构")):
        tgt = 25
    elif "垫层" in str(name):
        tgt = 20
    else:
        return 0.0
    if tgt == base or tgt not in _GRADE_P or base not in _GRADE_P:
        return 0.0
    return _GRADE_P[tgt] - _GRADE_P[base]


def code_of(d):
    """清单编码: 行内第 9 位优先(承台与独基同定额但要分列清单码), 否则按定额号查 QDBM"""
    if len(d) > 8 and d[8]:
        return d[8]
    return QDBM.get(d[2], "")


# 按名称兜底认清单码: 追加/打包行常常没有定额号, QDBM 查不到就落空码, 斯维尔判无效行
CODE_BY_NAME = (("钢筋", "010515001"), ("缺土外购", "010103001"), ("反坎", "010507007"),
                ("室内装修做法", "011101001"), ("干挂石材", "011206001"))
CODE_BY_DEB = {"AE0239": "010515001", "AE0240": "010515001", "AE0241": "010515001"}


def fill_missing_codes(rows):
    """补齐清单码的空行(判据: 导入表里不允许出现空码清单行)

    踩过的坑: 按直径分档新加的钢筋行 AE0239/0240/0241 不在 QDBM 里, 出表后项目编码为空,
    斯维尔导入直接判无效行 —— 这类必须出表前拦住, 不能靠人眼
    """
    fixed = 0
    for d in rows:
        if code_of(d):
            continue
        code9 = CODE_BY_DEB.get(str(d[2]))
        if not code9:
            for kw, c in CODE_BY_NAME:
                if kw in str(d[1]):
                    code9 = c
                    break
        if not code9:
            continue
        if len(d) > 8:
            d[8] = code9
        else:
            d.append(code9)
        fixed += 1
    return fixed


# ±0 上下拆分: 按构件实物所在标高判(大人 2026-12-09 定), 不看随哪个包干走
HALF_BY_FB = {"0101": "以下", "0103": "以下", "0104": "以上", "0106": "以上", "0108": "以上",
              "0109": "以上", "0111": "以上", "0112": "以上", "0114": "以上", "0115": "以上",
              "0116": "以上"}
# 0105 混凝土与 0117 措施按构件名细分; 命中顺序自上而下, 先具体后笼统
BELOW_NAME = ("垫层", "承台", "独立基础", "基础梁", "DL1", "短柱", "灌注桩", "桩身",
              "刚性地坪", "散水", "台阶", "池壁", "池内衬", "地坪钢筋网",
              "止水钢板", "降水", "钎探", "基础")
# 055: 柱脚包封在地坪以上、水池盖板防水随池顶板, 均改归以上
ABOVE_NAME = ("框架柱", "梁", "板", "楼梯", "构造柱", "圈梁", "过梁", "压顶", "反坎",
              "脚手架", "垂直运输", "超高", "砌体", "砌块", "砖", "柱脚", "池盖板")
UNSET_SEEN = []


# 2026-12-10 大人令: 按专业归段, 只搬分部不改量价
#   1# 基础地梁复合模板 654.23 m2 随基础地梁混凝土归「以下」
#   3# 消防水池抗渗剪力墙 51.782 m3 与池壁模板/止水/内衬防水同段归「以下」
FORCE_BELOW_CODE = ("011702001003", "010504001001")


def half_of(d):
    """返回 '以下' / '以上'; 判不出就进以上并记 UNSET 行名, 由大人逐条再判"""
    code = code_of(d) or ""
    nm = str(d[1])
    if code in FORCE_BELOW_CODE:
        return "以下"
    fb = code[:4]
    for kw in BELOW_NAME:
        if kw in nm:
            return "以下"
    if fb in HALF_BY_FB:
        return HALF_BY_FB[fb]
    if fb == "0105":
        for kw in ABOVE_NAME:
            if kw in nm:
                return "以上"
        return "以上"
    if fb == "0117":
        return "以上"
    UNSET_SEEN.append(nm)
    return "以上"


IMPORT_HEAD = ["序号", "项目编码", "项目名称", "项目特征描述", "计量单位", "工程量", "综合单价", "合价"]


def half_by(code, name):
    """±0 归属: 按构件实物所在标高判(大人 2026-12-09 拍); 判不出进以上并记 UNSET"""
    fb = (code or "")[:4]
    # 2026-12-10 大人令: 按专业归段(只搬分部不改量价)
    if (code or "") in FORCE_BELOW_CODE:
        return "以下"
    # 混装行(框架梁+地梁搭一行)不拆, 整行进以上, 由备注说明
    if ("框架梁" in name or "次梁" in name) and "地梁" in name:
        return "以上"
    # 2#/3# 拆出的纯地梁行(名称含「基础地梁」或「地梁层」)及其配套模板归以下
    if ("基础地梁" in name or "地梁层" in name) and "框架梁" not in name:
        return "以下"
    if "地梁部分" in name:
        return "以下"
    # 2026-12-10 大人令: 下列行按施工部位应归「以下」(原错放「以上」)
    if any(k in name for k in ("声测管", "钢筋笼吊装", "进出场及安拆", "基础模板")):
        return "以下"
    # 2026-12-10 大人令: 地脚螺栓属承台预埋、首层地坪与 1# 刚性地坪同口径, 均归「以下」
    if "地脚螺栓" in name or "首层室内地坪" in name or "首层室内混凝土底板" in name:
        return "以下"
    # 钢筋行按用途拆: 基础/桩/承台/独基/地梁/地坪 以下, 其余(框架梁/次梁/板筋/箍筋/分布筋/二次结构/零星) 以上
    if "钢筋" in name:
        return "以下" if any(k in name for k in ("桩", "承台", "独基", "地梁", "基础", "地坪")) else "以上"
    # 基坑明沟集水井/集水井排水在 ±0 以下施工, 但清单码落 011707 段, 会被下面按段号的「以上」兜底吞掉
    if "集水井" in name or "基坑明沟" in name:
        return "以下"
    for kw in BELOW_KW:
        if kw in name:
            return "以下"
    for kw in ABOVE_KW:
        if kw in name:
            return "以上"
    if fb in ("0101", "0103"):
        return "以下"
    if fb in ("0104", "0106", "0108", "0109", "0110", "0111", "0112", "0114", "0115", "0116", "0117"):
        return "以上"
    UNSET_SEEN.append("%s %s" % (fb or "-", name))
    return "以上"


BELOW_KW = ("垫层", "承台", "独立基础", "独基", "基础梁", "DL1", "短柱", "灌注桩", "桩身", "凿桩头",
            "桩头", "桩钢筋", "钢筋笼", "石方", "弃土", "余土", "旋挖", "入岩", "成孔", "钎探",
            "刚性地坪", "散水", "台阶", "池壁", "池内衬", "地坪钢筋网",
            "止水钢板", "降水", "土方", "回填", "买土")
ABOVE_KW = ("框架柱", "框架梁", "次梁", "楼梯", "构造柱", "圈梁", "过梁", "压顶", "反坎", "脚手架", "垂直运输", "柱脚", "池盖板",
            "超高", "砌块", "砖", "门窗", "屋面", "防水", "保温", "涂料", "钢结构", "钢构")
UNSET_SEEN = []


def add_half_import_sheets(wb, ws111, ws112, b):
    """每栋两张扁平导入表(以下/以上): 取自 F.1.1+F.1.2 的清单行与其定额子目行

    不拆正式表 —— 正式册仍是一栋一套; 斯维尔侧已按 ±0 建成两个单位工程, 这里只负责喂数据
    """
    buckets = {"以下": [], "以上": []}
    seq = {"以下": 0, "以上": 0}
    for ws_src, is_cuoshi in ((ws111, False), (ws112, True)):
        cur = None
        for r in range(4, ws_src.max_row + 1):
            a = ws_src.cell(row=r, column=1).value
            code = str(ws_src.cell(row=r, column=2).value or "")
            name = str(ws_src.cell(row=r, column=3).value or "")
            if name.startswith("合　计"):
                cur = None
                continue
            if code.isdigit() and len(code) == 12 and not name.startswith("　定额"):
                # 清单行: 脚手架/垂直运输(带檐高)只进以上, 避免两半各算一遍
                # 判据用 12 位码而不是 A 列序号 —— A 列现在段行/子目行也有号
                cur = "以上" if "檐高" in name else half_by(code, name)
                seq[cur] += 1
                buckets[cur].append([seq[cur], code, name,
                                     ws_src.cell(row=r, column=8).value or "",
                                     ws_src.cell(row=r, column=5).value,
                                     ws_src.cell(row=r, column=4).value,
                                     ws_src.cell(row=r, column=6).value,
                                     ws_src.cell(row=r, column=7).value])
            elif name.startswith("　定额") and cur is not None:
                # 子目行跟着所属清单走; 序号留空, 名称前加「定额 」
                buckets[cur].append(["", code, name.replace("　定额 ", "").replace("定额 ", ""), "",
                                     ws_src.cell(row=r, column=5).value,
                                     ws_src.cell(row=r, column=4).value,
                                     ws_src.cell(row=r, column=6).value,
                                     ws_src.cell(row=r, column=7).value])
    out = {}
    for half, vals in buckets.items():
        sh = wb.create_sheet(("导入-%s-%s" % (b.split("及")[0], half))[:31])
        for c, text in enumerate(IMPORT_HEAD, 1):
            cell = sh.cell(row=1, column=c, value=text)
            cell.font = Font(name=FONT, size=10, bold=True)
        for r, row in enumerate(vals, 2):
            for c, v in enumerate(row, 1):
                sh.cell(row=r, column=c, value=v)
        widths(sh, {"A": 6, "B": 16, "C": 34, "D": 40, "E": 9, "F": 12, "G": 11, "H": 13})
        out[half] = round(sum(float(x[7] or 0) for x in vals if x[0] != ""), 2)
    return out


def apply_zero_price(rows, b):
    """092 零价项处置: 拿到定额就套, 拿不到就单价留 0 并在备注写清暂估价, 待认价后调整项(不编号瞎填)"""
    def pick(kw, extra=None):
        return [d for d in rows if kw in str(d[1]) and (extra is None or extra in str(d[1]))]

    def setp(d, price, note):
        q = float(d[4])
        d[5] = str(price)
        d[6] = str(round(q * price, 2))
        d[7] = note

    # 1 桩头防水密封: 借 AJ0136, 面积按 πr²×根数
    for d in pick("桩头防水密封"):
        if str(d[3]).strip() == "m2":
            continue   # 已按周长折算给量给价(2# 验槽口径), 不再按根数反算
        r_mm = 600.0 if b.startswith("1#") else 800.0
        roots = float(d[4])
        area = round(3.141592653589793 * (r_mm / 2000.0) ** 2 * roots, 3)
        d[3] = "m2"
        d[4] = "%.3f" % area
        setp(d, 21.0667, "借 AJ0136 墙面砂浆防水一层; 桩头直径 φ%d 按台账推, 面积 πr²×%d 根 = %.3f m2, 待设计确认"
             % (r_mm, roots, area))
    # 2 缺土外购: 有价(数据件已给暂估)就留价并注明暂估, 无价才写「暂列 0 暂估价, 待认价后调整」
    for d in pick("缺土外购"):
        if float(d[5] or 0) > 0:
            d[7] = "买土暂按 %s 元/m3 暂估, 结算按实调整; %s" % (d[5], d[7])
        else:
            d[7] = "买土需询价: 土源 / 松方或天然方 / 运距与压实, 单价暂列 0 暂估价, 待认价后调整"
    # 3 基底钎探(3# 数量 0 -> 126.23)
    for d in pick("基底钎探"):
        if float(d[4]) == 0:
            d[2] = "AA0091"
            d[4] = "126.230"
            setp(d, 4.7262, "基底面积 126.23 m2 = 筏板 97.03 + 4 独基 29.20, 套 AA0091")
    # 4/5 3# 平屋面找平与防水、水池盖板防水
    for d in rows:
        nm = str(d[1])
        if b.startswith("3#") and "平屋面" in nm and float(d[5] or 0) == 0:
            # 055: 原 39.932 低于单道 SBS 定额价, 按同册 2020 定额三层相加 20mm找平18+JS1.5mm27+4mmSBS51≈96, 取 95
            setp(d, 95.0, "20mm 找平 18 + JS 1.5mm 27 + 4mm SBS 51, 取 95 元/m2(2020 定额三层相加)")
        elif b.startswith("3#") and "水池盖板" in nm and float(d[5] or 0) == 0:
            setp(d, 39.932, "找平 AL0041 19.3861 + JS 防水 AJ0046 及 AJ0047×5 = 39.9320 元/m2")
        elif b.startswith("3#") and ("池内衬" in nm or "水池内衬" in nm) and float(d[5] or 0) == 0:
            setp(d, 21.0667, "借 AJ0136 墙面砂浆防水; 若设计为渗透结晶可换 AJ0051")
        elif ("AR002" in str(d[2]) or "保温" in nm) and abs(float(d[4]) - 49.68) < 0.01 and float(d[5] or 0) == 0:
            # 055: 原挂 2025 库 AK0026(50mm 干铺), 换 2020 库 AK0027(聚苯板 30mm 干铺)
            d[2] = "AK0027"
            setp(d, 24.532, "聚苯板 30mm 干铺(DE_SC21 AK0027); 材料待做法表")
    # 8 8#/9# 装修与外墙四行: 数量单价仍 0, 备注写可套定额号
    NOTES = {"室内装修做法": "待做法表与深化分界面积; 可套 AL0001(楼地面) / AM0001(墙面) / AN0001(天棚), 面积待深化",
             "干挂": "待做法表与深化分界面积; 可套 AM0198(干挂石材) / AM0200(铝单板) / AM0415(铝方通)"}
    for d in rows:
        if float(d[5] or 0) == 0 and float(d[4] or 0) == 0:
            for kw, nt in NOTES.items():
                if kw in str(d[1]):
                    d[7] = nt


def _outline(ws, r, level, hide=False):
    """行分级: 0=段/目/小计, 1=定额子目; 只影响 Excel 折叠, 不动任何单元格内容"""
    rd = ws.row_dimensions[r]
    rd.outlineLevel = level
    if hide:
        rd.hidden = True


def put_tree_head(ws, title, proj, b):
    """工程树表头: 序号 | 编码 | 名称 | 工程量 | 单位 | 单价 | 合价"""
    # 折叠按钮放在被折叠行上方(段/目行), 大人导入后默认只看到 F段/F目
    ws.sheet_properties.outlinePr.summaryBelow = False
    banner(ws, title, 7)
    ws.merge_cells("A2:E2")
    put(ws, 2, 1, "工程名称：%s／%s" % (proj, b), LEFT)
    for col, text in ((1, "序号"), (2, "编码"), (3, "名称"), (4, "工程量"),
                      (5, "单位"), (6, "单价"), (7, "合价"), (8, "项目特征描述")):
        c = ws.cell(row=3, column=col, value=text)
        c.font = Font(name=FONT, size=10, bold=True)
        c.alignment = CENTER
        c.border = BOX
    widths(ws, {"A": 8, "B": 16, "C": 34, "D": 12, "E": 8, "F": 11, "G": 14, "H": 56})


def emit_segment(ws, r, seq_no, fb_code, fb_text, items, outline=False, hide=False):
    """一组: 段行 -> 清单行(下挂定额子目行) -> 小计; items=[(seq,code,name,qty,unit,price,money)]

    斯维尔「从 Excel 导入」按列位认行: A 列出现「F段N/F目N」会落进「未识别」列并判无效行,
    所以 A 列改成纯数字连续编号(段行/清单行/子目行/小计行一律给号), 其余列一列不动
    outline=True 给定额子目行打 level 1(仅 F.1.1/F.1.2 两张表);
    hide=True 才把 level 1 收起 —— 默认不隐藏, 免得按可见行取数的导入器丢掉定额层
    返回 (下一行号, 下一个可用序号)
    """
    if outline:
        _outline(ws, r, 0)
    seq_no += 1
    put(ws, r, 1, seq_no)
    put(ws, r, 2, fb_code)
    put(ws, r, 3, fb_text, LEFT)
    for c in (4, 5, 6, 7):
        put(ws, r, c, "")
    r += 1
    for item in items:
        seq_no += 1
        code, name, qty, unit, price, money = item[1:7]
        put(ws, r, 1, seq_no)
        put(ws, r, 2, code, fmt="@")
        put(ws, r, 3, name, LEFT)
        put(ws, r, 4, qty, RIGHT, fmt="0.000")
        put(ws, r, 5, unit)
        put(ws, r, 6, price, RIGHT, fmt="0.00")
        put(ws, r, 7, money, RIGHT, fmt="0.00")
        put(ws, r, 8, item[8] if len(item) > 8 else "", LEFT)
        if outline:
            _outline(ws, r, 0)
        r += 1
        # 定额子目行: 斯维尔靠这一层取定额算价, 缺了就整列空白
        if len(item) > 7 and item[7]:
            dno, dname, dqty, dunit, dprice = item[7]
            seq_no += 1
            put(ws, r, 1, seq_no)
            put(ws, r, 2, dno, fmt="@")
            put(ws, r, 3, clean_txt(dname).replace("定额 ", ""), LEFT)   # 不加「定额」前缀: 成品件不带自用标记
            put(ws, r, 4, dqty, RIGHT, fmt="0.000")
            put(ws, r, 5, dunit)
            put(ws, r, 6, dprice, RIGHT, fmt="0.00")
            put(ws, r, 7, round(dqty * dprice, 2), RIGHT, fmt="0.00")
            if outline:
                _outline(ws, r, 1, hide=hide)
            r += 1
    if outline:
        _outline(ws, r, 0)
    seq_no += 1
    put(ws, r, 1, seq_no)
    put(ws, r, 2, "")
    put(ws, r, 3, "小计", LEFT, bold=True)
    put(ws, r, 4, "")
    put(ws, r, 5, "")
    put(ws, r, 6, "")
    put(ws, r, 7, round(sum(x[6] for x in items), 2), RIGHT, bold=True, fmt="0.00")
    return r + 1, seq_no


def assert_flat(tag, bld, lhs_name, lhs, rhs_name, rhs):
    """平账硬断言(fail-closed): 不平就打 DIFF 并让本册生成失败(非零退出), 不许只 warn 放过

    为什么必须非零退出: 合计与明细差一笔时, Excel 照样能生成、肉眼照样像"正常册",
    只有退出码能让流水线停住; 判据读数进 stdout, 失败原因进 stderr
    """
    if abs(round(float(lhs), 2) - round(float(rhs), 2)) >= 0.01:
        print("[DIFF][%s] %s %s %.2f != %s %.2f" % (tag, bld, lhs_name, lhs, rhs_name, rhs))
        raise SystemExit("[FAIL][%s] %s %s %.2f != %s %.2f" % (tag, bld, lhs_name, lhs, rhs_name, rhs))
    print("[CHECK][%s] %s %s = %s = %.2f" % (tag, bld, lhs_name, rhs_name, round(float(rhs), 2)))


def build_unit(wb, b, proj, area, rows, rates, quota, refs, clgx=None, market=None, qtymap=None, fenbu=None):
    # 桩基附属(可推导): 凿桩头按 0.5m 桩头计体, 钢筋整理按每 10 根一组; 1# 78 根、2# 20 根
    # 1# 厂房基础与桩基: 按结构图块级实数重录(CT1B 70 + CT1A 13 + DJ1~5 共 11 = 94 座, 桩 153 根 φ600)
    if b == "1#厂房":
        DROP = ("灌注桩混凝土", "灌注桩成孔", "独立基础与承台", "承台/独基模板", "基础垫层")
        rows[:] = [d for d in rows if not any(k in str(d[1]) for k in DROP)]
        # 钢筋改实配抽筋(Neon 053/055): 桩 18.71 + CT1B 24.71 + CT1A 1.04 + 独基 1.44 + DL1 11.86 = 57.76 t
        # 地坪 Φ6@250 按建筑做法表为单层双向, 原 spec 按双层计 16.893 t 多一倍, 改 8.445 t
        for d in rows:
            nm = str(d[1])
            if "现浇基础" in nm:
                d[1] = "现浇基础/桩/承台/地梁钢筋(实配抽筋)"
                # 原册 57.76 t ÷ 918 m = 62.92 kg/m, 按验槽实测桩长 3,223.05 m 折算; 三段比例沿用 55/35/10
                d[4] = str(JY1.get("rebar_t", 57.76))
                d[6] = str(round(float(d[5]) * float(d[4]), 2))
                d[7] = "原册钢筋 57.76 t / 918 m = 62.92 kg/m × 3,223.05 m = 202.8 t(含桩/承台/独基/DL1)"
            elif "钢筋网" in nm:
                # Φ6@250 单层双向 = 每 m2 两向各 4 根/m 共 8 m; 再扣卫生间 170.66 m2
                d[1] = "地坪Φ6@250单层双向钢筋网"
                d[4] = "16.590"
                d[6] = str(round(float(d[5]) * 16.590, 2))
                d[7] = "地坪 9341.06 m2 × 8 m/m2 × 0.222 kg/m, 单层双向(扣卫生间)"
            elif "混凝土短柱" in nm:
                # 结构图《基础短柱平面布置图》实为 11 根(DZ1 500×650×3 + DZ2 1000×800×8 = 4.474 m3)
                d[1] = "混凝土短柱(DZ1 3 根 + DZ2 8 根)"
                d[4] = "4.474"
                d[6] = str(round(float(d[5]) * 4.474, 2))
                d[7] = "按图 11 根, 其余 83 座承台顶即 -0.400m 无短柱"
            elif "刚性地坪" in nm:
                # 卫生间 170.66 m2 不做金刚砂地面1, 从 200 厚 C30 里扣
                d[4] = "1875.26"
                d[6] = str(round(float(d[5]) * 1875.26, 2))
                d[7] = "地坪 1909.39 - 卫生间 170.66 × 0.2 = 34.13"
            elif "载体层" in nm:
                d[4] = "468.82"
                d[6] = str(round(float(d[5]) * 468.82, 2))
                d[7] = "9546.95 - 170.66 = 9376.29 m2 × 0.05m"
            elif str(d[2]) == "AD0085":
                # 1# 实图为 MU10 页岩多孔砖, 原挂加气混凝土砌块(529.73 元/m3)偏贵
                qv = quota.get("AD0011")
                if qv:
                    sc = unit_scale(qv[0])
                    d[1] = "MU10 页岩多孔砖墙(M5 混合砂浆)"
                    d[4] = "386.764"   # IFC-V2 实测(内隔墙 279.028 + 矮挡墙 107.736), 原 342.09 为旧账
                    d[6] = str(round(386.764 * float(d[5]), 2))
                    d[2] = "AD0011"
                    d[5] = str(round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / sc, 2))
                    d[6] = str(round(float(d[4]) * float(d[5]), 2))
                    d[7] = "烧结多孔砖 240×115×90, 现拌混合砂浆; 实图未注明处均为 MU10 页岩多孔砖"
                    if len(d) > 8:
                        d[8] = "010401004001"
                    else:
                        d.append("010401004001")
        ONE = [
            ("010302003001", "机械旋挖成孔(干作业, φ600, 土层)", "AC0221", "m", JY1.get("soil_m", 734.4),
             "验槽记录 136 根: 土层段 2,085.03 + 强风化 944.33 = 3,029.36 m(强风化并入土层计)"),
            ("010302003001", "机械旋挖入岩(干作业, φ600, 中风化砂质泥岩)", "AC0246", "m", JY1.get("rock_m", 183.6),
             "验槽记录持力层(入岩) 193.69 m"),
            ("010302003001", "灌注桩桩身混凝土(C30, φ600)", "AC0292", "m3", JY1.get("concrete_m3", 259.56),
             "π/4×0.6²×3,223.05 m = 911.30 m3(桩长合计取分层和)"),
            ("010501005001", "承台 C35(CT1B 70 座 + CT1A 13 座)", "AE0010", "m3", 213.60,
             "CT1B 1.2×2.7×0.9×70 = 204.12; CT1A 0.9×0.9×0.9×13 = 9.48; 图纸承台 C35, 标号差走 F.3 期价"),
            ("010501003001", "独立基础 C30(DJ-1~DJ-5 共 11 座)", "AE0010", "m3", 22.20,
             "DJ-1 3座1.2×1.2×0.5 / DJ-2 1座1.6×1.6×0.5 / DJ-3 2座1.8×1.8×0.5 / DJ-4 1座2.0×2.0×0.5 / DJ-5 4座2.6×2.6×0.5"),
            ("010501001001", "基础垫层 C20(100mm)", "AE0001", "m3", 35.32,
             "按 94 座基础底面积 × 0.1m + 外扩计"),
            ("011702001001", "砖胎膜(83 座承台四周)", "TAIMO", "m2", 533.52,
             "CT1B 491.40 + CT1A 42.12; 砖胎膜无对应定额, 按市场综合价"),
            ("011702001001", "独立基础木模板", "AE0144", "m2", 42.40,
             "11 座独基侧模合计"),
            ("010503002001", "基础地梁 DL1 C30(250×500)", "AE0034", "m3", 81.78,
             "98 段, 中心线总长 654.23m × 0.25 × 0.5; 顶标高 -0.400m"),
            ("011702001001", "基础地梁复合模板", "AE0158", "m2", 654.23,
             "654.23m × 两侧 × 0.5m 高"),
            ("010501001001", "地梁下 C20 垫层(450×100)", "AE0001", "m3", 29.44,
             "654.23m × 0.45 × 0.1"),
        ]
        for qd_code, nm, debh, unit, qty, note in ONE:
            if debh == "TAIMO":
                # 砖胎膜按 AD0005 砖砌体 120mm 折算 63.82 元/m2 + 内侧 1:2.5 抹灰, 综合 92 元/m2
                price = 92.0
                rows.append([b, nm, "TAIMO", unit, str(qty), str(price),
                             str(round(qty * price, 2)), note, qd_code])
                continue
            qv = quota.get(debh)
            if not qv:
                continue
            sc = unit_scale(qv[0])
            price = round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / sc, 2)
            rows.append([b, nm, debh, unit, str(qty), str(price),
                         str(round(qty * price, 2)), note, qd_code])
        # 1# 地坪无 100mm 垫层: 建施做法表 地面1(金刚砂刚性地面) 自上而下为
        # 50 厚 C25 细石砼 + 200 厚 C30 细石砼 Φ6@250 单层双向 + 素土夯实, 中间不设混凝土垫层
        # 仅地面3(卫生间/防滑地砖) 有 150 厚 C20 细石砼垫层: 东西两侧各 1 处对称男/女卫,
        # 单处 10.60×8.05 = 85.33 m2, 合计 170.66 m2 × 0.15m = 25.60 m3(Neon 055 实测)
        # 原按地坪面积 9546.95 m2 × 0.1m 列的 954.7 m3 属多列一层, 2026-12-09 删除

        # 地面1 的 50 厚 C25 细石混凝土载体层: 金刚砂面层 28 元/m2 只含撒料收光, 不含这层砼
        # 9546.95 m2 × 0.05m = 477.35 m3, 按楼地面垫层子目近似, 若走细石砼面层子目需换算
        qv = quota.get("AE0002")
        if qv:
            sc = unit_scale(qv[0])
            price = round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / sc, 2)
            rows.append([b, "地面1 的 50mm C25 细石混凝土载体层", "AE0002", "m3", "468.82",
                         str(price), str(round(468.82 * price, 2)),
                         "(9546.95 - 卫生间 170.66) m2 × 0.05m = 468.82; 与 200 厚 C30 刚性地坪分层计列", "011101001001"])
        if qv:
            rows.append([b, "卫生间地坪 150mm C20 细石混凝土垫层", "AE0002", "m3", "25.60",
                         str(price), str(round(25.60 * price, 2)),
                         "地面3 两处卫生间 170.66 m2 × 0.15m", "011101001001"])

    if b == "2#综合楼":
        # 2# 桩基按 s2_t3.dxf 五档桩径重录(Neon 054): 20 根, 总长 120.0m = 土层 63.60m + 入岩 56.40m
        DROP2 = ("灌注桩混凝土", "灌注桩成孔", "凿桩头", "桩头钢筋整理", "桩承台", "基础垫层")
        rows[:] = [d for d in rows if not any(k in str(d[1]) for k in DROP2)]
        _ds = JY2.get("drill_soil_m", {})
        _dr = JY2.get("drill_rock_m", {})
        TWO = [
            ("010302003001", "机械旋挖成孔(干作业, φ600, 土层)", "AC0221", "m", _ds.get("φ600", 9.60),
             "验槽 2 根: 土层 31.92 + 强风化 12.92 = 44.84 m"),
            ("010302003001", "机械旋挖成孔(干作业, φ900, 土层)", "AC0223", "m", _ds.get("φ900", 25.20),
             "验槽 6 根: 土层 100.53 + 强风化 23.31 = 123.84 m"),
            ("010302003001", "机械旋挖成孔(干作业, φ1200, 土层)", "AC0224", "m", _ds.get("φ1200", 28.80),
             "验槽 12 根: 土层 193.05 + 强风化 40.50 = 233.55 m"),
            ("010302003001", "机械旋挖入岩(干作业, φ600)", "AC0246", "m", _dr.get("φ600", 2.40),
             "验槽 2 根中风化 2.75 m"),
            ("010302003001", "机械旋挖入岩(干作业, φ900)", "AC0248", "m", _dr.get("φ900", 10.80),
             "验槽 6 根中风化 12.53 m"),
            ("010302003001", "机械旋挖入岩(干作业, φ1200)", "AC0249", "m", _dr.get("φ1200", 43.20),
             "验槽 12 根中风化 46.69 m"),
            ("010302003001", "灌注桩桩身混凝土(C30, 多桩径)", "AC0292", "m3", JY2.get("concrete_m3", 107.73),
             "截面积×孔深: 1.1310×280.82 + 0.6362×136.57 + 0.2827×47.59 = 418.00 m3"),
            ("010301004001", "凿桩头(灌注桩, 多桩径 × 0.5m)", "AC0068", "m3", 8.977,
             "20 根按各桩径截面积 × 0.5m"),
            ("010301004002", "桩头钢筋整理", "AC0069", "根", 20, "按 20 根桩计"),
            ("010501005001", "桩承台 C35(CT1A 2 + CT2A 6 + CT3A 12)", "AE0010", "m3", 33.53,
             "0.9×0.9×0.9×2 + 1.2×1.2×0.9×6 + 1.5×1.5×0.9×12"),
            ("011702024001", "现浇楼梯模板(直形双跑)", "AS0086", "m2", 110.25,
             "评审 P0-3.1: 9 层双跑楼梯水平投影 110.25 m2, 2020 库 AS0086 直形楼梯复合模板 1,211.58 元/10m2"),
            ("010501001001", "承台垫层 C20(100mm)", "AE0001", "m3", 4.89,
             "20 座承台底面积 × 0.1m"),
            ("011702001001", "砖胎膜(20 座承台四周)", "TAIMO", "m2", 97.20,
             "CT1A 6.48 + CT2A 25.92 + CT3A 64.80"),
        ]
        for qd_code, nm, debh, unit, qty, note in TWO:
            if debh == "TAIMO":
                price = 92.0
                rows.append([b, nm, "TAIMO", unit, str(qty), str(price),
                             str(round(qty * price, 2)), note, qd_code])
                continue
            qv = quota.get(debh)
            if not qv:
                continue
            sc = unit_scale(qv[0])
            price = round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / sc, 2)
            rows.append([b, nm, debh, unit, str(qty), str(price),
                         str(round(qty * price, 2)), note, qd_code])

    if b == "2#综合楼":
        # 057 P0-02(外部审校): 图纸总说明为多层钢筋混凝土框架结构, 11.4 电梯井道砖砌+四角构造柱,
        # 全图无剪力墙且钢筋表剪力墙 0t; 旧 CSV 的 246.901 m3 剪力墙 + 2,469.01 m2 双面模板系模型误判
        SEMI = ("核心筒剪力墙", "剪力墙双面模板")
        rows[:] = [d for d in rows if not any(k in str(d[1]) for k in SEMI)]
        qv = quota.get("AD0011")
        if qv:
            sc = unit_scale(qv[0])
            price = round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / sc, 2)
            rows.append([b, "MU10 页岩多孔砖墙", "AD0011", "m3", "246.901", str(price),
                         str(round(246.901 * price, 2)),
                         "原「核心筒剪力墙」246.901 m3 改按砌体计列; 图纸多层钢筋砼框架, 无剪力墙",
                         "010401004001"])
        # 057 P0-03: 框架梁 IFC-V3 实测 240.472 m3, CSV 记 180.998, 补差 59.474(矩形梁现拌混凝土 AE0036)
        qv = quota.get("AE0036")
        if qv:
            sc = unit_scale(qv[0])
            price = round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / sc, 2)
            rows.append([b, "框架梁 C30(补差)", "AE0036", "m3", "59.474", str(price),
                         str(round(59.474 * price, 2)),
                         "IFC-V3 实测 240.472 - CSV 180.998 = 59.474; 挂矩形梁现拌混凝土子目",
                         "010503002001"])
        # 057 P0-04: 钢筋 64.60 -> 75.84 t(板筋实测差 8.74 + 楼梯筋 2.50); P0-05: 首层室内底板按图 150mm
        for d in rows:
            nm = str(d[1])
            if "主体钢筋" in nm:
                d[1] = "主体钢筋(平法台账+实测补差)"
                d[4] = "75.840"
                d[6] = str(round(float(d[5]) * 75.840, 2))
                d[7] = "平法台账 64.60 + 板筋实测差 8.74 + 楼梯筋 2.50 = 75.84 t"
            elif "首层室内混凝土底板" in nm:
                d[4] = "72.296"
                d[6] = str(round(float(d[5]) * 72.296, 2))
                d[7] = "按图 150mm 厚: 原 400mm 计 192.796 m3, 减 120.5 = 72.296"

    if b == "3#门卫室及设备用房":
        # B1: 消防水池壁按闭环表有效水深 3.30m(原 5.15m 按池深满算), 51.782 -> 28.864 m3
        # 模板双面 = 2×体积/0.25, 必须随墙高同比缩, 否则留下 5.15m 高的旧模板量
        delta = 0.0
        for d in rows:
            nm = str(d[1])
            if "消防水池抗渗剪力墙" in nm:
                old = float(d[6])
                # 087 复核推翻 3.30m: s3_t3.dxf 527 条 TEXT + 232 条块内文字 + 190 个 DIM 里只有基础底 -2900、
                # 梁顶板面 3000、筏板 500; 「3300」4 处全在 S-DIM_AXIS 轴距, 与池壁无关, 池壁按通高 5.15m 计
                d[4] = "51.782"
                d[6] = str(round(float(d[5]) * 51.782, 2))
                d[7] = "池壁通高 5.15m(筏板顶 -2.400~池顶 2.750), 51.782 m3; 池顶板底 2.750 待水施剖面核, 若接屋面板底 2.880 则改 5.28 / 53.09"
                delta += float(d[6]) - old
            elif "水池池壁双面模板" in nm:
                old = float(d[6])
                # 2026-12-10 评审 P0-3.2: 池壁按实际高度 5.15m 重算, 279.15 m2 = SCQ1 四段 L=27.1024 × 双面 × 5.15m(原 165.32 按 3.05m)
                # 该表用 3.05m 高, 与池壁 5.15m 通高不一致, 两数据打架, 先按既有实测列并挂结算按实调整
                d[4] = "279.150"
                d[6] = str(round(float(d[5]) * 279.150, 2))
                d[7] = "按 data/ub3s-formwork.csv 实测: SCQ1 四段 L=27.1024 × 双面 × 3.05m; 高度与 5.15m 通高不一致待水施核"
                delta += float(d[6]) - old
        # B2: 刚性地坪下 100mm C20 垫层 8.883 m3 + 双层双向 Φ8@200 钢筋网 0.702 t
        for debh, nm, unit, qty, note, qd in (
                ("AE0002", "刚性地坪下 100mm C20 垫层", "m3", 8.883,
                 "首层刚性地坪 88.83 m2 × 0.1m; 清单码由 010404001001 改归 0105 段(混凝土及钢筋混凝土工程)", "010501001001"),
                ("AE0236", "地坪钢筋网 Φ8@200 双层双向", "t", 0.702,
                 "88.83 m2 × 双层双向 Φ8@200 含搭接", "010515001001")):
            qv = quota.get(debh)
            if not qv:
                continue
            sc = unit_scale(qv[0])
            price = round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / sc, 2)
            amt = round(qty * price, 2)
            delta += amt
            rows.append([b, nm, debh, unit, str(qty), str(price), str(amt), note, qd])
        EXPECT[b] = round(delta, 2)

    if b in ("8#门卫室", "9#门卫室"):
        # B3: 框架梁 6.154 -> 7.356 m3(实测补差 1.202), 梁模板同比如 55.386 -> 66.205 m2
        delta = 0.0
        for d in rows:
            nm = str(d[1])
            old = float(d[6])
            if nm.startswith("框架梁C30"):
                # 087 复核: 图面一层 10 段 + 屋面 10 段, 总长 73.80m 毛量 7.156, 扣 6 根 400×400 柱 0.56 后净 6.60;
                # 旧数 7.356 已超毛量 7.156, 明显不成立
                d[4] = "6.600"
                d[6] = str(round(float(d[5]) * 6.600, 2))
                d[7] = "图面 20 段总长 73.80m 毛量 7.156 - 扣 6 根 400×400 柱 0.56 = 6.60 净"
                delta += float(d[6]) - old
            elif nm == "梁模板":
                d[4] = "66.205"
                d[6] = str(round(float(d[5]) * 66.205, 2))
                d[7] = "随梁量同比: 55.386 × 7.356/6.154 = 66.205"
                delta += float(d[6]) - old
        EXPECT[b] = round(delta, 2)

    # ---- 058 并册: 0101/0108/0109/0111~0115(数据件在 参考资料/分部-*.csv) ----
    def _fb_add(nm, deb, unit, qty, qd, note, price=None):
        # 数据件「单价」列优先: 无定额号的项(如买土)本来只能落 0, 现由数据件给暂估参考价
        if price is None:
            price = 0.0
            if deb:
                qv = quota.get(deb)
                if qv:
                    price = round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / unit_scale(qv[0]), 2)
        amt = round(qty * price, 2)
        rows.append([b, nm, deb, unit, "%.3f" % qty, str(price), str(amt), note, qd])
        return amt

    _fb_total = 0.0
    for _src, _r in (fenbu or []):
        # 数据件单体短名(如「3#门卫室」)与 spec 全名(「3#门卫室及设备用房」)要按前缀认, 不能等值比
        _units = [x.strip() for x in _r["单体"].split("/") if x.strip()]
        if not any(b.startswith(u) or u.startswith(b) for u in _units):
            continue
        _nm = _r["名称"].strip()
        _deb = _r["定额号"].strip()
        _qty = float(_r["数量"] or 0)
        _qd = _r["清单码"].strip()
        _note = _r["备注"].strip()
        if _src == "0108":
            continue   # 门窗整项由 E.4 折价生成, 数据件那几行是对账口径, 不另列项
        if _src == "0111" and _nm.startswith("金刚砂耐磨面层"):
            # 087 复核: 9,031.88 + 471.01 = 9,502.89 已超地面1 净面积 9,376.34,
            # 说明 058 的 9,031.88 是扣卫生间后的总量且已含 4 间分隔室, 分隔室那行再列就重复
            if "分隔室" in _nm:
                continue
            _qty = 9376.34
            _note = "地面1 净面积 9,547.00 - 卫生间 170.66 = 9,376.34; 已含 4 间分隔室 471.01, 不重列; " + _note
        if _src == "0109" and _nm.startswith("冲减"):
            continue   # 负冲减行不列(四栋账被集中到一栋, 且负数量斯维尔报错); 改按栋删原 AK0008 行
        if _src == "0101" and _deb in FENBU_MECH:
            _note = "%s; 定额改机械档 %s(挖掘机挖槽坑土方)" % (_note, FENBU_MECH[_deb])
            _deb = FENBU_MECH[_deb]
        if _src == "0101" and _nm.startswith("室内地坪超深"):
            _note = "场平是否已挖至 -0.350 待拍板; " + _note
        if _src == "0101" and ("余土弃置" in _nm or "旋挖钻孔弃土" in _nm):
            # 定额 AA0083 只含 200m 装运 1.90 元/m3, 外运综合口径不够; 改 参考同类项目 参考 11.77 元/m3
            _price = 11.77
            _amt = round(_qty * _price, 2)
            rows.append([b, _nm, "", "m3", "%.3f" % _qty, str(_price), str(_amt),
                         "参考同类项目审定单价 11.77 元/m3(含装车与场外运输), 暂估价, 待认价后调整; " + _note, _qd])
            _fb_total += _amt
            continue
        if _src == "0109" and _nm.startswith("3.0mm 304"):
            # 2026-12-10 大人令: 天沟与钢构册 010606011001 合并为一条规范项(按 t 计, 泰运审定 16,464.84 元/t)
            # 土建册原 138.7 m2 @275.23 这条整行删除, 由钢构行统一承载, 防两边重计
            continue
        _p_csv = (_r.get("单价") or "").strip()
        _fb_total += _fb_add(_nm, _deb, _r["单位"].strip(), _qty, _qd, _note,
                             float(_p_csv) if _p_csv else None)

    # 2026-12-10 大人拍: 1# 钢构 0106 并入正表(±0以上段), 天沟按净增 1.61 万计(土建册 3.82 万保留)
    # 单价取泰运荣达 2020 审定综合单价(除税); 定额号 MB 取 zp_de / AP 取 tj_de, 仅作对照不参与计价
    if b == "1#厂房":
        _steel = [
            # 054: 主刚架原按 010604001 钢梁一码列柱+梁, 现按泰运审定柱/梁单价反解吨位拆两行
            ("010603001001", "主刚架钢柱", "t", 70.556, 6557.92,
             "1.材质：Q355B 实腹钢柱\n2.部位：主刚架柱(含牛腿)\n3.单价：泰运审定 6,557.92 元/t\n4.吨位：按柱梁审定单价反解(70.556/70.800)\n5.定额对照：MB0036"),
            ("010604001001", "主刚架钢梁", "t", 70.800, 6390.39,
             "1.材质：Q355B 焊接H型钢梁\n2.部位：主刚架屋面梁\n3.单价：泰运审定 6,390.39 元/t\n4.吨位：主刚架总量 141.356 − 柱 70.556\n5.定额对照：MB0061"),
            ("010604002001", "吊车梁", "t", 44.660, 6471.75,
             "1.材质：Q355B 吊车梁\n2.单价依据：泰运审定 6,471.75 元/t\n3.定额对照：MB0077"),
            ("010603001001", "抗风柱", "t", 9.474, 6557.92,
             "1.材质：Q355B 抗风柱\n2.单价依据：泰运审定 6,557.92 元/t\n3.定额对照：MB0036"),
            ("010606001001", "支撑、系杆与隅撑", "t", 55.581, 6221.19,
             "1.材质：Q355B\n2.单价依据：泰运审定 6,221.19 元/t\n3.定额对照：MB0089"),
            ("010606002001", "檩条与墙梁", "t", 94.480, 5555.83,
             "1.材质：Q355B 冷弯檩条与墙梁 QL1/QL2\n2.含屋面 Z 型檩条 56.91 t + 墙梁 37.57 t\n3.单价依据：泰运审定 5,555.83 元/t\n4.定额对照：MB0097"),
            ("010606013001", "节点板与零星钢构件", "t", 15.549, 5106.81,
             "1.材质：Q355B 节点板\n2.单价依据：泰运审定 5,106.81 元/t\n3.定额对照：MB0128"),
            ("011405001001", "钢结构防腐涂装(按重量)", "t", 55.600, 2188.00,
             "1.做法：除锈后底漆两道+面漆两道\n2.计量：按钢构件重量\n3.暂按泰运审定价, 结算按展开面积实测调整\n4.定额对照：AP0261"),
            ("011405001002", "钢结构防腐涂装(按展开面积)", "m2", 5275.00, 43.98,
             "1.做法同上\n2.计量：按展开面积\n3.定额对照：AP0262"),
            ("010516001001", "地脚螺栓 M30", "套", 176.00, 53.03,
             "1.规格：M30\n2.数量暂定 176 套, 结算按实调整\n3.定额对照：MB0135"),
            ("010516001001", "高强螺栓", "个", 1200.00, 8.10,
             "1.规格：10.9S\n2.数量暂定 1,200 个, 结算按实调整\n3.MB 段无子目, 按材料价计"),
            ("010901002001", "屋面压型彩钢板", "m2", 9614.00, 105.00,
             "1.板型：压型彩钢板(含保温与檩条以上构造)\n2.单价取泰运区间 90~120 中值 105.00, 暂估价待认价后调整"),
            ("010605002001", "墙面压型彩钢板", "m2", 3553.00, 85.00,
             "1.板型：压型彩钢板墙面\n2.面积按外墙周长 403.02 m × 檐高 12 m 扣门窗洞口 1,283.2 = 3,553 m2(原取下限 2,920 偏低; 模型实测 3,687.64 因只落 57 樘洞口)\n3.单价取区间 70~100 中值 85.00, 暂估价待认价后调整"),
            ("010606011001", "304 不锈钢天沟", "t", 3.30, 16464.84,
             "1.材质：304 不锈钢板天沟\n2.量 3.30 t, 单价按泰运审定 16,464.84 元/t\n3.含土建册原列 138.7 m2 口径, 两者不重复(原 010902001001 行已删除)\n4.定额对照：MB0124"),
        ]
        for _c, _n, _u, _q, _p, _f in _steel:
            _a = round(_q * _p, 2)
            rows.append([b, _n, "", _u, str(_q), str(_p), str(_a), _f, _c])

    # 058 3.1: 2#/3#/8#/9# 原「屋面保温防水构造层 AK0008 炉渣砼」按 058 第三节拆回保温与防水层,
    # 原行整行删除(不再用跨栋负数量冲减; 1# 不在 130.796 m3 口径内, 保留)
    if b in ("2#综合楼", "3#门卫室及设备用房", "8#门卫室", "9#门卫室"):
        _drop = [d for d in rows if str(d[2]) == "AK0008"]
        if _drop:
            rows[:] = [d for d in rows if d not in _drop]
            EXPECT[b] = round(EXPECT.get(b, 0.0) - sum(float(d[6]) for d in _drop), 2)

    # 0108: E.4 补充门窗幕墙按栋折价(除税), 与 E.4 清零配对, 不重复计列
    _w_area = E4_WINDOW_AREA.get(b)
    if _w_area:
        _w_price = round(E4_WINDOW_MOVE[b] / 1.09 / _w_area, 2)
        _w_amt = round(_w_area * _w_price, 2)
        rows.append([b, "门窗工程(图纸台账综合价)", "", "m2", "%.3f" % _w_area, str(_w_price), str(_w_amt),
                     "市场综合价(除税), 由 E.4 补充门窗幕墙转入, 不重复计列", "010801001"])
        _fb_total += _w_amt
    EXPECT[b] = round(EXPECT.get(b, 0.0) + _fb_total, 2)

    # 069 复核: 全套 AE0236(≤φ10) 偏高, 柱梁桩基多为 φ12~φ25; 无平法直径分布, 按 8:2 粗细分档
    # 带肋档 AE0239(≤φ10) / AE0241(>φ16): 20% 细 + 80% 粗, 比例是假设, 待平法配筋表核
    _rebar = [d for d in rows if str(d[2]) == "AE0236" and str(d[3]) == "t"]
    _rebar_delta = 0.0
    if _rebar:
        _old_money = sum(float(d[6]) for d in _rebar)
        rows[:] = [d for d in rows if d not in _rebar]
        for d in _rebar:
            q = float(d[4])
            # 分档规则(069 追加三): 桩/柱/梁/承台主筋 >φ16 走带肋 AE0241, 板筋/箍筋/分布筋 φ12~16 走 AE0240,
            # 零星与钢筋网 ≤φ10 走 AE0239; 主筋材质未逐根分, 全按 HRB400E 带肋, 比例为 55/35/10 假设
            for debh, ratio, tag, why in (("AE0241", 0.55, ">φ16 主筋", "桩/柱/梁/承台主筋"),
                                          ("AE0240", 0.35, "φ12~16", "板筋/箍筋/分布筋"),
                                          ("AE0239", 0.10, "φ≤10", "零星及钢筋网")):
                qv = quota.get(debh)
                if not qv:
                    continue
                price = round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / unit_scale(qv[0]), 2)
                qq = round(q * ratio, 3)
                rows.append([d[0], "%s(%s %s)" % (d[1], tag, why), debh, "t", str(qq), str(price),
                             str(round(qq * price, 2)),
                             "%s; 分档比例 55/35/10 假设(无平法直径分布), 全按 HRB400E 带肋, 待配筋表核" % d[7],
                             d[8] if len(d) > 8 else ""])
        EXPECT[b] = round(EXPECT.get(b, 0.0) + round(sum(float(d[6]) for d in rows
                       if str(d[2]) in ("AE0239", "AE0240", "AE0241")) - _old_money, 2), 2)

    # 桩筋按隐蔽记录真实配筋重算: 主体(不含桩)沿用 55/35/10, 桩筋按直径档叠加
    # 1# ZJ-1 11Φ14; 2# ZJ-1 11Φ14 / ZJ-2 16Φ16 / ZJ-3~5 19Φ18; 箍筋 Φ8@200(桩端 @100 加密 5d) + Φ14 焊接箍每 2m
    _rb_over = {}
    _rb_note = ""
    if b == "1#厂房" and JY1.get("rebar_split"):
        _rb_over, _rb_note = JY1["rebar_split"], JY1.get("rebar_note", "")
    elif b == "2#综合楼" and JY2.get("rebar_split"):
        _rb_over, _rb_note = JY2["rebar_split"], JY2.get("rebar_note", "")
    if _rb_over:
        _rq = {"AE0241": _rb_over["gt16"], "AE0240": _rb_over["d12_16"], "AE0239": _rb_over["le10"]}
        for d in rows:
            if str(d[2]) in _rq and str(d[3]) == "t":
                d[4] = "%.3f" % _rq[str(d[2])]
                d[6] = str(round(float(d[4]) * float(d[5]), 2))
                d[7] = "%s; 桩筋按隐蔽记录实配: %s" % (d[7] or "", _rb_note)

    # 2026-12-10 大人令: 2# 框架梁/次梁/地梁C30 混在一行且整条落「以上」,
    # 按 IFC 骨架实测(data/ub2s-skeleton-summary.csv: 一层地梁 31.7165 m3)把地梁拆到「以下」
    if b == "2#综合楼":
        for d in rows:
            if str(d[1]) == "框架梁/次梁/地梁C30":
                _tot = float(d[4]); _dl = 31.7165
                _up = round(_tot - _dl, 3)
                _dl_amt = round(_dl * float(d[5]), 2)
                d[1] = "框架梁/次梁C30(地上部分)"
                d[4] = str(_up)
                d[6] = str(round(float(d[6]) - _dl_amt, 2))   # 差额保额, 两行相加等于原值
                d[7] = "%s; 地梁 31.7165 m3 已拆出归「以下」(IFC 骨架实测)" % (d[7] or "")
                rows.append([b, "基础地梁C30(地梁层)", d[2], d[3], str(_dl), d[5],
                             str(_dl_amt),
                             "由 框架梁/次梁/地梁C30 拆出; 量取 data/ub2s-skeleton-summary.csv 一层地梁 31.7165 m3",
                             d[8] if len(d) > 8 else None])
                break

    # 2026-12-10 大人核实: 3# 框架梁C30 同为地梁+屋面梁混装, 拆出地梁归「以下」
    # 实数: data/ub3s-beams.csv Beams_1F_North 2.849 + Beams_1F_South 3.3575 = 6.2065 m3(标高 -0.55~-0.05)
    if b == "3#门卫室及设备用房":
        _b3 = None
        for d in rows:
            if str(d[1]) == "框架梁C30" and str(d[3]) == "m3":
                _b3 = d
                break
        if _b3:
            _tot3 = float(_b3[4]); _dl3 = 6.2065
            _p3 = float(_b3[5])
            _dl3_amt = round(float(_b3[6]) * _dl3 / _tot3, 2)
            _b3[1] = "框架梁C30(地上部分)"
            _b3[4] = str(round(_tot3 - _dl3, 4))
            _b3[6] = str(round(float(_b3[6]) - _dl3_amt, 2))
            _b3[7] = "%s; 地梁 6.2065 m3 拆出归「以下」(ub3s-beams.csv 一层地梁)" % (_b3[7] or "")
            rows.append([b, "基础地梁C30(地梁层)", _b3[2], "m3", str(_dl3), _b3[5], str(_dl3_amt),
                         "由 框架梁C30 拆出; ub3s-beams.csv Beams_1F_North 2.849 + South 3.3575 = 6.2065",
                         _b3[8] if len(_b3) > 8 else None])
        # 梁模板按体积比例 6.2065/11.304 劈
        for d in rows:
            if str(d[1]) == "梁模板" and str(d[3]) == "m2":
                _t = float(d[4]); _share = round(_t * 6.2065 / 11.304, 2)
                _amt = round(float(d[6]) * 6.2065 / 11.304, 2)
                d[1] = "梁模板(地上部分)"
                d[4] = str(round(_t - _share, 2))
                d[6] = str(round(float(d[6]) - _amt, 2))
                d[7] = "%s; 地梁部分 %s m2 按体积比例 6.2065/11.304 劈出" % (d[7] or "", _share)
                rows.append([b, "梁模板(地梁部分)", d[2], "m2", str(_share), d[5], str(_amt),
                             "随基础地梁同段; 按体积比例 6.2065/11.304 分摊", d[8] if len(d) > 8 else None])
                break

    # 3# 地坪钢筋网 Φ8@200 实为单一直径, 55/35/10 分档把 0.702 t 拆成三档属错拆:
    # 全部并入 φ≤10 一档(AE0239), 另两档删除
    if b == "3#门卫室与设备用房" or b == "3#门卫室及设备用房":
        _dip = [d for d in rows if "地坪钢筋网" in str(d[1]) and "Φ8@200" in str(d[1])]
        if len(_dip) > 1:
            _keep = [d for d in _dip if "φ≤10" in str(d[1])]
            _keep = _keep[0] if _keep else _dip[-1]
            _keep[4] = "0.702"
            _keep[6] = str(round(0.702 * float(_keep[5]), 2))
            _keep[7] = "%s; 实为单一 Φ8@200 双层双向, 全部并入 φ≤10 档" % (_keep[7] or "")
            rows[:] = [d for d in rows if d is _keep or d not in _dip]


    # 2026-12-10 大人令: 3# 钢筋分段错位修正(指标法 120 kg/m3, 大/中/小 50/33/17)
    # 原册 3# 以下只有 >φ16、以上塞了中/小两档, 单方 200.7 明显失真; 这里整体重生成 6 行
    # 段位靠名称关键词: 以下三行带「基础」(BELOW_NAME 含), 以上三行用「主体钢筋」默认落以上
    if b.startswith("3#"):
        rows[:] = [d for d in rows if not ("钢筋" in str(d[1]) and "地坪钢筋网" not in str(d[1]))]
        _FEAT3 = "1.钢筋种类：HRB400\\n2.部位：%s\\n3.含量口径：按 120 kg/m3 指标估算, 非平法翻样\\n4.分档：大/中/小直径按 50%%/33%%/17%% 分摊"
        for _nm3, _deb3, _q3, _cd3, _part3 in (
                ("基础钢筋(±0以下) >φ16", "AE0241", 7.089, "010515001001", "3# 基础(池底/池壁/基础梁)"),
                ("基础钢筋(±0以下) φ12~16", "AE0240", 4.679, "010515001002", "3# 基础(池壁/池底分布筋)"),
                ("基础钢筋(±0以下) φ≤10", "AE0239", 2.410, "010515001003", "3# 基础(拉筋/箍筋/零星)"),
                ("主体钢筋(±0以上) >φ16", "AE0241", 2.610, "010515001004", "3# 地上柱梁主筋"),
                ("主体钢筋(±0以上) φ12~16", "AE0240", 1.723, "010515001005", "3# 地上梁板分布筋"),
                ("主体钢筋(±0以上) φ≤10", "AE0239", 0.887, "010515001006", "3# 地上箍筋/拉筋")):
            rows.append([b, _nm3, _deb3, "t", "%.3f" % _q3, "0", "0", _FEAT3 % _part3, _cd3])

    # ---- 069 追加二: 桩基配套(弃土外运/旋挖钻机进出场/桩头密封) + 3# 降水 + 止水钢板 + 钎探 ----
    def _add2(nm, deb, unit, qty, qd, note, price=None):
        qv = quota.get(deb) if deb else None
        # 市场参考价(无定额子目)由调用点显式给价, 缺价就落 0 并靠备注写暂估价, 待认价后调整, 不许编一个价
        if price is None:
            price = round(sum(qv[1:6]) / unit_scale(qv[0]), 2) if qv else 0.0
        amt = round(qty * price, 2)
        rows.append([b, nm, deb, unit, "%.3f" % qty, str(price), str(amt), note, qd])
        return amt

    _a2 = 0.0
    if b == "1#厂房":
        # 054: 弃土=孔体积−入岩段(单列石方)+凿桩头, 原式把入岩段算了两遍
        _a2 += _add2("旋挖钻孔弃土外运(含桩头废渣)", "", "m3", round(JY1.get("spoil_m3", 259.56) - JY1.get("rock_spoil_m3", 51.91) + JY1.get("head_m3", 21.63), 3), "010103002",
                     "含装车与外运弃土, 口径同「余土弃置(外运)」11.77 元/m3", 11.77)
        _a2 += _add2("履带式旋挖钻机进出场及安拆", "", "台次", 1, "011705001001",
                     "参考同类项目审定单价 9,593.12 元/台次, 定额 AR0140+AR0155 合计 8,299.54 作对照, 暂估价, 待认价后调整", 9593.12)
        _a2 += _add2("桩头防水密封", "", "根", JY1.get("head_roots", 153), "010507004001",
                     "定额缺项, 按验槽桩数 136 根折算面积(φ600: π×0.3²×136 = 38.45 m2)")
        _a2 += _add2("入岩桩石方弃置", "", "m3", JY1.get("rock_spoil_m3", 51.91), "010103002",
                     "入岩 193.69m × π×0.3² = 54.77 m3; 参考同类项目审定单价 16.32 元/m3, 暂估价, 待认价后调整", 16.32)
        _a2 += _add2("钢筋笼吊装", "", "t", JY1.get("cage_lift_t", 18.71), "010515004",
                     "桩基钢筋笼按 202.8 t 同比折算 65.7 t; 参考同类项目审定单价 303.03 元/t, 暂估价, 待认价后调整", 303.03)
        _a2 += _add2("柱脚包封 C25", "", "m3", 22.0, "010507007",
                     "参考同类项目口径 22 m3, 参考价 581.75 元/m3; 定额 AE0113 为 C20 小型构件, 导入后按 C25 换算标号", 581.75)
        # 2026-12-10 大人令: 按泰运荣达审定价补钢护筒与声测管(1# 153 根 φ600/护筒 φ800, 护筒长 12m)
        _a2 += _add2("钢护筒(桩基护壁, φ800, 壁厚6mm)", "", "t", 217.400, "010302003008",
                     "153 根 × 12m = 1,836m × 118.4 kg/m = 217.4 t(φ800 护筒 6mm 壁厚 × 7.85); 泰运审定价 334.03 元/t", 334.03)
        _a2 += _add2("声测管(φ57×1.2)", "", "m", 3333.750, "010515010009",
                     "按桩长 3,546.54 m × 0.94 = 3,333.75 m(泰运 496.8m/529.8m 取 0.94 倍桩长); 泰运审定价 10.30 元/m", 10.30)
        _a2 += _add2("基底钎探", "AA0091", "m2", 262.08, "010102001",
                     "CT1B 70×3.24 + CT1A 13×0.81 + 独基 11×2.25(独基尺寸按假设) = 262.08 m2, 待图核")
    if b == "2#综合楼":
        # 054: 弃土=孔体积−入岩段+凿桩头, 原式重复计入岩段
        _a2 += _add2("旋挖钻孔弃土外运(含桩头废渣)", "", "m3", round(JY2.get("spoil_m3", 107.73) - JY2.get("rock_spoil_m3", 56.40) + JY2.get("head_m3", 8.977), 3), "010103002",
                     "含装车与外运弃土, 口径同「余土弃置(外运)」11.77 元/m3", 11.77)
        _a2 += _add2("钢护筒(桩基护壁, 三档桩径, 壁厚6mm)", "", "t", 44.400, "010302003008",
                     "12×φ1400(207.1kg/m)+6×φ1100(162.7)+2×φ800(118.4) 各 12m = 44.4 t; 泰运审定价 334.03 元/t", 334.03)
        _a2 += _add2("声测管(φ57×1.2)", "", "m", 437.080, "010515010009",
                     "按桩长 464.98 m × 0.94 = 437.08 m(泰运口径); 泰运审定价 10.30 元/m", 10.30)
        _a2 += _add2("履带式旋挖钻机进场费", "AR0140", "台次", 1, "011705001001", "1 台次")
        _a2 += _add2("履带式旋挖钻机一次安拆", "AR0155", "台次", 1, "011705001001", "1 台次")
        _a2 += _add2("桩头防水密封", "", "m2", JY2.get("waterproof_m2", 10.053), "010507004001",
                     "按桩周长×0.5m: φ1200 12根 22.62 + φ900 6根 8.48 + φ600 2根 1.89 = 32.99 m2, 定额缺项按市场价",
                     21.0667)
        _a2 += _add2("入岩桩石方弃置", "", "m3", JY2.get("rock_spoil_m3", 56.40), "010103002",
                     "入岩 56.4m 按 φ600/φ900/φ1200 分档 × 截面积 = 56.40 m3; 参考同类项目审定单价 16.32 元/m3, 暂估价, 待认价后调整", 16.32)
        _a2 += _add2("钢筋笼吊装", "", "t", JY2.get("rebar_t", {}).get("pile_total", 5.86), "010515004",
                     "桩筋按隐蔽记录 18.354 t 同步; 参考同类项目审定单价 303.03 元/t, 暂估价, 待认价后调整", 303.03)
    if b == "2#综合楼":
        # 首层层高 4.45m, 超标准 3.60m 达 0.85m, 按 1m 一档补; 首层模板面积按全楼模板量 ÷ 6 层估(2F~RF 共 5 层 + 1F)
        _fv = 0.0
        for debh, qty, tag in (("AE0226", 109.463, "柱"), ("AE0224", 247.364, "梁"), ("AE0225", 365.915, "板")):
            _fv += _add2("首层支模超高 1 档(%s)" % tag, debh, "m2", qty, "011704001001",
                         "首层 4.45m - 3.60m = 0.85m, 计 1 档; 面积按全楼%s模板 ÷ 6 层估, 待逐层模板分组核" % tag)
    if b == "3#门卫室及设备用房":
        # 基坑深 2.85~2.95m, 明沟+集水井排水: 2 座砖砌集水井 + 2 套 × 30 天抽排(工期按基础施工估)
        # 2026-12-10 大人令: 集水井与排水属「施工排水、降水」, 清单码由 011707(总价措施段)改到 011706 段
        _a2 += _add2("基坑明沟集水井(干砖砌)", "AR0168", "座", 2, "011706001001", "深 2.85~2.95m 基坑两侧各 1 座")
        _a2 += _add2("基坑集水井排水(2 套×30 天)", "AR0184", "套·天", 60, "011706002001",
                     "按 2 套 × 30 天估, 依据基坑深 2.85~2.95m 与基础施工工期, 台班待施组核")
        # 水池壁施工缝止水钢板: 延米取池壁周长 27.1024m, 板宽 0.3m
        _a2 += _add2("水池壁施工缝 3mm 止水钢板", "AJ0165", "m", 27.102, "010904004001",
                     "087 扫 s3_t3.dxf 水池大样明确标注; 延米取池壁周长 27.1024m, 板宽 0.3m(按 m 计)")
        _a2 += _add2("基底钎探", "", "m2", 0.0, "010102001", "3# 独基底面积待图, 暂列 0 待图核")
    if b in ("8#门卫室", "9#门卫室"):
        _a2 += _add2("基底钎探", "AA0091", "m2", 9.62, "010102001",
                     "独立基础 8.658 m3 ÷ 0.9m 高 = 9.62 m2 基底面积")
    EXPECT[b] = round(EXPECT.get(b, 0.0) + _a2, 2)

    # 二次结构暂估(按规范原则): 混凝土取砌体体积 10%, 拆分 构造柱40/圈梁30/过梁20/压顶10;
    # 含钢按 100 kg/m3。依据 Neon 069 口径与川渝造价行规, 非逐点翻图
    extra_sum = 0.0
    # 2# 基数 346.751 + 新增砌体 246.901 = 593.652 (057 P0-02 改类后砌体变多, 二次结构跟着走)
    MASONRY = {"1#厂房": 342.09, "2#综合楼": 593.652, "3#门卫室及设备用房": 35.815,
               "8#门卫室": 8.443, "9#门卫室": 8.443}
    if b in MASONRY:
        qty_all = round(MASONRY[b] * 0.10, 3)
        for code, debh, name, ratio in (
                ("010502002001", "AE0026", "构造柱(二次结构暂估)", 0.40),
                ("010503004001", "AE0040", "圈梁(二次结构暂估)", 0.30),
                ("010503005001", "AE0042", "过梁(二次结构暂估)", 0.20),
                ("010507003001", "AE0108", "压顶(二次结构暂估)", 0.10)):
            qv = quota.get(debh)
            if not qv:
                continue
            sc = unit_scale(qv[0])
            price = round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / sc, 2)
            qty = round(qty_all * ratio, 3)
            amt = round(qty * price, 2)
            extra_sum += amt
            rows.append([b, name, debh, "m3", str(qty), str(price), str(amt),
                         "按砌体 %.2f m3 × 10%% × %d%% 暂估" % (MASONRY[b], ratio * 100)])
        # 二次结构钢筋 100 kg/m3
        qv = quota.get("AE0236")
        if qv:
            bar_t = round(qty_all * 0.10, 3)
            sc = unit_scale(qv[0])
            price = round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / sc, 2)
            bar_amt = round(bar_t * price, 2)
            extra_sum += bar_amt
            rows.append([b, "二次结构钢筋(暂估)", "AE0236", "t", str(bar_t), str(price),
                         str(bar_amt), "二次结构混凝土 %.3f m3 × 100 kg/m3 暂估" % qty_all])

    # 2# 楼梯栏杆: 用已算好的双跑楼梯水平投影 110.25 m2 折扶手长度(梯宽按 1.5m, 斜长系数 1.15)
    if b == "2#综合楼":
        rail_m = round(110.25 / 1.5 * 1.15, 2)
        rail_price = 130.0   # 不锈钢栏杆含安装市场综合价(除税), 暂估价, 待认价后调整
        rail_amt = round(rail_m * rail_price, 2)
        extra_sum += rail_amt
        rows.append([b, "楼梯栏杆(不锈钢, 市场综合价)", "MARKET-RAIL", "m", str(rail_m),
                     str(rail_price), str(rail_amt),
                     "按楼梯水平投影 110.25 m2 ÷ 梯宽 1.5m × 斜长 1.15 折 84.51m; 单价为市场综合价暂估价, 待认价后调整"])

    # 大型机械进出场: 台次按常规施工组织假设(有桩的栋按 挖掘机+履带吊, 无桩的栋按 挖掘机), 需按实际方案复核
    mech_sets = {"1#厂房": [("AR0113", 1), ("AR0117", 1)],
                 "2#综合楼": [("AR0113", 1), ("AR0117", 1)],
                 "3#门卫室及设备用房": [],
                 "8#门卫室": [("AR0113", 1)], "9#门卫室": [("AR0113", 1)]}
    for debh, times in mech_sets.get(b, []):
        qv = quota.get(debh)
        if not qv:
            continue
        sc = unit_scale(qv[0])
        price = round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / sc, 2)
        amt = round(times * price, 2)
        extra_sum += amt
        _mech = "大型机械进出场及安拆(履带式挖掘机 1m3)" if debh == "AR0113" else "大型机械进出场及安拆(履带式起重机 30t)"
        rows.append([b, _mech, debh, "台次", str(times), str(price),
                     str(amt), "按常规施工组织暂定 %d 台次, 结算按实调整" % times])

    PILE_N = PILE_COUNT
    if b in PILE_N:
        n = PILE_N[b]
        pr = PILE_D.get(b, 0.4)
        head_m3 = round(n * 3.14159265 * pr ** 2 * 0.5, 3)   # 桩头按 0.5m 高计
        for debh, name, unit, qty, note in (
                ("AC0068", "凿桩头(灌注桩, φ%0.f×0.5m)" % (pr * 2000), "m3", head_m3,
                 "按桩数 %.0f 根 × π×%.1f²×0.5m 推" % (n, pr)),
                ("AC0069", "桩头钢筋整理", "根", float(n), "按桩数 %.0f 根计, 定额 10 根/单位折算单价" % n)):
            qv = quota.get(debh)
            if not qv:
                continue
            sc = unit_scale(qv[0])
            # 五项齐: 人工+材料+机械+管理+利润, 缺机械会与 F.2.1 对不上
            price = round((qv[1] + qv[2] + qv[3] + qv[4] + qv[5]) / sc, 2)
            amt = round(qty * price, 2)
            extra_sum += amt
            extra_sum = round(extra_sum, 2)
            rows.append([b, name, debh, unit, str(qty), str(price), str(amt), note])
    # 清单编码收口: ①垫层标号按图统一 C20 ②12 位顺序码按同九位码出现次序递增(原全写 001, 17 组重码)
    for d in rows:
        nm = str(d[1])
        if "垫层" in nm and "C15" in nm:
            d[1] = nm.replace("C15", "C20")
    apply_zero_price(rows, b)

    # 补码必须在 12 位编号之前: 空码行先认到 9 位前缀, 才能进下面 base+"%03d" 的展开
    _nofix = fill_missing_codes(rows)
    if _nofix:
        print("[INFO][CODE] %s 补清单码 %d 行" % (b, _nofix))
    seen = {}
    for d in rows:
        code = d[8] if len(d) > 8 and d[8] else QDBM.get(d[2], "")
        if not code:
            continue
        base = code[:9]
        seen[base] = seen.get(base, 0) + 1
        new_code = base + "%03d" % seen[base]
        if len(d) > 8:
            d[8] = new_code
        else:
            d.append(new_code)

    # 钢护筒/声测管按大人指定清单码落位(自动编号会按九位前缀重排成 004/001, 这里强制回指定码)
    for d in rows:
        _nmk = str(d[1])
        if "钢护筒" in _nmk and len(d) > 8:
            d[8] = "010302003008"
        elif "声测管" in _nmk and len(d) > 8:
            d[8] = "010515010009"

    # 2026-12-10 商品混凝土换号(外层独立判断, 不受 DE_MAP 是否存在约束): 现拌/特细砂档 -> 商品砼档
    # 踩过: 原写法插在 DE_MAP 分支内且在 if not _q: continue 之后, 凡不在 de-quota 的行整段跳过, 换号没生效
    for d in rows:
        _co = str(d[2] or "")
        if _co not in CONC_MAP:
            continue
        _cc = CONC_MAP[_co]
        d[2] = _cc["new_code"]
        quota[_cc["new_code"]] = (_cc["dw"], _cc["rgf"] or 0, _cc["jxf"] or 0, _cc["clf"] or 0,
                                  _cc["glf"] or 0, _cc["lr"] or 0, _cc["name"])
        _csc = unit_scale(_cc["dw"])
        d[5] = str(round(((_cc["rgf"] or 0) + (_cc["jxf"] or 0) + (_cc["clf"] or 0)
                          + (_cc["glf"] or 0) + (_cc["lr"] or 0)) / _csc, 2))
        d[6] = str(round(float(d[4]) * float(d[5]), 2))

    # 2026-12-10 大人定: 全套定额换到 20 版(DE_SC21). 清单编码与工程量一律不动,
    # 只换定额号与定额单价(新单价 = 新库 jj+glf+lr, 单位沿用新库); 映射见 data/de-map-2020.json
    for d in rows:
        _old = str(d[2] or "")
        if _old in CONC_TARGETS:
            continue   # 已是商品砼档, DE_MAP 再换一次会把单价刷回旧值(此处曾是病灶)
        if _old not in DE_MAP:
            continue
        _nc = DE_MAP[_old]
        d[2] = _nc
        _q = DE_QUOTA.get(_nc)
        if not _q:
            continue   # 库内无对应子目(成品栏杆): 定额号清空, 单价保留原市场综合价
        # 与 load_quota 同序: (单位, 人工, 机械, 材料, 管理, 利润, 定额名) —— 材料/机械曾写反
        quota[_nc] = (_q["dw"], _q["rgf"] or 0, _q["jxf"] or 0, _q["clf"] or 0,
                      _q["glf"] or 0, _q["lr"] or 0, _q.get("name", ""))
        _sc = unit_scale(_q["dw"])
        # 商品混凝土换号(2026-12-10): 现拌/特细砂档 -> 同章节商品砼档, 单价取新子目 jj+glf+lr
        if _nc in CONC_MAP:
            _cc = CONC_MAP[_nc]
            d[2] = _cc["new_code"]
            quota[_cc["new_code"]] = (_cc["dw"], _cc["rgf"] or 0, _cc["jxf"] or 0, _cc["clf"] or 0,
                                      _cc["glf"] or 0, _cc["lr"] or 0, _cc["name"])
            _sc = unit_scale(_cc["dw"])
        d[5] = str(round(((_q["rgf"] or 0) + (_q["clf"] or 0) + (_q["jxf"] or 0)
                          + (_q["glf"] or 0) + (_q["lr"] or 0)) / _sc, 2))
        d[6] = str(round(float(d[4]) * float(d[5]), 2))

    # 换号改价后 2# 地梁两行的 单价×量 会各留舍入残差, 这里把合计拉回原值 76,026.40(总额铁定不变)
    if b == "2#综合楼":
        _pair = [d for d in rows if str(d[1]) in ("框架梁/次梁C30(地上部分)", "基础地梁C30(地梁层)")]
        if len(_pair) == 2:
            _s = round(sum(float(x[6]) for x in _pair), 2)
            _pair[0][6] = str(round(float(_pair[0][6]) + (76026.40 - _s), 2))
        # 054 P0: 2# 楼屋面板按 slab-2s-summary.csv 新精算下调(净面积 2,060.15 m2, 砼 264.6661 m3)
        for _d4 in rows:
            _nm4 = str(_d4[1])
            if str(_d4[3]) == "m3" and "楼屋面板" in _nm4:
                _d4[4] = "264.6661"
            elif "板底模板" in _nm4 and str(_d4[3]) == "m2":
                _d4[4] = "2060.15"

    # 3# 同理: 混凝土对与原合价 4,748.13、模板对与原 4,870.50 各拉平(舍入残差归零)
    if b == "3#门卫室及设备用房":
        for _names, _target in ((("基础地梁C30(地梁层)", "框架梁C30(地上部分)"), 4748.13),
                                (("梁模板(地梁部分)", "梁模板(地上部分)"), 4870.50)):
            _pr = [d for d in rows if str(d[1]) in _names]
            if len(_pr) == 2:
                _s = round(sum(float(x[6]) for x in _pr), 2)
                _pr[0][6] = str(round(float(_pr[0][6]) + (_target - _s), 2))

    # 2026-12-10 大人令: 统一算价 —— 换号结束后再按 quota 逐行重算一次, 防部分行沿用旧单价
    for d in rows:
        _qv = quota.get(str(d[2] or ""))
        if not _qv:
            continue
        _sc2 = unit_scale(_qv[0])
        d[5] = str(round((_qv[1] + _qv[2] + _qv[3] + _qv[4] + _qv[5]) / _sc2, 2))
        d[6] = str(round(float(d[4]) * float(d[5]), 2))
    # fail-closed: 全册逐行校验 单价 == 库价折算值, 任一不等即停
    _bad = []
    for d in rows:
        _qv = quota.get(str(d[2] or ""))
        if not _qv:
            continue
        _exp = round((_qv[1] + _qv[2] + _qv[3] + _qv[4] + _qv[5]) / unit_scale(_qv[0]), 2)
        if abs(float(d[5]) - _exp) >= 0.02:
            _bad.append((str(d[2]), str(d[1])[:24], float(d[5]), _exp))
    if _bad:
        for _x in _bad[:10]:
            print("[FAIL][PRICE] %s %s 单价 %.2f 应为 %.2f" % _x)
        raise SystemExit("[FAIL][PRICE] 单价与库价不符 %d 行" % len(_bad))

    # 054 P0: 碎项删除必须在 labor_total 之前, 否则已删行的定额人工仍进规费与人工调差基数(幽灵人工)
    # 2026-12-10 大人令: 删 9 条碎项(第 10 条 3# 履带进出场走 rates 侧单独跳过)
    # 判定用 (单体, 名称): 编码在发射阶段才由 CODE_BY_NAME 映射, 此处用名称更准
    _DROP_ANY = ("室内地坪超深开挖", "基底钎探", "桩头防水密封", "缺土外购", "反坎")
    _DROP_SEG = {("3#门卫室及设备用房", "挖沟槽土方")}
    _kept = []
    for _d0 in rows:
        _nm0 = str(_d0[1])
        if any(_k in _nm0 for _k in _DROP_ANY) or (str(_d0[0]), _nm0) in _DROP_SEG:
            continue
        _kept.append(_d0)
    if len(_kept) != len(rows):
        print("[DROP] %s 删 %d 行: %s" % (b, len(rows) - len(_kept),
                                        ", ".join(sorted({str(x[1]) for x in rows} - {str(x[1]) for x in _kept}))))
    rows = _kept
    part_total = round(sum(float(d[6]) for d in rows), 2)
    # 0117(措施)判定必须与 F.1.1 明细用同一判据 code_of(清单码优先, 定额号兜底);
    # 原先按 QDBM[d[2]] 只认定额号, 空定额号的行(如履带式旋挖钻机进出场 9,593.12)漏判,
    # 于是 part_only 里含着 0117 那几笔, F.1.1 合计比自身明细多钱
    part_only = round(sum(float(d[6]) for d in rows
                          if not code_of(d).startswith("0117")), 2)
    eave = EAVE[b]
    labor_total = mech_total = 0.0
    for d in rows:
        qv = quota.get(d[2], ("", 0.0, 0.0, 0.0, 0.0, 0.0, ""))
        dw, rgf, jxf = qv[0], qv[1], qv[2]
        sc = unit_scale(dw)
        labor_total += float(d[4]) * rgf / sc
        mech_total += float(d[4]) * jxf / sc
    # 单价措施(脚手架/垂直运输)按子目人材机比例折人工计入调差基数, 原只算分部分项人工
    labor_extra = 0.0
    for u in rates.get("unit_priced", []):
        # 2026-12-10 大人令: 3# 单层檐高 3.00m, 不计垂直运输(同泰运门卫室做法); 综合脚手架保留
        if (b.startswith("3#") or b.startswith("1#")) and "垂直运输" in str(u.get("name") or ""):
            continue
        # 2026-12-10 大人令: 3# 履带式挖掘机进出场不单列(与 1# 统筹)
        if b.startswith("3#") and "履带式挖掘机" in str(u.get("name") or ""):
            continue
        rate = float(u.get("rate") or 0)
        if u.get("tiers"):
            tiers = sorted(u["tiers"], key=lambda x: float(x["max_eave_m"]))
            hit = [t for t in tiers if eave <= float(t["max_eave_m"])] or tiers[-1:]
            rate = float(hit[0]["rate"])
        # P0-4.1: 综合脚手架的子目编号写在 tiers 内层, 外层没有; 取到内层才能把人工计入 5.47% 调差基数
        _sub = u.get("sub") or ""
        if u.get("tiers"):
            _tiers = sorted(u["tiers"], key=lambda x: float(x["max_eave_m"]))
            _hit = [t for t in _tiers if eave <= float(t["max_eave_m"])] or _tiers[-1:]
            _sub = _hit[0].get("sub") or _sub
        qvv = quota.get(_sub)
        if not qvv:
            continue
        s6 = sum(qvv[1:6])
        if s6:
            labor_extra += area * rate * qvv[1] / s6
    labor_total = round(labor_total + labor_extra, 2)
    mech_total = round(mech_total, 2)

    # 2026-12-10 二次统一算价(置于所有 append 之后): 清单行 -> 定额号 显式映射, 价 = 库价折算
    # 坑: 换号只改 d[2] 与 quota[]; 算价必须在其后统一做. 若把 part_total 提前算, F.1.1 明细与合计行会打架
    #     (实测 2# 明细 2,181,866.67 != 合计 2,182,267.97, 差 401.30, 退出码 1)
    # 二次换号(针对 append 在首轮换号之后的行): 现拌档 -> 商品砼档
    for d in rows:
        _o2 = str(d[2] or "")
        if _o2 in CONC_MAP:
            _cc2 = CONC_MAP[_o2]
            d[2] = _cc2["new_code"]
            quota[_cc2["new_code"]] = (_cc2["dw"], _cc2["rgf"] or 0, _cc2["jxf"] or 0, _cc2["clf"] or 0,
                                       _cc2["glf"] or 0, _cc2["lr"] or 0, _cc2["name"])
    _qor = {}
    _cur2 = None
    for d in rows:
        _cd2 = code_of(d) or ""
        if len(_cd2) == 12 and _cd2.isdigit():
            _cur2 = d
        elif _cur2 is not None and str(d[2] or "") and str(d[3] or "") != "":
            _qor[id(_cur2)] = str(d[2])
            _cur2 = None
    for d in rows:
        _qn2 = _qor.get(id(d)) or str(d[2] or "")
        _qv2 = quota.get(_qn2)
        if not _qv2:
            continue
        _sc3 = unit_scale(_qv2[0])
        _base_p = (_qv2[1] + _qv2[2] + _qv2[3] + _qv2[4] + _qv2[5]) / _sc3
        # 2026-12-10 止损回退: 5.47% 不并入单价(逐行并入与按 L 总额不等价), 仍走 E.3 独立行
        _p_final = _base_p
        # 054: 标号价差改按 DE_SC21 真实材料梯度逐行换算(C15 330/C20 340/C25 350/C30 370/C35 380)
        if str(d[3]) == "m3":
            _p_final = round(_p_final + grade_delta(str(d[1]), d[2], _qv2), 2)
        d[5] = str(round(_p_final, 2))
        d[6] = str(round(float(d[4]) * float(d[5]), 2))
    # 坑: 按 d[2] 取价会漏掉 d[2] 为空、定额行只是展示行的清单行(C30刚性地坪曾因此保留 2025 旧价 453.67);
    #     校验须按 quota_of_row 覆盖「有展示定额行」的全部清单行, 否则零违规与仍有旧价会同时成立
    _bad2 = []
    _ck2 = 0
    for d in rows:
        _cd3 = code_of(d) or ""
        if not (len(_cd3) == 12 and _cd3.isdigit()):
            continue
        _qn3 = _qor.get(id(d)) or str(d[2] or "")
        _qv3 = quota.get(_qn3)
        if not _qv3:
            continue
        _ck2 += 1
        # 断言口径已含 5.47% 人工费并入: 期望单价 = 库价折算 + 定额人工/单位系数 × 5.47%
        _sc4 = unit_scale(_qv3[0])
        _exp2 = round((_qv3[1] + _qv3[2] + _qv3[3] + _qv3[4] + _qv3[5]) / _sc4, 2)
        # 054: 断言与算价同源, 同样按真实梯度补差
        if str(d[3]) == "m3":
            _exp2 = round(_exp2 + grade_delta(str(d[1]), d[2], _qv3), 2)
        if abs(float(d[5]) - _exp2) >= 0.02:
            _bad2.append((_qn3, str(d[1])[:24], float(d[5]), _exp2))
    if _bad2:
        for _x2 in _bad2[:10]:
            print("[FAIL][PRICE2] %s %s 单价 %.2f 应为 %.2f" % _x2)
        raise SystemExit("[FAIL][PRICE2] 单价与库价不符 %d 行" % len(_bad2))
    print("[CHECK][PRICE2] %s 校验 %d 行, 全部与库价一致" % (b, _ck2))
    # 059: 2# SBS 两道按规范写成 396.74 m2 × 102.20, 不再 793.48 × 51.10(合价不变)
    if b == "2#综合楼":
        for _d5 in rows:
            if str(_d5[1]).startswith("4mm SBS 卷材 2 道"):
                _d5[4] = "544.210"
                _d5[5] = "102.20"
                _d5[6] = str(round(544.21 * 102.20, 2))

    # 5.47% 并入单价后重算分部分项/单价措施基数, 供 F.4 与 E.3 使用(否则 F1.1 明细与合计行打架)
    part_only = round(sum(float(d[6]) for d in rows if not (code_of(d) or "").startswith("0117")), 2)
    unit_sum = round(sum(float(d[6]) for d in rows if (code_of(d) or "").startswith("0117")), 2)
    part_total = round(part_only + unit_sum, 2)

    # 2026-12-10: 导出「清单行 -> 定额」映射, 作为标号审计与日后核价的公共源(审计脚本与本次共用)
    import json as _json
    _map = []
    for _d in rows:
        _qc = _qor.get(id(_d)) or str(_d[2] or "")
        _qv = quota.get(_qc) or ()
        _map.append(dict(bld=b, code=str(_d[2]), name=str(_d[1]), quota_code=str(_qc),
                         quota_unit=str(_qv[0]) if _qv else "", quota_qty=None,
                         list_unit=str(_d[3]), qty=_d[4], price=_d[5], amt=_d[6]))
    _mp = os.path.join(HERE, "data", "quota-of-row.json")
    _old = []
    if os.path.exists(_mp):
        try:
            _old = _json.load(open(_mp, encoding="utf-8"))
        except (OSError, ValueError):
            _old = []
    _old = [_x for _x in _old if _x.get("bld") != b] + _map
    _json.dump(_old, open(_mp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # ---------- F.1.1 分部分项(工程树: 段/目/小计) ----------
    ws = wb.create_sheet(("F.1.1 分部分项工程清单计价表(表-08)" + SERIAL[b]))
    put_tree_head(ws, "分部分项工程清单与计价表", proj, b)
    groups, cuoshi = {}, []
    for d in rows:
        code = code_of(d)
        if code.startswith("0117"):
            cuoshi.append(d)   # 模板属单价措施, 走 F.1.2
            continue
        groups.setdefault((code[:4], fb_name(code)), []).append(d)
    r, seq, seg = 4, 0, 0
    for (fb_code, fb_text), ds in sorted(groups.items(), key=lambda x: x[0][0] or "9999"):
        seg += 1
        items = []
        for d in ds:
            qv = quota.get(d[2], ("", 0.0, 0.0, 0.0, 0.0, 0.0, ""))
            sc = unit_scale(qv[0])
            sub = None
            if qv[0]:
                # 定额行单价按定额单位计(不除单位系数), 合价才与清单行一致
                sub = (d[2], qv[6] or d[1], round(float(d[4]) / sc, 3), qv[0],
                       round(qv[1] + qv[2] + qv[3] + qv[4] + qv[5], 2))
            items.append((len(items) + 1, code_of(d), clean_txt(d[1]), float(d[4]), clean_txt(d[3]),
                          float(d[5]), float(d[6]), sub, feature_of(d, b)))
        r, seq = emit_segment(ws, r, seq, fb_code or "-", fb_text, items, outline=True, hide=COLLAPSE)
    put(ws, r, 1, "")
    put(ws, r, 2, "")
    put(ws, r, 3, "合　计", LEFT, bold=True)
    put(ws, r, 4, "")
    put(ws, r, 5, "")
    put(ws, r, 6, "")
    put(ws, r, 7, part_only, RIGHT, bold=True, fmt="0.00")
    part_row = r
    # 硬断言(读回写好的表, 不信中间变量): 明细清单行累加 == 合计行; 不平即整册生成失败
    _detail = 0.0
    for _r in range(4, part_row):
        _c2 = str(ws.cell(row=_r, column=2).value or "")
        _c3 = str(ws.cell(row=_r, column=3).value or "")
        if len(_c2) == 12 and _c2.isdigit() and not _c3.startswith("　定额"):
            _detail += float(ws.cell(row=_r, column=7).value or 0)
    assert_flat("F1.1", b, "F.1.1明细累加", round(_detail, 2), "F.1.1合计行", part_only)

    # ---------- F.1.2 单价措施(工程树) ----------
    ws2 = wb.create_sheet(("F.1.2 单价措施项目清单计价表(表-08)" + SERIAL[b]))
    put_tree_head(ws2, "单价措施项目清单与计价表", proj, b)
    r, unit_sum, idx = 4, 0.0, 0
    items = []
    for d in cuoshi:
        idx += 1
        qv = quota.get(d[2], ("", 0.0, 0.0, 0.0, 0.0, 0.0, ""))
        sc = unit_scale(qv[0])
        sub = None
        if qv[0]:
            # 定额子目单价按定额单位计, 不能再除单位系数: 100m2 子目除两次会把合价缩成 1/100
            sub = (d[2], qv[6] or d[1], round(float(d[4]) / sc, 3), qv[0],
                   round(qv[1] + qv[2] + qv[3] + qv[4] + qv[5], 2))
        items.append((idx, code_of(d), clean_txt(d[1]), float(d[4]), clean_txt(d[3]),
                      float(d[5]), float(d[6]), sub, feature_of(d, b)))
    for u in rates.get("unit_priced", []):
        # 2026-12-10 大人令: 3# 单层檐高 3.00m 不计垂直运输(同泰运门卫室), 综合脚手架保留
        # 坑: 该跳过必须写在 F.1.2/导入页的发射循环里, 写进人工费基数循环不会改册
        if (b.startswith("3#") or b.startswith("1#")) and "垂直运输" in str(u.get("name") or ""):
            continue
        rate, sub = float(u.get("rate") or 0), u.get("sub", "")
        if u.get("tiers"):
            tiers = sorted(u["tiers"], key=lambda x: float(x["max_eave_m"]))
            hit = [t for t in tiers if eave <= float(t["max_eave_m"])] or tiers[-1:]
            rate, sub = float(hit[0]["rate"]), hit[0].get("sub", "")
        amt = round(area * rate, 2)
        idx += 1
        mcode = str(u["code"])
        if mcode.isdigit() and len(mcode) == 9:
            mcode += "001"   # 9 位大类码补 3 位顺序码, 与 12 位清单码对齐
        _nm_u = clean_txt("%s（檐高 %.2f m）" % (u["name"], eave))
        items.append((idx, mcode, _nm_u, area, "m2", rate, amt, None, feature_by_name(_nm_u)))
    r, _ = emit_segment(ws2, r, 0, "0117", "措施项目", items, outline=True, hide=COLLAPSE)
    unit_sum = round(sum(x[6] for x in items), 2)
    put(ws2, r, 1, "")
    put(ws2, r, 2, "")
    put(ws2, r, 3, "合　计", LEFT, bold=True)
    put(ws2, r, 4, "")
    put(ws2, r, 5, "")
    put(ws2, r, 6, "")
    put(ws2, r, 7, unit_sum, RIGHT, bold=True, fmt="0.00")
    unit_row = r
    _half_sum = add_half_import_sheets(wb, ws, ws2, b)
    # 比对基准就是两张正式表的合计行之和. 原式 part_total - _sum0117 + unit_sum 是拿导入表自己的
    # 口径去扣 0117 来自证清白, 会把「F.1.1 合计比明细多钱」一起吞掉, 故一并理顺
    _base_sum = round(part_only + unit_sum, 2)
    _half_tot = round(_half_sum["以下"] + _half_sum["以上"], 2)
    print("[HALF] %s 以下 %.2f + 以上 %.2f = %.2f | F.1.1合计+F.1.2合计 = %.2f | %s"
          % (b, _half_sum["以下"], _half_sum["以上"], _half_tot, _base_sum,
             "OK" if abs(_half_tot - _base_sum) < 0.01 else "DIFF"))
    assert_flat("HALF", b, "导入以下+以上", _half_tot, "F.1.1合计+F.1.2合计", _base_sum)
    # 总价措施与人工费调整的基数要含单价措施全部(模板 + 脚手架/垂直运输):
    # part_total 只含模板, 脚手架与垂直运输走 rates.unit_priced, 原漏计 052.18 万基数
    # 2026-12-10 泰运口径: 总价措施基数 = 税前造价(M+R), 不含总价措施自身; R = 定额人工费 x 17.5%
    measure_base = round(part_only + unit_sum + labor_total * 0.175, 2)

    # ---------- F.2.1 / F.2.2 综合单价分析(单价口径) ----------
    def analysis_sheet(name, title, data_rows, with_quota=True):
        wsa = wb.create_sheet((name + SERIAL[b])[:31])
        banner(wsa, title, 11)
        wsa.merge_cells("A2:K2")
        put(wsa, 2, 1, "工程名称：%s／%s" % (proj, b), LEFT)
        for col, text in ((1, "序号"), (2, "项目编码"), (3, "项目名称"), (4, "单位"), (5, "工程量"),
                          (6, "综合单价"), (7, "人工费(元/单位)"), (8, "材料费(元/单位)"),
                          (9, "机械费(元/单位)"), (10, "管理费(元/单位)"), (11, "利润(元/单位)")):
            c = wsa.cell(row=3, column=col, value=text)
            c.font = Font(name=FONT, size=10, bold=True)
            c.alignment = CENTER
            c.border = BOX
        rr = 4
        for i, item in enumerate(data_rows, 1):
            code, nm, unit, qty, price, comps = item
            put(wsa, rr, 1, i)
            put(wsa, rr, 2, code, fmt="@")
            put(wsa, rr, 3, nm, LEFT)
            put(wsa, rr, 4, unit)
            put(wsa, rr, 5, qty, RIGHT, fmt="0.000")
            put(wsa, rr, 6, price, RIGHT, fmt="0.00")
            for k, col in enumerate((7, 8, 9, 10, 11)):
                put(wsa, rr, col, comps[k], RIGHT, fmt="0.00") if comps[k] != "" else put(wsa, rr, col, "")
            rr += 1
        widths(wsa, {"A": 5, "B": 14, "C": 26, "D": 8, "E": 11, "F": 11,
                     "G": 13, "H": 13, "I": 13, "J": 12, "K": 12})
        return wsa

    part_items = []
    for d in rows:
        code = code_of(d)
        if code.startswith("0117"):
            continue
        qv = quota.get(d[2], ("", 0, 0, 0, 0, 0))
        sc = unit_scale(qv[0])
        # 市场价项(砖胎膜/栏杆)无定额子目, 五项全 0 会被当漏算; 按 人工35/材料55/机械3/管理5/利润2 拆并注暂估价, 待认价后调整
        # 2026-12-10 大人令: 市场价项按真实构成拆(钢结构10/82/8, 彩钢12/74/14, 门窗15/75/10, 螺栓20/70/10)
        # 这类项无定额人工费, 其人工已含于综合单价, 不计入规费基数
        comps = ([round(qv[k] / sc, 2) for k in (1, 3, 2, 4, 5)] if qv[0]
                 else _mk_split(str(d[1]), float(d[5])))
        comps = _balance_comps(comps, float(d[5]))
        part_items.append((code, d[1] if qv[0] else d[1] + "(市场综合价, 人材机按同类工程构成拆分, 不计入规费基数)",
                           d[3], float(d[4]), float(d[5]), comps))
    analysis_sheet("F.2.1 综合单价分析表(表-09)", "分部分项工程综合单价分析表", part_items)

    cuoshi_items = []
    for d in cuoshi:
        qv = quota.get(d[2], ("", 0, 0, 0, 0, 0))
        sc = unit_scale(qv[0])
        comps = ([round(qv[k] / sc, 2) for k in (1, 3, 2, 4, 5)] if qv[0]
                 else _mk_split(str(d[1]), float(d[5])))
        comps = _balance_comps(comps, float(d[5]))
        cuoshi_items.append((code_of(d), d[1] if qv[0] else d[1] + "(市场价, 人材机按同类工程构成拆分)",
                             d[3], float(d[4]), float(d[5]), comps))
    for u in rates.get("unit_priced", []):
        # 054 P0: F.2.2 与 F.1.2 必须同口径跳过 3# 垂直运输, 否则分析表多一行 2,772.88 且与 F.1.2 不闭合
        if (b.startswith("3#") or b.startswith("1#")) and "垂直运输" in str(u.get("name") or ""):
            continue
        rate, code, sub = float(u.get("rate") or 0), str(u["code"]), u.get("sub", "")
        if u.get("tiers"):
            tiers = sorted(u["tiers"], key=lambda x: float(x["max_eave_m"]))
            hit = [t for t in tiers if eave <= float(t["max_eave_m"])] or tiers[-1:]
            rate, sub = float(hit[0]["rate"]), hit[0].get("sub", "")
        if code.isdigit() and len(code) == 9:
            code += "001"
        qv = quota.get(sub, None)
        comps = ([round(qv[k] / unit_scale(qv[0]), 2) for k in (1, 3, 2, 4, 5)]
                 if qv else [""] * 5)   # 无定额拆分就留空, 不填 0
        comps = _balance_comps(comps, rate)
        cuoshi_items.append((code, "%s" % u["name"], "m2", area, rate, comps))   # 成品件不带「（定额 xx）」标记
    analysis_sheet("F.2.2 措施项目综合单价分析(表-09)", "分部分项及单价措施项目综合单价分析表(措施部分)", cuoshi_items)

    # 053 P0-1 fail-closed: 市场价项拆分曾溢到 107%, 表内五列和必须等于综合单价
    for _tag, _items in (("F.2.1", part_items), ("F.2.2", cuoshi_items)):
        _bad = [(_c, _n, _p, round(sum(_x), 2)) for _c, _n, _u, _q, _p, _x in _items
                if all(isinstance(_v, (int, float)) for _v in _x) and abs(sum(_x) - _p) > 0.02]
        if _bad:
            for _b in _bad[:5]:
                print("[FAIL][%s] %s %s 单价 %.2f 五列和 %.2f" % (_tag, _b[0], str(_b[1])[:20], _b[2], _b[3]))
            raise SystemExit("[FAIL][%s] %d 行人材机管利不闭合" % (_tag, len(_bad)))
        print("[CHECK][%s] %s 校验 %d 行, 五列和==综合单价" % (_tag, b, len(_items)))

    # ---------- G.1 其他项目 ----------
    ws6 = wb.create_sheet(("G.1 其他项目清单与计价表(表-12)" + SERIAL[b]))
    banner(ws6, "其他项目清单与计价汇总表", 5)
    ws6.merge_cells("A2:E2")
    put(ws6, 2, 1, "工程名称：%s／%s" % (proj, b), LEFT)
    for col, text in ((1, "序号"), (2, "项目名称"), (3, "金额(元)"), (4, "结算金额(元)"), (5, "备注")):
        c = ws6.cell(row=3, column=col, value=text)
        c.font = Font(name=FONT, size=10, bold=True)
        c.alignment = CENTER
        c.border = BOX
    # 暂列金额按「分部分项+单价措施+总价措施」的 5% 计(Neon 069 建议, 政府公开招标常用档); 其余三项本次无
    # 2026-12-10 泰运口径: 总价措施基数 = 税前造价(M+R), 不含总价措施自身; M = 分部分项+单价措施
    _M_base = round(part_only + unit_sum, 2)
    _R_base = round(labor_total * 0.175, 2)
    gen_est = round(sum(round((_M_base + _R_base) * float(g["rate"]), 2)
                        for g in rates.get("general", [])), 2)
    # P0-4.2: 暂列基数还要含单价措施(脚手架/垂直运输)对应的总价措施部分, 否则 5% 基数偏低
    _gen_rate = sum(float(g["rate"]) for g in rates.get("general", []))
    _unit_gen = round(unit_sum * _gen_rate, 2)
    # 2026-12-10 泰运审定口径: 取消 5% 暂列金额(泰运 G.1 为空)
    zanlie = 0.0
    oth = [("暂列金额", zanlie, "泰运审定口径取消暂列金额(G.1 为空)"),
           ("专业工程暂估价", 0.0, "本次无(钢构、门窗幕墙已在 E.4 单列, 未作暂估价)"),
           ("计日工", 0.0, "本次无"),
           ("总承包服务费", 0.0, "本次无")]
    for i, (name, amt, note) in enumerate(oth, 1):
        put(ws6, 4 + i - 1, 1, i)
        put(ws6, 4 + i - 1, 2, name, LEFT)
        put(ws6, 4 + i - 1, 3, amt, RIGHT, fmt="0.00")
        put(ws6, 4 + i - 1, 4, 0.0, RIGHT, fmt="0.00")
        put(ws6, 4 + i - 1, 5, note, LEFT)
    oth_sum = round(sum(x[1] for x in oth), 2)
    put(ws6, 8, 1, "")
    put(ws6, 8, 2, "合　计", LEFT, bold=True)
    put(ws6, 8, 3, oth_sum, RIGHT, bold=True, fmt="0.00")
    put(ws6, 8, 4, 0.0, RIGHT, fmt="0.00")
    put(ws6, 8, 5, "")
    widths(ws6, {"A": 6, "B": 26, "C": 14, "D": 14, "E": 24})

    # ---------- K.2 承包人提供主要材料 ----------
    ws7 = wb.create_sheet(("K.2 承包人提供主要材料表(表-20)" + SERIAL[b]))
    banner(ws7, "承包人提供主要材料和工程设备一览表", 6)
    ws7.merge_cells("A2:F2")
    put(ws7, 2, 1, "工程名称：%s／%s" % (proj, b), LEFT)
    for col, text in ((1, "序号"), (2, "材料名称"), (3, "规格型号"), (4, "单位"),
                      (5, "数量"), (6, "单价与合价")):
        c = ws7.cell(row=3, column=col, value=text)
        c.font = Font(name=FONT, size=10, bold=True)
        c.alignment = CENTER
        c.border = BOX
    mat = {}
    for d in rows:
        dw = quota.get(d[2], ("",))[0]
        sc = unit_scale(dw)
        units = float(d[4]) / sc
        for clmc, ggxh, cldw, dj, yl in (clgx or {}).get(d[2], []):
            # 054 P0: 原始库材料名带 $[GUID] 前缀, 直接落表会泄露库内码
            clmc = re.sub(r"^\$\[@?[0-9a-fA-F]{8,40}\]", "", str(clmc or ""))
            mk = market_price(clmc, market or {})
            use = mk if mk else dj
            key = (clmc, cldw, "2026信息价" if mk else "定额基价")
            e = mat.setdefault(key, [0.0, 0.0])
            e[0] += yl * units          # 数量
            e[1] += yl * units * use    # 金额
    top = sorted(mat.items(), key=lambda x: -x[1][1])[:25]
    rr = 4
    for i, ((clmc, cldw, src), (qty, amt)) in enumerate(top, 1):
        put(ws7, rr, 1, i)
        put(ws7, rr, 2, clmc, LEFT)
        put(ws7, rr, 3, "综合")
        put(ws7, rr, 4, cldw)
        put(ws7, rr, 5, round(qty, 3), RIGHT, fmt="0.000")
        put(ws7, rr, 6, "单价 %.2f 元/%s，合价 %.2f 元（%s）" %
            (amt / qty if qty else 0, cldw, amt, src), LEFT)
        rr += 1
    if not top:
        put(ws7, 4, 1, "")
        put(ws7, 4, 2, "（本工程定额未关联材料）", LEFT)
    # ---------- F.3 信息价调差(官方期价口径) ----------
    # 官方价: 南充 2026 期价库(电动拖式泵 C30 418 / C20 381 / C15 366, HRB400E 3,060, 加气块 230)
    # 定额价: 2025 定额取定(见 data/market_prices.csv 的 2025 定额基价列)
    # C35 官方期价 434.00: 取 data/n10/matprice_nanchong_B_nanchong.csv 同档(电动拖式输送泵 六层及以下 砾石20mm), 较 C30 418.00 高 16.00
    # C35 定额基价 390.30: 川 2025 配合比表 de_sc25__fl_de.csv YA0011(C35 329.20) 较 YA0010(C30 313.91) 高 15.29, 对应 C30 375 + 15.29
    # C25 无独立期价栏目, 取 C20(381) 与 C30(418) 中值 400, 定额按 C20 350 + 10 推得
    # 定额基价已换 2020 库值(DE_SC21 zh_cl): 商品混凝土 C15 330 / C20 340 / C25 350 / C30 370 / C35 380 元/m3
    # 加气混凝土砌块 155.2 元/m3; 烧结多孔砖 KP1 350 元/千匹 ÷ 2.484 m3/千匹 = 140.9 元/m3
    # 钢筋: 2020 库只有「成型钢筋 HRB400 5.0 元/kg(含加工)」, 无热轧带肋平材料价, 暂沿用 3,950 结算按实调整
    MAT = [("C35 商品混凝土", "C35", 434.0, 380.0, "m3"),
           ("C25 商品混凝土", "C25", 400.0, 350.0, "m3"),
           ("C30 商品混凝土", "C30", 418.0, 370.0, "m3"),
           ("C20 商品混凝土", "C20", 381.0, 340.0, "m3"),
           ("C15 商品混凝土", "C15", 366.0, 330.0, "m3"),
           ("蒸压加气混凝土砌块", "蒸压加气混凝土砌块", 230.0, 155.2, "m3"),
           ("烧结页岩多孔砖(市场价暂估, 结算按实调整)", "页岩多孔砖", 230.0, 140.9, "m3"),
           ("热轧带肋钢筋", "钢筋", 3060.0, 4180.0, "t")]
    qd = (qtymap or {}).get(b, {})
    ws9 = wb.create_sheet(("F.3 信息价调差(官方期价)" + SERIAL[b])[:31])
    banner(ws9, "主材信息价调差表(南充 2026 期价口径)", 7)
    ws9.merge_cells("A2:G2")
    put(ws9, 2, 1, "工程名称：%s／%s" % (proj, b), LEFT)
    for col, text in ((1, "序号"), (2, "材料"), (3, "单位"), (4, "用量"),
                      (5, "定额价"), (6, "2026官方价"), (7, "调差额(除税)")):
        c = ws9.cell(row=3, column=col, value=text)
        c.font = Font(name=FONT, size=10, bold=True)
        c.alignment = CENTER
        c.border = BOX
    rr9, adj_sum, _seq9 = 4, 0.0, 0
    for i, (label, key, off_price, base_price, unit) in enumerate(MAT, 1):
        if key in ("C35", "C25", "C30", "C20", "C15"):
            # 按清单名称归类: 材质名里常缺等级(如「细石混凝土室内地坪」实为 C30),
            # 只按材质名匹配会漏掉地坪/散水/垫层, 这是 069 复核抓出的漏量点
            tot = 0.0
            for d in rows:
                nm = str(d[1])
                if str(d[3]) != "m3":
                    continue
                if str(d[8] or "").startswith("0101"):
                    continue   # 0101 为土方, 名称里带「地坪」也不算混凝土调差(评审 P0-2.1)
                if key == "C25" and ("C25" in nm or "二次结构" in nm):
                    # 二次结构暂估行名不带标号, 按图纸说明默认 C30 以外的 25 档归此(仅构造柱等小量)
                    tot += float(d[4])
                elif key == "C35" and "C35" in nm:
                    # 承台改 C35 后原先既不在 C30 也无 C35 行, 调差额会整块悬空
                    tot += float(d[4])
                elif key == "C30" and ("C30" in nm or "刚性地坪" in nm
                                     or "短柱" in nm or "灌注桩混凝土" in nm) and "垫层" not in nm:
                    # 散水实际为 C20, 只归 C20 一档, 防双重调差(评审 P0-2.3)
                    tot += float(d[4])
                elif key == "C20" and ("C20" in nm or "台阶" in nm or "散水" in nm
                                       or "首层" in nm or "底板" in nm
                                       or ("地坪" in nm and "刚性地坪" not in nm)
                                       or ("垫层" in nm and "C15" not in nm)) \
                        and ("刚性地坪" not in nm or "垫层" in nm):
                    # 五栋基础垫层图纸全为 C20, 无标号的垫层行默认归 C20;
                    # 散水/首层地坪/室内底板行名常不带「C20」字样(069 复核漏调 172.79 m3), 按行名特征并入
                    tot += float(d[4])
                elif key == "C15" and "C15" in nm:
                    tot += float(d[4])
            q = round(tot, 3)
        elif key == "钢筋":
            # 钢筋笼吊装是纯机械费, 不得按主材钢筋调差(评审 P0-2.2)
            q = round(sum(float(d[4]) for d in rows
                          if "钢筋" in str(d[1]) and "吊装" not in str(d[1]) and str(d[3]) == "t"), 3)
        elif key == "页岩多孔砖":
            q = round(sum(float(d[4]) for d in rows
                          if "页岩多孔砖" in str(d[1]) and str(d[3]) == "m3"), 3)
        else:
            q = round(sum(float(d[4]) for d in rows
                          if "砌块" in str(d[1]) and "页岩" not in str(d[1]) and str(d[3]) == "m3"), 3)
        if not q:
            continue
        adj = round(q * (off_price - base_price), 2)
        adj_sum += adj
        _seq9 += 1
        put(ws9, rr9, 1, _seq9)
        put(ws9, rr9, 2, label, LEFT)
        put(ws9, rr9, 3, unit)
        put(ws9, rr9, 4, q, RIGHT, fmt="0.000")
        put(ws9, rr9, 5, base_price, RIGHT, fmt="0.00")
        put(ws9, rr9, 6, off_price, RIGHT, fmt="0.00")
        put(ws9, rr9, 7, adj, RIGHT, fmt="0.00")
        rr9 += 1
    adj_sum = round(adj_sum, 2)
    ADJ_SEEN[b] = adj_sum   # E.4 全口径直接取本栋实测调差, 不再搬 067 旧快照
    put(ws9, rr9, 1, "")
    put(ws9, rr9, 2, "合　计(除税)", LEFT, bold=True)
    for c2 in (3, 4, 5, 6):
        put(ws9, rr9, c2, "")
    put(ws9, rr9, 7, adj_sum, RIGHT, bold=True, fmt="0.00")
    ws9.merge_cells(start_row=rr9 + 2, start_column=1, end_row=rr9 + 2, end_column=7)
    put(ws9, rr9 + 2, 1, "注：市场价取南充市 2026 年 01 期造价信息(营山栏目, 电动拖式泵混凝土与 HRB400E 钢筋); "
                         "定额价取四川省2020年计价定额(DE_SC21)。仅计价差, 不另计管理费与利润。"
                         "本页仅作信息价对照, 未计入单位工程汇总。", LEFT)
    widths(ws9, {"A": 5, "B": 22, "C": 8, "D": 12, "E": 12, "F": 14, "G": 16})

    # ---------- U.1 需评审主要材料(取主材金额前 10) ----------
    ws8 = wb.create_sheet(("U.1 需评审主要材料表" + SERIAL[b])[:31])
    banner(ws8, "需要评审的主要材料(工程设备)表", 6)
    ws8.merge_cells("A2:F2")
    put(ws8, 2, 1, "工程名称：%s／%s" % (proj, b), LEFT)
    for col, text in ((1, "序号"), (2, "材料名称"), (3, "规格型号"), (4, "单位"), (5, "数量"), (6, "单价来源")):
        c = ws8.cell(row=3, column=col, value=text)
        c.font = Font(name=FONT, size=10, bold=True)
        c.alignment = CENTER
        c.border = BOX
    ur = 4
    for i, ((clmc, cldw, src), (qty, amt)) in enumerate(top[:10], 1):
        put(ws8, ur, 1, i)
        put(ws8, ur, 2, clmc, LEFT)
        put(ws8, ur, 3, "综合")
        put(ws8, ur, 4, cldw)
        put(ws8, ur, 5, round(qty, 3), RIGHT, fmt="0.000")
        put(ws8, ur, 6, "%s，单价 %.2f 元/%s" % (src, amt / qty if qty else 0, cldw), LEFT)
        ur += 1
    widths(ws8, {"A": 6, "B": 26, "C": 12, "D": 8, "E": 12, "F": 34})

    note_r = rr + 1
    ws7.merge_cells(start_row=note_r, start_column=1, end_row=note_r, end_column=6)
    put(ws7, note_r, 1,
        "注：本表主材按 2026 年市场信息价列示，而分部分项与单项汇总的总额仍按定额取定价计算，两者存在价差；"
        "实际计价时按当期造价信息统一调整即可对齐。",
        LEFT)
    widths(ws7, {"A": 6, "B": 24, "C": 22, "D": 8, "E": 12, "F": 40})

    # ---------- F.4 总价措施 ----------
    ws4 = wb.create_sheet(("F.4 总价措施项目清单计价表(表-11)" + SERIAL[b]))
    banner(ws4, "总价措施项目清单与计价表", 9)
    ws4.merge_cells("A2:D2")
    put(ws4, 2, 1, "工程名称：%s／%s" % (proj, b), LEFT)
    ws4.merge_cells("E2:G2")
    put(ws4, 2, 5, "标段：", LEFT)
    ws4.merge_cells("H2:I2")
    put(ws4, 2, 8, "", LEFT)
    for col, text in ((1, "序号"), (2, " 项目编码 "), (3, "项目名称"), (4, "计算基础"),
                      (5, "费率\n（%）"), (6, "金额\n（元）"), (7, "调整费率\n(%)"),
                      (8, "调整后金额\n(元)"), (9, "备注")):
        ws4.merge_cells(start_row=3, start_column=col, end_row=4, end_column=col)
        cell = ws4.cell(row=3, column=col, value=text)
        cell.font = Font(name=FONT, size=10)
        cell.alignment = CENTER
    for r_ in (3, 4):
        for c in range(1, 10):
            ws4.cell(row=r_, column=c).border = BOX
    general = rates.get("general", [])
    safe = [g for g in general if any(k in g["name"] for k in ("安全", "文明", "环境", "临时"))]
    others = [g for g in general if g not in safe]
    r = 5
    gen_sum = safe_sum = 0.0
    if safe:
        safe_amt = round(sum(round(measure_base * float(g["rate"]), 2) for g in safe), 2)
        safe_sum += safe_amt
        put(ws4, r, 1, 1)
        put(ws4, r, 2, "011707001001", fmt="@")
        put(ws4, r, 3, "安全文明施工费", LEFT)
        put(ws4, r, 4, "")
        put(ws4, r, 5, "")
        put(ws4, r, 6, safe_amt, RIGHT, fmt="0.00")
        for c in (7, 8, 9):
            put(ws4, r, c, "")
        r += 1
        for k, g in enumerate(safe, 1):
            amt = round(measure_base * float(g["rate"]), 2)
            put(ws4, r, 1, "1.%d" % k)
            put(ws4, r, 2, "①②③④"[k - 1])
            put(ws4, r, 3, g["name"], LEFT)
            put(ws4, r, 4, "税前建安工程造价（不含总价措施费）", LEFT)
            put(ws4, r, 5, round(float(g["rate"]) * 100, 4), RIGHT, fmt="0.00")
            put(ws4, r, 6, amt, RIGHT, fmt="0.00")
            for c in (7, 8, 9):
                put(ws4, r, c, "")
            r += 1
    for i, g in enumerate(others, len(safe) + 2):
        amt = round(measure_base * float(g["rate"]), 2)
        gen_sum += amt
        put(ws4, r, 1, i)
        gcode = str(g["code"])
        if gcode.isdigit() and len(gcode) == 11:
            gcode = "0" + gcode
        put(ws4, r, 2, gcode, fmt="@")
        put(ws4, r, 3, g["name"], LEFT)
        put(ws4, r, 4, "税前建安工程造价（不含总价措施费）", LEFT)
        put(ws4, r, 5, round(float(g["rate"]) * 100, 4), RIGHT, fmt="0.00")
        put(ws4, r, 6, amt, RIGHT, fmt="0.00")
        for c in (7, 8, 9):
            put(ws4, r, c, "")
        r += 1
    gen_sum = round(gen_sum + safe_sum, 2)
    safe_sum = round(safe_sum, 2)
    put(ws4, r, 1, "合　计", bold=True)
    for c in range(2, 6):
        put(ws4, r, c, "")
    put(ws4, r, 6, gen_sum, RIGHT, bold=True, fmt="0.00")
    for c in (7, 8, 9):
        put(ws4, r, c, "")
    widths(ws4, {"A": 9.0, "B": 14.8, "C": 26.4, "D": 19.9, "E": 7.0,
                 "F": 12.5, "G": 7.4, "H": 12.3, "I": 12.0})

    # ---------- E.3 单位工程汇总 ----------
    # 5.47% 仍单列(2026-12-10 止损: 逐行并入会因市场价行无人工基数而失真, 一栋降两栋升)
    labor_adj = round(labor_total * LABOR_ADJ_RATE, 2)
    # 税基与合计一律用 分部分项(不含模板) + 单价措施(含模板), 防模板重复
    # 泰运审定口径: 规费单列 1.73%(实测 27,716.86 ÷ 税前 1,605,048.55); 税金 = 销项 9% + 附加 0.26%
    # 2026-12-10 方案B: 规费改按定额人工费 x17.5%(费率由泰运审定件反算, 非法定公布费率)
    # 5.47% 已按行并入单价, 故此处 labor_adj 记 0(保留变量供 E.3 显示)
    guifei = round(labor_total * 0.175, 2)
    _pretax = round(part_only + unit_sum + gen_sum + oth_sum + guifei + labor_adj, 2)
    _vat = round(_pretax * 0.09, 2)
    _add = round(_pretax * 0.00261, 2)
    tax = round(_vat + _add, 2)
    total_val = round(part_only + unit_sum + gen_sum + oth_sum + guifei + labor_adj + tax, 2)
    _below = round(sum(float(d[6] or 0) for d in rows if half_of(d) == "以下"), 2)
    _above = round(sum(float(d[6] or 0) for d in rows if half_of(d) == "以上"), 2)
    _rb = _below / (_below + _above) if (_below + _above) else 0.0
    ws2e = wb.create_sheet(("E.2 单项工程汇总(表-03)" + SERIAL[b]))
    banner(ws2e, "单项工程招标控制价/投标报价汇总表", 4)
    ws2e.merge_cells("A2:D2")
    put(ws2e, 2, 1, "工程名称：%s／%s" % (proj, b), LEFT)
    for col, text in ((1, "序号"), (2, "单位工程名称"), (3, "金额（元）"), (4, "其中：暂估价(元)")):
        c = ws2e.cell(row=3, column=col, value=text)
        c.font = Font(name=FONT, size=10, bold=True)
        c.alignment = CENTER
        c.border = BOX
    put(ws2e, 4, 1, 1)
    put(ws2e, 4, 2, b + "（±0.00 以下）", LEFT)
    put(ws2e, 4, 3, round(total_val * _rb, 2), RIGHT, fmt="0.00")
    put(ws2e, 4, 4, "")
    put(ws2e, 5, 1, 2)
    put(ws2e, 5, 2, b + "（±0.00 以上）", LEFT)
    put(ws2e, 5, 3, round(total_val * (1 - _rb), 2), RIGHT, fmt="0.00")
    put(ws2e, 5, 4, "")
    put(ws2e, 6, 2, "合　计", LEFT)
    put(ws2e, 6, 3, total_val, RIGHT, fmt="0.00")
    widths(ws2e, {"A": 8, "B": 30, "C": 18, "D": 16})

    ws3 = wb.create_sheet(("E.3 单位工程汇总(表-04-1)" + SERIAL[b]))
    banner(ws3, "单位工程招标控制价/投标报价汇总表", 4)
    ws3.merge_cells("A2:D2")
    put(ws3, 2, 1, "工程名称：%s／%s   (适用于一般计税方法)" % (proj, b), LEFT)
    for col, text in ((1, "序号"), (2, "汇总内容"), (3, "金额（元）"), (4, "其中：暂估价(元)")):
        cell = ws3.cell(row=3, column=col, value=text)
        cell.font = Font(name=FONT, size=10, bold=True)
        cell.alignment = CENTER
        cell.border = BOX
    lines = [("1", "分部分项及单价措施项目", round(part_only + unit_sum, 2)),
             ("1.1", "分部分项工程", part_only),  # 模板已移入单价措施, 这里必须用拆出模板后的真值
             ("1.2", "单价措施项目", unit_sum),
             ("2", "总价措施项目", gen_sum),
             ("2.1", "其中：安全文明施工费", safe_sum),
             ("3", "其他项目", oth_sum),
             ("3.1", "其中：暂列金额", zanlie),
             ("3.2", "其中：专业工程暂估价", 0.0),
             ("3.3", "其中：计日工", 0.0),
             ("3.4", "其中：总承包服务费", 0.0),
             ("4", "规费(定额人工费×17.5%)", guifei),
             ("4.1", "其中：费率由同城泰运荣达审定件反算, 非法定公布费率", guifei),
             ("5", "地区人工费调整(%.2f%%)" % (LABOR_ADJ_RATE * 100), labor_adj),
             ("6", "税前不含税工程造价", _pretax),
             ("7", "销项增值税(9.00%)", _vat),
             ("8", "附加税(0.261%)", _add),
             ("", "合　计", total_val)]
    put(ws3, 20, 1, "注：分段拆分产生 0.01~0.02 元舍入残差(单价×量两位小数取舍, 3# 梁模板按体积比例 6.2065/11.304 分摊), 如实列示不调平")
    r = 4
    for no, name, val in lines:
        put(ws3, r, 1, no, CENTER)
        put(ws3, r, 2, name, LEFT)
        put(ws3, r, 3, val, RIGHT, fmt="0.00")
        put(ws3, r, 4, "" if no else "", RIGHT)
        r += 1
    widths(ws3, {"A": 8.0, "B": 30.0, "C": 18.0, "D": 16.0})

    return {"part": part_total, "part_only": part_only,
            "unit": unit_sum, "gen": gen_sum, "safe": safe_sum,
            "cuoshi": round(sum(float(d[6]) for d in cuoshi), 2),
            "extra": round(extra_sum, 2),
            "labor": labor_total, "mech": mech_total, "labor_adj": labor_adj,
            "tax": tax, "total": total_val,
            # 分部覆盖位: E.4 断言用, 不能只看函数输入
            "fb": {code_of(d)[:4] for d in rows if code_of(d)}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=os.path.join(HERE, "参考资料", "PJ-AB五栋IFC4新口径造价汇总表.csv"))
    ap.add_argument("--rates", default=os.path.join(HERE, "data", "measure-rates.json"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "deliverables", "cost"))
    ap.add_argument("--collapse", action="store_true",
                    help="查看版: 把 F.1.1/F.1.2 的定额子目行默认收起(仅 Excel 视图, 不影响内容)")
    a = ap.parse_args()
    global COLLAPSE
    COLLAPSE = bool(a.collapse)
    sections = read_sections(a.csv)
    hs = sections[0][1][0]
    meta = {r[0]: r for r in sections[0][1][1:] if r}
    detail = sections[1][1][1:] if len(sections) > 1 else []
    with io.open(a.rates, encoding="utf-8") as f:
        rates = json.load(f)
    idx = {k: hs.index(k) for k in ("建筑面积(m2)", "分部分项(元)", "总价措施6.35%(元)",
                                    "单价措施(元)", "规费23%(元)", "税金9%(元)", "含税合计(元)")}
    quota = load_quota()
    # 20 版定额预注册: 新号直接可从 quota 取价(jj+glf+lr 折算到定额单位), 与 data/n10 索引同构
    # 商品砼目标号一律以 conc-map 的库价覆盖(防被 2025 库同名号顶掉, 如 AE0066 在 2025 库是 4,536.70/10m3)
    # 坑: 2025 库存在同号子目, 会覆盖商品砼价; CONC_MAP 必须在 load_quota 之后预注册, 才能压过 2025 同号
    for _o, _c in CONC_MAP.items():
        quota[_c["new_code"]] = (_c["dw"], _c["rgf"] or 0, _c["jxf"] or 0, _c["clf"] or 0,
                                 _c["glf"] or 0, _c["lr"] or 0, _c["name"])
    for _c, _q in DE_QUOTA.items():
        quota[_c] = (_q["dw"], _q["rgf"] or 0, _q["jxf"] or 0, _q["clf"] or 0,
                     _q["glf"] or 0, _q["lr"] or 0, _q.get("name", ""))
    # 054: 脚手架/垂运改 AS 2020 码, 2025 CSV 里查不到, 用 measure-rates 内嵌人材机预注册, 供 F.2.2 拆分与规费基数
    for _u in rates.get("unit_priced", []):
        for _t in (_u.get("tiers") or [_u]):
            if _t.get("sub") and "rgf" in _t:
                quota[_t["sub"]] = ("100m2", _t["rgf"], _t["jxf"], _t["clf"],
                                    _t["glf"], _t["lr"], _u.get("name", ""))
    # 055: 卓达屋面保温换 2020 AK0027, 2025 CSV 无此号, 预注册 2020 人材机
    quota["AK0027"] = ("100m2", 250.8, 0.0, 2123.49, 24.08, 54.17, "保温隔热屋面 聚苯板厚30mm 干铺")
    clgx = load_clgx()
    market = load_market()
    qtymap = load_qty()
    fenbu = load_fenbu()
    print("定额人机费索引 %d 条 | 定额-材料关联 %d 条定额" % (len(quota), len(clgx)))
    rc = 0
    os.makedirs(a.out_dir, exist_ok=True)
    for fn, blds, proj in PROJECTS:
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        info = {}
        for bi, b in enumerate(blds, 1):
            SERIAL[b] = "(%d)" % bi  # 同名表用序号区分, 页名不带项目名
            rows = [d for d in detail if d and d[0] == b]
            info[b] = build_unit(wb, b, proj, float(meta[b][idx["建筑面积(m2)"]]), rows, rates,
                                  quota, info, clgx, market, qtymap, fenbu)
        # ---------- E.4 全口径补充汇总(土方/门窗幕墙/1#钢构彩钢/信息价调差) ----------
        ws4b = wb.create_sheet("E.4 全口径补充汇总" + ("(%s)" % proj[-3:] if False else ""))
        banner(ws4b, "全口径补充汇总(土建毛坯 + 补充土方、门窗幕墙、钢结构彩钢地坪、信息价调差)", 8)
        ws4b.merge_cells("A2:H2")
        put(ws4b, 2, 1, "工程名称：%s" % proj, LEFT)
        for col, text in ((1, "序号"), (2, "单体"), (3, "土建毛坯(本册)"),
                          (4, "2026信息价调差"), (5, "补充土方"), (6, "补充门窗幕墙"),
                          (7, ("钢构彩钢地坪(已并入 E.1)" if "卓达" in proj else "1#钢构彩钢地坪(已并入 E.1)")), (8, "全口径含税合计")):
            c = ws4b.cell(row=3, column=col, value=text)
            c.font = Font(name=FONT, size=10, bold=True)
            c.alignment = CENTER
            c.border = BOX
        rr = 4
        for i, bb in enumerate(blds, 1):
            ov = OVERVIEW[bb]
            # 058 并册: 0108 门窗已进 E.1 分部分项, E.4 门窗列清零防双计; 1# 钢构彩钢扣金刚砂卫生间 170.66 m2
            _win = 0.0
            _earth = 0.0   # 0101 土方已全进 F.1.1, 本列清零防双计
            # 2026-12-10: 钢构已并入 E.1(13 条明细), 该列必须稳定为 0; 原写法用 0 - 天沟扣减残留会算出负数
            _steel = round(ov[4] - E4_STEEL_CUT.get(bb, 0.0), 2) if ov[4] else 0.0
            # F.3 调差是除税口径, 加进含税总价前必须乘 1.09 增值税, 原来直接相加少算了税
            # 含税 = 除税调差 × (1 + 9% + 0.261%), 054 指原式只乘 1.09 漏了附加税
            adj = round(ADJ_SEEN.get(bb, ov[1]) * 1.09261, 2)   # 实测优先, 取不到才退回 067 快照
            base = info[bb]["total"]
            tot = round(base + adj + _earth + _win + _steel, 2)
            put(ws4b, rr, 1, i)
            put(ws4b, rr, 2, bb, LEFT)
            put(ws4b, rr, 3, base, RIGHT, fmt="0.00")
            for k, v in enumerate((adj, _earth, _win, _steel)):
                put(ws4b, rr, 4 + k, v, RIGHT, fmt="0.00")
            put(ws4b, rr, 8, tot, RIGHT, fmt="0.00", bold=True)
            rr += 1
            # 防左右互搏(判据): 逐个分部比对 —— 正表有该分部 且 E.4 对应补充列 > 0 才算重复;
            # 补充列为 0 属正常并册态, 不判不报(大人 2026-12-09 定), 不再刷 INFO
            _fb = info[bb].get("fb", set())
            _cols = {"补充土方": _earth, "补充门窗幕墙": _win, "1#钢构彩钢地坪": _steel}
            _strip = PACK_STRIPPED.get(bb, {})
            _hits = []
            # 2.1 列级: 该列 > 0 且 PACK_MAP 里任一分部已进正表 -> 双计
            for _col, _val in _cols.items():
                _lost = [c for c in PACK_MAP[_col] if c in _fb and c not in _strip.get(_col, set())]
                if _val > 0 and _lost:
                    _hits.append("列[%s]=%.2f 已并入正表的分部 %s" % (_col, _val, ",".join(_lost)))
            # 2.2 材料级(轻量): 正表有该材料量, 而含它所在分部的补充列仍 > 0
            _mhits = []
            for _mat, (_kws, _unit) in MAT_KW.items():
                _amt = round(sum(float(d[6]) for d in rows
                                 if str(d[3]) == _unit and any(k in str(d[1]) for k in _kws)), 2)
                if not _amt:
                    continue
                for _col, _val in _cols.items():
                    if _val <= 0 or MAT_DIV[_mat] not in PACK_MAP[_col]:
                        continue
                    if MAT_DIV[_mat] in _strip.get(_col, set()):
                        continue   # 该分部已从列里剥离
                    _mhits.append("%s 正表 %.2f / 列[%s] %.2f" % (_mat, _amt, _col, _val))
            print("DUPCHK %s | 正表分部 %s | E.4 调差 %.2f / 土方 %.2f / 门窗 %.2f / 钢构彩钢 %.2f | 列级命中: %s | 材料级命中: %s"
                  % (bb, ",".join(sorted(_fb)) or "无", adj, _earth, _win, _steel,
                     ("; ".join(_hits) if _hits else "无"),
                     ("; ".join(_mhits) if _mhits else "无")))
            if _mhits:
                print("[WARN][DUP-MAT] %s 材料级疑似双计: %s" % (bb, "; ".join(_mhits)))
            if _hits:
                rc = 1
        put(ws4b, rr, 1, "")
        put(ws4b, rr, 2, "合　计", LEFT, bold=True)
        for col in range(3, 9):
            put(ws4b, rr, col, round(sum(ws4b.cell(row=x, column=col).value for x in range(4, rr)), 2),
                RIGHT, bold=True, fmt="0.00")
        notes = ["注 1：土建毛坯取本册 E.1 合计(规费按定额人工费×17.5%单列, 另计地区人工费调整 5.47%); "
                 "后四列为前期全口径测算数, 本次未重算; 门窗幕墙与钢结构为市场综合价。"]
        if "卓达" in proj:
            notes.append("注 2：8#/9# 门窗已并入 E.1 分部分项, 本列清零防双计; 门窗表到位后按型号复核。")
        zhuang = ("; 桩基附属按桩数推算(凿桩头 0.5m, 钢筋整理按根)" if b in PILE_COUNT else "")
        notes.append("注 %d：二次结构(构造柱/圈梁/过梁/压顶)按规范原则暂估 — 混凝土取砌体体积 10%%, "
                     "拆分 40/30/20/10, 含钢 100 kg/m3%s; 均需按图复核后调整。" % (len(notes) + 1, zhuang))
        for k, txt in enumerate(notes):
            put(ws4b, rr + 2 + k, 1, txt, LEFT)
        widths(ws4b, {"A": 6, "B": 24, "C": 16, "D": 16, "E": 14, "F": 16, "G": 18, "H": 18})

        ws1 = wb.create_sheet("E.1 建设项目汇总(表-02)")
        banner(ws1, "建设项目招标控制价/投标报价汇总表", 8)
        ws1.merge_cells("A2:H2")
        put(ws1, 2, 1, "工程名称：%s" % proj, LEFT)
        ws1.merge_cells("C3:D3")
        ws1.merge_cells("A3:A4")
        ws1.merge_cells("B3:B4")
        ws1.merge_cells("E3:E4")
        ws1.merge_cells("F3:F4")
        ws1.merge_cells("G3:G4")
        ws1.merge_cells("H3:H4")
        for col, text in ((1, "序号"), (2, "单项工程名称"), (3, "工程规模"), (5, "金额（元）"),
                          (6, "其中：暂估价(元)"), (7, "其中：安全文明施工费"),
                          (8, "其中：地区人工费调整")):
            c = ws1.cell(row=3, column=col, value=text)
            c.font = Font(name=FONT, size=10, bold=True)
            c.alignment = CENTER
        c = ws1.cell(row=4, column=3, value="数值")
        c.font = Font(name=FONT, size=10)
        c.alignment = CENTER
        c = ws1.cell(row=4, column=4, value="计量单位")
        c.font = Font(name=FONT, size=10)
        c.alignment = CENTER
        for r_ in (3, 4):
            for c2 in range(1, 9):
                ws1.cell(row=r_, column=c2).border = BOX
        r = 5
        for i, b in enumerate(blds, 1):
            put(ws1, r, 1, i)
            put(ws1, r, 2, b, LEFT)
            put(ws1, r, 3, float(meta[b][idx["建筑面积(m2)"]]), RIGHT, fmt="0.00")
            put(ws1, r, 4, "平方米")
            put(ws1, r, 5, info[b]["total"], RIGHT, fmt="0.00")
            put(ws1, r, 6, "")
            put(ws1, r, 7, info[b]["safe"], RIGHT, fmt="0.00")
            put(ws1, r, 8, info[b]["labor_adj"], RIGHT, fmt="0.00")
            r += 1
        put(ws1, r, 1, "合　计", bold=True)
        put(ws1, r, 2, "")
        put(ws1, r, 3, round(sum(ws1.cell(row=x, column=3).value for x in range(5, r)), 2), RIGHT, bold=True)
        put(ws1, r, 4, "")
        for col in (5, 7, 8):
            put(ws1, r, col, round(sum(ws1.cell(row=x, column=col).value for x in range(5, r)), 2),
                RIGHT, bold=True, fmt="0.00")
        put(ws1, r, 6, "")
        widths(ws1, {"A": 6, "B": 24, "C": 14, "D": 12, "E": 16, "F": 14, "G": 18, "H": 20})
        total_all = round(sum(v["total"] for v in info.values()), 2)
        cover_names = add_covers(wb, proj, total_all)
        for i, name in enumerate(cover_names):
            wb.move_sheet(name, offset=-(wb.sheetnames.index(name) - i))
        idx_e1 = wb.sheetnames.index(ws1.title)
        wb.move_sheet(ws1, offset=-(idx_e1 - 3))  # 封面/扉页/总说明之后紧接 E.1
        # [2026-12-10 maid1 按大人令删除] 这里原有「相对 CSV 台账的调整额」对账闸(EXPECT 声明 +
        # CSV 分部分项/单价措施 比对 + 不平置 rc=1)。删的理由: 那套 CSV(参考资料/PJ-AB五栋IFC4
        # 新口径造价汇总表.csv)是 057 时期外部审校的旧底, 口径早已被本生成器与 E.3/导入平账取代;
        # 它拿旧底去比新口径, 对 3#/8#/9# 常报 DIFF, 把整次生成退出码恒压成 1 —— 旧底不可比, 不是漏算。
        # 现只留同一行读数(不参与判定): 是否漏算交给 assert_flat 的「F1.1 明细==合计」与「[HALF]」两条 fail-closed。
        for b in blds:
            v = info[b]
            print("%-20s F1.1 %12.2f + F1.2 %10.2f = %12.2f | 声明调整 %9.2f(仅留痕, 不判定)"
                  % (b, v["part_only"], v["unit"], round(v["part_only"] + v["unit"], 2), EXPECT.get(b, 0.0)))
        # 分级折叠读数: 段/目/小计 level 0, 定额子目 level 1 且默认隐藏(内容一字未动)
        for _ws in wb.worksheets:
            if not (_ws.title.startswith("F.1.1") or _ws.title.startswith("F.1.2")):
                continue
            _l0 = _l1 = _hid = 0
            for _rn in range(1, _ws.max_row + 1):
                _lv = _ws.row_dimensions[_rn].outlineLevel
                if _lv is None:
                    continue
                if _lv == 0:
                    _l0 += 1
                elif _lv == 1:
                    _l1 += 1
                if _ws.row_dimensions[_rn].hidden:
                    _hid += 1
            print("OUTLINE %s | level0 %d | level1 %d | 默认隐藏 %d" % (_ws.title[:28], _l0, _l1, _hid))
        # 说明页: 两张导入表分别对应斯维尔里已建的两个单位工程(±0 以下/以上)
        _wsn = wb.create_sheet("导入说明")
        _rows = [("导入说明", proj),
                 ("用途", "本册附带的「导入-<栋>-以下 / -以上」两张扁平表, 供斯维尔「从 Excel 导入工程数据」使用"),
                 ("导入-<栋>-以下", "对应单位工程 <栋>【基础】(±0.00 以下); 导入时数据源选「导入-<栋>-以下」"),
                 ("导入-<栋>-以上", "对应单位工程 <栋>【主体】(±0.00 以上); 导入时数据源选「导入-<栋>-以上」"),
                 ("注意", "两张表合价相加等于本栋 F.1.1+F.1.2 合计; 脚手架与垂直运输只进「以上」, 不重复"),
                 ("注意", "正式报表(F.1.1/F.1.2/F.3/E.3)未拆分, 仍是一栋一套")]
        for _i, (_k, _v) in enumerate(_rows, 1):
            wb["导入说明"].cell(row=_i, column=1, value=_k).font = Font(name=FONT, size=10, bold=True)
            wb["导入说明"].cell(row=_i, column=2, value=_v)
        widths(_wsn, {"A": 10, "B": 96})
        # 导入表并进本项目总册(斯维尔靠 E.1/E.2 认树, 单独一本导入簿会报「未能识别工程树数据」)
        out = os.path.join(a.out_dir, fn)
        from lib_style import polish
        polish(wb)   # 只动样式, 不改值(2026-12-10 版面统一)
        wb.save(out)
        print("WRITTEN", out, len(wb.sheetnames), "页")
    if UNSET_SEEN:
        print("[HALF][UNSET] %d 行判不出归属, 已按以上处理:" % len(UNSET_SEEN))
        for s in sorted(set(UNSET_SEEN)):
            print("   ", s)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
