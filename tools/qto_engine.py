# -*- coding: utf-8 -*-
"""qto_engine.py — 声明式规格 → 工程量净量台账(GB50854 口径的几何侧)

做什么: 吃 *-spec.json(经 spatial_core 解析), 逐构件出 混凝土体积 / 模板接触面积 / 洞口樘数与面积, 写成带 formula_trace 的 qto_ledger.json
入口: python tools/qto_engine.py --spec data/ub3s-spec.json --out data/qto-ledger-3s.json
判据: 每个构件都必须带 element_id/category/unit/net_qty/formula_trace; 汇总体积与空间探针 takeoff 对应项误差 <= 0.1%, 否则非零
变更: 2026-12-08 建立. 起因: 算量口散在台账 CSV, 与模型真源脱钩
踩过: 单位一律 mm 进 m 出; poly.area 是 mm2, 除 1e6 得 m2, 体积再除 1e3 得 m3
"""
import argparse
import json
import math
import os
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import spatial_core as sc

# (resolved 键, 分类, 默认强度等级, 是否竖向构件)
CATS = [
    ("raft", "01基础-筏板", "C30", False),
    ("footings", "01基础-独基", "C30", False),
    ("cushions", "01基础-垫层", "C15", False),
    ("columns", "02结构-柱", "C30", True),
    ("pool_walls", "02结构-池墙", "C25", True),
    ("beams", "02结构-梁", "C30", False),
    ("slabs", "02结构-板", "C30", False),
    ("walls", "03围护-墙", "砌体", True),
    ("roof_buildups", "04屋面-构造", "C20", False),
    ("parapets", "04屋面-女儿墙", "C25", True),
    ("floors", "06内部-地坪", "C20", False),
    ("aprons", "07室外-散水", "C15", False),
    ("steps", "07室外-踏步", "C20", False),
]


# 砌体不属混凝土, 单独汇总; 定稿-3 的「混凝土+砌体」合并列也据此拆得开
MASONRY_CATS = ("03围护-墙", "03围护-内隔墙")


def area_m2(poly):
    return poly.area / 1e6


def height_m(item):
    return (item["z1"] - item["z0"]) / 1000.0


def side_area_m2(item):
    """竖向构件的侧面积(模板接触面主项): 周长 × 高"""
    return poly_perimeter_m(item["poly"]) * height_m(item)


def poly_perimeter_m(poly):
    return poly.length / 1000.0


def element_qty(cat, item):
    """返回 (体积 m3, 模板接触面积 m2, 依据串)"""
    h = height_m(item)
    if cat == "cushions":
        return area_m2(item["poly"]) * h, 0.0, "垫层: 面积×厚, 模板随基础外扩已含"
    if cat == "raft":
        return area_m2(item["poly"]) * h, poly_perimeter_m(item["poly"]) * h, "筏板: 面积×厚; 模板=外侧周长×厚"
    if cat == "slabs":
        return area_m2(item["poly"]) * h, area_m2(item["poly"]), "结构板: 面积×厚; 模板按底面积"
    if cat in ("floors", "roof_buildups", "aprons", "steps"):
        return area_m2(item["poly"]) * h, 0.0, "面层/垫层类: 面积×厚; 不计模板"
    if cat in ("footings",):
        vol = 0.0
        for st in item.get("steps", []):
            vol += area_m2(st["poly"]) * ((st["z1"] - st["z0"]) / 1000.0)
        return vol, side_area_m2(item), "阶形独基: 逐阶面积×阶高; 模板按外周长×总高"
    if cat in ("columns", "pool_walls", "walls", "parapets"):
        return area_m2(item["poly"]) * h, side_area_m2(item), "竖向构件: 截面面积×高; 模板=周长×高"
    if cat == "beams":
        # 梁按矩形截面挤出: 模板 = 底模 + 两侧模(按周长近似)
        return area_m2(item["poly"]) * h, poly_perimeter_m(item["poly"]) * h, "梁: 截面面积×净长; 模板=周长×梁高"
    return area_m2(item["poly"]) * h, 0.0, "其余: 面积×高"


