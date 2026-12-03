"""梁高挂接与体积对账: 梁平法图为唯一真源, 连续跨串成整根再传播集中标注

做什么
  把平法归跨的结果挂回中线: 同图幅内把共线的多跨串成一根连续梁, 集中标注只在其中
  一跨写着, 由整条链共用; 本跨原位截面覆盖链默认值; 都没有才按宽度推定.
  最后算梁混凝土体积, 与商用软件值对账
入口
  python beam_volume.py <中线csv> <line-sheet-map.csv> <归跨csv> <输出csv> [板厚mm]
判据
  串链条件: 同图幅、同方向差不超过 2 度、同法向差不超过 100mm、端距不超过 1000mm(跨过一根柱)
  只算图幅名为「梁平法施工图」的块, 再乘 mult. 结构平面图严禁混算
  截面优先级: 本跨原位 > 链内集中 > 同编号(图幅, 编号) > 按宽度推定
变更
  2026-12-04 首版只按单根中线找编号, 覆盖率 31%
  2026-12-04 二版补连续跨串链与编号早退修, 实测覆盖率见运行读数
踩过
  结构平面图与梁平法图是同一批梁画两遍, 903 根里只有一半是物理梁
  找编号时 code = cc 后立刻 break, 会在第一条纯钢筋标注上早退, 必须 if cc 才 break
  一根 KL2(5) 被柱打断成 5 根中线, 只有一跨写集中标注, 不串链就丢掉四跨
"""
import collections
import csv
import math
import re
import sys

SEC = re.compile(r"(\d{3,4})\s*[xX×]\s*(\d{3,4})")
CODE = re.compile(r"((?:W?KL|W?L|LL|XL|CL)[-]?\d+)")
ANG_TOL = 2.0
NORM_TOL = 100.0
END_GAP = 1000.0


