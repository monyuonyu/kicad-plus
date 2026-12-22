#!/usr/bin/env python3
"""
kmech: 機構（箱・FreeCAD）との受け渡し（kicad-plus mech。2026-12-09）

  kicad-plus mech export <基板> [-o 基板.mech.json] [--step [基板.step]] [--placeholder-boxes]
                         [--min-height 3] [--origin auto|aux|bbox] [--all-holes]
      基板の外形・取付穴（位置・径・めっき）・背の高い部品（外形の箱と高さ）・コネクタの位置を JSON に。
      --step で同じ原点の STEP も書く（箱との干渉の確認用。--placeholder-boxes で 3D モデルの無い部品を箱に）
      高さは 欄 Height → 3D モデル（割り当て表 → STEP → VRML の代わりの STEP → VRML の座標）→ --placeholder-boxes なら
      --height（既定 5）。出どころは height_from（field / model / vrml / default）と height_source。胴体の無い部品
      （取付穴・フィデューシャル・テストポイント・ネットタイ・ロゴ）は除いて no_body に。コネクタには差し込み空間
      （mating_space。表の値はおおよそ。欄 MatingSpace = "長さ+曲げ" か基板の隣の mech.toml の [mating.ref]・[mating.footprint]）
  kicad-plus mech check-models <基板> [--all] [--tol 0.5] [--center-tol 1.0] [--json]
      3D モデルの外形（置き方のあとの XY の箱）と中庭（F.CrtYd）の外形の、辺ごとのはみ出しと中心のずれ。
      ずれ・90° の回し忘れ・単位の誤りらしいものに印（あれば終了コード 1）。モデルの外形は KiCad と同じ置き方
      （拡大 → X・Y・Z の回転 → ずらす。VRML は 1 = 2.54 mm）のあとの稜線の点で測る（tools/stepgeo.py）。
      はみ出しは本物のことが多い: コネクタ・モジュールの口を基板の縁から出すなら意図どおり
  kicad-plus mech import <機構.json> [-o 出力.kicad_pcb] [--board 元の基板] [--keep-outline]
      機構の JSON（外形と穴の位置・径）から、基板の外形（Edge.Cuts）と取付穴を作る。
      --board を省くと新しい基板（-o を省くと <JSON の名前>.kicad_pcb）。--board があればその基板に足す
      （-o を省くと上書きし、前の版は .kicad-plus/backup/ に）。今の外形は消して置き換える（--keep-outline で残す）。
      同じ位置（0.01mm 以内）に穴があれば足さない

JSON の形・座標の決まりは docs/mech-bridge.md（mm、y は上向き、原点は基板の左下か補助原点）。
"""
import argparse
import fnmatch
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import k3d  # noqa: E402
import kwork  # noqa: E402
import oserr  # noqa: E402

SCHEMA = "kicad-plus/mech-bridge/1"
CONNECTOR_REF = re.compile(r"^(J|P|CN|CON|X)\d+", re.I)
MOUNT_REF = re.compile(r"^(H|MH)\d+$", re.I)


def mm(v):
    return round(pcbnew.ToMM(v), 4)


def iu(v):
    return pcbnew.FromMM(float(v))


class Frame:
    """KiCad の座標（mm、y 下向き）と機構の座標（mm、y 上向き、原点 ox, oy）の行き来"""

    def __init__(self, ox, oy):
        self.ox, self.oy = ox, oy

    def to_mech(self, x, y):
        return [round(x - self.ox, 4), round(self.oy - y, 4)]

    def to_kicad(self, x, y):
        return self.ox + x, self.oy - y


# ---------------------------------------------------------------- 書き出し
def outline_polys(board):
    ps = pcbnew.SHAPE_POLY_SET()
    try:
        ok = board.GetBoardPolygonOutlines(ps, False)
    except TypeError:
        ok = board.GetBoardPolygonOutlines(ps)
    return ps if ok and ps.OutlineCount() else None


def chain_pts(ch):
    return [(pcbnew.ToMM(ch.CPoint(i).x), pcbnew.ToMM(ch.CPoint(i).y)) for i in range(ch.PointCount())]


def edges(board, fr):
    """Edge.Cuts の線そのもの（線分・円弧・円・長方形。CAD で円弧を円弧のまま作り直すため）"""
    out = []
    P = lambda v: fr.to_mech(pcbnew.ToMM(v.x), pcbnew.ToMM(v.y))
    for d in board.GetDrawings():
        if d.GetLayer() != pcbnew.Edge_Cuts:
            continue
        sh = d.GetShape()
        if sh == pcbnew.SHAPE_T_SEGMENT:
            out.append({"type": "line", "start": P(d.GetStart()), "end": P(d.GetEnd())})
        elif sh == pcbnew.SHAPE_T_ARC:
            out.append({"type": "arc", "start": P(d.GetStart()), "mid": P(d.GetArcMid()), "end": P(d.GetEnd())})
        elif sh == pcbnew.SHAPE_T_CIRCLE:
            out.append({"type": "circle", "center": P(d.GetCenter()), "radius": mm(d.GetRadius())})
        elif sh == pcbnew.SHAPE_T_RECT:
            a, b = P(d.GetStart()), P(d.GetEnd())
            out.append({"type": "rect", "min": [min(a[0], b[0]), min(a[1], b[1])], "max": [max(a[0], b[0]), max(a[1], b[1])]})
        else:   # 多角形・曲線などは polygons を見る
            out.append({"type": "other", "shape": d.ShowShape() if hasattr(d, "ShowShape") else str(sh)})
    return out


def dumps(d):
    """JSON（数だけの配列は 1 行に。座標の点が 1 つで 4 行にならないように）"""
    text = json.dumps(d, ensure_ascii=False, indent=1)
    num = r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|null|true|false"
    return re.sub(r"\[\s*((?:%s)(?:,\s*(?:%s))*)\s*\]" % (num, num), lambda m: "[" + re.sub(r",\s*", ", ", m.group(1)) + "]", text)


