# AGENTS.md — civil-takeoff-notes

> 2026-12-16 建｜适用于 `E:\Dev\工作\斯维尔建模\civil-takeoff-notes`；项目总览见 `README.md`，唯一作业手册 `docs/接手说明.md`

## 目录

- `docs/接手说明.md`: 现状/口径/数据源/导入/基准；本仓唯一作业手册
- `deliverables/`: 两本现役造价总册、交付说明、`manifest.json`(2026-12-09 历史快照)
- `data/`: 可复算真源；`data/n10/` 为 N10 抽取件(40 表)
- `参考资料/`: 外审来件、复核记录、`规范定额/`(2013 计量规范、2020 定额说明及计算规则、对照检查记录)
- `tools/`(已于 `3b7eecb` 移出至仓外 `_归档包/`): 原计算与旧导出脚本

## 现役口径

- 计价依据: GB50854-2013 + 四川 2020 定额 `DE_SC21`；钢筋 F.3 基价统一 4,180 元/t
- 交付基准: 2026-12-11 精简交付终版；两本交付册(优邦 33 页 / 卓达 28 页)与五栋 IFC4 模型
- 旧 45 页册只在 `deliverables/cost/历史归档/`；`deliverables/manifest.json` 为历史快照，现役以 `deliverables/README.md` 与目录实读为准
- 更细读数与未验项看 `docs/接手说明.md`

## 存放与卫生

- 数字以册子/数据文件为准；未验写未验；不编造
- 不写 `.bak` 副本；临时件放 `E:\Dev\Cache\dsh-scratch\<日期>-<任务>`；文档中文命名
- 文本口径按 `<USER_HOME>\.dsh\AGENTS.md`
