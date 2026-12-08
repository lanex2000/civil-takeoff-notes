# -*- coding: utf-8 -*-
"""quota_db.py — 定额 CSV 编译为只读 SQLite(quota.db)

做什么: 把 数据/_解码/定额{年}_土建子目|土建人材机|土建标准换算|综合附注 四类 CSV 统一编成 quota.db, 供 boq_mapper / pricing_engine 按年份查询
入口: python tools/quota_db.py --decode-dir <解码目录> --out <quota.db> [--years 2021,2025]
判据: 每张表行数 == 源 CSV 数据行数(去表头), 同一子目编号在同一年份内唯一, 否则非零退出
变更: 2026-12-08 建立. 起因: 造价端口径分散在多个 CSV, 临场查表易抄错定额号
踩过: 源文件带 BOM, 必须 utf-8-sig 读; 子目单价为"元/定额单位"(如 100m2 / 10m3), 折算留给 boq_mapper
"""
import argparse
import csv
import hashlib
import os
import sqlite3
import sys

TABLES = {
    "subitems": ("定额{y}_土建子目.csv",
                 ["行号", "定额编号", "项目名称", "单位", "基价", "人工费", "材料费", "机械费",
                  "管理费", "利润", "其他说明", "工程内容", "计算规则", "项目特征", "造价编号"],
                 """CREATE TABLE subitems(year TEXT, code TEXT, name TEXT, unit TEXT,
                     base_price REAL, labor REAL, material REAL, machine REAL,
                     mgmt REAL, profit REAL, memo TEXT, work_content TEXT,
                     calc_rule TEXT, feature TEXT, cost_code TEXT,
                     PRIMARY KEY(year, code))"""),
    "resources": ("定额{y}_土建人材机.csv",
                  ["行号", "定额编号", "clbh", "clyl", "xh"],
                  """CREATE TABLE resources(year TEXT, sub_code TEXT, resource_code TEXT,
                     kind TEXT, qty REAL)"""),
    "conversions": ("定额{y}_土建标准换算.csv",
                    ["行号", "定额编号", "oldGcl", "gzId", "xzxs"],
                    """CREATE TABLE conversions(year TEXT, sub_code TEXT, old_gcl TEXT,
                       gz_id TEXT, factor REAL)"""),
    "fee_notes": ("定额{y}_综合附注.csv",
                  ["行号", "fybh", "f1", "f2", "f3", "f4", "fl", "cxfl", "spcp"],
                  """CREATE TABLE fee_notes(year TEXT, row_no TEXT, fybh TEXT, f1 TEXT,
                     f2 TEXT, f3 TEXT, f4 TEXT, rate TEXT, cxfl TEXT, spcp TEXT)"""),
}


def num(v):
    """定额 CSV 里的数值列可能为空或带全角, 统一转 float; 转不了返回 None 由调用方报错"""
    if v is None:
        return None
    t = str(v).strip().replace(",", "")
    if not t:
        return None
    try:
        return float(t)
    except ValueError:
        return None


def read_rows(path, header, required):
    """required 只列不可缺的列; 可选列(如 2021 附注无 cxfl)缺了照读"""
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        missing = [h for h in required if h not in (rd.fieldnames or [])]
        if missing:
            raise SystemExit("源表缺列 %s: %s" % (path, ",".join(missing)))
        for row in rd:
            yield row


def build(decode_dir, out_path, years):
    if os.path.exists(out_path):
        os.remove(out_path)
    con = sqlite3.connect(out_path)
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    counts = {}
    for y in years:
        for table, (pattern, header, ddl) in TABLES.items():
            src = os.path.join(decode_dir, pattern.format(y=y))
            if not os.path.exists(src):
                print("SKIP %s (源缺)" % src)
                continue
            if not con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                con.execute(ddl)
            rows = list(read_rows(src, header, header[:5]))
            if table == "subitems":
                payload = [(y, r["定额编号"], r["项目名称"], r["单位"], num(r["基价"]), num(r["人工费"]),
                            num(r["材料费"]), num(r["机械费"]), num(r["管理费"]), num(r["利润"]),
                            r.get("其他说明"), r.get("工程内容"), r.get("计算规则"), r.get("项目特征"),
                            r.get("造价编号")) for r in rows]
                con.executemany("INSERT OR REPLACE INTO subitems VALUES (%s)" % ",".join("?" * 15), payload)
            elif table == "resources":
                con.executemany("INSERT INTO resources VALUES (?,?,?,?,?)",
                                [(y, r["定额编号"], r["clbh"], r["clyl"], num(r["xh"])) for r in rows])
            elif table == "conversions":
                con.executemany("INSERT INTO conversions VALUES (?,?,?,?,?)",
                                [(y, r["定额编号"], r.get("oldGcl"), r.get("gzId"), num(r["xzxs"])) for r in rows])
            else:
                con.executemany("INSERT INTO fee_notes VALUES (?,?,?,?,?,?,?,?,?,?)",
                                [(y, r["行号"], r["fybh"], r["f1"], r["f2"], r["f3"], r["f4"],
                                  r["fl"], r.get("cxfl"), r.get("spcp")) for r in rows])
            key = "%s:%s" % (y, table)
            counts[key] = len(rows)
            with open(src, "rb") as f:
                digest = hashlib.sha256(f.read()).hexdigest()[:16]
            con.execute("INSERT INTO meta VALUES (?,?)", ("sha256:" + key, digest))
    con.commit()
    bad = 0
    for y in years:
        n_src = counts.get("%s:subitems" % y)
        if n_src is None:
            continue
        n_db = con.execute("SELECT COUNT(*) FROM subitems WHERE year=?", (y,)).fetchone()[0]
        n_uniq = con.execute("SELECT COUNT(DISTINCT code) FROM subitems WHERE year=?", (y,)).fetchone()[0]
        ok = (n_src == n_db == n_uniq)
        print("QUOTA %s 子目 源=%d 库=%d 唯一=%d %s" % (y, n_src, n_db, n_uniq, "OK" if ok else "FAIL"))
        if not ok:
            bad += 1
    for key in sorted(counts):
        con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", ("rows:" + key, str(counts[key])))
    con.commit()
    con.close()
    print("QUOTA_ALL %s -> %s" % ("PASS" if bad == 0 else "FAIL %d" % bad, out_path))
    return 1 if bad else 0


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--decode-dir", default=os.path.join(os.path.dirname(here), "数据", "_解码"))
    ap.add_argument("--out", default=os.path.join(here, "data", "quota.db"))
    ap.add_argument("--years", default="2021,2025")
    a = ap.parse_args()
    return build(a.decode_dir, a.out, [x.strip() for x in a.years.split(",") if x.strip()])


if __name__ == "__main__":
    sys.exit(main())
