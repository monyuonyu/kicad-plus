#!/usr/bin/env python3
# Issue 25610: a STEP model whose "ISO-10303-21;" header comes after a long leading /* ... */
# comment (as some manufacturers ship them) is not recognised as STEP, so it is not loaded.
# The STEP exporter uses the same header sniffing as the 3D viewer plugin.
# usage: issue_25610.py [kicad-cli]   (default: kicad-cli)
import os, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli"
d = tempfile.mkdtemp(prefix="issue25610_")
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))

def board(fp=""):
    return """(kicad_pcb (version 20260206) (generator "repro") (generator_version "10.0")
(general (thickness 1.6)) (paper "A4")
(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
(setup (pad_to_mask_clearance 0))
%s
(gr_rect (start 0 0) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-0000-0000-000000000007"))
)
""" % fp

def run(*args):
    return subprocess.run([cli, *args], env=env, capture_output=True, text=True)

# 1. Make a valid STEP part: export a bare 20x20 mm board.
open(os.path.join(d, "part.kicad_pcb"), "w").write(board())
part = os.path.join(d, "part_plain.step")
run("pcb", "export", "step", "--no-dnp", "-o", part, os.path.join(d, "part.kicad_pcb"))
if not os.path.exists(part):
    print("ERROR: could not make the STEP part"); sys.exit(2)
body = open(part, encoding="latin-1").read()
assert body.startswith("ISO-10303-21;"), body[:40]

# 2. The same part with a manufacturer-style comment block and blank lines before the header.
comment = "/* ===============================COMMENT===============================\n" + \
    "".join(" * LINE %d: COPYRIGHT AND USAGE TEXT OF THE MANUFACTURER, ANY LENGTH\n" % i for i in range(8)) + " */\n\n\n"
open(os.path.join(d, "part_comment.step"), "w", encoding="latin-1").write(comment + body)

def export_with(model):
    fp = """(footprint "Repro:Box" (layer "F.Cu") (uuid "00000000-0000-0000-0000-000000000001") (at 50 50)
  (property "Reference" "U1" (at 0 -1.5 0) (layer "F.SilkS") (uuid "00000000-0000-0000-0000-000000000002") (effects (font (size 1 1) (thickness 0.15))))
  (property "Value" "Box" (at 0 1.5 0) (layer "F.Fab") (uuid "00000000-0000-0000-0000-000000000003") (effects (font (size 1 1) (thickness 0.15))))
  (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu" "F.Paste" "F.Mask") (uuid "00000000-0000-0000-0000-000000000005"))
  (model "%s" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))
)""" % os.path.join(d, model)
    name = os.path.splitext(model)[0]
    open(os.path.join(d, name + "_b.kicad_pcb"), "w").write(board(fp))
    out = os.path.join(d, name + "_b.step")
    r = run("pcb", "export", "step", "-f", "-o", out, os.path.join(d, name + "_b.kicad_pcb"))
    txt = open(out, encoding="latin-1").read() if os.path.exists(out) else ""
    # the board itself is one MANIFOLD_SOLID_BREP; the loaded part adds one more
    return txt.count("MANIFOLD_SOLID_BREP"), r.stdout + r.stderr

plain, _ = export_with("part_plain.step")
commented, log = export_with("part_comment.step")
print("solids with plain model:", plain, " with commented model:", commented)
if plain < 2:
    print("ERROR: the plain model was not loaded either"); print(log[-1500:]); sys.exit(2)
if commented < plain:
    print("REPRODUCED: the STEP model with a leading comment was not loaded")
    print("\n".join(l for l in log.splitlines() if "part_comment" in l or "rror" in l)[:800])
else:
    print("NOT_REPRODUCED")
