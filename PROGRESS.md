# 五栋建模与造价 · 现状总表

> 更新 2026-12-08｜写这份的用意: 任何人(含外部审校)直接在本仓看进度, 不用来回传话
> 复跑一条龙见文末「复现命令」, 所有数字都能从 `data/*-spec.json` 重算出来

## 一、五栋状态

| 栋 | 实体数 | 探针判定 | 含税(元) | 单方(元/m²) | 对定稿-3 | 造价闸 |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| 1# 厂房 | 1321 | WARN_BASELINE_ABSENT | 5,204,959.43 | 935.29 | +197.2% | G1/G2/G4 PASS |
| 2# 综合楼 | 1957 | ALL_PASS | 2,019,454.85 | 4310.20 | +24.4% | G1/G2/G4 PASS |
| 3# 门卫室及设备用房 | 152 | WARN_BASELINE_ABSENT | 358,962.08 | 2304.29 | +58.0% | G1/G2/G4 PASS |
| 8# 门卫室 | 77 | WARN_BASELINE_ABSENT | 69,573.33 | 1512.46 | −0.7% | G1/G2/G4 PASS |
| 9# 门卫室 | 77 | WARN_BASELINE_ABSENT | 69,573.33 | 1512.46 | −0.7% | G1/G2/G4 PASS |

- 优邦营山(1#+2#+3#) 合计 **7,583,376.36 元**
- 卓达门卫室(8#+9#) 合计 **139,146.66 元**
- `WARN_BASELINE_ABSENT` 含义: 该栋无板台账基准, 已在 spec 里显式写 `baseline_exempt.reason`, 属「可发包不可签收」
- 2# 是唯一接了真台账的栋: `baseline_status=ok`, 板净方 264.6661 m³ 与台账逐位相符

## 二、差额根因(不归账, 只记事实)

- **1# +197.2%**: 定稿-3 的 1,751,155.03 只是土建增量, 钢构 306.37 t 单列未并; 本管线把 196 柱 / 856 梁檩撑全额计入
- **2# +24.4%**: 板由 8 块碎片改为 33 块整层大板, 5F 补回 93 根框梁(IfcBeam 739 = 框梁 547 + 过梁 192)
- **3# +58.0%**: 消防水池按 `raft_bot=-2900` 落地、池壁 6 段全额进量; 定稿 base 不含围护/屋面
- **8#/9# −0.7%**: 两栋同构, 与定稿几乎重合, 说明小体量这条链是准的

## 三、已做的硬修(带读数)

| 项 | 读数 |
| --- | --- |
2# 连体门 | `OPENING_OVERLAP` 44 对清零, `openings 200→156` |
2# 过梁归桶 | 192 根 `LINTEL_*` 由 slabs 挪入 beams, `SLAB_PURITY` 清零 |
2# 孤儿过梁 | 69 根(洞口删了但过梁还在)清除, 现存 123 根全部有主 |
2# 整层大板 | 新增 `build_2s_slabs.py`, 按板厚分组互斥 + 标准层 mult=2 展开, 板 267.49 m³(+1.07%) / 2086.4 m²(+1.27%) |
2# 地梁拉齐 | 54 处端头吸附到柱中线 |
2# 材质分账 | 核心筒 83 段自动标 concrete(待核), 砼剪力墙 371.32 m³ / 砌体 325.34 m³ |
1# 迁管线 | 由四张 CSV 生成 `ub1s-spec.json`: 柱 196 / 梁檩撑 856 / 墙 153 / 门窗 57 |
1# 门窗口径 | 模型落 57 樘, 造价按图纸台账 136 樘 / 1283.20 m²(`spec.meta.opening_ledger`) |
1# 挡墙 | 四面 1090 高挡墙, 联动门洞 6 樘切穿 |
墙顶裁切 | 按正上方框架梁/板底自动裁切(跳过过梁、不低于洞口顶); 修过一个「裁切跑在洞口解析前」的时序 bug |
门窗-柱相交 | 按 054 第 3 批降级 `WARN[OI-OPENING_COLUMN]`, 进待核, 不挪模型去凑 |

## 四、还没做的(全部登记在 `data/pending-items.md`)

需要图纸坐标才能补, 一律留白不编造:
2# 卫生间降板与反坎、雨篷/空调板、检修口井壁与环梁、栏杆;
3# 设备房百叶、`OI-29` 门槛、`OI-42`、`OI-43`;
全厂 钢筋平法解析(现按 120 kg/m³ 系数)、信息价调差、通用措施费.

## 五、缺价亮灯(五栋同)

1. 钢筋: 按骨架 120 kg/m³ 系数推定, 未做平法解析
2. 屋面保温: 按炉渣混凝土子目假定, 材料牌号未定
3. 木质门: 按复合板门扇假定, 门表规格未逐樘核
4. 主材信息价调差: `market_prices.csv` 未建, 全部按定额基价
5. 通用措施费(脚手架/垂运/超高): 土建子目无措施项, 费率模板未取

## 六、复现命令

```bash
# 定额库(生成件, 不入库)
python tools/quota_db.py --decode-dir data/decode --out data/quota.db --years 2021,2025

# 任选一栋: 编译 -> 算量 -> 清单定额 -> 组价 -> 四闸 + Excel
T=2s; N="2#综合楼"
python tools/ifc_compiler.py --spec data/ub$T-spec.json --out "deliverables/ifc/$N-整栋.ifc"
python tools/qto_engine.py   --spec data/ub$T-spec.json --out data/qto-ledger-$T.json
python tools/boq_mapper.py   --qto data/qto-ledger-$T.json --rules data/mapping_rules.json --quota data/quota.db --year 2025 --out data/boq-ledger-$T.json
python tools/pricing_engine.py --boq data/boq-ledger-$T.json --quota data/quota.db --year 2025 --out data/priced-ledger-$T.json
python tools/cost_audit.py --spec data/ub$T-spec.json --priced data/priced-ledger-$T.json --qto data/qto-ledger-$T.json --boq data/boq-ledger-$T.json --baseline data/ub$T-cost-baseline.json --out-xlsx "deliverables/cost/$N-清单组价.xlsx"

# 看图件
python tools/export_glb.py --ifc "deliverables/ifc/$N-整栋.ifc" --out "deliverables/glb/$N.glb"
```

## 七、产物索引

- 模型: `deliverables/ifc/`(IFC4) 与 `deliverables/glb/`(双击即看)
- 自核: `deliverables/ifc/*.自核.txt`(探针五项 + 类毛量 vs takeoff 净量双口径 + 楼层树)
- 图: `deliverables/qa_png/`(内建四张 + `*_05_axon_full.png` 含构造层轴测)
- 造价: `deliverables/cost/*.xlsx`(分部分项/汇总/对账, 全原生公式)
- 台账: `data/qto-ledger-*.json` → `boq-ledger-*` → `priced-ledger-*`
