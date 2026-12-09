#!/usr/bin/env python3
"""
kmech: 機構（箱・FreeCAD）との受け渡し（kicad-plus mech。2026-12-09）

  kicad-plus mech export <基板> [-o 基板.mech.json] [--step [基板.step]] [--placeholder-boxes]
                         [--min-height 3] [--origin auto|aux|bbox] [--all-holes]
      基板の外形・取付穴（位置・径・めっき）・背の高い部品（外形の箱と高さ）・コネクタの位置を JSON に。
      --step で同じ原点の STEP も書く（箱との干渉の確認用。--placeholder-boxes で 3D モデルの無い部品を箱に）
  kicad-plus mech import <機構.json> [-o 出力.kicad_pcb] [--board 元の基板] [--keep-outline]
      機構の JSON（外形と穴の位置・径）から、基板の外形（Edge.Cuts）と取付穴を作る。
      --board を省くと新しい基板（-o を省くと <JSON の名前>.kicad_pcb）。--board があればその基板に足す
      （-o を省くと上書きし、前の版は .kicad-plus/backup/ に）。今の外形は消して置き換える（--keep-outline で残す）。
      同じ位置（0.01mm 以内）に穴があれば足さない

JSON の形・座標の決まりは docs/mech-bridge.md（mm、y は上向き、原点は基板の左下か補助原点）。
"""
import argparse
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


_STEP_CACHE = {}


def step_points(path):
    """STEP の CARTESIAN_POINT 全部（mm）。モデルの外形の箱を出すため（曲面の制御点も入るので少し大きめになりうる）"""
    if path in _STEP_CACHE:
        return _STEP_CACHE[path]
    pts = []
    try:
        text = Path(path).read_text(errors="replace")
    except OSError:
        return None
    unit = 25.4 if re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", text, re.I) else 1.0
    for m in re.finditer(r"CARTESIAN_POINT\s*\(\s*'[^']*'\s*,\s*\(\s*([-\d.Ee+]+)\s*,\s*([-\d.Ee+]+)\s*,\s*([-\d.Ee+]+)\s*\)", text):
        pts.append(tuple(float(v) * unit for v in m.groups()))
    _STEP_CACHE[path] = pts or None
    return _STEP_CACHE[path]


def rot(p, rx, ry, rz):
    x, y, z = p
    for ang, ax in ((rx, "x"), (ry, "y"), (rz, "z")):
        if not ang:
            continue
        c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        if ax == "x":
            y, z = y * c - z * s, y * s + z * c
        elif ax == "y":
            x, z = x * c + z * s, -x * s + z * c
        else:
            x, y = x * c - y * s, x * s + y * c
    return x, y, z


def model_box(fp, board_dir, mapping, info):
    """部品の 3D モデル（STEP）の箱 → (部品の座標の xy の角 4 つ（mm、y 下向き）, zmin, zmax, 出どころ) か None"""
    files = []
    if info.get("mapped") and info["mapped"]["found"]:
        mp = info["mapped"]
        files.append((mp["path"], mp.get("offset") or [0, 0, 0], mp.get("rotate") or [0, 0, 0], mp.get("scale") or [1, 1, 1]))
    else:
        for m in fp.Models():
            if not m.m_Show:
                continue
            found = k3d.resolve(m.m_Filename, board_dir)
            if not found or found.startswith("kicad-embed://"):
                continue
            if Path(found).suffix.lower() not in k3d.STEP_EXT:
                continue
            files.append((found, [m.m_Offset.x, m.m_Offset.y, m.m_Offset.z], [m.m_Rotation.x, m.m_Rotation.y, m.m_Rotation.z],
                          [m.m_Scale.x, m.m_Scale.y, m.m_Scale.z]))
    allp = []
    src = None
    for f, off, r, sc in files:
        pts = step_points(f)
        if not pts:
            continue
        src = os.path.basename(f)
        xs, ys, zs = [p[0] for p in pts], [p[1] for p in pts], [p[2] for p in pts]
        corners = [(x * sc[0], y * sc[1], z * sc[2]) for x in (min(xs), max(xs)) for y in (min(ys), max(ys)) for z in (min(zs), max(zs))]
        # KiCad はモデルを 拡大 → 回転 → ずらす の順に当てる（回転の向きは KiCad の 3D の決まりに合わせて逆）
        for c in corners:
            x, y, z = rot(c, -r[0], -r[1], -r[2])
            allp.append((x + off[0], y + off[1], z + off[2]))
    if not allp:
        return None
    zs = [p[2] for p in allp]
    xy = [(p[0], -p[1]) for p in allp]     # モデルの y は上向き、部品の座標は下向き
    return xy, min(zs), max(zs), src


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


