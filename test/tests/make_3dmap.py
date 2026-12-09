"""試験用: make_vh.py の基板に、メーカーの STEP の代わりの箱 2 つと割り当て表（3dmodels.toml）を足す。
   J1 は欄 MPN=B2PS-VH を dirs の探索（3d/B2PS-VH_3D.step）で、J2 は部品番号で 3d/j2.step に。
   使い方: kicad-python make_3dmap.py フォルダ（中に vh.kicad_pcb があること）"""
import sys
from pathlib import Path
import pcbnew
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import k3d  # noqa: E402

d = Path(sys.argv[1])
(d / "3d").mkdir(exist_ok=True)
k3d.step_box(d / "3d" / "B2PS-VH_3D.step", -2, -2, 6, 8, 11, "vendor_j1")
k3d.step_box(d / "3d" / "j2.step", -2, -2, 14, 8, 13, "vendor_j2")
b = pcbnew.LoadBoard(str(d / "vh.kicad_pcb"))
f = b.FindFootprintByReference("J1")
try:
    f.SetField("MPN", "B2PS-VH")
except Exception:   # 8.0.9: 欄を作って足す
    fl = pcbnew.PCB_FIELD(f, f.GetNextFieldId(), "MPN"); fl.SetText("B2PS-VH"); fl.SetVisible(False); f.AddField(fl)
pcbnew.SaveBoard(str(d / "vh.kicad_pcb"), b)
(d / "3dmodels.toml").write_text('dirs = ["3d"]\n[ref]\nJ2 = { file = "3d/j2.step", rotate = [0, 0, 90] }\n', encoding="utf-8")
