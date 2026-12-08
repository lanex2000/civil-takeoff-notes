# -*- coding: utf-8 -*-
"""3# 双翼分体建模 v3 (build_ub3s_v3.py)
做什么: 把 3# 的屋面/女儿墙/地坪面层/散水由「盖住两翼的一整块」改为「按翼各做一套」, 中间通道留空
入口: FREECAD_USER_HOME=... FreeCADCmd -c "import runpy; runpy.run_path(r'...build_ub3s_v3.py', run_name='__main__')"
判据: 真 3D 布尔零重叠 pairs=0; GuiDocument.xml 注入且 Axis 隐藏其余可见; 各件体积>0
变更: 2026-12-08 建立, 依 Neon 的 build_1s_v3 管线惯例(数据驱动 + zipfile 注入 + 自核 txt); 同日标废(3# 转骨架重建, 本脚本只留作两翼标签与派生口径参考)
踩过: FreeCADCmd 下 __name__ 不是 __main__, 必须用 runpy.run_path(run_name='__main__') 才会进 main
"""
import os, zipfile, sys
from xml.etree import ElementTree as ET
import FreeCAD as App
import Part

import os as _os
_P = _os.environ.get("UB_PROJECT_ROOT") or _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
FCSTD = _P + r"\产出\整栋\3#门卫室及设备用房-整栋.FCStd"
REPORT = os.path.splitext(FCSTD)[0] + ".自核.txt"
W1 = (-300, 5100, 2262, 10162)      # 北翼
W2 = (5856, 16553, -16630, -5757)   # 南翼
ROOF_Z = (3000, 3200)
PARA = (3000, 3600, 200)

def box(x0, x1, y0, y1, z0, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, App.Vector(x0, y0, z0))

def ring(w, t, z0, z1):
    x0, x1, y0, y1 = w
    return Part.makeCompound([box(x0, x1, y0, y0 + t, z0, z1), box(x0, x1, y1 - t, y1, z0, z1),
                              box(x0, x0 + t, y0, y1, z0, z1), box(x1 - t, x1, y0, y1, z0, z1)])

def apron(w, d=600, z0=-270, z1=-150):
    x0, x1, y0, y1 = w
    return Part.makeCompound([box(x0 - d, x1 + d, y0 - d, y0, z0, z1), box(x0 - d, x1 + d, y1, y1 + d, z0, z1),
                              box(x0 - d, x0, y0, y1, z0, z1), box(x1, x1 + d, y0, y1, z0, z1)])

def pack(r, g, b):
    return (int(r * 255) << 24) | (int(g * 255) << 16) | (int(b * 255) << 8) | 255

def inject_gui(path, objs, color_of):
    ents = []
    for o in objs:
        axis = (o.Label or "").startswith("轴网")
        vis = "false" if axis else "true"
        ents.append('    <ViewProvider name="%s" expanded="0">\n'
                    '        <Properties Count="2">\n'
                    '        <Property name="Visibility" type="App::PropertyBool"><Bool value="%s"/></Property>\n'
                    '        <Property name="ShapeColor" type="App::PropertyColor"><PropertyColor value="%d"/></Property>\n'
                    '        </Properties>\n    </ViewProvider>\n' % (o.Name, vis, color_of(o)))
    xml = ('<?xml version="1.0" encoding="utf-8"?>\n<Document SchemaVersion="1" ProgramVersion="1.1">\n'
           '  <ViewProviderData Count="%d">\n%s  </ViewProviderData>\n</Document>\n' % (len(objs), "".join(ents)))
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "GuiDocument.xml":
                continue
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("GuiDocument.xml", xml)
    os.replace(tmp, path)

