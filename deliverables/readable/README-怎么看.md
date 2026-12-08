# 怎么看这些交付件 (骨架, 待产物落定回填)

目的: 甲方与外部复核方不装 CAD、不装 FreeCAD 也能看. 图纸出 PDF/PNG, 模型出 IFC4/GLB/OBJ/STL, 原始 DXF 只作补充

## 一 按格式用什么开

- **PDF**(图纸): 任何 PDF 阅读器, Edge 与 Chrome 直接双击就能开; 多图幅按页翻
- **PNG**(图纸截图): 系统自带图片查看器; 长边 2400 足够看线与标注, 需要量尺仍要 DXF
- **IFC4**(整栋模型): Blender + Bonsai(原 BlenderBIM) 插件, 或 FreeCAD 直接导入; 命令行用 IfcOpenShell 读构件与工程量
- **GLB / GLTF**(网页友好模型): Windows 11 自带 3D 查看器双击即开, 也可拖进 Blender; 三维预览无需装 CAD
- **OBJ / STL**(通用网格): 同上, 3D 查看器或 Blender; STL 只留三角面, 不带材质与楼层信息
- **DXF**(原始图纸): LibreCAD 免费开, 或 ODA File Converter 转 DWG; 需要精确捕捉测量时用它
- **XLSX**(清单与组价): Excel 或 WPS 或 LibreOffice; 公式为原生公式, 改单价即联动
- **CSV**(台账): Excel 或任意文本工具; 编码 UTF-8
- **FCStd**(FreeCAD 工程件): 只能 FreeCAD 开; 1# 的 FCStd 是过程件, 交付判据以导出的通用格式为准

## 二 索引表 (文件名 / 格式 / 大小 / 用什么开)

> 大小一栏以 `deliverables/manifest.json` 与文件本身为准, 产物落定后回填; 「待生成」表示转换脚本已就位、件还没出

| 文件名 | 格式 | 大小 | 用什么开 | 说明 |
|---|---|---:|---|---|
| `dxf/a_bldg_t3.pdf` | PDF | 待生成 | PDF 阅读器 | 优邦单体建施(平立剖), 按图幅分页 |
| `dxf/s2_t3.pdf` | PDF | 待生成 | PDF 阅读器 | 2# 综合楼结构 |
| `dxf/s3_t3.pdf` | PDF | 待生成 | PDF 阅读器 | 3# 门卫设备房结构 |
| `dxf/g8_exp.pdf` | PDF | 待生成 | PDF 阅读器 | 8#/9# 门卫室结构 |
| `dxf/zd_struct.pdf` | PDF | 待生成 | PDF 阅读器 | 卓达结构(板厚 130 依据) |
| `dxf/*.png` | PNG | 待生成 | 图片查看器 | 同五张图的逐图幅截图 |
| `ifc/2#综合楼-整栋.ifc` | IFC4 | 1.6 MB | Blender+Bonsai / FreeCAD | 1819 构件实体, 探针 ALL_PASS |
| `ifc/3#门卫室及设备用房-整栋.ifc` | IFC4 | 137 KB | Blender+Bonsai / FreeCAD | 130 构件实体, 3# 唯一交付件 |
| `ifc/8#门卫室-整栋.ifc` | IFC4 | 42 KB | Blender+Bonsai / FreeCAD | 45 构件实体 |
| `ifc/9#门卫室-整栋.ifc` | IFC4 | 42 KB | Blender+Bonsai / FreeCAD | 45 构件实体, 与 8# 同图不同栋 |
| `1s/1s_whole.stl` | STL | 待生成 | 3D 查看器 / Blender | 1# 厂房整栋网格, 无材质 |
| `1s/1s_whole.obj` | OBJ | 待生成 | 3D 查看器 / Blender | 1# 厂房整栋, 按类分组保留 o 组名 |

## 三 口径与更新

- 生成入口: `python tools/convert_readable.py dxf` 与 `python tools/convert_readable.py fcstd`(见 `tools/convert_readable.py`)
- 校验值: 产物入库后跑 `python tools/gen_manifest.py --write` 刷 `deliverables/manifest.json`, 再 `--check` 复核
- 图纸含图签与甲方信息, 本轮按原样转换不脱敏; 对外分发前须走 `tools/guard_paths.py` 与人工确认
- 定额库: `data/quota.db` 是生成件, 随时可重建; 跑造价四段式(boq_mapper/pricing_engine/cost_audit)前先 `python tools/quota_db.py` 重编一次
- 未验: PDF 与 PNG 的图幅数与图签读取结果待转换后核; GLB 是否出, 视 1# 网格拆分结果定
