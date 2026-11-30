"""平法归跨:把梁标注文字挂到梁跨上

用法: python pingfa_match.py <dxf> <输出csv> [文字层] [梁层]
规则: 方向硬过滤 -> 严格落跨优先 -> 侧偏置 -> 记录冲突
"""
import csv
import math
import sys

import ezdxf


def segs_of(msp, layer):
    out = []
    for e in msp:
        if e.dxf.layer != layer:
            continue
        t = e.dxftype()
        if t == "LINE":
            out.append(((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)))
        elif t == "LWPOLYLINE":
            pts = [(p[0], p[1]) for p in e.get_points()]
            for i in range(len(pts) - 1):
                out.append((pts[i], pts[i + 1]))
    return out


def angle_mod180(seg):
    (x1, y1), (x2, y2) = seg
    return math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180


def project(seg, p):
    (x1, y1), (x2, y2) = seg
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return 0.0, math.hypot(p[0] - x1, p[1] - y1), 0.0
    t = ((p[0] - x1) * dx + (p[1] - y1) * dy) / L2
    px, py = x1 + t * dx, y1 + t * dy
    return t, math.hypot(p[0] - px, p[1] - py), math.sqrt(L2)


def main():
    dxf, out = sys.argv[1], sys.argv[2]
    text_layer = sys.argv[3] if len(sys.argv) > 3 else "S-KL"
    beam_layer = sys.argv[4] if len(sys.argv) > 4 else "S-KL"
    msp = ezdxf.readfile(dxf).modelspace()

    segs = segs_of(msp, beam_layer)
    texts = [e for e in msp if e.dxftype() == "TEXT" and e.dxf.layer == text_layer]
    print("梁线段", len(segs), "标注文字", len(texts))

    def cell(x, y, size=30000.0):
        return (int(x // size), int(y // size))

    for seg in segs:
        pass
    seg_cell = [cell((s[0][0] + s[1][0]) / 2, (s[0][1] + s[1][1]) / 2) for s in segs]

    rows = []
    matched = 0
    for e in texts:
        p = (e.dxf.insert.x, e.dxf.insert.y)
        rot = e.dxf.rotation % 180
        txt = e.dxf.text.strip()
        def ang_diff(a, b):
            d = abs(a - b) % 180
            return min(d, 180 - d)
        best = None
        tc = cell(p[0], p[1])
        local = [s for i, s in enumerate(segs) if seg_cell[i] == tc] or segs
        for seg in local:
            a = angle_mod180(seg)
            if ang_diff(a, rot) > 5:
                continue
            t, d, L = project(seg, p)
            u = t
            if not (-0.15 <= u <= 1.15):
                continue
            if d > 1500:
                continue
            score = d + (0 if 0.05 <= u <= 0.95 else 300)
            if best is None or score < best[0]:
                best = (score, seg, u, d, L)
        if best:
            matched += 1
            _, seg, u, d, L = best
            rows.append([txt, round(p[0], 1), round(p[1], 1), round(rot),
                         round(seg[0][0], 1), round(seg[0][1], 1),
                         round(seg[1][0], 1), round(seg[1][1], 1),
                         round(u, 3), round(d, 1), round(L, 1)])
        else:
            rows.append([txt, round(p[0], 1), round(p[1], 1), round(rot),
                         "", "", "", "", "", "", ""])

    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["text", "x", "y", "rot", "x1", "y1", "x2", "y2", "u", "d_perp", "L"])
        w.writerows(rows)
    print("归跨成功", matched, "/", len(texts), "->", out)


if __name__ == "__main__":
    main()