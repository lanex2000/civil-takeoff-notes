# 五栋建模与造价 · 现状总表

> 更新 2026-12-08｜任何人(含外部审校)直接在本仓看进度, 不用来回传话
> 复跑见文末命令, 所有数字都能从 `data/*-spec.json` 重算

## 一、五栋状态(项目代号 PJ-A / PJ-B, 不写真实项目名)

| 栋 | 实体 | 探针 | 含税(元) | 建筑面积(m²) | 单方(元/m²) | 对定稿-3 | 造价闸 |
| --- | ---: | --- | ---: | ---: | ---: | ---: | --- |
| 1# 厂房 | 1321 | WARN_BASELINE_ABSENT | 1,050,219.65(土建) | 9601.75 | 109.38 | −40.0% | G1/G2/G4 PASS |
| 2# 综合楼 | 1957 | ALL_PASS | 1,922,177.85 | 2246.23 | 855.74 | +18.4% | G1/G2/G4 PASS |
| 3# 门卫室及设备用房 | 152 | WARN_BASELINE_ABSENT | 358,962.08 | 155.78 | 2304.29 | +58.0% | G1/G2/G4 PASS |
| 8# 门卫室 | 77 | WARN_BASELINE_ABSENT | 69,573.33 | 48.88 | 1423.35 | −0.7% | G1/G2/G4 PASS |
| 9# 门卫室 | 77 | WARN_BASELINE_ABSENT | 69,573.33 | 48.88 | 1423.35 | −0.7% | G1/G2/G4 PASS |

- **1# 钢构单列**: `361.10 t`(台账明细行合计, 已排除 `SIX_SUMMARY`/`TOTAL_AUDIT` 汇总层)按吨位挂 `STEEL` 缺价项, 不进混凝土/模板/钢筋口径; 土建 1,050,219.65 只含挡墙/地坪/门窗
- 单方分母一律取 `spec.meta.gross_floor_area_m2`(建筑面积), 不拿单层占地充数
- `WARN_BASELINE_ABSENT`: 该栋无板台账, spec 已显式写 `baseline_exempt.reason`, 属「可发包不可签收」
- 2# 是唯一接真台账的栋: `baseline_status=ok`, 板净方 264.6661 m³ 与台账逐位相符

## 二、差额根因(记事实, 不归账)

- **1# −40.0%**: 定稿-3 的含钢构总额 1,751,155.03 里, 木管线把 361.10 t 钢构单列缺价(0 元)后土建只剩 105 万
- **2# +18.4%**: 板由 8 块碎片改 33 块整层大板 + 5F 补回 93 根框梁; 墙量走探针同源净方 542.33(不是逐段毛量 696.66)
- **3# +58.0%**: 消防水池按 `raft_bot=-2900` 落地、池壁 6 段全额进量; 定稿 base 不含围护/屋面
- **8#/9# −0.7%**: 两栋同构, 与定稿几乎重合

## 三、口径约定(易错处)

- 砌体墙量: `qto_engine` 逐段相加会把柱/池墙重叠算两遍, 现与探针同源取 union 后净量, 并在 `formula_trace` 留毛量对照
- 梁: `IfcBeam 670 = 框梁 547 + 过梁 123`; 孤儿过梁 0
- 1# 门窗: 模型落 57 樘, 造价按图纸台账 136 樘 / 1283.20 m²(`spec.meta.opening_ledger`)
- 钢构吨位: 优先取台账; 几何法(截面面积×长度)只作校核, 曾因外包方盒算出 1.4 万 t

## 四、已做的硬修

| 项 | 读数 |
| --- | --- |
2# 连体门 | `OPENING_OVERLAP` 44 对清零, `openings 200→156` |
2# 过梁归桶 | 192 根 `LINTEL_*` 由 slabs 挪入 beams |
2# 孤儿过梁 | 69 根清除, 现存 123 根全有主 |
2# 整层大板 | `build_2s_slabs.py`: 板厚分组互斥 + 标准层 mult=2, 板 267.49 m³(+1.07%) |
2# 地梁拉齐 | 54 处端头吸附柱中线 |
2# 材质分账 | 核心筒 83 段自动标 concrete(待核), 砼 371.32 m³ / 砌体 325.34 m³ |
1# 迁管线 | 四张 CSV → `ub1s-spec.json`: 柱 196 / 梁檩撑 856 / 墙 153 / 门窗 57 |
1# 挡墙 | 四面 1090 高挡墙, 联动门洞 6 樘切穿 |
1# 钢构计价 | 不套混凝土 `AE*`/模板/钢筋, 走 `material_only` 单列缺价 |
墙顶裁切 | 按正上方框架梁/板底裁切(跳过过梁、不低于洞口顶) |
门窗-柱相交 | 降级 `WARN[OI-OPENING_COLUMN]` 待核, 不挪模型去凑 |

## 五、待补件(详见 `data/pending-items.md`)

需图纸坐标, 不编造: 2# 卫生间降板与反坎/雨篷/空调板/检修口井壁与环梁/栏杆; 3# 百叶/`OI-29`/`OI-42`/`OI-43`; 全厂钢筋平法解析、信息价调差.

## 六、缺价亮灯

1. 钢筋: 骨架 120 kg/m³ 系数, 未做平法解析
2. 屋面保温: 炉渣混凝土子目假定
3. 木质门: 复合板门扇假定
4. 主材信息价调差: `market_prices.csv` 未建
5. 通用措施费(脚手架/垂运/超高): 费率模板未取
6. 1# 钢构 361.10 t 单价待询价(按 0 元单列, 不进合计)

## 七、复现命令

```bash
python tools/quota_db.py --decode-dir data/decode --out data/quota.db --years 2021,2025

T=2s; N="2#综合楼"
python tools/ifc_compiler.py   --spec data/ub$T-spec.json --out "deliverables/ifc/$N-整栋.ifc"
python tools/qto_engine.py     --spec data/ub$T-spec.json --out data/qto-ledger-$T.json
python tools/boq_mapper.py     --qto data/qto-ledger-$T.json --rules data/mapping_rules.json --quota data/quota.db --year 2025 --out data/boq-ledger-$T.json
python tools/pricing_engine.py --boq data/boq-ledger-$T.json --quota data/quota.db --year 2025 --out data/priced-ledger-$T.json
python tools/cost_audit.py     --spec data/ub$T-spec.json --priced data/priced-ledger-$T.json --qto data/qto-ledger-$T.json --boq data/boq-ledger-$T.json --baseline data/ub$T-cost-baseline.json --out-xlsx "deliverables/cost/$N-清单组价.xlsx"
python tools/export_glb.py     --ifc "deliverables/ifc/$N-整栋.ifc" --out "deliverables/glb/$N.glb"
```

## 八、产物索引

- 模型: `deliverables/ifc/`(IFC4) 与 `deliverables/glb/`(双击即看)
- 自核: `deliverables/ifc/*.自核.txt`
- 图: `deliverables/qa_png/`
- 造价: `deliverables/cost/*.xlsx`(分部分项/汇总/对账, 全原生公式)
- 台账: `data/qto-ledger-*` → `boq-ledger-*` → `priced-ledger-*`
