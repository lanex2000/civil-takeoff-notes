# -*- coding: utf-8 -*-
"""build_1s_spec.py — 1# 钢结构厂房: 图纸抓取表 -> 声明式 spec.json (054 第3批 v1)
做什么: 读 ub1s-geom-spec.csv(构件起止+截面) / ub1s-partitions-final.csv(墙) / ub1s-openings-3d.csv(门窗), 生成 data/ub1s-spec.json
入口: python build_1s_spec.py
判据: 生成后 ifc_compiler 能编过; 钢构吨位与 steel-tonnage-1s.csv 对照
变更: 2026-12-08 新建, 只做直构件(柱/梁/檩/支撑/板), 不做节点板细节与曲构件
踩过: 截面串格式杂(H400x180x6x8 / WH400x180x6x8 / PIPE140x3 / ROD20 / 2L90x6), 统一按首个数字串解高宽
"""
import csv
import io
import json
import math
import re

REPO = 'E:/Dev/工作/斯维尔建模/civil-takeoff-notes'
GEO = REPO + '/data/ub1s-geom-spec.csv'
PART = REPO + '/data/ub1s-partitions-final.csv'
OPEN = REPO + '/data/ub1s-openings-3d.csv'
OUT = REPO + '/data/ub1s-spec.json'

LEVELS = {
    'foot_bot': -600.0, 'col_base': -300.0, 'f1_floor': 0.0,
    'eave': 12000.0, 'ridge': 13500.0, 'skylight_bot': 15270.0, 'skylight_top': 15813.0,
    'wall_top': 12000.0, 'roof_bot': 12000.0, 'roof_top': 12250.0, 'parapet_top': 14000.0,
}

# 竖向构件(与水平面夹角大)判为柱, 其余按梁/檩/支撑处理
VERTICAL = {'KF', 'DP', 'WP'}


def parse_section(sec):
    """截面串 -> (高 mm, 宽 mm); 解析不出给 (200,200)"""
    nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', sec or '')]
    if not nums:
        return 200.0, 200.0
    if sec.startswith('PIPE') or sec.startswith('ROD'):
        d = nums[0]
        return d, d
    if len(nums) >= 2:
        return nums[0], nums[1]
    return nums[0], nums[0]


def xyz(s):
    a, b, c = s.split(';')
    return float(a), float(b), float(c)


