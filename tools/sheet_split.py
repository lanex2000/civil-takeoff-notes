"""按梁中线外包框切图幅, 再用图名挂 sheet_id

做什么
  903 根梁中线是先聚成图幅块, 才能按层挂图名. 固定 30m 格会把并排两张图并进一格,
  所以改用连通聚类: 同图内相邻梁距小, 图幅之间留白大, 阈值 gap 一卡就分开.
入口
  python sheet_split.py <中线csv> <dxf> <图名层> <块输出csv> <挂接输出csv> [gap] [图名缓冲mm]
判据
  每个图幅块必须恰好挂到 1 条图名; 全部中线 100% 归入唯一块
  图名解析出楼层段与层数倍数, 「二~四层」记 mult=3, 供全楼梁量累算
  顶层类(屋面层/轿顶层/机房层/构架层)必须各自成 floor 值, 留空会让键撞车
变更
  2026-12-03 首版, 按 Neon 口径: gap 10000 切幅, 图名取块内或块下方 8000 内
  图名实测落在块下 1800 至 5800mm, 取 5000 会漏掉最远那张, 故放到 8000
踩过
  别用固定网格分幅: 两张梁平法图并排时同一格会出现两条图名, 层数就对不上了
"""
import csv
import math
import re
import sys

import ezdxf

FLOORS = "一二三四五六七八九十"
NAME_PAT = re.compile(r"([%s]+)\s*[~～至]\s*([%s]+)?层" % (FLOORS, FLOORS))
SINGLE_PAT = re.compile(r"([%s]+)层" % FLOORS)
# 顶层类没有层号, 但必须有自己的 floor 值: 留空会让 (floor, beam_code) 撞车
TOP_PAT = re.compile(r"(屋面层|轿顶层|机房层|构架层|屋顶层)")


def cn2int(s):
    m = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
         "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    if s == "十":
        return 10
    if len(s) == 2 and s[0] == "十":
        return 10 + m.get(s[1], 0)
    if len(s) == 2 and s[1] == "十":
        return m.get(s[0], 0) * 10
    return m.get(s, 0)


def parse_floor(name):
    """图名里抽楼层段与层数倍数"""
    m = NAME_PAT.search(name)
    if m:
        a = cn2int(m.group(1))
        b = cn2int(m.group(2)) if m.group(2) else a
        if a and b and b >= a:
            return f"{m.group(0)}".strip(), b - a + 1
    m = SINGLE_PAT.search(name)
    if m:
        return m.group(0), 1
    m = TOP_PAT.search(name)
    if m:
        return m.group(1), 1
    return "", 1


def load_lines(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for k, r in enumerate(csv.DictReader(f)):
            x1, y1 = float(r["x1"]), float(r["y1"])
            x2, y2 = float(r["x2"]), float(r["y2"])
            out.append([k, min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)])
    return out


def cluster(boxes, gap):
    n = len(boxes)
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        _, ax0, ay0, ax1, ay1 = boxes[i]
        for j in range(i + 1, n):
            _, bx0, by0, bx1, by1 = boxes[j]
            dx = max(0.0, max(ax0, bx0) - min(ax1, bx1))
            dy = max(0.0, max(ay0, by0) - min(ay1, by1))
            if math.hypot(dx, dy) <= gap:
                union(i, j)

    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def main():
    if len(sys.argv) < 6:
        print(__doc__)
        sys.exit(2)
    cl_csv, dxf, name_layer, block_csv, assign_csv = sys.argv[1:6]
    gap = float(sys.argv[6]) if len(sys.argv) > 6 else 10000.0
    buf = float(sys.argv[7]) if len(sys.argv) > 7 else 8000.0

    boxes = load_lines(cl_csv)
    groups = cluster(boxes, gap)
    groups.sort(key=lambda g: min(boxes[i][1] for i in g))

    names = []
    for e in ezdxf.readfile(dxf).modelspace():
        if e.dxftype() != "TEXT" or e.dxf.layer != name_layer:
            continue
        txt = e.dxf.text.strip()
        if "图" not in txt:
            continue
        names.append((e.dxf.insert.x, e.dxf.insert.y, txt))

    blocks, assign = [], []
    for bi, g in enumerate(groups, 1):
        x0 = min(boxes[i][1] for i in g)
        y0 = min(boxes[i][2] for i in g)
        x1 = max(boxes[i][3] for i in g)
        y1 = max(boxes[i][4] for i in g)
        hits = [(x, y, t) for x, y, t in names
                if x0 <= x <= x1 and y0 - buf <= y <= y1 + buf]
        hits.sort(key=lambda h: -h[1])
        title = hits[0][2] if hits else ""
        floor, mult = parse_floor(title)
        blocks.append([bi, round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1),
                       len(g), len(hits), floor, mult, title])
        for i in g:
            assign.append([bi, round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1),
                           floor, mult, boxes[i][0]])

    with open(block_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["block", "xmin", "ymin", "xmax", "ymax", "n_lines",
                    "n_names", "floor", "mult", "title"])
        w.writerows(blocks)
    with open(assign_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["block", "xmin", "ymin", "xmax", "ymax", "floor", "mult", "line_id"])
        w.writerows(assign)

    bad = [b for b in blocks if b[6] != 1]
    total = sum(b[5] for b in blocks)
    total_mult = sum(b[5] * b[8] for b in blocks)
    print("图幅块", len(blocks), "中线", total, "挂图名正常", len(blocks) - len(bad))
    for b in blocks:
        print(f"  块{b[0]}\t中线{b[5]}\t图名{b[6]}条\t{b[7] or '未解析'}\tmult={b[8]}\t{b[9][:24]}")
    if bad:
        print("异常块(图名条数不为1):", [b[0] for b in bad])
    print("按图名层数倍数折算全楼中线数", total_mult)


if __name__ == "__main__":
    main()
