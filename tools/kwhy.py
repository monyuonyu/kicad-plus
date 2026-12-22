#!/usr/bin/env python3
"""kicad-plus why: 未配線の組ごとに「なぜ引けないか」を調べる（pcbnew を使う。kicad-python で動かす）

使い方:
  kicad-plus why <基板.kicad_pcb> [--json] [--max N]

未配線の組（DRC の unconnected_items）の両端を結ぶ線を、配線の太さの半分とクリアランスの分だけ
膨らませた帯として、銅の層ごとに、その帯を塞ぐものを種類に分けて数える:
  keepout     配線禁止の区域（ルールエリア）
  other_net   ほかのネットの配線・ビア・パッド・ベタ
  board_edge  基板の外形
すべての銅の層を同じ種類が塞いでいれば、それを主な原因として出す。どの層にも妨げが無ければ
「直線上は空いている」（自動配線の探索の問題か、ルールの問題）。
直線で調べるので、回り道で引ける場合もある。結果は「どこを空ければ引けるか」の手がかりとして使う。

終了コード: 0 = 未配線なし、1 = 未配線あり（診断を出した）、2 = 使い方の誤り
"""
import argparse
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
import collections
import json
import subprocess
import sys
from pathlib import Path

import oserr

import kwork

import pcbnew

KIND_JA = {"keepout": "キープアウト（配線禁止の区域）", "other_net": "ほかのネットの銅", "board_edge": "基板の外形"}


def drc_unconnected(board_path):
    out = kwork.scratch() / "drc.json"
    r = subprocess.run(["kicad-cli-plus", "pcb", "drc", "--format", "json", "-o", str(out), str(board_path)],
                       capture_output=True, text=True)
    if not out.exists():
        sys.stderr.write(f"DRC を実行できない: {board_path}\n{oserr.cli(r.stdout + r.stderr)}\n")
        sys.exit(2)
    return json.loads(out.read_text(encoding="utf-8")).get("unconnected_items", [])


def iu(mm):
    return pcbnew.FromMM(mm)


def mm(v):
    return round(pcbnew.ToMM(v), 3)


def item_by_uuid(board, uuid):
    if hasattr(board, "ResolveItem"):
        it = board.ResolveItem(pcbnew.KIID(uuid), True)
    else:
        # 8.0 には ResolveItem が無い。GetItem は、見つからないと DELETED_BOARD_ITEM を返す
        it = board.GetItem(pcbnew.KIID(uuid))
        if it is not None and it.GetClass() == "DELETED_BOARD_ITEM":
            it = None
    # 共通の型（BOARD_ITEM）で返るので、パッドなどの本当の型にする
    return it.Cast() if it is not None and hasattr(it, "Cast") else it


def item_name(it):
    if isinstance(it, pcbnew.PAD):
        return f"{it.GetParentFootprint().GetReference()}.{it.GetNumber()}"
    if isinstance(it, pcbnew.PCB_VIA):
        return f"ビア({mm(it.GetPosition().x)}, {mm(it.GetPosition().y)})"
    if isinstance(it, (pcbnew.PCB_TRACK, pcbnew.PCB_ARC)):
        return f"配線({mm(it.GetStart().x)}, {mm(it.GetStart().y)})"
    if isinstance(it, pcbnew.ZONE):
        return f"ベタ({it.GetNetname() or it.GetZoneName()})"
    return it.GetClass()


def near_point(it, there, given):
    """端の点。ベタは DRC が書き始めの点を渡すので、塗った銅のうち相手にいちばん近い点、配線は近い方の端にする"""
    if isinstance(it, pcbnew.ZONE):
        found = []
        for layer in it.GetLayerSet().CuStack():
            fill = it.GetFilledPolysList(layer)
            found += [fill.Outline(i).NearestPoint(there) for i in range(fill.OutlineCount())]
        return min(found, key=lambda p: (p - there).EuclideanNorm(), default=given)
    if isinstance(it, pcbnew.PCB_TRACK) and not isinstance(it, pcbnew.PCB_VIA):
        return min((it.GetStart(), it.GetEnd()), key=lambda p: (p - there).EuclideanNorm())
    return given


