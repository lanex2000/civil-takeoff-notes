"""按「校区 × 规范部位」重洗照片索引:每张照片只归一个主部位

用法:设置环境变量 PHOTO_BASE 指向「按日期拍摄」目录,或作第一个参数传入
  例:  set PHOTO_BASE=D:\\path\\to\\按日期拍摄  &&  python reindex_photos.py

输入:<PHOTO_BASE>\\日志处理\\照片索引_0916.xlsx 的「照片总索引」(日期/文件名/本次改名)
注意:第三列是标记位(填「改」表示本轮改过名),新名就在第二列,不可当文件名用
输出:reindex.csv(日期, 校区, 部位, 文件名),逐日张数应与 dates.csv 一致
"""
import os
import sys
import csv
import collections

import openpyxl

IMG_EXT = (".jpg", ".jpeg", ".png", ".heic", ".bmp", ".webp")

CAMPUS = ["化育云凤交界处", "化育", "云凤", "幼儿园"]

# 楼栋只在一个校区出现,据此反推校区
BUILDING = {
    "育英楼": "化育", "逸夫楼": "化育", "实验楼": "化育", "毓知楼": "化育",
    "毓秀楼": "化育", "启元楼": "化育", "中学宿舍楼": "化育", "教师办公楼": "化育",
    "教师宿舍楼": "化育", "教职工宿舍楼": "化育", "中庭": "云凤", "主楼": "云凤",
}

SYNONYM = {
    "操场": "运动场", "校门": "大门", "楼顶": "屋面", "过道": "通道",
    "运动场周边": "运动场", "雕塑广场": "广场", "园路": "地面",
}

PARTS = [
    "教师宿舍楼", "教职工宿舍楼", "中学宿舍楼", "教师办公楼", "育英楼", "逸夫楼",
    "实验楼", "毓知楼", "毓秀楼", "启元楼", "教学楼", "门卫室", "栅栏门", "装饰柱",
    "消防通道", "停车区", "运动场", "操场", "雕塑广场", "广场", "园路", "花池", "树池",
    "围墙", "中庭", "临街", "屋面", "楼顶", "楼梯间", "过道", "通道", "地面",
    "大门", "校门", "主楼", "EPDM", "塑胶", "外架", "外墙", "天棚",
]


def pick(name, vocab):
    hit = ""
    for v in vocab:
        if v in name and len(v) > len(hit):
            hit = v
    return hit


def base_dir():
    p = os.environ.get("PHOTO_BASE") or (sys.argv[1] if len(sys.argv) > 1 else "")
    if not p:
        sys.exit("缺少照片目录:设置 PHOTO_BASE 或传第一个参数")
    return p


def main():
    base = base_dir()
    idx = os.path.join(base, "日志处理", "照片索引_0916.xlsx")
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reindex.csv")
    wb = openpyxl.load_workbook(idx, read_only=True, data_only=True)
    ws = wb["照片总索引"]
    rows = []
    skipped = 0
    for i, r in enumerate(ws.iter_rows(values_only=True)):
        if i == 0:
            continue
        d = str(r[0] or "").strip()
        name = str(r[1] or "").strip()
        if not d or not name:
            continue
        if not name.lower().endswith(IMG_EXT):
            skipped += 1
            continue
        campus = pick(name, CAMPUS)
        if not campus:
            b = pick(name, list(BUILDING))
            campus = BUILDING.get(b, "待定")
        part = SYNONYM.get(pick(name, PARTS), pick(name, PARTS)) or "其他"
        rows.append((d, campus, part, name))
    wb.close()
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "campus", "part", "name"])
        w.writerows(rows)
    per = collections.Counter(r[0] for r in rows)
    print("写出", len(rows), "行,跳过非图片", skipped)
    print("逐日:", " ".join("%s=%d" % (k, per[k]) for k in per))
    unk = collections.Counter((r[1], r[2]) for r in rows if r[1] == "待定" or r[2] == "其他")
    print("待定:", sum(v for (c, p), v in unk.items() if c == "待定"))
    print("其他部位:", sum(v for (c, p), v in unk.items() if p == "其他"))


if __name__ == "__main__":
    main()