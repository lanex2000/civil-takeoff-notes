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

# 直录量: 有实测/图纸台账但无几何实体的部位(基础/桩/重型地坪/内隔墙)
# 出处 data/boq-quantity.csv 与 16-PJ-A交付说明.md 7.1, 一律带来源, 不许凭空写数
DIRECT_QUANTITIES = [
    # 模板(059 P0-2): 承台/短柱无几何, 模板按 94 个构件估 —— 承台 4 侧 x 1.4 x 0.9, 短柱 4x0.4x0.97
    # 属 assumed, 待基础详图核; 挡墙模板由墙几何自动算(不进直录)
    # 模板不靠拍脑袋: 用 2# 同类构件的实测含模量类比(2# 独基 97.20/33.534=2.899, 柱 735.35/90.02=8.169)
    # 承台/短柱/垫层/地坪/散水已按 060 建成真几何, 不再直录(避免重复计)
    {'category': '01基础-灌注桩', 'unit': 'm3', 'qty': 235.2425,
     'source': 'boq-quantity.csv 1#/灌注桩 78 根 D800x6m', 'note': '水下混凝土灌注体积'},
    {'category': '01基础-桩成孔', 'unit': 'm', 'qty': 468.0,
     'source': '78 根 x 6 m 折算', 'note': '成孔长度, 供 AC0078 按 10m 计'},
    {'category': '01基础-垫层', 'unit': 'm3', 'qty': 951.1723,
     'source': '9511.72 m2 x 100 mm', 'note': '重型地坪 C15 垫层'},

    {'category': '06内部-金刚砂面层', 'unit': 'm2', 'qty': 9511.72,
     'source': '9511.72 m2 地坪面积', 'note': '金刚砂耐磨面层单列(西南 18J812-7-1)'},
    {'category': '07室外-散水', 'unit': 'm3', 'qty': 47.5656,
     'source': '396.38 m2 x 120 mm', 'note': '室外散水'},
    # 重型地坪 Φ6@250 单层双向钢筋网: 9511.72 m2 x 8 m/m2 x 0.222 kg/m = 16.8928 t
    # 单层双向 = X 向 4 m/m2 + Y 向 4 m/m2 共 8 m/m2; 曾误按 4 m/m2 砍半, 2026-12-09 已回滚
    {'category': '05装饰-抹灰', 'unit': 'm2', 'qty': 2787.60,
     'source': '内隔墙 348.78 m x 4.0 m x 2 面', 'note': '双面抹灰, 与内隔墙同源'},
    {'category': '06内部-地坪钢筋网', 'unit': 't', 'qty': 16.8928,
     'source': '9511.72 m2 x 8 m/m2 x 0.222 kg/m', 'note': 'Φ6@250 双向, 西南 18J812-7-1 地坪做法'},
    # 内隔墙不在此直录: 模型 partitions 已出 03围护-墙 1323.72 m3(inner 200 厚 153 段),
    # Neon 的 278.76 m3 是"原造价未含"的增量, 直录会与模型重复计
]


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


def section_area_mm2(sec):
    """截面面积(mm2): 按型钢类别算, 不再拿外包方盒当实心(那会把 361t 算成 1.4 万 t)"""
    sec = (sec or '').upper().strip()
    nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', sec)]
    if not nums:
        return 200.0 * 200.0 * 0.2
    if sec.startswith('PIPE') and len(nums) >= 2:
        d, t = nums[0], nums[1]
        return math.pi * t * (d - t)
    if sec.startswith('ROD'):
        d = nums[0]
        return math.pi * d * d / 4.0
    if sec.startswith('2L') and len(nums) >= 2:
        a, t = nums[0], nums[1]
        return 2.0 * ((a + (a - t)) * t)
    if sec[:1] in ('C', 'Z') and len(nums) >= 4:
        h, b, c, t = nums[0], nums[1], nums[2], nums[3]
        return (h + 2 * b + 2 * c) * t
    if len(nums) >= 4:
        h, b, tw, tf = nums[0], nums[1], nums[2], nums[3]
        return 2.0 * b * tf + max(0.0, h - 2.0 * tf) * tw
    if len(nums) >= 2:
        return nums[0] * nums[1] * 0.2
    return nums[0] * nums[0] * 0.2


def xyz(s):
    a, b, c = s.split(';')
    return float(a), float(b), float(c)


def steel_tonnage_from_ledger():
    """台账只取明细行: SIX_SUMMARY(六大类小计) 与 TOTAL_AUDIT(总表) 是汇总层, 一起加会三倍计"""
    total = 0.0
    with io.open(REPO + '/data/steel-tonnage-1s.csv', encoding='utf-8-sig') as fh:
        for r in csv.DictReader(fh):
            if r['group'] in ('SIX_SUMMARY', 'TOTAL_AUDIT'):
                continue
            try:
                total += float(r['weight_t'])
            except (TypeError, ValueError):
                continue
    return round(total, 2)


