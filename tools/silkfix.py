#!/usr/bin/env python3
"""
silkfix: 部品番号の文字を、ほかのシルク・端子・基板の縁に重ならない所へ移す(kicad-route の silk より広く探す)
  kicad-python silkfix.py <入力.kicad_pcb> [出力.kicad_pcb] 部品番号 ... [--r 10]
  出力を省くか入力と同じ名前にすると上書き（前の版は .kicad-plus/backup/ に。kicad-plus undo で戻す）
  部品の中心から近い順に、半径 r mm までの格子(0.25mm)と 横/縦 を試す。
"""
import argparse
import sys, math
from pathlib import Path
import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jaargs  # noqa: E402,F401  argparse の誤り・見出しを日本語に
import kwork  # noqa: E402

MM, FM = pcbnew.ToMM, pcbnew.FromMM


def boxes(b, skip_text):
    out = []
    for f in b.GetFootprints():
        items = list(f.GraphicalItems()) + [f.Reference(), f.Value()]
        for it in items:
            if it.GetLayer() not in (pcbnew.F_SilkS, pcbnew.B_SilkS):
                continue
            if it is skip_text or (it.Type() == pcbnew.PCB_FIELD_T and not it.IsVisible()):
                continue
            if skip_text is not None and it.Type() == pcbnew.PCB_FIELD_T and it.GetParentFootprint() and \
                    it.GetParentFootprint().GetReference() == skip_text.GetParentFootprint().GetReference() and \
                    it.GetName() == skip_text.GetName():
                continue
            out.append((it.GetLayer(), it.GetBoundingBox()))
        for p in f.Pads():
            out.append(("pad", p.GetBoundingBox()))
    for d in b.GetDrawings():
        if d.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            out.append((d.GetLayer(), d.GetBoundingBox()))
    return out


def main():
    ap = argparse.ArgumentParser(prog="kicad-plus silkfix",
                                 usage="kicad-plus silkfix <入力> [出力] 部品番号 ... [--r mm]", description=__doc__.strip().split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.strip().split("\n", 1)[1])
    ap.add_argument("args", nargs="*", metavar="入力 [出力] 部品番号")
    ap.add_argument("--r", type=float, default=10.0, metavar="mm", help="探す半径（既定 10）")
    o = ap.parse_intermixed_args()
    a, r = o.args, o.r
    if not a:
        print(__doc__.strip())
        return 2
    if len(a) > 1 and a[1].endswith(".kicad_pcb"):
        src, dst, refs = a[0], a[1], a[2:]
    else:   # 出力を省いた: 上書き
        src, dst, refs = a[0], a[0], a[1:]
    try:
        b = kwork.load_board(src)
    except kwork.BoardLoadError as e:
        print(e, file=sys.stderr)
        return 2
    if not refs:
        print("部品番号を 1 つ以上渡す（例: kicad-plus silkfix 基板.kicad_pcb R1 C3）。重なっている文字は "
              "kicad-plus drc 基板 の silk_overlap で分かる", file=sys.stderr)
        return 2
    edge = b.GetBoardEdgesBoundingBox()
    edge.Inflate(-FM(0.5))
    missing = 0
    for ref in refs:
        f = b.FindFootprintByReference(ref)
        if f is None:
            print(f"  {ref}: 基板に無い", file=sys.stderr)
            missing += 1
            continue
        t = f.Reference()
        obs = [bx for L, bx in boxes(b, t) if L == "pad" or L == t.GetLayer()]
        c = f.GetBoundingBox(False, False).GetCenter() if hasattr(f, "GetBoundingBox") else f.GetPosition()
        orig = (t.GetTextPos(), t.GetTextAngle())
        best = None
        steps = int(r / 0.25)
        cands = sorted(((dx * 0.25, dy * 0.25) for dx in range(-steps, steps + 1) for dy in range(-steps, steps + 1)
                        if (dx * dx + dy * dy) * 0.0625 <= r * r), key=lambda v: v[0] ** 2 + v[1] ** 2)
        for dx, dy in cands:
            for ang in (0, 90):
                t.SetTextAngle(pcbnew.EDA_ANGLE(ang, pcbnew.DEGREES_T))
                t.SetTextPos(pcbnew.VECTOR2I(c.x + FM(dx), c.y + FM(dy)))
                bb = t.GetBoundingBox()
                bb.Inflate(FM(0.15))
                if not edge.Contains(bb):
                    continue
                if any(bb.Intersects(o) for o in obs):
                    continue
                best = (dx, dy, ang)
                break
            if best:
                break
        if best:
            p = t.GetTextPos()
            print(f"  {ref}: 文字を ({MM(p.x):.2f}, {MM(p.y):.2f})・{best[2]}° へ")
        else:
            t.SetTextPos(orig[0]); t.SetTextAngle(orig[1])
            print(f"  {ref}: 半径 {r}mm 以内に空きが無い(そのまま)")
    saved = kwork.backup(src, "silkfix") if kwork.in_place(src, dst) else None
    kwork.write_board(dst, b)
    if saved:
        print(f"→ {dst}" + kwork.note(dst, saved))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
