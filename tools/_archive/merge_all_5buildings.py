# -*- coding: utf-8 -*-
"""
口四 · 五栋合一总装脚本 (merge_all_5buildings.py):
将已逐栋通过真 3D 布尔零重叠验收的五栋整栋模型合装进单文件:
  产出/整栋/全厂五栋合一.FCStd
按楼栋建立 5 个顶层 Group (1#厂房 / 2#综合楼 / 3#门卫室及设备用房 / 8#门卫室 / 9#门卫室),
采用清晰无碰撞展位排布 (不重叠、不混算), 注入统一 GuiDocument.xml (Axis 隐藏, 全部构件可见).
"""
import os
import re
import zipfile
import FreeCAD as App
import Part

_P = os.environ.get("UB_PROJECT_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BUILDINGS = [
    ("Bldg1S", "1#厂房", _P + r"\产出\整栋\1#厂房-整栋.FCStd", (0.0, 0.0, 0.0)),
    ("Bldg2S", "2#综合楼", _P + r"\产出\整栋\2#综合楼-整栋.FCStd", (115000.0, 0.0, 0.0)),
    ("Bldg3S", "3#门卫室及设备用房", _P + r"\产出\整栋\3#门卫室及设备用房-整栋.FCStd", (115000.0, 42000.0, 0.0)),
    ("Bldg8S", "8#门卫室", _P + r"\产出\整栋\8#门卫室-整栋.FCStd", (115000.0, 72000.0, 0.0)),
    ("Bldg9S", "9#门卫室", _P + r"\产出\整栋\9#门卫室-整栋.FCStd", (135000.0, 72000.0, 0.0)),
]

OUT_FCSTD = _P + r"\产出\整栋\全厂五栋合一.FCStd"
OUT_REPORT = _P + r"\产出\整栋\全厂五栋合一.自核.txt"


def inject_gui_xml(fcstd_path, doc_objs):
    def pack(r, g, b):
        return (int(r * 255) << 24) | (int(g * 255) << 16) | (int(b * 255) << 8) | 255

    entries = []
    for o in doc_objs:
        if o.TypeId == "App::DocumentObjectGroup":
            entries.append(
                f'    <ViewProvider name="{o.Name}" expanded="1">\n'
                f'      <Properties Count="1">\n'
                f'        <Property name="Visibility" type="App::PropertyBool"><Bool value="true"/></Property>\n'
                f'      </Properties>\n'
                f'    </ViewProvider>'
            )
            continue
        is_axis = ("Axis" in o.Name)
        vis = "false" if is_axis else "true"
        trans = 70 if any(k in o.Name for k in ("Openings", "WP_", "RB_", "MQ", "Glass")) else 0
        if "Stair" in o.Name:
            rgb = (0.85, 0.52, 0.20)
        elif "CL_" in o.Name or "GZ2_" in o.Name:
            rgb = (0.85, 0.35, 0.18)
        elif "Pool" in o.Name or "GT_" in o.Name:
            rgb = (0.25, 0.65, 0.88)
        elif "Floor_" in o.Name or "Apron" in o.Name or "Found_" in o.Name:
            rgb = (0.68, 0.68, 0.65)
        elif "Wall" in o.Name or "Part_" in o.Name:
            rgb = (0.86, 0.84, 0.80)
        elif "GZ_" in o.Name or "GL_" in o.Name:
            rgb = (0.22, 0.50, 0.80)
        else:
            rgb = (0.72, 0.74, 0.76)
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


def main():
    master = App.newDocument("All5Buildings")
    summary = []
    bldg_bbs = []

    for pfx, label, path, (dx, dy, dz) in BUILDINGS:
        src = App.openDocument(path)
        grp = master.addObject("App::DocumentObjectGroup", pfx)
        grp.Label = label
        cnt = 0
        xs, ys, zs = [], [], []
        for o in src.Objects:
            if o.TypeId == "App::DocumentObjectGroup":
                continue
            if not hasattr(o, "Shape") or o.Shape.isNull():
                continue
            sh = o.Shape.copy()
            sh.translate(App.Vector(dx, dy, dz))
            safe_name = re.sub(r"[^A-Za-z0-9_]", "_", f"{pfx}_{o.Name}")
            no = master.addObject("Part::Feature", safe_name)
            no.Label = f"{label}_{o.Label}"
            no.Shape = sh
            grp.addObject(no)
            cnt += 1
            if "Axis" not in o.Name:
                bb = sh.BoundBox
                xs.extend([bb.XMin, bb.XMax])
                ys.extend([bb.YMin, bb.YMax])
                zs.extend([bb.ZMin, bb.ZMax])
        b_bb = (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))
        bldg_bbs.append((label, b_bb))
        summary.append(f"  {label:12s}: {cnt:3d} 叶对象 | 展位偏移=({dx:.0f},{dy:.0f},{dz:.0f}) | BBox X[{b_bb[0]:.0f},{b_bb[1]:.0f}] Y[{b_bb[2]:.0f},{b_bb[3]:.0f}] Z[{b_bb[4]:.0f},{b_bb[5]:.0f}]")
        App.closeDocument(src.Name)

    # Verify pairwise building bounding-box separation (strictly non-overlapping in master site layout!)
    cross_ov = []
    for i in range(len(bldg_bbs)):
        l1, b1 = bldg_bbs[i]
        for j in range(i + 1, len(bldg_bbs)):
            l2, b2 = bldg_bbs[j]
            if b1[1] > b2[0] and b2[1] > b1[0] and b1[3] > b2[2] and b2[3] > b1[2]:
                cross_ov.append((l1, l2))

    master.recompute()
    master.saveAs(OUT_FCSTD)
    inject_gui_xml(OUT_FCSTD, master.Objects)

    verdict = "ALL_PASS" if len(cross_ov) == 0 else "FAILED"
    lines = [
        "全厂五栋合一总装自核报告 (merge_all_5buildings.py)",
        f"输出文件: {OUT_FCSTD} | 总对象数: {len(master.Objects)} (含5个楼栋顶层Group; 严禁累加Group容器体积)",
        "=== 五栋清单与无碰撞展位 ===",
        *summary,
        f"楼栋间包围盒交叉数: {len(cross_ov)} {cross_ov}",
        f"FINAL_VERDICT: {verdict}",
    ]
    txt = "\n".join(lines) + "\n"
    with open(OUT_REPORT, "w", encoding="utf-8") as f:
        f.write(txt)
    print(txt.encode("gbk", errors="replace").decode("gbk"))
    App.closeDocument(master.Name)


if __name__ == "__main__":
    main()
