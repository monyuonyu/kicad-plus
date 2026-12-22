#!/usr/bin/env python3
"""kicad-plus finish: 基板の仕上げ（画面なし。pcbnew を使う。kicad-python で動かす）

使い方（出力を書くと入力は変えずに出力へ。出力を省くか入力と同じ名前にすると、入力を上書きし、前の版を
<基板のフォルダ>/.kicad-plus/backup/ に控える（kicad-plus undo で戻す）。--json で機械が読む形）:
  kicad-plus finish outline <入力> <出力> [--margin 3 | --width 60 --height 45 [--origin 100,100]] [--round 1] [--replace]
      部品（クーテッド。無ければ外形）を囲む長方形の外形を作る。--width・--height なら決まった大きさで
      （--origin は左上の角の座標。省くと部品の真ん中に合わせる）。外形がもうあれば止まる。--replace で今の外形を消してから
  kicad-plus finish zone <入力> <出力> --net GND [--layers F.Cu,B.Cu] [--clearance 0.3] [--priority 0]
      外形いっぱいに、そのネットのベタを作って塗る
  kicad-plus finish stitch <入力> <出力> --net GND [--pitch 5] [--drill 穴] [--size 径]（既定は基板の今のビアの設定）
      そのネットのベタが両面にある所に、ほかの物に当たらないようスティッチングビアを格子状に置く
  kicad-plus finish islands <入力> <出力>
      どこにもつながらないベタの島を取り除く（ゾーンの設定を「島は常に消す」にして塗り直す）
  kicad-plus finish widen <入力> <出力> --net 名前 --current 2 [--rise 10] [--copper 35]
  kicad-plus finish widen <入力> <出力> --intent intent.json   （nets の current があるネットを全部。tools/kintent.py）
      流す電流（A）から IPC-2221 の式で必要な幅を出し、そのネットの細い配線を太くする
      （--rise 許す温度上昇 ℃、--copper 銅の厚さ µm。内層は外層の半分の電流で計算）
  kicad-plus finish fill <入力> <出力>
      ベタを塗り直す
"""
import argparse
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
import json
import math
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kintent  # noqa: E402
import knetlist  # noqa: E402
import kwork  # noqa: E402


def iu(mm):
    return pcbnew.FromMM(mm)


def mm(v):
    return round(pcbnew.ToMM(v), 3)


def edge_bbox(board):
    bb = board.GetBoardEdgesBoundingBox()
    return bb if bb.GetWidth() > 0 else None


def fill(board):
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())


