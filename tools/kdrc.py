#!/usr/bin/env python3
"""kicad-plus drc: DRC を回して要点を出す（KiCad 8 と 10 の基板に対応）

使い方:
  kicad-plus drc <基板.kicad_pcb> [--refill] [--strict] [--json]

  --refill   ベタを塗り直してから調べる（基板のファイルは変えない）
  --strict   KiCad の DRC が「違反 0」でも見逃す次の 3 つも調べる（--refill も付く）
               1. ネットの無いパッド（同じ部品のほかのパッドはネットにつながっている）
               2. ネットクラスより細い配線（KiCad は既定でネットクラスの幅を強制しない）
               3. 古いベタ（塗り直すと DRC の結果が変わる）
  --stale    上の 3（古いベタ）だけを調べる（--refill も付く。kicad-plus fab が使う）
  --json     結果を JSON で出す（機械が読む用）。description は KiCad の出したまま（英語の環境なら英語）。
             KiCad の日本語の翻訳（配布版に同梱の kicad.mo か本家の KiCad のもの）があれば、
             英語の description の横に日本語の「説明」を足す（訳の無い部分は英語のまま）

KiCad の DRC が見ない「基板の上に無い部品」（外形の外に仮置きのまま・切り抜きの中）も、いつも調べて
outside_board として違反に数える（パッドが 1 つでも基板の上にあれば数えない）。

終了コード: 0 = 要確認の項目なし、1 = あり、2 = 使い方の誤り・DRC を実行できない
回路図がある場合は、回路図との整合（--schematic-parity）も必ず調べる。
1 つの部品の中だけで起きる違反（USB-C の受け口の取り付け穴と GND のパッドの hole_clearance など）は
「部品のライブラリ由来」として分けて出し、要確認には数えない。配置や配線では直せないので、製造先の
ルールと照らして判断する（JSON は from_footprint_library）。
"""
import argparse
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
import collections
import concurrent.futures
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import oserr

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kwork  # noqa: E402
import kinds  # noqa: E402
import kitrans  # noqa: E402
import knetlist  # noqa: E402
import sx  # noqa: E402

# 参考扱い（要確認に数えない）: ライブラリとの差分・シルクの警告
NOISE = ("lib_footprint_mismatch", "lib_footprint_issues", "silk_edge_clearance", "silk_overlap",
         "silk_over_copper", "lib_symbol_issues")
# 回路図との照合で、ネット名の書き方だけが違うもの（基板「D1/TX」・回路図「D1{slash}TX」）。電気的には同じなので参考扱い。
# 前の pcbsync が名前の中の「/」を {slash} に戻さずに書いていた基板で出る。pcb update-from-schematic --in-place で直る
SPELLING = "net_name_spelling"
NOISE = NOISE + (SPELLING,)
_PADNET = (re.compile(r"^Pad net \((.*)\) doesn't match net given by schematic \((.*)\)$", re.S),
           re.compile(r"^パッドのネット\((.*)\)は、回路図\((.*)\)で指定されたネットと一致しません$", re.S))
SPELLING_NOTE = ("ネット名の書き方だけの違い（名前の中の「/」が基板では「/」、回路図では {slash}）。電気的には同じ。"
                 "kicad-plus pcb update-from-schematic --in-place <基板> で基板の名前をそろえられる")


def mark_spelling(d):
    """schematic_parity のうち、ネット名の書き方だけが違う net_conflict の type を net_name_spelling に変える
    （元の種類は original_type に）。変えた件数を返す。英語と日本語（配布版は翻訳入り）の文の両方を読む"""
    n = 0
    for v in d.get("schematic_parity", []):
        if v.get("type") != "net_conflict":
            continue
        for r in _PADNET:
            m = r.match((v.get("description") or "").strip())
            if m and m.group(1) != m.group(2) and knetlist.unescape(m.group(1)) == knetlist.unescape(m.group(2)):
                v["original_type"], v["type"], v["note"] = "net_conflict", SPELLING, SPELLING_NOTE
                n += 1
                break
    return n


