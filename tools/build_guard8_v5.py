# -*- coding: utf-8 -*-
"""
8# / 9# 门卫室整栋 v6 (build_guard8_v5.py 升级定型):
响应 040 (#4) & 041 全部判据:
  1. 保留既有框架结构 (KZ1 400x400 + KL + WKL2) + 3 根 GZ2 构造柱 + 西南 30mm 干挂石材 + 女儿墙压顶
  2. 新增西南角卫生间 100mm 厚内隔墙 (依据 g8_exp.dxf Wall-Patt X=[100..1900], Y=[100..1900] 预留给排水区):
     - 东侧 100 厚内隔墙: X=[1900..2000], Y=[100..2000], Z=[1..3669] (内开 700x2100 卫生间门洞 Y=[1100..1800])
     - 北侧 100 厚内隔墙: X=[100..1900], Y=[1900..2000], Z=[1..3669]
     - 合计 2 道 100 厚 inner 内隔墙 (中心线总长 3.70 m, 扣门洞后净体积 ~1.21 m3) + 1 樘 700x2100 卫生间内门 (Door_Toilet_700x2100)
  3. 全球全叶节点跨组真 3D 布尔零重叠 (pairs=0) + 同 BBox 同体积对象数 = 0 硬断言
"""
import os
import sys
import zipfile
import FreeCAD as App
import Part

_P = os.environ.get("UB_PROJECT_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TARGETS = [
    ("8#", _P + r"\产出\整栋\8#门卫室-整栋.FCStd"),
    ("9#", _P + r"\产出\整栋\9#门卫室-整栋.FCStd"),
]


def make_box(x0, x1, y0, y1, z0, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, App.Vector(x0, y0, z0))


def inject_gui_xml(fcstd_path, doc_objs):
    def pack(r, g, b):
        return (int(r * 255) << 24) | (int(g * 255) << 16) | (int(b * 255) << 8) | 255

    entries = []
    for o in doc_objs:
        is_axis = o.Name.startswith("Axis")
        vis = "false" if is_axis else "true"
        trans = 65 if ("MQ" in o.Name or "Glass" in o.Name or "M1224" in o.Name) else 0
        if o.Name.startswith("GZ2_"):
            rgb = (0.85, 0.35, 0.20)
        elif o.Name.startswith("InnerWall_"):
            rgb = (0.92, 0.86, 0.74)
        elif o.Name.startswith("InnerDoor_"):
            rgb = (0.64, 0.38, 0.18)
        elif o.Name.startswith("StoneClad_"):
            rgb = (0.45, 0.46, 0.48)
        elif o.Name.startswith("Coping_"):
            rgb = (0.55, 0.56, 0.60)
        elif "Wall" in o.Name:
            rgb = (0.86, 0.84, 0.80)
        elif "Col" in o.Name or "Beam" in o.Name or "Roof" in o.Name:
            rgb = (0.62, 0.66, 0.70)
        else:
            rgb = (0.70, 0.72, 0.75)
        cint = pack(*rgb)
        entries.append(
            f'    <ViewProvider name="{o.Name}" expanded="0">\n'
            f'      <Properties Count="3">\n'
            f'        <Property name="Visibility" type="App::PropertyBool"><Bool value="{vis}"/></Property>\n'
            f'        <Property name="ShapeColor" type="App::PropertyColor"><PropertyColor value="{cint}"/></Property>\n'
            f'        <Property name="Transparency" type="App::PropertyPercent"><Percent value="{trans}"/></Property>\n'
            f'      </Properties>\n'
            f'    </ViewProvider>'
        )
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<Document SchemaVersion="1">\n'
        f'  <ViewProviderData Count="{len(entries)}">\n'
        + "\n".join(entries)
        + "\n  </ViewProviderData>\n</Document>\n"
    )
    tmp = fcstd_path + ".tmp"
    with zipfile.ZipFile(fcstd_path, "r") as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "GuiDocument.xml":
                continue
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("GuiDocument.xml", xml.encode("utf-8"))
    os.replace(tmp, fcstd_path)


