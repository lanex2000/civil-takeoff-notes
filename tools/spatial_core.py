# -*- coding: utf-8 -*-
"""
spatial_core.py — 声明式土建建模核心底座（局部坐标系 + 宿主依附 + 空间探针 + Shapely 算量 + 2D/3D 切片自检）
零 FreeCAD / 零 GUI / 零本机绝对路径硬编码，仅依赖标准库 + shapely + matplotlib。
"""
import json
import math
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from shapely.geometry import LineString, Point, Polygon, MultiPolygon, box as sbox
from shapely.ops import unary_union


@dataclass
class WingFrame:
    name: str
    origin: Tuple[float, float]   # (ox, oy) mm
    rot_deg: float = 0.0          # CCW degrees

    def to_world(self, lx: float, ly: float) -> Tuple[float, float]:
        rad = math.radians(self.rot_deg)
        c, s = math.cos(rad), math.sin(rad)
        return (self.origin[0] + lx * c - ly * s,
                self.origin[1] + lx * s + ly * c)

    def to_local(self, wx: float, wy: float) -> Tuple[float, float]:
        rad = math.radians(-self.rot_deg)
        c, s = math.cos(rad), math.sin(rad)
        dx, dy = wx - self.origin[0], wy - self.origin[1]
        return (dx * c - dy * s, dx * s + dy * c)

    def poly_to_world(self, pts: List[List[float]]) -> List[Tuple[float, float]]:
        return [self.to_world(p[0], p[1]) for p in pts]


def rot_rect_poly(cx: float, cy: float, dx: float, dy: float, rot_deg: float) -> Polygon:
    rad = math.radians(rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    hx, hy = dx / 2.0, dy / 2.0
    corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    pts = [(cx + x * c - y * s, cy + x * s + y * c) for x, y in corners]
    return Polygon(pts)


def wall_rect_poly(p0: Tuple[float, float], p1: Tuple[float, float], thk: float) -> Polygon:
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dy)
    if L < 1e-3:
        return Polygon()
    nx, ny = -dy / L * (thk / 2.0), dx / L * (thk / 2.0)
    return Polygon([
        (p0[0] - nx, p0[1] - ny),
        (p1[0] - nx, p1[1] - ny),
        (p1[0] + nx, p1[1] + ny),
        (p0[0] + nx, p0[1] + ny),
    ])


def resolve_z(val, levels: Dict[str, float]) -> float:
    """Resolve either numeric mm or level-key expression like 'rf_top-120' or 'raft_top'."""
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    for op in ("+", "-"):
        if op in s and not s.startswith(op):
            parts = s.split(op, 1)
            if parts[0].strip() in levels:
                base = float(levels[parts[0].strip()])
                delta = float(parts[1].strip())
                return base + delta if op == "+" else base - delta
    if s in levels:
        return float(levels[s])
    return float(s)


def load_spec(spec_path: str) -> dict:
    with open(spec_path, "r", encoding="utf-8") as f:
        return json.load(f)