STEEL_T = steel_tonnage_from_ledger()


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
                    'dx': w, 'dy': h, 'rot_deg': 0.0, 'steel': True,
                    'kg_per_m': round(section_area_mm2(r['section']) * 7.85e-3, 3),
                    'z0': round(min(z0, z1), 1), 'z1': round(max(z0, z1), 1),
                })
            else:
                beams.append({
                    'id': mid + '_' + el, 'wing': 'world', 'floor': '1F' if min(z0, z1) < 12000 else 'RF',
                    'p0_world': [round(x0, 1), round(y0, 1)], 'p1_world': [round(x1, 1), round(y1, 1)],
                    'thk': max(h, 60.0), 'z0': round(min(z0, z1), 1), 'z1': round(max(z0, z1) + max(h, 100.0), 1),
                    'section': r['section'], 'note': r['note'][:40], 'steel': True,
                    'kg_per_m': round(section_area_mm2(r['section']) * 7.85e-3, 3),
                })

    # 外墙围护: 054 第3批要求"勒脚+挡墙+压型钢板"三段复合. 本版先按整面墙建(一樘门要穿过三段,
    # 拆段会让门窗标高越界), 分段构造留给 stacked_walls 二版
    FX0, FX1, FY0, FY1 = -310.0, 54100.0, -180.0, 102100.0
    FAC_TOP = -150.0 + 1090.0  # 四面 1090 高 240 厚挡墙(054 第3批)
    walls = [
        {'id': 'FAC_S', 'wing': 'world', 'kind': 'outer', 'p0_world': [FX0, FY0], 'p1_world': [FX1, FY0], 'thk': 240.0, 'z0': -150.0, 'z1': FAC_TOP},
        {'id': 'FAC_N', 'wing': 'world', 'kind': 'outer', 'p0_world': [FX0, FY1], 'p1_world': [FX1, FY1], 'thk': 240.0, 'z0': -150.0, 'z1': FAC_TOP},
        {'id': 'FAC_W', 'wing': 'world', 'kind': 'outer', 'p0_world': [FX0, FY0], 'p1_world': [FX0, FY1], 'thk': 240.0, 'z0': -150.0, 'z1': FAC_TOP},
        {'id': 'FAC_E', 'wing': 'world', 'kind': 'outer', 'p0_world': [FX1, FY0], 'p1_world': [FX1, FY1], 'thk': 240.0, 'z0': -150.0, 'z1': FAC_TOP},
    ]
    walls_deferred = []
    with io.open(PART, encoding='utf-8-sig') as fh:
        for i, r in enumerate(csv.DictReader(fh), 1):
            kind, thk = r['kind'], float(r['thk'])
            p0 = [float(r['x1']), float(r['y1'])]
            p1 = [float(r['x2']), float(r['y2'])]
            if kind == 'outer' and thk <= 200.0:
                # 外围护 200 厚段: 立面图未给砌体高度(可能只是压型钢板墙裙), 按 0 计并登记待图
                # 若全额按 12m 檐高算会虚高约 18 万, 见 057 任务1
                walls_deferred.append({'id': 'W1S_%03d' % i, 'length_m': round(math.hypot(p1[0] - p0[0], p1[1] - p0[1]) / 1000.0, 3),
                                       'thk': thk, 'reason': '外围护 200 厚段砌体高度待立面图'})
                continue
            walls.append({
                'id': 'W1S_%03d' % i, 'wing': 'world', 'kind': kind,
                'p0_world': p0, 'p1_world': p1, 'thk': thk,
                'z0': -150.0,
                # 内隔墙 4.0 m: 17-PJ-A 与本文件 030 实测 278.76 m3 反算一致
                # (348.78 m 长 x 4.0 m x 0.2 m = 279.03 m3); 挡墙按 1090 高
                'z1': -150.0 + 4000.0 if kind == 'inner' else FAC_TOP,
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
            # 门窗位置以图纸实测中心为准(054 第3批口径), 只沿法向贴墙, 不沿墙挪
            d = hit[2] - wmm / 2.0
            L = math.hypot(hw['p1_world'][0] - hw['p0_world'][0], hw['p1_world'][1] - hw['p0_world'][1])
            d = max(0.0, min(d, L - wmm))
            ux = (hw['p1_world'][0] - hw['p0_world'][0]) / L
            uy = (hw['p1_world'][1] - hw['p0_world'][1]) / L
            openings.append({
                'id': r['id'], 'code': r['code'], 'type': '门' if r['kind'] == 'door' else '窗',
                'wall_id': hw['id'], 'dist': round(d, 1),
                'sill_z': zb, 'w': wmm, 'h': hh,
                'ref_cx': round(x, 1), 'ref_cy': round(y, 1),  # 图纸实测中心, 不做二次加工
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

    # 门窗一律用图纸实测中心(ref 即 csv 的 x_mm/y_mm), 不沿墙平移、不跨中定位;
    # 压柱属于图纸事实, 由探针降级为 WARN 进待核清单(054 第3批口径)

    # --- 060 任务1-2: 基础/短柱/地坪/散水按传力链建真几何(不再只写 direct 数字) ---
    # 94 根基地钢柱(z0<=-300) x 每根 2.4902 m3 承台 = 234.08; 短柱 0.4x0.4x0.974
    # 承台顶 = 柱脚(-300) - 短柱高 0.974 = -1274; 承台高 1.107 -> z0 = -2381; 垫层 100 厚外扩 100
    CAP_TOP, CAP_H, COL_H, PAD_T, PAD_EXT = -1274.0, 1107.0, 974.0, 100.0, 100.0
    footings, cushions, short_cols = [], [], []
    for i, c in enumerate([c for c in columns if float(c['z0']) <= -300.0], 1):
        cx, cy = c['center_world']
        fid = 'F1S_%02d' % i
        # 承台 + 短柱做成两阶基础: 上阶短柱顶 -300 正好托住钢柱脚, 探针才不会判悬空
        footings.append({'id': fid, 'wing': 'world', 'center_world': [cx, cy],
                         'steps': [{'dx': 1500.0, 'dy': 1500.0, 'h': CAP_H},
                                   {'dx': 400.0, 'dy': 400.0, 'h': COL_H}],
                         'z_top': -300.0, 'cushion_ext': PAD_EXT, 'cushion_thk': PAD_T})
        # 垫层不用手写: footings 的 cushion_ext/cushion_thk 会自动派生 F1S_xx_Cushion

    # 地坪与散水用 derived_from_footprint 派生(spatial_core 只认这个入口, 直接写 floors/aprons 数组会被忽略)
    derived = [
        {'id': 'FLR_MAIN', 'kind': 'floor_layer', 'footprint_id': 'Main', 'z0': -200.0, 'z1': 0.0},
        {'id': 'AP1S', 'kind': 'apron', 'footprint_id': 'Main', 'z0': -270.0, 'z1': -150.0},
    ]

    spec = {
        'meta': {'project': 'PJ-A_1S_Declarative', 'building': '1#厂房', 'tag': '1s', 'unit': 'mm',
                 'slab_free': True,
                 'gross_floor_area_m2': 9601.75,  # 厂房总建筑面积, 单方造价分母(056 P0)
                 'steel_tonnage_t': STEEL_T,       # 钢构台账明细行合计(排除 SIX_SUMMARY / TOTAL_AUDIT 汇总层), 几何法只作校核
                 'source': 'ub1s-geom-spec + partitions + openings-3d',
                 # 造价对账口径: 门窗面积按图纸门窗表, 不按模型里落得下的樘数
                 'opening_ledger': {'count': 136, 'area_m2': 1283.20,
                                    'note': '图纸门窗表口径; 模型只落 57 樘(宿主墙与去重所致), 组价按本台账'}},
        'levels': LEVELS,
        'baseline_exempt': {'reason': '1# 为钢结构厂房, 无板台账基准; 量以钢构吨位台账 steel-tonnage-1s.csv 对照'},
        'wings': {'world': {'origin': [0.0, 0.0], 'rot_deg': 0.0}},
        # 060 任务1-1: 外廓扩到全跨(原被截在 X=54.1m, 右半跨 45m 露天)
        'wing_footprints': {'Main': {'wing': 'world', 'poly_local': [
            [-310.0, -180.0], [99410.0, -180.0], [99410.0, 102100.0], [-310.0, 102100.0]]}},
        'columns': columns + short_cols, 'beams': beams, 'walls': walls, 'openings': openings,
        'slabs': [], 'footings': footings, 'raft': [], 'rafts': [], 'cushions': [],
        'pool_walls': [], 'derived_from_footprint': derived, 'steps': [],
        'direct_quantities': DIRECT_QUANTITIES,
        'walls_deferred': walls_deferred,
    }
    json.dump(spec, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('柱 %d | 梁/檩/支撑 %d | 墙 %d | 门窗 %d' % (len(columns), len(beams), len(walls), len(openings)))


if __name__ == '__main__':
    main()
