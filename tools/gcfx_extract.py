# -*- coding: utf-8 -*-
"""gcfx_extract.py — 从广联达云计价 .GCFX 工程包抽取清单表
做什么: GCFX 是 zip 容器, 内含 0\\0\\<表号> 与 fj\\zk\\0\\<表号> 若干私有二进制表;
        主清单表 fj/zk/0/3 用 UTF-16LE 存键值对序列, 按 bh(清单编码) 切记录即可还原
入口: python gcfx_extract.py --gcfx <工程.GCFX> --out <清单.csv>
判据: 抽出的 bh 为 12 位清单编码; 合价 hj 可累加; 记录数稳定
变更: 2026-12-08 建立, 起因: 需要对照外部审核清单的清单粒度与措施费口径
踩过: 表是键值对不是定长结构; 直接按列宽切会错位; 必须按 KEY 白名单两两取
"""
import argparse
import csv
import io
import os
import re
import zipfile

KEY = {"bh", "xh", "dbname", "dj", "dw", "gcl", "hj", "iszb", "mbid", "sjgcl", "ysbh",
       "zdyxsw", "zyname", "xmmc", "xmtz", "gznr", "dwgc", "clmc", "clxh"}
MAIN_TABLE = "fj/zk/0/3"


def parse_table(raw):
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
    # 只保留有 12 位清单编码、且单价/合价为数字、单位没被串位(dw=='dw')的记录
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gcfx", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--table", default=MAIN_TABLE)
    a = ap.parse_args()

    # zip 内条目名既可能是 / 也可能是 \\, 统一归一化后再匹配
    want = a.table.replace("\\", "/")
    with zipfile.ZipFile(a.gcfx) as z:
        hit = [n for n in z.namelist() if n.replace("\\", "/") == want]
        if not hit:
            raise SystemExit("包内找不到清单表 %s" % want)
        raw = z.read(hit[0])
    recs = parse_table(raw)
    total = sum(float(r["hj"]) for r in recs if re.fullmatch(r"-?\d+(\.\d+)?", r.get("hj", "")))
    with io.open(a.out, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["bh", "xmmc", "dw", "gcl", "dj", "hj", "dwgc", "gznr"])
        w.writeheader()
        for r in recs:
            w.writerow({k: r.get(k, "") for k in w.fieldnames})
    print("清单 %d 条 | 合价合计 %.2f | -> %s" % (len(recs), total, a.out))


if __name__ == "__main__":
    main()