def pick_origin(board, how):
    ds = board.GetDesignSettings()
    aux = ds.GetAuxOrigin()
    if how in ("auto", "aux") and (aux.x or aux.y):
        return "aux", mm(aux.x), mm(aux.y)
    if how == "aux":
        raise SystemExit("基板に補助原点（ドリル・配置の原点）が無い。--origin bbox を使うか、画面で補助原点を置く")
    bb = outline_bbox(board)
    if not bb:
        raise SystemExit("基板の外形（Edge.Cuts）が無い")
    return "bbox", bb[0], bb[3]


def outline_bbox(board):
    """外形の箱（線の太さを含まない。mm、KiCad の座標）→ (x0, y0, x1, y1) か None"""
    ps = outline_polys(board)
    if not ps:
        return None
    b = ps.BBox()
    return mm(b.GetLeft()), mm(b.GetTop()), mm(b.GetRight()), mm(b.GetBottom())


def is_mounting(fp):
    lib = str(fp.GetFPID().GetLibNickname())
    name = str(fp.GetFPID().GetLibItemName())
    if CONNECTOR_REF.match(fp.GetReference()):
        # DSUB の ..._MountingHolesOffset9.12mm のようなコネクタは名前に MountingHole を含むが、
        # 足の穴は取付穴ではない。取付穴かどうかはパッドごとに見る（mounting_pad）
        return False
    return "mountinghole" in (lib + name).lower() or (MOUNT_REF.match(fp.GetReference()) and all(p.GetDrillSize().x > 0 for p in fp.Pads()))


def mounting_pad(fp, pad):
    """コネクタの中の取付用の穴（番号が無いか 0 か MP、または名前に MountingHole があるコネクタの NPTH）"""
    if not CONNECTOR_REF.match(fp.GetReference()):
        return False
    num = str(pad.GetNumber()).strip().upper()
    if num in ("", "0", "MP"):
        return True
    name = (str(fp.GetFPID().GetLibNickname()) + str(fp.GetFPID().GetLibItemName())).lower()
    return "mountinghole" in name and pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH


def holes(board, fr, all_holes):
    out = []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            d = p.GetDrillSize()
            if d.x <= 0:
                continue
            npth = p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH
            mount = is_mounting(fp) or mounting_pad(fp, p)
            if not (mount or all_holes or (npth and not CONNECTOR_REF.match(fp.GetReference()))):
                continue
            pos = p.GetPosition()
            h = {"ref": fp.GetReference(), "pad": p.GetNumber(), "x": 0, "y": 0, "diameter": mm(min(d.x, d.y)),
                 "plated": not npth, "kind": "mounting" if mount else ("npth" if npth else "pin")}
            h["x"], h["y"] = fr.to_mech(pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y))
            if d.x != d.y:
                h["slot"] = [mm(d.x), mm(d.y)]
            if not npth:
                h["pad_diameter"] = mm(max(p.GetSize(pcbnew.F_Cu).x, p.GetSize(pcbnew.F_Cu).y)) \
                    if _size_takes_layer() else mm(max(p.GetSize().x, p.GetSize().y))
            out.append(h)
    # 外形の線で描いた丸い穴（Edge.Cuts の円）
    for d in board.GetDrawings():
        if d.GetLayer() == pcbnew.Edge_Cuts and d.GetShape() == pcbnew.SHAPE_T_CIRCLE:
            c = d.GetCenter()
            h = {"ref": None, "pad": None, "x": 0, "y": 0, "diameter": mm(2 * d.GetRadius()), "plated": False, "kind": "edge_cuts"}
            h["x"], h["y"] = fr.to_mech(pcbnew.ToMM(c.x), pcbnew.ToMM(c.y))
            out.append(h)
    return out


_SIZE_LAYER = None


def _size_takes_layer():
    global _SIZE_LAYER
    if _SIZE_LAYER is None:
        try:
            pcbnew.PAD(pcbnew.FOOTPRINT(None)).GetSize(pcbnew.F_Cu)
            _SIZE_LAYER = True
        except Exception:
            _SIZE_LAYER = False
    return _SIZE_LAYER


def model_files(fp, board_dir, info):
    """部品の 3D モデル（表示するもの）→ [(ファイル, offset, rotate, scale, 説明, 種類 model/vrml)]。
    割り当て表があればそれ。VRML（.wrl）は同じ名前の STEP（k3d.find_step）があればそれ（KiCad の差し替えと同じく
    拡大は 1）、無ければ VRML の座標"""
    out = []
    mp = info.get("mapped")
    if mp and mp["found"]:
        out.append((mp["path"], mp.get("offset") or [0, 0, 0], mp.get("rotate") or [0, 0, 0], mp.get("scale") or [1, 1, 1],
                    f"{os.path.basename(mp['path'])}（3dmodels.toml）", "model"))
        return out
    for m, mi in zip(fp.Models(), info.get("models") or []):
        if not m.m_Show or not mi.get("found") or mi["found"].startswith("kicad-embed://"):
            continue
        off = [m.m_Offset.x, m.m_Offset.y, m.m_Offset.z]
        rt = [m.m_Rotation.x, m.m_Rotation.y, m.m_Rotation.z]
        sc = [m.m_Scale.x, m.m_Scale.y, m.m_Scale.z]
        if mi.get("vrml") and mi.get("step"):
            out.append((mi["step"], off, rt, [1, 1, 1], f"{os.path.basename(mi['step'])}（{os.path.basename(mi['file'])} の代わり）", "model"))
        elif mi.get("vrml"):
            w = k3d.vrml_file(mi["file"], board_dir)
            if w:
                out.append((w, off, rt, sc, f"{os.path.basename(w)}（VRML の座標）", "vrml"))
        elif Path(mi["found"]).suffix.lower() in k3d.STEP_EXT:
            out.append((mi["found"], off, rt, sc, os.path.basename(mi["found"]), "model"))
    return out


def model_box(fp, board_dir, info):
    """部品の 3D モデルの箱（置き方のあと）→ (部品の座標の xy の角 4 つ（mm、y 下向き）, zmin, zmax, 説明, 種類) か None"""
    exts, src, kind = [], [], "model"
    for f, off, rt, sc, desc, k in model_files(fp, board_dir, info):
        e = k3d.model_extent(f, off, rt, sc)
        if e:
            exts.append(e)
            src.append(desc)
            if k == "vrml":
                kind = "vrml"
    if not exts:
        return None
    x0, y0 = min(e[0] for e in exts), min(e[1] for e in exts)
    x1, y1 = max(e[2] for e in exts), max(e[3] for e in exts)
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], min(e[4] for e in exts), max(e[5] for e in exts), "、".join(src), kind