def load_centerlines(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            x1, y1 = float(r["x1"]), float(r["y1"])
            x2, y2 = float(r["x2"]), float(r["y2"])
            rows.append({"x1": x1, "y1": y1, "x2": x2, "y2": y2,
                         "w": int(r["width"]), "L": float(r["length"])})
    return rows


def chains_of(lines, meta, titles):
    """同图幅内共线、同轴、端距不超过 END_GAP 的中线串成连续梁"""
    n = len(lines)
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

    def local(ln, ang):
        r = math.radians(ang)
        c, s = math.cos(r), math.sin(r)
        u1 = ln["x1"] * c + ln["y1"] * s
        u2 = ln["x2"] * c + ln["y2"] * s
        v = (-ln["x1"] * s + ln["y1"] * c + -ln["x2"] * s + ln["y2"] * c) / 2.0
        return min(u1, u2), max(u1, u2), v

    angs = [math.degrees(math.atan2(l["y2"] - l["y1"], l["x2"] - l["x1"])) % 180.0 for l in lines]
    by_block = collections.defaultdict(list)
    for i in range(n):
        if "梁平法" in titles.get(meta[i][0], ""):
            by_block[meta[i][0]].append(i)

    for blk, ids in by_block.items():
        ids.sort(key=lambda i: angs[i])
        for a_pos, i in enumerate(ids):
            u0, u1, v0 = local(lines[i], angs[i])
            for b_pos in range(a_pos + 1, len(ids)):
                j = ids[b_pos]
                if angs[j] - angs[i] > ANG_TOL:
                    break
                ua, ub, vj = local(lines[j], angs[i])
                if abs(vj - v0) > NORM_TOL:
                    continue
                if max(u0, ua) - min(u1, ub) <= END_GAP:
                    union(i, j)

    return [find(i) for i in range(n)]


def load_columns(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append((float(r["cx"]), float(r["cy"]), float(r["w"]), float(r["h"])))
    return rows


def support_deduction(ends, ang, cols, lines, self_i, width=0.0):
    """端点处的真实支座扣减: 落柱扣半个柱宽, 搭主梁扣半个主梁宽, 悬挑端不扣

    统一按常数扣会把次梁也按 500 扣, 多扣 200~250mm, 恰好抵消本该扣的交叠.
    """
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    out = []
    for (px, py) in ends:
        ded = 0.0
        for cx, cy, w, h in cols:
            if abs(px - cx) <= w / 2.0 + 120 and abs(py - cy) <= h / 2.0 + 120:
                ded = max(ded, (abs(c) * w + abs(s) * h) / 2.0)
        if ded == 0.0:
            for j, ln in enumerate(lines):
                if j == self_i:
                    continue
                ang2 = math.degrees(math.atan2(ln["y2"] - ln["y1"], ln["x2"] - ln["x1"])) % 180.0
                if min(abs(ang2 - ang), 180 - abs(ang2 - ang)) < 60:
                    continue
                d = point_seg(px, py, ln)
                if d <= 400:
                    ded = max(ded, ln["w"] / 2.0)
        if ded == 0.0:
            # 梁平法图多数不画柱轮廓, 端部无柱无横梁时按支座类型定额: 主梁 250, 次梁 150
            ded = 250.0 if width >= 250 else 150.0
        out.append(ded)
    return out


def point_seg(px, py, ln):
    dx, dy = ln["x2"] - ln["x1"], ln["y2"] - ln["y1"]
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - ln["x1"], py - ln["y1"])
    t = max(0.0, min(1.0, ((px - ln["x1"]) * dx + (py - ln["y1"]) * dy) / L2))
    return math.hypot(px - (ln["x1"] + t * dx), py - (ln["y1"] + t * dy))


def main():
    if len(sys.argv) < 5:
        print(__doc__)
        sys.exit(2)
    cl_csv, sheet_csv, match_csv, out_csv = sys.argv[1:5]
    slab = float(sys.argv[5]) if len(sys.argv) > 5 else 120.0
    col = float(sys.argv[6]) if len(sys.argv) > 6 else 0.0
    cols = load_columns(sys.argv[7]) if len(sys.argv) > 7 else []

    lines = load_centerlines(cl_csv)
    idx = {}
    for i, ln in enumerate(lines):
        idx[(round(ln["x1"], 1), round(ln["y1"], 1), round(ln["x2"], 1), round(ln["y2"], 1))] = i

    meta = {}
    with open(sheet_csv, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            meta[int(r["line_id"])] = (int(r["block"]), r["floor"], int(r["mult"]))

    titles = {}
    with open(sheet_csv.replace("line-sheet-map", "sheet-blocks"), encoding="utf-8") as f:
        for r in csv.DictReader(f):
            titles[int(r["block"])] = r["title"]

    cand = collections.defaultdict(list)
    with open(match_csv, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if not r["x1"]:
                continue
            k = (round(float(r["x1"]), 1), round(float(r["y1"]), 1),
                 round(float(r["x2"]), 1), round(float(r["y2"]), 1))
            i = idx.get(k)
            if i is None:
                continue
            hit = SEC.search(r["text"])
            code = CODE.search(r["text"].replace(" ", ""))
            cand[i].append((int(hit.group(1)) if hit else 0,
                            int(hit.group(2)) if hit else 0,
                            code.group(1) if code else ""))

    chain = chains_of(lines, meta, titles)

    chain_sec = collections.defaultdict(collections.Counter)
    by_code = collections.defaultdict(collections.Counter)
    for i, cl in enumerate(lines):
        for b, h, code in cand.get(i, []):
            if not h or abs(b - cl["w"]) > 10:
                continue
            if code:
                chain_sec[chain[i]][(b, h)] += 1
                by_code[(meta[i][0], code)][(b, h)] += 1
    chain_default = {k: c.most_common(1)[0][0] for k, c in chain_sec.items()}

    # 按 (图幅, 梁宽) 取众数, 避免 300x500 的层把 300x700 的层拖偏; 图幅内无样本再回退全楼同宽
    w2h = collections.defaultdict(collections.Counter)
    for i, cl in enumerate(lines):
        for b, h, code in cand.get(i, []):
            if h and abs(b - cl["w"]) <= 10 and code:
                w2h[(meta[i][0], cl["w"])][h] += 1
    guess_sheet = {k: c.most_common(1)[0][0] for k, c in w2h.items()}
    w2h_all = collections.defaultdict(collections.Counter)
    for (blk, w), c in w2h.items():
        for h, n in c.items():
            w2h_all[w][h] += n
    guess = {w: c.most_common(1)[0][0] for w, c in w2h_all.items()}

    rows = []
    stat = collections.Counter()
    for i, cl in enumerate(lines):
        blk, floor, mult = meta[i]
        if "梁平法" not in titles.get(blk, ""):
            continue
        b, h, src = cl["w"], 0, "未验"
        for bb, hh, code in cand.get(i, []):
            if hh and abs(bb - cl["w"]) <= 10:
                b, h, src = bb, hh, "本跨原位"
                break
        if not h and chain[i] in chain_default:
            b, h = chain_default[chain[i]]
            src = "链内集中"
        if not h:
            code = ""
            for bb, hh, cc in cand.get(i, []):
                if cc:
                    code = cc
                    break
            if code and (blk, code) in by_code:
                b, h = by_code[(blk, code)].most_common(1)[0][0]
                src = "同编号集中"
        if not h and (blk, cl["w"]) in guess_sheet:
            b, h = cl["w"], guess_sheet[(blk, cl["w"])]
            src = "图幅同宽众数"
        if not h and cl["w"] in guess:
            b, h = cl["w"], guess[cl["w"]]
            src = "全楼同宽众数"
        stat[src if h else "未验"] += 1
        # 中线是柱心到柱心, 梁体积按净跨算: 端遇柱扣半个柱宽, 端遇主梁扣半个主梁宽
        ang_i = math.degrees(math.atan2(cl["y2"] - cl["y1"], cl["x2"] - cl["x1"])) % 180.0
        if cols:
            ends = [support_deduction([(cl["x1"], cl["y1"])], ang_i, cols, lines, i, cl["w"])[0],
                    support_deduction([(cl["x2"], cl["y2"])], ang_i, cols, lines, i, cl["w"])[0]]
            ded = min(sum(ends), cl["L"] * 0.4)
        else:
            ded = min(col, cl["L"] * 0.4) if col else 0.0
        Ln = max(0.0, cl["L"] - ded) / 1000.0
        v_full = b / 1000.0 * (h / 1000.0) * Ln if h else 0.0
        v_net = b / 1000.0 * max(0.0, h - slab) / 1000.0 * Ln if h else 0.0
        rows.append([blk, floor, mult, chain[i], round(cl["x1"], 1), round(cl["y1"], 1),
                     round(cl["L"], 1), b, h, src, round(v_full, 3), round(v_net, 3)])

    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["block", "floor", "mult", "chain", "x1", "y1", "length",
                    "b", "h", "src", "vol_full", "vol_net"])
        w.writerows(rows)

    tot_full = sum(r[10] * r[2] for r in rows)
    tot_net = sum(r[11] * r[2] for r in rows)
    tot_len = sum(r[6] * r[2] for r in rows)
    print("梁平法图中线", len(rows), "根, 折算全楼", sum(r[2] for r in rows), "根次, 总长",
          round(tot_len / 1000.0, 1), "m, 连续梁链", len({r[3] for r in rows}))
    print("截面来源", dict(stat))
    real = sum(v for k, v in stat.items() if k not in ("图幅同宽众数", "全楼同宽众数", "未验"))
    print("实测覆盖率", round(real * 100.0 / max(len(rows), 1), 1), "%")
    print("全楼同宽映射", dict(sorted(guess.items())))
    print("图幅同宽样本", len(guess_sheet), "条")
    split = collections.defaultdict(float)
    for r in rows:
        split["实测" if r[9] not in ("图幅同宽众数", "全楼同宽众数", "未验") else "推定"] += r[11] * r[2]
    print("扣板厚体积拆分 实测 {:.3f} + 推定 {:.3f}".format(split["实测"], split["推定"]))
    print("梁砼体积 全高 {:.3f} m3, 扣板厚 {} {:.3f} m3".format(tot_full, int(slab), tot_net))
    print("扣减方式", "真实支座(柱与主梁)" if cols else f"常数柱宽 {int(col)}mm",
          "软件值 173.816, 差比", round(tot_net / 173.816, 3), "倍(扣板)")
    if col:
        print("注: 柱宽是假设值, 需按柱大样图核; 梁梁交叠仍未扣")


if __name__ == "__main__":
    main()
