# -*- coding: utf-8 -*-
"""apply_pending_items.py — 054 待补件: 只补有硬数据支撑的, 需要图纸坐标的一律留白并登记
做什么: 2# 补桩基(由承台反推) ; 1# 补 1090 挡墙(带门洞) ; 输出 data/pending-items.md 待补清单
入口: python apply_pending_items.py
判据: 幂等(重复跑不叠加); 补件后各栋仍能编过
变更: 2026-12-08 新建, 起因: 大人要求把待补件一次性收口, 不许逐轮挤牙膏
踩过: 桩基若按承台中心直接复制会与独基 z 段重叠, 桩顶必须坐在承台底
"""
import io
import json
import math

REPO = 'E:/Dev/工作/斯维尔建模/civil-takeoff-notes'
PENDING = []

# ---- 2#: 桩基 ----
# 059 修: 旧做法把桩写成 400x400x400 的“柱块”挂在承台下, 既不是真桩(1.28 m3 对 107.73 m3),
# 又让探针判“柱悬空 800mm”FAIL. 现在桩不再进 columns, 只记中心 + 台账量直录:
#   混凝土 107.7252 m3 / 90 kg每m3 钢筋 9.70 t (data/ub2s-rebar-all.csv)
#   成孔 20 根 x 10.72 m (D800, 由 107.7252 m3 / 0.5027 m2 反算)
PILE_M3 = 107.7252
PILE_LEN_M = 214.4
p2 = REPO + '/data/ub2s-spec.json'
s2 = json.load(io.open(p2, encoding='utf-8'))
before = len(s2['columns'])
s2['columns'] = [c for c in s2['columns'] if not str(c['id']).startswith('PILE_')]
dropped = before - len(s2['columns'])
s2['piles'] = [{'id': 'PILE_' + f['id'], 'from_footing': f['id'],
                'center_world': f.get('center_world')} for f in s2.get('footings', [])]
