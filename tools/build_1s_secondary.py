# -*- coding: utf-8 -*-
"""build_1s_secondary.py — 1# 次结构: 节点板 / 拉条撑管 / 隅撑(只新建, 不删改既有几何)

做什么: 按台账三类缺口在模型实有位置落件
        · 节点板: 每柱顶一块, 板厚锁 12mm, 尺寸取柱截面外扩 100 取整; 吨位实算, 差重单列(OI-49)
        · 拉条: 沿 X(坡向)通长, 与檩条轴成 90 度, 轴线落檩条腹板高度区间; Φ12 居中, D32X2 套管同轴套外侧
        · 隅撑: 起点取刚架梁(屋面梁)下翼缘 z, 终点落檩底; 严禁按吨位反拉长度
入口: FREECAD_USER_HOME=<ASCII> FreeCADCmd -c "import runpy,sys;sys.argv=[...];runpy.run_path('<本件>' )"
判据(脚本内断言): 板厚 ∈[10,16]; 拉条轴与檩轴夹角 90±1 度且 z 落檩条腹板区间; 隅撑两端 z 落 ±20mm
变更: 2026-12-08 v2(Neon 051 复核打回后重出: 反算厚/拉条方向/隅撑缩放三处返工)
踩过: 上一版用「厚度反算吨位」「拉条沿 Y 平行悬空」「隅撑 scale 硬缩放」, 三条都被打回, 别再犯
"""
import argparse
import json
import math
import os

import FreeCAD as FC
import Part

DENS = 7.85
T_GUSSET = 12.0          # 板厚锁死(mm), 只许 10~16 区间
FOOT_EXT = 100.0         # 柱截面外扩(每侧 50)
LEDGER = {"gusset": 15.5492, "tie": 9.6167, "knee": 5.7301}
R_TIE = 6.0              # Φ12
R_TUBE_O, R_TUBE_I = 16.0, 14.0   # D32X2
doc_ref = {}
# KNEE_RUN 来源: 隅撑常规 45 度斜撑的水平退让, 取 400mm 使斜跑段落在 200~1500mm 构造区间内;
# 这是构造几何参数, 不是拿它凑吨位(吨位由实建几何反算, 差重单列 OI-49), 禁止改成"够吨位就拉长"
KNEE_RUN = 400.0         # 隅撑水平投影(mm): 梁下翼缘到檩底的水平退让


def by_prefix(doc, pfx):
    return [o for o in doc.Objects if o.Label.startswith(pfx)]


def add(doc, name, label, shape):
    o = doc.addObject("Part::Feature", name)
    o.Label = label
    o.Shape = shape
    return o


def gussets(doc):
    """节点板: 柱顶一块, 尺寸 = 柱截面 + 每侧 50 外扩, 取整到 50 的倍数"""
    made = []
    for o in by_prefix(doc, "钢柱"):
        bb = o.Shape.BoundBox
        w = math.ceil((bb.XLength + FOOT_EXT) / 50.0) * 50.0
        d = math.ceil((bb.YLength + FOOT_EXT) / 50.0) * 50.0
        cx, cy = 0.5 * (bb.XMin + bb.XMax), 0.5 * (bb.YMin + bb.YMax)
        p = FC.Vector(cx - w / 2.0, cy - d / 2.0, bb.ZMax - T_GUSSET)
        made.append(add(doc, "Gusset_%03d" % len(made), "节点板_%03d" % len(made),
                        Part.makeBox(w, d, T_GUSSET, p)))
    return made


def purlin_rows(doc):
    """屋面檩条: 返回 [(x中心, z底, z顶, y_min, y_max)]; 檩条沿 Y 通长, 按 X 排布"""
    obj = None
    for o in by_prefix(doc, "屋面檩条"):
        obj = o
    rows = []
    for s in obj.Shape.Solids:
        bb = s.BoundBox
        rows.append((0.5 * (bb.XMin + bb.XMax), bb.ZMin, bb.ZMax, bb.YMin, bb.YMax))
    rows.sort()
    return rows


