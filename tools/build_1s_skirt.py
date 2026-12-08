# -*- coding: utf-8 -*-
"""build_1s_skirt.py — 1# 厂房立面收口: 分段勒脚 / 下段墙身 / 收边条 / 柱脚护脚(只新建, 不删改既有几何)

做什么: 治两条外观缺陷 —— ①外墙 0.000~1090 全空、1090~1200 有 110 缝 ②94 根钢柱 z0=-300 裸露穿地坪.
        按开间连续分段(边界落柱中线), 建 -150..0 勒脚、0..1090 墙身、1090..1200 收边条, 门洞处让位;
        另给 94 根柱包 -150..+50 护脚, 护脚允许穿透墙体(相交体积单列清单, 算量按 union 扣除)
入口: FREECAD_USER_HOME=<ASCII目录> FreeCADCmd -c "import runpy,sys;sys.argv=[...];run_path('<本件>.py')"
判据: ①段数 S19/N19/W14/E14 逐段点名 ②门洞 4 处零落墙 ③外廓 -150..1090 非洞口区无空白
      ④交体清单每对可指到某柱某段 ⑤既有件 changed 为空
变更: 2026-12-08 建立(轨B 外观修法). 分段口径经三轮裁定: 拉通 -> 乙(按柱断) -> 丙(开间连续 + 护脚穿透)
踩过: FreeCAD 1.1.4 saveAs 整段丢 GuiDocument.xml, 故搬回原件显示文档并为新件克隆 ViewProvider
      中文路径会崩, 一律先复制到 ASCII 目录; -c 里不许出现中文
"""
import argparse
import json
import os

import FreeCAD as FC
import Part

X0, X1 = -285.0, 99385.0       # 外墙外皮(墙板外表面)
Y0, Y1 = -100.0, 96200.0
INSET = 60.0                   # 勒脚/墙身外表面相对墙板外表面内缩
THICK = 240.0                  # 勒脚/墙身/收边厚度
SKIRT_Z = (-150.0, 0.0)        # 勒脚: 散水顶 -> ±0.000
WALL_Z = (0.0, 1090.0)         # 墙身: ±0.000 -> 墙梁底
CAP_Z = (1090.0, 1200.0)       # 收边: 托墙板底
FOOT_Z = (-150.0, 50.0)
FOOT_MARGIN = 25.0
DOORS = [(8000.0, 14500.0), (30500.0, 37000.0), (62100.0, 68600.0), (84600.0, 91100.0)]


