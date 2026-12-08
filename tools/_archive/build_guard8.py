"""8#/9# 门卫室整栋 v4 (增量四: 全做法层 + GuiDocument.xml 可见性自动注入 + 标高闭合断言):
  骨架: 轴网(默认隐藏) + 独基(300/300) + 柱(4400) + 12 根框架梁(6 型) + 主屋面板(130) + 东挑檐(120@4.300) + 西女儿墙(500)
  做法层:
    - 屋面 (屋2 不上人平屋面, 7层, 总厚 210mm, 3.800->4.010, 距女儿墙顶 290mm >= 250mm)
    - 地面 (地3 门卫室地面, 100 C20垫层 + 找平20 + 结合20 + 地砖10 = 150mm, -150->0.000 闭合)
    - 室外 (散水600 + 排水明沟300 + 南门M1224台阶 + 东挑檐滴水线)
    - 墙身 (外墙饰面60mm 切M1224 + M1224门套 + MQ1/MQ2幕墙竖挺与横梁分格)
  可见性: 自动写入 GuiDocument.xml (Axis* Visibility=false, 其余全 true) 并做 XML 断言

运行:
  set G8_BLDG=8# & set G8_OUT=<FCStd路径> & set G8_LAYER_CSV=<做法表CSV> & set FREECAD_USER_HOME=<干净目录> & FreeCADCmd <ASCII脚本>
"""
import csv
import json
import os
import xml.etree.ElementTree as ET
import zipfile

import FreeCAD as App
import Part

AX_X = [0.0, 4500.0, 9000.0]
AX_Y = [0.0, 4800.0]
COL = 400.0
FOOT_BOT = -1200.0
STEP1_H = 300.0
STEP2_H = 300.0
COL_BOT = FOOT_BOT + STEP1_H + STEP2_H  # -600.0
Z_BASE = -150.0                         # 1F beam top / outdoor ground / pad bottom
Z_FLOOR = 0.0                           # interior +/-0.000
Z_ROOF = 3800.0                         # main roof slab top
Z_TOP = 4300.0                          # parapet / upturned beam / east canopy top
ROOF_MAIN_T = 130.0                     # CS001 note 3 default
ROOF_CANOPY_T = 120.0                   # CS001 explicit H=4.300, h=120mm
PAD_1F_T = 100.0                        # arch_spec 地3 C20 pad (-150..-50)
WALL_T = 200.0

DOOR_X0, DOOR_X1 = 7000.0, 8200.0
DOOR_Z0, DOOR_Z1 = Z_FLOOR, Z_FLOOR + 2400.0

PIERS = [
    (100.0, 100.0, 1800.0, 1100.0),
    (100.0, 4700.0, 1900.0, 1100.0),
    (4500.0, 100.0, 2000.0, 1200.0),
    (4500.0, 4700.0, 2000.0, 1200.0),
    (8900.0, 100.0, 1900.0, 1100.0),
    (8900.0, 4700.0, 1700.0, 1000.0),
]

