# -*- coding: utf-8 -*-
"""
ifc_compiler.py — 声明式 JSON 规格书 → 标准 IFC4 编译器（IfcOpenShell 纯 Python 无头直出）
用法:
  python ifc_compiler.py --spec data/ub3s-spec.json --out <out.ifc> --qa-dir <qa_png_dir>
特点:
  1. 编译前强制跑 spatial_core.run_spatial_probe()，存在任何空间红线 FAIL 直接退出非零拒绝发包；
  2. 原生 IFC4 语义 (IfcFooting/IfcColumn/IfcBeam/IfcSlab/IfcWall/IfcOpeningElement/IfcDoor/IfcWindow)；
  3. 原生 IfcOpeningElement + IfcRelVoidsElement 真开洞，零 OCCT 布尔崩溃、不怕中文路径、不碰 GUI；
  4. 同步产出 4 张 matplotlib 自检 PNG + .自核.txt。
"""
import argparse
import math
import os
import sys
import uuid

import ifcopenshell
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.polygon import orient

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import spatial_core as sc
import finish_core as fc


def new_guid() -> str:
    return ifcopenshell.guid.compress(uuid.uuid4().hex)


def create_ifc_base(project_name: str, building_name: str):
    f = ifcopenshell.file(schema="IFC4")
    # OwnerHistory optional in IFC4; set SI millimeter units cleanly!
    dim_exp = f.createIfcDimensionalExponents(0, 0, 0, 0, 0, 0, 0)
    u_len = f.createIfcSIUnit(None, "LENGTHUNIT", "MILLI", "METRE")
    u_area = f.createIfcSIUnit(None, "AREAUNIT", None, "SQUARE_METRE")
    u_vol = f.createIfcSIUnit(None, "VOLUMEUNIT", None, "CUBIC_METRE")
    u_ang = f.createIfcSIUnit(None, "PLANEANGLEUNIT", None, "RADIAN")
    unit_ass = f.createIfcUnitAssignment([u_len, u_area, u_vol, u_ang])

    origin = f.createIfcCartesianPoint((0.0, 0.0, 0.0))
    dir_z = f.createIfcDirection((0.0, 0.0, 1.0))
    dir_x = f.createIfcDirection((1.0, 0.0, 0.0))
    wcs = f.createIfcAxis2Placement3D(origin, dir_z, dir_x)
    ctx = f.createIfcGeometricRepresentationContext(None, "Model", 3, 1.0e-5, wcs, None)
    body_ctx = f.createIfcGeometricRepresentationSubContext("Body", "Model", None, None, None, None, ctx, None, "MODEL_VIEW", None)

    proj = f.createIfcProject(new_guid(), None, project_name, None, None, None, None, [ctx], unit_ass)
    site_pl = f.createIfcLocalPlacement(None, wcs)
    site = f.createIfcSite(new_guid(), None, "Site", None, None, site_pl, None, None, "ELEMENT", None, None, None, None, None)
    bldg_pl = f.createIfcLocalPlacement(site_pl, wcs)
    bldg = f.createIfcBuilding(new_guid(), None, building_name, None, None, bldg_pl, None, None, "ELEMENT", None, None, None)

    f.createIfcRelAggregates(new_guid(), None, "ProjToSite", None, proj, [site])
    f.createIfcRelAggregates(new_guid(), None, "SiteToBldg", None, site, [bldg])

    # Create 3 standard storeys: Foundation, 1F, Roof
    storeys = {}
    st_list = []
    for key, nm, elev in [("FOUND", "01_基础层", -550.0), ("1F", "02_首层", 0.0), ("RF", "03_屋面层", 3000.0)]:
        sp = f.createIfcLocalPlacement(bldg_pl, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, elev)), dir_z, dir_x))
        st = f.createIfcBuildingStorey(new_guid(), None, nm, None, None, sp, None, None, "ELEMENT", elev)
        storeys[key] = (st, sp, elev)
        st_list.append(st)
    f.createIfcRelAggregates(new_guid(), None, "BldgToStoreys", None, bldg, st_list)

    return f, body_ctx, bldg_pl, storeys


