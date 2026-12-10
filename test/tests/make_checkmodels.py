"""試験用の小さな基板（mech check-models の誤報。試用のレポート）: 本家のライブラリの部品で、3D モデルの XY の箱が
線になった・大きくなった・90° と見えたもの。向き 0・90°・裏も置く。R2 はモデルの指定を .wrl にして、同じ名前の
STEP に差し替える道も通す。J2 は USB-C のモデルを 4 mm 前へずらす（中庭からのはみ出しは本物。コネクタなので「意図かも」と言う）。
   使い方: kicad-python make_checkmodels.py 出力.kicad_pcb"""
import sys, pcbnew
FP = "/usr/share/kicad/footprints"
b = pcbnew.NewBoard(sys.argv[1]) if hasattr(pcbnew, "NewBoard") else pcbnew.BOARD()
def mm(x, y): return pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
for (x0, y0), (x1, y1) in (((100, 100), (160, 100)), ((160, 100), (160, 140)), ((160, 140), (100, 140)), ((100, 140), (100, 100))):
    s = pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetLayer(pcbnew.Edge_Cuts)
    s.SetStart(mm(x0, y0)); s.SetEnd(mm(x1, y1)); s.SetWidth(pcbnew.FromMM(0.1)); b.Add(s)
PARTS = (
    ("R1", "Resistor_THT", "R_Axial_DIN0207_L6.3mm_D2.5mm_P2.54mm_Vertical", 110, 110, 0, False),
    ("R2", "Resistor_THT", "R_Axial_DIN0207_L6.3mm_D2.5mm_P5.08mm_Vertical", 120, 110, 90, False),
    ("D1", "Diode_THT", "D_DO-15_P2.54mm_Vertical_AnodeUp", 130, 110, 0, False),
    ("C1", "Capacitor_THT", "CP_Radial_D5.0mm_P2.00mm", 110, 125, 0, False),
    ("C2", "Capacitor_THT", "C_Disc_D5.0mm_W2.5mm_P5.00mm", 120, 125, 0, False),
    ("C3", "Capacitor_THT", "C_Disc_D5.0mm_W2.5mm_P5.00mm", 135, 125, 90, True),
    ("J1", "Connector_USB", "USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal", 150, 110, 0, False),
    ("J2", "Connector_USB", "USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal", 150, 125, 0, False),
)
for ref, lib, name, x, y, rot, back in PARTS:
    f = pcbnew.FootprintLoad(f"{FP}/{lib}.pretty", name)
    f.SetReference(ref); f.SetPosition(mm(x, y)); b.Add(f)
    if back:
        f.Flip(f.GetPosition(), getattr(pcbnew, "FLIP_DIRECTION_TOP_BOTTOM", False))
    f.SetOrientationDegrees(rot)
    if ref == "J2":   # 口が中庭から 4 mm 前へ出る（モジュールの USB が縁から出る形。はみ出しは本物）
        m = f.Models()[0]
        m.m_Offset = pcbnew.VECTOR3D(0, 4, 0)
    if ref == "R2":   # KiCad 8 までのライブラリの書き方（.wrl）。同じ名前の .step に差し替えて測る
        m = f.Models()[0]
        m.m_Filename = m.m_Filename.replace(".step", ".wrl")
pcbnew.SaveBoard(sys.argv[1], b)
