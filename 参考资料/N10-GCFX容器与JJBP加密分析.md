# 宏业N10 GCFX 容器与 JJBP 表加密压缩分析

> 口径来源: 本机实测(2026-12-09 夜)｜样本: `四川优邦智能科技有限公司营山厂区项目.GCFX`(152 表) 与 `泰运荣达新型材料智能制造生产基地项目（±0以下审核清单）.GCFX`(153 表)
> 一句话结论: `3003` 等 JJBP 表体走「QDataStream 序列化 → 自研压缩 → AES(密钥运行期注入)」三层, 包体前两字节 `5A 75` 是 zZip 自有外层标记; 密钥与授权绑定, **纯离线自解不可行**, 正路是软件导出 Excel; 软体不暴露 COM/CLI 导出入口.

## 1 软体坐标

| 项 | 值 |
| --- | --- |
| 安装目录 | `D:\清单计价专家N10`(宏业清单计价专家 N10) |
| 主模块更新 | 2026-12-08 20:30 |
| 数据模型/加密 | `dmz.dll`(5.2 MB), `jjbCommon.dll`(5.6 MB) |
| 载体转换/压缩 | `zTranN10.dll`(15 MB), `zTranauto.dll`(6.2 MB) |
| 文件基座 | `sharedBaseFile.dll`(16.5 MB) |
| Excel 导出 | `libxl.dll`(含 zlib 1.2.13 与 bzip2, 属导出库, 与包体无关) |
| 授权 | `slm_runtime.dll` + `sense_shield_installer_pub.exe`(深思加密锁) |

## 2 容器结构(实测)

- GCFX 是标准 zip; 条目名用反斜杠, 分两套命名空间:
  - `0\0\<表号>` 工程参数与取费(1001 工程配置, 1003 取费模板, 1005 等)
  - `0\<N>\<表号>` 单位工程分表(优邦 N ∈ {2,3,4,8,10,11}, 泰运荣达 N ∈ {2,5,6,8,9,11,12})
  - `fj\zk\0\<表号>` 清单与工料机库, 仅部分包带(泰运荣达有 1–21, 优邦只有 `zkParam`)
- 单表压缩方式两种都出现: `store`(3003 / 3010 / SysData 这类二进制表) 与 `deflate`(3004 / 3005 这类结构化表)
- 逐表分类:
  - 优邦 152 表 = 明文 104 / JJBP 20 / 其它二进制 28
  - 泰运荣达 153 表 = 明文 99 / JJBP 17 / 二进制 37

## 3 JJBP 头布局(实测)

| 偏移 | 长度 | 取值 | 判读 |
| --- | --- | --- | --- |
| 0 | 4 | `4A 4A 42 50` | 魔数 `JJBP` |
| 4 | 4 | `01 01 01 00` | 版本, 两包完全一致 |
| 8 | 2 | `01 00` | 标志位 |
| 10 | 4 | 小端整数 | 解压后长度 |
| 14 | 2 | 每表不同 | 与**表路径**绑定的码(见下) |
| 16 | 余下 | 包体 | 压缩/换位后内容 |

**偏移 14 的关键观测**: 同一张同名表在不同工程包里取值完全一致 ——
`0/Tree`=2530, `fj/yssj/0/Tree`=d48c, `C001.HLF`=77c9, `0/0/1005`=9df2, `0/1/2005`=d68e, `0/2/3010`=d35e 在两包相同;
而同包内不同单位工程路径(如 `0/2/3003` vs `0/3/3003`)取值不同.
=> 该字段跟着表路径走, **不是内容校验和**(推断为路径 CRC16 或类型码, 未验).

## 4 包体统计(实测)

| 表 | 优邦 存/原 | 比 | 熵 |
| --- | --- | ---: | ---: |
| `0/2/3003` | 57,292 / 363,752 B | 0.158 | 7.997 |
| `0/3/3003` | 69,761 / 439,859 B | 0.159 | 7.997 |
| `0/4/3003` | 50,849 / 329,627 B | 0.154 | 7.997 |
| `0/10/3003` | 69,754 / 439,859 B | 0.159 | 7.997 |
| `0/2/3010` | 1,240 / 9,705 B | 0.128 | 7.831 |
| `0/SysData` | 17,152 / 171,840 B | 0.100 | 7.990 |
| `C001.HLF` | 441 / 2,984 B | 0.148 | 7.506 |

