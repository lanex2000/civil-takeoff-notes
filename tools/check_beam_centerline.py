"""核验梁中心线: 每根两侧是否真有轮廓边, 以及多少轮廓段没被用上

做什么
  读 beam_centerline.py 产出的 csv, 回到 DXF 里逐根查两侧 w/2 处是否有平行边,
  并统计轮廓段消耗率. 取段逻辑直接 import beam_centerline.segs_of, 不另写一套.
入口
  python check_beam_centerline.py <dxf> <梁层1[,梁层2...]> <中心线csv>
判据
  两侧边都在且沿梁覆盖 >= 55% 才算通过; 消耗率低于 70% 说明配对漏了, 要查白名单
变更
  2026-12-04 首版. 上一版只读顶层 LINE 也不展开块, 2# 251 根全判缺边, 是验具太弱
踩过
  块内子实体必须与主工具同源展开, 否则两套取段口径会得出相反结论
"""
import csv
import math
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
from beam_centerline import segs_of  # noqa: E402

EDGE_TOL = 12.0
COVER = 0.55


def main():
    dxf, layers_arg, csv_path = sys.argv[1], sys.argv[2], sys.argv[3]
    layers = set(layers_arg.split(","))
    import ezdxf

    segs = segs_of(ezdxf.readfile(dxf).modelspace(), layers)

    rows = []
    with open(csv_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append((float(r["x1"]), float(r["y1"]), float(r["x2"]), float(r["y2"]),
                         int(r["width"])))

    used = set()
    bad = []
    for k, (x1, y1, x2, y2, w) in enumerate(rows):
        ang = math.atan2(y2 - y1, x2 - x1)
        ca, sa = math.cos(ang), math.sin(ang)
        L = math.hypot(x2 - x1, y2 - y1)
        sides = [0, 0]
        for i, ((ax, ay), (bx, by)) in enumerate(segs):
            va = -(ax - x1) * sa + (ay - y1) * ca
            vb = -(bx - x1) * sa + (by - y1) * ca
            if abs(va - vb) > 3.0:
                continue
            if abs(abs(va) - w / 2.0) > EDGE_TOL:
                continue
            ua = (ax - x1) * ca + (ay - y1) * sa
            ub = (bx - x1) * ca + (by - y1) * sa
            cov = (min(max(ua, ub), L) - max(min(ua, ub), 0.0)) / L
            if cov >= COVER:
                sides[0 if va > 0 else 1] += 1
                used.add(i)
        if 0 in sides:
            bad.append((k, round(x1), round(y1), round(x2), round(y2), w, sides))

    print("中心线", len(rows), "两侧都有边", len(rows) - len(bad), "缺边", len(bad))
    for b in bad[:10]:
        print("  缺边", b)
    left = [i for i in range(len(segs)) if i not in used]
    print("轮廓段", len(segs), "被吃掉", len(used), "消耗率",
          round(len(used) * 100.0 / max(len(segs), 1), 1), "%")
    for i in left[:6]:
        (ax, ay), (bx, by) = segs[i]
        print("  余", round(ax), round(ay), round(bx), round(by))


if __name__ == "__main__":
    main()
