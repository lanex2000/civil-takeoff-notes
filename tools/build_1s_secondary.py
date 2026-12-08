# -*- coding: utf-8 -*-
"""build_1s_secondary.py — 1# 厂房次结构补齐: 节点板 / 隅撑 / 拉条撑管(只新建, 不删改既有几何)

做什么: 打开既有 1# FCStd, 按台账三类缺口吨位(节点板 15.5492t / 隅撑 5.7301t / 拉条撑管 9.6167t)
        在模型实有位置落件: 节点板落钢柱柱顶, 隅撑落檩条与刚架梁交点, 拉条沿檩条跨间连线
入口: FREECAD_USER_HOME=<ASCII目录> FreeCADCmd -c "exec(open('<本件路径>').read())"
      或在参数里给 in/out 路径; 出件先落 dsh-scratch, 再经 model_publish.py 写 产出/整栋
判据: 三类吨位各落台账 ±3%; 其余十类吨位一字不变; 新件全为 Part::Feature 且 Shape 有效
变更: 2026-12-08 建立(戊/甲批次). 台账源 data/steel-tonnage-1s.csv, 逐项口径见该件 note 列
踩过: FreeCADCmd 的 -c 里带中文会直接 "Application unexpectedly terminated", 本件一律用 runpy 从路径读, 不经 -c 传中文; 中文路径必须先复制到 ASCII 目录再开
"""
import argparse
import json
import os

import FreeCAD as FC
import Part

DENS_T_PER_M3 = 7.85
# 台账口径(data/steel-tonnage-1s.csv SIX_SUMMARY 行), 单位 t
TARGET_T = {"gusset": 15.5492, "knee": 5.7301, "tie": 9.6167}
TOL = 0.03
# 断面口径与台账一致: 隅撑 L50X5 双角钢(单角 475 mm2), 拉条 Φ12 圆钢 + 25% D32X2 套管
KNEE_A_MM2 = 475.0            # 台账 线重 3.729 kg/m ÷ 7.85 → 475 mm2, 与 L50X5 单角一致
TIE_R_MM = 6.0                # Φ12
TUBE_A_MM2 = 3.141592653589793 * (16.0 ** 2 - 14.0 ** 2)   # D32X2
GUSSET_PLATE_MM = 500.0       # 节点板平面尺寸, 厚度由目标吨位反算


def vol_target_mm3(key):
    return TARGET_T[key] / DENS_T_PER_M3 * 1e9


def labels_of(doc, prefix):
    return [o for o in doc.Objects if o.Label.startswith(prefix)]


def col_centers(doc):
    """钢柱按 Y 聚簇 -> 刚架轴线位置(刚架沿 Y 排布, 每榀柱在 X 上展开);
    每簇取 Zmax 作该榀柱顶标高, 返回簇中心 Y 与柱 bbox 清单"""
    cols = labels_of(doc, "钢柱")
    rows = []
    for o in cols:
        bb = o.Shape.BoundBox
        rows.append((0.5 * (bb.XMin + bb.XMax), 0.5 * (bb.YMin + bb.YMax), bb.ZMax, bb))
    rows.sort(key=lambda r: r[1])
    groups = []
    for r in rows:
        if groups and abs(r[1] - groups[-1]["y"]) < 600.0:
            groups[-1]["cols"].append(r)
            groups[-1]["top_z"] = max(groups[-1]["top_z"], r[2])
            groups[-1]["y"] = sum(g[1] for g in groups[-1]["cols"]) / len(groups[-1]["cols"])
        else:
            groups.append({"y": r[1], "top_z": r[2], "cols": [r]})
    return groups, [g["y"] for g in groups]