# 部品の形そのものが決める種類（同じ部品の中だけなら、ライブラリ由来）
FOOTPRINT_TYPES = ("hole_clearance", "hole_to_hole", "clearance", "solder_mask_bridge", "drill_out_of_range",
                   "annular_width", "connection_width", "starved_thermal")
OF_REF = re.compile(r" of (\S+?)(?: on |$)")
NET_IN = re.compile(r"\[([^\]]*)\]")
TOL_MM = 0.0005   # 幅の比べ方の許容（丸め）


class DrcFailed(Exception):
    """DRC そのものが実行できなかった（終了コード 2）"""


def run_drc(board, refill):
    """kicad-cli の DRC を JSON で。refill ならベタを塗り直してから（基板は保存しない）"""
    out = kwork.scratch() / "drc.json"
    cmd = ["kicad-cli-plus", "pcb", "drc", "--schematic-parity", "--format", "json", "-o", str(out)]
    if refill:
        cmd.append("--refill-zones")
    r = subprocess.run(cmd + [str(board)], capture_output=True, text=True)
    if not out.exists():
        raise DrcFailed(f"DRC を実行できない: {board}\n{oserr.cli(r.stdout + r.stderr)}")
    return json.loads(out.read_text(encoding="utf-8"))


NET_NAMES = {}   # KiCad 8 の番号 → 名前（基板の先頭の (net 12 "/X") の一覧）


def load_net_names(board):
    NET_NAMES.clear()
    for n in sx.find(board, "net"):
        if len(n) > 2 and not isinstance(n[1], sx.Q):
            NET_NAMES[str(n[1])] = str(n[2])


def net_of(e):
    """ネットの名前。KiCad 8 は (net 12) と番号だけのことがある（配線）、パッドは (net 3 "GND")、
    KiCad 10 は (net "GND")。どれでも名前を返す。無ければ ''"""
    n = sx.one(e, "net")
    if n is None:
        return ""
    names = [x for x in n[1:] if isinstance(x, sx.Q)]
    if names:
        return str(names[-1])
    return NET_NAMES.get(str(n[1]), "") if len(n) > 1 and str(n[1]) != "0" else ""


def val(e, name):
    x = sx.one(e, name)
    return x[1] if x is not None and len(x) > 1 else None


def pad_is_copper(pad):
    layers = sx.one(pad, "layers")
    return layers is not None and any(str(l).endswith(".Cu") for l in layers[1:])


def pad_position(fp, pad):
    """パッドの基板上の位置（部品の位置と向きを反映）"""
    import math
    fa, pa = sx.one(fp, "at"), sx.one(pad, "at")
    if fa is None:
        return None
    fx, fy = float(fa[1]), float(fa[2])
    rot = math.radians(float(fa[3])) if len(fa) > 3 and str(fa[3]).replace(".", "", 1).lstrip("-").isdigit() else 0.0
    px, py = (float(pa[1]), float(pa[2])) if pa is not None else (0.0, 0.0)
    # KiCad の回転（y 下向きの座標で、正の角度は反時計回りに見える）
    x = fx + px * math.cos(rot) + py * math.sin(rot)
    y = fy - px * math.sin(rot) + py * math.cos(rot)
    return {"x": round(x, 3), "y": round(y, 3)}


def schematic_pins(board):
    """回路図のネットリストで「どこかにつながる」ピン {(ref, pin)}。回路図が無ければ None"""
    sch = board.with_suffix(".kicad_sch")
    if not sch.is_file():
        return None
    sys.path.insert(0, str(Path(__file__).resolve().parent / "ksim"))
    try:
        import ksim
        _, nets = ksim.parse_netlist(ksim.export_netlist(str(sch)))
    except SystemExit:
        return None
    return {(r, p) for name, nodes in nets.items() if not name.startswith("unconnected-") and len(nodes) > 1
            for r, p, _ in nodes}


