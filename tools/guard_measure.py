"""门卫室建施图量取:窗块外接框、窗线分流、墙填充厚度分类

用法: python guard_measure.py <dxf路径>
口径: 窗线距块<=50mm 视为附属线; 墙厚取填充外框短边, 长>=600 判真隔墙
"""
import sys
import collections

import ezdxf


def bbox(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def block_box(insert, radius=3000.0):
    """块外接框: 天正块定义常混有远端杂点, 先按插入点 3m 半径过滤"""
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
            elif t in ("ARC", "CIRCLE"):
                c, r = v.dxf.center, v.dxf.radius
                pts += [(c.x - r, c.y - r), (c.x + r, c.y + r)]
        except Exception:
            continue
    if not pts:
        return None
    near = [p for p in pts if abs(p[0] - cx) <= radius and abs(p[1] - cy) <= radius]
    return bbox(near) if near else None


def box_gap(p, bb):
    dx = max(bb[0] - p[0], 0.0, p[0] - bb[2])
    dy = max(bb[1] - p[1], 0.0, p[1] - bb[3])
    return (dx * dx + dy * dy) ** 0.5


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
        gap = min([min(box_gap(s, bb), box_gap(t, bb)) for _, bb in windows] or [9e9])
        length = ((s[0] - t[0]) ** 2 + (s[1] - t[1]) ** 2) ** 0.5
        (near if gap <= 50 else lone).append((round(gap, 1), round(length, 1)))
    print("窗线 附属(<=50mm)", len(near), "孤立(>50mm)", len(lone))
    print("  附属样例", near[:5])
    print("  孤立方样例", lone[:8])

    tally = collections.Counter()
    hundred = []
    for e in msp.query('HATCH[layer=="A-Wall-Patt"]'):
        for p in e.paths:
            pts = [(v[0], v[1]) for v in p.vertices] if hasattr(p, "vertices") else []
            if len(pts) < 4:
                continue
            xs = [q[0] for q in pts]
            ys = [q[1] for q in pts]
            w, h = max(xs) - min(xs), max(ys) - min(ys)
            thick, length = round(min(w, h)), max(w, h)
            tally[(thick, "长>=600" if length >= 600 else "短<600")] += 1
            if thick == 100:
                hundred.append((round(min(xs), 1), round(min(ys), 1), round(length)))
    print("墙填充分类", dict(tally))
    print("100 厚段", hundred)


if __name__ == "__main__":
    main()