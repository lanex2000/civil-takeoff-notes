# -*- coding: utf-8 -*-
"""dxf_leak_scan.py — 图纸证据 vs 总册现状, 出五栋 x 17 分部的防漏核对表

做什么: 扫 deliveries/dxf 里 5 份 DXF 的 TEXT/MTEXT 与图层名, 按国标 0101~0117 分部关键词统计命中,
        再与两本总册 F.1.1 的清单项比对, 每格给出 已入账 / 图纸有待补 / 图纸未见 三态
入口: python -X utf8 tools/dxf_leak_scan.py --out 参考资料/防漏核对-五栋17分部.md
判据: 每栋每分部都有明确结论; 命中次数与清单项数为 0 且图纸有词 -> 标 待补
变更: 2026-12-09 建立. 起因: Neon 069 提的漏项风险, 要求按 17 分部逐项清零
踩过: 图纸文字多为块内属性, 需炸开块引用(BLOCK)后再取 TEXT/ATTRIB, 否则命中数偏低
"""
import argparse
import io
import os
import re
import sys

import ezdxf

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 图 -> 单体
DRAWINGS = [
    ("a_bldg_t3.dxf", "1#厂房"),
    ("s2_t3.dxf", "2#综合楼"),
    ("s3_t3.dxf", "3#门卫室及设备用房"),
    ("g8_exp.dxf", "8#门卫室"),
    ("zd_struct.dxf", "9#门卫室"),
]

# 国标 17 分部 + 关键词
SECTIONS = [
    ("0101", "土石方工程", ["土方", "挖土", "回填", "基坑", "支护", "余方", "弃置", "平整"]),
    ("0103", "桩基工程", ["桩", "灌注", "成孔", "破桩头", "声测", "泥浆", "钢筋笼"]),
    ("0104", "砌筑工程", ["砌块", "砌体", "加气", "砖墙", "砌筑"]),
    ("0105", "混凝土及钢筋混凝土", ["混凝土", "砼", "框架梁", "楼板", "框架柱", "剪力墙", "楼梯",
                                   "钢筋", "承台", "独立基础", "筏板"]),
    ("0106", "金属结构工程", ["钢柱", "钢梁", "檩条", "钢构", "压型", "型钢", "H型"]),
    ("0107", "门窗工程", ["门窗", "防火门", "卷帘门", "百叶窗", "提升门", "铝合金窗", "窗表", "门表"]),
    ("0108", "屋面及防水工程", ["防水", "屋面", "卷材", "涂膜", "止水", "排水"]),
    ("0109", "保温隔热防腐", ["保温", "隔热", "防腐", "防火涂料", "岩棉"]),
    ("0110", "楼地面装饰", ["地砖", "地坪", "金刚砂", "耐磨", "踢脚", "石材地面"]),
    ("0111", "墙柱面装饰", ["抹灰", "涂料", "真石漆", "面砖", "干挂", "石材", "幕墙"]),
    ("0112", "天棚工程", ["吊顶", "天棚", "顶棚"]),
    ("0113", "油漆涂料裱糊", ["油漆", "涂料", "乳胶漆"]),
    ("0114", "其他装饰", ["栏杆", "扶手", "雨篷", "台阶", "坡道"]),
    ("0115", "其他", ["集水坑", "后浇带", "预埋", "锚栓", "压顶", "构造柱", "圈梁", "过梁"]),
    ("0116", "拆除工程", ["拆除", "剔凿"]),
    ("0117", "措施项目", ["脚手架", "模板", "垂直运输", "超高", "大型机械", "排水降水"]),
]


def texts_of(path, cap=400000):
    doc = ezdxf.readfile(path)
    out = []
    for e in doc.modelspace():
        t = e.dxftype()
        if t in ("TEXT", "MTEXT"):
            out.append(str(getattr(e.dxf, "text", "") or e.text or ""))
        elif t == "INSERT":
            for att in getattr(e, "attribs", []):
                out.append(str(att.dxf.text or ""))
        if len(out) > cap:
            break
    layers = [ly.dxf.name for ly in doc.layers]
    return out, layers


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dxf-dir", default=os.path.join(HERE, "deliverables", "dxf"))
    ap.add_argument("--out", default=os.path.join(HERE, "参考资料", "防漏核对-五栋17分部.md"))
    a = ap.parse_args()

    # 总册已有清单项: 用 17 分部编码前四位判断
    import openpyxl
    have = {}
    for fn, blds in (("四川优邦智能科技有限公司营山厂区项目-三栋造价总册.xlsx",
                      ["1#厂房", "2#综合楼", "3#门卫室及设备用房"]),
                     ("营山县卓达综合物流基地及分拣配送中心建设项目-门卫室两栋造价总册.xlsx",
                      ["8#门卫室", "9#门卫室"])):
        p = os.path.join(HERE, "deliverables", "cost", fn)
        if not os.path.exists(p):
            continue
        wb = openpyxl.load_workbook(p, data_only=True)
        for b in blds:
            codes = set()
            for s in wb.sheetnames:
                if not s.startswith("F.1.1"):
                    continue
                ws = wb[s]
                if b not in str(ws["A2"].value or ""):
                    continue
                for row in ws.iter_rows(min_row=4, values_only=True):
                    c = row[1]
                    if isinstance(c, str) and re.fullmatch(r"\d{9,12}", c):
                        codes.add(c[:4])
            have[b] = codes

    rows = []
    for fn, b in DRAWINGS:
        p = os.path.join(a.dxf_dir, fn)
        if not os.path.exists(p):
            rows.append((b, fn, None, None))
            continue
        txt, layers = texts_of(p)
        blob = " ".join(txt) + " " + " ".join(layers)
        rows.append((b, fn, blob, len(txt)))

    lines = ["# 五栋 x 17 分部 防漏核对表", "",
             "> 生成 %s | 图纸证据取自 deliverables/dxf 的 TEXT/MTEXT/属性与图层名 | 结论三态: 已入账 / 图纸有·待补 / 图纸未见" %
             __import__("time").strftime("%Y-%m-%d %H:%M"), "",
             "| 分部 | 名称 |" + "".join(" %s |" % b for _, b in DRAWINGS),
             "| --- | --- |" + " --- |" * len(DRAWINGS)]
    gaps = []
    for code, name, kws in SECTIONS:
        cells = []
        for b, fn, blob, n in rows:
            if blob is None:
                cells.append("图缺")
                continue
            hit = sum(blob.count(k) for k in kws)
            inbook = code in have.get(b, set())
            if inbook:
                cells.append("已入账")
            elif hit:
                cells.append("图纸有·待补(%d)" % hit)
                gaps.append((b, code, name, hit))
            else:
                cells.append("图纸未见")
        lines.append("| %s | %s |" % (code, name) + "".join(" %s |" % c for c in cells))
    lines += ["", "## 待补清单(图纸命中但总册无项)", "",
              "| 单体 | 分部 | 名称 | 图纸命中次数 |", "| --- | --- | --- | ---: |"]
    for b, code, name, hit in sorted(gaps, key=lambda x: -x[3]):
        lines.append("| %s | %s | %s | %d |" % (b, code, name, hit))
    lines += ["", "## 口径说明", "",
              "- 「已入账」= 总册 F.1.1 里该栋有该分部编码的清单项(仅证有项, 不证量够)",
              "- 「图纸有·待补」= 图纸文字/图层命中该分部关键词, 但总册无对应清单项",
              "- 关键词命中是线索不是结论, 补量前需回图核尺寸与做法"]
    with io.open(a.out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("图纸 %d 份 | 待补格 %d | 输出 %s" % (len(rows), len(gaps), a.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
