"""梁高挂接与体积对账: 取梁平法图为唯一真源, 结构平面图不参与

做什么
  把平法归跨的结果挂回中线, 从集中标注读出 宽x高, 按 (图幅, 梁编号) 取默认截面,
  再算梁混凝土体积, 与商用软件值对账
入口
  python beam_volume.py <中线csv> <line-sheet-map.csv> <归跨csv> <输出csv> [板厚mm]
判据
  只算图幅名为「梁平法施工图」的块, 再乘 layer 倍数. 结构平面图严禁混算
  候选截面必须与中线梁宽相差不超过 10mm 才采纳, 否则记未验
变更
  2026-12-04 首版
踩过
  结构平面图与梁平法图是同一批梁画两遍, 903 根里只有一半是物理梁; 混算直接翻倍
  梁高口径两种要同时出: 全高, 与扣板厚. 软件值到底按哪种, 得两边都算才对得上
"""
import csv
import collections
import re
import sys

SEC = re.compile(r"(\d{3,4})\s*[xX×]\s*(\d{3,4})")
CODE = re.compile(r"((?:W?KL|W?L|LL|XL|CL)[-]?\d+)")


def key(r, pre):
    return tuple(round(float(r[pre + c]), 1) for c in ("1", "2"))


def load_centerlines(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append({"x1": float(r["x1"]), "y1": float(r["y1"]),
                         "x2": float(r["x2"]), "y2": float(r["y2"]),
                         "w": int(r["width"]), "L": float(r["length"])})
    return rows


def main():
    if len(sys.argv) < 5:
        print(__doc__)
        sys.exit(2)
    cl_csv, sheet_csv, match_csv, out_csv = sys.argv[1:5]
    slab = float(sys.argv[5]) if len(sys.argv) > 5 else 120.0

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

    # 标注挂回中线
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

    # 按 (块, 编号) 汇总默认截面
    by_code = collections.defaultdict(list)
    for i, cl in enumerate(lines):
        blk, floor, mult = meta[i]
        for b, h, code in cand.get(i, []):
            if h and abs(b - cl["w"]) <= 10:
                by_code[(blk, code)].append((b, h))
    default = {}
    for k, v in by_code.items():
        default[k] = collections.Counter(v).most_common(1)[0][0]

    # 按宽度推定的映射: 用全图可读截面统计出 宽 -> 最常见高
    w2h = collections.defaultdict(collections.Counter)
    for (blk, code), (b, h) in default.items():
        w2h[b][h] += 1
    for i, cl in enumerate(lines):
        for b, h, code in cand.get(i, []):
            if h and abs(b - cl["w"]) <= 10:
                w2h[cl["w"]][h] += 1
    guess = {w: c.most_common(1)[0][0] for w, c in w2h.items()}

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
        if not h:
            code = ""
            for bb, hh, cc in cand.get(i, []):
                code = cc
                break
            if code and (blk, code) in default:
                _, h = default[(blk, code)]
                src = "同编号集中"
        if not h and cl["w"] in guess:
            h, src = guess[cl["w"]], "按宽度推定"
        if not h:
            stat["未验"] += 1
        else:
            stat[src] += 1
        v_full = b / 1000.0 * (h / 1000.0) * cl["L"] / 1000.0 if h else 0.0
        v_net = b / 1000.0 * max(0.0, h - slab) / 1000.0 * cl["L"] / 1000.0 if h else 0.0
        rows.append([blk, floor, mult, round(cl["x1"], 1), round(cl["y1"], 1),
                     round(cl["L"], 1), b, h, src, round(v_full, 3), round(v_net, 3)])

    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["block", "floor", "mult", "x1", "y1", "length", "b", "h", "src", "vol_full", "vol_net"])
        w.writerows(rows)

    tot_full = sum(r[9] * r[2] for r in rows)
    tot_net = sum(r[10] * r[2] for r in rows)
    tot_len = sum(r[5] * r[2] for r in rows)
    print("梁平法图中线", len(rows), "根, 折算全楼", sum(r[2] for r in rows), "根次, 总长",
          round(tot_len / 1000.0, 1), "m")
    print("截面来源", dict(stat))
    print("宽度推定映射", dict(sorted(guess.items())))
    split = collections.defaultdict(float)
    for r in rows:
        split["实测" if r[8] != "按宽度推定" else "推定"] += r[10] * r[2]
    print("扣板厚体积拆分 实测 {:.3f} + 推定 {:.3f}".format(split["实测"], split["推定"]))
    print(f"梁砼体积 全高 {tot_full:.3f} m3, 扣板厚{int(slab)} {tot_net:.3f} m3")
    print("软件值 173.816 (梁), 差比", round(tot_net / 173.816, 3), "倍(扣板) /",
          round(tot_full / 173.816, 3), "倍(全高)")


if __name__ == "__main__":
    main()