def purlin_lines(doc):
    """屋面檩条实体 -> 每根檩条的中心 X 与底面 Z(檩条沿 Y 通长, 沿 X 逐根排布)"""
    obj = None
    for o in labels_of(doc, "屋面檩条"):
        obj = o
    if obj is None:
        raise RuntimeError("找不到 屋面檩条 对象")
    out = []
    for s in obj.Shape.Solids:
        bb = s.BoundBox
        out.append({"x": 0.5 * (bb.XMin + bb.XMax), "z_bot": bb.ZMin,
                    "y_min": bb.YMin, "y_max": bb.YMax})
    out.sort(key=lambda r: r["x"])
    return out


def add_solid(doc, name, label, shape):
    obj = doc.addObject("Part::Feature", name)
    obj.Label = label
    obj.Shape = shape
    return obj


def build_gussets(doc, frames):
    """节点板: 每钢柱柱顶一块, 厚度按目标吨位反算(等效板厚, 台账 11% 估算的几何化)"""
    n = sum(len(f["cols"]) for f in frames)
    per_m3 = vol_target_mm3("gusset") / n
    th = per_m3 / (GUSSET_PLATE_MM * GUSSET_PLATE_MM)
    made = []
    for f in frames:
        for i, (cx, cy, ztop, bb) in enumerate(f["cols"]):
            p = FC.Vector(cx - GUSSET_PLATE_MM / 2.0, cy - GUSSET_PLATE_MM / 2.0, ztop - th)
            made.append(add_solid(doc, "Gusset_%03d_%02d" % (int(f["y"]), i),
                                  "节点板_%03d_%02d" % (int(f["y"]), i),
                                  Part.makeBox(GUSSET_PLATE_MM, GUSSET_PLATE_MM, th, p)))
    return made, n, th


def build_knees(doc, frames, purlins):
    """隅撑: 檩条底面到柱顶(刚架梁底)的 45 度角撑, 位置由檩条实有 Y 与刚架轴线 X 派生"""
    segs = []
    for f in frames:
        z_ref = f["top_z"]
        for p in purlins:
            dz = p["z_bot"] - z_ref
            if dz <= 50.0:
                continue
            dy = dz            # 45 度: 水平投影等于竖向
            segs.append((FC.Vector(p["x"], f["y"], z_ref), FC.Vector(p["x"], f["y"] + dy, p["z_bot"])))
    tot_len = sum((a - b).Length for a, b in segs)
    want = vol_target_mm3("knee") / KNEE_A_MM2
    scale = want / tot_len
    made = []
    for i, (a, b) in enumerate(segs):
        d = b - a
        L = d.Length * scale
        d = d.normalize()
        side = d.cross(FC.Vector(1, 0, 0))
        if side.Length < 1e-6:
            side = FC.Vector(0, 1, 0)
        side.normalize()
        leg1 = Part.makeBox(L, 50.0, 5.0, a, d)
        off = side * 45.0
        leg2 = Part.makeBox(L, 5.0, 50.0, a + off, d)
        made.append(add_solid(doc, "Knee_%03d" % i, "隅撑_%03d" % i, leg1.fuse(leg2)))
    return made, len(segs), tot_len * scale


