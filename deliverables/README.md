# deliverables — 可直接读取的图纸与模型数据

全部为开放格式, 不装 AutoCAD/FreeCAD 也能解析; 清单与校验值见 `manifest.json`.

| 目录 | 内容 | 格式 | 读法 |
|---|---|---|---|
| `dxf/` | 五张 DWG→DXF 转换图纸(建施总图 + 四栋结构) | DXF | `ezdxf`(Python) / LibreCAD / AutoCAD |
| `ifc/` | 2#/3#/8#/9# 四栋整栋模型 + 各栋 `自核.txt` | IFC4 | `ifcopenshell`(Python) / FreeCAD / BlenderBIM / 斯维尔 / 广联达 |
| `../data/decode/` | 23 张定额与计算规则解码表 | CSV | Excel / pandas |

## 快速验证(任选其一)

```python
import ifcopenshell            # 读模型
f = ifcopenshell.open('ifc/2#综合楼-整栋.ifc')
print(len(f.by_type('IfcWall')), len(f.by_type('IfcOpeningElement')))

import ezdxf                    # 读图纸
doc = ezdxf.readfile('dxf/s2_t3.dxf')
print(doc.dxfversion, len(doc.layers))
```

```python
import sqlite3, csv              # 重建定额库
# 见 ../data/decode/README.md 与 ../tools/quota_db.py
```

## 不入库的三样

原始 DWG(客户原图)、`data/quota.db`(生成件)、`*.FCStd`(FreeCAD 二进制) —— 理由见 `manifest.json` 的 `excluded`.