- 3003 压缩比稳定落在 0.154–0.171, 熵 7.996–7.997
- 反向例外: `fj/yssj/0/Tree` 原 16 B 存 60 B(比 3.75) => 说明除 16 B 头外还有最小块填充
- 与 `3004/3005` 本质不同: 这两张是 UTF-16 明文定长记录(熵 1.7–2.9), 能直接读出 12 位措施码与中文名称, 数值段为长度前缀记录

## 5 已排除的编码(实测, 判据=解出内容里必须出现 12 位清单码或汉字)

| 编码 | 试法 | 结果 |
| --- | --- | --- |
| zlib / raw deflate / gzip | wbits 15 / −15 / 31, 起点 0–32 全扫 | 0 命中 |
| bz2 | 起点 0–32 | 0 |
| lzma(xz / alone) | 起点 0–32 | 0 |
| LZMA1 / LZMA2 raw | lc 0–4 × lp 0–2 × pb 0–2 × dict 1M/8M, 共 270 组 | 0 |
| LZ4 block | 起点 0 / 4 / 8 / 16 | 0 |

与 `审校往来-清单与导入.md` 早前记录一致: zlib 与 lzma 均抛错. 结论: 非公用压缩容器.

### 5.1 结构性检验(实测)

同原长的两两表体(优邦 `0/3` vs `0/10` 均 439,859 B; `0/4` vs `0/8` 均 329,627 B; `0/2` vs `0/11`):

| 比对 | 8B 块对齐相同 | 16B 块对齐相同 | 32B 块对齐相同 | 字节级相同率 |
| --- | ---: | ---: | ---: | ---: |
| 0/3 vs 0/10 | 0 / 8,717 | 0 / 4,358 | 0 / 2,179 | 0.0037 |
| 0/4 vs 0/8 | 0 / 6,339 | 0 / 3,169 | 0 / 1,584 | 0.0040 |
| 0/2 vs 0/11 | 0 / 7,142 | 0 / 3,571 | 0 / 1,785 | 0.0041 |

字节级相同率 0.0037–0.0041 ≈ 随机基线 1/256 = 0.0039, 块级完全无对齐相同.
=> 排除「固定置换/ECB 类分组加密」与「仅换位不压缩」; 与自适应压缩模型(或压缩后加扰)相符.

## 6 代码侧证据(实测: 符号串与文件偏移)

`dmz.dll`:
- `?EncryptJjb@HyEncrypt@@QEAA?AVQString@@PEAVTableBaseObject@@@Z` @4,513,972
- `?DecryptJjb@HyEncrypt@@QEAA_NPEAVTableBaseObject@@AEBVQString@@@Z` @4,509,716
- 换位族: `getSwapRowList→QMap<int,int>` @4,930,215 / `getSwapFieldIndex→QList<int>` @4,930,162 / `getGroupSwapRow` @4,912,573 / `getGroupRowStr` @4,912,525
- `cryptUtil::AESEncrypt / AESDecrypt` @5,067,538; `N10Decryption::GNullDataDef` @5,069,620
- 错误串: 「加密文件」@3,773,898、「加密文件失败」@3,631,338、「解密失败」@3,631,432、「读表格数据错误」@3,770,688

`jjbCommon.dll`:
- 「文件解压失败」@3,935,608 => 读表走的是解压路径
- 「该工程文件因使用非合法授权的软件锁造成数据损坏」@3,832,740 => 工程包与加密锁/授权绑定
- 「件密码错误」@3,833,438 => 支持工程密码
- `cryptUtil::AESDecrypt` @5,194,542、`N10Decryption::getInstance` @5,190,130

`zTranN10.dll`:
- 明文 `JJBP` 常量 @7,116,598(与 `.JJBP` 后缀串同处) => 3003 的读写与转换压在这里
- `LZMA2` 串 @9,862,719(全库唯一一处, 是否真用于 3003 未验)
- 无 `DllRegisterServer` / `DllGetClassObject` / `IDispatch` / 任何命令行导出串 => 不能 COM 或 CLI 驱动导出

### 6.1 调用链实测补充(2026-12-09 深夜)

**TranUnzip 只是普通 zip 解包器**. `SharedInterface.dll` 里 `TranMiUtilAction::Unzip(QString, QString, QList<QString>&)` 的实现是:
```c
QLibrary::resolve(lib, "TranUnzip");
QString::toUtf8(src); QString::toUtf8(dst);          // 两个路径转 UTF-8
iVar2 = (*p_Var3)(&srcStr, &dstStr, &outList);       // {ptr,len} 结构 + char** 出参
```
按该约定实测调用(传入 `0/Tree` 与 `0/2/3003` 两个包内文件), Go 侧返回:
```
level=error msg="... zTranMi/tran.go:459 zip: not a valid zip file"
```
=> `TranUnzip` 走的是 Go `archive/zip`, **不是 JJBP 的解压入口**.