def local_to_board(fp, pts):
    """部品の座標（表・回転 0、mm、y 下向き）→ 基板の座標（mm）"""
    pos = fp.GetPosition()
    a = math.radians(fp.GetOrientationDegrees())
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for lx, ly in pts:
        if fp.IsFlipped():
            ly = -ly
        x = lx * ca + ly * sa
        y = -lx * sa + ly * ca
        out.append((pcbnew.ToMM(pos.x) + x, pcbnew.ToMM(pos.y) + y))
    return out


def courtyard_box(fp):
    for layer in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
        cy = fp.GetCourtyard(layer)
        if cy.OutlineCount():
            b = cy.BBox()
            return [(mm(b.GetLeft()), mm(b.GetTop())), (mm(b.GetRight()), mm(b.GetBottom()))]
    b = fp.GetBoundingBox(False)
    return [(mm(b.GetLeft()), mm(b.GetTop())), (mm(b.GetRight()), mm(b.GetBottom()))]


# ---------------------------------------------------------------- コネクタの差し込み空間（おおよそ）
# 相手のハウジング・プラグを差した高さ（縦）か、本体の前へ出る長さ（横）と、電線の曲げの余裕（mm）。
# 数はデータシートの図から読んだもの（confirmed）と、確かめていない見積もり（unconfirmed）。どれも箱の設計の
# 目安で、実物・データシートで確かめること（docs/mech-bridge.md）。曲げの余裕は電線の太さの 5〜10 倍の見積もり
MATING = [
    # (フットプリントの名前に含む, 系列, 縦: 差した高さ, 横: 本体の前へ, 横の高さ, 曲げ, 出典, 確かめた)
    (("jst_xh",), "JST XH", 9.8, 2.8, 6.1, 10, "JST eXH.pdf（嵌合高さ 9.8、横形 S*B-XH-A は嵌合長 14.3・本体の前へ約 2.8）", True),
    (("jst_ph",), "JST PH", 8.0, 2.0, 4.8, 8, "JST ePH.pdf（嵌合高さ 8.0、横形 S*B-PH-K は本体の前へ約 2.0）", True),
    (("jst_eh",), "JST EH", 8.1, 3.6, 4.2, 10, "JST eEH.pdf（嵌合高さ 8.1、横形 S*B-EH は本体の前へ約 3.6）", True),
    (("jst_vh",), "JST VH", 16.5, 7.0, 10.5, 15, "JST eVH.pdf（嵌合高さ 16.5（参考値）。横形の本体の前へは嵌合長 20.5 からの見積もり）", False),
    (("pinheader", "pin_header"), "ピンヘッダ 2.54mm＋圧着ハウジング", 16.5, 14.0, 2.54, 10,
     "見積もり（2.54mm 用の圧着ハウジング 14mm を樹脂 2.5mm の上に。販売店の寸法）", False),
    (("usb_c", "usb-c", "usb_type_c"), "USB-C", 30.0, 30.0, 6.5, 10, "見積もり（プラグのモールド 15〜25mm＋ケーブルの根元）", False),
    (("usb_micro", "micro_usb", "usb_mini", "mini_usb"), "USB Micro/Mini-B", 25.0, 25.0, 6.0, 10, "見積もり（モールド 15〜20mm＋根元）", False),
    (("usb_a",), "USB-A", 35.0, 35.0, 8.0, 10, "見積もり（モールド 25〜35mm）", False),
    (("barrel", "dc_jack", "dcjack", "barreljack", "pj-002", "pj-102"), "DC ジャック 2.1/5.5", 35.0, 35.0, 11.0, 15,
     "見積もり（ストレートのプラグは本体が前へ 25〜35mm。L 字のプラグなら約 20mm）", False),
    (("terminalblock", "terminal_block", "screw_terminal", "mkds"), "端子台（ねじ）", 20.0, 15.0, 13.8, 5,
     "見積もり（Phoenix MKDS 1,5 は高さ 13.8・奥行 9.8。電線は基板と平行に前から。ねじ回しの空間は上に別に要る）", False),
]
HORIZONTAL_WORDS = ("horizontal", "right_angle", "rightangle", "angled", "_ra_", "sideentry", "side_entry")
SIDE_DEFAULT = ("USB-C", "USB Micro/Mini-B", "USB-A", "DC ジャック 2.1/5.5", "端子台（ねじ）")