def main():
    members, columns, beams = [], [], []
    with io.open(GEO, encoding='utf-8-sig') as fh:
        for i, r in enumerate(csv.DictReader(fh), 1):
            el = r['element']
            if el.startswith('AXIS'):
                continue
            try:
                x0, y0, z0 = xyz(r['start_xyz'])
                x1, y1, z1 = xyz(r['end_xyz'])
            except Exception:
                continue
            h, w = parse_section(r['section'])
            dx, dy = abs(x1 - x0), abs(y1 - y0)
            span = math.hypot(dx, dy)
            if span < 1.0 and abs(z1 - z0) < 1.0:
                continue  # 退化构件(零长零高)会把出图坐标打成天文数字
            if max(abs(x0), abs(x1), abs(y0), abs(y1), abs(z0), abs(z1)) > 2.0e5:
                continue  # 越界的误拾点
            mid = 'M%04d' % i
            if el in VERTICAL or (span < 50.0 and abs(z1 - z0) > 200.0):
                columns.append({
                    'id': mid + '_' + el, 'wing': 'world',
                    'center_world': [round((x0 + x1) / 2.0, 1), round((y0 + y1) / 2.0, 1)],
                    'dx': w, 'dy': h, 'rot_deg': 0.0,
                    'z0': round(min(z0, z1), 1), 'z1': round(max(z0, z1), 1),
                })
            else:
                beams.append({
                    'id': mid + '_' + el, 'wing': 'world', 'floor': '1F' if min(z0, z1) < 12000 else 'RF',
                    'p0_world': [round(x0, 1), round(y0, 1)], 'p1_world': [round(x1, 1), round(y1, 1)],
                    'thk': max(h, 60.0), 'z0': round(min(z0, z1), 1), 'z1': round(max(z0, z1) + max(h, 100.0), 1),
                    'section': r['section'], 'note': r['note'][:40],
                })

    # 外墙围护: 054 第3批要求"勒脚+挡墙+压型钢板"三段复合. 本版先按整面墙建(一樘门要穿过三段,
    # 拆段会让门窗标高越界), 分段构造留给 stacked_walls 二版
    FX0, FX1, FY0, FY1 = -310.0, 54100.0, -180.0, 102100.0
    walls = [
        {'id': 'FAC_S', 'wing': 'world', 'kind': 'outer', 'p0_world': [FX0, FY0], 'p1_world': [FX1, FY0], 'thk': 240.0, 'z0': -150.0, 'z1': 12000.0},
        {'id': 'FAC_N', 'wing': 'world', 'kind': 'outer', 'p0_world': [FX0, FY1], 'p1_world': [FX1, FY1], 'thk': 240.0, 'z0': -150.0, 'z1': 12000.0},
        {'id': 'FAC_W', 'wing': 'world', 'kind': 'outer', 'p0_world': [FX0, FY0], 'p1_world': [FX0, FY1], 'thk': 240.0, 'z0': -150.0, 'z1': 12000.0},
        {'id': 'FAC_E', 'wing': 'world', 'kind': 'outer', 'p0_world': [FX1, FY0], 'p1_world': [FX1, FY1], 'thk': 240.0, 'z0': -150.0, 'z1': 12000.0},
    ]
    with io.open(PART, encoding='utf-8-sig') as fh:
        for i, r in enumerate(csv.DictReader(fh), 1):
            walls.append({
                'id': 'W1S_%03d' % i, 'wing': 'world', 'kind': r['kind'],
                'p0_world': [float(r['x1']), float(r['y1'])], 'p1_world': [float(r['x2']), float(r['y2'])],
                'thk': float(r['thk']), 'z0': -150.0, 'z1': 12000.0,
            })

    def nearest_wall(x, y, need_len=0.0, z0=None, z1=None):
        """挑宿主墙: 距离优先, 但必须容得下洞口长度与标高, 否则换下一面"""
        cands = []
        for w in walls:
            ax, ay = w['p0_world']; bx, by = w['p1_world']
            L = math.hypot(bx - ax, by - ay)
            if L < 1:
                continue
            if need_len and need_len > L:
                continue
            if z0 is not None and (z0 < w['z0'] - 1 or z1 > w['z1'] + 1):
                continue
            t = max(0.0, min(1.0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / (L * L)))
            px, py = ax + t * (bx - ax), ay + t * (by - ay)
            d = math.hypot(px - x, py - y)
            cands.append((d, w, t * L))
        cands.sort(key=lambda c: c[0])
        return cands[0] if cands else None

    openings = []
    with io.open(OPEN, encoding='utf-8-sig') as fh:
        for r in csv.DictReader(fh):
            x, y = float(r['x_mm']), float(r['y_mm'])
            wmm = float(r['w_mm'])
            zb = float(r['z_bot_mm'])
            hh = float(r.get('h_mm') or 2000.0)
            hit = nearest_wall(x, y, need_len=wmm, z0=zb, z1=zb + hh)
            if hit is None or hit[0] > 1500.0:
                continue
            hw = hit[1]
            d = hit[2] - wmm / 2.0
            L = math.hypot(hw['p1_world'][0] - hw['p0_world'][0], hw['p1_world'][1] - hw['p0_world'][1])
            d = max(0.0, min(d, L - wmm))
            ux = (hw['p1_world'][0] - hw['p0_world'][0]) / L
            uy = (hw['p1_world'][1] - hw['p0_world'][1]) / L
            cxp = hw['p0_world'][0] + ux * (d + wmm / 2.0)
            cyp = hw['p0_world'][1] + uy * (d + wmm / 2.0)
            openings.append({
                'id': r['id'], 'code': r['code'], 'type': '门' if r['kind'] == 'door' else '窗',
                'wall_id': hw['id'], 'dist': round(d, 1),
                'sill_z': zb, 'w': wmm, 'h': hh,
                'ref_cx': round(cxp, 1), 'ref_cy': round(cyp, 1),
            })

    # 同墙面洞口去重: 大门与采光窗叠在一起时保留面积大的
    # 迭代去重: 单趟去完还可能留下新的重叠对, 跑三轮直到稳定
    dropped = []
    for _pass in range(3):
        keep = []
        for o in openings:
            clash = None
            for k in keep:
                if k['wall_id'] != o['wall_id']:
                    continue
                a0, a1 = k['dist'], k['dist'] + k['w']
                b0, b1 = o['dist'], o['dist'] + o['w']
                if min(a1, b1) - max(a0, b0) > 1.0:
                    clash = k
                    break
            if clash is None:
                keep.append(o)
            elif o['w'] * o['h'] > clash['w'] * clash['h']:
                keep[keep.index(clash)] = o
                dropped.append(clash['id'])
            else:
                dropped.append(o['id'])
        openings = keep
    print('洞口去重剔', len(dropped), sorted(dropped)[:8])

    # 门窗避柱: 洞口平面与柱截面相交就沿墙平移, 最多试 6 次
    col_polys = []
    for c in columns:
        cx, cy = c['center_world']
        col_polys.append((c['id'], cx - c['dx'] / 2.0, cy - c['dy'] / 2.0, cx + c['dx'] / 2.0, cy + c['dy'] / 2.0))
    shifted = 0
    snapped = 0
    for o in openings:
        hw = next(w for w in walls if w['id'] == o['wall_id'])
        L = math.hypot(hw['p1_world'][0] - hw['p0_world'][0], hw['p1_world'][1] - hw['p0_world'][1])
        ux = (hw['p1_world'][0] - hw['p0_world'][0]) / L
        uy = (hw['p1_world'][1] - hw['p0_world'][1]) / L
        for _ in range(12):
            d = o['dist']
            hit = False
            for c in columns:
                cx, cy = c['center_world']
                t = (cx - hw['p0_world'][0]) * ux + (cy - hw['p0_world'][1]) * uy
                if not (d - 100.0 <= t <= d + o['w'] + 100.0):
                    continue
                # 柱心到墙线的法向距离
                nx, ny = -uy, ux
                off = abs((cx - hw['p0_world'][0]) * nx + (cy - hw['p0_world'][1]) * ny)
                if off <= hw['thk'] / 2.0 + max(c['dx'], c['dy']) / 2.0:
                    hit = True
                    break
            if not hit:
                break
            new_d = d + o['w'] + 300.0
            if new_d + o['w'] > L:
                new_d = d - o['w'] - 300.0
            if new_d < 0:
                break
            o['dist'] = round(new_d, 1)
            shifted += 1
            # 仍撞柱: 改按柱距跨中定位(5m 大门对 8m 柱距, 只能落在跨中)
            if hit:
                proj = []
                for c in columns:
                    cx, cy = c['center_world']
                    nx, ny = -uy, ux
                    off = abs((cx - hw['p0_world'][0]) * nx + (cy - hw['p0_world'][1]) * ny)
                    if off > hw['thk'] / 2.0 + max(c['dx'], c['dy']) / 2.0 + 50.0:
                        continue
                    t = (cx - hw['p0_world'][0]) * ux + (cy - hw['p0_world'][1]) * uy
                    proj.append(t)
                proj.sort()
                center = o['dist'] + o['w'] / 2.0
                for i in range(len(proj) - 1):
                    if proj[i] <= center <= proj[i + 1] and proj[i + 1] - proj[i] > o['w'] + 200.0:
                        mid = (proj[i] + proj[i + 1]) / 2.0
                        o['dist'] = round(max(0.0, min(mid - o['w'] / 2.0, L - o['w'])), 1)
                        snapped += 1
                        break
        d = o['dist']
        o['ref_cx'] = round(hw['p0_world'][0] + ux * (d + o['w'] / 2.0), 1)
        o['ref_cy'] = round(hw['p0_world'][1] + uy * (d + o['w'] / 2.0), 1)
    print('门窗避柱平移', shifted, '次 | 跨中定位', snapped, '樘')

    spec = {
        'meta': {'project': 'PJ-A_1S_Declarative', 'building': '1#厂房', 'tag': '1s', 'unit': 'mm',
                 'slab_free': True,
                 'source': 'ub1s-geom-spec + partitions + openings-3d'},
        'levels': LEVELS,
        'baseline_exempt': {'reason': '1# 为钢结构厂房, 无板台账基准; 量以钢构吨位台账 steel-tonnage-1s.csv 对照'},
        'wings': {'world': {'origin': [0.0, 0.0], 'rot_deg': 0.0}},
        'wing_footprints': {'Main': {'wing': 'world', 'poly_local': [
            [-310.0, -180.0], [54100.0, -180.0], [54100.0, 102100.0], [-310.0, 102100.0]]}},
        'columns': columns, 'beams': beams, 'walls': walls, 'openings': openings,
        'slabs': [], 'footings': [], 'raft': [], 'rafts': [], 'cushions': [], 'pool_walls': [],
        'derived_from_footprint': [], 'steps': [],
    }
    json.dump(spec, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('柱 %d | 梁/檩/支撑 %d | 墙 %d | 门窗 %d' % (len(columns), len(beams), len(walls), len(openings)))


if __name__ == '__main__':
    main()
