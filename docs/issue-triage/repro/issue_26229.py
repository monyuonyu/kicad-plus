#!/usr/bin/env python3
# Issue 26229: P-CAD import keeps the graphic texts of a bottom-side (isFlipped) footprint on the
# top silkscreen, while its lines are flipped to the bottom. The texts were also not placed
# relative to the footprint at all (left at their pattern-local coordinates).
# usage: issue_26229.py [kicad-cli]   (default: kicad-cli)
import os, re, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli"
d = tempfile.mkdtemp(prefix="issue26229_")
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))

pcb = '''ACCEL_ASCII "flip.pcb"

(asciiHeader
  (asciiVersion 3 0)
  (timeStamp 2026 1 1 0 0 0)
  (program "P-CAD 2006 PCB" "19.02.9589")
  (fileAuthor "")
  (headerString "")
  (fileUnits mm)
)
(library "Library_1"
  (padStyleDef "(Default)"
    (holeDiam 0.8)
    (StartRange 1)
    (EndRange 2)
    (padShape (layerNumRef 1) (padShapeType Ellipse) (shapeWidth 1.2) (shapeHeight 1.2) )
    (padShape (layerNumRef 2) (padShapeType Ellipse) (shapeWidth 1.2) (shapeHeight 1.2) )
  )
  (textStyleDef "(Default)"
    (font (fontType Stroke) (fontFamily SanSerif) (fontFace "QUALITY") (fontHeight 1.27) (strokeWidth 0.15) )
    (textStyleAllowTType False)
    (textStyleDisplayTType False)
  )
  (patternDefExtended "PAT_1"
    (originalName "PAT")
    (patternGraphicsNameRef "Primary")
    (patternGraphicsDef
      (patternGraphicsNameDef "Primary")
      (multiLayer
        (pad (padNum 1) (padStyleRef "(Default)") (pt 0 0) )
        (pad (padNum 2) (padStyleRef "(Default)") (pt 2.54 0) )
      )
      (layerContents
        (layerNumRef 6)
        (text (pt 1.27 2.0) "PIN1" (textStyleRef "(Default)") (rotation 0.0) )
        (line (pt -1.0 -1.0) (pt 3.54 -1.0) (width 0.15) )
      )
    )
  )
)
(netlist
)
(pcbDesign "PcbDesign_1"
  (layerDef "TOP" (layerNum 1) (layerType Signal) )
  (layerDef "BOTTOM" (layerNum 2) (layerType Signal) )
  (layerDef "BOARD" (layerNum 3) (layerType NonSignal) )
  (layerDef "TOP SILK" (layerNum 6) (layerType NonSignal) )
  (layerDef "BOT SILK" (layerNum 7) (layerType NonSignal) )
  (multiLayer
    (pattern (patternRef "PAT_1") (refDesRef "U1") (pt 20 20) (rotation 0.0) (isFlipped True) )
  )
  (layerContents
    (layerNumRef 3)
    (line (pt 0 0) (pt 40 0) (width 0.2) )
    (line (pt 40 0) (pt 40 40) (width 0.2) )
    (line (pt 40 40) (pt 0 40) (width 0.2) )
    (line (pt 0 40) (pt 0 0) (width 0.2) )
  )
)
'''
src = os.path.join(d, "flip.pcb")
open(src, "w").write(pcb)
out = os.path.join(d, "flip.kicad_pcb")
subprocess.run([cli, "pcb", "import", "--format", "pcad", "-o", out, src], env=env,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
if not os.path.exists(out):
    print("ERROR: import failed"); sys.exit(2)
txt = open(out).read()
fp = re.search(r'\(footprint "PAT_1"\s*\(layer "([^"]+)"\).*?\(at ([-\d.]+) ([-\d.]+)', txt, re.S)
m = re.search(r'\((?:gr_text|fp_text user|text) "PIN1"\s*\(at ([-\d.]+) ([-\d.]+)[^)]*\).*?\(layer "([^"]+)"', txt, re.S)
if not fp or not m:
    print("ERROR: footprint or text not found"); sys.exit(2)
fx, fy = float(fp.group(2)), float(fp.group(3))
tx, ty, tlayer = float(m.group(1)), float(m.group(2)), m.group(3)
print("footprint on", fp.group(1), "at", (fx, fy), "; text PIN1 on", tlayer, "at", (tx, ty))
bad = []
if tlayer != "B.SilkS":
    bad.append("the text of the bottom footprint is on %s" % tlayer)
# A text inside the footprint is saved relative to the footprint; a board text is absolute.
in_fp = m.group(0).startswith("(fp_text")
rx, ry = (tx, ty) if in_fp else (tx - fx, ty - fy)
print("text PIN1 is", "a footprint text" if in_fp else "a board text", "at", (round(rx, 3), round(ry, 3)), "from the footprint")
if abs(rx) > 5 or abs(ry) > 5:
    bad.append("the text is not next to its footprint")
if bad:
    print("REPRODUCED:", "; ".join(bad))
else:
    print("NOT_REPRODUCED")
