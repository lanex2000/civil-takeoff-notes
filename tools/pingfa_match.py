"""平法归跨:把梁标注文字挂到梁跨上

用法: python pingfa_match.py <dxf> <输出csv> <文字层> [梁层1,梁层2... | @中心线.csv]
规则: 多梁层合并 -> 短段过滤 -> 3x3 邻域 -> 角度硬过滤 -> 严格落跨优先 -> 侧偏置 150
      第4参以 @ 开头时读 beam_centerline.py 的 csv 当梁段, 不再按图层取线
"""
import csv
import math
import sys

import ezdxf

GRADE = {"%%130": "A", "%%131": "B", "%%132": "C", "\ue532": "C"}


def norm(txt):
    for k, v in GRADE.items():
        txt = txt.replace(k, v)
    return txt


def segs_of(msp, layers, min_len=500.0):
    """梁线: 顶层与块内都收; 块内子实体在 0 层时继承父块层"""
    out = []

    def push(a, b):
        if math.hypot(b[0] - a[0], b[1] - a[1]) >= min_len:
            out.append((a, b))

    def take(e, inherit_layer=None):
        layer = e.dxf.layer
        if layer == "0" and inherit_layer:
            layer = inherit_layer
        if layer not in layers:
            return
        t = e.dxftype()
        if t == "LINE":
            push((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y))
        elif t == "LWPOLYLINE":
            pts = [(p[0], p[1]) for p in e.get_points()]
            for i in range(len(pts) - 1):
                push(pts[i], pts[i + 1])

    for e in msp:
        if e.dxftype() == "INSERT":
            for v in e.virtual_entities():
                take(v, e.dxf.layer)
        else:
            take(e)
    return out


def ang(seg):
    (x1, y1), (x2, y2) = seg
    return math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180


def adiff(a, b):
    d = abs(a - b) % 180
    return min(d, 180 - d)


def project(seg, p):
    (x1, y1), (x2, y2) = seg
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return 0.0, math.hypot(p[0] - x1, p[1] - y1), 0.0
    t = ((p[0] - x1) * dx + (p[1] - y1) * dy) / L2
    px, py = x1 + t * dx, y1 + t * dy
    return t, math.hypot(p[0] - px, p[1] - py), math.sqrt(L2)


def side_penalty(seg, p, rot):
    (x1, y1), (x2, y2) = seg
    a = ang(seg)
    midy = (y1 + y2) / 2
    midx = (x1 + x2) / 2
    if adiff(a, 0) <= 5:          # 水平梁: 文字习惯在上方
        return 0 if p[1] > midy else 150
    if adiff(a, 90) <= 5:         # 竖向梁: 文字习惯在左侧
        return 0 if p[0] < midx else 150
    return 0


def main():
    dxf, out, text_layer = sys.argv[1], sys.argv[2], sys.argv[3]
    arg4 = sys.argv[4] if len(sys.argv) > 4 else ""
    msp = ezdxf.readfile(dxf).modelspace()

    if arg4.startswith("@"):
        segs = []
        with open(arg4[1:], encoding="utf-8") as f:
            for r in csv.DictReader(f):
                segs.append(((float(r["x1"]), float(r["y1"])), (float(r["x2"]), float(r["y2"]))))
        beam_layers = {"@中心线"}
    else:
        beam_layers = set(arg4.split(",")) if arg4 else {text_layer}
        segs = segs_of(msp, beam_layers)
    texts = [e for e in msp if e.dxftype() == "TEXT" and e.dxf.layer == text_layer]
    print("梁层", sorted(beam_layers), "段", len(segs), "标注", len(texts))

    def cell(x, y, s=30000.0):
        return (int(x // s), int(y // s))

    # 按外接框覆盖的所有格子登记: 只按中点登记时, 长梁中点可能落到隔一格的图幅,
    # 该格的标注就只剩极少数候选, 命中率虚低 (2# 实测 88 降到 52 就是这么来的)
    index = {}
    for i, s in enumerate(segs):
        x_lo, x_hi = sorted((s[0][0], s[1][0]))
        y_lo, y_hi = sorted((s[0][1], s[1][1]))
        for cx in range(cell(x_lo, y_lo)[0], cell(x_hi, y_hi)[0] + 1):
            for cy in range(cell(x_lo, y_lo)[1], cell(x_hi, y_hi)[1] + 1):
                index.setdefault((cx, cy), []).append(i)

    rows, matched = [], 0
    for e in texts:
        p = (e.dxf.insert.x, e.dxf.insert.y)
        rot = e.dxf.rotation % 180
        txt = norm(e.dxf.text.strip())
        tc = cell(p[0], p[1])
        local = []
        for cx in range(tc[0] - 1, tc[0] + 2):
            for cy in range(tc[1] - 1, tc[1] + 2):
                for i in index.get((cx, cy), ()):
                    local.append(segs[i])
        local = local or segs
        best = None
        for seg in local:
            if adiff(ang(seg), rot) > 5:
                continue
            u, d, L = project(seg, p)
            if not (-0.15 <= u <= 1.15) or d > 1500:
                continue
            score = d + (0 if 0.05 <= u <= 0.95 else 300) + side_penalty(seg, p, rot)
            if best is None or score < best[0]:
                best = (score, seg, u, d, L)
        if best:
            matched += 1
            _, s2, u, d, L = best
            rows.append([txt, round(p[0], 1), round(p[1], 1), round(rot),
                         round(s2[0][0], 1), round(s2[0][1], 1),
                         round(s2[1][0], 1), round(s2[1][1], 1),
                         round(u, 3), round(d, 1), round(L, 1)])
        else:
            rows.append([txt, round(p[0], 1), round(p[1], 1), round(rot),
                         "", "", "", "", "", "", ""])

    # 多行集中标注: 同转角、法向间距 <= 1.8 倍字高、沿向重叠 -> 继承已匹配行
    inherited = 0
    changed = True
    rounds = 0
    while changed and rounds < 6:
        changed = False
        rounds += 1
        for i, e in enumerate(texts):
            if rows[i][8] != "":
                continue
            p = (e.dxf.insert.x, e.dxf.insert.y)
            rot = e.dxf.rotation % 180
            h = e.dxf.height or 330.0
            for j, e2 in enumerate(texts):
                if j == i or rows[j][8] == "":
                    continue
                rot2 = e2.dxf.rotation % 180
                if adiff(rot, rot2) > 5:
                    continue
                p2 = (e2.dxf.insert.x, e2.dxf.insert.y)
                rr = math.radians(rot)
                along = abs((p[0] - p2[0]) * math.cos(rr) + (p[1] - p2[1]) * math.sin(rr))
                normal = abs(-(p[0] - p2[0]) * math.sin(rr) + (p[1] - p2[1]) * math.cos(rr))
                if normal <= 1.8 * h and along <= 4.0 * h:
                    rows[i] = rows[i][:4] + rows[j][4:]
                    inherited += 1
                    changed = True
                    break
    print("多行继承补挂", inherited)

    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["text", "x", "y", "rot", "x1", "y1", "x2", "y2", "u", "d_perp", "L"])
        w.writerows(rows)
    total = matched + inherited
    print("归跨", total, "/", len(texts), "=", round(total * 100.0 / max(len(texts), 1), 1), "%",
          "(直接", matched, "+ 继承", inherited, ")")


if __name__ == "__main__":
    main()