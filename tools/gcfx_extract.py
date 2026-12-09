# -*- coding: utf-8 -*-
"""gcfx_extract.py — 从计价软件云工程包 .GCFX 抽取清单/配置(双结构)

做什么: GCFX 是 zip 容器, 本工具认两套结构
        A 宏业/广联达: 主清单表 fj/zk/0/3, UTF-16LE 键值对序列, 按 bh 切记录 -> 逐条清单
        B 斯维尔:       分部分项明细表 0/[2-4]/3003 是 JJBP 压缩二进制(魔数 4A4A4250, 熵 8.00,
                        zlib 与 lzma 直解均失败), **未解**; 只读两层:
                        工程配置 0/0/1001(键值对) 与 单价措施费率行 0/2/3004
入口: python gcfx_extract.py --gcfx <工程.GCFX> --out <结果.csv>
判据: 宏业 -> bh 为 12 位清单编码且 hj 可累加; 斯维尔 -> 只出配置行与费率行, 清单三列(工程量/单价/合价)必须为空
变更: 2026-12-08 建立(宏业); 2026-12-09 加斯维尔识别, 按收窄口径只读配置与费率, 清单不读
踩过: 宏业表是键值对不是定长结构, 按列宽切会错位;
      斯维尔 3004 里的 12 位码是 0116xx 措施编码, 早期版本把它当清单行导出是错的口径, 已改为费率行
"""
import argparse
import csv
import io
import re
import zipfile

# ---- A 宏业/广联达 ----
KEY = {"bh", "xh", "dbname", "dj", "dw", "gcl", "hj", "iszb", "mbid", "sjgcl", "ysbh",
       "zdyxsw", "zyname", "xmmc", "xmtz", "gznr", "dwgc", "clmc", "clxh"}
MAIN_TABLE = "fj/zk/0/3"

# ---- B 斯维尔 ----
SIWEI_CFG = "0/0/1001"      # 工程配置: 工程名称/所在地区/编制人...
SIWEI_MARK = "所在地区"      # 认出斯维尔包的标志串
SIWEI_RATE = "0/2/3004"     # 单价措施表: 费率行(措施编码 + 名称 + 费率)
SIWEI_JJBP = ("0/2/3003", "0/3/3003", "0/4/3003", "0/0/1005")
JJBP_MAGIC = b"JJBP"
# 只留有把握的键: 招标人/发包人这类在包里常把别名写成值(如 "(招标人)"), 读出来是噪声
CFG_KEYS = ("工程名称", "所在地区", "标段", "施工单位", "工程规模", "编制人", "复核人")
CTRL = r"[\x00-\x1f]"
RUN = r"[^\x00-\x1f]{1,40}"
NUM_RE = re.compile(r"-?\d+(\.\d+)?")
# 措施费率行: [12 位措施编码][9 位父码][名称][费率], 各段之间隔着 2 字节长度前缀
RATE_RE = re.compile(r"(\d{12})[^\x20-\x7e\u4e00-\u9fa5]{1,4}(\d{9})"
                     r"[^\x20-\x7e\u4e00-\u9fa5]{1,4}([\u4e00-\u9fa5（）()]{2,24})"
                     r"[^\x20-\x7e\u4e00-\u9fa5]{1,4}([0-9.]+%)")

FIELDS = ["bh", "xmmc", "dw", "gcl", "dj", "hj", "dwgc", "gznr"]


# ---------- A 宏业 ----------
def parse_table(raw):
    """A 宏业: UTF-16LE 键值对流 -> 记录列表"""
    tokens = [t for t in re.split(r"[\x00-\x1f\ufffd]+", raw.decode("utf-16-le", "ignore")) if t]
    recs, cur, i = [], {}, 0
    while i < len(tokens) - 1:
        t = tokens[i]
        if t in KEY:
            nxt = tokens[i + 1]
            if t == "bh" and cur:
                recs.append(cur)
                cur = {}
            # 缺字段记录会让下一个键名顶到值位(如 istempremoverow), 这类必须跳过
            if nxt in KEY or not _plausible(t, nxt):
                i += 1
                continue
            cur[t] = nxt
            i += 2
        else:
            i += 1
    if cur:
        recs.append(cur)
    good = []
    for r in recs:
        if not re.fullmatch(r"\d{12}", r.get("bh", "")):
            continue
        if r.get("dw") == "dw":
            continue
        if not re.fullmatch(r"-?\d+(\.\d+)?", r.get("hj", "") or ""):
            continue
        if not re.fullmatch(r"-?\d+(\.\d+)?", r.get("dj", "") or ""):
            continue
        good.append(r)
    return good