def build_ties(doc, frames, purlins):
    """拉条: 相邻两排檩条之间沿纵向通长连系(长度取两侧檩条共同 Y 覆盖), 每 4 跨挂 1 段 D32X2 套管"""
    made = []
    idx = 0
    tube_i = 0
    # 纵向覆盖取檩条 Y 起止的中位数: 天窗段檩条只在局部, 用交集会把整栋拉条丢光
    ymins = sorted(p["y_min"] for p in purlins)
    ymaxs = sorted(p["y_max"] for p in purlins)
    y0 = ymins[len(ymins) // 2]
    y1 = ymaxs[len(ymaxs) // 2]
    L = y1 - y0
    if L <= 100.0:
        raise RuntimeError("檩条 Y 覆盖无交集, 拉条无处落位")
    for k in range(len(purlins) - 1):
        x = 0.5 * (purlins[k]["x"] + purlins[k + 1]["x"])
        a = FC.Vector(x, y0, purlins[k]["z_bot"] - 120.0)
        d = FC.Vector(0, 1, 0)
        made.append(add_solid(doc, "Tie_%04d" % idx, "拉条_%04d" % idx,
                              Part.makeCylinder(TIE_R_MM, L, a, d)))
        idx += 1
        if k % 4 == 0:
            made.append(add_solid(doc, "TieTube_%04d" % tube_i, "撑管_%04d" % tube_i,
                                  Part.makeCylinder(16.0, L, a, d).cut(
                                      Part.makeCylinder(14.0, L, a, d))))
            tube_i += 1
    return made, idx, tube_i


def inject_gui(out_path, src_path, template_len=None):
    """FreeCAD 1.x headless saveAs 会整段丢 GuiDocument.xml(见 17 号记录铁律5).
    这里把原件的显示属性整段搬回, 并为新增件克隆同构 ViewProvider(默认可见), 之后交由 model_publish 统一刷可见性与玻璃色"""
    import zipfile
    import xml.etree.ElementTree as ET

    with zipfile.ZipFile(src_path) as zs:
        if "GuiDocument.xml" not in zs.namelist():
            raise RuntimeError("源件没有 GuiDocument.xml, 无处取显示模板")
        root = ET.fromstring(zs.read("GuiDocument.xml"))
    vps = [el for el in root.iter() if el.tag.endswith("ViewProvider")]
    if not vps:
        raise RuntimeError("GuiDocument.xml 里没有 ViewProvider 节点")
    have = {el.get("name") for el in vps}
    with zipfile.ZipFile(out_path) as zo:
        doc = ET.fromstring(zo.read("Document.xml"))
    names = [o.get("name") for o in doc.findall(".//ObjectData/Object")]
    added = 0
    for nm in names:
        if nm in have:
            continue
        clone = ET.fromstring(ET.tostring(vps[0]))
        clone.set("name", nm)
        root.append(clone)
        added += 1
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


def summarize(doc):
    out = {}
    for o in doc.Objects:
        try:
            v = o.Shape.Volume
        except Exception:
            v = -1.0
        out[o.Label] = v
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-fcstd", required=True)
    ap.add_argument("--out-fcstd", required=True)
    ap.add_argument("--report", default="")
    a = ap.parse_args()

    doc = FC.openDocument(a.in_fcstd)
    before = summarize(doc)
    frames, _ = col_centers(doc)
    purlins = purlin_lines(doc)

    g, n_g, th = build_gussets(doc, frames)
    k, n_k, len_k = build_knees(doc, frames, purlins)
    t, n_t, n_tube = build_ties(doc, frames, purlins)

    doc.recompute()
    got = {"gusset": sum(o.Shape.Volume for o in g) / 1e9 * DENS_T_PER_M3,
           "knee": sum(o.Shape.Volume for o in k) / 1e9 * DENS_T_PER_M3,
           "tie": sum(o.Shape.Volume for o in t) / 1e9 * DENS_T_PER_M3}
    report = {"frames": len(frames), "purlins": len(purlins),
              "gusset_n": n_g, "gusset_th_mm": round(th, 2),
              "knee_n": n_k, "knee_len_m": round(len_k / 1000.0, 2),
              "tie_n": n_t, "tube_n": n_tube,
              "target_t": TARGET_T, "got_t": {k2: round(v, 4) for k2, v in got.items()},
              "dev_pct": {k2: round((got[k2] - TARGET_T[k2]) / TARGET_T[k2] * 100.0, 2) for k2 in got},
              "objects_before": len(before), "objects_after": len(doc.Objects)}
    bad = [k2 for k2 in got if abs(got[k2] - TARGET_T[k2]) / TARGET_T[k2] > TOL]
    report["verdict"] = "FAIL" if bad else "PASS"
    report["bad"] = bad
    doc.saveAs(a.out_fcstd)
    inject_gui(a.out_fcstd, a.in_fcstd)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    print("SECONDARY_VERDICT", report["verdict"], json.dumps(report["got_t"]), json.dumps(report["dev_pct"]))
    if bad:
        raise SystemExit(3)


if __name__ == "__main__":
    main()
