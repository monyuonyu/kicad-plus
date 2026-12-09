"""試験用の合成の基板（部品ライブラリを使わず、フットプリントをその場で作る。8.0.9 でも 10.0.6 でも同じ物）:
3D モデルが .wrl だけの部品・取付穴・コネクタ・割り当て表のずれ。試用のレポート（step・mech export・
--placeholder-boxes・3dmodels.toml・コネクタの差し込み空間）の回帰試験に使う。

  kicad-python make_mech2.py <出力フォルダ>
    → m.kicad_pcb、3d/（r1.step・sub.wrl+sub.step・only.wrl・xh.step・u5.step）、lib10/Fake.3dshapes/part.step、
      3dmodels.toml（U5 だけ、わざと 90° 回して 3 mm ずらした割り当て）

  部品（外形 60×40 mm、左上 (100, 100)）:
    R1   モデル ${KIPRJMOD}/3d/r1.step（高さ 1.2）
    U1   モデル ${KIPRJMOD}/3d/only.wrl だけ（STEP なし。VRML の座標で高さ 2.0 mm）→ 箱（中庭の外形 8×8）
    U2   モデル 3d/sub.wrl、隣に 3d/sub.step（高さ 3.5）→ その STEP に差し替え
    U3   モデル ${KICAD8_3DMODEL_DIR}/Fake.3dshapes/part.wrl。KICAD8_3DMODEL_DIR は無く、KICAD10_3DMODEL_DIR=lib10 に
         Fake.3dshapes/part.step（高さ 4.2）→ 3D モデルのフォルダから差し替え
    U4   モデルの指定なし、欄 Height=6（--placeholder-boxes の箱）
    U5   モデル 3d/u5.step（10×4、高さ 2.5）。割り当て表で rotate z=90・offset x=3 → 中庭（10×4）から外れる
    H1   MountingHole_3.2mm_M3（めっき無しの穴、中庭 φ6.95、モデルなし）→ 箱にしない
    FID1 Fiducial（パッド 1 つ、モデルなし）、TP1 TestPoint（パッド 1 つ、モデルなし）、NT1 NetTie（パッド 2 つ）、
    LOGO1 ロゴ（パッドなし・基板のみ）→ どれも箱にしない
    J1   JST XH 縦（B2B-XH-A）、モデル 3d/xh.step（高さ 7.0）
    J2   ピンヘッダ 1x04 縦、欄 MatingSpace = "12+5"
    J3   JST PH 横（S2B-PH-K）、本体はパッドから KiCad の +y（画面の下）へ。差し込みは機構の座標で -y
"""
import math
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import k3d  # noqa: E402

d = Path(sys.argv[1])
(d / "3d").mkdir(parents=True, exist_ok=True)
(d / "lib10" / "Fake.3dshapes").mkdir(parents=True, exist_ok=True)


def mm(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))


b = pcbnew.NewBoard(str(d / "m.kicad_pcb")) if hasattr(pcbnew, "NewBoard") else pcbnew.BOARD()
for (x0, y0), (x1, y1) in (((100, 100), (160, 100)), ((160, 100), (160, 140)), ((160, 140), (100, 140)), ((100, 140), (100, 100))):
    s = pcbnew.PCB_SHAPE(b)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetLayer(pcbnew.Edge_Cuts)
    s.SetStart(mm(x0, y0))
    s.SetEnd(mm(x1, y1))
    s.SetWidth(pcbnew.FromMM(0.1))
    b.Add(s)


def set_field(f, name, text):
    try:
        f.SetField(name, text)
    except Exception:   # 8.0.9: 欄を作って足す
        fl = pcbnew.PCB_FIELD(f, f.GetNextFieldId(), name)
        fl.SetText(text)
        fl.SetVisible(False)
        f.AddField(fl)