BEAM_SPECS = [
    ("Beam1F_KL1_1", "KL1(1)", "1F", -100.0, -100.0, -550.0, 200.0, 5000.0, 400.0, "-0.150"),
    ("Beam1F_KL1_2", "KL1(1)", "1F", 4400.0, -100.0, -550.0, 200.0, 5000.0, 400.0, "-0.150"),
    ("Beam1F_KL1_3", "KL1(1)", "1F", 8900.0, -100.0, -550.0, 200.0, 5000.0, 400.0, "-0.150"),
    ("Beam1F_KL2_A", "KL2(2A)", "1F", -1800.0, -100.0, -550.0, 10900.0, 200.0, 400.0, "-0.150"),
    ("Beam1F_KL2_B", "KL2(2A)", "1F", -1800.0, 4700.0, -550.0, 10900.0, 200.0, 400.0, "-0.150"),
    ("Beam1F_L1_W", "L1(1)_1F", "1F", -1800.0, 100.0, -550.0, 200.0, 4600.0, 400.0, "-0.150"),
    ("BeamRF_WKL1_1", "WKL1(1)", "RF", -100.0, -100.0, 3400.0, 200.0, 5000.0, 400.0, "3.800"),
    ("BeamRF_WKL1_2", "WKL1(1)", "RF", 4400.0, -100.0, 3400.0, 200.0, 5000.0, 400.0, "3.800"),
    ("BeamRF_WKL3_3", "WKL3(1)", "RF", 8900.0, -100.0, 3600.0, 200.0, 5000.0, 700.0, "4.300(+0.500)"),
    ("BeamRF_WKL2_A", "WKL2(2A)", "RF", -100.0, -100.0, 3670.0, 11200.0, 200.0, 630.0, "4.300(+0.500)"),
    ("BeamRF_WKL2_B", "WKL2(2A)", "RF", -100.0, 4700.0, 3670.0, 11200.0, 200.0, 630.0, "4.300(+0.500)"),
    ("BeamRF_L1_E", "L1(1)_RF", "RF", 10900.0, 100.0, 3900.0, 200.0, 4600.0, 400.0, "4.300(+0.500)"),
]

# Roof build-up (屋2 不上人平屋面, 3800 -> 4010, total 210mm <= 500mm parapet)
ROOF_LAYERS = [
    ("RoofL1_WP", "Roof_WP1_3mm_PaintAndMembrane", 3.0, "measured", "屋2-2/3: 1.5涂料+1.5自粘卷材"),
    ("RoofL2_Prot1", "Roof_Prot1_20mm_DSM15", 20.0, "measured", "屋2-4: 20厚DSM15水泥砂浆保护层"),
    ("RoofL3_Slope", "Roof_Slope_50mm_FoamConc", 50.0, "assumed(min30_measured)", "屋2-5: 泡沫混凝土找坡最薄30(2%均值50)"),
    ("RoofL4_Level", "Roof_Level_20mm_Mortar", 20.0, "measured", "屋2-6: 20厚1:3水泥砂浆找平层"),
    ("RoofL5_WP2", "Roof_WP2_2mm_Membrane", 2.0, "measured(1.5mm)", "屋2-7: 1.5厚自粘卷材防水层"),
    ("RoofL6_Insul", "Roof_Insul_75mm_XPS", 75.0, "assumed", "屋2-8: XPS保温(节能x1.25,专篇缺取60x1.25)"),
    ("RoofL7_Prot2", "Roof_Prot2_40mm_C20Fine", 40.0, "measured", "屋2-9: 40厚C20细石混凝土配φ6.5@150"),
]

# 1F Floor finish above 100mm C20 pad (-50 -> 0.000, total 50mm; pad+finish = 150mm)
FLOOR_LAYERS = [
    ("FloorL1_Level", "Floor_Level_20mm_MoistAndMortar", 20.0, "measured", "地3-3/4: 1.5防潮涂料+20厚1:3找平"),
    ("FloorL2_Bond", "Floor_Bond_20mm_DryMortar", 20.0, "measured", "地3-5: 20厚1:2.5干硬性砂浆结合层"),
    ("FloorL3_Tile", "Floor_Tile_10mm_AntiSlipTile", 10.0, "measured", "地3-6: 8~10厚防滑地砖面层"),
]


def add_box(doc, name, label, x0, y0, z0, dx, dy, dz):
    b = Part.makeBox(dx, dy, dz, App.Vector(x0, y0, z0))
    o = doc.addObject("Part::Feature", name)
    o.Label = label
    o.Shape = b
    return o


def add_shape(doc, name, label, shape):
    o = doc.addObject("Part::Feature", name)
    o.Label = label
    o.Shape = shape
    return o


