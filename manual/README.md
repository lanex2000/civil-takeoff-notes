# manual/ 十二册索引

2026-12-08 合并后建立｜十二册为唯一真源

- `00~11`:现行手册,统一模板,正文口径以 `模型/data/*.csv` 为真源
- `archive-2026-11/`:旧详版七册(00/04/05/06/07/08/09),只读留档,供追溯细节
- 原 `技术手册/` 同名十二册已并入本目录,不再保留第二份

| 册 | 主题 | 依赖数据 |
|---|---|---|
| 00 | 量与价核对 | `quantity-chain-audit.csv`、`cost-summary-4buildings.csv` |
| 01 | 斯维尔内部结构(历史归档) | `system-tables.csv` |
| 02 | 二进制与命令(历史归档) | — |
| 03 | 清单与定额取数 | `boq-*.csv`、`data/定额_*` |
| 04 | 口径与进度 | `status-board.csv`、`open-items.csv` |
| 05 | 识图与算量 | `openings.csv`、`quantities.csv` |
| 06 | 接手工作总账 | `status-board.csv` |
| 07 | 图纸导出检查 | `drawings.csv` |
| 08 | 四栋结构与做法 | `model-norm-*.csv` |
| 09 | 基础与轴网建模 | `ub3s-pieces.csv`、`ub-grid-*.csv` |
| 10 | 技术交底-外部分析 | README、`01~14` 专题 |
| 11 | 建模管线与交付现状 | `tools/*.py`、`status-board.csv` |