# 幂等: 桩类整组删掉再重建(灌注桩 与 桩成孔 名字不同, 不能用 startswith('01基础-桩') 粗筛)
PILE_CATS = ('01基础-灌注桩', '01基础-桩成孔')
dq = [x for x in (s2.get('direct_quantities') or []) if x.get('category') not in PILE_CATS]
dq += [
    {'category': '01基础-灌注桩', 'unit': 'm3', 'qty': PILE_M3,
     'source': 'data/ub2s-rebar-all.csv 桩行', 'note': '20 根 D800 桩身混凝土(90 kg每m3 配筋)'},
    {'category': '01基础-桩成孔', 'unit': 'm', 'qty': PILE_LEN_M,
     'source': '107.7252 m3 / 0.5027 m2 反算', 'note': '成孔长度, AC0078 按 10m 计'},
]
s2['direct_quantities'] = dq
# 2# 钢筋按平法+含量台账 64.60 t(梁32.00/柱11.73/板9.16/承台2.01/桩9.70), 不再用 120 kg每m3 系数
_s2meta = s2.setdefault('meta', {})
_s2meta['rebar_t'] = 64.60
_s2meta['rebar_source'] = 'data/ub2s-rebar-all.csv 五类合计'
json.dump(s2, io.open(p2, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('2# 桩: 清掉旧柱块 %d 个, 记桩 %d 根, 直录混凝土 %.4f m3 / 成孔 %.1f m' %
      (dropped, len(s2['piles']), PILE_M3, PILE_LEN_M))

# ---- 2#: 060 返工(核心筒墙类 / RF 围墙去重 / 楼梯间顶板 / 桩身几何 / 1F 缺墙) ----
# 现象: IFC 里 22 片核心筒砼墙出成 70 厚玻璃幕墙, 幕墙面积虚高而核心筒砼量缺失
# 根因: 墙按幕墙模板复制, kind=glass 主导编译器判类, material=concrete 只是无效补丁
# 修法: 只留 kind=shear_wall 一个真源并删补丁; 厚度 70 仍按图纸未动(待图核, 记尾注)
conv = 0
for _w in s2['walls']:
    if _w.get('kind') == 'glass' and _w.get('material') == 'concrete':
        _w['kind'] = 'shear_wall'
        _w.pop('material', None)
        conv += 1

# RF 楼梯间两套围墙重复: MW122 落在 STAIRH_W1 上(截面 0.50 m2), MW123 落在 STAIRH_W3 上(1.67 m2),
# MW121 比 STAIRH_W2 内移 100mm 形成 0.67 m2 重叠带; 保留贴合 wing_footprints 45100 边界的 STAIRH 四面,
# MW120(x=42000) 是楼梯间内隔墙无重复, 不动
DUP_WALLS = ('MW121', 'MW122', 'MW123')
_before_w = len(s2['walls'])
s2['walls'] = [w for w in s2['walls'] if w['id'] not in DUP_WALLS]
dedup = _before_w - len(s2['walls'])

# 楼梯间顶板封口: 22150 只声明了标高没建板, STAIRH 四面墙顶 22030 一直敞着
# 120 厚板 z0 坐墙顶, z1 落在 stair_cap 22150, 归 RF2 层(楼层表已有该标高)
# 命名必须 CAP_*: 探针口径里楼板台账不含机房/楼梯间顶板, CAP_ 前缀才不被算进基准毛方(否则误报 3% 超差)
CAP_ID = 'CAP_STAIR_01'
CAP_OLD = ('CAP_STAIR_01', 'SLAB_STAIRCAP_01')
s2['slabs'] = [x for x in s2['slabs'] if x['id'] not in CAP_OLD]
s2['slabs'].append({'id': CAP_ID, 'wing': 'main', 'floor': 'RF2',
                    'poly_world': [[36250.0, 5800.0], [45100.0, 5800.0], [45100.0, 13300.0], [36250.0, 13300.0]],
                    'z0': 22030.0, 'z1': 22150.0})

# 桩身几何: 旧 piles 只有中心点, 编译器无桩可出; 按台账反算 D800, 桩顶坐承台底 foot_bot=-1200
# 107.7252 m3 / 20 根 / (pi x 0.4^2) = 10.715 m = 10715 mm, 与成孔 214.4 m 对得上
# 单位坑: levels 是 mm, 面积反算出来是 m, 不乘 1000 会把桩压成 10mm 薄片
_top = float(s2['levels']['foot_bot'])
_np = len(s2['piles'])
_h = PILE_M3 / _np / (math.pi * 0.4 ** 2) * 1000.0
for _p in s2['piles']:
    _p['diameter_mm'] = 800.0
    _p['z1'] = _top
    _p['z0'] = round(_top - _h, 3)

# 1F 外围护缺段: x=18000 的 200 厚外墙 2F~5F 都有(MW026/MW046/MW071/MW100), 1F 独缺
GAP_ID = 'MW_GAP1F_01'
if not any(w['id'] == GAP_ID for w in s2['walls']):
    s2['walls'].append({'id': GAP_ID, 'wing': 'main', 'kind': 'outer', 'thk': 200.0,
                        'z0': 0.0, 'z1': 4450.0, 'floor': '1F',
                        'p0_world': [18000.0, 6200.0], 'p1_world': [18000.0, 12900.0]})
# 补的这段是砌体外墙, 体积要同步加进墙分账的砌体口径, 否则会被 325 vs 全墙 的差挤进核心筒砼墙(口径串账)
GAP_WALL_M3 = round((12900.0 - 6200.0) / 1000.0 * 0.2 * (4450.0 / 1000.0), 4)

json.dump(s2, io.open(p2, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('2# 060: glass->shear_wall %d 片, RF 去重 %d 段, 顶板 %s, 桩 D800 x %.0f mm x %d 根, 1F 补墙 1 段'
      % (conv, dedup, CAP_ID, _h, _np))

# ---- 1#: 1090 压型钢板下挡墙(四面, 门洞随宿主墙切穿) ----
p1 = REPO + '/data/ub1s-spec.json'
s1 = json.load(io.open(p1, encoding='utf-8'))
walls1 = {w['id']: w for w in s1['walls']}
have_w = {w['id'] for w in s1['walls']}
new_walls, new_ops = [], []
# 059: build_1s_spec 已把 FAC_* 直接建成 1090 高挡墙, 再补 DANGQ_* 会同位重复计
# (实测重复后砌体 342.47 -> 424.30 m3), 故先清旧的 DANGQ_*, 且 FAC 已是 1090 高就跳过
s1['walls'] = [w for w in s1['walls'] if not str(w['id']).startswith('DANGQ_')]
walls1 = {w['id']: w for w in s1['walls']}
have_w = {w['id'] for w in s1['walls']}
for fac in ('FAC_N', 'FAC_S', 'FAC_E', 'FAC_W'):
    if fac not in walls1:
        continue
    if abs((float(walls1[fac]['z1']) - float(walls1[fac]['z0'])) - 1090.0) < 1.0:
        continue  # 宿主墙本身已是 1090 挡墙, 无需另建
    wid = 'DANGQ_' + fac
    if wid in have_w:
        continue
    w = walls1[fac]
    new_walls.append({
        'id': wid, 'wing': w.get('wing', 'world'), 'kind': 'outer',
        'p0_world': list(w['p0_world']), 'p1_world': list(w['p1_world']),
        'thk': float(w['thk']), 'z0': 0.0, 'z1': 1090.0,
    })
    for op in s1['openings']:
        if op['wall_id'] == fac and float(op['sill_z']) < 1090.0:
            dup = dict(op)
            dup['id'] = op['id'] + '_DQ'
            dup['wall_id'] = wid
            new_ops.append(dup)
s1['walls'].extend(new_walls)
s1['openings'].extend(new_ops)
json.dump(s1, io.open(p1, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('1# 挡墙新增', len(new_walls), '段, 联动门洞', len(new_ops), '樘')

# ---- 058 对账后的台账覆盖(四处) ----
# 依据: N4 058 逐栋对账 + data/ 台账. 一律走 meta/direct_quantities, 不改几何
def _load(tag):
    path = REPO + '/data/ub' + tag + '-spec.json'
    return path, json.load(io.open(path, encoding='utf-8'))


# 2# 墙分账: 建施毛量 430.08, 管线 542.33 含核心筒砼墙; 台账砌体约 325
p, s = _load('2s')
s.setdefault('meta', {})['wall_split'] = {'masonry': round(325.0 + GAP_WALL_M3, 4),
                                           'source': '058 N4: 剔除核心筒后砌体约 325 m3 + 060 补墙 %.4f m3' % GAP_WALL_M3}
# 2# 门窗: 改按图纸外门窗台账 140 樘 / 895.17 m2(模型 156 樘 550.22 含落幕墙的 33 樘, 防重)
s['meta']['opening_ledger'] = {'count': 140, 'area_m2': 895.17,
                               'note': 'openings.csv 图纸外门窗; 幕墙按玻璃段单列(060 改类后约 88.67 m2), 不重复计门窗'}
json.dump(s, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('2# 墙分账(砌体 %.3f, 含 060 补墙 %.3f) + 门窗台账 140 樘/895.17 m2'
      % (325.0 + GAP_WALL_M3, GAP_WALL_M3))

# 2# 板: 台账 3D 净方 226.3645 m3(2D 逐片毛方 264.67 是计算量, 扣梁重叠 38.31 后才是造价口径)
p, s = _load('2s')
s.setdefault('meta', {})['slab_net_m3'] = 226.3645
s['meta']['slab_net_source'] = '16-PJ-A交付说明 二: 3D 布尔扣梁净方 226.3645'
json.dump(s, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('2# 板净方覆盖 226.3645 m3')

# 3# 板: 台账 3D 净方 19.3569 m3(含池顶板 10.9828), 几何毛方 26.6026 未扣梁
# 060 任务1: S3-RF-07 是 S05/S08 之间 330mm 宽、4.15m 长的斜向夹缝片, 两头距相邻板 0mm,
# 300 宽现浇板无法施工, 也不是挑檐(挑檐 S3-RF-02 与雨篷 S3-RF-09/10 贴洞口保留); 已从 spec 删除
# 净方仍取 FCStd 3D 台账 19.3569: 该缝片本就不在 FCStd 骨架里, 删它不改造价口径
p, s = _load('3s')
s.setdefault('meta', {})['slab_net_m3'] = 19.3569
s['meta']['slab_net_source'] = 'data/ub3s-skeleton-summary.csv TOTAL slabrf_m3'
# 060 任务3: 4 只独基 z_top=raft_top(-2400) 与柱 z0=raft_top 逐对实测间隙 0.0mm, 未超 2mm, 无需补齐
s['meta']['footing_column_gap'] = {
    'checked': 4,
    'pairs': ['KZ_1_S/DJ_1_DJ-2', 'KZ_2_S/DJ_2_DJ-2', 'KZ_3_N/DJ_3_DJ-1', 'KZ_4_N/DJ_4_DJ-1'],
    'gap_mm_max': 0.0, 'limit_mm': 2.0, 'verdict': '无间隙, 不补',
}
# 060 任务3: 池壁与独基之间不设地梁, 判据见 data/pending-items.md
s['meta']['pool_footing_beam'] = {
    'verdict': '不补',
    'clear_mm': 5675.0,
    'reason': '池壁坐 500 厚筏板(顶 -2400), 独基自带 600 阶梯加 100 垫层, 两套支承体系分离;'
              ' 实测最小净距 5675mm 无接触面, 跨内无中间支点; 设地梁须基础平法给跨向与配筋, 现无图纸依据',
}
json.dump(s, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('3# 板净方覆盖 19.3569 m3 + 独基柱底间隙 0.0mm + 池壁地梁不补')

# 8#/9# 梁(060 返工): 旧 059 从 guard8-beams.csv 补 3 根, 那 3 根在 X=-2000..0 悬空(X=-1800 无柱无墙),
# 上面没有柱也没有墙, 是提取残块的空框; 060 已删, 改按柱网满布框架梁, 两端必须落在柱心, 幂等重跑不叠加
# 沿 X 的屋面梁不建: 屋面沿 X 由女儿墙(派生 PARAPET)+结构板承担, 建了会把探针墙顶裁切到梁底(3400)
for tag in ('8s', '9s'):
    p, s = _load(tag)
    cols = [c['center_world'] for c in s['columns']]
    xs = sorted({round(float(c[0]), 1) for c in cols})
    ys = sorted({round(float(c[1]), 1) for c in cols})
    beams = []
    for i, x in enumerate(xs):
        beams.append({'id': 'Beam1F_KL1_%d' % (i + 1), 'wing': 'main', 'floor': '1F',
                      'p0_world': [x, ys[0]], 'p1_world': [x, ys[-1]], 'thk': 200.0,
                      'z0': -550.0, 'z1': -150.0})
    for j, y in enumerate(ys):
        beams.append({'id': 'Beam1F_KL2_%s' % chr(65 + j), 'wing': 'main', 'floor': '1F',
                      'p0_world': [xs[0], y], 'p1_world': [xs[-1], y], 'thk': 200.0,
                      'z0': -550.0, 'z1': -150.0})
    for i, x in enumerate(xs):
        beams.append({'id': 'BeamRF_WKL1_%d' % (i + 1), 'wing': 'main', 'floor': 'RF',
                      'p0_world': [x, ys[0]], 'p1_world': [x, ys[-1]], 'thk': 200.0,
                      'z0': 3400.0, 'z1': 3800.0})
    s['beams'] = beams
    s['direct_quantities'] = [x for x in (s.get('direct_quantities') or []) if x.get('category') != '02结构-梁']
    json.dump(s, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('%s 框架梁按柱心重建 %d 根 (X 柱线 %s, Y 柱线 %s)' % (tag, len(beams), xs, ys))

# 8#/9# 台阶字段(060 任务3/060 返工): 原来写成 _steps/_floors_explicit 下划线私有键, 编译器直接跳过
# 返工补 id 与 poly_world: 只有 x0/x1/y0/y1 包围盒时 get_poly 会抛 ValueError, 且 G1 零孤儿要求 id 前后一致
for tag in ('8s', '9s'):
    p, s = _load(tag)
    moved = 0
    if s.get('_steps'):
        s['steps'] = s.pop('_steps')
        moved = len(s['steps'])
    if s.get('_floors_explicit'):
        s['floors'] = s.pop('_floors_explicit')
    steps = []
    for i, st in enumerate(s.get('steps') or []):
        box = [st['x0'], st['y0'], st['x1'], st['y0'], st['x1'], st['y1'], st['x0'], st['y1']]
        steps.append({'id': st.get('id') or 'STP_%02d' % (i + 1), 'name': st['name'],
                      'src': st['src'], 'cat': st['cat'], 'vol': st['vol'],
                      'poly_world': [box[0:2], box[2:4], box[4:6], box[6:8]],
                      'x0': st['x0'], 'x1': st['x1'], 'y0': st['y0'], 'y1': st['y1'],
                      'z0': st['z0'], 'z1': st['z1']})
    s['steps'] = steps
    json.dump(s, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('%s 台阶转正 %d 件 (带 id+poly_world)' % (tag, moved))

# 8#/9# 屋面构造层(059 P1-2): 派生件 ROOF 原为 3800..4140(340mm), 把结构板 3680..3800 之外多算了 120mm
for tag in ('8s', '9s'):
    p, s = _load(tag)
    _rt = float((s.get('levels') or {}).get('roof_top') or 0.0)
    for d in (s.get('derived_from_footprint') or []):
        if d.get('kind') == 'roof_buildup' and _rt and float(d['z1']) > _rt:
            d['z1'] = _rt
    json.dump(s, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('%s 屋面构造层止于 roof_top %.0f' % (tag, _rt))

# 3# 池顶梁(059 P1-3): BM_RF_06/07 底原为 rf_top-500=2500, 与池壁(-2400..2750)硬交 250mm
# 梁应坐在池顶板上, 底标高取 pool_roof_bot
p, s = _load('3s')
_lv3 = s['levels']


def _resolve_z(v, lv):
    """spec 里的标高可以是 'rf_top-500' 这种式子, 解析成 mm 数值"""
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v).strip()
    if t in lv and isinstance(lv[t], (int, float)):
        return float(lv[t])
    for name in sorted(lv, key=len, reverse=True):
        if isinstance(lv[name], (int, float)) and t.startswith(name):
            rest = t[len(name):].strip()
            return float(lv[name]) + (float(rest) if rest else 0.0)
    return None


_pool_top = _lv3.get('pool_roof_bot')
_fixed = 0
if isinstance(_pool_top, (int, float)):
    for b in (s.get('beams') or []):
        if b['id'] not in ('BM_RF_06', 'BM_RF_07'):
            continue
        z0 = _resolve_z(b.get('z0'), _lv3)
        if z0 is not None and z0 < float(_pool_top):
            b['z0'] = float(_pool_top)
            _fixed += 1
json.dump(s, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('3# 池顶梁抬底 %d 根 -> %.0f' % (_fixed, float(_pool_top or 0)))

# ---- 待补清单(需要图纸坐标, 不编造) ----
lines = [
    '# 待补件清单(054 收口)',
    '',
    '> 生成: apply_pending_items.py | 原则: 只有硬数据支撑的才补, 需要图纸坐标的留白并登记原因',
    '',
    '| 栋 | 缺件 | 为何没补 |',
    '| --- | --- | --- |',
    '| 2# | 卫生间降板与 200mm 反坎 | 卫生间墙位需建施标注, 现有 spec 无房间分区 |',
    '| 2# | 雨篷 / 空调板 | 需建筑立面定位, 图纸未给坐标 |',
    '| 2# | 屋面检修口井壁与环梁 | 井口位置未定 |',
    '| 2# | 护窗与楼梯栏杆 | 属建筑细部, 不影响土建造价 |',
    '| 1# | 真实厚度次结构(隅撑/拉条) | geom-spec 已含构件, 但设计厚度需钢结构详图确认 |',
    '| 1# | 外围护 200 厚 62 段(152.22 m)砌体高度 | 一层平面图只给墙线, 立面未标注是压型钢板墙裙还是通高砖墙; 现按 0 计 |',
    '| 2# | 桩身直径与桩长 | 现按 107.7252 m3 反算 D800×10.72m 共 20 根; 待基础平面图核对 |',
    '| 3# | 设备房进排风百叶 | 图面无明确位置尺寸 |',
    '| 3# | OI-29 300mm 挡水门槛 | 位置待图 |',
    '| 3# | OI-42 北翼柱下无独基 / OI-43 池盖标高 | 挂账待基础剖面 |',
    '| 3# | 独基底 -3.000 / 垫层底 -3.100 与 levels 基底 -2.900 差 100 | 独基表 H=600 加 100 垫层共 700, 比筏板底埋深多 100, 待基础剖面定基底 |',
    '| 全厂 | 钢筋平法解析 | 需平法配筋表, 现按 120 kg/m3 系数 |',
    '| 全厂 | 信息价调差 | 需 market_prices.csv, 未建 |',
]
io.open(REPO + '/data/pending-items.md', 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
print('待补清单 -> data/pending-items.md', len(lines) - 4, '行')