def netclass_rules(pro_path, net):
    """プロジェクトの設定から、ネットのネットクラスの配線幅とクリアランス（mm）。無ければ None"""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import kdrc
    try:
        pro = json.loads(Path(pro_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    classes = {c.get("name"): c for c in pro.get("net_settings", {}).get("classes", [])}
    nc = kdrc.load_netclasses(pro_path)
    cls = classes.get(kdrc.class_of(net, nc[1], nc[2])) or classes.get("Default") or {}
    return cls.get("track_width"), cls.get("clearance")


class Copper:
    """基板の銅を層ごとに 1 回だけ集めた物。組ごとに全部の配線の形を聞き直すと、時間が 組 × 配線 で増える"""

    def __init__(self, board):
        self.keepouts, self.fills, self.items = [], [], collections.defaultdict(list)
        self.layers = list(board.GetEnabledLayers().CuStack())
        for z in board.Zones():
            if z.GetIsRuleArea():
                if z.GetDoNotAllowTracks():
                    self.keepouts.append(z)
            else:
                self.fills.append(z)
        for t in board.GetTracks():
            self._add(t, None)
        for fp in board.GetFootprints():
            for p in fp.Pads():
                self._add(p, p.GetPosition())
        self.edges = [d for d in board.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts]

    def _add(self, it, pad_at):
        for layer in self.layers:
            if it.IsOnLayer(layer):
                box = it.GetBoundingBox()
                self.items[layer].append((it, it.GetNetname(), it.GetOwnClearance(layer), pad_at,
                                          box.GetLeft(), box.GetTop(), box.GetRight(), box.GetBottom()))

    def near(self, layer, a, b, half, clear):
        """a―b の帯に外形の箱が届く物だけ → (物, ネット, 自分のクリアランス, パッドの中心)"""
        x0, x1, y0, y1 = min(a.x, b.x), max(a.x, b.x), min(a.y, b.y), max(a.y, b.y)
        for it, net, own, at, left, top, right, bottom in self.items[layer]:
            d = half + max(clear, own) + 1
            if left - d <= x1 and right + d >= x0 and top - d <= y1 and bottom + d >= y0:
                yield it, net, own, at


def diagnose(board, copper, a, b, net, pro_path):
    """a, b: 両端の点（VECTOR2I）。net: ネット名。層ごとの妨げ"""
    bds = board.GetDesignSettings()
    w_mm, c_mm = netclass_rules(pro_path, net)
    width = iu(w_mm) if w_mm else bds.GetCurrentTrackWidth()
    clear = iu(c_mm) if c_mm else bds.m_MinClearance
    half = width // 2
    seg = pcbnew.SHAPE_SEGMENT(a, b, 0)
    at_edge = any(d.GetEffectiveShape().Collide(seg, half + bds.m_CopperEdgeClearance) for d in copper.edges)
    per_layer = {}
    for layer in copper.layers:
        found = collections.defaultdict(list)
        # 配線禁止の区域
        for z in copper.keepouts:
            if z.IsOnLayer(layer) and z.Outline().Collide(seg, half):
                found["keepout"].append(z.GetZoneName() or "(名前なし)")
        # ほかのネットのベタ・配線・ビア・パッド
        for z in copper.fills:
            if z.IsOnLayer(layer) and z.GetNetname() != net and z.GetFilledPolysList(layer).OutlineCount():
                if z.GetFilledPolysList(layer).Collide(seg, half + clear):
                    found["other_net"].append(item_name(z))
        for it, its_net, own, pad_at in copper.near(layer, a, b, half, clear):
            if its_net == net or pad_at is not None and pad_at in (a, b):   # 両端のパッド自身は数えない
                continue
            if it.GetEffectiveShape(layer).Collide(seg, half + max(clear, own)):
                found["other_net"].append(item_name(it))
        if at_edge:
            found["board_edge"].append("外形")
        per_layer[board.GetLayerName(layer)] = {k: sorted(set(v)) for k, v in found.items()}
    blocked = [l for l, f in per_layer.items() if f]
    free = [l for l, f in per_layer.items() if not f]
    kinds = set.intersection(*(set(f) for f in per_layer.values())) if per_layer and not free else set()
    if free:
        cause = f"直線上は {', '.join(free)} が空いている（自動配線の探索の問題か、ルールの問題）"
    elif kinds:
        cause = "すべての層を塞いでいる: " + "、".join(KIND_JA[k] for k in sorted(kinds))
    else:
        cause = "層ごとに違うものが塞いでいる（ビアで層を替えれば通れるかもしれない）"
    return {"net": net, "from": {"x": mm(a.x), "y": mm(a.y)}, "to": {"x": mm(b.x), "y": mm(b.y)},
            "length_mm": mm((b - a).EuclideanNorm()), "track_width_mm": mm(width), "clearance_mm": mm(clear),
            "layers": per_layer, "blocked_layers": blocked, "free_layers": free, "main_cause": sorted(kinds),
            "summary": cause}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("board")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--max", type=int, help="調べる未配線の組の数の上限（既定は全部）")
    a = ap.parse_args()
    path = Path(a.board)
    if not path.is_file():
        sys.stderr.write(f"基板がない: {path}\n")
        return 2
    unconnected = drc_unconnected(path)
    board = kwork.open_board(path)
    copper = Copper(board)
    results = []
    for v in unconnected[:a.max]:
        items = v.get("items", [])
        if len(items) < 2:
            continue
        ends = [item_by_uuid(board, i.get("uuid", "")) for i in items[:2]]
        pts = [pcbnew.VECTOR2I(iu(i["pos"]["x"]), iu(i["pos"]["y"])) for i in items[:2]]
        pts[0] = near_point(ends[0], pts[1], pts[0])
        pts[1] = near_point(ends[1], pts[0], pts[1])
        net = ends[0].GetNetname() if ends[0] is not None else ""
        r = diagnose(board, copper, pts[0], pts[1], net, path.with_suffix(".kicad_pro"))
        r["ends"] = [item_name(e) if e is not None else i.get("description", "") for e, i in zip(ends, items)]
        results.append(r)
    if a.json:
        json.dump({"board": str(path), "unconnected": len(unconnected), "diagnosed": results}, sys.stdout,
                  ensure_ascii=False, indent=1)
        print()
    else:
        print(f"未配線: {len(unconnected)} 組" + (f"（先頭 {a.max} 組を調べた）" if a.max is not None and len(unconnected) > a.max else ""))
        for r in results:
            print(f"- {r['ends'][0]} ― {r['ends'][1]}  [{r['net']}]  {r['length_mm']}mm"
                  f"（幅 {r['track_width_mm']} / クリアランス {r['clearance_mm']}）")
            print(f"    {r['summary']}")
            for layer, f in r["layers"].items():
                if f:
                    detail = "; ".join(f"{KIND_JA[k]}: {', '.join(v[:4])}{' ほか' if len(v) > 4 else ''}"
                                       for k, v in f.items())
                    print(f"    {layer}: {detail}")
    return 0 if not unconnected else 1


if __name__ == "__main__":
    sys.exit(main())