def add_pad(f, num, x, y, w, h, drill=0.0, npth=False, shape="rect"):
    p = pcbnew.PAD(f)
    p.SetNumber(num)
    sh = pcbnew.PAD_SHAPE_CIRCLE if shape == "circle" else pcbnew.PAD_SHAPE_RECT
    try:
        p.SetShape(pcbnew.F_Cu, sh)
        p.SetSize(pcbnew.F_Cu, mm(w, h))
    except TypeError:
        p.SetShape(sh)
        p.SetSize(mm(w, h))
    if drill:
        p.SetDrillSize(mm(drill, drill))
        p.SetAttribute(pcbnew.PAD_ATTRIB_NPTH if npth else pcbnew.PAD_ATTRIB_PTH)
        p.SetLayerSet(pcbnew.PAD.UnplatedHoleMask() if npth else pcbnew.PAD.PTHMask())
    else:
        p.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
        p.SetLayerSet(pcbnew.PAD.SMDMask())
    p.SetPosition(mm(x, y))
    f.Add(p)


def add_rect(f, layer, x0, y0, x1, y1):
    s = pcbnew.PCB_SHAPE(f)
    s.SetShape(pcbnew.SHAPE_T_RECT)
    s.SetLayer(layer)
    s.SetStart(mm(x0, y0))
    s.SetEnd(mm(x1, y1))
    s.SetWidth(pcbnew.FromMM(0.05))
    f.Add(s)


def add_circle(f, layer, r):
    s = pcbnew.PCB_SHAPE(f)
    s.SetShape(pcbnew.SHAPE_T_CIRCLE)
    s.SetLayer(layer)
    s.SetStart(mm(0, 0))
    s.SetEnd(mm(r, 0))
    s.SetWidth(pcbnew.FromMM(0.05))
    f.Add(s)


def fp(ref, fpid, x, y, pads, crt=None, model=None, fields=None, attrs=None, rot=0, fab=None):
    """フットプリントを (0, 0) で組み立ててから (x, y) へ動かす"""
    f = pcbnew.FOOTPRINT(b)
    lib, name = fpid.split(":")
    f.SetFPID(pcbnew.LIB_ID(lib, name))
    f.SetReference(ref)
    f.SetValue(name)
    for p in pads:
        add_pad(f, *p)
    if crt == "circle":
        pass
    elif crt:
        add_rect(f, pcbnew.F_CrtYd, *crt)
    if fab:
        add_rect(f, pcbnew.F_Fab, *fab)
    if model:
        m = pcbnew.FP_3DMODEL()
        m.m_Filename = model
        f.Models().push_back(m)
    for k, v in (fields or {}).items():
        set_field(f, k, v)
    if attrs is not None:
        f.SetAttributes(attrs)
    else:
        th = any(p[5] if len(p) > 5 else 0 for p in pads)
        f.SetAttributes(pcbnew.FP_THROUGH_HOLE if th else pcbnew.FP_SMD)
    b.Add(f)
    f.SetPosition(mm(x, y))
    if rot:
        f.SetOrientationDegrees(rot)
    return f


# 3D モデル（STEP は k3d の箱。.wrl は KiCad の決まりで 1 = 2.54 mm）
k3d.step_box(d / "3d" / "r1.step", -2, -1, 2, 1, 1.2, "r1")
k3d.step_box(d / "3d" / "sub.step", -2.5, -2, 2.5, 2, 3.5, "sub")
k3d.step_box(d / "lib10" / "Fake.3dshapes" / "part.step", -1.5, -1.5, 1.5, 1.5, 4.2, "part")
k3d.step_box(d / "3d" / "xh.step", -2.45, -3.4, 4.95, 2.35, 7.0, "xh")   # モデルの y は上向き
k3d.step_box(d / "3d" / "u5.step", -5, -2, 5, 2, 2.5, "u5")


