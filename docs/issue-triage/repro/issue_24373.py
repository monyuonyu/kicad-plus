#!/usr/bin/env python3
# Issue 24373: in a jobset, ${VARIANT} in the output file name of a schematic PDF job (and of a
# PCB PDF job) is not replaced by the job's variant; the file is written as "...${VARIANT}.pdf".
# usage: issue_24373.py [kicad-cli]   (default: kicad-cli)
import json, os, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli"
d = tempfile.mkdtemp(prefix="issue24373_")
open(os.path.join(d, "t.kicad_pro"), "w").write('{ "meta": { "filename": "t.kicad_pro", "version": 3 } }\n')
open(os.path.join(d, "t.kicad_sch"), "w").write("""(kicad_sch (version 20260306) (generator "repro") (generator_version "10.0")
  (uuid "00000000-0000-0000-0000-000000000001")
  (paper "A4")
  (lib_symbols)
  (wire (pts (xy 50.8 76.2) (xy 101.6 76.2)) (stroke (width 0) (type default)) (uuid "00000000-0000-0000-0000-000000000002"))
  (sheet_instances (path "/" (page "1")))
)
""")
open(os.path.join(d, "t.kicad_pcb"), "w").write(
    '(kicad_pcb (version 20260206) (generator "repro") (generator_version "10.0")\n'
    '(general (thickness 1.6)) (paper "A4")\n'
    '(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user) (37 "F.SilkS" user)))\n')
jobset = {
    "jobs": [
        {"description": "", "id": "00000000-0000-0000-0000-000000000011",
         "settings": {"description": "", "format": "pdf", "output_filename": "sch-${VARIANT}.pdf",
                      "variant_name": "Proto", "variant_names": ["Proto"]},
         "type": "sch_export_plot_pdf"},
        {"description": "", "id": "00000000-0000-0000-0000-000000000012",
         "settings": {"description": "", "format": "pdf", "output_filename": "pcb-${VARIANT}.pdf",
                      "layers": ["F.SilkS", "Edge.Cuts"], "variant": "Proto",
                      "pdf_single": True},
         "type": "pcb_export_pdf"}],
    "meta": {"version": 1},
    "outputs": [{"description": "", "id": "00000000-0000-0000-0000-000000000013", "only": [],
                 "settings": {"output_path": "out"}, "type": "folder"}]
}
jpath = os.path.join(d, "t.kicad_jobset")
open(jpath, "w").write(json.dumps(jobset, indent=2))
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))
r = subprocess.run([cli, "jobset", "run", "-f", jpath, os.path.join(d, "t.kicad_pro")],
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, text=True, cwd=d)
print("exit code:", r.returncode)
pdfs = sorted(os.path.relpath(os.path.join(root, n), d)
              for root, _, names in os.walk(d) for n in names if n.endswith(".pdf"))
print("PDF files written:", pdfs)
if not pdfs:
    print(r.stdout[-1500:])
    print("ERROR: no PDF written"); sys.exit(2)
names = [os.path.basename(p) for p in pdfs]
if any("${VARIANT}" in n or "VARIANT" in n for n in names):
    print("REPRODUCED: ${VARIANT} left unresolved in the output file name")
elif "sch-Proto.pdf" in names and "pcb-Proto.pdf" in names:
    print("NOT_REPRODUCED")
else:
    print(r.stdout[-1500:])
    print("ERROR: unexpected names; cannot judge"); sys.exit(2)
