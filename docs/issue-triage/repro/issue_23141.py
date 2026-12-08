#!/usr/bin/env python3
# Issue 23141: opening a jobset whose JSON is slightly malformed (a trailing comma) silently
# replaces the file on disk with an empty jobset. kicad-cli jobset run goes through the same
# JSON_SETTINGS::LoadFromFile() as the GUI, so the file is destroyed without the GUI too.
# usage: issue_23141.py [kicad-cli]   (default: kicad-cli)
import os, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli"
d = tempfile.mkdtemp(prefix="issue23141_")
open(os.path.join(d, "t.kicad_pro"), "w").write('{ "meta": { "filename": "t.kicad_pro", "version": 3 } }\n')
open(os.path.join(d, "t.kicad_pcb"), "w").write(
    '(kicad_pcb (version 20260206) (generator "repro") (generator_version "10.0")\n'
    '(general (thickness 1.6)) (paper "A4")\n'
    '(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user)))\n')

# A valid jobset with one job, then a trailing comma in a list (the classic hand-edit/merge slip)
jobset = """{
  "jobs": [
    {
      "description": "",
      "id": "00000000-0000-0000-0000-000000000001",
      "settings": {
        "description": "",
        "format": "ascii",
        "output_filename": "pos/t.pos",
        "side": "both",
        "single_file": true,
        "units": "mm",
      },
      "type": "pcb_export_pos"
    }
  ],
  "meta": { "version": 1 },
  "outputs": [
    {
      "description": "",
      "id": "00000000-0000-0000-0000-000000000002",
      "only": [],
      "settings": { "output_path": "out" },
      "type": "folder"
    }
  ]
}
"""
path = os.path.join(d, "t.kicad_jobset")
open(path, "w").write(jobset)
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))
r = subprocess.run([cli, "jobset", "run", "-f", path, os.path.join(d, "t.kicad_pro")],
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, text=True)
print("exit code:", r.returncode)
print(r.stdout.strip()[-800:])
after = open(path).read() if os.path.exists(path) else None
if after is None:
    print("REPRODUCED: the jobset file was deleted")
elif after != jobset:
    print("jobset file after the run:\n" + after)
    print("REPRODUCED: the malformed jobset file was overwritten")
else:
    print("jobset file left untouched")
    print("NOT_REPRODUCED")
