# -*- coding: utf-8 -*-
"""update_manifest.py — 把指定交付件登记进 deliverables/manifest.json
做什么: 逐个给入文件算 sha256/size, 写进 manifest.items(已存在则更新)
入口: python update_manifest.py --manifest deliverables/manifest.json --files a.ifc b.glb c.png
判据: 每条含 path/bytes/format/read_with/sha256/desc
变更: 2026-12-08 新建(补 054 缺的 sync_docs 最小件); 不遍历目录, 文件清单由调用方给
踩过: 路径统一 posix 分隔, 免得 json 里出现反斜杠
"""
import argparse
import hashlib
import json
import os

FMT = {
    ".ifc": ("IFC4", "IfcOpenShell / FreeCAD / BlenderBIM"),
    ".glb": ("glTF-Binary", "任意 glTF 查看器"),
    ".png": ("PNG", "任意看图工具"),
}


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default="deliverables/manifest.json")
    ap.add_argument("--files", nargs="+", required=True)
    a = ap.parse_args()

    with open(a.manifest, encoding="utf-8") as fh:
        man = json.load(fh)
    items = man.setdefault("items", [])
    idx = {it["path"]: it for it in items}

    added, updated = 0, 0
    for p in a.files:
        rel = p.replace(os.sep, "/")
        ext = os.path.splitext(p)[1]
        fmt, reader = FMT.get(ext, ("BIN", "通用工具"))
        rec = {
            "path": rel,
            "bytes": os.path.getsize(p),
            "format": fmt,
            "read_with": reader,
            "sha256": sha256_of(p),
            "desc": os.path.basename(p),
        }
        if rel in idx:
            idx[rel].update(rec)
            updated += 1
        else:
            items.append(rec)
            added += 1

    # 只登记磁盘现存的件: 之前只追加不清理, 删了文件会在 manifest 里留死链, 校验直接报错
    # (2026-12-09 连出两次: 51 条旧模型件 + 1 条旧组价, 故在此一次性收口)
    keep, pruned = [], []
    for it in items:
        (keep if os.path.exists(it["path"]) else pruned).append(it)
    man["items"] = keep

    with open(a.manifest, "w", encoding="utf-8") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print("登记 %d 件, 更新 %d 件, 清理死链 %d 条, manifest 共 %d 项" %
          (added, updated, len(pruned), len(keep)))
    for it in pruned:
        print("  PRUNE " + it["path"])


if __name__ == "__main__":
    main()
