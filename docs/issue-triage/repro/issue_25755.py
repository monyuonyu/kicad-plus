#!/usr/bin/env python3
# Issue 25755: pcbnew.WriteDRCReport() from a standalone Python script segfaults on 10.0
# (the library parity test calls Pgm() and there is no PGM outside KiCad).
# usage: kicad-python issue_25755.py      (the pcbnew module of the build under test on PYTHONPATH)
# The DRC runs in a child process, so a crash is seen as a signal.
import os, subprocess, sys, tempfile

if len(sys.argv) > 1 and sys.argv[1] == "--child":
    import pcbnew
    d = sys.argv[2]
    path = os.path.join(d, "b.kicad_pcb")
    board = pcbnew.BOARD()
    board.SetFileName(path)
    pcbnew.SaveBoard(path, board)
    board = pcbnew.LoadBoard(path)
    print("WriteDRCReport:", pcbnew.WriteDRCReport(board, os.path.join(d, "r.rpt"), pcbnew.EDA_UNITS_MM, False))
    sys.exit(0)

d = tempfile.mkdtemp(prefix="issue25755_")
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))
p = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", d], env=env,
                   capture_output=True, text=True)
print(p.stdout.strip().splitlines()[-1:] if p.stdout.strip() else "", "exit", p.returncode)
if p.returncode < 0:
    print("REPRODUCED: the DRC crashed with signal %d" % -p.returncode)
elif p.returncode == 0 and os.path.exists(os.path.join(d, "r.rpt")):
    print("NOT_REPRODUCED: the report was written")
else:
    print("ERROR: failed without a crash"); print(p.stderr[-2000:]); sys.exit(2)
