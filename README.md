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
| `deliverables/` | 对外可读交付物: `ifc/` 五栋 Neon 064 终审版 IFC4、`dxf/` 转换图纸 5 张、`manifest.json` 校验清单(10 项, 2026-12-09 清掉死链) |

## 二 五栋现状(2026-12-09 起: 模型一律以 Neon 064 终审版 IFC4 为准)

| 栋 | 交付格式 | 文件 | 说明 |
|---|---|---|---|
| 1#厂房 | IFC4 | `deliverables/ifc/1#厂房-Neon标杆版.ifc` | 门式刚架 + 94 基础, 1.32 MB |
| 2#综合楼 | IFC4 | `deliverables/ifc/2#综合楼-Neon标杆版.ifc` | 六层框架 + 双楼梯间 + 电梯井, 1.42 MB |
| 3#门卫室及设备用房 | IFC4 | `deliverables/ifc/3#门卫室及设备用房-Neon标杆版.ifc` | 双翼斜交 + 消防水池, 238 KB |
| 8#门卫室 | IFC4 | `deliverables/ifc/8#门卫室-Neon标杆版.ifc` | 102 KB |
| 9#门卫室 | IFC4 | `deliverables/ifc/9#门卫室-Neon标杆版.ifc` | 与 8# 同型, 102 KB |

> 2026-12-09: 本仓自建的 `*-整栋.ifc`、`glb`、`qa_png` 全部清出(回收站); 五栋原生 IFC4 与算量改以 Neon 064 定稿包为准, 算量明细见 `参考资料/PJ-AB五栋IFC4精确算量汇总表.csv`(91 行).

## 三 造价(2026-12-09 起: Neon 065 新口径, 四川2025定额 × 官方费率 6.35%)

| 项目 | 单体 | 建筑面积(m2) | 含税合计(元) | 单方(元/m2) |
|---|---|---:|---:|---:|
| PJ-A | 1# 厂房 | 9,601.75 | 3,286,699.94 | 342.30 |
| PJ-A | 2# 综合楼 | 2,246.23 | 2,083,507.52 | 927.56 |
| PJ-A | 3# 门卫室及设备用房 | 155.78 | 351,212.37 | 2,254.54 |
| **PJ-A 合计** | | 12,003.76 | **5,721,419.83** | |
| PJ-B | 8# 门卫室 | 48.88 | 68,326.77 | 1,397.85 |
| PJ-B | 9# 门卫室 | 48.88 | 68,326.77 | 1,397.85 |
| **PJ-B 合计** | | 97.76 | **136,653.54** | |
| **五栋总计** | | 12,101.52 | **5,858,073.37** | |

> 量取自五栋 Neon 标杆版 IFC4 实测净量; 单价取 `data/decode/定额2025_土建子目.csv`; 费率取 `data/measure-rates.json`(总价措施 6.35%、脚手架按檐高分档、垂运 17.80、规费 23%、税 9%). 明细见 `参考资料/PJ-AB五栋IFC4新口径造价汇总表.csv` 与 `deliverables/cost/PJ-AB-五栋造价汇总-Neon新口径.xlsx`.
> **未含**: 1# 钢构主体与彩钢围护(361.10 t + 檩条 14.5 t + 屋面板/外墙)、门窗幕墙、装饰装修、土方与水电安装、主材信息价调差.

> 全口径含 总价措施(官方 6.35%, 四川 2025 费用定额 zh_fl) + 单价措施(脚手架按檐高分档 13.99/24.71/29.21, 垂直运输 17.80 元/m2). 1# 与定稿-3 不可比: 定稿只记基础/地坪/散水/内门/内隔墙/抹灰增量 1,751,155.03, 不含围护/模板/钢筋/钢构/门窗/措施.

交付件在 `产出/交付/`: PJ-A与PJ-B各一份 `造价汇总与清单组价.xlsx` + `交付总说明-模型与造价.md`;定稿-3 两件已挪 `产出/_归档_定稿3/`.
口径: 单价 =(基价+管理费+利润)/定额单位系数, 规费 = 定额人工费 × 23%, 税 9%;旧表 `data/cost-summary-4buildings.csv` 仅作历史对照.
**已知未验**: 2# 桩按 107.7252 m3 反算 D800×10.72m 共 20 根(待基础平面图核); 柱/墙支模超高未计(模型通高未分层); 钢筋按骨架 120 kg/m3 系数假定(1# 现含承台/短柱/灌注桩 483.97 m3 → 58.08 t, 桩钢筋笼属高估; 地坪 Φ6@250 钢筋网 16.89 t 单列);信息价调差未做;支模超高计 0(需逐层模板面积分组);1# 抹灰与内门缺装饰册子目;1# 外围护 200 厚 62 段砌体高度待立面图(现按 0);FreeCAD 侧出图未肉眼复核.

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