def _plausible(key, val):
    """值位合理性: 数字类必须像数字, 文本类不许是内部指令串"""
    if val in ("istempremoverow", "null", "None") or val.startswith("istem"):
        return False
    if key in ("dj", "gcl", "hj", "iszb", "mbid", "sjgcl", "ysbh", "zdyxsw"):
        return bool(re.fullmatch(r"-?\d+(\.\d+)?", val))
    return True


# ---------- B 斯维尔 ----------
def _val_around(s, key):
    """配置值是裸文本: 有的写在键前(所在地区), 有的写在键后(工程名称), 两边都试"""
    i = s.find(key)
    if i < 0:
        return ""
    m_after = re.search(RUN, s[i + len(key):])
    if m_after and m_after.group(0) != key:
        return m_after.group(0)
    m_before = re.search(RUN + r"$", s[:i])
    return m_before.group(0) if m_before and m_before.group(0) != key else ""


def parse_cfg_dict(raw):
    s = raw.decode("utf-16-le", "ignore")
    out = {}
    for k in CFG_KEYS:
        v = _val_around(s, k)
        if v and not v.startswith("(") and v not in CFG_KEYS:   # 见 CFG_KEYS 注释: 别名噪声不要
            out[k] = v
    return out


def parse_siwei_config(raw):
    out = []
    for k, v in parse_cfg_dict(raw).items():
        out.append({"bh": "", "xmmc": k, "dw": "", "gcl": "", "dj": "", "hj": "",
                    "dwgc": "工程配置", "gznr": v})
    return out


def parse_siwei_units(z, cfg_name, proj, rate=""):
    """单项工程配置(*/3001): 逐栋读所在地区等, 与项目级逐项比对, 不一致就留痕

    踩过的坑: 只看项目级 0/0/1001 会漏 —— 项目级改成营山, 底下三栋的 3001 还停在成都市区
    """
    base = "/".join(cfg_name.replace("\\", "/").split("/")[:-1])   # 0/0
    prefix = base.rsplit("/", 1)[0] if "/" in base else ""
    out, warns = [], []
    for n in z.namelist():
        nn = n.replace("\\", "/")
        if nn.rsplit("/", 1)[-1] != "3001":
            continue
        cfg = parse_cfg_dict(z.read(n))
        if not cfg:
            continue
        reg = cfg.get("所在地区", "")
        diffs = [k for k, v in cfg.items() if k in proj and proj[k] != v]
        note = "所在地区=%s" % (reg or "未读到")
        if rate:
            note += "; 取费模板人工费调整=%s" % rate
        if diffs:
            note += "; 与项目级不一致: " + ", ".join("%s(项目级=%s)" % (k, proj[k]) for k in diffs)
            out.append({"bh": "", "xmmc": "单体配置 %s" % nn, "dw": "", "gcl": "", "dj": "",
                        "hj": "", "dwgc": "工程配置(单体)", "gznr": note})
        else:
            out.append({"bh": "", "xmmc": "单体配置 %s" % nn, "dw": "", "gcl": "", "dj": "",
                        "hj": "", "dwgc": "工程配置(单体)", "gznr": note + "; 与项目级一致"})
        if "所在地区" in diffs:
            warns.append("[WARN][REGION] %s 所在地区=%s, 项目级=%s"
                         % (nn, reg, proj.get("所在地区", "")))
        for k in diffs:
            if k != "所在地区":
                warns.append("[WARN][CFG] %s 的 %s=%s, 项目级=%s"
                             % (nn, k, cfg[k], proj[k]))
    return out, warns, prefix


