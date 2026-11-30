"""门卫室建施图量取:墙带、洞口、块外接框

用法: python guard_measure.py <dxf路径>
口径:
  墙带  取填充外框, 厚度=最短边长(L 形转角用最短边而不是外接框短边)
  洞口  同一轴线上两段共线墙带的端距, 直接就是净宽, 不受门扇符号影响
  块框  按插入点 3m 过滤离群点; ARC 只取起止点与中点, 不按整圆展开
"""
import sys
import collections
import math

import ezdxf


def bbox(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def arc_points(arc):
    """弧取两端与中点, 不按整圆展开"""
    c, r = arc.dxf.center, arc.dxf.radius
    a0 = math.radians(arc.dxf.start_angle)
    a1 = math.radians(arc.dxf.end_angle)
    if a1 < a0:
        a1 += 2 * math.pi
    am = (a0 + a1) / 2
    return [
        (c.x + r * math.cos(a0), c.y + r * math.sin(a0)),
        (c.x + r * math.cos(am), c.y + r * math.sin(am)),
        (c.x + r * math.cos(a1), c.y + r * math.sin(a1)),
    ]


def block_box(insert, radius=3000.0):
    pts = []
    cx, cy = insert.dxf.insert.x, insert.dxf.insert.y
    for v in insert.virtual_entities():
        t = v.dxftype()
        try:
            if t == "LINE":
                pts += [(v.dxf.start.x, v.dxf.start.y), (v.dxf.end.x, v.dxf.end.y)]
            elif t == "LWPOLYLINE":
                pts += [(p[0], p[1]) for p in v.get_points()]
            elif t == "POLYLINE":
                pts += [(p[0], p[1]) for p in v.points()]
            elif t == "ARC":
                pts += arc_points(v)
            elif t == "CIRCLE":
                c, r = v.dxf.center, v.dxf.radius
                pts += [(c.x - r, c.y - r), (c.x + r, c.y + r)]
        except Exception:
            continue
    if not pts:
        return None
    near = [p for p in pts if abs(p[0] - cx) <= radius and abs(p[1] - cy) <= radius]
    return bbox(near) if near else None


def wall_band(points):
    """返回 (轴向, 垂直向中心, 起, 止, 厚度), 轴向 h=水平, v=竖直"""
    edges = []
    n = len(points)
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        edges.append(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5)
    longest = max(edges)
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    thick = min(edges)
    if w >= h:
        return "h", (min(ys) + max(ys)) / 2, min(xs), max(xs), thick
    return "v", (min(xs) + max(xs)) / 2, min(ys), max(ys), thick


def gaps(bands, tol=1.0, min_gap=50.0):
    """同轴线共线墙带之间的缺口 = 洞口净宽"""
    out = []
    groups = collections.defaultdict(list)
    for axis, c, s, e, t in bands:
        groups[(axis, round(c / tol) * tol)].append((s, e, t))
    for (axis, c), spans in groups.items():
        spans.sort()
        for i in range(len(spans) - 1):
            g = spans[i + 1][0] - spans[i][1]
            if min_gap < g < 6000:
                out.append((axis, round(c, 1), round(spans[i][1], 1), round(spans[i + 1][0], 1), round(g), spans[i][2]))
    return out


def col_boxes(msp):
    """柱轮廓: 取 A-Cols 的线与多段线外接框, 与结构图 COLU 同义"""
    out = []
    for e in msp:
        if not e.dxf.layer.startswith("A-Cols"):
            continue
        try:
            if e.dxftype() == "LINE":
                xs = [e.dxf.start.x, e.dxf.end.x]
                ys = [e.dxf.start.y, e.dxf.end.y]
                out.append((min(xs), min(ys), max(xs), max(ys)))
            elif e.dxftype() == "LWPOLYLINE":
                pts = [(p[0], p[1]) for p in e.get_points()]
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                out.append((min(xs), min(ys), max(xs), max(ys)))
        except Exception:
            continue
    return out


def gap_hits_empty(boxes, rect):
    for b in boxes:
        if not (rect[2] < b[0] or rect[0] > b[2] or rect[3] < b[1] or rect[1] > b[3]):
            return True
    return False


def main():
    path = sys.argv[1]
    msp = ezdxf.readfile(path).modelspace()

    windows = []
    for e in msp.query('INSERT[layer=="A-Wind"]'):
        bb = block_box(e)
        if bb:
            windows.append((e.dxf.name, bb))
    print("窗块", len(windows))
    for name, bb in windows[:5]:
        print("  %s w=%.0f h=%.0f" % (name, bb[2] - bb[0], bb[3] - bb[1]))

    near, lone = [], []
    for e in msp.query('LINE[layer=="A-Wind"]'):
        s = (e.dxf.start.x, e.dxf.start.y)
        t = (e.dxf.end.x, e.dxf.end.y)
        gap = 9e9
        for _, bb in windows:
            for p in (s, t):
                dx = max(bb[0] - p[0], 0.0, p[0] - bb[2])
                dy = max(bb[1] - p[1], 0.0, p[1] - bb[3])
                gap = min(gap, (dx * dx + dy * dy) ** 0.5)
        length = ((s[0] - t[0]) ** 2 + (s[1] - t[1]) ** 2) ** 0.5
        (near if gap <= 150 else lone).append((round(gap, 1), round(length, 1)))
    print("窗线 附属(<=150mm)", len(near), "孤立(>150mm)", len(lone))
    print("  孤立样例", lone[:6])

    bands = []
    for e in msp.query('HATCH[layer=="A-Wall-Patt"]'):
        for p in e.paths:
            pts = [(v[0], v[1]) for v in p.vertices] if hasattr(p, "vertices") else []
            if len(pts) < 4:
                continue
            bands.append(wall_band(pts))

    tally = collections.Counter()
    print("墙带数", len(bands), "厚度分布", dict(collections.Counter(round(b[4]) for b in bands)))

    # 按 x 向间隙聚成图幅
    def xr(b):
        if b[0] == "h":
            return b[2], b[3]
        return b[1] - b[4] / 2, b[1] + b[4] / 2

    xs = sorted(set(round(v, 1) for b in bands for v in xr(b)))
    sheets = []
    cur = [xs[0]] if xs else []
    for v in xs[1:]:
        if v - cur[-1] > 8000:
            sheets.append((cur[0], cur[-1]))
            cur = [v]
        else:
            cur.append(v)
    if cur:
        sheets.append((cur[0], cur[-1]))
    print("图幅按 x 聚类:", [(round(a), round(b), sum(1 for q in bands if a - 1 <= xr(q)[0] <= b + 1)) for a, b in sheets])

    cols = col_boxes(msp)
    print("柱轮廓框", len(cols))

    # 异常厚度定性: 打印顶点数与全部边长
    print("== 异常厚度段 ==")
    for e in msp.query('HATCH[layer=="A-Wall-Patt"]'):
        for p in e.paths:
            pts = [(v[0], v[1]) for v in p.vertices] if hasattr(p, "vertices") else []
            if len(pts) < 4:
                continue
            edges = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                edges.append(round(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5, 1))
            if round(min(edges)) in (232, 600):
                print("  顶点", len(pts), "边长", edges, "起点", (round(pts[0][0], 1), round(pts[0][1], 1)))

    holes = gaps(bands)
    kept, unverified, dropped_col = [], [], 0
    dropped_cross, dropped_mod = 0, 0
    for h in holes:
        axis, c, s, e, g, th = h
        if axis == "h":
            rect = (s, c - th / 2, e, c + th / 2)
        else:
            rect = (c - th / 2, s, c + th / 2, e)
        if gap_hits_empty(cols, rect):
            dropped_col += 1
            continue
        # 垂直墙穿插: T/L 交口让位, 不是洞口
        crossed = False
        for b2 in bands:
            if b2[0] != ("v" if axis == "h" else "h"):
                continue
            bc, bs, be, bt = b2[1], b2[2], b2[3], b2[4]
            lo_s, hi_s, lo_c, hi_c = s, e, c, c
            if axis == "h":
                lo_s, hi_s = s - bt / 2 - 20, e + bt / 2 + 20
                lo_c, hi_c = c - 20, c + 20
                if lo_s <= bc <= hi_s and bs - th / 2 - 20 <= c <= be + th / 2 + 20:
                    crossed = True
                    break
            else:
                lo_s, hi_s = s - bt / 2 - 20, e + bt / 2 + 20
                if lo_s <= bc <= hi_s and bs - th / 2 - 20 <= c <= be + th / 2 + 20:
                    crossed = True
                    break
        if crossed:
            dropped_cross += 1
            continue
        # 模数: 洞口宽多为 50 整数倍且不小于 600
        mod_ok = (min(g % 50, 50 - g % 50) <= 5) and g >= 600
        if not mod_ok:
            dropped_mod += 1
            unverified.append(h)
            continue
        # 缺口中心 300mm 内须有门窗块, 否则落未验
        if axis == "h":
            ctr = ((s + e) / 2, c)
        else:
            ctr = (c, (s + e) / 2)
        near_block = False
        for _, bb in windows:
            dx = max(bb[0] - ctr[0], 0.0, ctr[0] - bb[2])
            dy = max(bb[1] - ctr[1], 0.0, ctr[1] - bb[3])
            if (dx * dx + dy * dy) ** 0.5 <= 300:
                near_block = True
                break
        (kept if near_block else unverified).append(h)
    print("同轴线缺口 原始", len(holes), "剔除柱重叠", dropped_col, "剔除垂直墙穿插", dropped_cross, "模数不合", dropped_mod, "块邻近保留", len(kept), "未验", len(unverified))
    for u in unverified[:8]:
        print("   未验:", u)
        ua, uc, us, ue, ug, _ut = u
        ctr = ((us + ue) / 2, uc) if ua == "h" else (uc, (us + ue) / 2)
        hits = []
        for e in msp.query("TEXT"):
            p = e.dxf.insert
            d = ((p.x - ctr[0]) ** 2 + (p.y - ctr[1]) ** 2) ** 0.5
            if d <= 1500:
                hits.append(e.dxf.text.strip()[:20])
        if hits:
            print("      周边文字:", hits[:6])
        arcs = []
        for arc in msp.query("ARC"):
            p = arc.dxf.center
            d = ((p.x - ctr[0]) ** 2 + (p.y - ctr[1]) ** 2) ** 0.5
            if d <= 1200 and (abs(arc.dxf.radius - 1000) <= 80 or abs(arc.dxf.radius - 700) <= 80):
                arcs.append((round(arc.dxf.radius), round(d)))
        if arcs:
            print("      周边开启弧:", arcs[:4])
    holes = kept
    print("同轴线缺口(洞口候选)", len(holes))
    for h in sorted(holes, key=lambda x: -x[4])[:15]:
        print("  ", h)


if __name__ == "__main__":
    main()