def make_style(f, name: str, rgb, transparency: float = 0.0):
    col = f.createIfcColourRgb(None, float(rgb[0]), float(rgb[1]), float(rgb[2]))
    # IFC4 standard: opaque materials leave Transparency unset (None/$);
    # FreeCAD 1.1.4 NativeIFC misinterprets explicit 0.0 as alpha=0 -> 100% transparent wireframe!
    tr = None if transparency <= 0.0 else float(transparency)
    shading = f.createIfcSurfaceStyleShading(col, tr)
    return f.createIfcSurfaceStyle(name, "BOTH", [shading])


def make_extruded_items(f, poly, z0: float, z1: float, style=None):
    """Create IFC4 IfcExtrudedAreaSolid list from a Shapely Polygon/MultiPolygon (supports holes cleanly!)."""
    dz = z1 - z0
    if poly is None or poly.is_empty or dz <= 0.5:
        return []
    polys = list(poly.geoms) if isinstance(poly, MultiPolygon) else ([poly] if isinstance(poly, Polygon) else [])
    dir_z = f.createIfcDirection((0.0, 0.0, 1.0))
    dir_x = f.createIfcDirection((1.0, 0.0, 0.0))
    pos = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, float(z0))), dir_z, dir_x)
    items = []
    for p in polys:
        if p.area < 10.0:
            continue
        p = orient(p, sign=1.0)
        ext_pts = [(float(x), float(y)) for x, y in list(p.exterior.coords)[:-1]]
        if len(ext_pts) < 3:
            continue
        outer_curve = f.createIfcPolyline([f.createIfcCartesianPoint(pt) for pt in ext_pts + [ext_pts[0]]])
        inners = []
        for hole in p.interiors:
            hpts = [(float(x), float(y)) for x, y in list(hole.coords)[:-1]]
            if len(hpts) >= 3:
                inners.append(f.createIfcPolyline([f.createIfcCartesianPoint(pt) for pt in hpts + [hpts[0]]]))
        if inners:
            prof = f.createIfcArbitraryProfileDefWithVoids("AREA", None, outer_curve, inners)
        else:
            prof = f.createIfcArbitraryClosedProfileDef("AREA", None, outer_curve)
        solid = f.createIfcExtrudedAreaSolid(prof, pos, dir_z, float(dz))
        if style is not None:
            f.createIfcStyledItem(solid, [style], None)
        items.append(solid)
    return items


