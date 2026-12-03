"""未归跨标注聚组并打印候选梁 ID, 供人工点选

做什么
  把 flat 归跨里没挂上的标注按「同转角、沿法向对齐、成员间距不超过 1300mm」聚成组,
  每组算出组心，再按组心找 800mm 内的候选梁，输出候选清单供人工挑一个
入口
  python assign_orphan_labels.py <归跨csv> <中心线csv> <输出csv> [候选半径mm]
判据
  组内成员必须同转角(差 <= 5 度)、堆叠间距 <= 450mm(即行距)、沿向错位 <= 600mm
  第 9／10／11 组实测是一条 4 行标注横向错位约 400mm 被拆散的. 两处要同时改:
  沿向容差放到 600, 且聚组距离只比堆叠方向, 否则错位 428 与行距 420 一算成 600 又超阈值
  候选按组心到梁段距离排序，取不超过半径的那些
变更
  2026-12-03 首版. 按 Neon 口径: 不写复杂引线识别，只聚组打候选，人工点
踩过
  转角 90 度的多行标注是竖排堆叠，按文字走向找梁必然找不到，必须按组心找
"""
import csv
import math
import re
import sys

SEC = re.compile(r"(\d{3,4})\s*[xX×]\s*(\d{3,4})")

STACK_GAP = 450.0
BASE_TOL = 60.0
STAGGER_TOL = 600.0
WIDTH_TOL = 10.0
ANG_TOL = 5.0


def load_orphans(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["x1"]:
                continue
            out.append((r["text"], float(r["x"]), float(r["y"]), float(r["rot"]) % 180.0))
    return out


def load_lines(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out.append((float(r["x1"]), float(r["y1"]), float(r["x2"]), float(r["y2"]),
                        int(r["width"]), float(r["angle"])))
    return out


def group_orphans(items):
    """同转角 + 基线对齐 + 堆叠行距不超过 STACK_GAP

    转角 90 度时基线方向是 Y、堆叠方向是 X: 一组竖排标注共 y 而 x 逐行递增.
    第一版把判据写成「法向坐标相同」，实际比的是堆叠轴，每条都自成一组，27 组白聚.
    """
    groups = []
    used = [False] * len(items)
    order = sorted(range(len(items)), key=lambda i: items[i][1])
    for i in order:
        if used[i]:
            continue
        txt, x, y, rot = items[i]
        r = math.radians(rot)
        ca, sa = math.cos(r), math.sin(r)
        members = [i]
        used[i] = True
        changed = True
        while changed:
            changed = False
            for j in order:
                if used[j]:
                    continue
                t2, x2, y2, rot2 = items[j]
                if abs(rot - rot2) > ANG_TOL:
                    continue
                ua0 = x * ca + y * sa
                ub0 = x2 * ca + y2 * sa
                if abs(ua0 - ub0) > STAGGER_TOL:
                    continue
                ua, ub = ua0, ub0
                vb = -x2 * sa + y2 * ca
                near = False
                for m in members:
                    tm, xm, ym, _ = items[m]
                    um = xm * ca + ym * sa
                    vm = -xm * sa + ym * ca
                    # 只比堆叠方向: 沿向错位是标注排版, 不该算进行距
                    if abs(vb - vm) <= STACK_GAP:
                        near = True
                        break
                if near:
                    members.append(j)
                    used[j] = True
                    changed = True
        groups.append(sorted(members, key=lambda m: -(-items[m][1] * sa + items[m][2] * ca)))
    return groups


def dist_to_seg(px, py, ln):
    x1, y1, x2, y2 = ln[:4]
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        sys.exit(2)
    match_csv, cl_csv, out_csv = sys.argv[1], sys.argv[2], sys.argv[3]
    near = float(sys.argv[4]) if len(sys.argv) > 4 else 800.0

    items = load_orphans(match_csv)
    lines = load_lines(cl_csv)
    groups = group_orphans(items)

    rows = []
    auto = amb = none = 0
    for gi, members in enumerate(groups, 1):
        cx = sum(items[m][1] for m in members) / len(members)
        cy = sum(items[m][2] for m in members) / len(members)
        rot = items[members[0]][3]
        cands = []
        for k, ln in enumerate(lines):
            d = dist_to_seg(cx, cy, ln)
            if d <= near:
                cands.append((d, k, ln))
        cands.sort()
        texts = " | ".join(items[m][0][:18] for m in members)
        # 文字里能读到 宽x高 时, 预填候选必须与梁宽对得上, 否则留空给人工
        tb = 0
        for m in members:
            hit = SEC.search(items[m][0])
            if hit:
                tb = int(hit.group(1))
                break
        ok_width = [c for c in cands if not tb or abs(c[2][4] - tb) <= WIDTH_TOL]
        pickable = len(ok_width) == 1
        if pickable:
            auto += 1
        elif cands:
            amb += 1
        else:
            none += 1
        if not cands:
            rows.append([gi, len(members), texts, round(cx, 1), round(cy, 1), round(rot),
                         "", "", "", "", ""])
            continue
        for d, k, ln in cands[:4]:
            picked = k if (pickable and ok_width and ok_width[0][1] == k) else ""
            rows.append([gi, len(members), texts, round(cx, 1), round(cy, 1), round(rot),
                         k, ln[4], round(ln[5], 1), round(d, 1), picked])

    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["group", "n_texts", "texts", "cx", "cy", "rot",
                    "candidate_id", "width", "angle", "dist", "picked_id"])
        w.writerows(rows)

    print("未归跨标注", len(items), "聚成", len(groups), "组")
    print("唯一候选", auto, "组，多候选", amb, "组，无候选", none, "组")
    print("预填条件: 唯一候选且文字梁宽与候选宽相差不超过", WIDTH_TOL, "mm")
    print("候选清单 ->", out_csv)


if __name__ == "__main__":
    main()