def cmd_outline(board, a):
    old = [d for d in board.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts]
    if old and not a.replace:   # 重ねると内側の線は切り抜きになり、部品が全部その中に入った基板ができる
        return {"ok": False, "error": f"外形がもうある（線 {len(old)} 本）。作り直すなら --replace"}
    bb = None
    if a.width and a.origin:
        x, y = a.origin
        bb = pcbnew.BOX2I(pcbnew.VECTOR2I(iu(x), iu(y)), getattr(pcbnew, "VECTOR2L", pcbnew.VECTOR2I)(iu(a.width), iu(a.height)))
    for fp in [] if bb else board.GetFootprints():
        cy = fp.GetCourtyard(pcbnew.F_CrtYd)
        b = cy.BBox() if cy.OutlineCount() else None
        if b is None:
            cy = fp.GetCourtyard(pcbnew.B_CrtYd)
            b = cy.BBox() if cy.OutlineCount() else fp.GetBoundingBox(False)
        box = pcbnew.BOX2I(b.GetPosition(), b.GetSize())
        if bb is None:
            bb = box
        else:
            bb.Merge(box)
    if bb is None:
        return {"ok": False, "error": "部品が無い"}
    removed = 0
    if a.replace:
        for d in list(board.GetDrawings()):
            if d.GetLayer() == pcbnew.Edge_Cuts:
                board.Remove(d)
                removed += 1
    m, r = 0 if a.width else iu(a.margin), iu(a.round)
    if a.width and not a.origin:
        c = bb.Centre()
        bb = pcbnew.BOX2I(pcbnew.VECTOR2I(c.x - iu(a.width) // 2, c.y - iu(a.height) // 2), getattr(pcbnew, "VECTOR2L", pcbnew.VECTOR2I)(iu(a.width), iu(a.height)))
    x0, y0, x1, y1 = bb.GetLeft() - m, bb.GetTop() - m, bb.GetRight() + m, bb.GetBottom() + m
    if x1 <= x0 or y1 <= y0:
        return {"ok": False, "error": f"--margin {a.margin:g} では外形が残らない"}
    if 2 * r > min(x1 - x0, y1 - y0):
        return {"ok": False, "error": f"--round {a.round:g} は大きすぎる（{mm(x1 - x0)}×{mm(y1 - y0)} mm の外形では {mm(min(x1 - x0, y1 - y0) / 2)} まで）"}
    shapes = []
    if r > 0:
        # 4 辺と 4 隅の円弧
        for (sx, sy, ex, ey) in ((x0 + r, y0, x1 - r, y0), (x1, y0 + r, x1, y1 - r),
                                 (x1 - r, y1, x0 + r, y1), (x0, y1 - r, x0, y0 + r)):
            s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
            s.SetStart(pcbnew.VECTOR2I(sx, sy))
            s.SetEnd(pcbnew.VECTOR2I(ex, ey))
            shapes.append(s)
        for (cx, cy, sx, sy) in ((x0 + r, y0 + r, x0, y0 + r), (x1 - r, y0 + r, x1 - r, y0),
                                 (x1 - r, y1 - r, x1, y1 - r), (x0 + r, y1 - r, x0 + r, y1)):
            s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_ARC)
            s.SetCenter(pcbnew.VECTOR2I(cx, cy))
            s.SetStart(pcbnew.VECTOR2I(sx, sy))
            s.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(90, pcbnew.DEGREES_T), True)
            shapes.append(s)
    else:
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_RECTANGLE)
        s.SetStart(pcbnew.VECTOR2I(x0, y0))
        s.SetEnd(pcbnew.VECTOR2I(x1, y1))
        shapes.append(s)
    for s in shapes:
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(iu(0.1))
        board.Add(s)
    return {"ok": True, "outline_mm": [mm(x0), mm(y0), mm(x1), mm(y1)],
            "size_mm": [mm(x1 - x0), mm(y1 - y0)], "removed_edges": removed}


def layer_ids(board, names):
    out = []
    for n in names.split(","):
        lid = board.GetLayerID(n)
        if lid < 0:
            raise SystemExit(f"層が無い: {n}")
        out.append(lid)
    return out


def cmd_zone(board, a):
    bb = edge_bbox(board)
    if bb is None:
        return {"ok": False, "error": "外形が無い（先に finish outline）"}
    name, why = knetlist.resolve_net(board.GetNetsByName().keys(), a.net)
    if name is None:
        return {"ok": False, "error": why}
    if why:
        say_net(why)
        a.net = name
    net = board.FindNet(name)
    made = []
    lids = layer_ids(board, a.layers)
    same = sorted({board.GetLayerName(l) for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetCode() == net.GetNetCode()
                   and z.GetAssignedPriority() == a.priority and z.GetBoundingBox().Contains(bb.Centre()) for l in lids if z.IsOnLayer(l)})
    if same:   # 重ねると DRC の zones_intersect になる
        return {"ok": False, "error": f"{a.net} のベタが {'・'.join(same)} にもうある（塗り直すだけなら finish fill、"
                                      "重ねるなら --priority を変える）"}
    for lid in lids:
        z = pcbnew.ZONE(board)
        z.SetLayer(lid)
        z.SetNetCode(net.GetNetCode())
        z.SetLocalClearance(iu(a.clearance))
        z.SetAssignedPriority(a.priority)
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        ol = z.Outline()
        ol.NewOutline()
        for x, y in ((bb.GetLeft(), bb.GetTop()), (bb.GetRight(), bb.GetTop()),
                     (bb.GetRight(), bb.GetBottom()), (bb.GetLeft(), bb.GetBottom())):
            ol.Append(x, y)
        board.Add(z)
        made.append(board.GetLayerName(lid))
    fill(board)
    return {"ok": True, "net": a.net, "layers": made}


def netclass_clearance_mm(board_path, net):
    """プロジェクトの設定から、そのネットのネットクラスのクリアランス（mm）。無ければ None"""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import kdrc
    pro = Path(board_path).with_suffix(".kicad_pro")
    try:
        classes = {c.get("name"): c for c in json.loads(pro.read_text(encoding="utf-8"))
                   .get("net_settings", {}).get("classes", [])}
    except (OSError, ValueError):
        return None
    nc = kdrc.load_netclasses(pro)
    return (classes.get(kdrc.class_of(net, nc[1], nc[2])) or classes.get("Default") or {}).get("clearance")


