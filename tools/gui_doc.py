# -*- coding: utf-8 -*-
"""gui_doc.py — FCStd 内 GuiDocument.xml 的读写底座(无 GUI, 纯 zipfile + ElementTree)

做什么: 提供 FCStd 的 GuiDocument.xml 解析/回写, 供 model_publish(注入可见性与透明度) 与 model_check(验盘) 共用
入口: python tools/gui_doc.py --inspect <file.FCStd>
判据: inspect 能读出 每对象 名称/可见性/颜色/透明度, 结构缺项报错
变更: 2026-12-08 建立. 起因: FreeCAD GUI 发布闸在本机起不来(单实例僵死 + 1.x 删 showMainWindow), 改无头注入
踩过: headless 保存会整段丢弃 GuiDocument.xml, 所以只能直写 zip 内该文件, 不能走 doc.save()
"""
import argparse
import os
import re
import shutil
import sys
import zipfile
import xml.etree.ElementTree as ET

GUI_DOC = "GuiDocument.xml"


def read_gui_xml(fcstd):
    with zipfile.ZipFile(fcstd) as z:
        if GUI_DOC not in z.namelist():
            raise SystemExit("%s 内没有 %s (headless 保存过)" % (fcstd, GUI_DOC))
        return z.namelist(), z.read(GUI_DOC).decode("utf-8")


def parse(fcstd):
    _, text = read_gui_xml(fcstd)
    return ET.fromstring(text), text


def view_providers(root):
    """GuiDocument.xml 里每个对象的 ViewProvider 是一个 <ViewProvider name=...> 节点"""
    out = []
    for vp in root.iter("ViewProvider"):
        name = vp.get("name") or ""
        out.append((name, vp))
    return out


def prop_value(vp, prop_name):
    for p in vp.findall(".//Property"):
        if p.get("name") == prop_name:
            return p
    return None


def write_gui_xml(fcstd, new_text):
    """把新的 GuiDocument.xml 回写进 FCStd: 先写临时文件再整体替换, 避免半截包"""
    tmp_path = fcstd + ".tmp"
    if os.path.exists(tmp_path):
        os.remove(tmp_path)
    with zipfile.ZipFile(fcstd) as zin, zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == GUI_DOC:
                data = new_text.encode("utf-8")
            zout.writestr(item, data)
    try:
        os.chmod(fcstd, 0o666)
    except OSError:
        pass
    shutil.move(tmp_path, fcstd)
    try:
        os.chmod(fcstd, 0o444)  # 写后回锁只读, 与产出约定一致
    except OSError:
        pass


def prop_raw(vp, prop_name):
    for p in vp.findall(".//Property"):
        if p.get("name") == prop_name:
            return ET.tostring(p, encoding="unicode")
    return None


def doc_groups(fcstd):
    """从 Document.xml 读分类组: {组标签: [对象名...]}"""
    with zipfile.ZipFile(fcstd) as z:
        text = z.read("Document.xml").decode("utf-8")
    root = ET.fromstring(text)
    out = {}
    for obj in root.iter("Object"):
        if obj.get("type") != "App::DocumentObjectGroup":
            continue
        label = obj.get("name")
        members = []
        for prop in obj.findall(".//Property"):
            if prop.get("name") == "Label":
                s = prop.find(".//String")
                if s is not None:
                    label = s.get("value") or label
            elif prop.get("name") == "Group":
                for link in prop.findall(".//Link"):
                    members.extend([x for x in (link.get("value") or "").split(",") if x])
        out[label] = members
    return out


def inspect(fcstd):
    root, text = parse(fcstd)
    vps = view_providers(root)
    print("FILE %s | xml %.1f KB | ViewProvider %d" % (os.path.basename(fcstd), len(text) / 1024.0, len(vps)))
    for name, vp in vps[:3]:
        print("  VP %-16s props:" % name)
        for p in vp.findall(".//Property"):
            attrs = {k: v for k, v in p.attrib.items() if k in ("name", "type", "value", "status")}
            print("     ", attrs)
    for pn in ("Visibility", "ShapeColor", "Transparency"):
        print("  RAW %-12s %s" % (pn, (prop_raw(vps[0][1], pn) or "")[:220]))
    with zipfile.ZipFile(fcstd) as z:
        droot = ET.fromstring(z.read("Document.xml").decode("utf-8"))
    objs = [o for o in droot.iter("Object")]
    with_props = [o for o in objs if o.find("Properties") is not None]
    print("  DOC objects %d (含 Properties %d)" % (len(objs), len(with_props)))
    labels = []
    for o in with_props[:40]:
        for pr in o.findall(".//Property"):
            if pr.get("name") == "Label":
                s = pr.find(".//String")
                if s is not None:
                    labels.append((o.get("name"), s.get("value")))
    print("  LABELS", labels[:18])
    grp = doc_groups(fcstd)
    print("  GROUPS %d:" % len(grp))
    for label, members in list(grp.items())[:4]:
        print("    %-14s %d 件: %s" % (label, len(members), ",".join(members[:6])))
    return 0


def labels_map(fcstd):
    """{对象内部名: 中文标签}"""
    with zipfile.ZipFile(fcstd) as z:
        root = ET.fromstring(z.read("Document.xml").decode("utf-8"))
    out = {}
    for o in root.iter("Object"):
        name = o.get("name")
        for pr in o.findall(".//Property"):
            if pr.get("name") == "Label":
                s = pr.find(".//String")
                if s is not None and name:
                    out[name] = s.get("value")
    return out


def dump_labels(fcstd):
    vps = [n for n, _ in view_providers(parse(fcstd)[0])]
    lm = labels_map(fcstd)
    print("VP %d | labeled %d" % (len(vps), len(lm)))
    for n in vps:
        print("  %-18s -> %s" % (n, lm.get(n, "<无标签>")))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--inspect", default=None)
    ap.add_argument("--labels", default=None)
    a = ap.parse_args()
    if a.labels:
        sys.exit(dump_labels(a.labels))
    if a.inspect:
        sys.exit(inspect(a.inspect))
    ap.print_help()