def resolve_geometry(spec: dict) -> dict:
    """
    Resolve all declarative entities in spec into exact world-coordinate 2D Shapely polygons + [z0, z1] intervals.
    Every derived element (roof, parapet, floor chassis, apron) is strictly derived from its wing footprint polygon
    in local/oriented coordinates — NEVER from a global axis-aligned BoundBox!
    """
    levels = {k: float(v) for k, v in spec["levels"].items()}
    wings = {
        k: WingFrame(k, (float(v["origin"][0]), float(v["origin"][1])), float(v.get("rot_deg", 0.0)))
        for k, v in spec["wings"].items()
    }
    wings["world"] = WingFrame("world", (0.0, 0.0), 0.0)

    def get_poly(item: dict) -> Polygon:
        wf = wings[item.get("wing", "world")]
        if "poly_local" in item:
            pts = wf.poly_to_world(item["poly_local"])
            holes = [wf.poly_to_world(h) for h in item.get("holes_local", [])]
            return Polygon(pts, holes).buffer(0)
        if "poly_world" in item:
            return Polygon(item["poly_world"], item.get("holes_world", [])).buffer(0)
        if "center_local" in item:
            cx, cy = wf.to_world(item["center_local"][0], item["center_local"][1])
            rot = wf.rot_deg + float(item.get("rot_local_deg", 0.0))
            return rot_rect_poly(cx, cy, float(item["dx"]), float(item["dy"]), rot)
        if "center_world" in item:
            cx, cy = item["center_world"]
            return rot_rect_poly(cx, cy, float(item["dx"]), float(item["dy"]), float(item.get("rot_deg", 0.0)))
        if "p0_local" in item and "p1_local" in item:
            p0 = wf.to_world(*item["p0_local"])
            p1 = wf.to_world(*item["p1_local"])
            return wall_rect_poly(p0, p1, float(item.get("thk", item.get("width", 200.0))))
        if "p0_world" in item and "p1_world" in item:
            return wall_rect_poly(tuple(item["p0_world"]), tuple(item["p1_world"]), float(item.get("thk", item.get("width", 200.0))))
        raise ValueError(f"Cannot resolve polygon for item: {item.get('id')}")

    res = {
        "meta": spec.get("meta", {}),
        "levels": levels,
        "wings": wings,
        "raft": [],
        "footings": [],
        "cushions": [],
        "columns": [],
        "pool_walls": [],
        "beams": [],
        "slabs": [],
        "walls": [],
        "openings": [],
        "roof_buildups": [],
        "parapets": [],
        "floors": [],
        "aprons": [],
        "steps": [],
        "wing_footprints": {},
    }

    # 1. Wing Footprints (single source of truth for roof, parapet, floor, apron derivation!)
    for wid, fp in spec.get("wing_footprints", {}).items():
        wf = wings[fp.get("wing", wid)]
        poly = Polygon(wf.poly_to_world(fp["poly_local"])).buffer(0)
        res["wing_footprints"][wid] = {"id": wid, "wing": fp.get("wing", wid), "poly": poly, "spec": fp}

    # 2. Foundations (raft, stepped footings, auto-derived cushions +100mm)
    for item in spec.get("rafts", []):
        p = get_poly(item)
        z0, z1 = resolve_z(item["z0"], levels), resolve_z(item["z1"], levels)
        res["raft"].append({"id": item["id"], "wing": item.get("wing", "world"), "poly": p, "z0": z0, "z1": z1, "raw": item})
        if item.get("cushion_thk", 0) > 0:
            ct = float(item["cushion_thk"])
            ce = float(item.get("cushion_ext", 100.0))
            cp = p.buffer(ce, join_style=2)
            res["cushions"].append({"id": f"{item['id']}_Cushion", "wing": item.get("wing", "world"), "poly": cp, "z0": z0 - ct, "z1": z0, "host": item["id"]})

    for item in spec.get("footings", []):
        wf = wings[item.get("wing", "world")]
        cx, cy = wf.to_world(*item["center_local"]) if "center_local" in item else tuple(item["center_world"])
        rot = (wf.rot_deg + float(item.get("rot_local_deg", 0.0))) if "center_local" in item else float(item.get("rot_deg", 0.0))
        z_top = resolve_z(item["z_top"], levels)
        steps_def = item.get("steps", [{"dx": item.get("dx", 2000), "dy": item.get("dy", 2000), "h": item.get("h", 600)}])
        # Build from top down or bottom up (steps_def ordered bottom -> top)
        tot_h = sum(float(st["h"]) for st in steps_def)
        z_cur = z_top - tot_h
        step_recs = []
        for idx, st in enumerate(steps_def):
            sh = float(st["h"])
            sp = rot_rect_poly(cx, cy, float(st["dx"]), float(st["dy"]), rot)
            step_recs.append({"poly": sp, "z0": z_cur, "z1": z_cur + sh, "dx": float(st["dx"]), "dy": float(st["dy"]), "h": sh})
            z_cur += sh
        bot_poly = step_recs[0]["poly"]
        res["footings"].append({
            "id": item["id"], "wing": item.get("wing", "world"),
            "cx": cx, "cy": cy, "rot_deg": rot, "poly": bot_poly,
            "z0": z_top - tot_h, "z1": z_top, "steps": step_recs, "raw": item
        })
        if item.get("cushion_thk", 0) > 0:
            ct = float(item["cushion_thk"])
            ce = float(item.get("cushion_ext", 100.0))
            res["cushions"].append({
                "id": f"{item['id']}_Cushion", "wing": item.get("wing", "world"),
                "poly": bot_poly.buffer(ce, join_style=2),
                "z0": z_top - tot_h - ct, "z1": z_top - tot_h, "host": item["id"]
            })

    # 3. Columns
    for item in spec.get("columns", []):
        p = get_poly(item)
        z0, z1 = resolve_z(item["z0"], levels), resolve_z(item["z1"], levels)
        res["columns"].append({"id": item["id"], "wing": item.get("wing", "world"), "poly": p, "z0": z0, "z1": z1, "raw": item})

    # 4. Pool Shear Walls
    for item in spec.get("pool_walls", []):
        p = get_poly(item)
        z0, z1 = resolve_z(item["z0"], levels), resolve_z(item["z1"], levels)
        res["pool_walls"].append({"id": item["id"], "wing": item.get("wing", "world"), "poly": p, "z0": z0, "z1": z1, "raw": item})

    # 5. Beams
    for item in spec.get("beams", []):
        p = get_poly(item)
        z0, z1 = resolve_z(item["z0"], levels), resolve_z(item["z1"], levels)
        res["beams"].append({"id": item["id"], "wing": item.get("wing", "world"), "floor": item.get("floor", "RF"), "poly": p, "z0": z0, "z1": z1, "raw": item})

    # 6. Structural Slabs
    for item in spec.get("slabs", []):
        p = get_poly(item)
        z0, z1 = resolve_z(item["z0"], levels), resolve_z(item["z1"], levels)
        res["slabs"].append({"id": item["id"], "wing": item.get("wing", "world"), "floor": item.get("floor", "RF"), "poly": p, "z0": z0, "z1": z1, "raw": item})

    # 7. Host-Based Architecture Walls (each has explicit p0_world, p1_world, length, angle_deg for opening attachment!)
    wall_map = {}
    for item in spec.get("walls", []):
        wf = wings[item.get("wing", "world")]
        if "p0_local" in item and "p1_local" in item:
            p0 = wf.to_world(*item["p0_local"])
            p1 = wf.to_world(*item["p1_local"])
        else:
            p0, p1 = tuple(item["p0_world"]), tuple(item["p1_world"])
        thk = float(item.get("thk", 200.0))
        z0, z1 = resolve_z(item["z0"], levels), resolve_z(item["z1"], levels)
        L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        ang = math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0]))
        p = wall_rect_poly(p0, p1, thk)
        rec = {
            "id": item["id"], "wing": item.get("wing", "world"), "kind": item.get("kind", "outer"),
            "p0": p0, "p1": p1, "length": L, "angle_deg": ang, "thk": thk,
            "poly": p, "z0": z0, "z1": z1, "raw": item
        }
        res["walls"].append(rec)
        wall_map[item["id"]] = rec

    # 8. Host-Attached Openings: strictly derived from host wall (wall_id, dist, sill_z, w, h)
    for item in spec.get("openings", []):
        wid = item["wall_id"]
        wrec = wall_map.get(wid)
        dist = float(item["dist"])
        w = float(item["w"])
        h = float(item["h"])
        sill_z = resolve_z(item["sill_z"], levels)
        if wrec is not None:
            ux = (wrec["p1"][0] - wrec["p0"][0]) / max(wrec["length"], 1e-6)
            uy = (wrec["p1"][1] - wrec["p0"][1]) / max(wrec["length"], 1e-6)
            cx = wrec["p0"][0] + (dist + w / 2.0) * ux
            cy = wrec["p0"][1] + (dist + w / 2.0) * uy
            ang = wrec["angle_deg"]
            poly = rot_rect_poly(cx, cy, w, wrec["thk"] + 20.0, ang)
            # Optional reference check against DXF measured center if provided
            ref_err = None
            if "ref_cx" in item and "ref_cy" in item:
                ref_err = math.hypot(cx - float(item["ref_cx"]), cy - float(item["ref_cy"]))
            res["openings"].append({
                "id": item["id"], "code": item.get("code", ""), "type": item.get("type", "门"),
                "wall_id": wid, "wing": wrec["wing"], "dist": dist, "w": w, "h": h,
                "z0": sill_z, "z1": sill_z + h, "cx": cx, "cy": cy, "angle_deg": ang,
                "poly": poly, "ref_err_mm": ref_err, "raw": item
            })
        else:
            res["openings"].append({
                "id": item["id"], "code": item.get("code", ""), "type": item.get("type", "门"),
                "wall_id": wid, "wing": "UNKNOWN", "dist": dist, "w": w, "h": h,
                "z0": sill_z, "z1": sill_z + h, "cx": 0.0, "cy": 0.0, "angle_deg": 0.0,
                "poly": Polygon(), "ref_err_mm": None, "raw": item
            })

    # 9. Footprint-Derived Elements (Roof buildup, Parapet, Floor Chassis, Outdoor Apron) -> ZERO AABB!
    col_u = unary_union([c["poly"] for c in res["columns"]]) if res["columns"] else Polygon()
    pw_u = unary_union([pw["poly"] for pw in res["pool_walls"]]) if res["pool_walls"] else Polygon()
    bm1_u = unary_union([b["poly"] for b in res["beams"] if b["floor"] == "1F"]) if res["beams"] else Polygon()
    pool_raft_u = unary_union([r["poly"] for r in res["raft"]]) if res["raft"] else Polygon()

    for item in spec.get("derived_from_footprint", []):
        fp_id = item["footprint_id"]
        fp_poly = res["wing_footprints"][fp_id]["poly"]
        wing = res["wing_footprints"][fp_id]["wing"]
        kind = item["kind"]
        z0, z1 = resolve_z(item["z0"], levels), resolve_z(item["z1"], levels)
        if kind == "roof_buildup":
            off = float(item.get("offset_mm", 0.0))
            p = fp_poly.buffer(off, join_style=2) if abs(off) > 1e-3 else fp_poly
            res["roof_buildups"].append({"id": item["id"], "wing": wing, "footprint_id": fp_id, "poly": p, "z0": z0, "z1": z1, "raw": item})
        elif kind == "parapet":
            thk = float(item.get("thk", 200.0))
            inner = fp_poly.buffer(-thk, join_style=2)
            p = fp_poly.difference(inner)
            # 050-8S: 与同标高上翻梁交汇处扣减, 根治灰棕重影(构件关系图谱: 女儿墙让梁)
            up_b = [b["poly"] for b in res["beams"] if _z_overlap(b["z0"], b["z1"], z0, z1) > 1.0]
            if up_b:
                p = p.difference(unary_union(up_b))
            res["parapets"].append({"id": item["id"], "wing": wing, "footprint_id": fp_id, "poly": p, "z0": z0, "z1": z1, "thk": thk, "raw": item})
        elif kind == "floor_layer":
            p = fp_poly.difference(col_u).difference(pw_u)
            if item.get("cut_1f_beams", True):
                p = p.difference(bm1_u)
            res["floors"].append({"id": item["id"], "wing": wing, "footprint_id": fp_id, "poly": p, "z0": z0, "z1": z1, "raw": item})
        elif kind == "apron":
            w_ap = float(item.get("width_mm", 600.0))
            outer = fp_poly.buffer(w_ap, join_style=2)
            # Subtract own wing footprint, all other wing footprints, pool walls, pool raft & columns so corridor/pool stays clear!
            other_fps = unary_union([v["poly"] for v in res["wing_footprints"].values()])
            p = outer.difference(other_fps).difference(pw_u).difference(col_u)
            if item.get("cut_pool_raft", True):
                p = p.difference(pool_raft_u)
            # Clean thin sliver tails (<150mm wide) left along pool raft edge
            p = p.buffer(-80.0, join_style=2).buffer(80.0, join_style=2).intersection(outer).difference(other_fps).difference(pw_u).difference(col_u)
            if item.get("cut_pool_raft", True):
                p = p.difference(pool_raft_u)
            res["aprons"].append({"id": item["id"], "wing": wing, "footprint_id": fp_id, "poly": p, "z0": z0, "z1": z1, "width_mm": w_ap, "raw": item})

    for item in spec.get("steps", []):
        p = get_poly(item)
        z0, z1 = resolve_z(item["z0"], levels), resolve_z(item["z1"], levels)
        res["steps"].append({"id": item["id"], "wing": item.get("wing", "world"), "poly": p, "z0": z0, "z1": z1, "raw": item})

    # 基准台账读数(供守恒闸比对). 缺键不再静默跳过: run_spatial_probe 判 [FAIL][BASELINE_ABSENT]
    # 只有 spec 显式声明 baseline_exempt.reason 才降级 WARN(3#/8#/9# 无独立板台账, 见各自 spec)
    res["baseline"] = spec.get("baseline") or {}
    res["baseline_exempt"] = spec.get("baseline_exempt") or {}

    # 墙顶自动裁切: 必须放在洞口解析之后, 否则拿不到本墙最高洞口顶, 会把墙压到门窗以下
    ops_top_by_wall = {}
    for op in res.get("openings", []):
        wid = op.get("wall_id")
        host = wall_map.get(wid)
        if wid and host is not None:
            abs_top = float(host["z0"]) + (float(op["z1"]) - float(host["z0"]))
            ops_top_by_wall[wid] = max(ops_top_by_wall.get(wid, 0.0), float(op["z1"]))
    for rec in res["walls"]:
        if rec.get("kind") == "glass":
            continue
        cap = rec["z1"]
        for it in res.get("beams", []) + res.get("slabs", []):
            if str(it.get("id", "")).startswith("LINTEL"):
                continue  # 过梁在墙身里, 拿它当墙顶会把墙压到门窗顶以下(HEIGHT 红)
            if it["z0"] <= rec["z0"] + 50.0 or it["z0"] >= cap:
                continue
            if it["poly"].intersects(rec["poly"]) and it["poly"].intersection(rec["poly"]).area > 10000.0:
                cap = min(cap, it["z0"])
        cap = max(cap, ops_top_by_wall.get(rec["id"], 0.0))
        if cap < rec["z1"] - 10.0:
            rec["z1"] = cap

    return res


