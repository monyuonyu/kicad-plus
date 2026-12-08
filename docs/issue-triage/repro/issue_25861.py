#!/usr/bin/env python3
# Issue 25861: a jobset that plots the schematic ignores the project's hop-over setting
# (Schematic Setup > Formatting > Connections > Hop-over), while File > Plot honours it.
# The repro sets hop-over size "Small" in the project, plots two crossing wires to SVG through a
# jobset, and compares with "kicad-cli sch export svg --draw-hop-over" (which draws the hop).
# usage: issue_25861.py [kicad-cli]   (default: kicad-cli)
import json, os, re, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli"
d = tempfile.mkdtemp(prefix="issue25861_")
pro = {"meta": {"filename": "t.kicad_pro", "version": 3},
       "schematic": {"drawing": {"hop_over_size_choice": 2}}}
open(os.path.join(d, "t.kicad_pro"), "w").write(json.dumps(pro, indent=2))
open(os.path.join(d, "t.kicad_sch"), "w").write("""(kicad_sch (version 20260306) (generator "repro") (generator_version "10.0")
  (uuid "00000000-0000-0000-0000-000000000001")
  (paper "A4")
  (lib_symbols)
  (wire (pts (xy 50.8 76.2) (xy 101.6 76.2)) (stroke (width 0) (type default)) (uuid "00000000-0000-0000-0000-000000000002"))
  (wire (pts (xy 76.2 50.8) (xy 76.2 101.6)) (stroke (width 0) (type default)) (uuid "00000000-0000-0000-0000-000000000003"))
  (sheet_instances (path "/" (page "1")))
)
""")
jobset = {
    "jobs": [{"description": "", "id": "00000000-0000-0000-0000-000000000011",
              "settings": {"description": "", "format": "svg", "output_dir": "jobset_svg",
                           "plot_drawing_sheet": False},
              "type": "sch_export_plot_svg"}],
    "meta": {"version": 1},
    "outputs": [{"description": "", "id": "00000000-0000-0000-0000-000000000012", "only": [],
                 "settings": {"output_path": "out"}, "type": "folder"}]
}
jpath = os.path.join(d, "t.kicad_jobset")
open(jpath, "w").write(json.dumps(jobset, indent=2))
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))

def run(args):
    return subprocess.run([cli] + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          env=env, text=True, cwd=d)

run(["jobset", "run", "-f", jpath, os.path.join(d, "t.kicad_pro")])
run(["sch", "export", "svg", "--draw-hop-over", "--exclude-drawing-sheet", "-o",
     os.path.join(d, "cli_svg"), os.path.join(d, "t.kicad_sch")])

def svg_of(sub):
    for root, _, names in os.walk(os.path.join(d, sub)):
        for n in names:
            if n.endswith(".svg"):
                return open(os.path.join(root, n)).read()
    return None

def arcs(svg):
    # hop-over arcs come out as SVG elliptical arc commands
    return len(re.findall(r"\bA\s*[-\d.]", svg))

js, cs = svg_of("out"), svg_of("cli_svg")
if js is None or cs is None:
    print("ERROR: SVG missing (jobset: %s, cli: %s)" % (js is not None, cs is not None)); sys.exit(2)
ja, ca = arcs(js), arcs(cs)
print("arcs in jobset SVG:", ja, " arcs in 'sch export svg --draw-hop-over' SVG:", ca)
if ca == 0:
    print("ERROR: the reference plot has no hop-over arc either; cannot judge"); sys.exit(2)
if ja == 0:
    print("REPRODUCED: the jobset plot ignores the project's hop-over setting")
else:
    print("NOT_REPRODUCED")
