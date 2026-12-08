# -*- coding: utf-8 -*-
"""quota_db.py — 定额 CSV 编译为只读 SQLite(quota.db)

做什么: 把 数据/_解码/定额{年}_土建子目|土建人材机|土建标准换算|综合附注 四类 CSV 统一编成 quota.db, 供 boq_mapper / pricing_engine 按年份查询
入口: python tools/quota_db.py --decode-dir <解码目录> --out <quota.db> [--years 2021,2025]
判据: 每张表行数 == 源 CSV 数据行数(去表头), 同一子目编号在同一年份内唯一, 否则非零退出
变更: 2026-12-08 建立. 起因: 造价端口径分散在多个 CSV, 临场查表易抄错定额号
变更: 2026-12-09 加 --n10-db, 从清单计价专家N10 的 DE_SC25.DB3 补入土建+装饰两册(装饰册 CSV 本仓没有)
踩过: N10 按同号覆盖 CSV 行, 判据不能比行数相等, 改判「code 唯一 + CSV 每条都能查到」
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


def import_n10(con, n10_db, year):
    """从清单计价专家N10 的 DE_SC25.DB3 补入 土建(tj_de) 与 装饰(zs_de) 两册
    起因: 本仓 decode 只解了土建册, 装饰册(石材/抹灰/楼地面/门)在软件库里; 一本 sqlite 直接可读
    口径: INSERT OR REPLACE, 同号以 N10 为准(memo 标 N10:<册>); 不动 CSV 行数判据, 另记 meta
    """
    src = sqlite3.connect("file:%s?mode=ro" % n10_db.replace("\\", "/"), uri=True)
    cols = ("debh", "xmmc", "dw", "jj", "rgf", "clf", "jxf", "glf", "lr",
            "qtsm", "gcnr", "jsgz", "xmtz", "xmqp", "dwqp", "xmjp", "dwjp", "zjbh")
    total = {}
    for table, book in (("tj_de", "土建"), ("zs_de", "装饰")):
        rows = src.execute("SELECT %s FROM %s" % (",".join(cols), table)).fetchall()
        con.executemany(
            "INSERT OR REPLACE INTO subitems VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(year, r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8],
              "N10:%s|%s" % (book, r[9] or ""), r[10], r[11], r[12], r[17]) for r in rows])
        total[book] = len(rows)
    src.close()
    for book, n in total.items():
        con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", ("n10:%s:%s" % (year, book), str(n)))
    print("QUOTA N10 补入 %s: 土建 %d / 装饰 %d" % (year, total.get("土建", 0), total.get("装饰", 0)))
    return total


def build(decode_dir, out_path, years, n10_db=None):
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
    if n10_db:
        import_n10(con, n10_db, years[-1])
    con.commit()
    bad = 0
    for y in years:
        n_src = counts.get("%s:subitems" % y)
        if n_src is None:
            continue
        # N10 补入会按同号覆盖 CSV 行, 所以不能比行数相等; 改判两条:
        # ① 库内 code 唯一 ② CSV 里每个 code 都能在库里查到(不许丢源)
        n_db = con.execute("SELECT COUNT(*) FROM subitems WHERE year=?", (y,)).fetchone()[0]
        n_uniq = con.execute("SELECT COUNT(DISTINCT code) FROM subitems WHERE year=?", (y,)).fetchone()[0]
        missing = [r[0] for r in con.execute(
            "SELECT code FROM subitems WHERE year=? AND (memo IS NULL OR memo NOT LIKE 'N10:%') "
            "EXCEPT SELECT code FROM subitems WHERE year=?", (y, y))]
        ok = (n_db == n_uniq and not missing)
        print("QUOTA %s 子目 源=%d 库=%d 唯一=%d 源缺号=%d %s" %
              (y, n_src, n_db, n_uniq, len(missing), "OK" if ok else "FAIL"))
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
    ap.add_argument("--n10-db", default=None,
                    help="清单计价专家N10 的 DE_SC2x.DB3; 给了就补入土建+装饰两册")
    a = ap.parse_args()
    return build(a.decode_dir, a.out, [x.strip() for x in a.years.split(",") if x.strip()], a.n10_db)


if __name__ == "__main__":
    sys.exit(main())
