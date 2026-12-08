# -*- coding: utf-8 -*-
"""model_publish.py — 无头发布闸: 只改 FCStd 内 GuiDocument.xml 的可见性与玻璃透明度

做什么: 对 产出/整栋/*.FCStd, 按对象中文标签分类, 隐藏 00轴网 与 01基础(含地下桩), 其余可见, 幕墙/窗/玻璃设 70% 透明与浅蓝玻璃色; 不动未涉及对象的颜色
入口: python tools/model_publish.py [--out-dir <产出/整栋>] [--dry-run]
判据: 回读后 轴网与基础 全不可见, 非轴网非基础 全可见, 玻璃透明度 >=50, 否则非零
变更: 2026-12-08 改写为纯 zipfile 无头实现. 起因: 本机 FreeCAD 1.x 起不来 GUI(单实例僵死 + 删 showMainWindow), 且 1.x 只带 PySide6
踩过: headless doc.save() 会整段丢 GuiDocument.xml, 只能直改 zip 内该文件; 分类组在 Document.xml 里是空壳(无 Group 链接), 只能按对象中文标签判
"""
import argparse
import os
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import gui_doc as gd

# 按标签"包含"判, 因为 1# 的 78 根桩是单个复合体 灌注桩01, 不是逐根对象
HIDE_WORDS = ("轴网", "轴", "基础", "垫层", "筏板", "独基", "桩", "承台", "冠梁")
GLASS_WORDS = ("幕墙", "窗", "玻璃")
# 天窗梁/天窗柱/窗框/窗台 是结构件, 不是玻璃, 别刷成透明
GLASS_EXCLUDE = ("梁", "柱", "檩条", "框", "台")
GLASS_TRANSPARENCY = 70
GLASS_RGB = (166, 204, 235)  # 浅蓝玻璃


def is_hidden(obj_name, label):
    """分类组节点(内部名 _ 前缀)一律保持可见: 组自身隐藏会把同组里应显示的件一起带隐(1# 重型地坪就是这种)"""
    if is_group_node(obj_name):
        return False
    return any(w in str(label or "") for w in HIDE_WORDS)


def is_group_node(obj_name):
    """分类组节点在 Document.xml 里内部名以下划线开头(_05门窗), 标签却是 05门窗; 判组必须看内部名"""
    return str(obj_name or "").startswith("_")


def is_glass(obj_name, label):
    s = str(label or "")
    if is_group_node(obj_name):
        return False
    if "幕墙" in s or "玻璃" in s:
        return True
    if "窗" in s and not any(x in s for x in GLASS_EXCLUDE):
        return True
    return False


def set_prop_int(vp, name, value):
    for p in vp.findall(".//Property"):
        if p.get("name") != name:
            continue
        for child in p:
            if child.tag in ("Bool", "Integer", "Float", "String"):
                child.set("value", str(value))
                return True
    return False


def set_color(vp, rgb):
    num = (255 << 24) | (rgb[0] << 16) | (rgb[1] << 8) | rgb[2]
    for p in vp.findall(".//Property"):
        if p.get("name") == "ShapeColor":
            for child in p:
                if child.tag == "Color":
                    child.set("value", str(num))
                    return True
    return False


def publish_one(path, dry_run=False):
    labels = gd.labels_map(path)
    root, _ = gd.parse(path)
    vps = gd.view_providers(root)
    hid = vis = glass = 0
    stray = []
    for name, vp in vps:
        label = labels.get(name, "")
        hide = is_hidden(name, label)
        ok = set_prop_int(vp, "Visibility", "false" if hide else "true")
        if not ok:
            stray.append(name + "(无 Visibility 属性)")
            continue
        if hide:
            hid += 1
        else:
            vis += 1
            if is_glass(name, label):
                set_prop_int(vp, "Transparency", GLASS_TRANSPARENCY)
                set_color(vp, GLASS_RGB)
                glass += 1
    text = gd.ET.tostring(root, encoding="unicode")
    if not dry_run:
        gd.write_gui_xml(path, '<?xml version="1.0" encoding="utf-8"?>\n' + text)
    print("PUBLISH %-22s 件=%d 可见=%d 隐藏=%d 玻璃=%d %s" %
          (os.path.basename(path), len(vps), vis, hid, glass,
           "DRY" if dry_run else "OK"))
    for s in stray:
        print("   WARN " + s)
    return len(vps), vis, hid, glass, stray


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(os.path.dirname(here), "产出", "整栋"))
    ap.add_argument("--files", default="1#厂房-整栋.FCStd,2#综合楼-整栋.FCStd,8#门卫室-整栋.FCStd,9#门卫室-整栋.FCStd")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    bad = 0
    for fn in [x.strip() for x in a.files.split(",") if x.strip()]:
        p = os.path.join(a.out_dir, fn)
        if not os.path.exists(p):
            print("MISS " + p)
            bad += 1
            continue
        try:
            _, _, _, _, stray = publish_one(p, a.dry_run)
            bad += 1 if stray else 0
        except Exception as exc:  # 边界: 单栋坏包不能拖垮其余栋
            print("FAIL %s: %s" % (fn, exc))
            bad += 1
    print("PUBLISH_ALL %s" % ("PASS" if bad == 0 else "FAIL %d" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