def _z_overlap(a_z0: float, a_z1: float, b_z0: float, b_z1: float) -> float:
    return max(0.0, min(a_z1, b_z1) - max(a_z0, b_z0))


def run_spatial_probe(resolved: dict) -> dict:
    """
    Execute 5 mandatory spatial probes (tactile feedback for AI):
      1) Opening angle diff vs host wall (<= 0.1 deg)
      2) Opening center offset vs host wall centerline (<= 5 mm)
      3) Opening bounds inside host wall length & clear of overhead beam soffit
      4) Support Z-continuity / floating detection (columns->foundations, walls->slabs/beams, roofs/parapets->slabs)
      5) Non-host true 2.5D clash check (> 1e-4 m3) + exact Shapely takeoff summary
    """
    fails, warns, info = [], [], []
    wall_map = {w["id"]: w for w in resolved["walls"]}

    # Probe 1, 2, 3: Openings vs Host Walls & Overhead Beams
    max_ang_err, max_off_err, max_ref_err = 0.0, 0.0, 0.0
    for op in resolved["openings"]:
        w = wall_map.get(op["wall_id"])
        if w is None:
            fails.append(f"[FAIL][HOST] {op['id']}: 宿主墙 {op['wall_id']} 不存在")
            continue
        ang_diff = abs((op["angle_deg"] - w["angle_deg"] + 180) % 360 - 180)
        if ang_diff > 90:
            ang_diff = abs(180 - ang_diff)
        max_ang_err = max(max_ang_err, ang_diff)
        if ang_diff > 0.1:
            fails.append(f"[FAIL][ANGLE] {op['id']} vs {w['id']}: 夹角差 {ang_diff:.2f} deg > 0.1")

        ls = LineString([w["p0"], w["p1"]])
        off = ls.distance(Point(op["cx"], op["cy"]))
        max_off_err = max(max_off_err, off)
        if off > 5.0:
            fails.append(f"[FAIL][OFFSET] {op['id']} vs {w['id']}: 偏心 {off:.1f} mm > 5 mm")

        if op["dist"] < -1.0 or op["dist"] + op["w"] > w["length"] + 1.0:
            fails.append(f"[FAIL][BOUNDS] {op['id']} 超出宿主墙 {w['id']} 长度 ({op['dist']:.0f}~{op['dist']+op['w']:.0f} vs 0~{w['length']:.0f})")
        if op["z0"] < w["z0"] - 1.0 or op["z1"] > w["z1"] + 1.0:
            fails.append(f"[FAIL][HEIGHT] {op['id']} 标高越界 ({op['z0']:.0f}~{op['z1']:.0f} vs 墙 {w['z0']:.0f}~{w['z1']:.0f})")

        # Check overhead RF beam soffit clash
        for bm in resolved["beams"]:
            if bm["floor"] == "RF" and bm["poly"].intersects(op["poly"]):
                inter_a = bm["poly"].intersection(op["poly"]).area
                if inter_a > 100.0 and op["z1"] > bm["z0"] + 1.0:
                    fails.append(f"[FAIL][BEAM_CLASH] {op['id']} 顶 {op['z1']:.0f} 侵入 {bm['id']} 底 {bm['z0']:.0f}")

        if op["ref_err_mm"] is not None:
            max_ref_err = max(max_ref_err, op["ref_err_mm"])

    # Probe 4: Support / Floating Detection
    # 4a) Columns supported by Raft or Footings (and report any OI-42 unfooted columns honestly!)
    supports_base = resolved["raft"] + resolved["footings"]
    unsupported_cols = []
    for col in resolved["columns"]:
        # 只查落地柱: 同一柱位在钢结构厂房里常分上/下段建模, 上段柱(z0>0)靠梁柱连接,
        # 不靠基础承托; 若一并比对, 会因"下方基础顶在同 xy"而误报悬空(1# 曾 56 条假 FAIL)
        if float(col["z0"]) > 0.0:
            continue
        best_gap = None
        for sup in supports_base:
            if col["poly"].buffer(50.0).intersects(sup["poly"]):
                gap = abs(col["z0"] - sup["z1"])
                if best_gap is None or gap < best_gap:
                    best_gap = gap
        if best_gap is None:
            unsupported_cols.append(col["id"])
            warns.append(f"[WARN][OI-42_SUPPORT] 柱 {col['id']} 底面下无独基/筏板支撑 (待基础平面核实是否补独基或坐地梁)")
        elif best_gap > 2.0:
            fails.append(f"[FAIL][FLOAT] 柱 {col['id']} 距下方基础顶间隙 {best_gap:.1f} mm > 2 mm")

    # 4b) Roof buildups & Parapets supported by RF slabs (gap <= 2 mm)
    rf_slabs = [s for s in resolved["slabs"] if s["floor"] == "RF"]
    for item in resolved["roof_buildups"] + resolved["parapets"]:
        best_gap = None
        for sl in rf_slabs:
            if item["poly"].buffer(50.0).intersects(sl["poly"]):
                gap = abs(item["z0"] - sl["z1"])
                if best_gap is None or gap < best_gap:
                    best_gap = gap
        if best_gap is None:
            fails.append(f"[FAIL][FLOAT] {item['id']} 下方无屋面结构板支撑")
        elif best_gap > 2.0:
            fails.append(f"[FAIL][FLOAT] {item['id']} 悬空/错位 {best_gap:.1f} mm > 2 mm")

    # 4c) Wing separation check: roof buildups / parapets / aprons of different wings must have 0 overlap
    for cat in ("roof_buildups", "parapets", "aprons"):
        items = resolved[cat]
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                ov_a = items[i]["poly"].intersection(items[j]["poly"]).area
                if ov_a > 100.0:
                    fails.append(f"[FAIL][WING_OVERLAP] {items[i]['id']} 与 {items[j]['id']} 跨翼重叠 {ov_a/1e6:.4f} m2")

    # Probe 5: Non-host clash check (openings vs columns; parapets vs roof_buildups; aprons vs pool_walls)
    clashes = []
    for op in resolved["openings"]:
        for col in resolved["columns"]:
            dz = _z_overlap(op["z0"], op["z1"], col["z0"], col["z1"])
            if dz > 1.0 and op["poly"].intersects(col["poly"]):
                vol = op["poly"].intersection(col["poly"]).area * dz / 1e9
                if vol > 1e-4:
                    clashes.append((op["id"], col["id"], round(vol, 5)))
                    # 门窗撞柱按 054 第3批口径降级: 图纸实测中心为准, 撞柱记待核不进红线
                    warns.append(f"[WARN][OI-OPENING_COLUMN] {op['id']} 与柱 {col['id']} 相交 {vol:.5f} m3 (图纸关系待核)")
    for ap in resolved["aprons"]:
        for pw in resolved["pool_walls"]:
            dz = _z_overlap(ap["z0"], ap["z1"], pw["z0"], pw["z1"])
            if dz > 1.0 and ap["poly"].intersects(pw["poly"]):
                vol = ap["poly"].intersection(pw["poly"]).area * dz / 1e9
                if vol > 1e-4:
                    clashes.append((ap["id"], pw["id"], round(vol, 5)))
                    fails.append(f"[FAIL][CLASH] {ap['id']} 穿水池墙 {pw['id']} ({vol:.5f} m3)")

    # Exact Shapely 2.5D Takeoff Summary (single source of truth with geometry!)
    col_u = unary_union([c["poly"] for c in resolved["columns"]]) if resolved["columns"] else Polygon()
    pw_u = unary_union([pw["poly"] for pw in resolved["pool_walls"]]) if resolved["pool_walls"] else Polygon()
    vert_u = unary_union([col_u, pw_u])

    def vol_list(items, deduct_poly=None):
        tot = 0.0
        for it in items:
            p = it["poly"].difference(deduct_poly) if deduct_poly is not None else it["poly"]
            tot += p.area * max(0.0, it["z1"] - it["z0"]) / 1e9
        return round(tot, 4)

    foot_vol = round(sum(st["poly"].area * st["h"] / 1e9 for ft in resolved["footings"] for st in ft["steps"]), 4)
    # Walls net volume after deducting columns & hosted openings
    # 墙按 (厚度, 标高组) 先并再算: 逐段独立相加会把重叠段算两遍(旧版砌体虚高 +50%)
    wall_net_vol = 0.0
    curtain_vol = 0.0
    wall_groups = {}
    for w in resolved["walls"]:
        gk = (round(w["thk"], 1), round(w["z0"], 1), round(w["z1"], 1), w["raw"].get("kind", "masonry"))
        wall_groups.setdefault(gk, []).append(w)
    for (thk, wz0, wz1, wkind), ws in sorted(wall_groups.items()):
        wu = unary_union([w["poly"] for w in ws]).difference(vert_u)
        ids = {w["id"] for w in ws}
        op_ded = sum(op["w"] * op["h"] * thk / 1e9 for op in resolved["openings"] if op["wall_id"] in ids)
        net = max(0.0, wu.area * (wz1 - wz0) / 1e9 - op_ded)
        # 幕墙(70mm 玻璃)单列, 严禁并进砌体量(类型纯度闸)
        if wkind == "glass":
            curtain_vol += net
        else:
            wall_net_vol += net

    # Beams net (deduct columns & pool walls)
    bm_vol = 0.0
    # 全楼层都算(旧版只算 1F/RF, 2F~5F 梁方被静默丢掉 71.5%)
    for fl in sorted({b["floor"] for b in resolved["beams"]}):
        bms = [b for b in resolved["beams"] if b["floor"] == fl]
        if not bms:
            continue
        # Group by (z0, z1) to union crossing beams cleanly without double-counting beam intersections!
        by_z = {}
        for b in bms:
            by_z.setdefault((round(b["z0"], 1), round(b["z1"], 1)), []).append(b["poly"])
        for (zb, zt), polys in by_z.items():
            bu = unary_union(polys).difference(vert_u)
            bm_vol += bu.area * (zt - zb) / 1e9

    # Slabs net (deduct columns, pool walls, and RF beams overlapping slab Z)
    slab_vol = 0.0
    for sl in resolved["slabs"]:
        if sl["raw"].get("not_counted"):
            continue  # 仅作支承面的构造板(如屋面大板)不计方量
        # 只扣与该板 z 区间真重叠的梁(旧版拿全部 RF 梁一刀切, 与本层无关也照扣)
        ov_b = [b["poly"] for b in resolved["beams"] if _z_overlap(b["z0"], b["z1"], sl["z0"], sl["z1"]) > 1.0]
        sp = sl["poly"].difference(vert_u)
        if ov_b:
            sp = sp.difference(unary_union(ov_b))
        slab_vol += sp.area * (sl["z1"] - sl["z0"]) / 1e9

    takeoff = {
        "raft_m3": vol_list(resolved["raft"]),
        "footings_m3": foot_vol,
        "cushions_m3": vol_list(resolved["cushions"]),
        "columns_m3": vol_list(resolved["columns"]),
        "pool_walls_m3": vol_list(resolved["pool_walls"], deduct_poly=col_u),
        "beams_net_m3": round(bm_vol, 4),
        "slabs_net_m3": round(slab_vol, 4),
        "walls_net_m3": round(wall_net_vol, 4),
        "curtain_glass_m3": round(curtain_vol, 4),
        "roof_buildups_m3": vol_list(resolved["roof_buildups"]),
        "parapets_m3": vol_list(resolved["parapets"]),
        "floors_m3": vol_list(resolved["floors"]),
        "aprons_m3": vol_list(resolved["aprons"]),
        "steps_m3": vol_list(resolved["steps"]),
        "openings_count": len(resolved["openings"]),
    }

    # ---- 守恒闸(064): 类型纯度 / 分层覆盖 / 基准总量, 治「构件该建没建也报 ALL_PASS」----
    # 1F 只出地梁不出板, 故 "有梁无板" 只对 2F 以上成立; 切块边界毛刺(0.05~0.5 m2)是提取口径允许的, 不按面积砍
    for sl in resolved["slabs"]:
        th_mm = sl["z1"] - sl["z0"]
        if sl["id"].upper().startswith("LINTEL") or "过梁" in sl["id"]:
            fails.append(f"[FAIL][SLAB_PURITY] {sl['id']} 过梁混入 slabs(应归 beams)")
        if th_mm < 60.0 or th_mm > 300.0:
            fails.append(f"[FAIL][SLAB_THK] {sl['id']} 板厚 {th_mm:.0f} mm 越界(60~300)")
    beam_floors = {b["floor"] for b in resolved["beams"]} - {"1F", "RF2"}
    slab_floors = {s["floor"] for s in resolved["slabs"]}
    missing_floor = sorted(beam_floors - slab_floors)
    if missing_floor:
        fails.append("[FAIL][FLOOR_COVERAGE] 有梁无板楼层: " + ",".join(missing_floor))
    for w in resolved["walls"]:
        if w["raw"].get("kind") == "glass" and curtain_vol <= 0.0:
            fails.append("[FAIL][CURTAIN] 幕墙墙段存在但幕墙量恒为 0")
    # ---- 052 硬闸①: 同墙洞口区间不可重叠(杜绝连体门), 间距<0 直接红 ----
    by_wall = {}
    for op in resolved["openings"]:
        by_wall.setdefault(op["wall_id"], []).append((op["dist"], op["dist"] + op["w"], op["id"]))
    min_open_gap = None
    overlap_pairs = 0
    for wid, lst in by_wall.items():
        lst.sort()
        for i in range(len(lst) - 1):
            gap = lst[i + 1][0] - lst[i][1]
            if min_open_gap is None or gap < min_open_gap:
                min_open_gap = gap
            if gap < 0.0:
                overlap_pairs += 1
                fails.append("[FAIL][OPENING_OVERLAP] 墙 %s: %s 与 %s 洞口重叠 %.0f mm"
                             % (wid, lst[i][2], lst[i + 1][2], -gap))

    # ---- 052 硬闸②: 楼梯按梯段合并统计(禁把楼梯当散踏步一件件数) ----
    step_flights = 0
    if resolved["steps"]:
        used = set()
        for i, a in enumerate(resolved["steps"]):
            if i in used:
                continue
            used.add(i)
            stack = [a]
            ax0, ay0 = a["poly"].centroid.x, a["poly"].centroid.y
            while stack:
                cur = stack.pop()
                cx, cy = cur["poly"].centroid.x, cur["poly"].centroid.y
                for j, b in enumerate(resolved["steps"]):
                    if j in used:
                        continue
                    bx, by = b["poly"].centroid.x, b["poly"].centroid.y
                    dx, dy = abs(bx - cx), abs(by - cy)
                    if (dx <= 800.0 and dy <= 800.0) and abs(b["z0"] - cur["z0"]) <= 1000.0:
                        used.add(j)
                        stack.append(b)
            step_flights += 1
        if step_flights == len(resolved["steps"]):
            warns.append("[WARN][STAIR_SPLIT] 楼梯 %d 件全为散踏步, 未按梯段合并(几何待改, 052 只记口径)"
                         % step_flights)
    else:
        step_flights = 0

    # 基准闸(064-改): 接线状态三值 ok/exempt/absent 只描述接线, 超差红线由 fails 承载, 状态不表达越界
    # 台账 slab-2s-summary.csv 的合计只含主楼板+悬挑, 不含机房顶板(CAP_*), 也不含支承板
    base_line = resolved.get("baseline") or {}
    exempt = resolved.get("baseline_exempt") or {}
    gross = [sl for sl in resolved["slabs"]
             if not sl["raw"].get("not_counted") and not sl["id"].startswith("CAP_")]
    gross_slab = sum(sl["poly"].area * (sl["z1"] - sl["z0"]) / 1e9 for sl in gross)
    gross_area = sum(sl["poly"].area / 1e6 for sl in gross)
    has_base = base_line.get("slab_vol_m3") is not None and base_line.get("slab_area_m2") is not None
    if has_base:
        baseline_status = "ok"
        dev_v = abs(gross_slab - base_line["slab_vol_m3"]) / base_line["slab_vol_m3"]
        dev_a = abs(gross_area - base_line["slab_area_m2"]) / base_line["slab_area_m2"]
        if dev_v > 0.02:
            fails.append(f"[FAIL][SLAB_BASELINE] 板毛方 {gross_slab:.2f} vs 台账 {base_line['slab_vol_m3']:.2f} 偏差 {dev_v*100:.2f}% > 2%")
        if dev_a > 0.02:
            fails.append(f"[FAIL][SLAB_AREA_BASELINE] 板面积 {gross_area:.2f} vs 台账 {base_line['slab_area_m2']:.2f} 偏差 {dev_a*100:.2f}% > 2%")
    elif exempt.get("reason"):
        baseline_status = "exempt"
        warns.append(f"[WARN][BASELINE_EXEMPT] 未接板台账, 显式豁免: {exempt['reason']}")
    else:
        baseline_status = "absent"
        fails.append("[FAIL][BASELINE_ABSENT] spec 无 baseline(体积/面积两键)且无 baseline_exempt.reason")

    # 钢结构厂房本来无楼板(压型钢板在檩条上), spec 声明 slab_free 时跳过有梁无板红线
    if (resolved.get("meta") or {}).get("slab_free"):
        fails[:] = [x for x in fails if "FLOOR_COVERAGE" not in x]

    if fails:
        verdict = "FAIL"
    elif baseline_status == "exempt":
        verdict = "WARN"
    else:
        verdict = "PASS"

    return {
        "verdict": verdict,
        "baseline_status": baseline_status,
        "fails": fails,
        "warns": warns,
        "metrics": {
            "max_opening_angle_diff_deg": round(max_ang_err, 4),
            "max_opening_offset_mm": round(max_off_err, 2),
            "max_opening_ref_err_mm": round(max_ref_err, 1),
            "unsupported_columns": unsupported_cols,
            "clash_pairs": len(clashes),
            "min_opening_gap_mm": (round(min_open_gap, 1) if min_open_gap is not None else None),
            "opening_overlap_pairs": overlap_pairs,
            "step_pieces": len(resolved["steps"]),
            "stair_flights": step_flights,
        },
        "takeoff": takeoff,
    }