def netless_pads(board, sch_pins):
    """ネットの無い銅のパッドのうち、つながるはずのもの。
    回路図があれば、そのピンが回路図でどこかにつながっているものだけ（回路図と基板の同期漏れ）。
    無ければ、同じ部品のほかのパッドはつながっているのにネットの無いもの（番号 0 や空の金具は除く。推測）"""
    issues, seen = [], set()
    for fp in sx.find(board, "footprint"):
        ref_p = sx.prop(fp, "Reference")
        ref = str(ref_p[2]) if ref_p is not None and len(ref_p) > 2 else "?"
        pads = [p for p in sx.find(fp, "pad") if len(p) > 2 and str(p[2]) != "np_thru_hole" and pad_is_copper(p)]
        with_net = [p for p in pads if net_of(p)]
        for p in pads:
            num = str(p[1])
            if net_of(p) or (ref, num) in seen:
                continue
            if sch_pins is not None:
                if (ref, num) not in sch_pins:
                    continue
                why = "回路図ではつながっている"
            else:
                if not with_net or num in ("", "0"):
                    continue
                why = "同じ部品のほかのパッドはつながっている。回路図が無いので推測"
            seen.add((ref, num))
            issues.append({"kind": "netless_pad", "ref": ref, "pad": num, "pos": pad_position(fp, p),
                           "description": f"{ref}.{num} にネットが無い（{why}）"})
    return issues


