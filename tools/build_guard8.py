"""8# :  +  +  + 


   Part  8# : 3x2  400 200 
  ,  9# , 8# 

  set G8_OUT=<FCStd, ASCII>  FreeCADCmd tools/build_guard8.py

  : x  100/4500/8900, y  100/4700( 100, ),  4400x4600
  200 ,  -100  9100  -100  4900,  400 
  :  6  6*0.4*0.4*3.95  3.792;  21.804

  2026-12-04 . :  100

   INSET: , 
  , 
   UTF-8  BOM: FreeCADCmd  GBK ,  BOM 
  FreeCADCmd ,  G8_OUT ; ,  ASCII
"""
import os

import FreeCAD as App
import Part

AX_X = [0.0, 4500.0, 9000.0]
AX_Y = [0.0, 4800.0]
INSET = 100.0
COL = 400.0
Z_BASE = -150.0
Z_ROOF = 3800.0
WALL_T = 200.0
FOOT_BOT = -1200.0
STEP1_H = 600.0
STEP2_H = 450.0

# (x, y, , ): , 
PIERS = [
    (100.0, 100.0, 1800.0, 1100.0),
    (100.0, 4700.0, 1900.0, 1100.0),
    (4500.0, 100.0, 2000.0, 1200.0),
    (4500.0, 4700.0, 2000.0, 1200.0),
    (8900.0, 100.0, 1900.0, 1100.0),
    (8900.0, 4700.0, 1700.0, 1000.0),
]


def box(doc, name, label, x0, y0, z0, dx, dy, dz):
    b = Part.makeBox(dx, dy, dz, App.Vector(x0, y0, z0))
    o = doc.addObject("Part::Feature", name)
    o.Label = label
    o.Shape = b
    return o


def main():
    out = os.environ.get("G8_OUT", "")
    if not out:
        print("FATAL: set G8_OUT to an ASCII path")
        return
    doc = App.newDocument("guard8")
    for i, ax in enumerate(AX_X):
        box(doc, "AxisX" + str(i + 1), "" + str(i + 1), ax, -1500, 0, 40, 7800, 40)
    for j, ay in enumerate(AX_Y):
        box(doc, "AxisY" + str(j + 1), "" + str(j + 1), -1500, ay, 0, 12000, 40, 40)
    for k, (cx, cy, w1, w2) in enumerate(PIERS, 1):
        box(doc, "Foot" + str(k), "_" + str(k), cx - w1 / 2, cy - w1 / 2, FOOT_BOT, w1, w1, STEP1_H)
        box(doc, "FootTop" + str(k), "_" + str(k), cx - w2 / 2, cy - w2 / 2,
            FOOT_BOT + STEP1_H, w2, w2, STEP2_H)
        box(doc, "Col" + str(k), "" + str(k), cx - COL / 2, cy - COL / 2, Z_BASE, COL, COL,
            Z_ROOF - Z_BASE)
    ox0, oy0 = -WALL_T / 2, -WALL_T / 2
    ox1, oy1 = 9000 + WALL_T / 2, 4800 + WALL_T / 2
    hz = Z_ROOF - Z_BASE
    box(doc, "WallS", "_", ox0, oy0, Z_BASE, ox1 - ox0, WALL_T, hz)
    box(doc, "WallN", "_", ox0, oy1 - WALL_T, Z_BASE, ox1 - ox0, WALL_T, hz)
    box(doc, "WallW", "_", ox0, oy0 + WALL_T, Z_BASE, WALL_T, oy1 - oy0 - 2 * WALL_T, hz)
    box(doc, "WallE", "_", ox1 - WALL_T, oy0 + WALL_T, Z_BASE, WALL_T, oy1 - oy0 - 2 * WALL_T, hz)
    # DAG order: columns outrank walls, so cut column overlaps out of the walls
    cuts = 0.0
    walls = [o for o in doc.Objects if o.Name.startswith("Wall")]
    cols = [o for o in doc.Objects if o.Name.startswith("Col")]
    for wl in walls:
        for cl in cols:
            inter = wl.Shape.common(cl.Shape)
            if inter.Volume > 1.0:
                cuts += inter.Volume / 1e9
                wl.Shape = wl.Shape.cut(cl.Shape)
    doc.recompute()
    v_col = sum(o.Shape.Volume for o in doc.Objects if o.Name.startswith("Col"))
    v_foot = sum(o.Shape.Volume for o in doc.Objects if o.Name.startswith("Foot"))
    v_wall = sum(o.Shape.Volume for o in doc.Objects if o.Name.startswith("Wall"))
    doc.saveAs(out)
    print("OK objects", len(doc.Objects), "col", round(v_col / 1e9, 4),
          "foot", round(v_foot / 1e9, 4), "wall", round(v_wall / 1e9, 4))


main()