# -*- coding: utf-8 -*-
"""build_2s_slabs.py — 2# 综合楼: 按层合并整层大板(054 第4批 第3步)
做什么: 读 data/slab-2s-geoms.json(逐块逐片多边形), 按楼块做 unary_union 合并为整层大板, 写回 ub2s-spec.json 的 slabs[]
入口: python build_2s_slabs.py --spec data/ub2s-spec.json --geoms data/slab-2s-geoms.json
判据: 每层出 1 块大板(洞口保留), 板净方对基准 226.36 m3 偏差 <= 3%
变更: 2026-12-08 新建(2# 攻坚第一版); 偏移由已知板 S2-B3-027 与 spec 同 id 板对齐反解
踩过: 各楼块在 DXF 里并排放置(xmin 相差 ~20 万), 必须按块 xmin 差二次平移, 否则板会错位
"""
import argparse
import json

from shapely.geometry import Polygon
from shapely.ops import unary_union

# 楼块(图名) -> 目标楼层键与板顶标高取值键
BLOCK_MAP = {
    "二层": [("2F", "l2")],
    "三层": [("3F", "l3")],
    "四~五层": [("4F", "l4"), ("5F", "l5")],  # 图纸 mult=2, 标准层两层都出
    "屋面层": [("RF", "rf_top")],
    "轿顶层": [("RF2", "lift_cap")],
}


def poly_of(piece):
    ext = [(float(x), float(y)) for x, y in piece["ext"]]
    p = Polygon(ext)
    for h in piece.get("holes", []):
        hp = Polygon([(float(x), float(y)) for x, y in h])
        if hp.is_valid and hp.area > 1e3:
            p = p.difference(hp)
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--geoms", required=True)
    a = ap.parse_args()

    d = json.load(open(a.geoms, encoding="utf-8"))
    spec = json.load(open(a.spec, encoding="utf-8"))
    lv = spec["levels"]

    # 以 spec 已存在的同 id 板反解块 3 的偏移
    ref_id = None
    for blk in d.values():
        for pc in blk["pieces"]:
            for sl in spec["slabs"]:
                if sl["id"] == pc["slab_id"]:
                    ref_id = (blk, pc, sl)
                    break
            if ref_id:
                break
        if ref_id:
            break
    # 偏移: 优先用 spec 现存同 id 板反解; 板已被替换时退回模型固定偏移(由 S2-B3-027 反解存档)
    if ref_id is None:
        blk0 = d[sorted(d, key=lambda k: int(k))[0]]
        ox, oy = -748586.7, 1041926.58
        print("用固定偏移", ox, oy)
    else:
        blk0, pc0, sl0 = ref_id
        gx = sum(q[0] for q in pc0["ext"]) / len(pc0["ext"])
        gy = sum(q[1] for q in pc0["ext"]) / len(pc0["ext"])
        sx = sum(q[0] for q in sl0["poly_world"]) / len(sl0["poly_world"])
        sy = sum(q[1] for q in sl0["poly_world"]) / len(sl0["poly_world"])
        ox, oy = sx - gx, sy - gy

    built = []
    for key in sorted(d, key=lambda k: int(k)):
        blk = d[key]
        pairs = BLOCK_MAP[blk["floor"]]
        floor_key, lv_key = pairs[0]
        dx = float(blk0["xmin"]) - float(blk["xmin"])
        # 按板厚分组: 同层不同厚(降板/卫生间)不能混成一块, 否则板方全按最厚算会虚高
        groups = {}
        for pc in blk["pieces"]:
            p = poly_of(pc)
            p = Polygon([(q[0] + ox + dx, q[1] + oy) for q in p.exterior.coords],
                        [[(q[0] + ox + dx, q[1] + oy) for q in r.coords] for r in p.interiors])
            groups.setdefault(float(pc.get("thickness_mm") or 120.0), []).append(p)
        # 同层不同厚必须互斥: 厚板先占地, 薄板(降板/卫生间)从中扣掉, 否则板面积双计
        geoms = []
        claimed = None
        for thk, plist in sorted(groups.items(), reverse=True):
            u = unary_union(plist)
            if claimed is not None:
                u = u.difference(claimed)
            if u.is_empty:
                continue
            claimed = u if claimed is None else unary_union([claimed, u])
            part = list(u.geoms) if u.geom_type == "MultiPolygon" else [u]
            geoms.append((thk, part))
        for fk, lvk in pairs:
            z1 = float(lv[lvk])
            n = 0
            for thk, parts2 in geoms:
                for g in parts2:
                    if g.area < 1e5:
                        continue
                    n += 1
                    built.append({
                        "id": "SLAB_%s_%02d" % (fk, n),
                        "wing": "main", "floor": fk,
                        "poly_world": [list(map(float, q)) for q in g.exterior.coords[:-1]],
                        "holes_world": [[list(map(float, q)) for q in r.coords[:-1]] for r in g.interiors],
                        "z0": round(z1 - thk, 1), "z1": z1,
                    })
        print("%s -> %s x%d | 片 %d 组 %d | 面积 %.2f m2" % (
            blk["floor"], "+".join(fk for fk, _ in pairs), len(pairs),
            sum(len(v) for v in groups.values()), len(geoms),
            sum(g.area for _, ps in geoms for g in ps) / 1e6))

    # 检修口井盖(CAP_*)不入板台账口径(出屋面构件), 留待 054 第4批第5步按井壁+环梁单独建
    spec["slabs"] = built
    json.dump(spec, open(a.spec, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    vol = sum(Polygon(s["poly_world"]).area * (s["z1"] - s["z0"]) / 1e9 for s in built)
    print("输出大板 %d 块 | 净方 %.2f m3 (基准 226.36, 偏差 %+.2f%%)" % (len(built), vol, (vol / 226.36 - 1) * 100))


if __name__ == "__main__":
    main()
