"""梁中心线推导: 把梁的双线轮廓成对配对, 反推中心线与梁宽

做什么
  从结构平面 DXF 的梁轮廓层取线段, 按角度分桶后配对两条平行边,
  距离落在梁宽白名单内的成对线段即一根梁, 输出中心线 + 梁宽 + 长度.
入口
  python beam_centerline.py <dxf> <梁层1[,梁层2...]> <输出csv> [--hist]
判据
  成对条件: 角度差 <= 2 度, 垂距落在 {200,250,300,350,400} ± 10mm,
  沿梁方向重叠 >= 600mm. 统计量看 --hist 的垂距直方图, 白名单由它校准.
变更
  2026-12-04 首版: 只做配对与中心线, 不做交点延伸 (延伸另立一步, 单独验)
踩过
  S-BEAM_CON 里放的是轮廓双线不是中心线, 只按 250 一对 就能看出 (405698 与 405448)
  块内子实体常在 0 层, 必须先展开块再按父块层归属, 否则整层取不到
"""
import collections
import csv
import math
import sys

import ezdxf

WIDTHS = (200.0, 250.0, 300.0, 350.0, 400.0)
W_TOL = 10.0
ANG_TOL = 2.0
MIN_OVERLAP = 600.0
MIN_LEN = 500.0
PARA_TOL = 2.0


def segs_of(msp, layers):
    """收梁线段: 顶层与块内都收, 块内 0 层子实体继承父块层"""
    out = []

    def push(a, b):
        if math.hypot(b[0] - a[0], b[1] - a[1]) >= MIN_LEN:
            out.append((a, b))

    def take(e, inherit=None):
        layer = e.dxf.layer
        if layer == "0" and inherit:
            layer = inherit
        if layer not in layers:
            return
        t = e.dxftype()
        if t == "LINE":
            push((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y))
        elif t == "LWPOLYLINE":
            pts = [(q[0], q[1]) for q in e.get_points("xy")]
            for i in range(len(pts) - 1):
                push(pts[i], pts[i + 1])

    for e in msp:
        if e.dxftype() == "INSERT":
            for v in e.virtual_entities():
                take(v, e.dxf.layer)
        else:
            take(e)
    return out


def ang_of(seg):
    (x1, y1), (x2, y2) = seg
    return math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0


def to_local(seg, a_deg):
    """转到沿梁(u)/法向(v)坐标系, 原点不动"""
    r = math.radians(a_deg)
    c, s = math.cos(r), math.sin(r)

    def f(p):
        return (p[0] * c + p[1] * s, -p[0] * s + p[1] * c)

    (u1, v1), (u2, v2) = f(seg[0]), f(seg[1])
    if u1 > u2:
        u1, u2, v1, v2 = u2, u1, v2, v1
    return (u1, (v1 + v2) / 2.0), (u2, (v1 + v2) / 2.0)


def to_world(u, v, a_deg):
    r = math.radians(a_deg)
    c, s = math.cos(r), math.sin(r)
    return (u * c - v * s, u * s + v * c)


def nearest_width(dv):
    for w in WIDTHS:
        if abs(dv - w) <= W_TOL:
            return w
    return None


def has_line_between(segs, angs, i, v_lo, v_hi, u_lo, u_hi):
    """两根边线之间是否还夹着第三条平行线: 夹着就不是同一根梁的两个面

    3# 实测有 9 对被凑成 354 宽, 正是「甲梁近边配乙梁远边」, 而梁宽文字只有 200/250,
    光看两侧有点位是发现不了的, 必须查中间空不空.
    """
    r = math.radians(angs[i])
    c, s = math.cos(r), math.sin(r)
    for k, (p, q) in enumerate(segs):
        if k == i:
            continue
        ax, ay = p
        bx, by = q
        if min(abs(angs[k] - angs[i]), 180 - abs(angs[k] - angs[i])) > ANG_TOL:
            continue
        va = -ax * s + ay * c
        vb = -bx * s + by * c
        if abs(va - vb) > PARA_TOL:
            continue
        v = (va + vb) / 2.0
        if not (v_lo + 3.0 < v < v_hi - 3.0):
            continue
        ua = ax * c + ay * s
        ub = bx * c + by * s
        if min(max(ua, ub), u_hi) - max(min(ua, ub), u_lo) >= MIN_OVERLAP:
            return True
    return False