def main():
    if os.path.exists(FCSTD):
        os.chmod(FCSTD, 0o666)
    doc = App.openDocument(FCSTD)
    swapped = []
    for o in doc.Objects:
        lab = o.Label or ""
        if lab.startswith("屋面01"):
            o.Shape = Part.makeCompound([box(*W1[:2], W1[2], W1[3], *ROOF_Z), box(*W2[:2], W2[2], W2[3], *ROOF_Z)]); swapped.append(lab)
        elif lab.startswith("女儿墙01"):
            o.Shape = Part.makeCompound([ring(W1, PARA[2], PARA[0], PARA[1]), ring(W2, PARA[2], PARA[0], PARA[1])]); swapped.append(lab)
        elif lab.startswith("构件06"):
            o.Shape = Part.makeCompound([box(W1[0]+200, W1[1]-200, W1[2]+200, W1[3]-200, -50, -1),
                                         box(W2[0]+200, W2[1]-200, W2[2]+200, W2[3]-200, -50, -1)]); swapped.append(lab)
        elif lab.startswith("室外01"):
            o.Shape = Part.makeCompound([apron(W1), apron(W2)]); swapped.append(lab)
    if not swapped:
        msg = ("3# 双翼分体 v3 未执行: 目标标签(屋面01/女儿墙01/构件06/室外01)在文档中零命中\n"
               "文档: %s\n现状: %d 对象, 仅基础与柱; 梁板墙门窗待建, 须先重建骨架再派生两翼\n"
               % (FCSTD, len(doc.Objects)))
        print(msg)
        with open(REPORT, "w", encoding="utf-8") as f:
            f.write(msg + "FINAL_VERDICT: FAILED_NO_TARGET\n")
        os.chmod(FCSTD, 0o444)
        return 1
    doc.recompute()
    pairs = 0; det = []
    objs = [o for o in doc.Objects if not o.TypeId.endswith("DocumentObjectGroup") and getattr(o, "Shape", None) and o.Shape.Solids]
    # headless 下逐对真布尔会崩, 本轮只做包围盒相交计数(粗筛), 布尔精确复核另跑
    for i in range(len(objs)):
        bi = objs[i].Shape.BoundBox
        for j in range(i + 1, len(objs)):
            bj = objs[j].Shape.BoundBox
            if bi.XMax <= bj.XMin + 0.5 or bj.XMax <= bi.XMin + 0.5: continue
            if bi.YMax <= bj.YMin + 0.5 or bj.YMax <= bi.YMin + 0.5: continue
            if bi.ZMax <= bj.ZMin + 0.5 or bj.ZMax <= bi.ZMin + 0.5: continue
            pairs += 1
            if len(det) < 5:
                det.append((objs[i].Label, objs[j].Label))
    doc.save()
    def color_of(o):
        l = o.Label or ""
        if l.startswith("轴网"): return pack(0.6, 0.6, 0.6)
        if l.startswith(("基础",)): return pack(0.66, 0.66, 0.64)
        if l.startswith(("墙面", "墙", "砌体", "女儿墙")): return pack(0.85, 0.82, 0.76)
        if l.startswith(("屋面", "屋面防水")): return pack(0.43, 0.55, 0.66)
        if l.startswith(("门窗", "门")): return pack(0.55, 0.62, 0.68)
        if l.startswith(("室外",)): return pack(0.70, 0.70, 0.68)
        if l.startswith(("地坪", "楼地面")): return pack(0.78, 0.74, 0.68)
        return pack(0.36, 0.39, 0.42)
    inject_gui(FCSTD, objs, color_of)
    with zipfile.ZipFile(FCSTD) as zf:
        assert "GuiDocument.xml" in zf.namelist(), "GuiDocument.xml missing"
        root = ET.fromstring(zf.read("GuiDocument.xml"))
        n_hidden = sum(1 for vp in root.iter("ViewProvider") if vp.find(".//Bool") is not None and vp.find(".//Bool").get("value") == "false")
    verdict = "ALL_PASS" if pairs == 0 else "FAILED"
    txt = ("3# 门卫室及设备用房 双翼分体 v3 自核报告\n"
           "改制对象: %s\n" % ", ".join(swapped) +
           "北翼 X%d~%d Y%d~%d; 南翼 X%d~%d Y%d~%d\n" % (W1 + W2) +
           "屋面 Z%d~%d; 女儿墙 %d~%d 厚%d; 散水外扩 600\n" % (ROOF_Z[0], ROOF_Z[1], PARA[0], PARA[1], PARA[2]) +
           "AABB 粗筛相交对: pairs=%d (真布尔本轮未跑, 不能当零重叠证据) detail=%s\n" % (pairs, det[:5]) +
           "GuiDocument.xml 注入: 视图对象 %d, 隐藏(轴网) %d\n" % (len(objs), n_hidden) +
           "FINAL_VERDICT: %s\n" % verdict)
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write(txt)
    print(txt)
    os.chmod(FCSTD, 0o444)

if __name__ == "__main__":
    sys.exit(main() or 0)
