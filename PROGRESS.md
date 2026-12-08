# 五栋建模与造价 · 现状总表

> 更新 2026-12-08｜任何人(含外部审校)直接在本仓看进度, 不用来回传话
> 复跑见文末命令, 所有数字都能从 `data/*-spec.json` 重算

## 〇、造价口径边界(签收前必读)

**本表不是「全包总价」, 只覆盖土建毛坯主体.** 落地面造价还差以下几块, 对外报价前必须写死这条:

| 缺的口径 | 现状 | 折算影响(参考) |
| --- | --- | --- |
干挂石材/玻璃幕墙单价 | 面积已进台账(8# 石材 54.79 m2、幕墙 55.3 m2; 2# 幕墙 823.63 m2), 单价待询 | 8#/9# 约 +6~8 万/栋 |
土方开挖回填、屋面防水、室内抹灰地砖吊顶卫浴 | 面积已从模型导出(8# 防水 46.0 m2、地坪面层 42.52 m2), 未套定额 | 8#/9# 约 +2~3 万/栋 |
信息价调差 | 未取(market_prices.csv 未建) | 约 +1 万/栋 |
| 措施费 | 已进台账: 总价措施 3.30% + 单价措施(脚手架/垂直运输, 超高为 0), 单价为占位 OI-33 | 已计入, 不再单列 |
水电安装与弱电 | 模型中无 | 8#/9# 约 +1.5~2.5 万/栋 |
1# 钢构 361.10 t | 单列缺价(0 元) | 约 350~450 万 |

一句话: **算量准、组价不全**. 计价软件补单价/费率/材差几分钟即可, 补不了的是工程量本身——所以本仓先把量做实.

## 一、五栋状态(项目代号 PJ-A / PJ-B)

| 栋 | 实体 | 探针 | 含税(元) | 建筑面积(m2) | 单方(元/m2) | 对定稿-3 | 造价闸 |
| --- | ---: | --- | ---: | ---: | ---: | ---: | --- |
| 1# 厂房 | 1321 | WARN_BASELINE_ABSENT | 1,313,826.91 | 9601.75 | 136.83 | -25.0% | G1/G2/G4 PASS |
| 2# 综合楼 | 1957 | ALL_PASS | 2,078,876.71 | 2246.23 | 925.50 | +28.0% | G1/G2/G4 PASS |
| 3# 门卫室及设备用房 | 152 | WARN_BASELINE_ABSENT | 365,512.27 | 155.78 | 2346.34 | +60.9% | G1/G2/G4 PASS |
| 8# 门卫室 | 77 | WARN_BASELINE_ABSENT | 70,115.33 | 48.88 | 1434.44 | +0.0% | G1/G2/G4 PASS |
| 9# 门卫室 | 77 | WARN_BASELINE_ABSENT | 70,115.33 | 48.88 | 1434.44 | +0.0% | G1/G2/G4 PASS |

- 1# 钢构 361.10 t(台账明细行合计)单列缺价, 不进混凝土/模板/钢筋口径
- 单方分母取 `spec.meta.gross_floor_area_m2`(建筑面积)
- WARN_BASELINE_ABSENT: 无板台账, spec 已写 baseline_exempt.reason, 属「可发包不可签收」
- 2# 唯一接真台账: baseline_status=ok, 板净方 264.6661 m3 与台账逐位相符

## 二、差额根因

- 1# -25.0%: 定稿含钢构与门窗定额价, 本管线钢构 361.10 t 与门窗 1283.20 m2 均单列缺价; 单价措施 38.22 万入账后由 -48.8% 收窄至 -25.0%
- 2# +28.0%: 板由 8 块碎片改 33 块整层大板 + 5F 补 93 根框梁; 墙走探针净方 542.33; 单价措施 8.94 万入账后由 +22.0% 扩到 +28.0%, 差额仍在几何量而非措施
- 3# +60.9%: 消防水池按 raft_bot=-2900 落地、池壁 6 段全额进量; 单价措施 0.62 万入账后由 +57.9% 扩到 +60.9%
- 8#/9# +0.0%: 单价措施 0.19 万入账后与定稿每栋仅差 34.51 元(1434.44 vs 1433.93), 属最干净的一栋

## 三、口径约定(易错处)

- 砌体墙量: 与探针同源 union 净方; 逐段相加会重复计重叠段(2# 毛量 696.66 vs 净方 542.33)
- 幕墙面积: 用墙中心线长度×高, 不能用 poly.length(那是包围矩形周长, 面积翻倍)
- 钢构吨位: 优先取台账; 几何法只作校核(曾用外包方盒算出 1.4 万 t)
- 梁: IfcBeam 670 = 框梁 547 + 过梁 123; 孤儿过梁 0
- 1# 门窗: 模型 57 樘, 造价按图纸台账 136 樘 / 1283.20 m2(门窗口径整体走 material_only 待询价, 不再用模型 57 樘的 536.26 m2 套定额)
- 单价措施: 脚手架/垂直运输按建筑面积 x unit_priced 单价计, 单价与超高阈值**只在** data/measure-rates.json, 交付脚本不再各留一套硬编码
- 超高施工增加: 按檐高>20m 判定, 檐高取 spec.levels 的 rf_top/eave/wall_top(出屋面楼梯间不计); 五栋实算 12.00/18.85/3.00/3.80/3.80 全部未达阈值, 计 0
- 计费基数: 单价措施金额进 subtotal, 因此被 9% 税金覆盖, 不再在 Excel 侧乘 1.09 近似

## 四、已做的硬修

| 项 | 读数 |
| --- | --- |
2# 连体门 | OPENING_OVERLAP 44 对清零, openings 200->156 |
2# 过梁归桶 | 192 根 LINTEL_* 由 slabs 挪入 beams |
2# 孤儿过梁 | 69 根清除, 现存 123 根全有主 |
2# 整层大板 | 板厚分组互斥 + 标准层 mult=2, 板 267.49 m3(+1.07%) |
2# 地梁拉齐 | 54 处端头吸附柱中线 |
2# 材质分账 | 核心筒 83 段自动标 concrete(待核), 砼 371.32 / 砌体 325.34 |
1# 迁管线 | 四张 CSV -> ub1s-spec.json: 柱 196 / 梁檩撑 856 / 墙 153 / 门窗 57 |
1# 挡墙 | 四面 1090 高挡墙, 联动门洞 6 樘切穿 |
1# 钢构计价 | 不套混凝土 AE*/模板/钢筋, 走 material_only 单列缺价 |
非结构量入表 | 石材/幕墙/屋面防水/地坪面层已进 qto-ledger, 单价待询价 |
墙顶裁切 | 按正上方框架梁/板底裁切(跳过过梁、不低于洞口顶) |
门窗-柱相交 | 降级 WARN[OI-OPENING_COLUMN] 待核 |

## 五、待补件(详见 data/pending-items.md)

需图纸坐标: 2# 卫生间降板与反坎/雨篷/空调板/检修口井壁与环梁/栏杆; 3# 百叶/OI-29/OI-42/OI-43; 1# 灌注桩与重型地坪(geom-spec 未含基础); 全厂钢筋平法解析、信息价调差.

## 六、缺价亮灯

1. 钢筋: 骨架 120 kg/m3 系数, 未做平法解析
2. 屋面保温: 炉渣混凝土子目假定
3. 木质门: 复合板门扇假定
4. 主材信息价调差: market_prices.csv 未建
5. 单价措施: **已入 priced-ledger**(综合脚手架 22.55 / 垂直运输 17.26 元/m2 x 建筑面积); 单价是外部反解占位, 进计价软件须按四川 2025 定额与檐高/结构类型取值. 超高施工增加按檐高>20m 判据, 五栋均计 0(此前 Excel 给 2# 加的 4.97 元/m2 属多计, 已撤)
9. **OI-33 红线**: 总价措施 3.30% 与单价措施单价均由外部审核件反解, 只用于本仓估算; 正式造价进软件前必须替换为四川 2025 官方费率与计费基数(见 `data/measure-rates.json` 的 meta 说明)
6. 1# 钢构 361.10 t 待询价
7. 石材/幕墙/屋面防水/地坪面层: 量已出, 单价待市场询价
8. 1# 门窗 136 樘 / 1283.20 m2: 按图纸台账单列, 待按门窗型套价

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

- 模型: deliverables/ifc/(IFC4) 与 deliverables/glb/(双击即看)
- 自核: deliverables/ifc/*.自核.txt
- 图: deliverables/qa_png/
- 造价: deliverables/cost/*.xlsx(分部分项/汇总/对账, 全原生公式)
- 台账: data/qto-ledger-* -> boq-ledger-* -> priced-ledger-*

## 九、交接记录(2026-12-09 00:40 收口)

### 9.1 这一轮做到哪

- 五栋(1#/2#/3#/8#/9#)全部进入声明式管线: `spec.json` → `.ifc`/`.glb` + 自核 + 原生公式 Excel
- 造价四段链跑通: `qto → boq → pricing → cost_audit`, 五栋 `COST_AUDIT PASS`
- 措施费全口径入账: 总价措施(占位费率 3.30%) + 单价措施(脚手架/垂直运输按建筑面积, 超高按檐高判据), 均进 priced-ledger 并被税金覆盖; 交付 Excel 不再另算一套
- 外部审核件(GCFX)已解包抽清单, 形成 `参考资料/`: 抽取 CSV、标准编码对照、优邦 vs PJ-C 对照检查
- 交付件: 桌面 `优邦-清单.xlsx`、`卓达-清单.xlsx`(汇总 + 逐栋四段式)

### 9.2 恢复上下文先读这三份

1. `PROGRESS.md` 第〇章「造价口径边界」——本表只覆盖土建毛坯主体, 别当全包价
2. `data/pending-items.md`——需图纸坐标才能补的 10 项, 逐条写了原因
3. `参考资料/对照-优邦1#vsPJ-C厂房.md`——真差口: 本仓混凝土 0 m3、安全文明费率口径不成立(单价措施已于 2026-12-09 入账)

### 9.3 待办(按优先级)

| # | 事项 | 现状 / 卡点 |
| --- | --- | --- |
1 | 官方费率替换 | `data/measure-rates.json` 的 3.30% 是从 PJ-C 反解的占位值, 对照后已证不成立; 进计价软件前必须换四川 2025 官方费率与计费基数(OI-33) |
2 | 1# 基础与桩基建模 | 现在混凝土 0 m3, 对照 PJ-C 少 2,561 m3 砼 + 2,658 m 桩; geom-spec 未含基础 |
3 | ~~单价措施入价~~ | 2026-12-09 已做: 进 priced-ledger, 单一真源 data/measure-rates.json; 剩 OI-33 换官方单价 |
4 | 2# 缺件 | 卫生间降板与反坎、雨篷/空调板、检修口井壁与环梁、栏杆(需图纸坐标) |
5 | 3# 缺件 | 设备房百叶、`OI-29` 300mm 门槛、`OI-42`、`OI-43` |
6 | 钢筋平法解析 | 仍按 120 kg/m3 系数, 钢筋占主体造价大头 |
7 | 1# 门窗套价 | 按图纸台账 136 樘 / 1283.20 m2 单列缺价, 待按门窗型套价 |

### 9.4 工具与命令

- 建模: `tools/build_1s_spec.py`(1# 由 CSV 生成 spec)、`tools/build_2s_slabs.py`(2# 整层大板)、`tools/apply_pending_items.py`(桩基/挡墙/待补清单)
- 编译与出图: `tools/ifc_compiler.py`、`tools/export_glb.py`、`tools/render_ifc_axon.py`
- 造价: `tools/quota_db.py` → `qto_engine.py` → `boq_mapper.py` → `pricing_engine.py` → `cost_audit.py`
- 交付: `tools/make_deliverable_xlsx.py`(整份清单 Excel)、`tools/gcfx_extract.py`(外部 GCFX 抽取)、`tools/update_manifest.py`
- 复跑命令见第七章

### 9.5 环境提醒

- 本仓 git 走代理: `http.proxy=http://127.0.0.1:7890`(github.com:443 直连不通, api.github.com 可达)
- 内建 QA 出图在 1# 上会崩(font overflow), 1# 用 `render_ifc_axon.py` 出图