def cut_by_list(target_objs, cutters):
    cut_vol = 0.0
    for tg in target_objs:
        for ct in cutters:
            if tg is ct:
                continue
            inter = tg.Shape.common(ct.Shape)
            if inter.Volume > 1.0:
                cut_vol += inter.Volume / 1e9
                tg.Shape = tg.Shape.cut(ct.Shape)
    return cut_vol


def slice_objs_at_z(objs, z_val):
    segs = []
    for o in objs:
        wires = o.Shape.slice(App.Vector(0, 0, 1), z_val)
        for w in wires:
            for ed in w.Edges:
                pts = ed.discretize(2)
                segs.append({
                    "obj": o.Name,
                    "x1": round(pts[0].x, 3),
                    "y1": round(pts[0].y, 3),
                    "x2": round(pts[-1].x, 3),
                    "y2": round(pts[-1].y, 3),
                })
    return segs


def inject_gui_document(fcstd_path, obj_names):
    """Write standard GuiDocument.xml into FCStd ZIP: Axis* hidden, all others visible."""
    lines = [
        "<?xml version='1.0' encoding='utf-8'?>",
        "<!-- Generated by build_guard8.py v4 -->",
        '<Document SchemaVersion="1" HasExpansion="1">',
        "  <Expand />",
        f'  <ViewProviderData Count="{len(obj_names)}">',
    ]
    for name in obj_names:
        vis = "false" if name.startswith("Axis") else "true"
        transp = 65 if name.startswith("Curtain") and "Frame" not in name else 0
        lines.extend([
            f'    <ViewProvider name="{name}" expanded="0" treeRank="-1">',
            '      <Properties Count="6" TransientCount="0">',
            '        <Property name="DisplayMode" type="App::PropertyEnumeration" status="1">',
            '          <Integer value="0"/>',
            '        </Property>',
            '        <Property name="Selectable" type="App::PropertyBool" status="1">',
            '          <Bool value="true"/>',
            '        </Property>',
            '        <Property name="ShowInTree" type="App::PropertyBool" status="1">',
            '          <Bool value="true"/>',
            '        </Property>',
            '        <Property name="BoundingBox" type="App::PropertyBool" status="1">',
            '          <Bool value="false"/>',
            '        </Property>',
            '        <Property name="Transparency" type="App::PropertyPercent" status="1">',
            f'          <Integer value="{transp}"/>',
            '        </Property>',
            '        <Property name="Visibility" type="App::PropertyBool" status="1">',
            f'          <Bool value="{vis}"/>',
            '        </Property>',
            '      </Properties>',
            '    </ViewProvider>',
        ])
    lines.extend([
        "  </ViewProviderData>",
        '  <Camera settings="OrthographicCamera {&#10;  viewportMapping ADJUST_CAMERA&#10;  position 5000 -10000 8000&#10;  orientation 0.78 0.25 0.15 0.55&#10;  nearDistance 100&#10;  farDistance 100000&#10;  aspectRatio 1&#10;  focalDistance 15000&#10;  height 16000&#10;}"/>',
        "</Document>",
    ])
    gui_xml = "\n".join(lines).encode("utf-8")

    tmp_path = fcstd_path + ".tmp"
    with zipfile.ZipFile(fcstd_path, "r") as zin, zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "GuiDocument.xml":
                continue
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("GuiDocument.xml", gui_xml)
    os.replace(tmp_path, fcstd_path)

    # Hard assertion: verify GuiDocument.xml exists, all Axis* false, all non-Axis* true
    with zipfile.ZipFile(fcstd_path, "r") as zchk:
        assert "GuiDocument.xml" in zchk.namelist(), "GuiDocument.xml missing"
        root = ET.fromstring(zchk.read("GuiDocument.xml"))
        vps = root.findall(".//ViewProvider")
        assert len(vps) == len(obj_names), f"ViewProvider count mismatch: {len(vps)} vs {len(obj_names)}"
        vis_map = {}
        for vp in vps:
            nm = vp.attrib["name"]
            b = vp.find("./Properties/Property[@name='Visibility']/Bool")
            vis_map[nm] = b.attrib["value"] if b is not None else None
        for nm in obj_names:
            expected = "false" if nm.startswith("Axis") else "true"
            assert vis_map.get(nm) == expected, f"Visibility fail on {nm}: {vis_map.get(nm)} != {expected}"


