# -*- coding: utf-8 -*-
"""import_n10_library.py — 把清单计价专家N10 库里的结构化数据抽成 CSV 入仓

做什么: 只读连 N10 的 SQLite 库(DE_SC25 定额/QDZK 清单/MASTER 费用类/LJYTGZK 钢筋规则/CLMASTER 材料主表),
        按白名单逐表导出 CSV 到 data/n10/, 并写 README 索引(来源库、表名、行数、列、抽取时间与上限)
入口: python -X utf8 tools/import_n10_library.py --n10-dir "D:/清单计价专家N10/DATABASE"
判据: 每张导出表行数 == 源库 count(未设上限时) 或 == 上限; 索引逐文件列出
变更: 2026-12-09 建立. 起因: 大人要求把计价软件里能翻到的数据都入仓, 供算量与组价复现
踩过: 不搬原始 .DB3(合计 875 MB), 只导结构化表; BZCL 的关键字表 47 万行属软件检索词库, 不导
"""
import argparse
import csv
import io
import os
import sqlite3
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PLAN = [
    ("DE_SC25.DB3", "tj_de", None, "土建定额子目"),
    ("DE_SC25.DB3", "tj_yl", None, "土建人材机消耗"),
    ("DE_SC25.DB3", "zs_de", None, "装饰定额子目"),
    ("DE_SC25.DB3", "zs_yl", None, "装饰人材机消耗"),
    ("DE_SC25.DB3", "sz_de", None, "市政定额子目"),
    ("DE_SC25.DB3", "sz_yl", None, "市政人材机消耗"),
    ("DE_SC25.DB3", "fl_de", None, "园林定额子目"),
    ("DE_SC25.DB3", "jx_de", None, "机械定额子目"),
    ("DE_SC25.DB3", "zp_de", None, "装配式定额子目"),
    ("DE_SC25.DB3", "zj_de", None, "构筑物定额子目"),
    ("DE_SC25.DB3", "fw_de", None, "房屋修缮定额子目"),
    ("DE_SC25.DB3", "zh_fl", None, "综合费率(含地市与工程类别)"),
    ("DE_SC25.DB3", "zh_fy", None, "综合费用项定义"),
    ("DE_SC25.DB3", "ps_fl", None, "安装工程费率"),
    ("DE_SC25.DB3", "ps_fy", None, "安装工程费用项"),
    ("DE_SC25.DB3", "cllb", None, "定额册别"),
    ("QDZK.DB3", "qdzk_qdinfo", None, "清单项目库(编码/名称/单位/特征)"),
    ("QDZK.DB3", "qdzk_qddy", None, "清单-定额对应"),
    ("QDZK.DB3", "qdzk_zbqd", None, "招标清单模板"),
    ("QDZK.DB3", "qdzk_qdlb_lb", None, "清单章节"),
    ("QDZK.DB3", "qdzk_ddw", None, "清单计量单位"),
    ("MASTER.DB3", "fllb", None, "费用类别"),
    ("MASTER.DB3", "xmtzlb", None, "项目特征类别"),
    ("MASTER.DB3", "zbfyvar", None, "招标费用变量"),
    ("LJYTGZK.DB3", "tlgz_gjgj", None, "钢筋规则-钢筋级别"),
    ("LJYTGZK.DB3", "tlgz_gjqd", None, "钢筋规则-清单"),
    ("LJYTGZK.DB3", "tlgz_gjfl", None, "钢筋规则-分类"),
    ("LJYTGZK.DB3", "tlgz_gjfltj", None, "钢筋规则-分类统计"),
    ("LJYTGZK.DB3", "tlgz_gjscx", None, "钢筋规则-计算项"),
    ("LJYTGZK.DB3", "tlgz_gjdjxs", None, "钢筋规则-搭接系数"),
    ("LJYTGZK.DB3", "tlgz_gjzjflxx", None, "钢筋规则-造价分类明细"),
    ("CLMASTER.DB3", "cllb", None, "材料分类"),
    ("CLMASTER.DB3", "dqb", None, "地区表"),
    ("CLMASTER.DB3", "qkb", None, "期价表"),
    ("BZCL_BASICS.DB3", "hydsj_standardmaterialchapter", None, "标准材料章节"),
    # 智能组价规则库(QDZJ): 清单名/特征 -> 推荐定额 的查表数据, 非模型权重
    ("QDZJ.DB3", "aizj_desp_csxx", None, "智能组价-清单名到定额推荐(10 万条)"),
    ("QDZJ.DB3", "aizj_cspz_de", None, "智能组价-参数配置到定额"),
    ("QDZJ.DB3", "aizj_glc", None, "智能组价-关联词表(同义/别名归一)"),
    ("QDZJ.DB3", "de_sc25_clgx", None, "定额-材料关联(材料名/规格/单价/单位用量)"),
]


