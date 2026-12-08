#!/usr/bin/env python3
# Issues 22818 / 20634: a jobset position-file job set to write one file for both sides does not
# use the configured output file name; "-all" (and "-pos" for CSV) is appended to it.
# usage: issue_22818.py [kicad-cli]   (default: kicad-cli)
import os, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli"
d = tempfile.mkdtemp(prefix="issue22818_")
open(os.path.join(d, "t.kicad_pro"), "w").write('{ "meta": { "filename": "t.kicad_pro", "version": 3 } }\n')
open(os.path.join(d, "t.kicad_pcb"), "w").write("""(kicad_pcb (version 20260206) (generator "repro") (generator_version "10.0")
(general (thickness 1.6)) (paper "A4")
(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
(footprint "Repro:R_0603" (layer "F.Cu") (uuid "00000000-0000-0000-0000-000000000001") (at 10 10)
  (property "Reference" "R1" (at 0 -1.5 0) (layer "F.SilkS") (uuid "00000000-0000-0000-0000-000000000002") (effects (font (size 1 1) (thickness 0.15))))
  (property "Value" "10k" (at 0 1.5 0) (layer "F.Fab") (uuid "00000000-0000-0000-0000-000000000003") (effects (font (size 1 1) (thickness 0.15))))
  (attr smd)
  (pad "1" smd rect (at -0.8 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask") (uuid "00000000-0000-0000-0000-000000000005"))
  (pad "2" smd rect (at 0.8 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask") (uuid "00000000-0000-0000-0000-000000000006"))
)
(gr_rect (start 0 0) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-0000-0000-000000000007"))
)
""")

def job(i, fmt, name):
    return """    {
      "description": "",
      "id": "00000000-0000-0000-0000-00000000000%d",
      "settings": {
        "description": "",
        "format": "%s",
        "output_filename": "%s",
        "side": "both",
        "single_file": true,
        "units": "mm"
      },
      "type": "pcb_export_pos"
    }""" % (i, fmt, name)

jobset = """{
  "jobs": [
%s,
%s
  ],
  "meta": { "version": 1 },
  "outputs": [
    {
      "description": "",
      "id": "00000000-0000-0000-0000-000000000009",
      "only": [],
      "settings": { "output_path": "out" },
      "type": "folder"
    }
  ]
}
""" % (job(1, "ascii", "placement.pos"), job(2, "csv", "placement.csv"))
path = os.path.join(d, "t.kicad_jobset")
open(path, "w").write(jobset)
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))
r = subprocess.run([cli, "jobset", "run", "-f", path, os.path.join(d, "t.kicad_pro")],
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, text=True, cwd=d)
print("exit code:", r.returncode)
files = []
for root, _, names in os.walk(d):
    for n in names:
        if n.endswith((".pos", ".csv")):
            files.append(os.path.relpath(os.path.join(root, n), d))
print("position files written:", sorted(files))
expected = {"placement.pos", "placement.csv"}
written = {os.path.basename(f) for f in files}
if not files:
    print(r.stdout[-1500:])
    print("ERROR: no position file written"); sys.exit(2)
if expected <= written:
    print("NOT_REPRODUCED")
else:
    print("REPRODUCED: the configured names", sorted(expected), "were changed to", sorted(written))