**RWFile::ReadFileToData 这一层不解压**. 反编译 `dmz.dll 0x2ee180`: 拼 `%1/%2` 路径 → `QFile::open` → `QDataStream` → 直接投给目标的虚函数 `(*(vtable))(RWFile*, QDataStream&, HYObject*, 0, tableId)`. 压缩发生在其后由对象自身的读取实现完成.

**加密层的归属需要改口径**: `HyEncrypt::DecryptJjb` 与 `SharedInterface::DecrtyptFileN10` 出现在 `ProjectWorks::DecrtyptFileBeforeCreateAudit`(**创建审核件前**)的路径上，先把一整个目录里的文件解密到另一个目录再读入, 配 `getSwapRowList`/`getSwapFieldIndex` 的 `qrand()` 随机换行. 这更像「招投标审核件防抄链」，与 JJBP 表体的 6.3:1 压缩不是同一条链. 其后的 6.3 节进一步坐实: 表体是压缩后再走 `zKit/zZip/crypt` 的 AES, 密钥运行期注入

### 6.2 Go 服务侧实测(补充)

`zTranN10.dll` 是 **Go 1.15 编译 + UPX 壳** 的 cgo 动态库, 主模块 `zKit/ztranmi`, 含 49,439 个函数名(可从 pclntab 全量导出).

**导出接口只做 zip**: `main.TranZip` / `main.TranUnzip` / `main.TranUnzipSingle` / `main.TranZipBack` / `main.TranUnzipBack` 全部经 `archive/zip` 实现. 实测把 `0/2/3003` 喂给 `TranUnzip` 与 `TranUnzipSingle`(三种第三参数都试过) 一律返回:
```
zTranMi/tran.go:459 / :500  zip: not a valid zip file
```
=> 这组接口是「导入/云端包」用的解包器, **不是 JJBP 表体的解压入口**.

**Go 侧同时有 JJB 表解析器**:
```
zKit/Analysis/doWork.(*JJBDxjxJccAcfMxBean).readObject
zKit/Analysis/doWork.(*JJBDxjxJccAcfMxBean).ReadN10JJBBaseDataItem
zKit/Analysis/doWork.(*QStream).WriteJjbGclRec / WriteJjbNumberRec / WriteJjbTextRec
```
可复用, 但它读的是已解压的 QDataStream 流.

**依赖清单**(126 个模块)里与压缩相关的:
`github.com/andybalholm/brotli v1.0.4`、`github.com/klauspost/compress v1.15.0`(含 zstd)、
`github.com/golang/snappy v0.0.2`、`github.com/klauspost/pgzip v1.2.5`、`github.com/pierrec/lz4/v4 v4.1.2`、
`github.com/ulikunitz/xz`、`github.com/mholt/archiver/v3`、`zKit/zZip`(自研)

**逐库实测结果(判据同前: 解出内容须出现 12 位清单码或汉字)**:

| 编码 | 试法 | 结果 |
| --- | --- | --- |
| LZ4 block | 起点 0–32, 指定 uncompressed_size | 0 |
| LZ4 frame | 起点 0–32 | 0 |
| brotli | 起点 0–32 | 0 |
| zstd | 起点 0–32 | 0 |

两包 3003 的包体前两字节都是 `5A 75`(ASCII `Zu`).

若整段是 AES 密文, 两个不同工程的包体撞上同两字节前缀的概率只有 **1/65536**; 而这两包出自不同项目、不同单体、长度各异, 却共有 `5A 75` —— 该前缀极可能是 `zKit/zZip` 的**未加密外层标记**, 真正的加密/压缩数据在 `Zu` 之后. 与 6.3 的 AES 层结论一致: 外层明文标记, 内层密文.

### 6.3 找到了真正的加密层(补充, 2026-12-10 00:40)

Go 侧 `zKit/zZip/crypt` 包一共 16 个函数, 全是加解密:

```
zKit/zZip/crypt.AESDecrypt        @0x5ad17d60
zKit/zZip/crypt.AESEncrypt        @0x5ad17aa0
zKit/zZip/crypt.AESKeyDecrypt     @0x5ad18000
zKit/zZip/crypt.AESVerEncrypt     @0x5ad18340
zKit/zZip/crypt.SetBookKey        @0x5ad18800
zKit/zZip/crypt.strToUint8 / ReadCertLog / WriteCertLog / HttpEncrypt
```

反汇编 `SetBookKey`(`0x5ad18800`): 它把**调用方传进来的两段字节**逐字节 memcpy 进 Go 全局对象:

