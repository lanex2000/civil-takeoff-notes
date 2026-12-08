# civil-takeoff-notes

土建建模与算量的技术交底件,去名化后公开,供外部模型做方案复核.

范围.DWG/DXF 取数 → FreeCAD 无头管线 → 五栋整栋 FCStd → 清单与造价 → 交付包.
判定原则.凡报出去的数字必须能指到 `data/` 台账;指不到的写「未验」.

## 一 目录约定

| 路径 | 放什么 |
|---|---|
| `16-PJ-A交付说明.md` | 对外交付说明(50 段 2 表) |
| `17-接手与重建记录.md` | 3# 重建读数、待图四条、工艺教训、其余四栋与交付口径 |
| `data/` | 唯一可复算真源(CSV) |
| `tools/` | 现役脚本: 发布闸/验盘/无头编译/造价五段;历史建模脚本已归档 `tools/_archive/` |
| `dialog/` | 对话留痕 001~021 |
| `docs-archive/` | 技术专题 01~15 与外部复核原件,只读留档(旧手册与旧详版已删) |
| `deliverables/` | 对外可读交付物: `dxf/` 转换图纸 5 张、`ifc/` 四栋 IFC4 + 自核、`manifest.json` 校验清单与读法 |

## 二 五栋现状(2026-12-08 收官; 每栋只认唯一格式)

| 栋 | 唯一格式 | 实体 | 状态 |
|---|---|---:|---|
| 1#厂房 | `.FCStd` | 266 | 无头封版: 轴网与基础(含 78 根灌注桩单体)隐藏, 玻璃 5 件 70% 透明 |
| 2#综合楼 | `.ifc` | 1819 | `ALL_PASS`: 外门窗 141/141, 内门 84, 梁 832(含门窗过梁 186, 已从板池迁出), 板 274(268 片, 四~五层出两份), 楼梯 88, DXF 偏差 150 mm |
| 3#门卫室及设备用房 | 13(FCStd) / 130(IFC4) | — | — | 交付以 IFC4 为准(`产出/整栋/3#门卫室及设备用房-整栋.ifc`,12 樘门窗,探针 `ALL_PASS`);FCStd 13 件留作过程件 |
| 8#门卫室 | `.ifc` | 45 | `ALL_PASS`: 梁 9, 幕墙 70 mm(单列 `curtain_glass_m3` 3.84), 女儿墙扣减上翻梁 |
| 9#门卫室 | `.ifc` | 45 | `ALL_PASS`: 同 8# |

## 三 造价(2026-12-08 四段式编译管线; 两项目分账)