def main():
    out = os.environ.get("G8_OUT", "")
    if not out:
        print("FATAL: set G8_OUT")
        return
    bldg = os.environ.get("G8_BLDG", "8#").strip() or "8#"
    bldg_tag = bldg.replace("#", "")
    slice_out = os.environ.get("G8_SLICE", "")
    beam_csv = os.environ.get("G8_BEAM_CSV", "")
    layer_csv = os.environ.get("G8_LAYER_CSV", "")

    doc = App.newDocument("guard" + bldg_tag + "_v4")
    layer_records = []

    # 1. Axes (5, hidden in GuiDocument.xml, excluded from all volume sums)
    for i, ax in enumerate(AX_X):
        add_box(doc, "AxisX" + str(i + 1), "AxisX" + str(i + 1), ax, -1500, 0, 40, 7800, 40)
    for j, ay in enumerate(AX_Y):
        add_box(doc, "AxisY" + str(j + 1), "AxisY" + str(j + 1), -1500, ay, 0, 12000, 40, 40)

    # 2. Footings & Columns (18)
    foots, cols = [], []
    for k, (cx, cy, w1, w2) in enumerate(PIERS, 1):
        foots.append(add_box(doc, "Foot" + str(k), "FootStep1_" + str(k),
                             cx - w1 / 2, cy - w1 / 2, FOOT_BOT, w1, w1, STEP1_H))
        foots.append(add_box(doc, "FootTop" + str(k), "FootStep2_" + str(k),
                             cx - w2 / 2, cy - w2 / 2, FOOT_BOT + STEP1_H, w2, w2, STEP2_H))
        cols.append(add_box(doc, "Col" + str(k), "Col_KZ1_" + str(k),
                            cx - COL / 2, cy - COL / 2, COL_BOT, COL, COL, Z_ROOF - COL_BOT))

    # 3. 12 Frame Beams (6 types)
    beams, beam_meta = [], []
    for name, btype, flr, x0, y0, z0, dx, dy, dz, enote in BEAM_SPECS:
        bo = add_box(doc, name, name + "_" + btype, x0, y0, z0, dx, dy, dz)
        gross_m3 = bo.Shape.Volume / 1e9
        beams.append(bo)
        beam_meta.append((bo, name, btype, flr, x0, y0, z0, dx, dy, dz, enote, gross_m3))
    cut_by_list(beams, cols)
    for i in range(len(beams)):
        for j in range(i + 1, len(beams)):
            inter = beams[j].Shape.common(beams[i].Shape)
            if inter.Volume > 1.0:
                beams[j].Shape = beams[j].Shape.cut(beams[i].Shape)

    # 4. Roof Structural Slabs & West Parapet
    roof_main = add_box(doc, "RoofSlab", "Roof_MainSlab_130",
                        -100.0, -100.0, Z_ROOF - ROOF_MAIN_T, 9200.0, 5200.0, ROOF_MAIN_T)
    roof_canopy = add_box(doc, "RoofCanopy", "Roof_EastCanopy_120_H4300",
                          9100.0, -100.0, Z_TOP - ROOF_CANOPY_T, 2000.0, 5200.0, ROOF_CANOPY_T)
    roofs = [roof_main, roof_canopy]
    cut_by_list(roofs, cols + beams)

    parapet_w = add_box(doc, "ParapetW", "Parapet_West_RC_500",
                        -100.0, 100.0, Z_ROOF, WALL_T, 4600.0, Z_TOP - Z_ROOF)
    cut_by_list([parapet_w], cols + beams + roofs)

    # 5. 1F Ground Pad (C20 100mm, -150..-50) & Finish Layers (-50..0.000)
    pad1f = add_box(doc, "FloorPad1F", "FloorPad_1F_C20_100_Di3",
                    -100.0, -100.0, Z_BASE, 9200.0, 5000.0, PAD_1F_T)
    cut_by_list([pad1f], cols + beams)
    layer_records.append(["floor", "FloorPad1F", "100厚C20配筋垫层(地3)", -150.0, -50.0, 100.0, "measured", round(pad1f.Shape.Volume / 1e9, 4), "arch_spec 地3"])

    # 6. Masonry Exterior Walls (cut by cols/beams/roofs/pad1f and M1224 door)
    hz = Z_ROOF - Z_BASE
    wall_s = add_box(doc, "WallS", "Wall_South_Masonry", -100.0, -100.0, Z_BASE, 9400.0, WALL_T, hz)
    wall_w = add_box(doc, "WallW", "Wall_West_Masonry", -100.0, 100.0, Z_BASE, WALL_T, 4800.0, hz)
    wall_e_stub = add_box(doc, "WallEStub", "Wall_EastStub_Masonry", 9100.0, 100.0, Z_BASE, WALL_T, 300.0, hz)
    walls = [wall_s, wall_w, wall_e_stub]
    cut_by_list(walls, cols + beams + roofs + [pad1f])

    v_walls_before_door = sum(w.Shape.Volume for w in walls) / 1e9
    door_box = Part.makeBox(DOOR_X1 - DOOR_X0, WALL_T + 200.0, DOOR_Z1 - DOOR_Z0,
                            App.Vector(DOOR_X0, -200.0, DOOR_Z0))
    wall_s.Shape = wall_s.Shape.cut(door_box)
    v_walls_after_door = sum(w.Shape.Volume for w in walls) / 1e9
    door_vol_expected = (DOOR_X1 - DOOR_X0) * WALL_T * (DOOR_Z1 - DOOR_Z0) / 1e9
    assert abs((v_walls_before_door - v_walls_after_door) - door_vol_expected) < 1e-6, "Assertion 5 fail"

    door_obj = add_box(doc, "DoorM1224", "Door_M1224_1200x2400",
                       DOOR_X0, -25.0, DOOR_Z0, DOOR_X1 - DOOR_X0, 50.0, DOOR_Z1 - DOOR_Z0)

    # 7. Glass Curtain Walls MQ1(North) & MQ2(East)
    curt_n = add_box(doc, "CurtainN", "Curtain_MQ1_North", -100.0, 4900.0, Z_BASE, 9400.0, 200.0, hz)
    curt_e = add_box(doc, "CurtainE", "Curtain_MQ2_East", 9100.0, 400.0, Z_BASE, 200.0, 4500.0, hz)
    curts = [curt_n, curt_e]

    # === 8. FINISH & ARCHITECTURAL LAYERS (016) ===
    # 8a. Roof 7 layers (屋2, net interior x=[100..8900] y=[100..4700], z=3800..4010)
    z_cur = Z_ROOF
    for nm, lbl, thk, src_tag, note in ROOF_LAYERS:
        o = add_box(doc, nm, lbl, 100.0, 100.0, z_cur, 8800.0, 4600.0, thk)
        layer_records.append(["roof", nm, lbl, z_cur, z_cur + thk, thk, src_tag, round(o.Shape.Volume / 1e9, 4), note])
        z_cur += thk
    roof_buildup_top = z_cur
    assert abs((roof_buildup_top - Z_ROOF) - 210.0) < 1e-6, "Roof thickness closure fail"
    assert Z_TOP - roof_buildup_top >= 250.0, "Roof parapet freeboard < 250mm"

    # 8b. 1F Floor 3 finish layers (地3, net interior x=[100..9100] y=[100..4900], cut by cols, z=-50..0.000)
    z_cur = Z_BASE + PAD_1F_T  # -50.0
    for nm, lbl, thk, src_tag, note in FLOOR_LAYERS:
        o = add_box(doc, nm, lbl, 100.0, 100.0, z_cur, 9000.0, 4800.0, thk)
        cut_by_list([o], cols + walls)
        layer_records.append(["floor", nm, lbl, z_cur, z_cur + thk, thk, src_tag, round(o.Shape.Volume / 1e9, 4), note])
        z_cur += thk
    assert abs(z_cur - Z_FLOOR) < 1e-6, f"Floor finish closure fail: {z_cur} != 0.0"

    # 8c. Outdoor: Apron (散水), Drainage Channel (明排水沟), M1224 Step (南门台阶), Canopy Drip Line (滴水线)
    # Apron: outer [-2400..9900]x[-1100..6100] minus building footprint [-100..9300]x[-100..5100]
    apron_outer = Part.makeBox(12300.0, 7200.0, 100.0, App.Vector(-2400.0, -1100.0, -250.0))
    bldg_foot = Part.makeBox(9400.0, 5200.0, 120.0, App.Vector(-100.0, -100.0, -260.0))
    apron_obj = add_shape(doc, "ExtApron", "Ext_Apron_600_100mm", apron_outer.cut(bldg_foot))
    layer_records.append(["outdoor", "ExtApron", "室外散水(实测外框-2400..9900x-1100..6100,厚100)", -250.0, -150.0, 100.0, "plan_measured/thk_assumed", round(apron_obj.Shape.Volume / 1e9, 4), "g8_exp A-Elev-Line"])

    # Drainage curb ring: [-2700..10200]x[-1400..6400] minus [-2400..9900]x[-1100..6100], 300mm wide
    drain_outer = Part.makeBox(12900.0, 7800.0, 100.0, App.Vector(-2700.0, -1400.0, -250.0))
    drain_inner = Part.makeBox(12300.0, 7200.0, 120.0, App.Vector(-2400.0, -1100.0, -260.0))
    drain_obj = add_shape(doc, "ExtDrain", "Ext_DrainChannel_300", drain_outer.cut(drain_inner))
    layer_records.append(["outdoor", "ExtDrain", "室外明排水沟(实测宽300)", -250.0, -150.0, 100.0, "plan_measured/thk_assumed", round(drain_obj.Shape.Volume / 1e9, 4), "g8_exp 排水沟标注"])

    # South door step: 1600x400x150 (-150..0.000) directly outside M1224
    step_obj = add_box(doc, "ExtStepM1224", "Ext_Step_M1224_1600x400x150", 6800.0, -500.0, -150.0, 1600.0, 400.0, 150.0)
    layer_records.append(["outdoor", "ExtStepM1224", "南门M1224一级台阶(1600x400x150)", -150.0, 0.0, 150.0, "assumed(z_measured)", round(step_obj.Shape.Volume / 1e9, 4), "衔接室外-0.150与室内±0.000"])

    # East canopy drip line: 3-sided 20x20mm strip inset 50mm under canopy bottom (z=4160..4180)
    drip_e = Part.makeBox(20.0, 5100.0, 20.0, App.Vector(11030.0, -50.0, 4160.0))
    drip_s = Part.makeBox(1930.0, 20.0, 20.0, App.Vector(9100.0, -50.0, 4160.0))
    drip_n = Part.makeBox(1930.0, 20.0, 20.0, App.Vector(9100.0, 5030.0, 4160.0))
    drip_obj = add_shape(doc, "ExtCanopyDrip", "Ext_CanopyDripLine_20x20", drip_e.fuse([drip_s, drip_n]))
    layer_records.append(["outdoor", "ExtCanopyDrip", "东挑檐底面三侧滴水线(20x20)", 4160.0, 4180.0, 20.0, "assumed", round(drip_obj.Shape.Volume / 1e9, 4), "arch_spec 飘板/雨篷底作滴水线"])

    # 8d. Wall Finish (60mm = 25mm plaster measured + 35mm cladding/insul assumed), exterior only, cut M1224
    fin_t = 60.0
    fin_s_box = Part.makeBox(9460.0, fin_t, Z_TOP - Z_BASE, App.Vector(-160.0, -100.0 - fin_t, Z_BASE)).cut(door_box)
    fin_w_box = Part.makeBox(fin_t, 5000.0, Z_TOP - Z_BASE, App.Vector(-100.0 - fin_t, -100.0, Z_BASE))
    fin_e_box = Part.makeBox(fin_t, 500.0, Z_ROOF - Z_BASE, App.Vector(9300.0, -100.0, Z_BASE))
    fin_obj = add_shape(doc, "WallFinishExt", "Wall_ExtFinish_60mm", fin_s_box.fuse([fin_w_box, fin_e_box]))
    layer_records.append(["wall", "WallFinishExt", "外墙饰面层(25抹灰实测+35饰面/保温推算=60,切M1224)", -150.0, 4300.0, 60.0, "25_measured+35_assumed", round(fin_obj.Shape.Volume / 1e9, 4), "arch_spec 外1/外2+深灰色石材"])

    # 8e. M1224 Door Frame/Casing (60mm frame width, 260mm depth covering wall+finish)
    df_l = Part.makeBox(60.0, 260.0, 2400.0, App.Vector(DOOR_X0, -160.0, DOOR_Z0))
    df_r = Part.makeBox(60.0, 260.0, 2400.0, App.Vector(DOOR_X1 - 60.0, -160.0, DOOR_Z0))
    df_t = Part.makeBox(DOOR_X1 - DOOR_X0 - 120.0, 260.0, 60.0, App.Vector(DOOR_X0 + 60.0, -160.0, DOOR_Z1 - 60.0))
    df_obj = add_shape(doc, "DoorFrameM1224", "Door_FrameCasing_M1224", df_l.fuse([df_r, df_t]))
    layer_records.append(["wall", "DoorFrameM1224", "M1224门套门框(框宽60x深260)", 0.0, 2400.0, 60.0, "assumed(opening_measured)", round(df_obj.Shape.Volume / 1e9, 4), "贴合M1224实测洞口"])

    # 8f. MQ1 (North, 9400mm -> 8 bays x 1175mm) & MQ2 (East, 4500mm -> 4 bays x 1125mm) Mullions & Transoms
    # Width 50mm measured from g8_exp elev V[A-Elev-Line], depth 150mm assumed, z=-150..3800
    mq_parts = []
    # MQ1 vertical mullions (9 posts)
    for i in range(9):
        mx = -100.0 + i * (9350.0 / 8.0)
        mq_parts.append(Part.makeBox(50.0, 150.0, hz, App.Vector(mx, 4925.0, Z_BASE)))
    # MQ1 horizontal transoms (z=-150, 2400, 3750)
    for tz in (Z_BASE, 2400.0, Z_ROOF - 50.0):
        mq_parts.append(Part.makeBox(9400.0, 150.0, 50.0, App.Vector(-100.0, 4925.0, tz)))
    # MQ2 vertical mullions (5 posts)
    for j in range(5):
        my = 400.0 + j * (4450.0 / 4.0)
        mq_parts.append(Part.makeBox(150.0, 50.0, hz, App.Vector(9125.0, my, Z_BASE)))
    # MQ2 horizontal transoms
    for tz in (Z_BASE, 2400.0, Z_ROOF - 50.0):
        mq_parts.append(Part.makeBox(150.0, 4500.0, 50.0, App.Vector(9125.0, 400.0, tz)))
    mq_frame = add_shape(doc, "CurtainFrameMQ", "Curtain_MQ1_MQ2_Mullions_50x150", mq_parts[0].fuse(mq_parts[1:]))
    layer_records.append(["wall", "CurtainFrameMQ", "MQ1(8格x1175)/MQ2(4格x1125)幕墙竖挺横梁(50x150)", -150.0, 3800.0, 50.0, "w50_measured/d150_assumed", round(mq_frame.Shape.Volume / 1e9, 4), "g8_exp立面实测框宽50"])

    # === 9. HARD ASSERTIONS ===
    # Structural zero-overlap assertion
    struct_objs = foots + cols + beams + roofs + [parapet_w]
    max_ov = 0.0
    for i in range(len(struct_objs)):
        for j in range(i + 1, len(struct_objs)):
            ov = struct_objs[i].Shape.common(struct_objs[j].Shape).Volume / 1e9
            if ov > max_ov:
                max_ov = ov
    assert max_ov < 1e-6, "Structural overlap detected: " + str(max_ov)

    # Clear height non-intrusion assertion: interior clear box (x=[300..8700], y=[300..4500], z=[0.0..3400.0])
    clear_box = Part.makeBox(8400.0, 4200.0, 3400.0, App.Vector(300.0, 300.0, 0.0))
    for o in doc.Objects:
        if o.Name.startswith("Axis"):
            continue
        iv = o.Shape.common(clear_box).Volume / 1e9
        assert iv < 1e-6, f"Clear height intrusion by {o.Name}: {iv} m3"

    doc.recompute()
    doc.saveAs(out)

    # Inject GuiDocument.xml & run visibility assertion
    obj_names = [o.Name for o in doc.Objects]
    inject_gui_document(out, obj_names)

    if beam_csv:
        with open(beam_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["name", "type", "floor", "x0", "y0", "z0", "dx", "dy", "dz",
                        "elev_note", "gross_m3", "net_m3"])
            for bo, name, btype, flr, x0, y0, z0, dx, dy, dz, enote, gm3 in beam_meta:
                w.writerow([name, btype, flr, x0, y0, z0, dx, dy, dz, enote,
                            round(gm3, 4), round(bo.Shape.Volume / 1e9, 4)])

    if layer_csv:
        with open(layer_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["category", "obj_name", "description", "z_bot_mm", "z_top_mm",
                        "thick_mm", "basis", "vol_m3", "source_note"])
            for r in layer_records:
                w.writerow(r)

    if slice_out:
        sdata = {
            "z1200_arch": slice_objs_at_z(cols + walls + curts, 1200.0),
            "z1200_door": slice_objs_at_z([door_obj], 1200.0),
            "zm350_beam1f": slice_objs_at_z([b for b in beams if b.Name.startswith("Beam1F")], -350.0),
            "z3750_beamrf": slice_objs_at_z([b for b in beams if b.Name.startswith("BeamRF")], 3750.0),
            "z4050_beamrf_up": slice_objs_at_z([b for b in beams if b.Name.startswith("BeamRF")], 4050.0),
        }
        with open(slice_out, "w", encoding="utf-8") as f:
            json.dump(sdata, f, ensure_ascii=False, indent=2)

    def vsum(prefix):
        return round(sum(o.Shape.Volume for o in doc.Objects if o.Name.startswith(prefix)) / 1e9, 4)

    v_struct = round(sum(o.Shape.Volume for o in struct_objs) / 1e9, 4)
    n_axis = sum(1 for o in doc.Objects if o.Name.startswith("Axis"))
    n_vis = len(doc.Objects) - n_axis
    print(
        "OK", bldg, "v4 total_objs", len(doc.Objects),
        "visible", n_vis, "axis_hidden", n_axis,
        "struct_c30", v_struct,
        "roof_top", roof_buildup_top,
        "floor_top", 0.0,
        "max_struct_ov", round(max_ov, 8),
        "gui_xml_verified", True,
    )


main()
