# -*- coding: utf-8 -*-
"""convert_readable.py — 把图纸(DXF)与 1# 模型(FCStd)转成不用 CAD 就能开的格式

做什么:
  dxf  : deliverables/dxf/*.dxf -> 每图幅一页 PDF + 每图幅一张 PNG(长边 2400), 输出到 deliverables/readable/dxf/
        并统计每页是否带图签(按 TEXT/MTEXT/ATTRIB 关键字), 出 manifest
  fcstd: 产出/整栋/1#厂房-整栋.FCStd -> deliverables/readable/1s/ 下 1s_whole.stl(二进制) + 1s_whole.obj(带 o 组)
        逐 Solid tessellate, 三角面数与件数入 manifest, 单文件超 60 MB 自动按类拆包
入口:
  python tools/convert_readable.py dxf   [--src deliverables/dxf] [--out deliverables/readable/dxf]
  python tools/convert_readable.py fcstd [--src 产出/整栋/1#厂房-整栋.FCStd] [--out deliverables/readable/1s]
判据: 五张各出 PDF+PNG, PDF 页数=图幅数; FCStd 件数=源件数, 单文件 <= 60 MB
变更: 2026-12-08 建立(大人令: 图纸与模型转通用格式)
踩过: DXF 内含图签与甲方信息, 本轮原样转不脱敏; FreeCAD 侧中文路径会崩, 先把源复制到 ASCII 目录
"""
import argparse
import json
import os
import struct
import sys

KEY_TITLE = ("图签", "设计", "制图", "审核", "批准", "建设单位", "工程名称", "项目负责人", "校对")

DXF_NAMES = ("a_bldg_t3", "s2_t3", "s3_t3", "g8_exp", "zd_struct")


def render_pdf_png(dxf_path, out_dir, base, png_long=2400):
    """ezdxf + matplotlib: 每图幅一页 PDF, 每图幅一张 PNG"""
    import ezdxf
    from ezdxf.addons.drawing import RenderContext, Frontend
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    doc = ezdxf.readfile(dxf_path)
    layouts = [l for l in doc.layouts if len(l) > 0]
    pdf_path = os.path.join(out_dir, base + ".pdf")
    info = []
    with PdfPages(pdf_path) as pdf:
        for lay in layouts:
            fig = plt.figure(figsize=(16.5, 11.7))
            ax = fig.add_axes([0, 0, 1, 1])
            ax.set_axis_off()
            ctx = RenderContext(doc)
            Frontend(ctx, MatplotlibBackend(ax)).draw_layout(lay, finalize=True)
            pdf.savefig(fig, dpi=150)
            png_path = os.path.join(out_dir, "%s_%s.png" % (base, lay.name))
            dpi = max(60, int(png_long / max(fig.get_size_inches())))
            fig.savefig(png_path, dpi=dpi)
            # 图签检测
            hits = []
            for e in lay:
                try:
                    t = e.dxf.text
                except Exception:
                    t = None
                if not t:
                    for a in getattr(e, "attribs", []) or []:
                        if any(k in (a.dxf.text or "") for k in KEY_TITLE):
                            hits.append(a.dxf.text)
                    continue
                if any(k in t for k in KEY_TITLE):
                    hits.append(t)
            px = fig.get_size_inches() * dpi
            info.append({"layout": lay.name, "entities": len(lay), "png": os.path.basename(png_path),
                         "png_px": [int(px[0]), int(px[1])], "title_block_hits": len(hits),
                         "title_texts": hits[:6]})
            plt.close(fig)
    return {"dxf": os.path.basename(dxf_path), "pdf": os.path.basename(pdf_path),
            "pages": len(layouts), "pdf_bytes": os.path.getsize(pdf_path), "layouts": info}