def parse_siwei_rates(raw):
    """措施费率行: 只出 编码/名称/费率, 工程量与单价合价列一律留空(不是清单明细)"""
    s = raw.decode("utf-16-le", "ignore")
    out = []
    for code, _parent, name, rate in RATE_RE.findall(s):
        out.append({"bh": code, "xmmc": name, "dw": "%", "gcl": "",
                    "dj": rate.rstrip("%"), "hj": "", "dwgc": "单价措施费率(非清单)",
                    "gznr": "费率 %s, 并列独立不计基数" % rate})
    return out


def _by_base(z, base):
    """斯维尔多单位包会把表放在 1/0/1001 这类带前缀目录里, 不能只认 0/0/1001"""
    return [n for n in z.namelist() if n.replace("\\", "/").rsplit("/", 1)[-1] == base]


def detect(z):
    """先试宏业, 再试斯维尔; 都不认就报错并列包内表"""
    names = [n.replace("\\", "/") for n in z.namelist()]
    if MAIN_TABLE in names:
        recs = parse_table(z.read(MAIN_TABLE))
        if recs:
            return "宏业/广联达(fj/zk/0/3 键值对)", MAIN_TABLE, recs
    # 斯维尔: 认「1001 里有 所在地区 串」, 或包内存在 JJBP 压缩表(清单明细专用封装)
    # 早期/精简包 1001 里没有「所在地区」, 退一步认「工程名称」这个必有键
    cfg = next((n for n in _by_base(z, "1001")
                if SIWEI_MARK in z.read(n).decode("utf-16-le", "ignore")), None)
    if cfg is None:
        cfg = next((n for n in _by_base(z, "1001")
                    if "工程名称" in z.read(n).decode("utf-16-le", "ignore")), None)
    if cfg is None and any(z.read(n)[:4] == JJBP_MAGIC for n in z.namelist()
                           if n.replace("\\", "/").rsplit("/", 1)[-1] in ("3003", "1005")):
        cfg = (_by_base(z, "1001") or [None])[0]
    if cfg:
        proj = parse_cfg_dict(z.read(cfg))
        rows = parse_siwei_config(z.read(cfg))
        rate = ""
        for n in _by_base(z, "1003"):
            m = re.search(r"人工费调整.{0,80}?(\d+\.\d+)%",
                          z.read(n).decode("utf-16-le", "ignore"), re.S)
            if m:
                rate = m.group(1) + "%"
                break
        unit_rows, warns, _pre = parse_siwei_units(z, cfg, proj, rate)
        rows += unit_rows
        if rate:
            rows.append({"bh": "", "xmmc": "取费模板", "dw": "", "gcl": "", "dj": rate, "hj": "",
                         "dwgc": "取费模板", "gznr": "人工费调整 A.2 = %s(模板口径)" % rate})
        best, best_n = None, 0
        for n in _by_base(z, "3004"):
            c = len(RATE_RE.findall(z.read(n).decode("utf-16-le", "ignore")))
            if c > best_n:
                best, best_n = n, c
        if best:
            rows += parse_siwei_rates(z.read(best))
        for w in warns:
            print(w)
        return ("斯维尔(仅配置与措施费率; 清单明细 JJBP 压缩未解)",
                cfg + ("+" + best if best else ""), rows)
    raise SystemExit("两套结构都没认出; 包内表(前 40): %s" % ", ".join(sorted(names)[:40]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gcfx", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    with zipfile.ZipFile(a.gcfx) as z:
        struct, table, recs = detect(z)
        jjbp = [n for n in z.namelist()
                if n.replace("\\", "/") in SIWEI_JJBP and z.read(n)[:4] == JJBP_MAGIC]
    total = sum(float(r["hj"]) for r in recs if NUM_RE.fullmatch(r.get("hj", "") or ""))
    with io.open(a.out, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in recs:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    print("结构 %s | 表 %s | 行 %d | 合价合计 %.2f | -> %s" % (struct, table, len(recs), total, a.out))
    if jjbp:
        print("清单明细未解: %s 为 JJBP 压缩(魔数 4A4A4250, 熵 8.00, zlib/lzma 直解失败)"
              % ", ".join(jjbp))


if __name__ == "__main__":
    main()