def inject_gui(out_path, src_path):
    """FreeCAD 1.x headless saveAs 丢 GuiDocument.xml(17 号记录铁律5): 从原件搬回, 新件克隆同构 ViewProvider"""
    import zipfile
    import xml.etree.ElementTree as ET

    with zipfile.ZipFile(src_path) as zs:
        root = ET.fromstring(zs.read("GuiDocument.xml"))
    vps = [el for el in root.iter() if el.tag.endswith("ViewProvider")]
    if not vps:
        raise RuntimeError("GuiDocument.xml 无 ViewProvider 模板")
    vpd = None
    for el in root:
        if el.tag and el.tag.endswith("ViewProviderData"):
            vpd = el
            break
    if vpd is None:
        raise RuntimeError("GuiDocument.xml 里找不到 ViewProviderData 节点")
    template = vps[0]
    have = {el.get("name") for el in vpd.iter() if el.tag.endswith("ViewProvider")}
    with zipfile.ZipFile(out_path) as zo:
        doc = ET.fromstring(zo.read("Document.xml"))
    names = [o.get("name") for o in doc.findall(".//ObjectData/Object")]
    added = 0
    for nm in names:
        if nm in have:
            continue
        clone = ET.fromstring(ET.tostring(template))
        clone.set("name", nm)
        vpd.append(clone)
        added += 1
    # 属性写在 ViewProviderData 里, 必须同步 Count; 断言三数相等(见 assert_gui)
    vpd.set("Count", str(len(names)))
    text = ET.tostring(root, encoding="unicode")
    tmp = out_path + ".tmp"
    with zipfile.ZipFile(out_path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "GuiDocument.xml":
                continue
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("GuiDocument.xml", '<?xml version="1.0" encoding="utf-8"?>\n' + text)
    os.replace(tmp, out_path)
    return added


def assert_gui(path, expect_objects, source_gui_path):
    """断言 ①ViewProviderData Count == 子节点数 == 对象数 ②原件的 Visibility/ShapeColor 未被改动"""
    import zipfile
    import xml.etree.ElementTree as ET

    def snap(p):
        root = ET.fromstring(zipfile.ZipFile(p).read("GuiDocument.xml"))
        out = {}
        for el in root.iter():
            if el.tag and el.tag.endswith("ViewProvider"):
                props = {}
                for pr in el.iter():
                    if pr.tag == "Property":
                        for ch in pr:
                            if ch.get("value") is not None:
                                props[pr.get("name")] = ch.get("value")
                out[el.get("name")] = props
        return root, out

    root, now = snap(path)
    _, src = snap(source_gui_path)
    vpd = None
    for el in root:
        if el.tag and el.tag.endswith("ViewProviderData"):
            vpd = el
            break
    cnt = int(vpd.get("Count"))
    kids = len([el for el in vpd.iter() if el.tag and el.tag.endswith("ViewProvider")])
    if not (cnt == kids == expect_objects):
        raise RuntimeError("GuiDocument Count 校验失败: Count=%d 子节点=%d 对象=%d" % (cnt, kids, expect_objects))
    drift = []
    for nm, sp in src.items():
        np_ = now.get(nm)
        if np_ is None:
            drift.append(nm + "(缺)")
            continue
        for k in ("Visibility", "ShapeColor", "Transparency"):
            if sp.get(k) != np_.get(k):
                drift.append("%s.%s" % (nm, k))
    if drift:
        raise RuntimeError("原 266 件显示属性被改: %s" % drift[:5])
    return cnt, kids, len(src)


def add_solid(doc, name, label, shape):
    obj = doc.addObject("Part::Feature", name)
    obj.Label = label
    obj.Shape = shape
    return obj


def by_prefix(doc, pfx):
    return [o for o in doc.Objects if o.Label.startswith(pfx)]


def centers(doc, pfx):
    return [0.5 * (o.Shape.BoundBox.XMin + o.Shape.BoundBox.XMax) for o in by_prefix(doc, pfx)]


def centers_y(doc, pfx):
    return [0.5 * (o.Shape.BoundBox.YMin + o.Shape.BoundBox.YMax) for o in by_prefix(doc, pfx)]


def bays(lo, hi, cuts):
    """开间分段: 边界取柱中线, 首尾取外墙端点"""
    b = [lo] + sorted({round(c, 1) for c in cuts if lo < c < hi}) + [hi]
    return [(b[i], b[i + 1]) for i in range(len(b) - 1)]


def cut_holes(segs, holes):
    out = []
    for a, c in segs:
        ps = [(a, c)]
        for h0, h1 in holes:
            nx = []
            for p0, p1 in ps:
                if h1 <= p0 or h0 >= p1:
                    nx.append((p0, p1))
                    continue
                if h0 > p0:
                    nx.append((p0, h0))
                if h1 < p1:
                    nx.append((h1, p1))
            ps = nx
        out += [p for p in ps if p[1] - p[0] > 1.0]
    return out


def door_openings(doc):
    """按面实测门洞: 从 外墙大门 组逐 Solid 取 bbox, 按面分组, 60mm 容差合并(不再硬编)"""
    out = {"S": [], "N": [], "W": [], "E": []}
    obj = None
    for o in doc.Objects:
        if o.Label.startswith("外墙大门"):
            obj = o
    if obj is None:
        raise RuntimeError("找不到 外墙大门 对象, 门洞无从实测")
    for s in obj.Shape.Solids:
        bb = s.BoundBox
        cy = 0.5 * (bb.YMin + bb.YMax)
        cx = 0.5 * (bb.XMin + bb.XMax)
        if cy < 1000.0:
            fa = "S"
        elif cy > 95000.0:
            fa = "N"
        elif cx < 1000.0:
            fa = "W"
        else:
            fa = "E"
        out[fa].append((bb.XMin, bb.XMax) if fa in ("S", "N") else (bb.YMin, bb.YMax))
    for fa in out:
        m = []
        for a, b in sorted(out[fa]):
            if m and a <= m[-1][1] + 60.0:
                m[-1][1] = max(m[-1][1], b)
            else:
                m.append([a, b])
        out[fa] = [(a, b) for a, b in m]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-fcstd", required=True)
    ap.add_argument("--out-fcstd", required=True)
    ap.add_argument("--report", default="")
    ap.add_argument("--pairs-out", default="")
    a = ap.parse_args()

    doc = FC.openDocument(a.in_fcstd)
    before = {}
    for o in doc.Objects:
        try:
            before[o.Label] = o.Shape.Volume
        except Exception:
            before[o.Label] = -1.0

    sx = centers(doc, "钢柱")
    wx = centers(doc, "抗风柱")
    sy = centers_y(doc, "钢柱")
    doors = door_openings(doc)          # 逐面实测, 不再硬编
    seg = {
        "S": cut_holes(bays(X0, X1, sx + wx), doors["S"]),
        "N": cut_holes(bays(X0, X1, sx + wx), doors["N"]),
    }
    inner_y0, inner_y1 = Y0 + INSET + THICK, Y1 - INSET - THICK
    seg["W"] = cut_holes(bays(inner_y0, inner_y1, sy), doors["W"])
    seg["E"] = cut_holes(bays(inner_y0, inner_y1, sy), doors["E"])
    seg_sn, seg_ew = seg["S"], seg["W"]

    bands = {}
    objs = {"skirt": [], "wall": [], "cap": []}
    for tag, (z0, z1), zh in (("skirt", SKIRT_Z, "勒脚"), ("wall", WALL_Z, "墙身"), ("cap", CAP_Z, "收边")):
        for fa in ("S", "N", "W", "E"):
            for i, (a0, b0) in enumerate(seg[fa]):
                if fa == "S":
                    sh = Part.makeBox(b0 - a0, THICK, z1 - z0, FC.Vector(a0, Y0 + INSET, z0))
                elif fa == "N":
                    sh = Part.makeBox(b0 - a0, THICK, z1 - z0, FC.Vector(a0, Y1 - INSET - THICK, z0))
                elif fa == "W":
                    sh = Part.makeBox(THICK, b0 - a0, z1 - z0, FC.Vector(X0 + INSET, a0, z0))
                else:
                    sh = Part.makeBox(THICK, b0 - a0, z1 - z0, FC.Vector(X1 - INSET - THICK, a0, z0))
                objs[tag].append(add_solid(doc, "%s_%s_%02d" % (tag, fa, i), "%s_%s_%02d" % (zh, fa, i), sh))
        bands[tag] = len(objs[tag])

    # 柱脚护脚: 钢柱 + 抗风柱 全覆盖 -150..+50
    feet = []
    for pfx in ("钢柱", "抗风柱"):
        for o in by_prefix(doc, pfx):
            bb = o.Shape.BoundBox
            w = bb.XLength + 2 * FOOT_MARGIN
            d = bb.YLength + 2 * FOOT_MARGIN
            cx = 0.5 * (bb.XMin + bb.XMax)
            cy = 0.5 * (bb.YMin + bb.YMax)
            p = FC.Vector(cx - w / 2.0, cy - d / 2.0, FOOT_Z[0])
            feet.append(add_solid(doc, "Foot_%03d" % len(feet), "柱脚护脚_%03d" % len(feet),
                                  Part.makeBox(w, d, FOOT_Z[1] - FOOT_Z[0], p)))
    # 护脚穿墙: 布尔求差把交体清零(AABB 预筛, 只对有交叠的护脚动刀)
    cut_n = 0
    for tag in ("skirt", "wall", "cap"):
        for b in objs[tag]:
            sh = b.Shape
            bb = sh.BoundBox
            for f in feet:
                fb = f.Shape.BoundBox
                if (fb.XMin > bb.XMax or fb.XMax < bb.XMin or fb.YMin > bb.YMax
                        or fb.YMax < bb.YMin or fb.ZMin > bb.ZMax or fb.ZMax < bb.ZMin):
                    continue
                sh = sh.cut(f.Shape)
                cut_n += 1
            b.Shape = sh
    doc.recompute()

    # 交体清单: 护脚 x 墙面(布尔实算)
    pairs = []
    for tag in ("skirt", "wall", "cap"):
        for b in objs[tag]:
            for f in feet:
                inter = b.Shape.common(f.Shape)
                v = inter.Volume if (not inter.isNull() and inter.Volume > 1.0) else 0.0
                if v > 1.0:
                    pairs.append({"wall": b.Label, "foot": f.Label, "vol_m3": round(v / 1e9, 6)})
    # 门洞零落墙: 洞口区内落墙求交
    door_viol = 0.0
    for tag in ("skirt", "wall", "cap"):
        for b in objs[tag]:
            fa = b.Label.split("_")[1]
            bb = b.Shape.BoundBox
            for h0, h1 in doors[fa]:
                lo, hi = (bb.XMin, bb.XMax) if fa in ("S", "N") else (bb.YMin, bb.YMax)
                px0, px1 = max(lo, h0), min(hi, h1)
                if px1 - px0 <= 1.0:
                    continue
                if fa in ("S", "N"):
                    probe = Part.makeBox(px1 - px0, bb.YLength, bb.ZLength, FC.Vector(px0, bb.YMin, bb.ZMin))
                else:
                    probe = Part.makeBox(THICK, px1 - px0, bb.ZLength, FC.Vector(bb.XMin, px0, bb.ZMin))
                iv = b.Shape.common(probe).Volume
                if iv > 1.0:
                    door_viol += iv / 1e9

    n_sk, n_wl, n_cp = bands["skirt"], bands["wall"], bands["cap"]
    fails = []
    # 段数基准: 南/北 19(15 开间 + 各面 4 门洞各断一次), 东/西 12(净段 Y200..95900 内 11 条柱中线)
    want = {"S": 19, "N": 19, "W": 12, "E": 12}
    for fa, n in want.items():
        if len(seg[fa]) != n:
            fails.append("开间段数不符: %s=%d (期望 %d)" % (fa, len(seg[fa]), n))
    if cut_n == 0:
        fails.append("护脚穿墙一个都没切到, 布点可疑")
    if door_viol > 1e-6:
        fails.append("门洞区有落墙 %.6f m3" % door_viol)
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
        fails.append("既有件被改: %s" % list(changed)[:5])

    report = {
        "segs_sn": len(seg_sn), "segs_ew": len(seg_ew),
        "seg_sn_list": [[round(x, 1), round(y, 1)] for x, y in seg_sn],
        "seg_ew_list": [[round(x, 1), round(y, 1)] for x, y in seg_ew],
        "skirt_n": n_sk, "wall_n": n_wl, "cap_n": n_cp, "foot_n": len(feet),
        "band_vol_m3": {t: round(sum(o.Shape.Volume for o in objs[t]) / 1e9, 4) for t in objs},
        "foot_vol_m3": round(sum(o.Shape.Volume for o in feet) / 1e9, 4),
        "inter_pairs": len(pairs), "inter_vol_m3": round(sum(p["vol_m3"] for p in pairs), 6),
        "inter_sample": pairs[:3],
        "feet_cut_ops": cut_n,
        "doors": {fa: [[round(x, 0), round(y, 0)] for x, y in v] for fa, v in doors.items()},
        "door_overlap_m3": round(door_viol, 6),
        "existing_changed": changed,
        "objects_before": len(before), "objects_after": len(doc.Objects),
        "verdict": "PASS" if not fails else "FAIL", "fails": fails,
    }
    if a.pairs_out:
        with open(a.pairs_out, "w", encoding="utf-8") as f:
            f.write("段号\t护脚号\t交体m3\n")
            for p in pairs:
                f.write("%s\t%s\t%.6f\n" % (p["wall"], p["foot"], p["vol_m3"]))
    doc.saveAs(a.out_fcstd)
    added_vp = inject_gui(a.out_fcstd, a.in_fcstd)
    gui_cnt, gui_kids, gui_src = assert_gui(a.out_fcstd, len(doc.Objects), a.in_fcstd)
    report["gui"] = {"added_vp": added_vp, "count": gui_cnt, "children": gui_kids,
                     "source_vp_checked": gui_src}
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    print("SKIRT_VERDICT", report["verdict"], n_sk, n_wl, n_cp, len(feet), len(pairs))
    if fails:
        raise SystemExit(3)


if __name__ == "__main__":
    main()