def pairs_of(segs):
    """逐对配对: 以主线的真实方向取局部系, 副线两端垂向偏移必须同值同侧

    不用固定角度桶. 桶宽 2 度时 4m 长的斜梁两端会漂 140mm, 配对距离自己就散了,
    3# 那 22 根斜梁整批失真就是这么来的. 改为主线的真实方向, 再要求副线两端
    垂向偏移之差 <= PARA_TOL, 平行性由数据自己证明.
    """
    out = []
    hist = collections.Counter()
    drop = collections.Counter()
    order = sorted(range(len(segs)), key=lambda i: ang_of(segs[i]))
    angs = [ang_of(segs[i]) for i in order]
    for ii, i in enumerate(order):
        a = angs[ii]
        p0, p1 = to_local(segs[i], a)
        for jj in range(ii + 1, len(order)):
            if angs[jj] - a > ANG_TOL:
                break
            j = order[jj]
            r = math.radians(a)
            c, s = math.cos(r), math.sin(r)
            (x1, y1), (x2, y2) = segs[j]
            v1 = -x1 * s + y1 * c
            v2 = -x2 * s + y2 * c
            if abs(v1 - v2) > PARA_TOL:
                continue
            dv = v1 - p0[1]
            w = nearest_width(abs(dv))
            if w is None:
                drop["不在梁宽白名单"] += 1
                continue
            hist[round(abs(dv))] += 1
            u1 = x1 * c + y1 * s
            u2 = x2 * c + y2 * s
            lo = max(p0[0], min(u1, u2))
            hi = min(p1[0], max(u1, u2))
            if hi - lo < MIN_OVERLAP:
                drop["沿梁重叠不足"] += 1
                continue
            v_mid = p0[1] + dv / 2.0
            if has_line_between(segs, angs, i, min(p0[1], p0[1] + dv), max(p0[1], p0[1] + dv),
                                lo, hi):
                drop["中间夹着平行线"] += 1
                continue
            out.append((a, w, v_mid, lo, hi, i, j))
    return out, hist, drop


def merge_collinear(lines, segs):
    """同角度、同法向的共线中心线首尾相接则并成一根; 保留一对源边便于回溯"""
    groups = collections.defaultdict(list)
    for ang, w, v, u0, u1, i, j in lines:
        groups[(ang, round(v / 5.0), int(w))].append((u0, u1, v, i, j))

    res = []
    for (ang, _, w), spans in groups.items():
        spans.sort()
        v, ei, ej = spans[0][2], spans[0][3], spans[0][4]
        cur = [spans[0][0], spans[0][1]]
        for u0, u1, _v, _i, _j in spans[1:]:
            if u0 <= cur[1] + 5.0:
                cur[1] = max(cur[1], u1)
            else:
                res.append((ang, w, v, cur[0], cur[1], ei, ej))
                cur = [u0, u1]
        res.append((ang, w, v, cur[0], cur[1], ei, ej))

    out = []
    for ang, w, v, u0, u1, ei, ej in res:
        a = to_world(u0, v, ang)
        b = to_world(u1, v, ang)
        out.append((a[0], a[1], b[0], b[1], w, ang, segs[ei], segs[ej]))
    return out


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        sys.exit(2)
    dxf, layers_arg, out_csv = sys.argv[1], sys.argv[2], sys.argv[3]
    want_hist = "--hist" in sys.argv
    layers = set(layers_arg.split(","))
    msp = ezdxf.readfile(dxf).modelspace()

    segs = segs_of(msp, layers)
    lines, hist, drop = pairs_of(segs)
    print("层", sorted(layers), "段", len(segs), "成对中心线", len(lines))
    if want_hist:
        for dv, n in hist.most_common(15):
            print("  垂距", dv, "对", n)
        for k, n in drop.most_common():
            print("  落选", k, n)
    merged = merge_collinear(lines, segs)
    total_len = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in
                    ((m[0:2], m[2:4]) for m in merged))
    print("合并后", len(merged), "根, 总长", round(total_len / 1000.0, 1), "m")
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["x1", "y1", "x2", "y2", "width", "angle", "length",
                    "e1x1", "e1y1", "e1x2", "e1y2", "e2x1", "e2y1", "e2x2", "e2y2"])
        for x1, y1, x2, y2, wd, ang, e1, e2 in sorted(merged, key=lambda m: (m[5], m[0], m[1])):
            w.writerow([round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1),
                        int(wd), round(ang, 1), round(math.hypot(x2 - x1, y2 - y1), 1),
                        round(e1[0][0], 1), round(e1[0][1], 1), round(e1[1][0], 1), round(e1[1][1], 1),
                        round(e2[0][0], 1), round(e2[0][1], 1), round(e2[1][0], 1), round(e2[1][1], 1)])


if __name__ == "__main__":
    main()
