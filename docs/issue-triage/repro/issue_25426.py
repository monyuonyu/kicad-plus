#!/usr/bin/env python3
# Issue 25426: a project text variable that refers to another text variable (COMPOUND = "${PART}-beta")
# is not expanded when it is used directly in a drawing-sheet text; it is expanded through ${TITLE}.
# usage: issue_25426.py [kicad-cli]   (needs pdftotext)
import json, os, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli"
d = tempfile.mkdtemp(prefix="issue25426_")
pro = {"meta": {"filename": "t.kicad_pro", "version": 3},
       "schematic": {"page_layout_descr_file": "t.kicad_wks"},
       "text_variables": {"PART": "ABC123", "COMPOUND": "${PART}-beta"}}
json.dump(pro, open(os.path.join(d, "t.kicad_pro"), "w"), indent=2)
wks = """(kicad_wks (version 20231118) (generator "repro")
  (setup (textsize 1.5 1.5) (linewidth 0.15) (textlinewidth 0.15)
    (left_margin 10) (right_margin 10) (top_margin 10) (bottom_margin 10))
  (tbtext "DIRECT=${COMPOUND}" (name "") (pos 100 50 ltcorner))
  (tbtext "VIATITLE=${TITLE}" (name "") (pos 100 70 ltcorner))
)
"""
open(os.path.join(d, "t.kicad_wks"), "w").write(wks)
sch = """(kicad_sch (version 20250114) (generator "repro") (generator_version "10.0")
  (uuid "00000000-0000-0000-0000-000000000001")
  (paper "A4")
  (title_block (title "${COMPOUND}"))
  (lib_symbols)
  (sheet_instances (path "/" (page "1")))
)
"""
open(os.path.join(d, "t.kicad_sch"), "w").write(sch)
out = os.path.join(d, "t.pdf")
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))
subprocess.run([cli, "sch", "export", "pdf", "-o", out, os.path.join(d, "t.kicad_sch")],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
if not os.path.exists(out):
    print("ERROR: no PDF written"); sys.exit(2)
txt = subprocess.run(["pdftotext", out, "-"], capture_output=True, text=True).stdout
lines = [l.strip() for l in txt.splitlines() if "DIRECT=" in l or "VIATITLE=" in l]
print("\n".join(lines))
if not any("VIATITLE=ABC123-beta" in l for l in lines):
    print("ERROR: the control text (${TITLE}) is not expanded either; drawing sheet not used?"); sys.exit(2)
if any("DIRECT=ABC123-beta" in l for l in lines):
    print("NOT_REPRODUCED")
else:
    print("REPRODUCED: ${COMPOUND} in a drawing-sheet text is not fully expanded")
