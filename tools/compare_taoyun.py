# -*- coding: utf-8 -*-
"""compare_taoyun.py — 泰运审定册 vs 我方合订本 的数据对照(缺/多/偏差)

做什么: 抽泰运两册与我方合订本 F.1.1/F.1.2 的清单子目(名称/单位/量/单价/合价), 规范化名称后全外连接
入口: python -X utf8 tools/compare_taoyun.py
判据: 三张表条数与合计金额自洽; 匹配规则与不可比项在输出里写明
变更: 2026-12-10 建
踩过: 泰运 F.1.1 表头占 5 行(数据从第 6 行起), 我方 4 行(第 4 行起); 泰运列序 名称3/单位5/量6/单价7/合价8
"""
import re

import openpyxl

W = r"C:/Users/LANE/Desktop/建模与计价工作"
TY = [W + "/03-参考资料/泰运荣达新型材料智能制造生产基地项目（±0以上审核清单主体）.xlsx",
      W + "/03-参考资料/泰运荣达新型材料智能制造生产基地项目（±0以下审核清单）.xlsx"]
OURS = r"E:/Dev/工作/斯维尔建模/civil-takeoff-notes/deliverables/cost/四川优邦智能科技有限公司营山厂区项目-六单位工程合订本.xlsx"


def norm2(nm):
    """二级键: 再去掉混凝土标号与「现浇混凝土/现浇构件」等前缀词, 用于放宽匹配"""
    s = norm(nm)
    s = re.sub(r"C\d\d", "", s)
    for w in ("现浇混凝土", "现浇构件", "现浇", "混凝土", "工程"):
        s = s.replace(w, "")
    return s


def norm(nm):
    s = str(nm or "").strip()
    s = s.replace("（", "(").replace("）", ")").replace("　", " ")
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"\([^)]*\)$", "", s)      # 去尾部括号后缀
    s = re.sub(r"\([^)]*\)", "", s)       # 去中间括号
    return s


def pull_ty():
    rows = []
    for path in TY:
        wb = openpyxl.load_workbook(path, data_only=True)
        for sn in wb.sheetnames:
            if not (sn.startswith("F.1.1") or sn.startswith("F.1.2")):
                continue
            ws = wb[sn]
            bld = ""
            for r in range(1, 5):
                v = str(ws.cell(r, 1).value or "")
                m = re.search(r"项目\\?(.+?)(【|$)", v)
                if "工程名称" in v:
                    bld = v.split("\\")[-1][:20]
            for r in range(6, ws.max_row + 1):
                code_ = ws.cell(r, 2).value
                nm = ws.cell(r, 3).value
                if not nm or not (isinstance(code_, str) and len(str(code_).strip()) == 12):
                    continue
                rows.append(dict(code=str(code_).strip(), name=norm(nm), raw=str(nm),
                                 unit=str(ws.cell(r, 5).value or "").strip(),
                                 qty=ws.cell(r, 6).value, price=ws.cell(r, 7).value,
                                 amt=float(ws.cell(r, 8).value or 0) if ws.cell(r, 8).value is not None else 0.0,
                                 bld=bld, src="泰运"))
    return rows


def pull_ours():
    wb = openpyxl.load_workbook(OURS, data_only=True)
    rows = []
    for sn in wb.sheetnames:
        if not (sn.startswith("F.1.1") or sn.startswith("F.1.2")):
            continue
        ws = wb[sn]
        for r in range(4, ws.max_row + 1):
            code_ = ws.cell(r, 2).value
            nm = ws.cell(r, 3).value
            if not nm or not (isinstance(code_, str) and len(str(code_).strip()) == 12):
                continue
            rows.append(dict(code=str(code_).strip(), name=norm(nm), raw=str(nm),
                             unit=str(ws.cell(r, 5).value or "").strip(),
                             qty=ws.cell(r, 4).value, price=ws.cell(r, 6).value,
                             amt=float(ws.cell(r, 7).value or 0) if ws.cell(r, 7).value is not None else 0.0,
                             src="我方"))
    return rows


def main():
    ty, us = pull_ty(), pull_ours()
    # 键改用清单编码前 9 位(2013 规范: 分部2位+清单7位), 后 3 位只是顺序码; 名称仅作辅助
    tyk, usk = {}, {}
    for x in ty:
        tyk.setdefault((x["code"][:9], x["unit"]), []).append(x)
    for x in us:
        usk.setdefault((x["code"][:9], x["unit"]), []).append(x)
    miss = [(k, v) for k, v in tyk.items() if k not in usk]
    extra = [(k, v) for k, v in usk.items() if k not in tyk]
    both = [(k, tyk[k], usk[k]) for k in tyk if k in usk]
    print("泰运清单 %d 条(%d 类) | 我方 %d 条(%d 类) | 可配 %d 类"
          % (len(ty), len(tyk), len(us), len(usk), len(both)))
    m_amt = round(sum(y["amt"] for _, vs in miss for y in vs), 2)
    e_amt = round(sum(y["amt"] for _, vs in extra for y in vs), 2)
    print("== 缺(泰运有我没有): %d 类 / 合计 %.2f 元" % (len(miss), m_amt))
    miss.sort(key=lambda kv: -sum(y["amt"] for y in kv[1]))
    for (nm, u), vs in miss[:15]:
        a = sum(y["amt"] for y in vs)
        print("   %-28s %-5s 量 %10s 单价 %9s 合价 %12.2f" % (nm[:28], u, vs[0]["qty"], vs[0]["price"], a))
    print("== 多(我方有泰运没有): %d 类 / 合计 %.2f 元" % (len(extra), e_amt))
    extra.sort(key=lambda kv: -sum(y["amt"] for y in kv[1]))
    for (nm, u), vs in extra[:15]:
        a = sum(y["amt"] for y in vs)
        print("   %-28s %-5s 量 %10s 单价 %9s 合价 %12.2f" % (nm[:28], u, vs[0]["qty"], vs[0]["price"], a))
    dev = []
    for (nm, u), a, b in both:
        pa = float(a[0]["price"] or 0); pb = float(b[0]["price"] or 0)
        if not pa or not pb:
            continue
        d = (pb - pa) / pa * 100
        if abs(d) > 15:
            dev.append((abs(d), d, nm, u, a[0]["qty"], b[0]["qty"], pa, pb))
    dev.sort(reverse=True)
    print("== 偏差>15%%: %d 类(展示前 30)" % len(dev))
    for ad, d, nm, u, qa, qb, pa, pb in dev[:30]:
        print("   %+7.1f%% %-26s %-4s 泰运 %10s@%9.2f | 我方 %10s@%9.2f" % (d, nm[:26], u, qa, pa, qb, pb))


if __name__ == "__main__":
    main()
