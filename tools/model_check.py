# -*- coding: utf-8 -*-
"""model_check.py — 无头验盘: 只读 FCStd 内 GuiDocument.xml 核可见性与玻璃透明度

做什么: 逐栋核 轴网/基础 全部隐藏, 其余可见, 幕墙/窗/玻璃 透明度 >=50; 任一不达标退出码非零
入口: python tools/model_check.py [--out-dir <产出/整栋>]
判据: 每栋 hidden==应隐藏数, visible==总数-应隐藏, glass 全达透明度阈值; 否则非零
变更: 2026-12-08 改写为纯 zipfile 版本(零 GUI). 起因: GUI 版在本机起不来, 且要能脱离 FreeCAD 电池检盘
踩过: 分类组在 Document.xml 是空壳, 只能按对象中文标签判; 所以校验也走同一套标签口径
"""
import argparse
import os
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import gui_doc as gd
from model_publish import HIDE_WORDS, GLASS_WORDS, is_hidden, is_glass, is_group_node


def read_int_prop(vp, name, default=0):
    for p in vp.findall(".//Property"):
        if p.get("name") != name:
            continue
        for child in p:
            if child.tag in ("Integer", "Float"):
                try:
                    return int(float(child.get("value", default)))
                except (TypeError, ValueError):
                    return default
    return default


def read_bool_prop(vp, name, default=False):
    for p in vp.findall(".//Property"):
        if p.get("name") != name:
            continue
        for child in p:
            if child.tag == "Bool":
                return str(child.get("value", "")).lower() in ("1", "true")
    return default


def check_one(path):
    labels = gd.labels_map(path)
    root, _ = gd.parse(path)
    vps = gd.view_providers(root)
    errs = []
    hid = vis = glass = 0
    for name, vp in vps:
        label = labels.get(name, "")
        shown = read_bool_prop(vp, "Visibility", True)
        if is_group_node(name):
            if not shown:
                errs.append("分组节点被隐: %s(%s)" % (label, name))
        elif is_hidden(name, label):
            if shown:
                errs.append("该隐未隐: %s(%s)" % (label, name))
            else:
                hid += 1
        else:
            if not shown:
                errs.append("误隐: %s(%s)" % (label, name))
            else:
                vis += 1
            if is_glass(name, label):
                tr = read_int_prop(vp, "Transparency", 0)
                if tr < 50:
                    errs.append("玻璃不透明: %s(%s) Transparency=%d" % (label, name, tr))
                else:
                    glass += 1
    print("CHECK %-22s 件=%d 可见=%d 隐藏=%d 玻璃透明=%d %s" %
          (os.path.basename(path), len(vps), vis, hid, glass,
           "OK" if not errs else "FAIL " + "; ".join(errs[:4])))
    return errs


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(os.path.dirname(here), "产出", "整栋"))
    ap.add_argument("--files", default="1#厂房-整栋.FCStd,2#综合楼-整栋.FCStd,8#门卫室-整栋.FCStd,9#门卫室-整栋.FCStd")
    ap.add_argument("--report", default=None, help="自核报告落盘路径")
    a = ap.parse_args()
    bad = 0
    lines = ["# 无头验盘自核(model_check.py)｜2026-12-08 单线封版", ""]
    for fn in [x.strip() for x in a.files.split(",") if x.strip()]:
        p = os.path.join(a.out_dir, fn)
        if not os.path.exists(p):
            print("MISS " + p)
            bad += 1
            continue
        errs = check_one(p)
        lines.append("%s: %s" % (fn, "OK" if not errs else "FAIL " + "; ".join(errs)))
        bad += 1 if errs else 0
    verdict = "CHECK_ALL %s" % ("PASS" if bad == 0 else "FAIL %d" % bad)
    print(verdict)
    lines.append(verdict)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(chr(10).join(lines) + chr(10))
        print("REPORT " + a.report)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