def load_mech_toml(board_path):
    """基板の隣の mech.toml（[mating.ref]・[mating.footprint]）"""
    import tomllib
    p = Path(board_path).resolve().parent / "mech.toml"
    if not p.is_file():
        return {}
    try:
        return tomllib.loads(p.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise SystemExit(f"{p}: 読めない（{e}）")


def parse_mating(v):
    """欄・mech.toml の値 → {"length": 高さか前への長さ, "bend": 曲げ, "direction": 向き（任意）} か "none"。
    "14+8"（長さ＋曲げ）・"14"・"none"・{ length|height = 14, bend = 8, direction = "+y" }"""
    if isinstance(v, dict):
        try:
            return {"length": float(v.get("length", v.get("height"))), "bend": float(v.get("bend", 0)),
                    "direction": v.get("direction")}
        except (TypeError, ValueError):
            return None
    t = str(v).strip().lower().replace("mm", "").replace(" ", "")
    if t in ("none", "0", "なし", "-"):
        return "none"
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(?:\+(\d+(?:\.\d+)?))?", t)
    if not m:
        return None
    return {"length": float(m.group(1)), "bend": float(m.group(2) or 0), "direction": None}


def mating_direction(fp, horizontal):
    """差し込む向き（機構の座標: +z は上、+y は機構の上 = KiCad の画面の上）。横形はパッドの中心から
    中庭の外形のいちばん遠い辺の向き（本体はパッドより前へ出ている）"""
    if not horizontal:
        return "-z" if fp.IsFlipped() else "+z"
    (x0, y0), (x1, y1) = courtyard_box(fp)
    pads = [p.GetPosition() for p in fp.Pads()]
    if not pads:
        return None
    cx = sum(pcbnew.ToMM(p.x) for p in pads) / len(pads)
    cy = sum(pcbnew.ToMM(p.y) for p in pads) / len(pads)
    d = {"-x": cx - x0, "+x": x1 - cx, "+y": cy - y0, "-y": y1 - cy}   # KiCad の y は下向き
    return max(d, key=d.get)


def mating_space(fp, row, fr, thickness, mech_cfg):
    """コネクタの差し込み空間 → dict か None（系列が分からない）"""
    name = fp.GetFPIDAsString()
    low = name.lower()
    fam = next((m for m in MATING if any(k in low for k in m[0])), None)
    over, src = None, None
    fv = k3d.field(fp, "MatingSpace")
    if fv:
        over, src = parse_mating(fv), "field MatingSpace"
    if over is None:
        cfg = (mech_cfg.get("mating") or {})
        ref = fp.GetReference()
        if ref in (cfg.get("ref") or {}):
            over, src = parse_mating(cfg["ref"][ref]), "mech.toml [mating.ref]"
        else:
            for pat, v in (cfg.get("footprint") or {}).items():
                if fnmatch.fnmatchcase(name, pat) or fnmatch.fnmatchcase(name.split(":")[-1], pat):
                    over, src = parse_mating(v), f"mech.toml [mating.footprint] {pat}"
                    break
    if over == "none":
        return {"none": True, "source": src}
    if over is None and not fam:
        return None
    horizontal = any(w in low for w in HORIZONTAL_WORDS) or (fam and fam[1] in SIDE_DEFAULT and "vertical" not in low)
    direction = (over or {}).get("direction") or mating_direction(fp, horizontal)
    if direction in ("+z", "-z") and horizontal:
        horizontal = False
    if direction not in ("+x", "-x", "+y", "-y", "+z", "-z"):
        return None
    if over:
        length, bend, ref_txt, confirmed = over["length"], over["bend"], None, None
    else:
        length, bend, ref_txt, confirmed = (fam[3] if direction[1] != "z" else fam[2]), fam[5], fam[6], fam[7]
        src = "table"
    x0, y0, x1, y1 = row["bbox"]
    out = {"family": fam[1] if fam else None, "direction": direction, "length": length, "bend": bend,
           "source": src, "reference": ref_txt, "confirmed": confirmed, "approximate": True}
    if direction == "+z":
        out["bbox"], out["z"] = [x0, y0, x1, y1], [thickness, round(thickness + length + bend, 3)]
    elif direction == "-z":
        out["bbox"], out["z"] = [x0, y0, x1, y1], [round(-(length + bend), 3), 0.0]
    else:
        L = length + bend
        bb = {"+x": [x1, y0, x1 + L, y1], "-x": [x0 - L, y0, x0, y1], "+y": [x0, y1, x1, y1 + L], "-y": [x0, y0 - L, x1, y0]}[direction]
        out["bbox"] = [round(v, 4) for v in bb]
        zz = row.get("z")
        h = (zz[1] - zz[0]) if zz else (fam[4] if fam else 5.0)
        out["z"] = [round(-h, 3), 0.0] if fp.IsFlipped() else [thickness, round(thickness + h, 3)]
    return out


def components(board, fr, thickness, board_dir, mapping, min_height, default_height=None, mech_cfg=None):
    rows = {r["ref"]: r for r in k3d.scan(board, board_dir, mapping)}
    tall, conns, unknown, nobody = [], [], [], []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        info = rows.get(ref) or {}
        is_conn = bool(CONNECTOR_REF.match(ref) or "connector" in fp.GetFPIDAsString().lower())
        if is_mounting(fp) or info.get("status") in ("skip", "nobody") and not is_conn:
            if info.get("status") == "nobody" or is_mounting(fp):
                nobody.append({"ref": ref, "kind": info.get("nobody") or "mounting_hole"})
            continue
        pts = list(courtyard_box(fp))
        height, hsrc, hfrom = None, None, None
        hf = k3d.field(fp, "Height")
        if hf:
            try:
                height, hsrc, hfrom = float(re.sub(r"\s*mm\s*$", "", hf)), "field Height", "field"
            except ValueError:
                pass
        mb = model_box(fp, board_dir, info) if info else None
        if mb:
            xy, z0, z1, src, kind = mb
            pts += local_to_board(fp, xy)
            if height is None and z1 > 0:
                height, hsrc, hfrom = round(z1, 3), f"3D model {src}", kind
        if height is None and default_height and info.get("status") in ("missing", "none"):
            height, hsrc, hfrom = default_height, f"default {default_height:g} mm (--height, placeholder box)", "default"
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        bottom = fp.IsFlipped()
        x0, y1 = fr.to_mech(min(xs), min(ys))
        x1, y0 = fr.to_mech(max(xs), max(ys))
        pos = fp.GetPosition()
        row = {"ref": ref, "value": fp.GetValue(), "footprint": fp.GetFPIDAsString(),
               "side": "bottom" if bottom else "top", "rotation": round(fp.GetOrientationDegrees(), 3),
               "x": 0, "y": 0, "bbox": [x0, y0, x1, y1], "height": height, "height_source": hsrc, "height_from": hfrom}
        row["x"], row["y"] = fr.to_mech(pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y))
        if height is not None:
            row["z"] = [round(-height, 3), 0.0] if bottom else [thickness, round(thickness + height, 3)]
        if is_conn:
            ms = mating_space(fp, row, fr, thickness, mech_cfg or {})
            if ms and ms.get("none"):
                row["mating_space"] = None
            else:
                row["mating_space"] = ms
            conns.append(row)
        if height is None:
            if info.get("status") not in ("skip", None):
                unknown.append(ref)
        elif height >= min_height and not is_conn:
            tall.append(row)
    return tall, conns, unknown, nobody