| 项目 | 栋 | 含税合计(元) |
|---|---|---:|
| 优邦营山厂区 | 3# | 285,435.93 |
| 优邦营山厂区 | 2# | 1,745,210.30 |
| **优邦合计(3#+2#)** | | **2,030,646.23** |
| 优邦营山厂区 | 1#(已签收土建增量, 单列未重算) | 1,751,155.03 (钢构 306.37 t, `OI-40` 缺主材标红) |
| 卓达门卫室 | 8# / 9# 各 | 69,980.53 |
| **卓达合计** | | **139,961.06** |

交付件在 `产出/交付/`: 优邦与卓达各一份 `造价汇总与清单组价.xlsx` + `交付总说明-模型与造价.md`;定稿-3 两件已挪 `产出/_归档_定稿3/`.
口径: 单价 =(基价+管理费+利润)/定额单位系数, 规费 = 定额人工费 × 23%, 税 9%;旧表 `data/cost-summary-4buildings.csv` 仅作历史对照.
**已知未验**: 钢筋按骨架 120 kg/m3 系数假定;信息价调差未做;通用措施费未取;1# 未重算;FreeCAD 侧出图未肉眼复核.
**064 返工**: 2# 过梁迁出板池、恢复 2F~5F 与屋面逐块板、四~五层梁按 `mult` 出两份、梁方不再只算 1F/RF、幕墙单列;量已变(梁 77.99→281.65, 板 61.91→245.83, 砌体 695.90→646.31, 幕墙 47.15),**2# 造价须按新量重跑后方可对账**.

## 四 建模管线六条铁律

1 设纯 ASCII `FREECAD_USER_HOME`(如 `<ASCII目录>/fchome`),中文路径先复制到 ASCII 路径
2 入口用 `runpy.run_path(path, run_name='__main__')`;FreeCADCmd 下 `__name__` 不是 `__main__`
3 布尔先单 Solid 级 AABB 粗筛再精切;禁 `Compound` 互切;AABB 相交对不等于零重叠
4 写盘只走 `tools/model_publish.py`(无头 zipfile 直改 `GuiDocument.xml` + 回读),复核走 `tools/model_check.py`(纯 XML 验盘),两入口均带退出码,零 GUI 依赖
5 显示属性(颜色、可见性)靠 `zipfile` 直写 `GuiDocument.xml`;headless 保存会整段丢弃
6 产出 `产出/整栋/*.FCStd` 设只读,写前解锁写后回锁

## 五 算量与识图口径

- 板与块件量乘以 `mult` 后再入账;漏乘会让板面积 1837.3 与清单差 400 余 m2
- 门窗表按图名层与表头定位,不按坐标带取;认反会把 2# 表当 1#(1# 真表 136 樘/1283.2 m2,2# 140 樘)
- 相交与重叠必须逐件求公共体积;2# 曾报 0 对,实为 648 对 1.98 m3
- 消防水池容积按 GB50974-2014 5.1.9:有效容积取最高与最低水位之间,须扣顶净空与底死水.3# 池顶 +2.750、池底 -0.550、净高 3.30、有效水深 2.367,容积 108.02 m3 对水施 108(`data/ub3s-pool-closure.csv`)

## 六 3# 重建现状与待图

已落 13 件.筏板01 + 4 独基(合计 11.64 m3)+ 5 块垫层 + 3 根柱(6.78 m3);梁板墙门窗待建,坐标系需重定.
- `OI-41` 垫层 100 厚、外扩 100 为常规做法,图无注记
- `OI-42` 北翼两柱下方无独基,全楼 4 独基对 10 柱
- `OI-43` 筏板顶标高.取 `raft_bot -2900`(不含垫层)+ `cushion 100` → `raft_top -2400` 派生;池侧以 `pool-closure` 为准;仍待水池剖面定 `pool_roof_bot`
- `OI-45` 抗浮设防水位与措施待地勘;空池约 1390 kN 浮力,自重 2209 kN,系数约 1.59

## 七 未验与台账

未验 39 条(OI-01~OI-45,跳 OI-34~39),以 `data/open-items.csv` 为准,正文不复述.
常用台账
- 进度 `data/status-board.csv`
- 未验 `data/open-items.csv`
- 价 `data/cost-summary-4buildings.csv`
- 量链 `data/quantity-chain-audit.csv`
- 3# 构件 `data/ub3s-pieces.csv`、`data/ub3s-columns.csv`
- 池深 `data/ub3s-pool-closure.csv`
- 梁中线 `data/beam-centerline-2s.csv`、`data/beam-centerline-3s.csv`
- 门窗 `data/openings.csv`

## 八 造价四段式编译管线

链路: `quota_db.py` -> `qto_engine.py` -> `boq_mapper.py` -> `pricing_engine.py` -> `cost_audit.py` + 原生公式 Excel

```
python tools/quota_db.py --out data/quota.db          # 定额 CSV -> SQLite(生成件, 不入库)
python tools/qto_engine.py --spec data/ub3s-spec.json --out data/qto-ledger-3s.json
python tools/boq_mapper.py                            # 规则表 data/mapping_rules.json
python tools/pricing_engine.py                        # 基价+管理费+利润, 规费23%, 税9%
python tools/cost_audit.py                            # 四闸 + 对账 + xlsx
```

- 规则表 `data/mapping_rules.json`:新构件确认一次即写回, 禁临场编定额号
- 对账基准 `data/ub3s-cost-baseline.json`:定稿-3 = 227,208.98 元(207,435.02 + 增量 19,773.96)
- 3# 现读数: 混凝土 195.3993 m3 加砌体 34.6220 m3, 门窗 12 樘(6 门 1.276 m2 加 6 窗 3.234 m2); 含税 272,096.68 元, 单方 1,746.67 元/m2; 四闸 PASS, 差额根因见 `data/cost-audit-3s.json`