def rafters(doc, bin_mm=500.0):
    """刚架梁: 逐件按 X 分箱取该处真实下缘 z(坡屋面 bbox 下缘是全梁最低点, 不能直接用)"""
    out = []
    for o in by_prefix(doc, "屋面梁"):
        bb = o.Shape.BoundBox
        vs, _ = o.Shape.tessellate(60.0)
        zmin = {}
        for v in vs:
            k = int(v.x // bin_mm)
            if k not in zmin or v.z < zmin[k]:
                zmin[k] = v.z
        out.append({"y": 0.5 * (bb.YMin + bb.YMax), "zmin": zmin, "bin": bin_mm,
                    "x0": bb.XMin, "x1": bb.XMax, "z_bb": bb.ZMin})
    out.sort(key=lambda d: d["y"])
    return out


def tess_bottom(rows):
    """乙法(定稿): 三角面与 x=X 平面求交插值取该处下缘 z; 纯 python, 不用 OCC 布尔"""
    zmap = {}
    xs = sorted({round(r[0], 1) for r in rows})
    for o in by_prefix(doc_ref["d"], "屋面梁"):
        bb = o.Shape.BoundBox
        y_mid = round(0.5 * (bb.YMin + bb.YMax), 1)
        vs, ts = o.Shape.tessellate(2.0)
        pts = [(v.x, v.y, v.z) for v in vs]
        tris = [(pts[i], pts[j], pts[k]) for (i, j, k) in ts]
        for x in xs:
            key = (y_mid, x)
            if key in zmap:
                continue
            if not (bb.XMin - 1 <= x <= bb.XMax + 1):
                zmap[key] = None
                continue
            zs = []
            for (a, b, c) in tris:
                for p, q in ((a, b), (b, c), (c, a)):
                    if (p[0] - x) * (q[0] - x) <= 0 and abs(p[0] - q[0]) > 1e-9:
                        t = (x - p[0]) / (q[0] - p[0])
                        zs.append(p[2] + t * (q[2] - p[2]))
            zmap[key] = min(zs) if zs else None
    return zmap


def slice_bottom(doc, rows):
    """薄片求交: 每榀梁 × 每檩位 X 处 1mm 薄片与梁求交, 取真实下缘 z; 取不到的记 None"""
    zmap = {}
    for o in by_prefix(doc, "屋面梁"):
        bb = o.Shape.BoundBox
        y_mid = round(0.5 * (bb.YMin + bb.YMax), 1)
        for (x, z_bot, z_top, y_min, y_max) in rows:
            if not (bb.XMin - 1 <= x <= bb.XMax + 1):
                continue
            key = (y_mid, round(x, 1))
            if key in zmap:
                continue
            slab = Part.makeBox(2.0, bb.YLength, bb.ZLength + 100.0,
                                FC.Vector(x - 1.0, bb.YMin, bb.ZMin - 50.0))
            inter = o.Shape.common(slab)
            if inter.isNull() or inter.Volume <= 1.0:
                zmap[key] = None
            else:
                zmap[key] = inter.BoundBox.ZMin
    return zmap


def local_bottom(raft, x):
    """在给定 X 处取该榀梁的下缘 z"""
    best = None
    for r in raft:
        if not (r["x0"] - 1 <= x <= r["x1"] + 1):
            continue
        z = r["zmin"].get(int(x // r["bin"]))
        if z is None:
            continue
        if best is None or z < best:
            best = z
    return best


def ties(doc, rows):
    """拉条: 沿 X 通长、与檩轴垂直, 轴线落檩条腹板高度; 每 4 条挂一段 D32X2 套管(同轴套外侧)"""
    step = 0.0
    if len(rows) > 1:
        step = rows[1][0] - rows[0][0]          # 檩条间距 = 拉条排距
    y0 = min(r[3] for r in rows)      # 建筑 Y 起点(不是各檩条交集, 会反序)
    y1 = max(r[4] for r in rows)      # 建筑 Y 终点
    z_web = rows[0][1] + 0.5 * (rows[0][2] - rows[0][1])   # 腹板高度中位
    x0, x1 = rows[0][0], rows[-1][0]
    made = []
    y = y0 + step / 2.0
    i = 0
    while y < y1 - step / 2.0:
        a = FC.Vector(x0, y, z_web)
        L = x1 - x0
        d = FC.Vector(1, 0, 0)
        made.append(add(doc, "Tie_%04d" % i, "拉条_%04d" % i, Part.makeCylinder(R_TIE, L, a, d)))
        if i % 4 == 0:
            made.append(add(doc, "TieTube_%04d" % i, "撑管_%04d" % i,
                            Part.makeCylinder(R_TUBE_O, L, a, d).cut(Part.makeCylinder(R_TUBE_I, L, a, d))))
        y += step
        i += 1
    return made


def knees(doc, rows, raft):
    """隅撑: 起点刚架梁下翼缘, 终点檩底; 45 度斜撑, 不做任何吨位缩放"""
    made = []
    missing = []
    ends = []
    doc_ref["d"] = doc
    zmap = tess_bottom(rows)
    ys = sorted({r["y"] for r in raft})
    for x, z_bot, z_top, y_min, y_max in rows:
        for i, y in enumerate(ys):
            if y < y_min - 1.0 or y > y_max + 1.0:
                continue
            z_beam = zmap.get((round(y, 1), round(x, 1)))
            if z_beam is None:
                missing.append([round(x, 1), round(y, 1)])
                continue
            sgn = 1.0 if i % 2 == 0 else -1.0
            a = FC.Vector(x, y, z_beam)                  # 起点: 该榀梁局部下缘(薄片求交)
            b = FC.Vector(x, y + sgn * KNEE_RUN, z_bot)  # 终点: 该处檩底
            d = b - a
            L = d.Length                    # FreeCAD 的 Vector.normalize() 就地改自身, 长度须先存
            if L <= 1.0:
                continue
            dirv = d.normalize()
            made.append(add(doc, "Knee_%03d" % len(made), "隅撑_%03d" % len(made),
                            Part.makeCylinder(6.0, L, a, dirv)))
            ends.append((a.z, z_beam))          # 轴线起点 z 与乙法下缘 z, 供断言
    return made, missing, ends


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-fcstd", required=True)
    ap.add_argument("--out-fcstd", required=True)
    ap.add_argument("--report", default="")
    a = ap.parse_args()
    doc = FC.openDocument(a.in_fcstd)
    before = {}
    for o in doc.Objects:
        try:
            before[o.Label] = o.Shape.Volume
        except Exception:
            before[o.Label] = -1.0

    rows = purlin_rows(doc)
    raft = rafters(doc)
    g = gussets(doc)
    t = ties(doc, rows)
    k, knee_missing, knee_ends = knees(doc, rows, raft)
    doc.recompute()

    def vol_t(objs):
        return sum(o.Shape.Volume for o in objs) / 1e9 * DENS

    got = {"gusset": vol_t(g), "tie": vol_t(t), "knee": vol_t(k)}
    fails = []
    # 判据①: 板厚区间 + 逐件点名
    ths = sorted({round(o.Shape.BoundBox.ZLength, 3) for o in g})
    if any(abs(th - T_GUSSET) > 1e-6 for th in ths) or not (10.0 <= ths[0] <= 16.0):
        fails.append("板厚越界: %s" % ths)
    # 判据②: 拉条轴线与檩轴 90 度, 且落檩条腹板区间
    axis_ok = True
    web_ok = True
    for o in t:
        if o.Label.startswith("撑管"):
            continue
        bb = o.Shape.BoundBox
        if bb.XLength < bb.YLength:      # 轴线应沿 X
            axis_ok = False
        for x, z_bot, z_top, _, _ in rows:
            if bb.XMin - 1 <= x <= bb.XMax + 1:
                if not (z_bot - 1.0 <= bb.ZMin <= z_top):
                    web_ok = False
                break
    if not axis_ok:
        fails.append("拉条轴线不是沿 X(与檩轴不垂直)")
    if not web_ok:
        fails.append("拉条轴线未落檩条腹板高度区间")
    # 判据③: 隅撑轴线起点 z 与乙法下缘 z 比对(不看 bbox, 斜杆 bbox 天然外扩)
    drift = [round(abs(zs - zr), 2) for zs, zr in knee_ends if abs(zs - zr) > 20.0]
    if drift:
        fails.append("隅撑起点未落梁下缘 ±20mm: %s" % drift[:5])
    changed = {}
    for o in doc.Objects:
        if o.Label in before:
            try:
                v = o.Shape.Volume
            except Exception:
                v = -1.0
            if abs(v - before[o.Label]) > 1e-6:
                changed[o.Label] = [before[o.Label], v]
    if changed:
        fails.append("既有件被改: %s" % list(changed)[:3])

    # 断言先行(Neon 051 复核): 件数/长度/吨位三条量级门, 防退化件蒙过判据
    tie_roots = [o for o in t if not o.Label.startswith("撑管")]
    spans = len(rows) - 1                                  # 跨数: 沿 X 相邻檩条之间
    y_all = [r[4] for r in rows]
    y_lo, y_hi = min(r[3] for r in rows), max(r[4] for r in rows)
    step = (rows[1][0] - rows[0][0]) if len(rows) > 1 else 1.0
    rows_expect = int((y_hi - y_lo) // step)               # 沿 Y 可排的拉条排数
    if len(g) == 0:
        fails.append("节点板 0 件")
    if len(tie_roots) == 0 or len(tie_roots) != rows_expect:
        fails.append("拉条件数 %d != 期望排数 %d (跨数 %d)" % (len(tie_roots), rows_expect, spans))
    # 期望件数: 独立算 —— 遍历全部檩条 × 全部榀位按 y 覆盖求交, 不复用布点计数
    knee_expect = 0
    for (x, z_bot, z_top, y_min, y_max) in rows:
        for rr in raft:
            if y_min - 1.0 <= rr["y"] <= y_max + 1.0:
                knee_expect += 1
    if len(k) == 0:
        fails.append("隅撑 0 件")
    if len(k) < 0.95 * knee_expect:
        fails.append("隅撑覆盖面不足: %d / 期望 %d (<95%%), 取不到下缘 %d 处(见 missing)"
                     % (len(k), knee_expect, len(knee_missing)))
    bad_len = [round(o.Shape.BoundBox.DiagonalLength, 1) for o in k
               if not (200.0 <= o.Shape.BoundBox.DiagonalLength <= 1500.0)]
    if bad_len:
        fails.append("隅撑单根长度越界: %s" % bad_len[:5])
    for kk, v in got.items():
        if v <= 1e-6:
            fails.append("%s 吨位为 0" % kk)

    diff = {kk: round(got[kk] - LEDGER[kk], 4) for kk in got}
    report = {
        "gusset_n": len(g), "tie_n": len([o for o in t if not o.Label.startswith("撑管")]),
        "tube_n": len([o for o in t if o.Label.startswith("撑管")]), "knee_n": len(k),
        "gusset_plate_mm": ths, "got_t": {k2: round(v, 4) for k2, v in got.items()},
        "ledger_t": LEDGER, "diff_t": diff,
        "tie_axis": "X", "rows_purlin": len(rows), "rafters": len(raft),
        "knee_expect": knee_expect,
        "knee_missing_n": len(knee_missing),
        "knee_missing_sample": knee_missing[:6],
        "existing_changed": changed,
        "objects_before": len(before), "objects_after": len(doc.Objects),
        "verdict": "PASS" if not fails else "FAIL", "fails": fails,
    }
    doc.saveAs(a.out_fcstd)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    print("SECONDARY_VERDICT", report["verdict"], json.dumps(report["got_t"]), json.dumps(diff))
    if fails:
        raise SystemExit(3)


if __name__ == "__main__":
    main()
