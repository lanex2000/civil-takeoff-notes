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


def create_ifc_base(project_name: str, building_name: str, storey_levels=None):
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

    # 楼层树一律由 spec["levels"] 派生(2026-12-08 令), 不再写死 FOUND/1F/RF 三键:
    # 2# 要 1F~RF2 七层; 写死三层会让 RF2 的梁被塞进 RF, 楼层语义整层失真
    storeys = {}
    st_list = []
    for key, elev in (storey_levels or []):
        elev = float(elev)
        sp = f.createIfcLocalPlacement(bldg_pl, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, elev)), dir_z, dir_x))
        st = f.createIfcBuildingStorey(new_guid(), None, key, None, None, sp, None, None, "ELEMENT", elev)
        storeys[key] = (st, sp, elev)
        st_list.append(st)
    if st_list:
        f.createIfcRelAggregates(new_guid(), None, "BldgToStoreys", None, bldg, st_list)

    return f, body_ctx, bldg_pl, storeys


def make_style(f, name: str, rgb, transparency: float = 0.0):
    col = f.createIfcColourRgb(None, float(rgb[0]), float(rgb[1]), float(rgb[2]))
    # IFC4 standard: opaque materials leave Transparency unset (None/$);
    # FreeCAD 1.1.4 NativeIFC misinterprets explicit 0.0 as alpha=0 -> 100% transparent wireframe!
    tr = None if transparency <= 0.0 else float(transparency)
    shading = f.createIfcSurfaceStyleShading(col, tr)
    return f.createIfcSurfaceStyle(name, "BOTH", [shading])


def _solid_volume(item) -> float:
    """从 IfcExtrudedAreaSolid 自身反算体积(轮廓多边形面积 × 挤出高), 不另算一套几何"""
    prof = item.SweptArea
    # 圆柱桩(IfcCircleProfileDef)没有 OuterCurve, 按 pi*r^2 反算, 别硬套多边形分支
    if prof.is_a("IfcCircleProfileDef"):
        return math.pi * float(prof.Radius) ** 2 * float(item.Depth) / 1e9
    ext = [(float(p.Coordinates[0]), float(p.Coordinates[1])) for p in prof.OuterCurve.Points]
    holes = []
    if prof.is_a("IfcArbitraryProfileDefWithVoids"):
        for pl in prof.InnerCurves:
            holes.append([(float(p.Coordinates[0]), float(p.Coordinates[1])) for p in pl.Points])
    return Polygon(ext, holes).area * float(item.Depth) / 1e9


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


def make_cylinder_item(f, cx: float, cy: float, diameter_mm: float, z0: float, z1: float, style=None):
    """Create one IfcExtrudedAreaSolid with IfcCircleProfileDef (060 桩身).

    为什么不用 make_extruded_items: 多边形硬凑圆会把 D800 桩画成折线柱且截面积偏小,
    真圆轮廓既省顶点, IfcOpenShell/FreeCAD 也都认得出是圆柱
    """
    dz = z1 - z0
    if dz <= 0.5 or diameter_mm <= 0.0:
        return []
    dir_z = f.createIfcDirection((0.0, 0.0, 1.0))
    dir_x = f.createIfcDirection((1.0, 0.0, 0.0))
    pos = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, float(z0))), dir_z, dir_x)
    prof_pos = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((float(cx), float(cy))), None)
    prof = f.createIfcCircleProfileDef("AREA", None, prof_pos, float(diameter_mm) / 2.0)
    solid = f.createIfcExtrudedAreaSolid(prof, pos, dir_z, float(dz))
    if style is not None:
        f.createIfcStyledItem(solid, [style], None)
    return [solid]


def _items_volume(items) -> float:
    """逐件体积求和: 每件从其自身 SweptArea×Depth 反算(旧版用 id(solid) 登记, 有 GC 地址复用风险, 已废)"""
    return sum(_solid_volume(it) for it in items if it.is_a("IfcExtrudedAreaSolid"))