# ---------------------------------------------------------------- 3D モデルの置き方の確かめ
def check_models(a):
    """部品ごとに、3D モデルの外形（XY の箱、置き方のあと）が中庭（F.CrtYd、無ければ F.Fab）の外形から辺ごとに
    何 mm はみ出しているか。ずれ・回し忘れ・単位の誤りらしいものに印"""
    board_path = Path(a.board)
    if not board_path.is_file():
        print(f"基板がない: {board_path}", file=sys.stderr)
        return 2
    try:
        mapping = k3d.load_map(board_path, a.models_map)
    except k3d.MapError as e:
        print(e, file=sys.stderr)
        return 2
    board = kwork.open_board(str(board_path))
    k3d.load_embedded(str(board_path))
    bdir = board_path.resolve().parent
    rows = {r["ref"]: r for r in k3d.scan(board, bdir, mapping)}
    out, flagged = [], 0
    for fp in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        info = rows.get(fp.GetReference()) or {}
        mb = model_box(fp, bdir, info) if info else None
        if not mb:
            continue
        ref_name = "F.CrtYd"
        pts = k3d.local_pts(fp, (pcbnew.F_CrtYd, pcbnew.B_CrtYd))
        if len(pts) < 2:
            ref_name, pts = "F.Fab", k3d.local_pts(fp, (pcbnew.F_Fab, pcbnew.B_Fab))
        if len(pts) < 2:
            continue
        cx0, cy0 = min(p[0] for p in pts), min(p[1] for p in pts)
        cx1, cy1 = max(p[0] for p in pts), max(p[1] for p in pts)
        xy = mb[0]
        mx0, my0 = min(p[0] for p in xy), min(p[1] for p in xy)
        mx1, my1 = max(p[0] for p in xy), max(p[1] for p in xy)
        # はみ出し（正 = 外形の外へ出ている、負 = 内側）。上・下は基板の画面の上・下（フットプリントの向き 0）
        side = {"left": round(cx0 - mx0, 3), "right": round(mx1 - cx1, 3), "top": round(cy0 - my0, 3), "bottom": round(my1 - cy1, 3)}
        centre = [round((mx0 + mx1 - cx0 - cx1) / 2, 3), round((my0 + my1 - cy0 - cy1) / 2, 3)]
        mw, mh, cw, ch = mx1 - mx0, my1 - my0, cx1 - cx0, cy1 - cy0
        flags = []
        if max(side.values()) > a.tol:
            flags.append("outside")
        if math.hypot(*centre) > a.center_tol:
            flags.append("offset")
        # 90° の回し忘れ: 外形もモデルも細長く、縦横を入れ替えたほうがずっと合う。どちらかの幅がほぼ 0（線・面だけの
        # モデル）なら縦横の比べ方は当てにならないので見ない
        thin = min(mw, mh) < 0.05 * max(mw, mh, 1e-9) or min(cw, ch) < 0.05 * max(cw, ch, 1e-9)
        if not thin and abs(cw - ch) > 0.2 * max(cw, ch) and abs(mw - mh) > 0.2 * max(mw, mh) and \
                abs(mw - ch) + abs(mh - cw) < 0.5 * (abs(mw - cw) + abs(mh - ch)):
            flags.append("rotated")
        # 桁違い（inch と mm の 25.4 倍、m と mm の 1000 倍など）: 対角の長さの比で（面積だと線のモデルが 0 になる）
        md, cd = math.hypot(mw, mh), math.hypot(cw, ch)
        if cd > 0 and (md < cd / 5 or md > cd * 5):
            flags.append("scale")
        flagged += bool(flags)
        mp = info.get("mapped") if info.get("mapped") and info["mapped"]["found"] else None
        out.append({"ref": fp.GetReference(), "footprint": fp.GetFPIDAsString(), "model": mb[3],
                    "from_map": bool(mp), "against": ref_name, "overhang": side, "centre_offset": centre,
                    "model_size": [round(mw, 3), round(mh, 3)], "outline_size": [round(cw, 3), round(ch, 3)], "flags": flags})
    if a.json:
        print(json.dumps({"tolerance": a.tol, "centre_tolerance": a.center_tol, "parts": out,
                          "flagged": [r["ref"] for r in out if r["flags"]]}, ensure_ascii=False, indent=1))
    else:
        print(f"3D モデルの置き方: {len(out)} 個を中庭の外形と比べた（はみ出し mm: + は外へ、- は内側。"
              f"印は はみ出し > {a.tol:g}、中心のずれ > {a.center_tol:g}、回し忘れ・単位らしいもの）")
        words = {"outside": "はみ出し（コネクタ・モジュールの口を縁の外へ出すなら意図どおりかも）", "offset": "中心がずれている",
                 "rotated": "90° 回っているらしい", "scale": "大きさが桁違い（単位・拡大）"}
        for r in out:
            if not r["flags"] and not a.all:
                continue
            o = r["overhang"]
            print(f"  {'!' if r['flags'] else ' '} {r['ref']:8s} 左 {o['left']:+.2f} 右 {o['right']:+.2f} 上 {o['top']:+.2f} 下 {o['bottom']:+.2f}"
                  f"  中心のずれ ({r['centre_offset'][0]:+.2f}, {r['centre_offset'][1]:+.2f})"
                  f"  モデル {r['model_size'][0]:g}×{r['model_size'][1]:g} / {r['against']} {r['outline_size'][0]:g}×{r['outline_size'][1]:g}"
                  + (f"  ← {'・'.join(words[f] for f in r['flags'])}" if r["flags"] else "") + f"  {r['model']}")
        if not flagged:
            print("  印の付いた部品は無い" + ("" if a.all else "（全部の数は --all）"))
        else:
            print("  （割り当て表の offset・rotate の決まりは docs/guide.md の「3dmodels.toml の offset・rotate」）")
    return 1 if flagged else 0


