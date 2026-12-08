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
s.setdefault('meta', {})['wall_split'] = {'masonry': 325.0, 'source': '058 N4: 剔除核心筒后砌体约 325 m3'}
# 2# 门窗: 改按图纸外门窗台账 140 樘 / 895.17 m2(模型 156 樘 550.22 含落幕墙的 33 樘, 防重)
s['meta']['opening_ledger'] = {'count': 140, 'area_m2': 895.17,
                               'note': 'openings.csv 图纸外门窗; 幕墙 823.64 m2 已单列, 不重复计门窗'}
json.dump(s, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('2# 墙分账(砌体 325) + 门窗台账 140 樘/895.17 m2')

# 2# 板: 台账 3D 净方 226.3645 m3(2D 逐片毛方 264.67 是计算量, 扣梁重叠 38.31 后才是造价口径)
p, s = _load('2s')
s.setdefault('meta', {})['slab_net_m3'] = 226.3645
s['meta']['slab_net_source'] = '16-PJ-A交付说明 二: 3D 布尔扣梁净方 226.3645'
json.dump(s, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('2# 板净方覆盖 226.3645 m3')

# 3# 板: 台账 3D 净方 19.3569 m3(含池顶板 10.9828), 管线毛方 26.60 未扣梁
p, s = _load('3s')
s.setdefault('meta', {})['slab_net_m3'] = 19.3569
s['meta']['slab_net_source'] = 'data/ub3s-skeleton-summary.csv TOTAL slabrf_m3'
json.dump(s, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('3# 板净方覆盖 19.3569 m3')

# 8#/9# 梁(059 P1-1): 缺的 3 根必须进 beams 几何, 否则模板跟着漏算(direct 行 formwork=0)
# 按 guard8-beams.csv 的 x0,y0,dx,dy,dz 还原: dx>=dy 判为沿 X, 否则沿 Y
import csv as _csv

_GB = REPO + '/data/guard8-beams.csv'
with io.open(_GB, encoding='utf-8-sig') as _fh:
    _rows = {r['name']: r for r in _csv.DictReader(_fh)}
_MISS = {'Beam1F_KL2_A': 'KL2(2A)', 'Beam1F_KL2_B': 'KL2(2A)', 'Beam1F_L1_W': 'L1(1)_1F'}
for tag in ('8s', '9s'):
    p, s = _load(tag)
    have = {b['id'] for b in s['beams']}
    added = 0
    for nm, code in _MISS.items():
        if nm in have or nm not in _rows:
            continue
        r = _rows[nm]
        x0, y0 = float(r['x0']), float(r['y0'])
        dx, dy, dz = float(r['dx']), float(r['dy']), float(r['dz'])
        z0 = float(r['z0'])
        if dx >= dy:
            p0, p1, thk = [x0, y0], [x0 + dx, y0], dy
        else:
            p0, p1, thk = [x0, y0], [x0, y0 + dy], dx
        s['beams'].append({'id': nm, 'wing': 'main', 'floor': r['floor'],
                           'p0_world': p0, 'p1_world': p1, 'thk': thk,
                           'z0': z0, 'z1': z0 + dz})
        added += 1
    s['direct_quantities'] = [x for x in (s.get('direct_quantities') or []) if x.get('category') != '02结构-梁']
    json.dump(s, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('%s 梁按几何补 %d 根 (总 %d 根)' % (tag, added, len(s['beams'])))

# 8#/9# 台阶字段(060 任务3): 原来写成 _steps/_floors_explicit 下划线私有键, 编译器直接跳过
for tag in ('8s', '9s'):
    p, s = _load(tag)
    moved = 0
    if s.get('_steps'):
        s['steps'] = s.pop('_steps')
        moved = len(s['steps'])
    if s.get('_floors_explicit'):
        s['floors'] = s.pop('_floors_explicit')
    json.dump(s, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('%s 台阶转正 %d 件' % (tag, moved))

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
    '| 全厂 | 钢筋平法解析 | 需平法配筋表, 现按 120 kg/m3 系数 |',
    '| 全厂 | 信息价调差 | 需 market_prices.csv, 未建 |',
]
io.open(REPO + '/data/pending-items.md', 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
print('待补清单 -> data/pending-items.md', len(lines) - 4, '行')