def compile_spec_to_ifc(spec_path: str, out_ifc: str, qa_dir: str = None, report_path: str = None) -> int:
    spec = sc.load_spec(spec_path)
    resolved = sc.resolve_geometry(spec)
    probe = sc.run_spatial_probe(resolved)

    # Always generate QA plots so even FAILs are visually diagnosable!
    qa_files = []
    if qa_dir:
        prefix = os.path.splitext(os.path.basename(spec_path))[0].replace("-spec", "")
        qa_files = sc.render_qa_plots(resolved, probe, qa_dir, prefix=prefix)

    # Compile IFC4 (if PASS, or even on WARN-only)
    bldg_name = spec.get("meta", {}).get("building", "Building")
    proj_name = spec.get("meta", {}).get("project", "CivilTakeoff_IFC4")
    f, body_ctx, bldg_pl, storeys = create_ifc_base(proj_name, bldg_name)

    styles = {
        "foundation": make_style(f, "FoundationGrey", (0.64, 0.65, 0.62), 0.0),
        "cushion": make_style(f, "CushionLight", (0.78, 0.78, 0.75), 0.0),
        "structure": make_style(f, "ConcreteStruct", (0.48, 0.52, 0.56), 0.0),
        "pool": make_style(f, "PoolShearWall", (0.28, 0.48, 0.62), 0.0),
        "wall": make_style(f, "MasonryWall", (0.86, 0.82, 0.72), 0.0),
        "roof": make_style(f, "RoofWaterproof", (0.36, 0.54, 0.72), 0.0),
        "parapet": make_style(f, "ParapetCoping", (0.82, 0.60, 0.40), 0.0),
        "floor": make_style(f, "FloorChassis", (0.75, 0.73, 0.68), 0.0),
        "apron": make_style(f, "OutdoorApron", (0.68, 0.72, 0.58), 0.0),
        "door": make_style(f, "DoorWood", (0.72, 0.36, 0.18), 0.0),
        "window": make_style(f, "WindowGlass", (0.30, 0.72, 0.90), 0.55),
    }

    dir_z = f.createIfcDirection((0.0, 0.0, 1.0))
    dir_x = f.createIfcDirection((1.0, 0.0, 0.0))
    world_pl = f.createIfcLocalPlacement(bldg_pl, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)), dir_z, dir_x))

    contained = {"FOUND": [], "1F": [], "RF": []}
    counts = {}

    def add_element(ifc_cls: str, storey_key: str, elem_id: str, name: str, items: list, predefined=None):
        if not items:
            return None
        rep = f.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", items)
        pds = f.createIfcProductDefinitionShape(None, None, [rep])
        if ifc_cls == "IfcFooting":
            el = f.createIfcFooting(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, predefined or "PAD_FOOTING")
        elif ifc_cls == "IfcColumn":
            el = f.createIfcColumn(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, "COLUMN")
        elif ifc_cls == "IfcBeam":
            el = f.createIfcBeam(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, "BEAM")
        elif ifc_cls == "IfcSlab":
            el = f.createIfcSlab(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, predefined or "FLOOR")
        elif ifc_cls == "IfcWall":
            el = f.createIfcWall(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, predefined or "SOLIDWALL")
        elif ifc_cls == "IfcStair":
            el = f.createIfcStair(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, "STRAIGHT_RUN_STAIR")
        elif ifc_cls == "IfcCovering":
            el = f.createIfcCovering(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, predefined or "CLADDING")
        elif ifc_cls == "IfcCurtainWall":
            el = f.createIfcCurtainWall(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, "USERDEFINED")
        elif ifc_cls == "IfcMember":
            el = f.createIfcMember(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, predefined or "MULLION")
        else:
            el = f.createIfcBuildingElementProxy(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, None)
        contained[storey_key].append(el)
        counts[ifc_cls] = counts.get(ifc_cls, 0) + 1
        return el

    # 1. Foundations & Cushions
    for it in resolved["raft"]:
        add_element("IfcFooting", "FOUND", it["id"], f"筏板_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["foundation"]), "STRIP_FOOTING")
    for it in resolved["footings"]:
        items = []
        for st in it["steps"]:
            items.extend(make_extruded_items(f, st["poly"], st["z0"], st["z1"], styles["foundation"]))
        add_element("IfcFooting", "FOUND", it["id"], f"独基_{it['id']}", items, "PAD_FOOTING")
    for it in resolved["cushions"]:
        add_element("IfcFooting", "FOUND", it["id"], f"垫层_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["cushion"]), "USERDEFINED")

    # 2. Columns & Pool Shear Walls
    for it in resolved["columns"]:
        add_element("IfcColumn", "1F", it["id"], f"柱_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["structure"]))
    for it in resolved["pool_walls"]:
        add_element("IfcWall", "1F", it["id"], f"池墙_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["pool"]), "SHEAR")

    # 3. Beams & Slabs
    for it in resolved["beams"]:
        sk = "FOUND" if it["floor"] == "1F" else "RF"
        add_element("IfcBeam", sk, it["id"], f"梁_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["structure"]))
    for it in resolved["slabs"]:
        add_element("IfcSlab", "RF", it["id"], f"结构板_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["structure"]), "ROOF")

    # 4. Walls + Native IFC4 IfcOpeningElement Voids + IfcDoor / IfcWindow Fills!
    ifc_wall_by_id = {}
    for it in resolved["walls"]:
        is_glass = it.get("kind") == "glass"
        w_style = styles["window"] if is_glass else styles["wall"]
        w_cls = "IfcCurtainWall" if is_glass else "IfcWall"
        w_pd = "USERDEFINED" if is_glass else ("PARTITIONING" if it["kind"] == "inner" else "SOLIDWALL")
        w_el = add_element(w_cls, "1F", it["id"], f"墙_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], w_style), w_pd)
        if w_el:
            ifc_wall_by_id[it["id"]] = (w_el, it)

    for op in resolved["openings"]:
        host_pair = ifc_wall_by_id.get(op["wall_id"])
        if not host_pair:
            continue
        w_el, w_rec = host_pair
        # Create native IFC4 IfcOpeningElement cutting through host wall cleanly!
        void_poly = sc.rot_rect_poly(op["cx"], op["cy"], op["w"], w_rec["thk"] + 120.0, op["angle_deg"])
        void_items = make_extruded_items(f, void_poly, op["z0"], op["z1"], None)
        void_rep = f.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", void_items)
        void_pds = f.createIfcProductDefinitionShape(None, None, [void_rep])
        op_el = f.createIfcOpeningElement(new_guid(), None, f"洞口_{op['id']}", op["code"], None, world_pl, void_pds, op["id"], "OPENING")
        f.createIfcRelVoidsElement(new_guid(), None, f"Void_{op['id']}", None, w_el, op_el)
        counts["IfcOpeningElement"] = counts.get("IfcOpeningElement", 0) + 1

        # Fill opening with Door or Window entity
        is_door = "门" in op["type"]
        fill_thk = 50.0 if is_door else 36.0
        fill_poly = sc.rot_rect_poly(op["cx"], op["cy"], op["w"] - 10.0, fill_thk, op["angle_deg"])
        fill_items = make_extruded_items(f, fill_poly, op["z0"] + 2.0, op["z1"] - 2.0, styles["door"] if is_door else styles["window"])
        fill_rep = f.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", fill_items)
        fill_pds = f.createIfcProductDefinitionShape(None, None, [fill_rep])
        if is_door:
            f_el = f.createIfcDoor(new_guid(), None, f"{op['id']}_{op['code']}", op["code"], None, world_pl, fill_pds, op["id"], op["h"], op["w"], "DOOR", None, None)
            counts["IfcDoor"] = counts.get("IfcDoor", 0) + 1
        else:
            f_el = f.createIfcWindow(new_guid(), None, f"{op['id']}_{op['code']}", op["code"], None, world_pl, fill_pds, op["id"], op["h"], op["w"], "WINDOW", None, None)
            counts["IfcWindow"] = counts.get("IfcWindow", 0) + 1
        f.createIfcRelFillsElement(new_guid(), None, f"Fill_{op['id']}", None, op_el, f_el)
        contained["1F"].append(f_el)

    # 5. Wing-Footprint-Derived Elements (Roof, Parapet, Floor, Apron, Steps)
    for it in resolved["roof_buildups"]:
        add_element("IfcSlab", "RF", it["id"], f"屋面_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["roof"]), "ROOF")
    for it in resolved["parapets"]:
        add_element("IfcWall", "RF", it["id"], f"女儿墙_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["parapet"]), "PARAPET")
    for it in resolved["floors"]:
        add_element("IfcSlab", "1F", it["id"], f"底盘_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["floor"]), "BASESLAB")
    for it in resolved["aprons"]:
        add_element("IfcSlab", "1F", it["id"], f"散水_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["apron"]), "LANDING")
    for it in resolved["steps"]:
        add_element("IfcStair", "1F", it["id"], f"踏步_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["apron"]))

    # 5b. 构造层(054 第七节): 干挂石材外皮 / 幕墙明框龙骨 / 止水反坎 / 吊顶与地坪面层 / 挑檐收口
    fin = fc.build_finishes(spec)
    fin_read = fc.finish_readings(fin)
    for kind, items in fin.items():
        for it in items:
            if kind == "stone":
                st, sk, pd = styles["wall"], "1F", "CLADDING"
            elif kind == "mullion":
                st, sk, pd = styles["structure"], "1F", "MULLION"
            elif kind == "upstand":
                st, sk, pd = styles["wall"], "1F", "SOLIDWALL"
            elif kind in ("ceiling", "floor_finish"):
                st, sk, pd = styles["floor"], "1F", ("CEILING" if kind == "ceiling" else "FLOORING")
            else:
                st, sk, pd = styles["roof"], "RF", "ROOF"
            add_element(it["cls"], sk, it["id"], it["name"],
                        make_extruded_items(f, it["poly"], it["z0"], it["z1"], st), pd)

    # Bind spatial containment
    for key, elems in contained.items():
        if elems:
            f.createIfcRelContainedInSpatialStructure(new_guid(), None, f"Contain_{key}", None, elems, storeys[key][0])

    # Write IFC file (only if probe PASS)
    if probe["verdict"] == "PASS":
        os.makedirs(os.path.dirname(os.path.abspath(out_ifc)), exist_ok=True)
        f.write(out_ifc)

    # Write comprehensive audit report
    lines = [
        f"{bldg_name} 声明式 IFC4 编译与空间探针自核报告 (spatial_core + ifc_compiler)",
        f"规格真源: {os.path.basename(spec_path)} | IFC 输出: {os.path.basename(out_ifc)} | 探针判定: {probe['verdict']}",
        f"标高真源 (mm): {resolved['levels']}",
        "=== 翼区局部坐标系与派生外廓 (严禁 AABB) ===",
    ]
    for wid, fp in resolved["wing_footprints"].items():
        wf = resolved["wings"][fp["wing"]]
        b = fp["poly"].bounds
        lines.append(f"  {wid:14s}: origin={wf.origin}, rot={wf.rot_deg} deg, area={fp['poly'].area/1e6:.2f} m2, world_ext=[X:{b[0]:.0f}..{b[2]:.0f}, Y:{b[1]:.0f}..{b[3]:.0f}]")
    lines.extend([
        "=== 五项空间探针读数 (Spatial Probe) ===",
        f"  1) 门窗角度最大偏差: {probe['metrics']['max_opening_angle_diff_deg']} deg (<=0.1 PASS)",
        f"  2) 门窗中心最大偏心: {probe['metrics']['max_opening_offset_mm']} mm (<=5.0 PASS)",
        f"  3) 门窗中心相对DXF实测最大误差: {probe['metrics']['max_opening_ref_err_mm']} mm",
        f"  4) 碰撞对数 (clash_pairs): {probe['metrics']['clash_pairs']} (==0 PASS)",
        f"  5) 失败红线 (FAIL): {len(probe['fails'])} | 待图提示 (WARN): {len(probe['warns'])}",
    ])
    for fl in probe["fails"]:
        lines.append("    " + fl)
    for wn in probe["warns"]:
        lines.append("    " + wn)
    lines.append("=== Shapely 2.5D 精确算量汇总 (与 IFC 单一真源同出) ===")
    for k, v in probe["takeoff"].items():
        lines.append(f"  {k:20s}: {v}")
    lines.append("=== 构造层派生读数 (054 第七节) ===")
    for k, v in fin_read.items():
        lines.append(f"  {k:20s}: {v}")
    lines.append("=== IFC4 实体统计 ===")
    lines.append("  " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) + f" | TOTAL={sum(counts.values())}")
    if qa_files:
        lines.append("=== 自动出图自检 PNG ===")
        for qf in qa_files:
            lines.append("  " + os.path.basename(qf))
    lines.append(f"FINAL_VERDICT: {'ALL_PASS' if probe['verdict'] == 'PASS' else 'FAILED'}")

    txt = "\n".join(lines) + "\n"
    if report_path:
        with open(report_path, "w", encoding="utf-8") as rf:
            rf.write(txt)
    print(txt)
    return 0 if probe["verdict"] == "PASS" else 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, help="Path to declarative *-spec.json")
    ap.add_argument("--out", required=True, help="Output .ifc file path")
    ap.add_argument("--qa-dir", default=None, help="Directory for matplotlib QA PNGs")
    ap.add_argument("--report", default=None, help="Output .自核.txt report path")
    args = ap.parse_args()
    rep = args.report or (os.path.splitext(args.out)[0] + ".自核.txt")
    sys.exit(compile_spec_to_ifc(args.spec, args.out, args.qa_dir, rep))


if __name__ == "__main__":
    main()
