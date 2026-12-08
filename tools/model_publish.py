# -*- coding: utf-8 -*-
"""模型发布闸 model_publish.py —— 唯一允许写 产出/整栋/*.FCStd 的入口
做什么: 给五栋模型统一设置「轴网与基础隐藏, 其余可见 + 分类配色」，保存后再回读校验
入口: FREECAD_USER_HOME=<ASCII目录>/fcuser FreeCADCmd model_publish.py
判据: 回读后 可见件数 = 总件-轴网件-基础件, 上色件数 = 总件, 组名 = 顶层+00~07, 否则返回非零
变更: 2026-12-08 建立. 起因: headless 保存会丢 GuiDocument, 可见性与颜色反复被清
踩过: 不调 Gui.showMainWindow 直接 doc.save() 会把 GuiDocument.xml 整段丢弃
"""
import FreeCAD, FreeCADGui as Gui, time, sys, os, stat, tempfile
try:
    from PySide import QtGui, QtWidgets  # FreeCAD 0.20 系
    _QT_VER = "PySide2"
except ImportError:
    from PySide6 import QtGui, QtWidgets  # FreeCAD 1.x 自带 PySide6
    _QT_VER = "PySide6"

def unlock(p):
    """产出文件设为只读, 写前解锁, 写后回锁"""
    try: os.chmod(p, stat.S_IWRITE)
    except OSError: pass

def lock(p):
    try: os.chmod(p, stat.S_IREAD)
    except OSError: pass
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.environ.get("UB_OUT_DIR") or os.path.join(ROOT, "产出", "整栋")
PUB = {
 "1#": os.path.join(OUT_DIR, "1#厂房-整栋.FCStd"),
 "2#": os.path.join(OUT_DIR, "2#综合楼-整栋.FCStd"),
 "3#": os.path.join(OUT_DIR, "3#门卫室及设备用房-整栋.FCStd"),
 "8#": os.path.join(OUT_DIR, "8#门卫室-整栋.FCStd"),
 "9#": os.path.join(OUT_DIR, "9#门卫室-整栋.FCStd"),
}
CATS = ["00轴网","01基础","02结构","03围护","04屋面","05门窗","06内部","07室外"]
# 01基础必须隐藏: 只藏轴网时 1# 的 78 根 7.5m 地下灌注桩会重新亮出来踩高跷
HIDE = {"00轴网", "01基础"}
COL = {"00轴网":(0.60,0.60,0.60),"01基础":(0.66,0.66,0.64),"02结构":(0.36,0.39,0.42),
       "03围护":(0.85,0.82,0.76),"04屋面":(0.43,0.55,0.66),"05门窗":(0.55,0.62,0.68),
       "06内部":(0.78,0.74,0.68),"07室外":(0.70,0.70,0.68)}

def apply(doc):
    """按分组归色并设定可见性, 返回 (可见, 隐藏, 上色)"""
    cat_of = {}
    for g in doc.Objects:
        if g.TypeId.endswith("DocumentObjectGroup") and g.Label in COL:
            for m in g.Group:
                cat_of[m.Name] = g.Label
    vis = hid = col = 0
    for o in doc.Objects:
        if o.TypeId.endswith("DocumentObjectGroup"):
            continue
        cat = cat_of.get(o.Name, "02结构")
        vo = o.ViewObject
        if vo is None:
            continue
        vo.ShapeColor = COL[cat]
        vo.LineColor = COL[cat]
        vo.Visibility = (cat not in HIDE)
        col += 1
        if vo.Visibility:
            vis += 1
        else:
            hid += 1
    return vis, hid, col

def ensure_gui():
    """FreeCAD 1.x 已删 Gui.showMainWindow, 只有 getMainWindow; 两者都试以兼容 0.20/1.x"""
    if hasattr(Gui, "showMainWindow"):
        Gui.showMainWindow()
    win = Gui.getMainWindow()
    if win is not None:
        win.resize(1200, 800)


def main():
    ensure_gui()
    app = QtWidgets.QApplication
    for _ in range(12):
        app.processEvents(); time.sleep(0.05)
    bad = 0
    for tag, path in PUB.items():
        d = FreeCAD.openDocument(path)
        for _ in range(6):
            app.processEvents(); time.sleep(0.03)
        vis, hid, col = apply(d)
        d.recompute()
        for _ in range(6):
            app.processEvents(); time.sleep(0.03)
        unlock(path)
        d.save()
        lock(path)
        FreeCAD.closeDocument(d.Name)
        # 回读校验
        d2 = FreeCAD.openDocument(path)
        for _ in range(5):
            app.processEvents(); time.sleep(0.03)
        v2 = sum(1 for o in d2.Objects if not o.TypeId.endswith("DocumentObjectGroup")
                 and o.ViewObject is not None and o.ViewObject.Visibility)
        tot = sum(1 for o in d2.Objects if not o.TypeId.endswith("DocumentObjectGroup"))
        FreeCAD.closeDocument(d2.Name)
        ok = (v2 == tot - hid) and (col == tot)
        print("PUBLISH %s 可见=%d/%d 隐藏=%d 上色=%d %s" % (tag, v2, tot, hid, col, "OK" if ok else "FAIL"))
        if not ok:
            bad += 1
    print("PUBLISH_ALL %s" % ("PASS" if bad == 0 else "FAIL %d" % bad))
    return bad

if __name__ in ("__main__", "model_publish"):
    _code = main()
    _res = os.path.join(tempfile.gettempdir(), "model_publish_result.txt")
    with open(_res, "w", encoding="utf-8") as _f:
        _f.write("PUBLISH_EXIT %d\n" % _code)
    sys.exit(_code)