def cmd_stitch(board, a):
    name, why = knetlist.resolve_net(board.GetNetsByName().keys(), a.net)
    if name is None:
        return {"ok": False, "error": why}
    if why:
        say_net(why)
        a.net = name
    net = board.FindNet(name)
    code = net.GetNetCode()
    cu = list(board.GetEnabledLayers().CuStack())
    front, back = cu[0], cu[-1]
    fills = []
    for lid in (front, back):
        polys = pcbnew.SHAPE_POLY_SET()
        for z in board.Zones():
            if not z.GetIsRuleArea() and z.GetNetCode() == code and z.IsOnLayer(lid):
                polys.Append(z.GetFilledPolysList(lid))
        fills.append(polys)
    if not fills[0].OutlineCount() or not fills[1].OutlineCount():
        return {"ok": False, "error": f"{a.net} のベタが両面に無い（先に finish zone）"}
    bds = board.GetDesignSettings()
    # ビアの大きさ: 指定が無ければ今のビアの設定。基板の最小値は下回らない
    size = max(iu(a.size) if a.size else bds.GetCurrentViaSize(), bds.m_ViasMinSize)
    drill = max(iu(a.drill) if a.drill else bds.GetCurrentViaDrill(), bds.m_MinThroughDrill)
    r, hr = size // 2, drill // 2
    nc_clear = netclass_clearance_mm(a.input, a.net)
    base_clear = max(bds.m_MinClearance, iu(nc_clear) if nc_clear else 0) + iu(0.02)
    hole_min = bds.m_HoleToHoleMin + iu(0.02)
    bb = edge_bbox(board) or board.ComputeBoundingBox(False)
    pitch = iu(a.pitch)
    holes = [(t.GetPosition(), t.GetDrillValue() // 2) for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA)]
    pads = [p for fp in board.GetFootprints() for p in fp.Pads()]
    holes += [(p.GetPosition(), max(p.GetDrillSize().x, p.GetDrillSize().y) // 2) for p in pads if p.HasHole()]
    obstacles = []   # (形を返す関数, クリアランス)
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            continue   # ビアは穴どうしの間隔で見る（下）。ほかのネットのビアの銅も見る
        if t.GetNetCode() != code:
            obstacles.append((t.GetEffectiveShape(t.GetLayer()), max(base_clear, t.GetOwnClearance(t.GetLayer()))))
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA) and t.GetNetCode() != code:
            obstacles.append((t.GetEffectiveShape(front), max(base_clear, t.GetOwnClearance(front))))
    for pd in pads:
        for lay in (front, back):
            if pd.IsOnLayer(lay):
                # 同じネットのパッドの上にも置かない（クリアランスは 0 で銅が重ならなければよい）
                c = max(base_clear, pd.GetOwnClearance(lay)) if pd.GetNetCode() != code else 0
                obstacles.append((pd.GetEffectiveShape(lay), c))
    for d in board.GetDrawings():   # 銅の層の文字や図形
        if any(d.IsOnLayer(l) for l in cu):
            obstacles.append((d.GetEffectiveShape(), base_clear))
    # ビアの縁から余裕を取った、両面のベタの内側。（Contains の余裕の引数は「外へのゆるめ」で、縁の外まで真になった）
    for f in fills:
        try:
            f.Simplify()
        except TypeError:   # KiCad 8 は作り方の指定が要る
            f.Simplify(pcbnew.SHAPE_POLY_SET.PM_FAST)
        f.Deflate(r + base_clear, pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, iu(0.005))
    placed = 0
    x = bb.GetLeft() + pitch // 2
    while x < bb.GetRight():
        y = bb.GetTop() + pitch // 2
        while y < bb.GetBottom():
            p = pcbnew.VECTOR2I(int(x), int(y))
            ok = all(f.Contains(p) for f in fills)
            if ok:
                ok = all((p - hp).EuclideanNorm() >= hr + hrad + hole_min for hp, hrad in holes)
            if ok:
                c = pcbnew.SHAPE_CIRCLE(p, r)
                ok = not any(sh.Collide(c, cl) for sh, cl in obstacles)
            if ok:
                v = pcbnew.PCB_VIA(board)
                v.SetPosition(p)
                v.SetDrill(drill)
                v.SetWidth(size)
                v.SetNetCode(code)
                board.Add(v)
                holes.append((p, hr))
                placed += 1
            y += pitch
        x += pitch
    fill(board)
    return {"ok": True, "net": a.net, "placed": placed, "pitch_mm": a.pitch, "via_mm": [mm(size), mm(drill)],
            "clearance_mm": mm(base_clear)}


def cmd_islands(board, a):
    n = 0
    for z in board.Zones():
        if not z.GetIsRuleArea():
            z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
            n += 1
    fill(board)
    return {"ok": True, "zones": n}


NET_NOTES = []


def say_net(why):
    """--net の名前を読み替えたことを言う（--json でも標準出力を汚さないよう標準エラーへ。JSON には net_note）"""
    NET_NOTES.append(why)
    sys.stderr.write(why + "\n")


def apart(a, b, reach):
    """2 つの箱が reach より離れているか（BOX2I.Intersects は Python からだと当たっていても False を返すことがある）"""
    return (a.GetLeft() - reach > b.GetRight() or b.GetLeft() - reach > a.GetRight()
            or a.GetTop() - reach > b.GetBottom() or b.GetTop() - reach > a.GetBottom())


def widen_net(board, pattern, current, rise, copper):
    cu = list(board.GetEnabledLayers().CuStack())
    outer = {cu[0], cu[-1]}
    changed, need = 0, {}
    base = max(board.GetDesignSettings().m_MinClearance, 0)
    pads = [p for f in board.GetFootprints() for p in f.Pads()]

    def fits(t, w):
        """この幅にしても、ほかのネットの銅に近づきすぎないか"""
        lay = t.GetLayer()
        me = pcbnew.SHAPE_SEGMENT(t.GetStart(), t.GetEnd(), w)
        near, reach = t.GetBoundingBox(), w + iu(2)
        for o in list(board.GetTracks()) + pads:
            if o.GetNetCode() == t.GetNetCode() or not o.IsOnLayer(lay) or apart(near, o.GetBoundingBox(), reach):
                continue
            if o.GetEffectiveShape(lay).Collide(me, max(base, t.GetOwnClearance(lay), o.GetOwnClearance(lay))):
                return False
        return True

    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA) or not knetlist.net_match(t.GetNetname(), pattern):
            continue
        w = kintent.ipc2221_width_mm(current, rise, copper, t.GetLayer() not in outer)
        need[board.GetLayerName(t.GetLayer())] = round(w, 3)
        if t.GetWidth() < iu(w):
            old, new = t.GetWidth(), iu(math.ceil(w * 100) / 100)
            if type(t) is pcbnew.PCB_TRACK:   # （円弧は形が違うので、そのまま太くして DRC に任せる）
                while new > old and not fits(t, new):
                    new -= iu(0.05)
                if new < iu(w):   # ここだけ細い
                    new = max(new, old)
                    c = t.GetPosition()
                    NARROW.append({"net": t.GetNetname(), "layer": board.GetLayerName(t.GetLayer()), "width_mm": mm(new),
                                   "x": mm(c.x), "y": mm(c.y)})
            if new > old:
                t.SetWidth(new)
                changed += 1
    return changed, need


NARROW = []   # ほかの物があって、必要な幅まで太くできなかった配線


def say_narrow():
    if NARROW:
        t = min(NARROW, key=lambda n: n["width_mm"])
        sys.stderr.write(f"注意: ほかの銅に近くて必要な幅まで太くできない配線が {len(NARROW)} 本（いちばん細い所 {t['width_mm']} mm、"
                         f"{t['layer']} ({t['x']}, {t['y']})）。経路を変えるか、ベタ（finish zone）で流す\n")


def cmd_widen(board, a):
    note = "太くした配線がほかの物に近づいていないか、DRC で確かめること"
    if a.intent:
        intent = kintent.load(a.intent)
        names = [str(n) for n in board.GetNetsByName().keys() if str(n)]
        nets, missing = [], []
        for want, v in intent["nets"].items():
            if v.get("current"):
                hit = kintent.match_net(names, want)
                (nets.append((hit, v["current"])) if hit else missing.append(want))
        res = []
        for net, cur in nets:
            ch, need = widen_net(board, net, cur, a.rise, a.copper)
            res.append({"net": net, "current_a": cur, "required_width_mm": need, "widened": ch})
        fill(board)
        return {"ok": True, "intent": a.intent, "rise_c": a.rise, "copper_um": a.copper, "nets": res,
                "widened": sum(r["widened"] for r in res), "missing_nets": missing, "note": note}
    pat, why = knetlist.resolve_pattern(board.GetNetsByName().keys(), a.net)
    if why and pat == a.net:
        return {"ok": False, "error": why}
    if why:
        say_net(why)
        a.net = pat
    changed, need = widen_net(board, a.net, a.current, a.rise, a.copper)
    fill(board)
    return {"ok": True, "net": a.net, "current_a": a.current, "rise_c": a.rise, "copper_um": a.copper,
            "required_width_mm": need, "widened": changed, "note": note}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("what", choices=["outline", "zone", "stitch", "islands", "widen", "fill"])
    ap.add_argument("input")
    ap.add_argument("output", nargs="?", help="省くか入力と同じなら上書き（前の版は .kicad-plus/backup/ に）")
    ap.add_argument("-o", dest="output_too", metavar="出力", help="出力。input の次に書くのと同じ")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--margin", type=float, default=3.0)
    ap.add_argument("--round", type=float, default=1.0)
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("--width", type=float)
    ap.add_argument("--height", type=float)
    ap.add_argument("--origin", metavar="x,y")
    ap.add_argument("--net")
    ap.add_argument("--layers", default="F.Cu,B.Cu")
    ap.add_argument("--clearance", type=float, default=0.3)
    ap.add_argument("--priority", type=int, default=0)
    ap.add_argument("--pitch", type=float, default=5.0)
    ap.add_argument("--drill", type=float)
    ap.add_argument("--size", type=float)
    ap.add_argument("--current", type=float)
    ap.add_argument("--rise", type=float, default=10.0)
    ap.add_argument("--copper", type=float, default=35.0)
    ap.add_argument("--intent", help="widen: intent.json の nets の current があるネットを全部")
    a = ap.parse_args()
    a.output = a.output or a.output_too
    # 0 や負の値: --pitch 0 は終わらず、--current -1 は幅の式で Traceback になった
    for k in ("pitch", "current", "rise", "copper", "drill", "size", "width", "height"):
        v = getattr(a, k)
        if v is not None and not v > 0:
            ap.error(f"--{k} は正の数（{v:g}）")
    for k in ("round", "clearance"):
        if getattr(a, k) < 0:
            ap.error(f"--{k} は 0 以上（{getattr(a, k):g}）")
    if bool(a.width) != bool(a.height) or a.origin and not a.width:
        ap.error("--width と --height は両方いる（--origin はその 2 つと一緒に）")
    if a.origin:
        try:
            x, y = (float(v) for v in a.origin.split(","))
        except ValueError:
            ap.error(f"--origin は x,y（mm）: {a.origin}")
        a.origin = (x, y)
    src = Path(a.input)
    if not src.is_file():
        sys.stderr.write(f"基板がない: {src}\n")
        return 2
    if a.what in ("zone", "stitch") and not a.net or a.what == "widen" and not (a.net or a.intent):
        sys.stderr.write(f"finish {a.what} には --net が要る\n")
        return 2
    if a.what == "widen" and not a.intent and not a.current:
        sys.stderr.write("finish widen には --current（A）が要る\n")
        return 2
    if a.intent:
        try:
            kintent.load(a.intent)
        except kintent.IntentError as e:
            sys.stderr.write(f"{e}\n")
            return 2
    board = kwork.open_board(str(src))
    res = {"outline": cmd_outline, "zone": cmd_zone, "stitch": cmd_stitch, "islands": cmd_islands,
           "widen": cmd_widen, "fill": lambda b, _: (fill(b), {"ok": True})[1]}[a.what](board, a)
    if NARROW:
        res["too_narrow"] = NARROW
        say_narrow()
    if NET_NOTES:
        res["net_note"] = NET_NOTES[0]
    inplace = kwork.in_place(src, a.output)
    if inplace:
        a.output = str(src)
    if res.get("ok"):
        if inplace:
            saved = kwork.backup(src, a.what)
            res["backup"] = str(saved)
        kwork.write_board(a.output, board)
        pro = src.with_suffix(".kicad_pro")
        dst_pro = Path(a.output).with_suffix(".kicad_pro")
        if pro.exists() and not dst_pro.exists():
            dst_pro.write_bytes(pro.read_bytes())
        res["output"] = a.output
    if a.json:
        json.dump(res, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        if res.get("ok"):
            print(" ".join(f"{k}={v}" for k, v in res.items() if k not in ("ok", "output", "backup", "net_note", "too_narrow")) + f" → {a.output}"
                  + kwork.note(a.output, res.get("backup")))
        else:
            print("できなかった: " + res.get("error", ""))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