# 期价库: 每库覆盖 21 个地市的一期信息价, 表 cljgb 无期号字段, 只能按地区导出
MATPRICE_DBS = [
    ("ca31d1a2edd848b7be6566357eb7da76.db3", "nanchong_A"),
    ("705b62035e854c19b74e90d9786e3329.db3", "nanchong_B"),
]
MATPRICE_DQ_SQL = "dqdm like '5104%'"  # 南充市及辖区


def dump(con, table, out_path, cap):
    cur = con.execute('SELECT * FROM "%s"' % table)
    cols = [d[0] for d in cur.description]
    n = 0
    with io.open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for row in cur:
            w.writerow(["" if v is None else v for v in row])
            n += 1
            if cap and n >= cap:
                break
    return cols, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n10-dir", default="D:/清单计价专家N10/DATABASE")
    ap.add_argument("--out-dir", default=os.path.join(HERE, "data", "n10"))
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    conns, index, total = {}, [], 0
    for db, table, cap, desc in PLAN:
        p = os.path.join(a.n10_dir, db)
        if db not in conns:
            if not os.path.exists(p):
                print("SKIP 库缺失", db)
                continue
            conns[db] = sqlite3.connect("file:%s?mode=ro" % p.replace(chr(92), "/"), uri=True)
        con = conns[db]
        try:
            src_n = con.execute('SELECT COUNT(*) FROM "%s"' % table).fetchone()[0]
        except sqlite3.Error:
            print("SKIP 表缺失", db, table)
            continue
        fn = "%s__%s.csv" % (os.path.splitext(db)[0].lower(), table)
        cols, n = dump(con, table, os.path.join(a.out_dir, fn), cap)
        sz = os.path.getsize(os.path.join(a.out_dir, fn))
        total += sz
        index.append((db, table, desc, src_n, n, cap, len(cols), sz, fn))
        print("OUT %-24s %7d/%-7d %8.1f KB %s" % (table, n, src_n, sz / 1024.0, desc))
    lines = ["# 清单计价专家N10 库抽取件", "",
             "> 抽取 %s | 来源目录 %s | 只读连库, 不拷原始 .DB3(合计约 875 MB)" % (
                 time.strftime("%Y-%m-%d %H:%M"), a.n10_dir), "",
             "| 源库 | 表 | 内容 | 源行数 | 导出行数 | 上限 | 列数 | 大小 | 文件 |",
             "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for db, table, desc, src_n, n, cap, nc, sz, fn in index:
        lines.append("| %s | %s | %s | %d | %d | %s | %d | %.1f KB | %s |" %
                     (db, table, desc, src_n, n, cap or "-", nc, sz / 1024.0, fn))
    lines += ["", "## 口径说明", "",
              "- 定额子目表(*_de)含 定额号/名称/单位/基价/人工/材料/机械/管理费/利润; 人材机表(*_yl)含分项消耗。",
              "- zh_fl 是综合费率表(含地市与工程类别), 安全文明/规费等费率口径以此为准。",
              "- 清单库 qdzk_qdinfo 是国标清单项目(编码/名称/单位/特征), qdzk_qddy 是清单-定额对应关系。",
              "- 材料库只导分类/地区/期价与标准材料章节; 关键字表(47 万行)属软件检索词库, 未导。",
              "- 未导: QDZJ.DB3 的 AI 组价算法表(十万级行, 属软件内部算法数据)。", "",
              "合计约 %.1f MB。" % (total / 1048576.0)]
    with io.open(os.path.join(a.out_dir, "README.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    # 期价库: 南充市 2026 年 8/9 月两个候选库(库内无期号字段, 两个都导, 由 067 口径书对照认定)
    mdir = os.path.join(a.n10_dir, "MATERINfOPRICEDB")
    for fn_db, tag in MATPRICE_DBS:
        p = os.path.join(mdir, fn_db)
        if not os.path.exists(p):
            print("SKIP 期价库缺失", fn_db)
            continue
        con = sqlite3.connect("file:%s?mode=ro" % p.replace(chr(92), "/"), uri=True)
        out = os.path.join(a.out_dir, "matprice_%s_%s.csv" % (tag, "nanchong"))
        cur = con.execute("SELECT clmc,clgg,cldw,csj,hsj,clpp,clcd,clms FROM cljgb WHERE " + MATPRICE_DQ_SQL)
        cols = [d[0] for d in cur.description]
        n = 0
        with io.open(out, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(cols)
            for row in cur:
                w.writerow(["" if v is None else v for v in row])
                n += 1
        sz = os.path.getsize(out)
        total += sz
        print("OUT 期价 %-28s %5d 行 %7.1f KB" % (tag, n, sz / 1024.0))
    print("合计 %.1f MB" % (total / 1048576.0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
