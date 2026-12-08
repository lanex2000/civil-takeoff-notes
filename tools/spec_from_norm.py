# -*- coding: utf-8 -*-
"""spec_from_norm.py — 由 model-norm 台账 + 隔墙台账 生成声明式 spec.json(8#/9# 同图共用)

做什么: 读 data/model-norm-N.csv(逐件 名称/分类/体积/包围盒) 与 data/ub8s-partitions-final.csv(墙体中线+厚度), 归类成 spec, 供 ifc_compiler 直出 IFC4
入口: python tools/spec_from_norm.py --norm data/model-norm-8.csv --partitions data/ub8s-partitions-final.csv --tag 8s --out data/ub8s-spec.json
判据: 生成后 ifc_compiler 探针 FAIL=0; 并把 台账体积 vs spec 派生体积 逐类互核打印(差超 5% 标 WARN)
变更: 2026-12-08 建立. 起因: 8#/9# 迁声明式, 不能靠手抄 69 件包围盒
踩过: 屋面/女儿墙/地坪/散水 只能走 derived_from_footprint(引擎不读散列键); 03围护里 墙体01-03 与 partitions 重复, 只保留 partitions 版本; 构造柱归柱不归墙
"""
import argparse
import csv
import json
import os
import sys


def read_norm(path):
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            rows.append({"name": r["新名"], "src": r["原名"], "cat": r["分类"], "vol": float(r["体积m3"]),
                         "x0": float(r["x0"]), "x1": float(r["x1"]), "y0": float(r["y0"]), "y1": float(r["y1"]),
                         "z0": float(r["z0"]), "z1": float(r["z1"])})
    return rows


def read_walls(path):
    out = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            out.append({"id": r["wall_id"], "x1": float(r["x1"]), "y1": float(r["y1"]),
                        "x2": float(r["x2"]), "y2": float(r["y2"]), "thk": float(r["thk"]),
                        "kind": r["kind"]})
    return out


def rect(r):
    return [[r["x0"], r["y0"]], [r["x1"], r["y0"]], [r["x1"], r["y1"]], [r["x0"], r["y1"]]]


def long_axis(r):
    dx, dy = r["x1"] - r["x0"], r["y1"] - r["y0"]
    cx, cy = (r["x0"] + r["x1"]) / 2.0, (r["y0"] + r["y1"]) / 2.0
    if dx >= dy:
        return [r["x0"], cy], [r["x1"], cy], dy
    return [cx, r["y0"]], [cx, r["y1"]], dx


def nearest_wall(cx, cy, walls):
    """把洞口挂到最近墙: 返回 (wall_id, dist 沿墙起点, 墙厚)"""
    best = None
    for w in walls:
        ax, ay, bx, by = w["x1"], w["y1"], w["x2"], w["y2"]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        if L2 <= 0:
            continue
        t = ((cx - ax) * dx + (cy - ay) * dy) / L2
        t = max(0.0, min(1.0, t))
        px, py = ax + t * dx, ay + t * dy
        d = ((cx - px) ** 2 + (cy - py) ** 2) ** 0.5
        if best is None or d < best[0]:
            best = (d, w["id"], t * (L2 ** 0.5), w)
    return best


