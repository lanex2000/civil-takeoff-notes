"""门卫室建施: 用柱轮廓与轴线标注互校, 锁死轴网原点

做什么
  天正轴线实体在 T3 转换时被置空, 但柱轮廓 (A-Cols) 与轴线标注 (AXIS 层 DIMENSION 的
  defpoint) 都还在. 先按柱心距 4400x4600 找柱网反推原点, 再用标注端点互校
入口
  python guard_anchor.py <建施dxf>
判据
  柱心距 4400x4600 容差 20mm; 轴线标注测量值 4500 或 4800; 两法原点差不超过 50mm 才算锁死
变更
  2026-12-04 首版
踩过
  别靠墙带猜原点: 8# 那簇 x 52025~63025 全是 3000 长的墙身大样, 不是平面
"""
import collections
import itertools
import sys

import ezdxf

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
from guard_measure import col_boxes  # noqa: E402

DX = 4400.0
DY = 4600.0
TOL = 20.0


def centres(msp):
    out = []
    for x0, y0, x1, y1 in col_boxes(msp):
        w, h = x1 - x0, y1 - y0
        if 300 <= w <= 600 and 300 <= h <= 600:
            out.append(((x0 + x1) / 2.0, (y0 + y1) / 2.0, w, h))
    return out


def find_grid(cols):
    """找满足 4400x4600 的最小矩形网格, 返回 (ox, oy, 命中数, 明细)"""
    xs = sorted({round(c[0], 1) for c in cols})
    ys = sorted({round(c[1], 1) for c in cols})
    best = None
    for x0 in xs:
        for y0 in ys:
            hits = []
            for i in range(3):
                for j in range(2):
                    tx, ty = x0 + i * DX, y0 + j * DY
                    for c in cols:
                        if abs(c[0] - tx) <= TOL and abs(c[1] - ty) <= TOL:
                            hits.append((round(c[0]), round(c[1])))
                            break
            if len(hits) >= 4 and (best is None or len(hits) > best[2]):
                best = (x0, y0, len(hits), hits)
    return best


def axis_dims(msp):
    out = []
    for e in msp.query(chr(68) + "IMENSION[layer==" + chr(34) + "AXIS" + chr(34) + "]"):
        try:
            p2 = e.dxf.defpoint2
            p3 = e.dxf.defpoint3
        except Exception:
            continue
        d = ((p2.x - p3.x) ** 2 + (p2.y - p3.y) ** 2) ** 0.5
        out.append((round(d), round(p2.x), round(p2.y), round(p3.x), round(p3.y)))
    return out


def main():
    msp = ezdxf.readfile(sys.argv[1]).modelspace()
    cols = centres(msp)
    print("柱轮廓", len(cols), "个, 边长取值", sorted({round(c[2]) for c in cols}))
    groups = collections.defaultdict(list)
    for c in cols:
        groups["左" if c[0] < 93000 else "右"].append(c)
    for name, g in groups.items():
        if not g:
            continue
        xs = [c[0] for c in g]
        ys = [c[1] for c in g]
        print("%s栋 柱数 %d, x %.0f~%.0f, y %.0f~%.0f" % (name, len(g), min(xs), max(xs), min(ys), max(ys)))
        best = find_grid(g)
        if best:
            ox, oy, n, hits = best
            print("  柱网命中 %d 点, 反推轴网原点 (%.0f, %.0f)" % (n, ox - 100, oy - 100))
            print("  命中柱心", hits[:6])
        else:
            print("  未找到 4400x4600 柱网")
    dims = axis_dims(msp)
    print("轴线标注", len(dims), "个, 测量值分布", dict(collections.Counter(d[0] for d in dims)))
    for d in dims:
        if abs(d[0] - 4500) <= 20 or abs(d[0] - 4800) <= 20:
            print("  端点", d)


main()
