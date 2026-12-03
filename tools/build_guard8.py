"""8# 门卫室第一版整栋: 轴网 + 独基 + 柱 + 外墙带

做什么
  用 Part 盒体建 8# 门卫室的骨架与围护: 3x2 轴网、六组两阶独基、六根 400 柱、200 厚外墙环
  洞口暂不进, 因为洞口实测坐标全落在 9# 那幅图上, 8# 的洞要重定位
入口
  set G8_OUT=<输出FCStd, 必须全ASCII路径>  FreeCADCmd tools/build_guard8.py
判据
  柱心距 4400x4600(轴网 4500x4800 各减 100 偏心); 基础顶 -0.150, 屋面 3.800, 净高 3950
  体积自核: 柱 6 根合计应等于 6*0.4*0.4*3.95 等于 3.792
变更
  2026-12-04 首版. 只用 Part, 不用 Arch(无头会崩)
踩过
  Arch 工作台在 Windows 无头模式崩过, 整条路线改成 Part 盒体
  脚本必须存成 UTF-8 带 BOM: FreeCADCmd 按系统 GBK 解码脚本, 无 BOM 时中文直接让进程崩,
  报错只有一句 Application unexpectedly terminated, 什么都不打印
  FreeCADCmd 拿不到传入参数, sys.argv[1] 是脚本名, 会把输出存成 <脚本名>.FCStd, 故走 G8_OUT 环境变量
  FreeCADCmd 存不了中文路径, 目标目录必须全 ASCII, 中文名由外部 cp 过去
"""
import os

import FreeCAD as App
import Part

AX_X = [0.0, 4500.0, 9000.0]
AX_Y = [0.0, 4800.0]
INSET = 100.0
COL = 400.0
Z_BASE = -150.0
Z_ROOF = 3800.0
WALL_T = 200.0
FOOT_BOT = -1200.0
FOOTS = [(1800, 1100), (1900, 1100), (2000, 1200), (1900, 1100), (1700, 1000), (2000, 1200)]


def box(doc, name, label, x0, y0, z0, dx, dy, dz):
    b = Part.makeBox(dx, dy, dz, App.Vector(x0, y0, z0))
    o = doc.addObject("Part::Feature", name)
    o.Label = label
    o.Shape = b
    return o


def main():
    out = os.environ.get("G8_OUT", "")
    if not out:
        print("FATAL: set G8_OUT to an ASCII path")
        return
    doc = App.newDocument("guard8")
    cols = [(ax + INSET, ay + INSET) for ax in AX_X for ay in AX_Y]
    for i, ax in enumerate(AX_X):
        box(doc, "AxisX" + str(i + 1), "竖轴" + str(i + 1), ax, -1500, 0, 40, 7800, 40)
    for j, ay in enumerate(AX_Y):
        box(doc, "AxisY" + str(j + 1), "横轴" + str(j + 1), -1500, ay, 0, 12000, 40, 40)
    for k, (cx, cy) in enumerate(cols, 1):
        w1, w2 = FOOTS[k - 1]
        box(doc, "Foot" + str(k), "独基_下阶" + str(k), cx - w1 / 2, cy - w1 / 2, FOOT_BOT, w1, w1, 600)
        box(doc, "FootTop" + str(k), "独基_上阶" + str(k), cx - w2 / 2, cy - w2 / 2, FOOT_BOT + 600, w2, w2, 450)
        box(doc, "Col" + str(k), "柱" + str(k), cx - COL / 2, cy - COL / 2, Z_BASE, COL, COL, Z_ROOF - Z_BASE)
    ox0, oy0 = -INSET - WALL_T / 2, -INSET - WALL_T / 2
    ox1, oy1 = 9000 + INSET + WALL_T / 2, 4800 + INSET + WALL_T / 2
    hz = Z_ROOF - Z_BASE
    box(doc, "WallS", "外墙_南", ox0, oy0, Z_BASE, ox1 - ox0, WALL_T, hz)
    box(doc, "WallN", "外墙_北", ox0, oy1 - WALL_T, Z_BASE, ox1 - ox0, WALL_T, hz)
    box(doc, "WallW", "外墙_西", ox0, oy0 + WALL_T, Z_BASE, WALL_T, oy1 - oy0 - 2 * WALL_T, hz)
    box(doc, "WallE", "外墙_东", ox1 - WALL_T, oy0 + WALL_T, Z_BASE, WALL_T, oy1 - oy0 - 2 * WALL_T, hz)
    doc.recompute()
    v_col = sum(o.Shape.Volume for o in doc.Objects if o.Name.startswith("Col"))
    v_foot = sum(o.Shape.Volume for o in doc.Objects if o.Name.startswith("Foot"))
    v_wall = sum(o.Shape.Volume for o in doc.Objects if o.Name.startswith("Wall"))
    doc.saveAs(out)
    print("OK objects", len(doc.Objects), "col", round(v_col / 1e9, 4),
          "foot", round(v_foot / 1e9, 4), "wall", round(v_wall / 1e9, 4))


main()