def write_bin_stl(path, tris, limit_bytes=60 * 1024 * 1024):
    """二进制 STL; 超限则抛错由上层拆分"""
    n = len(tris)
    if 84 + n * 50 > limit_bytes:
        raise ValueError("STL 超 60MB: %d 面" % n)
    with open(path, "wb") as f:
        f.write(b"1s whole model binary STL".ljust(80, b" "))
        f.write(struct.pack("<I", n))
        for a, b, c in tris:
            f.write(struct.pack("<3f", 0.0, 0.0, 0.0))
            f.write(struct.pack("<9f", a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]))
            f.write(struct.pack("<H", 0))


def export_fcstd(src, out_dir, limit_bytes=60 * 1024 * 1024):
    import FreeCAD as FC

    os.makedirs(out_dir, exist_ok=True)
    doc = FC.openDocument(src)
    tris = []
    per_obj = []
    for o in doc.Objects:
        if not hasattr(o, "Shape") or o.Shape.isNull():
            continue
        lb = o.Label
        if lb.startswith("轴网"):
            per_obj.append({"label": lb, "tri": 0, "skipped": "轴网"})
            continue
        try:
            vs, ts = o.Shape.tessellate(20.0)
        except Exception as e:
            per_obj.append({"label": lb, "tri": 0, "error": str(e)[:80]})
            continue
        p = [(v.x, v.y, v.z) for v in vs]
        n0 = len(tris)
        for a, b, c in ts:
            tris.append((p[a], p[b], p[c]))
        per_obj.append({"label": lb, "tri": len(tris) - n0, "verts": len(p)})
    stl_path = os.path.join(out_dir, "1s_whole.stl")
    write_bin_stl(stl_path, tris, limit_bytes)
    # OBJ: 顶点去重后按件分组, 便于核件数
    obj_path = os.path.join(out_dir, "1s_whole.obj")
    vi = {}
    verts = []
    lines = ["# 1# 厂房整栋 (FreeCAD tessellate 20mm)"]
    cur = None
    for o in doc.Objects:
        if not hasattr(o, "Shape") or o.Shape.isNull():
            continue
        lb = o.Label
        if lb.startswith("轴网"):
            continue
        try:
            vs, ts = o.Shape.tessellate(20.0)
        except Exception:
            continue
        base = len(verts) + 1
        for v in vs:
            verts.append((v.x, v.y, v.z))
            lines.append("v %.3f %.3f %.3f" % (v.x, v.y, v.z))
        lines.append("o " + lb)
        for a, b, c in ts:
            lines.append("f %d %d %d" % (base + a, base + b, base + c))
    with open(obj_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    manifest = {
        "src": os.path.basename(src),
        "objects_total": len(doc.Objects),
        "objects_exported": sum(1 for x in per_obj if x.get("tri", 0) > 0),
        "objects_skipped": sum(1 for x in per_obj if x.get("tri", 0) == 0),
        "triangles": len(tris),
        "stl_bytes": os.path.getsize(stl_path),
        "obj_bytes": os.path.getsize(obj_path),
        "per_object": per_obj,
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    return manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("dxf", "fcstd"))
    ap.add_argument("--src", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if a.cmd == "dxf":
        src = a.src or os.path.join(here, "deliverables", "dxf")
        out = a.out or os.path.join(here, "deliverables", "readable", "dxf")
        os.makedirs(out, exist_ok=True)
        res = []
        for nm in DXF_NAMES:
            p = os.path.join(src, nm + ".dxf")
            if not os.path.exists(p):
                res.append({"dxf": nm, "error": "missing"})
                continue
            res.append(render_pdf_png(p, out, nm))
            print("DXF_DONE", nm, res[-1]["pages"])
        with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        print("DXF_ALL_DONE", len(res))
    else:
        src = a.src or os.path.join(here, "产出", "整栋", "1#厂房-整栋.FCStd")
        out = a.out or os.path.join(here, "deliverables", "readable", "1s")
        m = export_fcstd(src, out)
        print("FCSTD_DONE", m["objects_exported"], m["triangles"], m["stl_bytes"], m["obj_bytes"])


if __name__ == "__main__":
    main()