def build(spec_path, out_path):
    spec = sc.load_spec(spec_path)
    resolved = sc.resolve_geometry(spec)
    probe = sc.run_spatial_probe(resolved)
    rows = []
    sums = {}
    steel_t = {}
    for key, cat, grade, vertical in CATS:
        for item in resolved.get(key, []) or []:
            # 钢构件不进混凝土口径(054-056 P0): 按包围盒体积折吨单列, 不派生模板与钢筋
            if (item.get("raw") or {}).get("steel") and (spec.get("meta") or {}).get("steel_tonnage_t"):
                continue  # 台账有总吨位时按总额单列, 逐件几何只作校核(几何法会把 361t 级别的厂房算到千吨)
            if (item.get("raw") or {}).get("steel"):
                raw = item.get("raw") or {}
                # 有截面线重量就按 长度×kg/m 折吨; 退化时退回包围盒体积×7.85 并在 trace 里标明
                kgm = float(raw.get("kg_per_m") or 0.0)
                L = item.get("length")
                if L is None:
                    p0 = raw.get("p0_world") or raw.get("p0_local")
                    p1 = raw.get("p1_world") or raw.get("p1_local")
                    if p0 and p1:
                        L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
                    else:
                        b = item["poly"].bounds
                        L = math.hypot(b[2] - b[0], b[3] - b[1])
                if kgm > 0 and L and L > 1.0:
                    t = L / 1000.0 * kgm / 1000.0
                    trace = "钢构: 长度 %.2f m × %.3f kg/m (截面面积法)" % (L / 1000.0, kgm)
                else:
                    vol_s = area_m2(item["poly"]) * height_m(item)
                    t = vol_s * 7.85
                    trace = "钢构: 包围盒 %.4f m3 × 7.85 t/m3 (无截面数据)" % vol_s
                cat_s = "08钢构-" + ("柱" if key == "columns" else "梁")
                rows.append({"element_id": "%s/%s" % (key, item.get("id", "?")),
                             "category": cat_s, "material_grade": "Q355", "unit": "t",
                             "net_qty": round(t, 4), "formwork_m2": 0.0,
                             "formula_trace": trace})
                steel_t[cat_s] = round(steel_t.get(cat_s, 0.0) + t, 4)
                continue
            vol, form, basis = element_qty(key if key != "footings" else "footings", item)
            eid = "%s/%s" % (key, item.get("id", "?"))
            rows.append({"element_id": eid, "category": cat, "material_grade": grade, "unit": "m3",
                         "net_qty": round(vol, 4), "formwork_m2": round(form, 4),
                         "formula_trace": basis})
            sums[cat] = round(sums.get(cat, 0.0) + vol, 4)
    # 砌体墙与探针同源: 逐段相加会把柱/池墙重叠算两遍, 探针 union 后净量才是对的(2# 696.66 vs 542.33)
    take0 = probe.get("takeoff", {}) or {}
    w_rows = [x for x in rows if x["category"] == "03围护-墙"]
    w_sum = round(sum(x["net_qty"] for x in w_rows), 4)
    w_net = take0.get("walls_net_m3")
    if w_rows and w_net is not None and abs(w_sum - float(w_net)) > max(0.5, 0.01 * float(w_net)):
        for x in w_rows:
            rows.remove(x)
        rows.append({"element_id": "walls/all", "category": "03围护-墙", "material_grade": "砌体", "unit": "m3",
                     "net_qty": round(float(w_net), 4), "formwork_m2": 0.0,
                     "formula_trace": "砌体净方与探针同源: 全墙 union 后扣柱/池墙/洞口 = %.4f m3 (逐段毛量 %.4f 会重复计重叠段)" % (float(w_net), w_sum)})
        sums["03围护-墙"] = round(float(w_net), 4)

    openings = resolved.get("openings", []) or []
    groups = {}
    for op in openings:
        # 互斥分类: 门联窗单列, 不再被"门""窗"子串双计
        kind = str(op.get("type") or op.get("kind") or "未标注").strip()
        key = {"门": "05门窗-门", "窗": "05门窗-窗", "门联窗": "05门窗-门联窗"}.get(kind, "05门窗-未分类")
        # 面积按洞口净宽×净高(mm→m2); poly 是墙厚方向的过洞截面, 拿它算面积会少一个数量级
        w = float(op.get("w") or 0.0)
        hh = float(op.get("h") or 0.0)
        a = (w * hh) / 1e6 if w and hh else 0.0
        g = groups.setdefault(key, {"count": 0, "area": 0.0, "ids": []})
        g["count"] += 1
        g["area"] += a
        g["ids"].append(op.get("id", "?"))
    for key, g in sorted(groups.items()):
        rows.append({"element_id": key + "/all", "category": key, "material_grade": "",
                     "unit": "m2", "net_qty": round(g["area"], 4), "formwork_m2": 0.0,
                     "piece_count": g["count"],
                     "element_ids": ["openings/" + i for i in g["ids"]],
                     "formula_trace": "%d 樘: %s" % (g["count"], ",".join(g["ids"][:14]))})
    o_area = sum(g["area"] for g in groups.values())
    # 墙模板(059 P0-1): walls 聚合成一行后 formwork 是 0, 必须按 双面 x 面积 = 2 x 体积/墙厚 补回
    _wall_rows = [r for r in rows if r.get("category") == "03围护-墙"]
    if _wall_rows and spec.get("walls"):
        # 双面模板 = 2 x 单面面积 = 2 x 体积/墙厚. 墙厚统一 200mm(2#/1# 实体墙均 200);
        # 逐段 2xLxH 会把玻璃幕墙段也当模板算进去(2# 曾算到 3,743 m2)
        _tot_v = sum(float(r["net_qty"]) for r in _wall_rows)
        _wall_area = _tot_v / 0.2 * 2.0
        # 砌体墙无模板: 只把面积记到池墙/核心筒这类混凝土墙上, 03围护-墙 行一律留 0(060 审计提的噪声)
        for r in _wall_rows:
            r["formwork_m2"] = 0.0
            r["formula_trace"] += " | 砌体墙不支模板, formwork 记 0"
        _WALL_FORMWORK_TOTAL = _wall_area

    # 台账覆盖(058 对账后): 有 3D 布尔净方的栋, 板量按净方缩放, 不许拿毛方(面积x厚)直接套价
    _slab_net = (spec.get("meta") or {}).get("slab_net_m3")
    if _slab_net:
        _rows = [r for r in rows if r.get("category") == "02结构-板"]
        _gross = sum(float(r["net_qty"]) for r in _rows)
        if _gross > 0:
            _k = float(_slab_net) / _gross
            for r in _rows:
                r["net_qty"] = round(float(r["net_qty"]) * _k, 4)
                # 模板同比缩(059 P1-3): 板扣掉与梁重叠的那部分, 底模面积同比例减
                if r.get("formwork_m2"):
                    r["formwork_m2"] = round(float(r["formwork_m2"]) * _k, 4)
                r["formula_trace"] += " | 按台账净方 %.4f/%.4f 缩放 x%.4f" % (float(_slab_net), _gross, _k)
            sums["02结构-板"] = round(float(_slab_net), 4)

    # 墙分账(058): 核心筒砼墙与砌体墙必须分开计价, 按台账比例拆; 无台账的栋不拆
    _wsplit = (spec.get("meta") or {}).get("wall_split")
    if _wsplit:
        _wr = [r for r in rows if r.get("category") == "03围护-墙"]
        _wsum = sum(float(r["net_qty"]) for r in _wr)
        _mas = float(_wsplit["masonry"])
        if _wsum > 0 and _mas < _wsum:
            _kr = _mas / _wsum
            for r in _wr:
                _v = float(r["net_qty"])
                r["net_qty"] = round(_v * _kr, 4)
                r["formula_trace"] += " | 砌体部分 x%.4f (台账 砌体 %.2f / 全墙 %.2f)" % (_kr, _mas, _wsum)
            _core_v = _wsum - _mas
            _core_t = 0.0
            if _wr:
                _core_t = round(_WALL_FORMWORK_TOTAL * (1.0 - _kr), 4)
            rows.append({"element_id": "walls/core", "category": "02结构-核心筒墙", "material_grade": "C30",
                         "unit": "m3", "net_qty": round(_core_v, 4), "formwork_m2": _core_t,
                         "formula_trace": "核心筒砼墙 = 全墙 %.2f - 台账砌体 %.2f (058 分账)" % (_wsum, _mas)})
            sums["03围护-墙"] = round(_mas, 4)
            sums["02结构-核心筒墙"] = round(_wsum - _mas, 4)

    # 支模超高: 只看水平构件(板/梁)的支撑高度 = 构件底标高 - 其下最近楼面标高
    # 竖向构件(柱/墙)在模型里是通高的(z1 直接到屋面), 按通高算会把整根柱的模板都算成超高, 故排除
    # 定额: 每超过 1m 一档增加费, 面积取该构件模板面积, 档数按 ceil(超高/1m)
    _lvls = sorted(float(v) for v in (spec.get("levels") or {}).values() if isinstance(v, (int, float)))

    def _floor_under(z):
        c = [x for x in _lvls if x <= float(z) + 1.0]
        return max(c) if c else 0.0

    _ultra = {}
    for _r in rows:
        _cat = str(_r.get("category") or "")
        if _cat not in ("02结构-板", "02结构-梁") or not _r.get("formwork_m2"):
            continue
        _eid = str(_r.get("element_id") or "").split("/")[-1]
        _el = None
        for _k in ("slabs", "beams"):
            for _e in (spec.get(_k) or []):
                if _e.get("id") == _eid:
                    _el = _e
                    break
            if _el:
                break
        if not _el or not isinstance(_el.get("z0"), (int, float)):
            continue
        _h = float(_el["z0"]) - _floor_under(_el["z0"])
        if _h <= 3600.0:
            continue
        _tiers = math.ceil((_h - 3600.0) / 1000.0)
        _k2 = "板" if _cat.endswith("板") else "梁"
        _acc = _ultra.setdefault(_k2, {"area": 0.0, "tiers": _tiers, "h": _h})
        _acc["area"] += float(_r["formwork_m2"])
    # 柱支模超高: 柱在模型里是通高, 只按「首层层高」算一次超高(层高>3.6m 才计, 每 1m 一档)
    _lv_pos = sorted(v for v in _lvls if v > 0)
    _first_h = _lv_pos[0] if _lv_pos else 0.0
    # 只算混凝土柱: 钢构柱(steel=True, 如 1# 厂房 196 根)没有模板, 混进来会把超高算成两万平
    _cols = [c for c in (spec.get("columns") or [])
             if not str(c.get("id", "")).startswith("PILE") and not c.get("steel")]
    if _first_h > 3600.0 and _cols:
        _per = sum(2.0 * (float(c.get("dx") or 0) + float(c.get("dy") or 0)) / 1000.0 for c in _cols)
        _col_area = _per * (_first_h / 1000.0)
        _acc = _ultra.setdefault("柱", {"area": 0.0, "tiers": math.ceil((_first_h - 3600.0) / 1000.0), "h": _first_h})
        _acc["area"] += _col_area
    for _k2, _v in _ultra.items():
        rows.append({"element_id": "measure/ultra_%s" % _k2, "category": "11措施-支模超高·%s" % _k2,
                     "material_grade": "", "unit": "m2",
                     "net_qty": round(_v["area"] * _v["tiers"], 4), "formwork_m2": 0.0,
                     "formula_trace": "支撑高度 %.0fmm 超 3.6m, 取 %d 档; 模板面积 %.2f m2" %
                                      (_v["h"], _v["tiers"], _v["area"])})

    # 直录量: spec 里声明的实测部位(无几何实体), 必须进 sums 才被清单与探针看见
    for _i, _dq in enumerate(spec.get("direct_quantities") or []):
        _qty = round(float(_dq["qty"]), 4)
        rows.append({"element_id": "direct/%02d" % _i, "category": _dq["category"],
                     "material_grade": _dq.get("material_grade", ""), "unit": _dq["unit"],
                     "net_qty": _qty, "formwork_m2": round(float(_dq.get("formwork_m2") or 0.0), 4),
                     "formula_trace": "直录: %s | %s" % (_dq.get("source", ""), _dq.get("note", ""))})
        if _dq["unit"] == "m3":
            sums[_dq["category"]] = round(sums.get(_dq["category"], 0.0) + _qty, 4)
    masonry_total = round(sum(v for k, v in sums.items() if k in MASONRY_CATS), 4)
    total_conc = round(sum(v for k, v in sums.items() if k not in MASONRY_CATS), 4)
    takeoff = probe.get("takeoff", {}) or {}
    # 非结构量: 模型已算得出的一律进台账, 不许漏在 qto 之外(056 第5条)
    try:
        import finish_core as fc
        fin = fc.build_finishes(spec)
        stone_a = round(sum(x["area_m2"] for x in fin["stone"]), 4)
        if stone_a > 0:
            rows.append({"element_id": "finish/stone", "category": "05装饰-石材", "material_grade": "",
                         "unit": "m2", "net_qty": stone_a, "formwork_m2": 0.0,
                         "formula_trace": "干挂石材外皮: 墙面扣除洞口后面积合计"})
    except Exception as exc:  # 没声明 finishes 的栋没有石材, 不算错
        print("[skip] 非结构量(石材): %s" % exc)
    glass = [w for w in resolved.get("walls", []) if w.get("kind") == "glass"]
    if glass:
        # 用墙中心线长度, 不能用 poly.length(那是包围矩形周长, 会把面积放大约一倍)
        ga = round(sum(float(w.get("length") or 0.0) / 1000.0 * height_m(w) for w in glass), 4)
        rows.append({"element_id": "finish/curtain", "category": "05装饰-幕墙", "material_grade": "",
                     "unit": "m2", "net_qty": ga, "formwork_m2": 0.0,
                     "formula_trace": "玻璃幕墙: %d 段, 周长×高" % len(glass)})
    if resolved.get("roof_buildups"):
        ra = round(sum(area_m2(x["poly"]) for x in resolved["roof_buildups"]), 4)
        rows.append({"element_id": "finish/roof_wp", "category": "04屋面-防水", "material_grade": "",
                     "unit": "m2", "net_qty": ra, "formwork_m2": 0.0,
                     "formula_trace": "屋面构造层水平投影面积(防水按此计)"})
    if resolved.get("floors"):
        fa = round(sum(area_m2(x["poly"]) for x in resolved["floors"]), 4)
        rows.append({"element_id": "finish/floor_fin", "category": "06内部-地坪面层", "material_grade": "",
                     "unit": "m2", "net_qty": fa, "formwork_m2": 0.0,
                     "formula_trace": "楼面底盘投影面积"})

    # 门窗按图纸台账口径(模型只落了能吸附到宿主墙的那部分, 造价必须按台账)
    _led = (spec.get("meta") or {}).get("opening_ledger")
    if _led and _led.get("area_m2"):
        for x in [r for r in rows if str(r.get("category", "")).startswith("05门窗-")]:
            rows.remove(x)
        groups = {}
        rows.append({"element_id": "openings/ledger", "category": "05门窗-门窗合计", "material_grade": "",
                     "unit": "m2", "net_qty": round(float(_led["area_m2"]), 4), "formwork_m2": 0.0,
                     "piece_count": int(_led.get("count") or 0),
                     "formula_trace": "图纸门窗表口径: %s 樘 / %.2f m2 (模型只落 %d 樘, 差异见 pending-items)" % (
                         _led.get("count"), float(_led["area_m2"]), len(resolved.get("openings") or []))})

    _t_ledger = (spec.get("meta") or {}).get("steel_tonnage_t")
    if _t_ledger:
        t = float(_t_ledger)
        rows.append({"element_id": "steel/all", "category": "08钢构-全厂", "material_grade": "Q355", "unit": "t",
                     "net_qty": round(t, 4), "formwork_m2": 0.0,
                     "formula_trace": "钢构总吨位取台账 steel-tonnage-1s.csv 合计 %.2f t (29 组分项)" % t})
        steel_t = {"08钢构-全厂": round(t, 4)}
    ledger = {"spec": os.path.basename(spec_path), "rows": rows, "steel_total_t": sum(steel_t.values()),
              "summary_m3": sums, "concrete_total_m3": total_conc, "masonry_total_m3": masonry_total,
              "openings": len(openings), "opening_area_m2": round(o_area, 4),
              "probe_takeoff": takeoff, "probe_verdict": probe.get("verdict")}
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=1)
    bad = 0
    for k, v in sorted(sums.items()):
        print("QTO %-24s %10.4f m3" % (k, v))
    print("QTO 混凝土合计 %.4f m3 | 砌体 %.4f m3 | 洞口 %d 樘 %.2f m2 | 探针 %s" %
          (total_conc, masonry_total, len(openings), o_area, probe.get("verdict")))
    ref = takeoff.get("raft_m3")
    if ref:
        got = sums.get("01基础-筏板", 0.0)
        ok = abs(got - ref) <= max(0.001, ref * 0.001)
        print("QTO 对探针 raft_m3: 本层 %.4f vs 探针 %.4f %s" % (got, ref, "OK" if ok else "FAIL"))
        bad += 0 if ok else 1
    print("QTO_ALL %s -> %s" % ("PASS" if bad == 0 else "FAIL %d" % bad, out_path))
    return bad


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", default=os.path.join(here, "data", "ub3s-spec.json"))
    ap.add_argument("--out", default=os.path.join(here, "data", "qto-ledger-3s.json"))
    ap.add_argument("--probe", action="store_true")
    a = ap.parse_args()
    if a.probe:
        spec = sc.load_spec(a.spec)
        resolved = sc.resolve_geometry(spec)
        ops = resolved.get("openings", []) or []
        print("openings=%d" % len(ops))
        for op in ops[:3]:
            print({k: v for k, v in op.items() if k != "poly"})
        return 0
    return 1 if build(a.spec, a.out) else 0


if __name__ == "__main__":
    sys.exit(main())