def cmd_export(a):
    board_path = Path(a.board)
    if not board_path.is_file():
        print(f"基板がない: {board_path}", file=sys.stderr)
        return 2
    try:
        mapping = k3d.load_map(board_path, a.models_map)
    except k3d.MapError as e:
        print(e, file=sys.stderr)
        return 2
    board = kwork.open_board(str(board_path))
    k3d.load_embedded(str(board_path))
    how, ox, oy = pick_origin(board, a.origin)
    fr = Frame(ox, oy)
    thickness = mm(board.GetDesignSettings().GetBoardThickness())
    ps = outline_polys(board)
    polys = []
    if ps:
        for i in range(ps.OutlineCount()):
            polys.append({"outer": [fr.to_mech(x, y) for x, y in chain_pts(ps.Outline(i))],
                          "holes": [[fr.to_mech(x, y) for x, y in chain_pts(ps.Hole(i, j))] for j in range(ps.HoleCount(i))]})
    allx = [p[0] for pg in polys for p in pg["outer"]]
    ally = [p[1] for pg in polys for p in pg["outer"]]
    tall, conns, unknown, nobody = components(board, fr, thickness, board_path.resolve().parent, mapping, a.min_height,
                                              a.height if a.placeholder_boxes else None, load_mech_toml(board_path))
    d = {"schema": SCHEMA, "units": "mm", "source": board_path.name,
         "origin": {"kind": how, "kicad": [ox, oy]},
         "board": {"thickness": thickness, "bbox": [min(allx), min(ally), max(allx), max(ally)] if allx else None},
         "outline": {"polygons": polys, "edges": edges(board, fr)},
         "holes": holes(board, fr, a.all_holes),
         "tall_components": tall, "min_height": a.min_height,
         "connectors": conns,
         "mating_space_note": "approximate: plug/housing mated height or length plus a cable bend allowance; "
                              "check against the datasheet and the real cable (docs/mech-bridge.md)",
         "unknown_height": unknown,
         "no_body": nobody}
    out = Path(a.output) if a.output else board_path.with_name(board_path.stem + ".mech.json")
    if a.step is not None:
        step = Path(a.step) if a.step else board_path.with_suffix(".step")
        cmd = [sys.executable, str(HERE / "krender.py"), "step", str(board_path), str(step), "--user-origin", f"{ox}x{oy}mm", "-f"]
        if a.placeholder_boxes:
            cmd += ["--placeholder-boxes", "--height", str(a.height)]
        if a.models_map:
            cmd += ["--models-map", a.models_map]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0 or not step.exists():
            print(f"STEP を書けなかった: {(r.stdout + r.stderr).strip()[-600:]}", file=sys.stderr)
            return 1
        d["step"] = {"file": os.path.relpath(step, out.resolve().parent), "origin": "same", "z0": "board bottom"}
    out.write_text(dumps(d) + "\n", encoding="utf-8")
    if a.json:
        print(dumps(d))
        return 0
    bb = d["board"]["bbox"]
    print(f"外形: {len(polys)} 枚" + (f"、{bb[2] - bb[0]:.2f} × {bb[3] - bb[1]:.2f} mm" if bb else "（無い）")
          + f"、厚さ {thickness} mm（原点: {'補助原点' if how == 'aux' else '外形の左下'} = KiCad の ({ox}, {oy})）")
    mh = [h for h in d["holes"] if h["kind"] in ("mounting", "edge_cuts", "npth")]
    print(f"穴: {len(d['holes'])} 個" + (": " + "、".join(f"{h['ref'] or '外形'} φ{h['diameter']}{'（めっき）' if h['plated'] else ''} ({h['x']}, {h['y']})" for h in mh[:8]) if mh else ""))
    print(f"背の高い部品（{a.min_height} mm 以上）: {len(tall)} 個" + (": " + "、".join(f"{c['ref']} {c['height']}mm" for c in tall[:10]) if tall else ""))
    print(f"コネクタ: {len(conns)} 個" + (": " + "、".join(f"{c['ref']} ({c['x']}, {c['y']}) {c['side']}" for c in conns[:10]) if conns else ""))
    for c in conns:
        ms = c.get("mating_space")
        if ms:
            print(f"  差し込み空間 {c['ref']:6s} {ms['family'] or '指定'} {ms['direction']} へ {ms['length']:g}＋曲げ {ms['bend']:g} mm"
                  f"（{'表・' + ('データシート' if ms['confirmed'] else '見積もり') if ms['source'] == 'table' else ms['source']}。おおよそ）")
    nm = [c["ref"] for c in conns if c.get("mating_space") is None]
    if nm:
        print(f"  差し込み空間なし（系列が表に無い・none の指定）: {' '.join(nm)}（欄 MatingSpace = \"長さ+曲げ\" か mech.toml で指定できる）")
    hs = {}
    for c in tall + conns:
        if c.get("height_from"):
            hs.setdefault(c["height_from"], []).append(c["ref"])
    if hs:
        names = {"field": "欄 Height", "model": "3D モデル（STEP）", "vrml": "3D モデル（VRML の座標）", "default": "既定の高さ（--height）"}
        print("  高さの出どころ: " + "、".join(f"{names[k]} {len(v)}" for k, v in hs.items()))
    if nobody:
        print(f"  胴体の無い部品（高さを求めない）: " + "、".join(f"{x['ref']} {k3d.NOBODY_LABEL.get(x['kind'], x['kind'])}" for x in nobody))
    if unknown:
        print(f"  高さが分からない部品 {len(unknown)} 個（3D モデル・欄 Height が無い。--placeholder-boxes で既定の高さ）: " + " ".join(unknown[:12]) + (" …" if len(unknown) > 12 else ""))
    if "step" in d:
        print(f"STEP: {d['step']['file']}（JSON と同じ原点）")
    print(f"→ {out}")
    return 0


# ---------------------------------------------------------------- 読み込み
def load_mech(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"機構の JSON を読めない: {path}（{oserr.why(e) if isinstance(e, OSError) else f'JSON の書き方の誤り: {e}'}）", file=sys.stderr)
        raise SystemExit(2)
    if not isinstance(d, dict) or not isinstance(d.get("holes") or [], list) or not isinstance(d.get("outline") or {}, dict):
        raise SystemExit(f"機構の JSON の形が違う: {path}（outline は {{...}}、holes は [...]。docs/mech-bridge.md）")
    if d.get("units", "mm") != "mm":
        raise SystemExit(f"units は mm だけ（{d.get('units')}）")
    for i, h in enumerate(d.get("holes") or []):
        if not isinstance(h, dict) or not all(isinstance(h.get(k), (int, float)) for k in ("x", "y", "diameter")):
            raise SystemExit(f"holes[{i}] に x・y・diameter（数）が要る")
        if h["diameter"] <= 0:
            raise SystemExit(f"holes[{i}] の diameter は正の数（{h['diameter']}）")
    return d