def components(board, fr, thickness, board_dir, mapping, min_height):
    rows = {r["ref"]: r for r in k3d.scan(board, board_dir, mapping)}
    tall, conns, unknown = [], [], []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        info = rows.get(ref) or {}
        if is_mounting(fp) or info.get("status") == "skip" and not CONNECTOR_REF.match(ref):
            continue
        pts = list(courtyard_box(fp))
        height, hsrc = None, None
        hf = k3d.field(fp, "Height")
        if hf:
            try:
                height, hsrc = float(re.sub(r"\s*mm\s*$", "", hf)), "field Height"
            except ValueError:
                pass
        mb = model_box(fp, board_dir, mapping, info) if info else None
        if mb:
            xy, z0, z1, src = mb
            pts += local_to_board(fp, xy)
            if height is None:
                height, hsrc = round(z1, 3), f"3D model {src}"
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        bottom = fp.IsFlipped()
        x0, y1 = fr.to_mech(min(xs), min(ys))
        x1, y0 = fr.to_mech(max(xs), max(ys))
        pos = fp.GetPosition()
        row = {"ref": ref, "value": fp.GetValue(), "footprint": fp.GetFPIDAsString(),
               "side": "bottom" if bottom else "top", "rotation": round(fp.GetOrientationDegrees(), 3),
               "x": 0, "y": 0, "bbox": [x0, y0, x1, y1], "height": height, "height_source": hsrc}
        row["x"], row["y"] = fr.to_mech(pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y))
        if height is not None:
            row["z"] = [round(-height, 3), 0.0] if bottom else [thickness, round(thickness + height, 3)]
        is_conn = CONNECTOR_REF.match(ref) or "connector" in fp.GetFPIDAsString().lower()
        if is_conn:
            conns.append(row)
        if height is None:
            if info.get("status") not in ("skip", None):
                unknown.append(ref)
        elif height >= min_height and not is_conn:
            tall.append(row)
    return tall, conns, unknown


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
    board = pcbnew.LoadBoard(str(board_path))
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
    tall, conns, unknown = components(board, fr, thickness, board_path.resolve().parent, mapping, a.min_height)
    d = {"schema": SCHEMA, "units": "mm", "source": board_path.name,
         "origin": {"kind": how, "kicad": [ox, oy]},
         "board": {"thickness": thickness, "bbox": [min(allx), min(ally), max(allx), max(ally)] if allx else None},
         "outline": {"polygons": polys, "edges": edges(board, fr)},
         "holes": holes(board, fr, a.all_holes),
         "tall_components": tall, "min_height": a.min_height,
         "connectors": conns,
         "unknown_height": unknown}
    out = Path(a.output) if a.output else board_path.with_name(board_path.stem + ".mech.json")
    if a.step is not None:
        step = Path(a.step) if a.step else board_path.with_suffix(".step")
        cmd = [sys.executable, str(HERE / "krender.py"), "step", str(board_path), str(step), "--user-origin", f"{ox}x{oy}mm", "-f"]
        if a.placeholder_boxes:
            cmd.append("--placeholder-boxes")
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
    if unknown:
        print(f"  高さが分からない部品 {len(unknown)} 個（3D モデル・欄 Height が無い）: " + " ".join(unknown[:12]) + (" …" if len(unknown) > 12 else ""))
    if "step" in d:
        print(f"STEP: {d['step']['file']}（JSON と同じ原点）")
    print(f"→ {out}")
    return 0


# ---------------------------------------------------------------- 読み込み
def load_mech(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SystemExit(f"機構の JSON を読めない: {path}（{e}）")
    if d.get("units", "mm") != "mm":
        raise SystemExit(f"units は mm だけ（{d.get('units')}）")
    for i, h in enumerate(d.get("holes") or []):
        if not all(isinstance(h.get(k), (int, float)) for k in ("x", "y", "diameter")):
            raise SystemExit(f"holes[{i}] に x・y・diameter（数）が要る")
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
        raise SystemExit("JSON に outline も holes も無い")
    if a.board:
        src = Path(a.board)
        if not src.is_file():
            print(f"基板がない: {src}", file=sys.stderr)
            return 2
        board = pcbnew.LoadBoard(str(src))
        inplace = kwork.in_place(src, a.output)
        out = src if inplace else Path(a.output)
    else:
        inplace = False
        out = Path(a.output) if a.output else Path(a.json_file).with_suffix("").with_suffix(".kicad_pcb")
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
    pcbnew.SaveBoard(str(out), board)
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
    a = ap.parse_args()
    return cmd_export(a) if a.cmd == "export" else cmd_import(a)


if __name__ == "__main__":
    sys.exit(main())
