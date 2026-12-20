# AGENTS.md — civil-takeoff-notes

> 完整作业手册与参考依据详卷见 [lanex2000/dev-docs/04-项目文档/civil-takeoff-notes](https://github.com/lanex2000/dev-docs/tree/main/04-项目文档/civil-takeoff-notes)。

## 核心规矩

- **数字溯源**：所有工程量与造价数字必须可追到 `data/` 或现役交付册，追不到一律写「未验」，严禁编造。
- **计价底线**：统一采用 GB50854-2013 + 四川 2020 定额 `DE_SC21`；仓内原旧导出脚本已停用归档，现役交付不再由旧脚本生成。
- **文件保护**：她从计价/建模软件存出的原件(GCFX / 导出件)严禁擅自删移；不写 `.bak` 副本，临时文件放临时目录，文档统一中文命名。