def mech_polys(d):
    """JSON の外形 → [{"outer": [[x,y]...], "holes": [...]}]（機構の座標）"""
    o = d.get("outline") or {}
    if "rect" in o:
        r = o["rect"]
        x, y, w, h = (float(r.get(k, 0)) for k in ("x", "y", "width", "height"))
        if w <= 0 or h <= 0:
            raise SystemExit("outline.rect の width・height は正の数")
        return [{"outer": [[x, y], [x + w, y], [x + w, y + h], [x, y + h]], "holes": [], "radius": float(r.get("corner_radius", 0))}]
    return [{"outer": p["outer"], "holes": p.get("holes", []), "radius": 0} for p in o.get("polygons", [])]


def add_segment(board, a, b):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetLayer(pcbnew.Edge_Cuts)
    s.SetStart(pcbnew.VECTOR2I(iu(a[0]), iu(a[1])))
    s.SetEnd(pcbnew.VECTOR2I(iu(b[0]), iu(b[1])))
    s.SetWidth(iu(0.05))
    board.Add(s)


def add_arc(board, c, r, a0, a1):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_ARC)
    s.SetLayer(pcbnew.Edge_Cuts)
    am = (a0 + a1) / 2
    pt = lambda a: pcbnew.VECTOR2I(iu(c[0] + r * math.cos(a)), iu(c[1] + r * math.sin(a)))
    s.SetArcGeometry(pt(a0), pt(am), pt(a1))
    s.SetWidth(iu(0.05))
    board.Add(s)


def draw_outline(board, fr, polys):
    n = 0
    for pg in polys:
        rings = [pg["outer"]] + list(pg["holes"])
        for ri, ring in enumerate(rings):
            pts = [fr.to_kicad(float(x), float(y)) for x, y in ring]
            if len(pts) > 1 and math.dist(pts[0], pts[-1]) < 1e-6:
                pts = pts[:-1]
            r = pg.get("radius", 0) if ri == 0 else 0
            if r > 0 and len(pts) == 4:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
                r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
                for a, b in (((x0 + r, y0), (x1 - r, y0)), ((x1, y0 + r), (x1, y1 - r)),
                             ((x1 - r, y1), (x0 + r, y1)), ((x0, y1 - r), (x0, y0 + r))):
                    add_segment(board, a, b)
                for (cx, cy), a0 in (((x1 - r, y0 + r), -math.pi / 2), ((x1 - r, y1 - r), 0),
                                     ((x0 + r, y1 - r), math.pi / 2), ((x0 + r, y0 + r), math.pi)):
                    add_arc(board, (cx, cy), r, a0, a0 + math.pi / 2)
                n += 8
                continue
            for i in range(len(pts)):
                add_segment(board, pts[i], pts[(i + 1) % len(pts)])
                n += 1
    return n


def hole_footprint(board, ref, d, plated, pad_d):
    fp = pcbnew.FOOTPRINT(board)
    name = f"MountingHole_{d:g}mm" + ("_Pad" if plated else "")
    fp.SetFPID(pcbnew.LIB_ID("kicad-plus", name))
    fp.SetReference(ref)
    fp.SetValue(name)
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    try:
        fp.SetAttributes(pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_EXCLUDE_FROM_BOM)
    except AttributeError:
        pass
    pad = pcbnew.PAD(fp)
    pad.SetNumber("1" if plated else "")
    size = pad_d if plated else d
    try:
        pad.SetShape(pcbnew.F_Cu, pcbnew.PAD_SHAPE_CIRCLE)
        pad.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I(iu(size), iu(size)))
    except TypeError:
        pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
        pad.SetSize(pcbnew.VECTOR2I(iu(size), iu(size)))
    pad.SetDrillSize(pcbnew.VECTOR2I(iu(d), iu(d)))
    if plated:
        pad.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
        pad.SetLayerSet(pcbnew.PAD.PTHMask())
    else:
        pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
        pad.SetLayerSet(pcbnew.PAD.UnplatedHoleMask())
    fp.Add(pad)
    for layer, rad in ((pcbnew.F_CrtYd, size / 2 + 0.25), (pcbnew.F_Fab, d / 2)):
        c = pcbnew.PCB_SHAPE(fp)
        c.SetShape(pcbnew.SHAPE_T_CIRCLE)
        c.SetLayer(layer)
        c.SetStart(pcbnew.VECTOR2I(0, 0))
        c.SetEnd(pcbnew.VECTOR2I(iu(rad), 0))
        c.SetWidth(iu(0.05 if layer == pcbnew.F_CrtYd else 0.1))
        fp.Add(c)
    return fp


