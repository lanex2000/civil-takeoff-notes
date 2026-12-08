# -*- coding: utf-8 -*-
import io, os, struct, sys, zipfile
WANT = {"3003": "清单项", "3005": "定额项", "1005": "取费表", "1009": "汇总表"}

def strings(b):
    out = []; i, n = 0, len(b)
    while i + 4 <= n:
        ln = struct.unpack_from("<I", b, i)[0]
        if 1 <= ln <= 4000 and i + 4 + ln * 2 <= n:
            try: s = b[i+4:i+4+ln*2].decode("utf-16-le")
            except Exception: s = ""
            if s and all(ch.isprintable() for ch in s):
                out.append(s); i += 4 + ln * 2; continue
        i += 1
    return out

src = sys.argv[1]; root = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.environ.get("SCRATCH", os.path.join(os.getcwd(), "scratch")), "gcfx-out")
name = os.path.splitext(os.path.basename(src))[0]
outdir = os.path.join(root, "gcfx-" + name); os.makedirs(outdir, exist_ok=True)
z = zipfile.ZipFile(src)
acc = {k: [] for k in WANT}
for entry in z.namelist():
    tail = entry.split("/")[-1]
    if tail in WANT:
        for s in strings(z.read(entry)):
            acc[tail].append((entry, s))
for k, label in WANT.items():
    with io.open(os.path.join(outdir, label + ".csv"), "w", encoding="utf-8") as f:
        f.write("seq,条目,字符串,列名未验\n")
        for i, (e, s) in enumerate(acc[k][:5000], 1):
            f.write('%d,"%s","%s"\n' % (i, e, s.replace('"', "'")))
status = "file=%s\nentries=%d\n" % (os.path.basename(src), len(z.namelist())) + "".join("%s=%d\n" % (l, len(acc[k])) for k, l in WANT.items())
mode = "识别" if sum(len(v) for v in acc.values()) else "模式未识别"
status += "mode=%s\n" % mode
io.open(os.path.join(outdir, "_status.txt"), "w", encoding="utf-8").write(status)
print("%s|%s|%d|%d|%d|%d" % (name, mode, len(acc["3003"]), len(acc["3005"]), len(acc["1005"]), len(acc["1009"])))