# 门窗族(2026-12-08 令): 四类样板几何按矩形拼装, 面数 ≈ 6 × 件数
# 判族: 门联窗 > 百叶 > 防火门 > 普门; 窗不进族, 保持单片玻璃
def opening_family(op):
    """判族: 先按门/窗分流 —— 窗不进族(返回 None 走单片默认); 门只在命中族名时返回, 否则 None
    默认回退『普门』会把普通窗归错, 故一律返回 None 交给调用方走原单片几何"""
    if op.get("type") == "窗" or op.get("type") is None:
        return None
    tag = (str(op.get("code", "")) + str(op.get("id", ""))).upper()
    if op.get("type") == "门联窗" or "MLC" in tag:
        return "门联窗"
    if "百叶" in tag or tag.startswith("BY"):
        return "百叶"
    if "FM" in tag or "防火" in str(op.get("code", "")):
        return "防火门"
    return None


def _bar_poly(cx, cy, ang, u0, u1, thk):
    """沿门宽方向取 u0..u1 一段, 宽取 |u1-u0|, 厚 thk, 绕门中心旋转 ang"""
    rad = math.radians(ang)
    c, s = math.cos(rad), math.sin(rad)
    um = (u0 + u1) / 2.0
    return sc.rot_rect_poly(cx + um * c, cy + um * s, abs(u1 - u0), thk, ang)


def make_fill_items(f, family, cx, cy, ang, w, h, z0, z1, style, door=True):
    """四类族几何; 面数上限靠件数控制: 普门/防火门/带窗门 <=3 件, 百叶 <=5 件, 门联窗 <=4 件"""
    thk = 46.0 if door else 36.0
    hw = w / 2.0
    out = []

    def add(poly, za, zb):
        out.extend(make_extruded_items(f, poly, za, zb, style))

    if family == "百叶":
        # 上槛 + 4 叶片: 可辨的横向百叶片阵列
        add(_bar_poly(cx, cy, ang, -hw, hw, thk), z1 - 60.0, z1)
        for i in range(4):
            za = z0 + 40.0 + i * (h - 120.0) / 4.0
            add(_bar_poly(cx, cy, ang, -hw, hw, thk), za, za + 60.0)
    elif family == "门联窗":
        # L 形高低: 左侧 0.6w 门扇到顶, 右侧 0.4w 上部 60% 高窗, 底部留空
        add(_bar_poly(cx, cy, ang, -hw, -hw + w * 0.6, thk), z0 + 2.0, z1 - 2.0)
        add(_bar_poly(cx, cy, ang, -hw + w * 0.6, hw, thk), z0 + h * 0.4, z1 - 2.0)
        add(_bar_poly(cx, cy, ang, -hw, hw, thk), z0, z0 + 60.0)
    elif family == "防火门":
        # 单扇全宽 + 上槛(与对开普门区分)
        add(_bar_poly(cx, cy, ang, -hw, hw, thk), z0 + 2.0, z1 - 80.0)
        add(_bar_poly(cx, cy, ang, -hw, hw, thk), z1 - 80.0, z1)
    elif family == "带窗门":
        # 下部门扇 70% 高 + 上部门头窗 30% 高
        add(_bar_poly(cx, cy, ang, -hw, hw, thk), z0 + 2.0, z0 + h * 0.7)
        add(_bar_poly(cx, cy, ang, -hw, hw, thk), z0 + h * 0.7 + 20.0, z1 - 2.0)
    elif family == "普门":
        # 对开双扇 + 上槛
        add(_bar_poly(cx, cy, ang, -hw, 0.0, thk), z0 + 2.0, z1 - 60.0)
        add(_bar_poly(cx, cy, ang, 0.0, hw, thk), z0 + 2.0, z1 - 60.0)
        add(_bar_poly(cx, cy, ang, -hw, hw, thk), z1 - 60.0, z1)
    else:
        # 窗族: 单玻一片, 保持旧口径
        add(_bar_poly(cx, cy, ang, -hw + 5.0, hw - 5.0, thk), z0 + 2.0, z1 - 2.0)
    return out


# 楼层键别名表(2026-12-08 修): 8#/9# 门卫室的历史 spec 用 roof_top, 2#/3# 用 rf_top;
# 取值只走这张表, 不许在各个调用点散写 if。别名全缺 => 调用方 fail-closed 报 [FAIL][STOREY]
LEVEL_ALIAS = {
    "f1_floor": ("f1_floor",),
    "l2": ("l2",),
    "l3": ("l3",),
    "l4": ("l4",),
    "l5": ("l5",),
    "rf_top": ("rf_top", "roof_top"),
    "stair_cap": ("stair_cap",),
    "raft_bot": ("raft_bot",),
    "foot_bot": ("foot_bot",),
}


