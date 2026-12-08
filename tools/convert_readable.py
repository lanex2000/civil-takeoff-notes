# -*- coding: utf-8 -*-
"""convert_readable.py — 把图纸(DXF)与 1# 模型(FCStd)转成不用 CAD 就能开的格式

做什么:
  dxf  : deliverables/dxf/*.dxf -> 每图幅一页 PDF + 每图幅一张 PNG(长边 2400), 落 deliverables/readable/dxf/
        并统计每页是否带图签(按 TEXT/MTEXT/ATTRIB 关键字), 出 manifest
  fcstd: 产出/整栋/1#厂房-整栋.FCStd -> deliverables/readable/1s/ 下 1s_whole.stl(二进制) + 1s_whole.obj(带 o 组)
        逐 Solid tessellate 流式写出, 三角面数/件数入 manifest
入口:
  python tools/convert_readable.py dxf
  python tools/convert_readable.py fcstd [--src <FCStd>] [--out <目录>]
判据: 五张各出 PDF+PNG 且 PDF 页数=图幅数; FCStd 件数=源件数, 单文件 <= 60 MB
变更: 2026-12-08 建立(大人令: 图纸与模型转通用格式). 一版把整栋三角面攒在内存里, FreeCADCmd 直接崩; 改流式
踩过: 产出/整栋 在仓根(模型/ 的上一级), 默认路径别按 模型/ 派生; FreeCAD 侧中文路径会崩, 源先复制 ASCII
"""
import argparse
import json
import os
import struct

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
            hits = []
            for e in lay:
                t = getattr(e.dxf, "text", None)
                if t and any(k in t for k in KEY_TITLE):
                    hits.append(t)
                for a in getattr(e, "attribs", []) or []:
                    at = getattr(a.dxf, "text", "") or ""
                    if any(k in at for k in KEY_TITLE):
                        hits.append(at)
            px = fig.get_size_inches() * dpi
            info.append({"layout": lay.name, "entities": len(lay), "png": os.path.basename(png_path),
                         "png_px": [int(px[0]), int(px[1])], "title_block_hits": len(hits),
                         "title_texts": hits[:6]})
            plt.close(fig)
    return {"dxf": os.path.basename(dxf_path), "pdf": os.path.basename(pdf_path),
            "pages": len(layouts), "pdf_bytes": os.path.getsize(pdf_path), "layouts": info}



def compress_pdf(dxf_path, out_pdf, out_png_dir, base, max_bytes=8 * 1024 * 1024, dpi=200, q=82):
    """DXF 每图幅光栅化后合成 PDF, 压到 <=8MB; PNG 预览长边 2400 另出"""
    import io as _io

    import ezdxf
    from ezdxf.addons.drawing import RenderContext, Frontend
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from PIL import Image

    doc = ezdxf.readfile(dxf_path)
    layouts = [l for l in doc.layouts if len(l) > 0]
    pages = []
    for lay in layouts:
        fig = plt.figure(figsize=(16.5, 11.7))
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_axis_off()
        Frontend(RenderContext(doc), MatplotlibBackend(ax)).draw_layout(lay, finalize=True)
        buf = _io.BytesIO()
        fig.savefig(buf, format="png", dpi=dpi)
        buf.seek(0)
        im = Image.open(buf).convert("RGB")
        pages.append(im)
        w, h = im.size
        s = 2400.0 / max(w, h)
        im.resize((int(w * s), int(h * s))).save(
            os.path.join(out_png_dir, "%s_%s.png" % (base, lay.name)), format="PNG", optimize=True)
        plt.close(fig)
    cur_q = q
    while True:
        data = _io.BytesIO()
        pages[0].save(data, format="PDF", save_all=True, append_images=pages[1:],
                      resolution=dpi, quality=cur_q)
        if data.tell() <= max_bytes or cur_q <= 40:
            break
        cur_q -= 10
    open(out_pdf, "wb").write(data.getvalue())
    return {"pdf": os.path.basename(out_pdf), "bytes": len(data.getvalue()),
            "pages": len(pages), "dpi": dpi, "quality": cur_q}


def raster_shrink(src_pdf, out_pdf, max_bytes=8 * 1024 * 1024, target_dpi=250):
    """用 PyMuPDF 把已有 PDF 逐页光栅化重建, 压到 <= max_bytes; 不够小就降 dpi"""
    import pymupdf

    dpi = target_dpi
    while True:
        src = pymupdf.open(src_pdf)
        out = pymupdf.open()
        for page in src:
            pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB)
            img = pix.tobytes("jpeg")
            rect = pymupdf.Rect(0, 0, 595 * pix.width / max(pix.width, 1) * 0 + 1191, 842)
            pg = out.new_page(width=1191, height=842)
            pg.insert_image(pg.rect, stream=img)
        out.save(out_pdf, garbage=4, deflate=True, clean=True)
        out.close()
        src.close()
        size = os.path.getsize(out_pdf)
        if size <= max_bytes or dpi <= 80:
            return {"bytes": size, "dpi": dpi}
        dpi -= 25


