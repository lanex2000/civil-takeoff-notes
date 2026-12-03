"""门卫室 建施: 把墙带与洞口连坐标一起导成 CSV

做什么
  guard_measure.py 只打印统计量, 这里复用它的 wall_band 与 gaps, 把每段墙带、每处洞口
  连同坐标一起落表, 供建模脚本按坐标切洞口
入口
  python guard_openings.py <dxf> <输出csv>
判据
  墙带取 A-Wall-Patt 填充外框, 厚度取最短边长; 洞口取同轴线共线墙带的端距
变更
  2026-12-04 首版
踩过
  洞口绝不能从门窗块外接框推: 门扇符号只有 1137x67, 整圆展开还会把 731 撑成两倍
"""
import collections
import csv
import sys

import ezdxf

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
from guard_measure import gaps, wall_band  # noqa: E402


def main():
    path, out = sys.argv[1], sys.argv[2]
    msp = ezdxf.readfile(path).modelspace()
    bands = []
    for e in msp.query(chr(72) + "ATCH[layer==" + chr(34) + "A-Wall-Patt" + chr(34) + "]"):
        for p in e.paths:
            pts = [(v[0], v[1]) for v in p.vertices] if hasattr(p, "vertices") else []
            if len(pts) >= 4:
                bands.append(wall_band(pts))

    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kind", "axis", "normal", "start", "end", "thick"])
        for axis, c, s, e, t in bands:
            w.writerow(["band", axis, round(c, 1), round(s, 1), round(e, 1), round(t, 1)])
        for axis, c, s, e, g, t in gaps(bands):
            w.writerow(["gap", axis, round(c, 1), round(s, 1), round(e, 1), round(t, 1)])
    print("bands", len(bands), "gaps", len(gaps(bands)))


main()