def load_netclasses(pro_path):
    """(クラス名 → 配線幅 mm, 明示の割り当て net → クラス, パターン [(pattern, クラス)])"""
    try:
        pro = json.loads(Path(pro_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ns = pro.get("net_settings", {})
    widths = {c.get("name"): c.get("track_width") for c in ns.get("classes", []) if c.get("track_width")}
    assign = {}
    for net, cls in (ns.get("netclass_assignments") or {}).items():
        assign[net] = cls[0] if isinstance(cls, list) and cls else cls
    patterns = [(p.get("pattern"), p.get("netclass")) for p in ns.get("netclass_patterns") or []]
    # KiCad 9 以降: 1 つのネットに複数のクラスが当たり、優先順位（priority。小さいほど強い）の順に値を決める。
    # 前は書いてある順の最初の 1 つを使い、KiCad と違うクラスの幅と比べた
    prio = {c.get("name"): c.get("priority") for c in ns.get("classes", [])}
    if any(isinstance(v, int) for v in prio.values()):
        rows = [(net, c) for net, cls in (ns.get("netclass_assignments") or {}).items()
                for c in (cls if isinstance(cls, list) else [cls])] + patterns
        last = 2 ** 31 - 1
        patterns = sorted(rows, key=lambda r: (prio[r[1]] if isinstance(prio.get(r[1]), int) else last, r[1] or ""))
        assign = {}
    return widths, assign, patterns


def class_of(net, assign, patterns):
    if net in assign and assign[net]:
        return assign[net]
    for pat, cls in patterns:
        if pat and knetlist.net_match(net, pat):
            return cls
    return "Default"


def narrow_tracks(board, pro_path):
    nc = load_netclasses(pro_path)
    if nc is None:
        return [], "プロジェクト（.kicad_pro）が無いので、ネットクラスの幅は調べていない"
    widths, assign, patterns = nc
    per_net = collections.defaultdict(lambda: {"n": 0, "min": 1e9, "pos": None})
    for kind in ("segment", "arc"):
        for t in sx.find(board, kind):
            net = net_of(t)
            w = val(t, "width")
            if not net or w is None:
                continue
            cls = class_of(net, assign, patterns)
            need = widths.get(cls)
            if need is None or float(w) >= need - TOL_MM:
                continue
            d = per_net[(net, cls, need)]
            d["n"] += 1
            if float(w) < d["min"]:
                d["min"] = float(w)
                s = sx.one(t, "start")
                d["pos"] = {"x": float(s[1]), "y": float(s[2])} if s is not None else None
    issues = [{"kind": "narrow_track", "net": net, "netclass": cls, "required_mm": need, "min_mm": d["min"],
               "count": d["n"], "pos": d["pos"],
               "description": f"{net}（{cls}）: {d['n']} 本が {d['min']:.3f}mm（ネットクラスは {need:.3f}mm）"}
              for (net, cls, need), d in sorted(per_net.items())]
    return issues, None


UUID_OWNER = {}   # 基板の中の部品の要素（パッド・図形）の uuid → (部品番号, ネット名)。split_library の前に load_owners で


def load_owners(board):
    UUID_OWNER.clear()
    for fp in sx.find(board, "footprint"):
        rp = sx.prop(fp, "Reference")
        ref = str(rp[2]) if rp is not None and len(rp) > 2 else None
        if ref is None:
            continue
        for e in fp:
            if not isinstance(e, list) or not e:
                continue
            u = sx.one(e, "uuid") or sx.one(e, "tstamp")
            if u is not None and len(u) > 1:
                UUID_OWNER[str(u[1])] = (ref, net_of(e) if e[0] == "pad" else "")


def footprint_of(v):
    """違反の項目が全部 1 つの部品のもの（USB-C の受け口のパッドと取り付け穴など）ならその部品番号。
    項目の uuid を基板の部品の要素に引き当てる（説明文は KiCad の言語で変わるので読まない。引き当てられない
    ときだけ英語の説明 "Pad A1 [GND] of J_USB on F.Cu" を見る）"""
    if v.get("type") not in FOOTPRINT_TYPES:
        return None
    refs, nets = set(), set()
    for i in v.get("items", []):
        own = UUID_OWNER.get(i.get("uuid", ""))
        if own:
            refs.add(own[0])
            if own[1]:
                nets.add(own[1])
            continue
        desc = i.get("description", "")
        m = OF_REF.search(desc)
        if not m:
            return None
        refs.add(m.group(1))
        n = NET_IN.search(desc)
        if n and n.group(1) != "<no net>":
            nets.add(n.group(1))
    # 同じ部品でも、違うネットのパッドどうしが近いのは割り当ての誤り（回路図の側で直せる）なので分けない
    if v["type"] in ("clearance", "solder_mask_bridge") and len(nets) > 1:
        return None
    return refs.pop() if len(refs) == 1 else None


def split_library(d):
    """DRC の違反から部品のライブラリ由来のものを抜き出す（d を書き換える）"""
    keep, lib = [], []
    for v in d.get("violations", []):
        ref = footprint_of(v)
        (lib if ref else keep).append(dict(v, footprint=ref) if ref else v)
    d["violations"] = keep
    return lib


def vkey(v):
    p = v.get("pos") or (v.get("items") or [{}])[0].get("pos") or {}
    return (v.get("type"), round(p.get("x", 0), 2), round(p.get("y", 0), 2))


def stale_zones(before, drc_refilled):
    """塗り直しの前後で DRC の結果が違えば、ベタが古い"""
    a = collections.Counter(vkey(v) for v in before.get("violations", []) + before.get("unconnected_items", []))
    b = collections.Counter(vkey(v) for v in drc_refilled.get("violations", []) + drc_refilled.get("unconnected_items", []))
    gone, new = a - b, b - a
    if not gone and not new:
        return []
    return [{"kind": "stale_zone_fill", "disappear": sum(gone.values()), "appear": sum(new.values()),
             "description": f"ベタが古い: 塗り直すと {sum(gone.values())} 件が消え、{sum(new.values())} 件が現れる"
                            "（塗り直した結果で判定している。ファイルは KiCad で塗り直して保存すること）"}]


def outside_board(board):
    """基板の上に無い部品（KiCad の DRC は外形の外を見ない）→ (違反の並び, 確かめられなかったわけ)"""
    r = subprocess.run(["kicad-python", str(Path(__file__).resolve().parent / "kwork.py"), "outside", str(board)],
                       capture_output=True, text=True)
    try:
        found = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return [], (r.stderr or r.stdout).strip()[-300:] or f"終了コード {r.returncode}"
    out = []
    for f in found:
        why = ("切り抜き（外形の内側の線）の中にある。外形の線が二重になっていないか確かめる" if f["cutout"]
               else "基板の外形の外にある（仮置きのまま）")
        out.append({"type": "outside_board", "severity": "error", "description": f"部品 {f['ref']} が{why}",
                    "pos": {"x": f["x"], "y": f["y"]},
                    "items": [{"description": f"部品 {f['ref']}: {why}", "pos": {"x": f["x"], "y": f["y"]}}]})
    return out, None


def items_text(v):
    ja = kitrans.japanese
    return " ⇔ ".join(ja(i.get("description", ""))[:60 if len(v.get("items", [])) > 1 else 90] for i in v.get("items", [])[:2]) or ja(v.get("description", ""))[:120]


def limit_text(v):
    """説明の括弧の中（決まりの値と今の値、短絡した 2 つのネットなど）。見出しと同じことしか言わないなら空"""
    text = kitrans.japanese(v.get("description", ""))
    if v.get("type") == "shorting_items":
        return text
    m = re.search(r"[(（](.*)[)）]\s*$", text, re.S)
    return m.group(1) if m else ""


def human(d, strict, note, lib):
    def show(title, arr):
        c = collections.Counter(v["type"] for v in arr)
        main = [v for v in arr if v["type"] not in NOISE]
        print(f"{title}: {len(arr)} 件" + (f"(うち要確認 {len(main)} 件)" if len(main) != len(arr) else ""))
        for t, n in c.most_common():
            mark = "  " if t in NOISE else "! "
            print(f"  {mark}{kinds.heading(t)}: {n}")
            if t not in NOISE:
                if kinds.fix(t):
                    print(f"       直し方: {kinds.fix(t)}")
                for v in [x for x in arr if x["type"] == t][:8]:
                    p = v.get("pos") or (v.get("items") or [{}])[0].get("pos")
                    ps = f"({p['x']:.2f}, {p['y']:.2f})" if p else ""
                    if p and not v.get("items") and not p.get("x") and not p.get("y"):
                        ps = ""   # 場所の無いもの（基板に無い部品など）
                    lim = limit_text(v) if v.get("items") and t != "outside_board" else ""
                    print(f"       {ps} {items_text(v)}" + (f"  … {lim}" if lim else ""))
                if n > 8:
                    print(f"       …ほか {n - 8} 件（--json で全部）")
    show("DRC 違反", d.get("violations", []))
    show("未配線", d.get("unconnected_items", []))
    show("回路図との不一致", d.get("schematic_parity", []))
    if any(v["type"] == "footprint_symbol_mismatch" for v in d.get("schematic_parity", [])):
        print("  （footprint_symbol_mismatch: 記号と基板の属性（部品表から除く・DNP など）の違い。正しい側に合わせる。"
              "取付穴なら回路図を kicad-plus sch set <回路図> H1,H2 --exclude-from-bom にして、"
              "kicad-plus pcb update-from-schematic --in-place <基板> で基板へ）")
    if any(v["type"] == SPELLING for v in d.get("schematic_parity", [])):
        print(f"  （{SPELLING}: {SPELLING_NOTE}）")
    if lib:
        c = collections.Counter((v["footprint"], v["type"]) for v in lib)
        print(f"部品のライブラリ由来: {len(lib)} 件（1 つの部品の中だけ。配置では直せないので、製造先のルールと照らす）")
        for (ref, t), n in sorted(c.items()):
            ex = next(v for v in lib if v["footprint"] == ref and v["type"] == t)
            print(f"    {ref} {kinds.heading(t)}: {n}  例: {items_text(ex)}")
    if strict is not None:
        print(f"厳しい確認: {len(strict)} 件")
        for kind in ("netless_pad", "narrow_track", "stale_zone_fill"):
            arr = [s for s in strict if s["kind"] == kind]
            if arr:
                print(f"  ! {kinds.heading(kind)}: {len(arr)}" + (f"  直し方: {kinds.fix(kind)}" if kinds.fix(kind) else ""))
                for s in arr[:12]:
                    p = s.get("pos")
                    ps = f"({p['x']:.2f}, {p['y']:.2f}) " if p else ""
                    print(f"       {ps}{s['description']}")
        if note:
            print(f"  （{note}）")
    print("(先頭が ! の項目が要確認。ライブラリ差分・シルクの警告・ネット名の書き方だけの違いは参考)")


def examine(board, refill=False, strict=False, stale=False, tree=None):
    """基板を調べる → (DRC の結果, strict で増えた指摘か None, 注記, ライブラリ由来の指摘)。
    tree は読み終えた基板の木（呼ぶ側が持っていれば渡す）。DRC は別のプロセスなので、木はそのあいだに読む"""
    twice = strict or stale   # 塗り直しの前と後を同時に
    broken = None
    with concurrent.futures.ThreadPoolExecutor() as pool:
        filled = pool.submit(run_drc, board, refill or twice)
        as_saved = pool.submit(run_drc, board, False) if twice else None
        away = pool.submit(outside_board, board)
        try:
            tree = tree or sx.read(board)
        except sx.Broken as e:
            broken = e
        d = filled.result()   # DRC が動かなかったわけのほうを先に知らせる
        before = as_saved.result() if twice else None
        beyond, unsure = away.result()
    if broken:
        raise broken
    mark_spelling(d)
    load_net_names(tree)
    found, note = None, None
    if strict:
        narrow, note = narrow_tracks(tree, board.with_suffix(".kicad_pro"))
        found = netless_pads(tree, schematic_pins(board)) + narrow + stale_zones(before, d)
    elif stale:
        found = stale_zones(before, d)
    load_owners(tree)
    lib = split_library(d)  # stale_zones は分ける前の全部で比べる
    d["violations"] = beyond + d.get("violations", [])
    if unsure:
        sys.stderr.write(f"注意: 基板の外に残った部品の確認ができなかった（{unsure}）\n")
    return d, found, note, lib


def troubles(d):
    """DRC の結果のうち、要確認のもの"""
    return [v for v in d.get("violations", []) if v["type"] not in NOISE] + d.get("unconnected_items", []) \
        + [v for v in d.get("schematic_parity", []) if v["type"] not in NOISE]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("board")
    ap.add_argument("--refill", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--stale", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    board = Path(a.board)
    if not board.is_file():
        sys.stderr.write(f"基板がない: {board}\n")
        return 2

    try:
        d, strict, note, lib = examine(board, a.refill, a.strict, a.stale)
    except DrcFailed as e:
        sys.stderr.write(f"{e}\n")
        return 2
    problems = len(troubles(d)) + len(strict or [])

    if a.json:
        out = {"board": str(board), "ok": problems == 0, "problems": problems,
               "violations": d.get("violations", []), "unconnected_items": d.get("unconnected_items", []),
               "schematic_parity": d.get("schematic_parity", []), "noise_types": list(NOISE),
               "from_footprint_library": lib}
        # 人が読む日本語の「説明」を description の横に(英語の description は機械のためにそのまま)。
        # 訳は KiCad 自身の翻訳(kicad.mo)だけ。翻訳が無い環境・訳の無い文には付けない
        for key in ("violations", "unconnected_items", "schematic_parity", "from_footprint_library"):
            kitrans.add_japanese(out[key])
        if strict is not None:
            out["strict"] = strict
            if note:
                out["strict_note"] = note
        json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        human(d, strict, note, lib)
        m = re.search(r"\(pcbplotparams.*?\(drillshape\s+(\d+)\)", board.read_text(encoding="utf-8"), re.S)
        if m and m.group(1) != "0":
            print(f"参考: 製造データの出力設定でドリルマークが「あり」(drillshape {m.group(1)})。このままガーバーを出すと"
                  "穴の位置に印が入る(入稿データは kicad-plus fab で。ドリルマークなしで出し、発注前の確認もする)")
    return 0 if problems == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