def export_fcstd(src, out_dir, dev=40.0):
    """流式导出: OBJ 边算边写, STL 先写占位头再回填面数"""
    import FreeCAD as FC

    os.makedirs(out_dir, exist_ok=True)
    doc = FC.openDocument(src)
    stl_path = os.path.join(out_dir, "1s_whole.stl")
    obj_path = os.path.join(out_dir, "1s_whole.obj")
    per_obj = []
    ntri = 0
    nvert = 0
    fo = open(obj_path, "w", encoding="utf-8")
    fs = open(stl_path, "wb")
    fs.write(b"1s whole model binary STL".ljust(80, b" "))
    fs.write(struct.pack("<I", 0))
    try:
        for o in doc.Objects:
            if not hasattr(o, "Shape") or o.Shape.isNull():
                continue
            lb = o.Label
            if lb.startswith("轴网"):
                per_obj.append({"label": lb, "tri": 0, "skipped": "轴网"})
                continue
            try:
                vs, ts = o.Shape.tessellate(dev)
            except Exception as e:
                per_obj.append({"label": lb, "tri": 0, "error": str(e)[:80]})
                continue
            if not ts:
                per_obj.append({"label": lb, "tri": 0, "error": "no triangles"})
                continue
            pts = [(v.x, v.y, v.z) for v in vs]
            base_i = nvert + 1
            for p in pts:
                fo.write("v %.2f %.2f %.2f\n" % p)
            nvert += len(pts)
            fo.write("o " + lb + "\n")
            for a, b, c in ts:
                fo.write("f %d %d %d\n" % (base_i + a, base_i + b, base_i + c))
                pa, pb, pc = pts[a], pts[b], pts[c]
                fs.write(struct.pack("<3f", 0.0, 0.0, 0.0))
                fs.write(struct.pack("<9f", pa[0], pa[1], pa[2], pb[0], pb[1], pb[2], pc[0], pc[1], pc[2]))
                fs.write(struct.pack("<H", 0))
            per_obj.append({"label": lb, "tri": len(ts), "verts": len(pts)})
            ntri += len(ts)
    finally:
        fo.close()
        fs.seek(80)
        fs.write(struct.pack("<I", ntri))
        fs.close()
    manifest = {
        "src": os.path.basename(src),
        "objects_total": len(doc.Objects),
        "objects_exported": sum(1 for x in per_obj if x.get("tri", 0) > 0),
        "objects_skipped": sum(1 for x in per_obj if x.get("tri", 0) == 0),
        "triangles": ntri,
        "vertices": nvert,
        "stl_bytes": os.path.getsize(stl_path),
        "obj_bytes": os.path.getsize(obj_path),
        "tessellate_dev_mm": dev,
        "per_object": per_obj,
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    return manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("dxf", "fcstd", "compress", "raster"))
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
    elif a.cmd == "raster":
        out = a.out or os.path.join(here, "deliverables", "readable", "dxf")
        res = []
        for nm in DXF_NAMES:
            p = os.path.join(out, nm + ".pdf")
            if not os.path.exists(p):
                res.append({"pdf": nm, "error": "missing"})
                continue
            tmp = p + ".tmp.pdf"
            r = raster_shrink(p, tmp)
            os.replace(tmp, p)
            r["pdf"] = nm
            res.append(r)
            print("RASTER", nm, round(r["bytes"] / 1048576, 2), "MB", "dpi", r["dpi"])
        with open(os.path.join(out, "manifest-compressed.json"), "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        print("RASTER_ALL_DONE", len(res))
    elif a.cmd == "compress":
        src = a.src or os.path.join(here, "deliverables", "dxf")
        out = a.out or os.path.join(here, "deliverables", "readable", "dxf")
        os.makedirs(out, exist_ok=True)
        res = []
        for nm in DXF_NAMES:
            p = os.path.join(src, nm + ".dxf")
            if not os.path.exists(p):
                res.append({"dxf": nm, "error": "missing"})
                continue
            r = compress_pdf(p, os.path.join(out, nm + ".pdf"), out, nm)
            r["dxf"] = nm
            res.append(r)
            print("COMPRESS", nm, round(r["bytes"] / 1048576, 2), "MB", "q", r["quality"])
        with open(os.path.join(out, "manifest-compressed.json"), "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        print("COMPRESS_ALL_DONE", len(res))
    else:
        # 产出/整栋 在仓根(模型/ 的上一级)
        src = a.src or os.path.join(os.path.dirname(here), "产出", "整栋", "1#厂房-整栋.FCStd")
        out = a.out or os.path.join(here, "deliverables", "readable", "1s")
        m = export_fcstd(src, out)
        print("FCSTD_DONE", m["objects_exported"], m["triangles"], m["stl_bytes"], m["obj_bytes"])


if __name__ == "__main__":
    main()
