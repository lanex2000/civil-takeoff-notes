# -*- coding: utf-8 -*-
"""模型显示闸 model_check.py —— 只读检查, 不改任何文件
做什么: 校验五栋模型是否「轴网与基础隐藏, 其余可见 + 分类配色 + 组名规范」
入口: FREECAD_USER_HOME=<ASCII目录>/fcuser FreeCADCmd model_check.py
判据: 每栋 可见+隐藏=总件, 隐藏件只许属 00轴网/01基础, 上色件=总件, 组名=顶层+00~07; 任一不满足退出码 1
变更: 2026-12-08 建立, 供每次写盘后与交付前调用
踩过: 无 GUI 保存会清掉 GuiDocument, 只查几何查不出来
"""
import FreeCAD, FreeCADGui as Gui, time, sys, os, tempfile
try:
    from PySide import QtGui, QtWidgets  # FreeCAD 0.20 系
    _QT_VER = "PySide2"
except ImportError:
    from PySide6 import QtGui, QtWidgets  # FreeCAD 1.x 自带 PySide6
    _QT_VER = "PySide6"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.environ.get("UB_OUT_DIR") or os.path.join(ROOT, "产出", "整栋")
PUB = {
 "1#": os.path.join(OUT_DIR, "1#厂房-整栋.FCStd"),
 "2#": os.path.join(OUT_DIR, "2#综合楼-整栋.FCStd"),
 "3#": os.path.join(OUT_DIR, "3#门卫室及设备用房-整栋.FCStd"),
 "8#": os.path.join(OUT_DIR, "8#门卫室-整栋.FCStd"),
 "9#": os.path.join(OUT_DIR, "9#门卫室-整栋.FCStd"),
}
# 01基础与轴网同级隐藏: 见 model_publish.py 注释
HIDE_CATS = ("00轴网", "01基础")
CATS = ["00轴网","01基础","02结构","03围护","04屋面","05门窗","06内部","07室外"]

def main():
    if hasattr(Gui, "showMainWindow"):
        Gui.showMainWindow()  # FreeCAD 1.x 已删该 API, 只有 getMainWindow
    time.sleep(0.3)
    app = QtWidgets.QApplication
    for _ in range(12):
        app.processEvents(); time.sleep(0.05)
    bad = 0
    for tag, path in PUB.items():
        d = FreeCAD.openDocument(path)
        for _ in range(5):
            app.processEvents(); time.sleep(0.03)
        objs = [o for o in d.Objects if not o.TypeId.endswith("DocumentObjectGroup")]
        vis = [o for o in objs if o.ViewObject is not None and o.ViewObject.Visibility]
        colored = 0
        for o in objs:
            vo = o.ViewObject
            if vo is None: continue
            c = tuple(round(x, 2) for x in vo.ShapeColor[:3])
            if c not in ((0.8, 0.8, 0.8), (0.63, 0.63, 0.63)): colored += 1
        groups = [g.Label for g in d.Objects if g.TypeId.endswith("DocumentObjectGroup")]
        miss = [c for c in CATS if c not in groups]
        errs = []
        hid_cats = {}
        for g in d.Objects:
            if g.TypeId.endswith("DocumentObjectGroup") and g.Label in HIDE_CATS:
                for m in g.Group:
                    hid_cats[m.Name] = g.Label
        hidden = [o for o in objs if o.ViewObject is not None and not o.ViewObject.Visibility]
        stray = [o.Label for o in hidden if o.Name not in hid_cats]
        if len(vis) + len(hidden) != len(objs):
            errs.append("可见+隐藏≠总件 %d+%d/%d" % (len(vis), len(hidden), len(objs)))
        if stray:
            errs.append("轴网/基础以外被隐藏 " + ",".join(stray[:5]))
        if colored != len(objs): errs.append("上色 %d/%d" % (colored, len(objs)))
        if miss: errs.append("缺组 " + ",".join(miss))
        FreeCAD.closeDocument(d.Name)
        print("CHECK %s 件=%d 可见=%d 上色=%d 组=%d %s" % (tag, len(objs), len(vis), colored, len(groups), "OK" if not errs else "FAIL " + ";".join(errs)))
        if errs: bad += 1
    print("CHECK_ALL %s" % ("PASS" if bad == 0 else "FAIL %d" % bad))
    return 1 if bad else 0

if __name__ in ("__main__", "model_check"):
    _code = main()
    _res = os.path.join(tempfile.gettempdir(), "model_check_result.txt")
    with open(_res, "w", encoding="utf-8") as _f:
        _f.write("CHECK_EXIT %d\n" % _code)
    sys.exit(_code)
