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

# ---- 2#: 桩基(承台下 400x400, 桩顶坐承台底) ----
p2 = REPO + '/data/ub2s-spec.json'
s2 = json.load(io.open(p2, encoding='utf-8'))
lv2 = s2['levels']
foot_bot = float(lv2.get('foot_bot', -1200.0))
have = {c['id'] for c in s2['columns'] if str(c['id']).startswith('PILE_')}
added = 0
for f in s2.get('footings', []):
    pid = 'PILE_' + f['id']
    if pid in have:
        continue
    c = f.get('center_world') or [(f['poly_world'][0][0] + f['poly_world'][2][0]) / 2.0,
                                  (f['poly_world'][0][1] + f['poly_world'][2][1]) / 2.0]
    s2['columns'].append({
        'id': pid, 'wing': f.get('wing', 'main'), 'center_world': [round(c[0], 1), round(c[1], 1)],
        'dx': 400.0, 'dy': 400.0, 'rot_deg': 0.0,
        'z0': foot_bot, 'z1': round(float(f.get('z0', foot_bot + 400.0)), 1),
    })
    added += 1
json.dump(s2, io.open(p2, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('2# 桩基新增', added, '根 (z %s..承台底)' % foot_bot)

# ---- 1#: 1090 压型钢板下挡墙(四面, 门洞随宿主墙切穿) ----
p1 = REPO + '/data/ub1s-spec.json'
s1 = json.load(io.open(p1, encoding='utf-8'))
walls1 = {w['id']: w for w in s1['walls']}
have_w = {w['id'] for w in s1['walls']}
new_walls, new_ops = [], []
for fac in ('FAC_N', 'FAC_S', 'FAC_E', 'FAC_W'):
    if fac not in walls1:
        continue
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
    '| 3# | 设备房进排风百叶 | 图面无明确位置尺寸 |',
    '| 3# | OI-29 300mm 挡水门槛 | 位置待图 |',
    '| 3# | OI-42 北翼柱下无独基 / OI-43 池盖标高 | 挂账待基础剖面 |',
    '| 全厂 | 钢筋平法解析 | 需平法配筋表, 现按 120 kg/m3 系数 |',
    '| 全厂 | 信息价调差 | 需 market_prices.csv, 未建 |',
]
io.open(REPO + '/data/pending-items.md', 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
print('待补清单 -> data/pending-items.md', len(lines) - 4, '行')