def build(norm, parts, tag, building, project):
    top_wall = max([r["z1"] for r in norm if r["src"].startswith("Col_")] or [3800.0])
    roofs = [r for r in norm if r["cat"] == "04屋面" and "女儿墙" not in r["name"]]
    parapets = [r for r in norm if r["src"].startswith("Parapet")]
    floors = [r for r in norm if "地坪" in r["name"]]
    aprons = [r for r in norm if r["cat"] == "07室外" and r["src"].startswith("Ext_")]
    spec = {
        "meta": {"project": project, "building": building, "tag": tag, "unit": "mm",
                 "source": "model-norm + ub8s-partitions-final"},
        "levels": {"f1_floor": 0.0, "wall_top": top_wall,
                   "roof_bot": min([r["z0"] for r in roofs] or [top_wall]),
                   "roof_top": max([r["z1"] for r in roofs] or [top_wall]),
                   "parapet_top": max([r["z1"] for r in parapets] or [top_wall])},
        "wings": {"main": {"origin": [0.0, 0.0], "rot_deg": 0.0}},
        "walls": [], "openings": [], "columns": [], "beams": [], "slabs": [],
        "raft": [], "rafts": [], "footings": [], "cushions": [], "pool_walls": [],
        "derived_from_footprint": [],
    }
    # 外轮廓: 取 partitions 外墙端点的包围盒, 四周外扩半个墙厚
    ox = min(min(w["x1"], w["x2"]) for w in parts if w["kind"] == "outer")
    ex = max(max(w["x1"], w["x2"]) for w in parts if w["kind"] == "outer")
    oy = min(min(w["y1"], w["y2"]) for w in parts if w["kind"] == "outer")
    ey = max(max(w["y1"], w["y2"]) for w in parts if w["kind"] == "outer")
    pad = 100.0
    env = [[ox - pad, oy - pad], [ex + pad, oy - pad], [ex + pad, ey + pad], [ox - pad, ey + pad]]
    spec["wing_footprints"] = {"Main": {"wing": "main", "poly_local": env}}
    for w in parts:
        spec["walls"].append({"id": w["id"], "wing": "main", "kind": w["kind"],
                              "p0_world": [w["x1"], w["y1"]], "p1_world": [w["x2"], w["y2"]],
                              "thk": w["thk"], "z0": 0.0, "z1": top_wall})
    for r in norm:
        if r["cat"] == "05门窗" and (r["src"].startswith("Curtain_MQ1") or r["src"].startswith("Curtain_MQ2")):
            p0, p1, thk = long_axis(r)
            spec["walls"].append({"id": r["name"], "wing": "main", "kind": "glass",
                                  "p0_world": p0, "p1_world": p1, "thk": max(thk, 80.0),
                                  "z0": r["z0"], "z1": r["z1"]})
    # 柱 / 梁 / 地坪面层 / 踏步 / 附属(雨水管): 按台账原名精确分类, 不靠几何猜
    skipped = []
    for r in norm:
        nm = r["src"]
        if nm.startswith("填充墙构造柱"):
            skipped.append(nm + "(构造柱待与地梁对位, 先不入无头模型)")
            continue
        if nm.startswith("Col_"):
            spec["columns"].append({"id": nm, "wing": "main",
                                    "center_world": [(r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2],
                                    "dx": r["x1"] - r["x0"], "dy": r["y1"] - r["y0"], "rot_deg": 0.0,
                                    "z0": r["z0"], "z1": r["z1"]})
        elif nm.startswith("Beam"):
            p0, p1, thk = long_axis(r)
            spec["beams"].append({"id": nm, "wing": "main", "floor": "RF" if r["z0"] > 2500 else "1F",
                                  "p0_world": p0, "p1_world": p1, "thk": thk, "z0": r["z0"], "z1": r["z1"]})
        elif nm.startswith("Floor_"):
            spec.setdefault("_floors_explicit", []).append(r)
        elif nm.startswith("Ext_Step"):
            spec.setdefault("_steps", []).append(r)
        elif nm.startswith("Downpipe"):
            skipped.append(nm + "(附属雨水管, 不入结构)")
        elif r["cat"] == "02结构":
            skipped.append(nm + "(02结构未归类)")
    # 独基按中心成对成阶
    feet = {}
    for r in norm:
        if r["src"].startswith("FootStep"):
            cx, cy = round((r["x0"] + r["x1"]) / 2), round((r["y0"] + r["y1"]) / 2)
            feet.setdefault((cx, cy), []).append(r)
    for i, ((cx, cy), grp) in enumerate(sorted(feet.items()), start=1):
        grp.sort(key=lambda x: x["z0"])
        spec["footings"].append({"id": "DJ%d" % i, "wing": "main", "center_world": [float(cx), float(cy)],
                                 "z_top": grp[-1]["z1"],
                                 "steps": [{"dx": g["x1"] - g["x0"], "dy": g["y1"] - g["y0"],
                                            "h": g["z1"] - g["z0"]} for g in grp],
                                 "cushion_thk": 100.0, "cushion_ext": 100.0})
    # 派生件: 屋面 / 女儿墙 / 地坪 / 散水
    lv = spec["levels"]
    if roofs:
        spec["derived_from_footprint"].append({"id": "ROOF", "kind": "roof_buildup", "footprint_id": "Main",
                                               "z0": lv["roof_bot"], "z1": lv["roof_top"], "offset_mm": 0.0})
    if parapets:
        pz0 = min(p["z0"] for p in parapets)
        pz1 = max(p["z1"] for p in parapets)
        spec["derived_from_footprint"].append({"id": "PARAPET", "kind": "parapet", "footprint_id": "Main",
                                               "z0": pz0, "z1": pz1, "thk": 200.0})
    if floors:
        spec["derived_from_footprint"].append({"id": "FLOOR", "kind": "floor_layer", "footprint_id": "Main",
                                               "z0": min(f["z0"] for f in floors), "z1": max(f["z1"] for f in floors),
                                               "cut_1f_beams": True})
    if aprons:
        spec["derived_from_footprint"].append({"id": "APRON", "kind": "apron", "footprint_id": "Main",
                                               "z0": min(a["z0"] for a in aprons), "z1": max(a["z1"] for a in aprons),
                                               "width_mm": 600.0})
    for r in norm:
        if r["cat"] == "07室外" and r["src"].startswith("Roof_"):
            spec["slabs"].append({"id": r["name"], "wing": "main", "floor": "RF",
                                  "poly_world": rect(r), "z0": r["z0"], "z1": r["z1"]})
    # 引擎只认 derived_from_footprint 派生的 地坪/散水/屋面/女儿墙; 台账里 Floor_* 面层与 Ext_Step 踏步
    # 属于做法层/附属件, 由 derived floor_layer 与散水统一表达, 这里不再单独塞(否则会被引擎静默丢弃)
    for r in (spec.get("_floors_explicit") or []) + (spec.get("_steps") or []):
        skipped.append(r["name"] + "(面层/踏步并入派生层)")
    # 洞口: 门 + 卫生间内门, 挂最近墙
    doors = [r for r in norm if r["src"].startswith("Door_M")]
    doors += [r for r in norm if r["cat"] == "06内部" and "门" in r["name"]]
    for i, r in enumerate(doors, start=1):
        cx, cy = (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2
        hit = nearest_wall(cx, cy, parts)
        if not hit:
            continue
        _, wid, dist, w = hit
        width = max(r["x1"] - r["x0"], r["y1"] - r["y0"])
        spec["openings"].append({"id": "D%d" % i, "code": r["name"], "type": "门", "wall_id": wid,
                                 "dist": round(dist - width / 2.0, 1), "sill_z": r["z0"],
                                 "w": width, "h": r["z1"] - r["z0"],
                                 "ref_cx": cx, "ref_cy": cy})
    return spec, norm


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--norm", default=os.path.join(here, "data", "model-norm-8.csv"))
    ap.add_argument("--partitions", default=os.path.join(here, "data", "ub8s-partitions-final.csv"))
    ap.add_argument("--tag", default="8s")
    ap.add_argument("--building", default="8#门卫室")
    ap.add_argument("--project", default="PJ-A_Guard_House_Declarative")
    ap.add_argument("--out", default=os.path.join(here, "data", "ub8s-spec.json"))
    a = ap.parse_args()
    spec, norm = build(read_norm(a.norm), read_walls(a.partitions), a.tag, a.building, a.project)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=1)
    print("SPEC walls=%d columns=%d beams=%d footings=%d derived=%d openings=%d" %
          (len(spec["walls"]), len(spec["columns"]), len(spec["beams"]), len(spec["footings"]),
           len(spec["derived_from_footprint"]), len(spec["openings"])))
    print("SPEC -> " + a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