def cmd_import(a):
    d = load_mech(a.json_file)
    polys = mech_polys(d)
    hs = d.get("holes") or []
    if not polys and not hs:
        if d.get("outline"):
            raise SystemExit(f"outline の形が違う: {'・'.join(map(str, d['outline']))} は知らない。outline は "
                             '{"rect": {"x": 0, "y": 0, "width": 60, "height": 45, "corner_radius": 2}} か '
                             '{"polygons": [{"outer": [[x, y], …], "holes": []}]}（docs/mech-bridge.md）')
        raise SystemExit("JSON に outline も holes も無い")
    if a.board:
        src = Path(a.board)
        if not src.is_file():
            print(f"基板がない: {src}", file=sys.stderr)
            return 2
        board = kwork.open_board(str(src))
        inplace = kwork.in_place(src, a.output)
        out = src if inplace else Path(a.output)
    else:
        inplace = False
        out = Path(a.output) if a.output else \
            Path(a.json_file).with_name(re.sub(r"(\.mech)?\.json$", "", Path(a.json_file).name, flags=re.I) + ".kicad_pcb")
        if out.exists():
            print(f"出力が既にある: {out}（足すなら --board {out}）", file=sys.stderr)
            return 2
        board = pcbnew.NewBoard(str(out)) if hasattr(pcbnew, "NewBoard") else pcbnew.BOARD()
    # 原点: JSON の origin.kicad → 基板の補助原点 → 今の外形の左下（mech export の bbox と同じ）
    #       → 新しい外形がページの (100, 100) から始まる所
    o = (d.get("origin") or {}).get("kicad")
    aux = board.GetDesignSettings().GetAuxOrigin()
    ebb = outline_bbox(board) if a.board else None
    if o:
        ox, oy = float(o[0]), float(o[1])
    elif aux.x or aux.y:
        ox, oy = mm(aux.x), mm(aux.y)
    elif ebb:
        ox, oy = ebb[0], ebb[3]
    else:
        ys = [p[1] for pg in polys for p in pg["outer"]] + [h["y"] for h in hs]
        xs = [p[0] for pg in polys for p in pg["outer"]] + [h["x"] for h in hs]
        ox, oy = 100 - min(xs), 100 + max(ys)
    fr = Frame(ox, oy)
    board.GetDesignSettings().SetAuxOrigin(pcbnew.VECTOR2I(iu(ox), iu(oy)))
    removed = 0
    if polys and not a.keep_outline:
        for dr in list(board.GetDrawings()):
            if dr.GetLayer() == pcbnew.Edge_Cuts:
                board.Remove(dr)
                removed += 1
    edges = draw_outline(board, fr, polys) if polys else 0
    existing = [(pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y))
                for fp in board.GetFootprints() for p in fp.Pads() if p.GetDrillSize().x > 0]
    used = {fp.GetReference() for fp in board.GetFootprints()}
    added, skipped = [], []
    n = 1
    for h in hs:
        kx, ky = fr.to_kicad(float(h["x"]), float(h["y"]))
        if any(math.dist((kx, ky), e) < 0.01 for e in existing):
            skipped.append(h)
            continue
        ref = h.get("ref")
        if not ref or ref in used:
            while f"H{n}" in used:
                n += 1
            ref = f"H{n}"
        used.add(ref)
        dia = float(h["diameter"])
        plated = bool(h.get("plated", False))
        fp = hole_footprint(board, ref, dia, plated, float(h.get("pad_diameter") or dia * 2))
        fp.SetPosition(pcbnew.VECTOR2I(iu(kx), iu(ky)))
        board.Add(fp)
        existing.append((kx, ky))
        added.append({"ref": ref, "x": h["x"], "y": h["y"], "diameter": dia, "plated": plated})
    saved = kwork.backup(src, "mech-import") if a.board and inplace else None
    kwork.write_board(str(out), board)
    res = {"output": str(out), "origin_kicad": [ox, oy], "edges": edges, "edges_removed": removed,
           "holes_added": added, "holes_skipped": len(skipped), "backup": str(saved) if saved else None}
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(f"外形の線 {edges} 本" + (f"（前の外形 {removed} 本を消した）" if removed else "")
              + f"、取付穴 {len(added)} 個を足した" + (f"（同じ位置に既にある {len(skipped)} 個は足さない）" if skipped else ""))
        for h in added:
            print(f"  {h['ref']}: φ{h['diameter']}{'（めっき）' if h['plated'] else ''} ({h['x']}, {h['y']})")
        print(f"→ {out}（原点 = KiCad の ({ox}, {oy})。補助原点に置いたので mech export で同じ座標に戻る）" + kwork.note(out, saved))
    return 0


def main():
    ap = argparse.ArgumentParser(prog="kicad-plus mech", description=__doc__.split("\n")[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n", 2)[2])
    sp = ap.add_subparsers(dest="cmd", required=True)
    e = sp.add_parser("export", help="基板の外形・穴・背の高い部品・コネクタを JSON に")
    e.add_argument("board")
    e.add_argument("-o", "--output", help="JSON（既定 <基板名>.mech.json）")
    e.add_argument("--step", nargs="?", const="", help="同じ原点の STEP も書く（既定 <基板名>.step）")
    e.add_argument("--placeholder-boxes", action="store_true", help="STEP で 3D モデルの無い部品を箱に")
    e.add_argument("--models-map", help="3D モデルの割り当て表（既定は基板の隣の 3dmodels.toml）")
    e.add_argument("--min-height", type=float, default=3.0, help="「背の高い部品」の高さ mm（既定 3）")
    e.add_argument("--height", type=float, default=5.0,
                   help="--placeholder-boxes のとき、高さの分からない部品（モデル・欄 Height が無い）の高さ mm（既定 5）")
    e.add_argument("--origin", choices=["auto", "aux", "bbox"], default="auto",
                   help="原点: aux = 補助原点、bbox = 外形の左下、auto = 補助原点があればそれ（既定）")
    e.add_argument("--all-holes", action="store_true", help="部品の足の穴も全部入れる（既定は取付穴とめっき無しの穴）")
    e.add_argument("--json", action="store_true", help="書いた JSON を標準出力にも")
    i = sp.add_parser("import", help="機構の JSON から外形と取付穴を作る")
    i.add_argument("json_file")
    i.add_argument("-o", "--output")
    i.add_argument("--board", help="足す先の基板（省くと新しい基板）")
    i.add_argument("--keep-outline", action="store_true", help="今の外形を消さない")
    i.add_argument("--json", action="store_true")
    c = sp.add_parser("check-models", help="3D モデルの外形と中庭の外形のずれ（割り当て表の offset・rotate の確かめ）")
    c.add_argument("board")
    c.add_argument("--models-map", help="3D モデルの割り当て表（既定は基板の隣の 3dmodels.toml）")
    c.add_argument("--tol", type=float, default=0.5, help="辺ごとのはみ出しの許し mm（既定 0.5）")
    c.add_argument("--center-tol", type=float, default=1.0, help="中心のずれの許し mm（既定 1.0）")
    c.add_argument("--all", action="store_true", help="印の無い部品も出す")
    c.add_argument("--json", action="store_true")
    a = ap.parse_args()
    return {"export": cmd_export, "import": cmd_import, "check-models": check_models}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