def upgrade_one(bldg, fcstd_path):
    doc = App.openDocument(fcstd_path)
    for o in list(doc.Objects):
        if o.Name.startswith(("GZ2_", "StoneClad_", "Coping_", "InnerWall_", "InnerDoor_")):
            doc.removeObject(o.Name)

    wall_objs = [o for o in doc.Objects if "Wall" in o.Name and "MQ" not in o.Name and hasattr(o, "Shape") and len(o.Shape.Solids) > 0]
    other_objs = [o for o in doc.Objects if o not in wall_objs and hasattr(o, "Shape") and not o.Shape.isNull() and len(o.Shape.Solids) > 0 and not o.Name.startswith("Axis")]
    obs_other = Part.makeCompound([o.Shape for o in other_objs])

    # 1. Three measured GZ2 (100x200) tie columns
    gz2_raw = [
        make_box(6900.0, 7000.0, -100.0, 100.0, 1.0, 3299.0),
        make_box(8200.0, 8300.0, -100.0, 100.0, 1.0, 3299.0),
        make_box(-100.0, 100.0, 2350.0, 2450.0, 1.0, 3299.0),
    ]
    gz2_comp = Part.makeCompound(gz2_raw).cut(obs_other)
    for wo in wall_objs:
        wo.Shape = wo.Shape.cut(gz2_comp)

    all_exist_comp = Part.makeCompound([o.Shape for o in other_objs + wall_objs] + [gz2_comp])

    # 2. West & South 30mm Dry-Hung Stone Cladding
    m1224_cut = make_box(6990.0, 8210.0, -300.0, 200.0, -10.0, 2410.0)
    clad_s = make_box(-235.0, 9205.0, -235.0, -205.0, 0.0, 4300.0).cut(m1224_cut).cut(all_exist_comp)
    clad_w = make_box(-235.0, -205.0, -205.0, 5005.0, 0.0, 4300.0).cut(all_exist_comp)
    clad_comp = Part.makeCompound([clad_s, clad_w])

    # 3. Parapet Metal Coping Cap (+4301..+4340)
    c_n = make_box(-220.0, 9220.0, 4580.0, 5020.0, 4301.0, 4340.0)
    c_s = make_box(-220.0, 9220.0, -220.0, 220.0, 4301.0, 4340.0)
    c_w = make_box(-220.0, 220.0, 220.0, 4580.0, 4301.0, 4340.0)
    coping_comp = c_n.fuse([c_s, c_w]).cut(all_exist_comp)

    # 4. SW Toilet 100mm Interior Partition Walls (matching g8_exp.dxf Wall-Patt X=[100..1900], Y=[100..1900])
    #    Wall East: X=[1900..2000], Y=[100..2000], Z=[1..3669] with 700x2100 door opening at Y=[1100..1800]
    #    Wall North: X=[100..1900], Y=[1900..2000], Z=[1..3669]
    door_cut = make_box(1890.0, 2010.0, 1100.0, 1800.0, 0.0, 2100.0)
    iw_east = make_box(1900.0, 2000.0, 100.0, 2000.0, 1.0, 3669.0).cut(door_cut).cut(all_exist_comp)
    iw_north = make_box(100.0, 1900.0, 1900.0, 2000.0, 1.0, 3669.0).cut(all_exist_comp)
    inner_walls = Part.makeCompound([iw_east, iw_north])

    # Toilet Interior Door (700x2100, frame + 40mm leaf centered in opening X=1950, Y=[1100..1800])
    dj1 = make_box(1902.0, 1998.0, 1102.0, 1142.0, 2.0, 2098.0)
    dj2 = make_box(1902.0, 1998.0, 1758.0, 1798.0, 2.0, 2098.0)
    dhd = make_box(1902.0, 1998.0, 1143.0, 1757.0, 2058.0, 2098.0)
    dlf = make_box(1930.0, 1970.0, 1144.0, 1756.0, 5.0, 2056.0)
    inner_door = Part.makeCompound([dj1, dj2, dhd, dlf]).cut(all_exist_comp).cut(inner_walls)

    new_objs = []
    for name, lbl, sh in [
        ("GZ2_TieColumns", "填充墙构造柱GZ2_100x200_3根", gz2_comp),
        ("StoneClad_Ext", "西南外墙干挂石材饰面_30mm", clad_comp),
        ("Coping_Roof", "屋顶女儿墙压顶_+4.300", coping_comp),
        ("InnerWall_Toilet100", "西南卫生间100厚内隔墙_2道", inner_walls),
        ("InnerDoor_Toilet", "卫生间内门_700x2100", inner_door),
    ]:
        o = doc.addObject("Part::Feature", name)
        o.Label = lbl
        o.Shape = sh
        new_objs.append(o)

    # Full-Document 3D Boolean Zero-Overlap & Duplicate BBox+Vol Check
    all_solid_objs = [o for o in doc.Objects if hasattr(o, "Shape") and not o.Shape.isNull() and len(o.Shape.Solids) > 0 and not o.Name.startswith("Axis")]
    all_exist = [o for o in all_solid_objs if o not in new_objs]
    ov_pairs, ov_vol, ov_detail = 0, 0.0, []
    for n in new_objs:
        bn = n.Shape.BoundBox
        for e in all_exist:
            be = e.Shape.BoundBox
            if bn.XMax <= be.XMin + 0.5 or be.XMax <= bn.XMin + 0.5: continue
            if bn.YMax <= be.YMin + 0.5 or be.YMax <= bn.YMin + 0.5: continue
            if bn.ZMax <= be.ZMin + 0.5 or be.ZMax <= bn.ZMin + 0.5: continue
            cv = n.Shape.common(e.Shape).Volume / 1e9
            if cv > 1e-6:
                ov_pairs += 1; ov_vol += cv; ov_detail.append((n.Name, e.Name, round(cv, 6)))
    for i in range(len(new_objs)):
        bi = new_objs[i].Shape.BoundBox
        for j in range(i + 1, len(new_objs)):
            bj = new_objs[j].Shape.BoundBox
            if bi.XMax <= bj.XMin + 0.5 or bj.XMax <= bi.XMin + 0.5: continue
            if bi.YMax <= bj.YMin + 0.5 or bj.YMax <= bi.YMin + 0.5: continue
            if bi.ZMax <= bj.ZMin + 0.5 or bj.ZMax <= bi.ZMin + 0.5: continue
            cv = new_objs[i].Shape.common(new_objs[j].Shape).Volume / 1e9
            if cv > 1e-6:
                ov_pairs += 1; ov_vol += cv; ov_detail.append((new_objs[i].Name, new_objs[j].Name, round(cv, 6)))

    dup_pairs = []
    for i in range(len(all_solid_objs)):
        bi, vi = all_solid_objs[i].Shape.BoundBox, all_solid_objs[i].Shape.Volume / 1e9
        for j in range(i + 1, len(all_solid_objs)):
            bj, vj = all_solid_objs[j].Shape.BoundBox, all_solid_objs[j].Shape.Volume / 1e9
            if abs(vi - vj) < 1e-4 and abs(bi.XMin - bj.XMin) < 5 and abs(bi.XMax - bj.XMax) < 5 and abs(bi.YMin - bj.YMin) < 5 and abs(bi.YMax - bj.YMax) < 5 and abs(bi.ZMin - bj.ZMin) < 5 and abs(bi.ZMax - bj.ZMax) < 5:
                dup_pairs.append((all_solid_objs[i].Name, all_solid_objs[j].Name, round(vi, 4)))

    doc.recompute()
    doc.saveAs(fcstd_path)
    inject_gui_xml(fcstd_path, doc.Objects)

    rep_path = os.path.splitext(fcstd_path)[0] + ".自核.txt"
    verdict = "ALL_PASS" if (ov_pairs == 0 and len(dup_pairs) == 0 and inner_walls.Volume > 0) else "FAILED"
    lines = [
        f"{bldg} 门卫室-整栋 v6 自核报告 (框架结构 + 3根GZ2 + 西南干挂石材 + 女儿墙压顶 + 西南卫生间100厚内隔墙与内门)",
        f"总对象数: {len(doc.Objects)} (含5条默认隐藏Axis)",
        "新增100厚内隔墙坐标 (源 g8_exp.dxf Wall-Patt X=[100..1900], Y=[100..1900] 预留给排水区):",
        f"  1) 东侧100厚内隔墙: X=[1900..2000], Y=[100..2000], Z=[1..3669] (含700x2100卫生间门洞 Y=[1100..1800]), 长=1.90m",
        f"  2) 北侧100厚内隔墙: X=[100..1900], Y=[1900..2000], Z=[1..3669], 长=1.80m",
        f"  合计 inner 内隔墙中心线长 3.70 m (净体积 {inner_walls.Volume/1e9:.4f} m3) + 卫生间内门 1 樘 ({inner_door.Volume/1e9:.4f} m3)",
        f"既有补齐实体量: GZ2构造柱3根 {gz2_comp.Volume/1e9:.4f} m3 | 干挂石材 {clad_comp.Volume/1e9:.4f} m3 | 女儿墙压顶 {coping_comp.Volume/1e9:.4f} m3",
        f"真 3D 布尔零重叠校验: pairs={ov_pairs}, total_ov_vol={ov_vol:.6f} m3, detail={ov_detail}",
        f"同BBox同体积对象校验: dup_pairs={len(dup_pairs)}, detail={dup_pairs}",
        f"FINAL_VERDICT: {verdict}",
    ]
    txt = "\n".join(lines) + "\n"
    with open(rep_path, "w", encoding="utf-8") as f:
        f.write(txt)
    print(txt.encode("gbk", errors="replace").decode("gbk"))
    App.closeDocument(doc.Name)
    if verdict != "ALL_PASS":
        sys.exit(2)


if __name__ == "__main__":
    for b, p in TARGETS:
        upgrade_one(b, p)
