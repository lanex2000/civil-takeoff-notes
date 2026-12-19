# deliverables — 可直接读取的图纸与模型数据

全部为开放格式, 不装 AutoCAD/FreeCAD 也能解析; 现役交付件以本说明与目录实读为准, `manifest.json` 为 2026-12-09 历史快照.

| 目录 | 内容 | 格式 | 读法 |
|---|---|---|---|
| `dxf/` | 六张 DWG→DXF 转换图纸 | DXF | `ezdxf`(Python) / LibreCAD / AutoCAD |
| `ifc/` | 仓内为旧 V2/V3 五栋 IFC4(仅供追溯); 现行 V5/V6/V5/V4/V4 在仓外归档包 zip, 见 `ifc/README.md` | IFC4 | `ifcopenshell`(Python) / FreeCAD / BlenderBIM / 斯维尔 / 广联达 |
| `<仓外归档>/数据/_解码/` | 33 张定额与计算规则解码表（2026-11-22 仓外快照） | CSV | Excel / pandas |
| `../data/n10/` | 清单计价专家 N10 库抽取件（40 表，现役计价口径） | CSV | Excel / pandas |

## 快速验证(任选其一)

```python
import ifcopenshell            # 读模型
f = ifcopenshell.open('ifc/2#综合楼-Neon标杆版-V3.ifc')
print(len(f.by_type('IfcWall')), len(f.by_type('IfcOpeningElement')))

import ezdxf                    # 读图纸
doc = ezdxf.readfile('dxf/s2_t3.dxf')
print(doc.dxfversion, len(doc.layers))
```

```python
import sqlite3, csv              # 重建定额库
# 见 ../data/n10/README.md（原 tools/quota_db.py 已移出至仓外 _归档包/）
```

## 不入库的三样

原始 DWG(客户原图)、`data/quota.db`(生成件)、`*.FCStd`(FreeCAD 二进制) 不入库; 原始 DWG 由客户保管.