def wrl(path, x0, y0, x1, y1, h):
    u = 1 / 2.54
    pts = [(x, y, z) for z in (0, h) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    Path(path).write_text(
        "#VRML V2.0 utf8\nShape { geometry IndexedFaceSet { coord Coordinate { point [\n"
        + ",\n".join(f"{x * u:.6f} {y * u:.6f} {z * u:.6f}" for x, y, z in pts)
        + "\n] }\ncoordIndex [0,1,2,3,-1,4,5,6,7,-1] } }\n", encoding="utf-8")


wrl(d / "3d" / "only.wrl", -3, -3, 3, 3, 2.0)
wrl(d / "3d" / "sub.wrl", -2.5, -2, 2.5, 2, 3.5)

smd2 = [("1", -1, 0, 1, 1.2), ("2", 1, 0, 1, 1.2)]
fp("R1", "Test:R_Box", 110, 110, smd2, crt=(-2.5, -1.5, 2.5, 1.5), model="${KIPRJMOD}/3d/r1.step")
fp("U1", "Test:QFN_wrl_only", 120, 110, [("1", -2, 0, 1, 1), ("2", 2, 0, 1, 1)], crt=(-4, -4, 4, 4), model="${KIPRJMOD}/3d/only.wrl")
fp("U2", "Test:SOIC_wrl_sub", 132, 110, smd2, crt=(-3, -2.5, 3, 2.5), model="3d/sub.wrl")
fp("U3", "Test:Part_libdir", 142, 110, smd2, crt=(-2, -2, 2, 2), model="${KICAD8_3DMODEL_DIR}/Fake.3dshapes/part.wrl")
fp("U4", "Test:NoModel", 152, 110, smd2, crt=(-2, -2, 2, 2), fields={"Height": "6"})
fp("U5", "Test:Shifted", 150, 132, smd2, crt=(-5, -2, 5, 2), model="3d/u5.step")
h1 = fp("H1", "MountingHole:MountingHole_3.2mm_M3", 104, 136, [("", 0, 0, 3.2, 3.2, 3.2, True, "circle")], crt=None,
        attrs=pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_EXCLUDE_FROM_BOM)
h1.SetPosition(mm(0, 0))
add_circle(h1, pcbnew.F_CrtYd, 3.475)
h1.SetPosition(mm(104, 136))
fp("FID1", "Fiducial:Fiducial_1mm_Mask2mm", 104, 104, [("", 0, 0, 1, 1, 0, False, "circle")], crt=(-1.5, -1.5, 1.5, 1.5),
   attrs=pcbnew.FP_SMD | pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_EXCLUDE_FROM_BOM)
fp("TP1", "TestPoint:TestPoint_Pad_D1.5mm", 156, 104, [("1", 0, 0, 1.5, 1.5, 0, False, "circle")], crt=(-1.25, -1.25, 1.25, 1.25),
   attrs=pcbnew.FP_SMD | pcbnew.FP_EXCLUDE_FROM_BOM)
nt = fp("NT1", "NetTie:NetTie-2_SMD_Pad0.5mm", 156, 120, [("1", -0.4, 0, 0.5, 0.5), ("2", 0.4, 0, 0.5, 0.5)], crt=(-0.8, -0.5, 0.8, 0.5))
try:
    nt.AddNetTiePadGroup("1,2")
except Exception:
    pass
logo = fp("LOGO1", "Symbol:OSHW-Logo_5.7x6mm_SilkScreen", 156, 136, [], crt=None, attrs=pcbnew.FP_BOARD_ONLY)
fp("J1", "Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical", 112, 125,
   [("1", 0, 0, 1.7, 1.95, 0.95), ("2", 2.5, 0, 1.7, 1.95, 0.95)], crt=(-2.95, -2.85, 5.45, 3.9), model="3d/xh.step")
fp("J2", "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical", 125, 122,
   [(str(i + 1), 0, i * 2.54, 1.7, 1.7, 1.0) for i in range(4)], crt=(-1.8, -1.8, 1.8, 9.4), fields={"MatingSpace": "12+5"})
fp("J3", "Connector_JST:JST_PH_S2B-PH-K_1x02_P2.00mm_Horizontal", 135, 125,
   [("1", 0, 0, 1.2, 1.75, 0.75), ("2", 2, 0, 1.2, 1.75, 0.75)], crt=(-2.45, -1.85, 4.45, 7.85))
pcbnew.SaveBoard(str(d / "m.kicad_pcb"), b)
(d / "3dmodels.toml").write_text('[ref]\nU5 = { file = "3d/u5.step", rotate = [0, 0, 90], offset = [3, 0, 0] }\n', encoding="utf-8")
print(d / "m.kicad_pcb")