def _plot_geom(ax, geom, facecolor, edgecolor, alpha=0.6, lw=1.0, label=None, zorder=2):
    if geom is None or geom.is_empty:
        return
    polys = list(geom.geoms) if isinstance(geom, MultiPolygon) else ([geom] if isinstance(geom, Polygon) else [])
    first = True
    for p in polys:
        xs, ys = p.exterior.xy
        ax.fill(xs, ys, facecolor=facecolor, edgecolor=edgecolor, alpha=alpha, linewidth=lw,
                label=(label if first else None), zorder=zorder)
        for hole in p.interiors:
            hx, hy = hole.xy
            ax.fill(hx, hy, facecolor="white", edgecolor=edgecolor, alpha=1.0, linewidth=lw * 0.8, zorder=zorder + 0.1)
        first = False


def render_qa_plots(resolved: dict, probe: dict, out_dir: str, prefix: str = "qa") -> List[str]:
    """Generate 4 self-check PNGs (Foundation, Plan+Openings, Roof+Apron, 3D Axon) in ~1 second without FreeCAD GUI."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    os.makedirs(out_dir, exist_ok=True)
    saved = []

    title_bldg = resolved["meta"].get("building", "Building")
    unsup = set(probe["metrics"]["unsupported_columns"])

    # Plot 1: Foundation + Columns Slice
    fig, ax = plt.subplots(figsize=(9, 9), dpi=140)
    for it in resolved["cushions"]:
        _plot_geom(ax, it["poly"], "#d9d9d9", "#888888", 0.5, 0.8, "垫层 Cushion", 1)
    for it in resolved["raft"]:
        _plot_geom(ax, it["poly"], "#8cb4d8", "#2b5b84", 0.55, 1.5, "水池筏板 Raft", 2)
    for it in resolved["footings"]:
        _plot_geom(ax, it["poly"], "#b5c99a", "#4f772d", 0.65, 1.3, "独立基础 Footing", 3)
        ax.text(it["cx"], it["cy"], it["id"], fontsize=7, ha="center", va="center", color="#1b4332", zorder=6)
    for it in resolved["columns"]:
        c = it["poly"].centroid
        is_u = it["id"] in unsup
        _plot_geom(ax, it["poly"], "#e63946" if is_u else "#264653", "#000000", 0.9, 1.2,
                   "缺独基待核柱(OI-42)" if is_u else "结构柱 Column", 5)
        ax.text(c.x + 250, c.y + 250, it["id"], fontsize=7, color="#c1121f" if is_u else "#111111", zorder=7)
    ax.set_aspect("equal")
    ax.grid(True, linestyle="--", alpha=0.3)
    ax.set_title(f"{title_bldg} 自检图1: 基础与柱底平面切片 (Raft/Footings/Columns)")
    ax.set_xlabel("X (mm)"); ax.set_ylabel("Y (mm)")
    handles, labels = ax.get_legend_handles_labels()
    by_l = dict(zip(labels, handles))
    ax.legend(by_l.values(), by_l.keys(), loc="upper right", fontsize=8)
    p1 = os.path.join(out_dir, f"{prefix}_01_foundation.png")
    fig.tight_layout(); fig.savefig(p1); plt.close(fig); saved.append(p1)

    # Plot 2: Standard Floor Plan + 12 Host-Attached Openings
    fig, ax = plt.subplots(figsize=(9, 9), dpi=140)
    for it in resolved["pool_walls"]:
        _plot_geom(ax, it["poly"], "#457b9d", "#1d3557", 0.85, 1.2, "水池剪力墙 SCQ1", 2)
    for it in resolved["walls"]:
        _plot_geom(ax, it["poly"], "#e9c46a", "#8d5b10", 0.8, 1.0, "砌体墙 Wall", 3)
    for it in resolved["columns"]:
        _plot_geom(ax, it["poly"], "#264653", "#000000", 0.95, 1.0, "柱 Column", 4)
    for op in resolved["openings"]:
        fc = "#e76f51" if "门" in op["type"] else "#00b4d8"
        _plot_geom(ax, op["poly"], fc, "#111111", 0.9, 1.0, "门 Door" if "门" in op["type"] else "窗 Window", 6)
        ax.text(op["cx"], op["cy"], f"{op['id']}\n{op['code']}", fontsize=6.5, ha="center", va="center", color="#000000", zorder=8)
    ax.set_aspect("equal")
    ax.grid(True, linestyle="--", alpha=0.3)
    ax.set_title(f"{title_bldg} 自检图2: 标准层墙体与宿主依附门窗 (角差={probe['metrics']['max_opening_angle_diff_deg']}° 偏心={probe['metrics']['max_opening_offset_mm']}mm)")
    ax.set_xlabel("X (mm)"); ax.set_ylabel("Y (mm)")
    handles, labels = ax.get_legend_handles_labels()
    by_l = dict(zip(labels, handles))
    ax.legend(by_l.values(), by_l.keys(), loc="upper right", fontsize=8)
    p2 = os.path.join(out_dir, f"{prefix}_02_plan_openings.png")
    fig.tight_layout(); fig.savefig(p2); plt.close(fig); saved.append(p2)

    # Plot 3: Roof + Parapet + Apron Overlay (Zero Square-Hat Check!)
    fig, ax = plt.subplots(figsize=(9, 9), dpi=140)
    for it in resolved["aprons"]:
        _plot_geom(ax, it["poly"], "#ccd5ae", "#606c38", 0.7, 1.2, "室外散水 Apron(两翼独立)", 1)
    for it in resolved["steps"]:
        _plot_geom(ax, it["poly"], "#d4a373", "#6c584c", 0.85, 1.0, "入口踏步 Steps", 2)
    for it in resolved["slabs"]:
        _plot_geom(ax, it["poly"], "#bde0fe", "#023e8a", 0.45, 1.0, "结构顶板 SlabRF", 3)
    for it in resolved["roof_buildups"]:
        _plot_geom(ax, it["poly"], "#4895ef", "#1d3557", 0.55, 1.4, "屋面构造层 Roof(两翼独立)", 4)
    for it in resolved["parapets"]:
        _plot_geom(ax, it["poly"], "#f4a261", "#9b2226", 0.85, 1.2, "女儿墙 Parapet(两翼独立)", 5)
    for wid, fp in resolved["wing_footprints"].items():
        c = fp["poly"].centroid
        ax.text(c.x, c.y, f"翼区: {wid}\nrot={resolved['wings'][fp['wing']].rot_deg}°", fontsize=9, fontweight="bold", ha="center", va="center", color="#000000", zorder=8)
    ax.set_aspect("equal")
    ax.grid(True, linestyle="--", alpha=0.3)
    ax.set_title(f"{title_bldg} 自检图3: 双翼独立屋面+女儿墙+散水叠加 (中间通道留空验证)")
    ax.set_xlabel("X (mm)"); ax.set_ylabel("Y (mm)")
    handles, labels = ax.get_legend_handles_labels()
    by_l = dict(zip(labels, handles))
    ax.legend(by_l.values(), by_l.keys(), loc="upper right", fontsize=8)
    p3 = os.path.join(out_dir, f"{prefix}_03_roof_apron.png")
    fig.tight_layout(); fig.savefig(p3); plt.close(fig); saved.append(p3)

    # Plot 4: 3D Axonometric Verification
    fig = plt.figure(figsize=(10, 8), dpi=140)
    ax3 = fig.add_subplot(111, projection="3d")
    def add_prism_3d(poly, z0, z1, fc, ec, alpha=0.75):
        if poly is None or poly.is_empty:
            return
        polys = list(poly.geoms) if isinstance(poly, MultiPolygon) else ([poly] if isinstance(poly, Polygon) else [])
        for p in polys:
            coords = list(p.exterior.coords)
            if len(coords) < 4:
                continue
            faces = []
            # Top & bottom
            faces.append([(x, y, z1) for x, y in coords[:-1]])
            faces.append([(x, y, z0) for x, y in coords[:-1]])
            # Sides
            for k in range(len(coords) - 1):
                x0, y0 = coords[k]; x1, y1 = coords[k + 1]
                faces.append([(x0, y0, z0), (x1, y1, z0), (x1, y1, z1), (x0, y0, z1)])
            pc = Poly3DCollection(faces, facecolors=fc, edgecolors=ec, linewidths=0.3, alpha=alpha)
            ax3.add_collection3d(pc)

    for it in resolved["aprons"]: add_prism_3d(it["poly"], it["z0"], it["z1"], "#ccd5ae", "#556b2f", 0.7)
    for it in resolved["raft"]: add_prism_3d(it["poly"], it["z0"], it["z1"], "#8cb4d8", "#2b5b84", 0.5)
    for it in resolved["pool_walls"]: add_prism_3d(it["poly"], it["z0"], it["z1"], "#457b9d", "#1d3557", 0.8)
    for it in resolved["walls"]: add_prism_3d(it["poly"], it["z0"], it["z1"], "#e9d8a6", "#8d5b10", 0.85)
    for it in resolved["columns"]: add_prism_3d(it["poly"], it["z0"], it["z1"], "#495057", "#212529", 0.9)
    for it in resolved["openings"]:
        fc = "#e76f51" if "门" in it["type"] else "#00b4d8"
        add_prism_3d(it["poly"], it["z0"], it["z1"], fc, "#000000", 0.9)
    for it in resolved["slabs"]: add_prism_3d(it["poly"], it["z0"], it["z1"], "#adb5bd", "#495057", 0.55)
    for it in resolved["steps"]: add_prism_3d(it["poly"], it["z0"], it["z1"], "#dda15e", "#6c584c", 0.85)
    for it in resolved["roof_buildups"]: add_prism_3d(it["poly"], it["z0"], it["z1"], "#4895ef", "#1d3557", 0.65)
    for it in resolved["parapets"]: add_prism_3d(it["poly"], it["z0"], it["z1"], "#f4a261", "#9b2226", 0.9)

    xs_all, ys_all, zs_all = [], [], []
    for key in ("aprons", "raft", "pool_walls", "walls", "columns", "slabs", "steps", "roof_buildups", "parapets"):
        for it in resolved.get(key, []):
            p = it.get("poly")
            if p is not None and not p.is_empty:
                x0, y0, x1, y1 = p.bounds
                xs_all.extend([x0, x1]); ys_all.extend([y0, y1])
            zs_all.extend([it.get("z0", 0.0), it.get("z1", 0.0)])
    if xs_all:
        pad_xy = max(1500.0, 0.08 * max(max(xs_all) - min(xs_all), max(ys_all) - min(ys_all)))
        x_lo, x_hi = min(xs_all) - pad_xy, max(xs_all) + pad_xy
        y_lo, y_hi = min(ys_all) - pad_xy, max(ys_all) + pad_xy
        z_lo, z_hi = min(zs_all) - 800.0, max(zs_all) + 1500.0
        ax3.set_xlim(x_lo, x_hi); ax3.set_ylim(y_lo, y_hi); ax3.set_zlim(z_lo, z_hi)
        ax3.set_box_aspect((max(1.0, x_hi - x_lo), max(1.0, y_hi - y_lo), max(1.0, z_hi - z_lo)))
    else:
        ax3.set_xlim(-2500, 18000); ax3.set_ylim(-18000, 12000); ax3.set_zlim(-2000, 6000)
        ax3.set_box_aspect((20.5, 30.0, 8.0))
    ax3.view_init(elev=28, azim=-52)
    ax3.set_title(f"{title_bldg} 自检图4: 3D 轴测全貌 (声明式局部系直出, 零歪方帽)")
    ax3.set_xlabel("X"); ax3.set_ylabel("Y"); ax3.set_zlabel("Z")
    p4 = os.path.join(out_dir, f"{prefix}_04_axon3d.png")
    fig.tight_layout(); fig.savefig(p4); plt.close(fig); saved.append(p4)

    return saved