```asm
mov  rax, qword ptr [rsp+0x70]      ; 参数1 指针
mov  rcx, qword ptr [rsp+0x80]      ; 参数2 长度
...
movzx esi, byte ptr [rdx+rbx]       ; 逐字节拷贝
mov  byte ptr [rax+rbx], sil
...
lea  rax, [rip+0x1141a70]           ; 全局 key 对象
call runtime.newobject
```

=> **密钥不是写死在二进制里的常量**, 而是运行期由调用方注入. 与前面的 `zKit/zLock`(锁模块) 并列, 指向「密钥跟授权走」

这也解释了此前的全部负结果: 包体先压缩再 AES, 所以 zlib/lzma/LZ4/brotli/zstd 一个都解不开, 熵恒为 8.0

**结论**: 纯离线自解必须先拿到 `SetBookKey` 的调用方(在 C++ 侧或 Go 的锁模块里)所注入的密钥; 否则只能由软件自身在运行期解密.

## 7 打包管线(统一口径, 推断)

1. 表对象(`TableBaseObject` / `JJB*Bean`)按 `QDataStream` 序列化
2. 压缩(自研 LZ 族; LZ4 block/frame、brotli、zstd、zlib、lzma 已全部排除, 见第 5 节)
3. `zKit/zZip/crypt` 的 AES 加密, 密钥由 `SetBookKey` 运行期注入(见 6.3)
4. 套 `5A 75` 外层标记 + 16 字节 `JJBP` 头落盘

支持该链路的读数: 头字段稳定; 同名表偏移 14 跨包一致; 压缩比 0.154–0.171 且熵恒 8.0; 两包包体共有 `5A 75` 前缀(1/65536 概率反证外层未加密); Go 侧有完整 AES 实现与运行期密钥注入点.

反向读序 4 → 3 → 2 → 1; 其中第 3 步需运行期密钥, **这是离线自解的死结**.

## 8 对项目的影响与处置

- 分部分项明细只存在 `0\<N>\3003`(JJBP), **直读不可行**
- 措施与总价措施在 `3004` / `3005`(UTF-16 记录)里, 可解出编码与文本, 数值段需按定长记录逐段切
- 路线 A(推荐, 零逆向): N10 GUI → 报表模块勾表-08 / 表-11 → 导出 Excel → 走本仓套版脚本
- 路线 B(硬解): 条件已具备(Ghidra 12.2 在 `D:\Ghidra`, 配套 JDK25 同目录; `zTranN10.dll` 已脱壳落盘 66.9 MB). 但 6.3 表明密钥运行期注入且与授权绑定, **硬解最多还原压缩层, 拿不到密钥**, 故路线 A 仍是正解

## 9 复现

```python
import zipfile
p = r"C:/Users/LANE/Desktop/建模与计价工作/03-参考资料/四川优邦智能科技有限公司营山厂区项目.GCFX"
with zipfile.ZipFile(p) as zf:
    idx = {n.replace("\\", "/"): n for n in zf.namelist()}
    b = zf.read(idx["0/2/3003"])
print(b[:4], b[4:8].hex(" "), int.from_bytes(b[10:14], "little"), b[14:16].hex())
# b'JJBP' 01 01 01 00 363752 283e
```

探查脚本(临时件, 未入仓, 位置 `E:\Dev\Cache\dsh-scratch\20261209-gcfx\`):
`jjbp_all.py`(全 JJBP 表头统计) / `classify.py`(逐表明文-二进制分类) / `try_lzma.py`(LZMA/LZ4 参数扫) / `crack.py`(公用编码排除) / `codec_names.py`(算法名检索) / `cn_strings.py`(中文错误串)

## 10 未验

- 偏移 14 的确切语义(路径 CRC16 还是类型码)
- 压缩算法本身尚未还原(自研 LZ 族; 已排除 LZ4/brotli/zstd/zlib/lzma)
- `SetBookKey` 的密钥注入方未追到底(运行期全局 `0x5ddc5000`–`0x5ddc5018`; 注入前有 `0x5ad13740` 布尔校验与 `0x4353`=`SC` 地区判定)
- AES 模式与 IV 来源未定(包体长度 mod 16 散布 0/1/2/10/12/13/14, 已排除 ECB/CBC, 只剩流式或 GCM)
- `HyEncrypt` 换位链与 JJBP 表体的关系(现有证据指向「审核件防抄」而非表体)
- 换位粒度(字节级 / 记录级 / 字段级)
- 工程密码对包体的影响(未做加密码样本对照)