def resolve_level(levels, key):
    """按别名表取标高; 别名一个都不在就返回 None, 由调用方按 fail-closed 处理"""
    for alias in LEVEL_ALIAS.get(key, (key,)):
        if alias in levels:
            return float(levels[alias])
    return None


# step3 样板表(2026-12-08 令): 只替换下列几件, 其余门窗保持原单片几何; 全量替换等样板过审另批
SAMPLE_FAMILY = {
    "OP001": "普门",      # M1522 对开双扇 + 上槛
    "OP005": "防火门",    # M1022 单扇全宽 + 上槛
    "OP002": "带窗门",    # M1522 下门扇 70% + 上门头窗
    "OP003": "百叶",      # M1522 上槛 + 4 叶片
    "OP008": "门联窗",    # MLC8038B 真门联窗: 左 0.6w 门扇到顶 + 右 0.4w 上窗
}


def compile_spec_to_ifc(spec_path: str, out_ifc: str, qa_dir: str = None, report_path: str = None) -> int:
    spec = sc.load_spec(spec_path)
    resolved = sc.resolve_geometry(spec)
    probe = sc.run_spatial_probe(resolved)

    # 三态判定口径(与 spatial_core 的契约, 2026-12-08): baseline_status 只认 ok|exempt|absent
    # 缺键一律按 absent, 不许默认 ok; 非法值比缺值更危险, 留痕后按 absent 处理并强制 FAIL
    baseline_status = probe.get("baseline_status", "absent")
    if baseline_status not in ("ok", "exempt", "absent"):
        probe["fails"].append(
            f"[FAIL][BASELINE_STATUS] 探针 baseline_status 非法值 {baseline_status!r}(只许 ok|exempt|absent)")
        baseline_status = "absent"
        probe["verdict"] = "FAIL"
    if baseline_status == "absent" and probe["verdict"] != "FAIL":
        # 契约: absent 必判 FAIL(既无台账又无豁免). 探针漏判时消费方兜底, 不让「没基准」冒充全绿
        probe["fails"].append("[FAIL][BASELINE_ABSENT] 无台账且无豁免(absent), 按契约必判 FAIL")
        probe["verdict"] = "FAIL"
    # Always generate QA plots so even FAILs are visually diagnosable!
    qa_files = []
    if qa_dir:
        prefix = os.path.splitext(os.path.basename(spec_path))[0].replace("-spec", "")
        qa_files = sc.render_qa_plots(resolved, probe, qa_dir, prefix=prefix)

    # Compile IFC4 (if PASS, or even on WARN-only)
    bldg_name = spec.get("meta", {}).get("building", "Building")
    proj_name = spec.get("meta", {}).get("project", "CivilTakeoff_IFC4")
    # 楼层表: 楼名->levels 键只在这里定, 标高只从 spec 取; 缺键即缺层(归层兜底报 FAIL)
    FLOOR_LEVEL_KEY = [("1F", "f1_floor"), ("2F", "l2"), ("3F", "l3"), ("4F", "l4"),
                       ("5F", "l5"), ("RF", "rf_top"), ("RF2", "stair_cap")]
    _lv = resolved["levels"]
    storey_levels = []
    for _fl, _key in FLOOR_LEVEL_KEY:
        _elev = resolve_level(_lv, _key)
        if _elev is not None:
            storey_levels.append((_fl, _elev))
    # 基础层只在 spec 真声明了基础标高时造, 2#/8#/9# 没有就不许出空层
    _base_elev = resolve_level(_lv, "raft_bot")
    if _base_elev is None:
        _base_elev = resolve_level(_lv, "foot_bot")
    if _base_elev is not None:
        storey_levels.append(("FOUND", _base_elev))
    storey_levels.sort(key=lambda kv: kv[1])
    f, body_ctx, bldg_pl, storeys = create_ifc_base(proj_name, bldg_name, storey_levels)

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

    # 材质按 class 绑(2026-12-08 令): 砼 C30 / 砌块 / Glass70 幕墙玻璃
    MAT_CONCRETE = f.createIfcMaterial("C30混凝土")
    MAT_MASONRY = f.createIfcMaterial("砌块")
    MAT_GLASS = f.createIfcMaterial("Glass70钢化玻璃")
    # IfcWall 默认砌块(女儿墙也走这条), 玻璃幕墙与池墙由调用点显式覆盖
    CLASS_MATERIAL = {"IfcFooting": MAT_CONCRETE, "IfcColumn": MAT_CONCRETE, "IfcBeam": MAT_CONCRETE,
                      "IfcSlab": MAT_CONCRETE, "IfcStair": MAT_CONCRETE, "IfcPile": MAT_CONCRETE,
                      "IfcWall": MAT_MASONRY,
                      "IfcDoor": MAT_MASONRY, "IfcWindow": MAT_GLASS}
    mat_counts = {}
    qto_pending = []
    sample_rows = []
    void_vol_by_wall = {}

    contained = {k: [] for k in storeys}
    counts = {}
    storey_fails = []
    _storey_asc = sorted(storeys.items(), key=lambda kv: kv[1][2])
    if not _storey_asc:
        storey_fails.append("[FAIL][STOREY] spec levels 认不到任何楼层键(LEVEL_ALIAS 无一命中), fail-closed 拒编译")

    def storey_for(rec):
        """归层: 先认构件自带 floor, 无 floor 按 z0 落不超过该高度的最近层.
        落不了层记 FAIL, 绝不静默塞 1F —— 楼层错位比缺件更难查"""
        fl = rec.get("floor")
        if fl is not None:
            if fl in storeys:
                return fl
            storey_fails.append(f"[FAIL][STOREY] 构件 {rec.get('id')} 的楼层 {fl!r} 不在楼层表 {sorted(storeys)}")
            return None
        z = rec.get("z0")
        if z is not None:
            hit = [k for k, v in _storey_asc if float(z) >= v[2]]
            if hit:
                return hit[-1]
            # 低于最低层(筏板/承台/垫层/柱脚)归最低层: 2# 只有七层, 不为基础另造空层
            if _storey_asc:
                return _storey_asc[0][0]
        storey_fails.append(
            f"[FAIL][STOREY] 构件 {rec.get('id')} 落不了层(z0={z!r}, 楼层表={sorted(storeys)})")
        return None

    def add_element(ifc_cls: str, storey_key: str, elem_id: str, name: str, items: list, predefined=None,
                    material=None, group=None, not_counted=False):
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
        elif ifc_cls == "IfcPile":
            el = f.createIfcPile(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, predefined or "BORED")
        elif ifc_cls == "IfcCurtainWall":
            el = f.createIfcCurtainWall(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, "USERDEFINED")
        elif ifc_cls == "IfcCovering":
            el = f.createIfcCovering(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, predefined or "CLADDING")
        elif ifc_cls == "IfcMember":
            el = f.createIfcMember(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, predefined or "MULLION")
        else:
            el = f.createIfcBuildingElementProxy(new_guid(), None, name, elem_id, None, world_pl, pds, elem_id, None)
        # 落不了层时挂到最低层保住件数, 真正的拦截交给 storey_fails(判 FAIL 拒发包)
        target = storey_key if storey_key in contained else (_storey_asc[0][0] if _storey_asc else None)
        if target is None:
            return None
        contained[target].append(el)
        counts[ifc_cls] = counts.get(ifc_cls, 0) + 1
        mat = material or CLASS_MATERIAL.get(ifc_cls)
        if mat is not None:
            f.createIfcRelAssociatesMaterial(new_guid(), None, None, None, [el], mat)
            mat_counts[mat.Name] = mat_counts.get(mat.Name, 0) + 1
        qto_pending.append({"el": el, "cls": ifc_cls, "elem_id": elem_id, "vol": _items_volume(items),
                            "group": group or ifc_cls, "not_counted": not_counted})
        return el

    # 1. Foundations & Cushions
    for it in resolved["raft"]:
        add_element("IfcFooting", storey_for({"id": it["id"], "z0": it["z0"]}), it["id"], f"筏板_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["foundation"]), "STRIP_FOOTING", group="RAFT")
    for it in resolved["footings"]:
        items = []
        for st in it["steps"]:
            items.extend(make_extruded_items(f, st["poly"], st["z0"], st["z1"], styles["foundation"]))
        add_element("IfcFooting", storey_for({"id": it["id"], "z0": min(s["z0"] for s in it["steps"])}), it["id"], f"独基_{it['id']}", items, "PAD_FOOTING", group="FOOTING")
    for it in resolved["cushions"]:
        add_element("IfcFooting", storey_for({"id": it["id"], "z0": it["z0"]}), it["id"], f"垫层_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["cushion"]), "USERDEFINED", group="CUSHION")

    # 1b. Piles (060): 桩身由 spec.piles 的 center_world + diameter_mm + z0/z1 直出
    # 桩不进 spatial_core 的 resolved(探针只查落地柱/墙与屋面), 免得把桩当悬空构件误报
    for it in spec.get("piles") or []:
        _px, _py = float(it["center_world"][0]), float(it["center_world"][1])
        _p_items = make_cylinder_item(f, _px, _py, float(it["diameter_mm"]),
                                      float(it["z0"]), float(it["z1"]), styles["foundation"])
        add_element("IfcPile", storey_for({"id": it["id"], "z0": it["z0"]}), it["id"],
                    f"桩_{it['id']}", _p_items, "BORED", group="PILE")

    # 2. Columns & Pool Shear Walls
    for it in resolved["columns"]:
        add_element("IfcColumn", storey_for({"id": it["id"], "z0": it["z0"]}), it["id"], f"柱_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["structure"]))
    for it in resolved["pool_walls"]:
        add_element("IfcWall", storey_for({"id": it["id"], "z0": it["z0"]}), it["id"], f"池墙_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["pool"]), "SHEAR", material=MAT_CONCRETE, group="POOL_WALL")

    # 3. Beams & Slabs
    for it in resolved["beams"]:
        # 梁按 spec 自带 floor 归层(RF2 归 RF2), 不再 1F 全塞 FOUND、其余全塞 RF
        add_element("IfcBeam", storey_for(it), it["id"], f"梁_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["structure"]))
    for it in resolved["slabs"]:
        add_element("IfcSlab", storey_for(it), it["id"], f"结构板_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["structure"]), "ROOF",
                    not_counted=bool(it.get("raw", {}).get("not_counted")))

    # 4. Walls + Native IFC4 IfcOpeningElement Voids + IfcDoor / IfcWindow Fills!
    ifc_wall_by_id = {}
    for it in resolved["walls"]:
        # 判类只看 kind 一个真源(060): 核心筒/楼梯间砼墙 kind=shear_wall 出灰色 IfcWall,
        # 幕墙 kind=glass 出 IfcCurtainWall; material 只留给个别外墙自报材质, 不再兼职判类
        _wk = it.get("kind")
        w_sk = storey_for(it)
        if _wk == "glass":
            w_style, w_cls, w_pd, w_mat = styles["window"], "IfcCurtainWall", "USERDEFINED", MAT_GLASS
        elif _wk == "shear_wall":
            w_style, w_cls, w_pd, w_mat = styles["structure"], "IfcWall", "SOLIDWALL", MAT_CONCRETE
        else:
            w_style, w_cls = styles["wall"], "IfcWall"
            w_pd = "PARTITIONING" if _wk == "inner" else "SOLIDWALL"
            w_mat = MAT_CONCRETE if (it.get("raw") or {}).get("material") == "concrete" else MAT_MASONRY
        w_el = add_element(w_cls, w_sk, it["id"], f"墙_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], w_style), w_pd, material=w_mat)
        if w_el:
            ifc_wall_by_id[it["id"]] = (w_el, it, w_sk)

    for op in resolved["openings"]:
        host_pair = ifc_wall_by_id.get(op["wall_id"])
        if not host_pair:
            continue
        w_el, w_rec, w_sk = host_pair
        # Create native IFC4 IfcOpeningElement cutting through host wall cleanly!
        void_poly = sc.rot_rect_poly(op["cx"], op["cy"], op["w"], w_rec["thk"] + 120.0, op["angle_deg"])
        void_items = make_extruded_items(f, void_poly, op["z0"], op["z1"], None)
        void_rep = f.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", void_items)
        void_pds = f.createIfcProductDefinitionShape(None, None, [void_rep])
        op_el = f.createIfcOpeningElement(new_guid(), None, f"洞口_{op['id']}", op["code"], None, world_pl, void_pds, op["id"], "OPENING")
        f.createIfcRelVoidsElement(new_guid(), None, f"Void_{op['id']}", None, w_el, op_el)
        counts["IfcOpeningElement"] = counts.get("IfcOpeningElement", 0) + 1
        # 洞口体积记账: 墙体 Qto 出净量要扣掉它, 与探针 walls_net_m3 同口径
        void_vol_by_wall[w_rec["id"]] = void_vol_by_wall.get(w_rec["id"], 0.0) + _items_volume(void_items)

        # Fill opening with Door or Window entity
        is_door = "门" in op["type"]
        fill_thk = 50.0 if is_door else 36.0
        # 只做样板: 命中样板表才换族几何; 族名优先由 opening_family() 判, 判不出再用表里的目标族
        _fam = (opening_family(op) or SAMPLE_FAMILY[op["id"]]) if op["id"] in SAMPLE_FAMILY else None
        if _fam:
            # 样板件走族模板(件数决定面数); 其余门窗保持原单片几何不动
            fill_items = make_fill_items(f, _fam, op["cx"], op["cy"], op["angle_deg"],
                                         op["w"] - 10.0, op["h"], op["z0"], op["z1"],
                                         styles["door"] if is_door else styles["window"], door=is_door)
            sample_rows.append({"id": op["id"], "code": op["code"], "family": _fam, "items": len(fill_items)})
        else:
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
        (contained[w_sk] if w_sk in contained else contained[_storey_asc[0][0]]).append(f_el)
        _fill_cls = "IfcDoor" if is_door else "IfcWindow"
        _fill_mat = CLASS_MATERIAL[_fill_cls]
        f.createIfcRelAssociatesMaterial(new_guid(), None, None, None, [f_el], _fill_mat)
        mat_counts[_fill_mat.Name] = mat_counts.get(_fill_mat.Name, 0) + 1
        qto_pending.append({"el": f_el, "cls": _fill_cls, "elem_id": op["id"], "vol": _items_volume(fill_items),
                            "group": _fill_cls, "not_counted": False})

    # 5. Wing-Footprint-Derived Elements (Roof, Parapet, Floor, Apron, Steps)
    for it in resolved["roof_buildups"]:
        add_element("IfcSlab", storey_for(it), it["id"], f"屋面_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["roof"]), "ROOF", group="ROOF_BUILDUP")
    for it in resolved["parapets"]:
        add_element("IfcWall", storey_for(it), it["id"], f"女儿墙_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["parapet"]), "PARAPET", group="PARAPET")
    for it in resolved["floors"]:
        add_element("IfcSlab", storey_for(it), it["id"], f"底盘_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["floor"]), "BASESLAB", group="FLOOR")
    for it in resolved["aprons"]:
        add_element("IfcSlab", storey_for(it), it["id"], f"散水_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["apron"]), "LANDING", group="APRON")
    for it in resolved["steps"]:
        add_element("IfcStair", storey_for(it), it["id"], f"踏步_{it['id']}", make_extruded_items(f, it["poly"], it["z0"], it["z1"], styles["apron"]), group="STEP")

    # 5b. 构造层(054 第七节): 石材外皮/幕墙龙骨/止水反坎/吊顶与地坪面层/东侧挑檐
    fin = fc.build_finishes(spec)
    fin_read = fc.finish_readings(fin)
    for kind, items in fin.items():
        for it in items:
            if kind == "stone":
                st, pd, mt = styles["wall"], "CLADDING", MAT_MASONRY
            elif kind == "mullion":
                st, pd, mt = styles["structure"], "MULLION", None
            elif kind == "upstand":
                st, pd, mt = styles["wall"], "SOLIDWALL", MAT_MASONRY
            elif kind in ("ceiling", "floor_finish"):
                st, pd, mt = styles["floor"], ("CEILING" if kind == "ceiling" else "FLOORING"), None
            else:
                st, pd, mt = styles["roof"], "ROOF", None
            add_element(it["cls"], storey_for(it), it["id"], it["name"],
                        make_extruded_items(f, it["poly"], it["z0"], it["z1"], st), pd,
                        material=mt, group=kind.upper())

    # Qto: 每件一条 IfcElementQuantity, NetVolume 取同源几何; 砌体墙扣洞口出净量
    QTO_NAME = {"IfcBeam": "Qto_BeamBaseQuantities", "IfcSlab": "Qto_SlabBaseQuantities",
                "IfcWall": "Qto_WallBaseQuantities", "IfcColumn": "Qto_ColumnBaseQuantities",
                "IfcFooting": "Qto_FootingBaseQuantities", "IfcStair": "Qto_StairBaseQuantities",
                "IfcDoor": "Qto_DoorBaseQuantities", "IfcWindow": "Qto_WindowBaseQuantities"}
    qto_sum = {}
    qto_skipped = 0
    for row in qto_pending:
        # 件级只出几何毛方: 聚合净量(union/扣减)摊不回逐件, 摊销不下来就不伪造 NetVolume
        vol = row["vol"]
        qs = [f.createIfcQuantityVolume("GrossVolume", None, None, float(vol), None)]
        if row["not_counted"]:
            # 构造支承板等不计方件: 几何保留, Qto 标 NotCounted=1, 且不进类合计对照
            qto_skipped += 1
            qs.append(f.createIfcQuantityCount("NotCounted", None, None, 1.0, None))
        else:
            qto_sum[row["group"]] = qto_sum.get(row["group"], 0.0) + vol
        # IfcElementQuantity(GlobalId, OwnerHistory, Name, Description, MethodOfMeasurement, Quantities)
        eq = f.createIfcElementQuantity(new_guid(), None, QTO_NAME.get(row["cls"], "Qto_BaseQuantities"),
                                        None, None, qs)
        f.createIfcRelDefinesByProperties(new_guid(), None, None, None, [row["el"]], eq)

    # Bind spatial containment
    for key, elems in contained.items():
        if elems:
            f.createIfcRelContainedInSpatialStructure(new_guid(), None, f"Contain_{key}", None, elems, storeys[key][0])

    # 归层是新增口径: 有件落不了层就 fail-closed, 不许拿 1F 顶过去
    if storey_fails:
        probe["fails"].extend(storey_fails)
        probe["verdict"] = "FAIL"

    # 判定只在这里出一次(必须晚于全部红线): 报告措辞与退出码都从它派生, 免得两处各写一套再走偏
    # PASS 全绿 / WARN 仅基线豁免(可发包不可签收) / FAIL 任一红线
    final_verdict = {"PASS": "ALL_PASS", "WARN": "WARN_BASELINE_ABSENT"}.get(probe["verdict"], "FAILED")
    exit_code = 0 if probe["verdict"] in ("PASS", "WARN") else 2

    # Write IFC file: PASS 全绿, WARN 仅基线豁免(可发包不可签收)
    if probe["verdict"] in ("PASS", "WARN"):
        os.makedirs(os.path.dirname(os.path.abspath(out_ifc)), exist_ok=True)
        f.write(out_ifc)

    # Write comprehensive audit report
    lines = [
        f"{bldg_name} 声明式 IFC4 编译与空间探针自核报告 (spatial_core + ifc_compiler)",
        f"规格真源: {os.path.basename(spec_path)} | IFC 输出: {os.path.basename(out_ifc)} | 探针判定: {probe['verdict']} | baseline_status: {baseline_status}",
        "baseline_status 语义: ok=已接台账(体积+面积两键<=2%) | exempt=spec 显式豁免未接基准 | absent=无基准无豁免(必 FAIL)",
        f"标高真源 (mm): {resolved['levels']}",
        ("FOUND 层标高由旧常量 -550 改为 raft_bot 派生 -2900(旧值取的是 f1_beam_bot, 不是基础底)"
         if "FOUND" in storeys else "楼层树: 无 FOUND 层(本 spec 未声明 raft_bot/foot_bot)"),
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
    lines.append("=== IFC4 实体统计 ===")
    lines.append("  " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) + f" | TOTAL={sum(counts.values())}")
    # 口径(2026-12-08): 判据按「产品总数(含洞口)」; 「构件实体」剔掉 IfcOpeningElement, 只作参考
    _open_n = counts.get("IfcOpeningElement", 0)
    _prod_n = sum(counts.values())
    lines.append(f"  构件实体(不含洞口)={_prod_n - _open_n} | 产品总数(含洞口)={_prod_n} | IfcOpeningElement={_open_n}")
    lines.append("=== 楼层树与归层件数(spec levels 派生) ===")
    for _k, _v in sorted(storeys.items(), key=lambda kv: kv[1][2]):
        lines.append(f"  {_k:6s} elev={_v[2]:9.1f} mm  归层件数={len(contained[_k])}")
    lines.append("=== 门窗族样板(step3 只做样板; 面数口径=IfcExtrudedAreaSolid 件数×6 棱柱面, 三角面数=件数×12) ===")
    _FAM_NOTE = {"普门": "对开双扇 + 上槛(3 件)", "防火门": "单扇全宽 + 上槛(2 件)",
                 "带窗门": "下门扇 70% 高 + 上门头窗(2 件)", "百叶": "上槛 + 4 横向叶片(5 件)",
                 "门联窗": "左 0.6w 门扇到顶 + 右 0.4w 上窗(sill 0.4h) + 下槛(3 件)"}
    lines.append("  样板件: " + (", ".join(f"{r['id']}/{r['code']}={r['family']}" for r in sample_rows) or "无"))
    for _r in sample_rows:
        lines.append(f"  {_r['id']}/{_r['code']:10s} {_r['family']:4s} 件数={_r['items']} 折合棱柱面={_r['items'] * 6} 三角面={_r['items'] * 12} | {_FAM_NOTE.get(_r['family'], '')}")
    _prod = list(f.by_type("IfcDoor")) + list(f.by_type("IfcWindow"))
    _one = sum(1 for el in _prod
               if len([it for rep in el.Representation.Representations for it in rep.Items]) == 1)
    lines.append(f"  门窗几何口径: 单实体 {_one} 件, 多实体 {len(_prod) - _one} 件(即样板件), 其余保持原单片几何")
    lines.append("=== 材质与 Qto(件级 GrossVolume; 类毛量 vs takeoff 类净量 两套口径) ===")
    lines.append(f"  IfcMaterial: {len(f.by_type('IfcMaterial'))} 条 | 材质关联件数: " +
                 ", ".join(f"{k}={v}" for k, v in sorted(mat_counts.items())))
    lines.append(f"  IfcElementQuantity: {len(f.by_type('IfcElementQuantity'))} 条 | 实体件 {len(qto_pending)} 件"
                 f" | NotCounted 剔除 {qto_skipped} 件(几何保留, 不进类合计)")
    lines.append("  口径: 件级=几何毛方 GrossVolume; takeoff=聚合净量(union 去重叠 + 扣柱/池墙/洞口/梁)")
    _TK = [("IfcBeam", "beams_net_m3", "交叉梁 union 去重 + 扣柱/池墙"),
           ("IfcSlab", "slabs_net_m3", "板 union 去重 + 扣梁柱 + 构造板已剔"),
           ("IfcWall", "walls_net_m3", "分段墙 union 去重 + 扣柱/池墙/洞口"),
           ("IfcColumn", "columns_m3", "无重叠, 应逐件相等"),
           ("RAFT", "raft_m3", "筏板单件, 应相等"),
           ("FOOTING", "footings_m3", "独基台阶累加, 应相等"),
           ("CUSHION", "cushions_m3", "垫层单件, 应相等"),
           ("ROOF_BUILDUP", "roof_buildups_m3", "屋面构造层单件, 应相等"),
           ("FLOOR", "floors_m3", "楼面底盘单件, 应相等"),
           ("APRON", "aprons_m3", "散水单件, 应相等"),
           ("PARAPET", "parapets_m3", "女儿墙单件, 应相等"),
           ("POOL_WALL", "pool_walls_m3", "池墙未扣柱, 应接近"),
           ("STEP", "steps_m3", "踏步单件, 应相等")]
    for _g, _key, _why in _TK:
        _s = qto_sum.get(_g, 0.0)
        _ref = probe["takeoff"].get(_key)
        if _ref:
            lines.append(f"  {_g:12s} QtoGross={_s:10.4f} | takeoff.{_key}={_ref:10.4f} | 差 {(_s - _ref) / _ref * 100.0:+7.2f}% | {_why}")
        else:
            lines.append(f"  {_g:12s} QtoGross={_s:10.4f} | takeoff.{_key}=N/A")
    if qa_files:
        lines.append("=== 自动出图自检 PNG ===")
        for qf in qa_files:
            lines.append("  " + os.path.basename(qf))
    lines.append(f"FINAL_VERDICT: {final_verdict}")

    txt = "\n".join(lines) + "\n"
    if report_path:
        with open(report_path, "w", encoding="utf-8") as rf:
            rf.write(txt)
    print(txt)
    return exit_code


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
