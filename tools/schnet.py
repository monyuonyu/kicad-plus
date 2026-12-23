"""回路図のネットリスト、2 つの版の差（部品表・接続）、ERC のまとめ

review・sch・lint・sim などが共に使う。Python の標準の部品だけで動く（画面の AI が、同梱の Python から使う）。
"""
import collections
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import kinds
import kitrans
import kwork
import oserr
import sx

NOISE = ("lib_footprint_mismatch", "silk_edge_clearance", "silk_overlap", "silk_over_copper", "lib_symbol_issues",
         "net_name_spelling")   # ネット名の書き方だけの違い（kdrc.mark_spelling）


# ---------------------------------------------------------------- ネットリスト

def export_netlist(sch):
    cli = kwork.cli()
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "n.net"
        r = subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(out), str(sch)],
                           capture_output=True, text=True)
        if not out.exists():
            print(f"ネットリストを書き出せない: {sch}\n{oserr.cli(r.stdout + r.stderr)}", file=sys.stderr)
            sys.exit(2)
        return out.read_text(encoding="utf-8")


def pin_name(fn, pin):
    """端子の名前。KiCad 10 のネットリストは積み重ねた端子のために名前の後ろに「_番号」を付ける（VIN_1・
    A_1）。比べるのは元の名前（VIN・A）なので外す。名前の無い端子は番号だけになるので None"""
    if not fn:
        return fn
    if pin and fn == pin:
        return None
    if pin and fn.endswith("_" + pin):
        return fn[:-len(pin) - 1] or None
    return fn


def plain_kind(part):
    """描き方だけが違う記号（R_Small・R_US・C_Small・C_Polarized_Small・L_Iron など）→ もとの種類（R・C・C_Polarized・L）。
    前はこれらを「変換規則が無い」とシミュレーションから外し、lint は引き下げ抵抗などを見落とした"""
    return re.sub(r"^(R|C_Polarized|C|L)(?:_(?:Small|US|Iron|Ferrite))+$", r"\1", part)


def parse_netlist(text):
    """kicad-cli の kicadsexpr ネットリストを読む。S 式として読むので、KiCad 8 の 1 行の書き方にも、
    KiCad 10 の要素ごとに改行する書き方にも対応する"""
    def val(e, name):
        x = sx.one(e, name)
        return str(x[1]) if x is not None and len(x) > 1 else ""

    root = sx.parse(text)
    comps = {}
    for c in sx.find(sx.one(root, "components") or [], "comp"):
        ref = val(c, "ref")
        lib = sx.one(c, "libsource")
        fields = {}
        for f in sx.find(sx.one(c, "fields") or [], "field"):
            name = val(f, "name")
            vals = [x for x in f[1:] if not isinstance(x, list)]
            fields[name] = str(vals[0]) if vals else ""
        comps[ref] = {"ref": ref, "value": val(c, "value"), "footprint": val(c, "footprint"),
                      "lib": f"{val(lib, 'lib')}:{plain_kind(val(lib, 'part'))}" if lib is not None else "",
                      "fields": fields, "pins": {},
                      **{k: True for k in ("dnp", "exclude_from_bom") if any(val(p, "name") == k for p in sx.find(c, "property"))}}
    nets = {}
    for n in sx.find(sx.one(root, "nets") or [], "net"):
        name = val(n, "name")
        raw = [(val(d, "ref"), val(d, "pin"), pin_name(val(d, "pinfunction"), val(d, "pin")),
                (val(d, "pintype") or "").split("+")[0]) for d in sx.find(n, "node")]
        nets[name] = [(r, p, f) for r, p, f, _ in raw]
        for ref, pin, fn, pt in raw:
            if ref in comps:
                comps[ref]["pins"][pin] = {"net": name, "fn": fn, "type": pt}
    return comps, nets


def netlist(sch):
    """回路図 → (部品, ネット)"""
    return parse_netlist(export_netlist(sch))


# ---------------------------------------------------------------- 版の差

def refkey(r):
    return (re.sub(r'\d', '', r), int(re.sub(r'\D', '', r) or 0))


def refs_text(refs):
    """['R1','R2','R3','R5'] → 'R1〜R3, R5'"""
    refs = sorted(refs, key=refkey)
    out, i = [], 0
    while i < len(refs):
        j = i
        while (j + 1 < len(refs) and refkey(refs[j + 1])[0] == refkey(refs[i])[0]
               and refkey(refs[j + 1])[1] == refkey(refs[j])[1] + 1):
            j += 1
        out.append(refs[i] if j - i < 2 else f"{refs[i]}〜{refs[j]}" if j > i else refs[i])
        if j - i == 1:
            out.append(refs[j])
        i = j + 1
    return ", ".join(out)


def norm(v):
    return v.replace("\u03bc", "\u00b5")   # ギリシャ文字の μ とマイクロ記号の µ は同じとみなす


def bom_diff(a, b):
    """部品表の差。同じ変更をした部品はまとめる → (行, 変わった部品の数)"""
    ca, cb = a[0], b[0]
    groups = collections.OrderedDict()
    for r in sorted(set(ca) | set(cb), key=refkey):
        if r not in cb:
            key = f"削除 {ca[r]['value']}"
        elif r not in ca:
            key = f"追加 {cb[r]['value']}" + (f"({cb[r]['fields']['MPN']})" if cb[r]['fields'].get('MPN') else "")
        else:
            ch = []
            if norm(ca[r]["value"]) != norm(cb[r]["value"]):
                ch.append(f"値 {ca[r]['value']} → {cb[r]['value']}")
            fa, fb = ca[r].get("footprint", ""), cb[r].get("footprint", "")
            if fa != fb:
                ch.append(f"形状 {fa.split(':')[-1]} → {fb.split(':')[-1]}")
            for k, on, off in (("dnp", "実装しない(DNP) にする", "実装する"), ("exclude_from_bom", "部品表から除く", "部品表に入れる")):
                if ca[r].get(k, False) != cb[r].get(k, False):
                    ch.append(on if cb[r].get(k) else off)
            for k in sorted(set(ca[r]["fields"]) | set(cb[r]["fields"])):
                if k in ("Footprint", "Datasheet", "Description"):
                    continue
                x, y = ca[r]["fields"].get(k, ""), cb[r]["fields"].get(k, "")
                if norm(x) != norm(y):
                    ch.append(f"{k} 「{x}」→「{y}」")
            if not ch:
                continue
            key = "変更 " + "、".join(ch)
        groups.setdefault(key, []).append(r)
    rows = [f"- **{refs_text(refs)}**: {key}" for key, refs in groups.items()]
    return rows, sum(len(v) for v in groups.values())


def net_diff(a, b):
    """接続(どの端子どうしがつながっているか)の差。ネット名が変わっただけのものは差にしない"""
    def groups(nl):
        g = {}
        for name, nodes in nl[1].items():
            pins = frozenset(f"{r}.{p}" for r, p, _ in nodes)
            if len(pins) > 1 or not name.startswith("unconnected"):
                g[pins] = name
        return g
    ga, gb = groups(a), groups(b)
    same = set(ga) & set(gb)
    old = [o for o in ga if o not in same]
    new = [n for n in gb if n not in same]
    # 前後のネットを 1 対 1 に対応づける(共通の端子が多い組から)
    pairs = sorted(((len(o & n), gb[n], ga[o], n, o) for n in new for o in old if o & n), reverse=True)
    match, used = {}, set()
    for _, _, _, n, o in pairs:
        if n not in match and o not in used:
            match[n] = o
            used.add(o)
    rows = []
    for n in sorted(new, key=lambda n: gb[n]):
        o = match.get(n)
        if o is None:
            rows.append(f"- 新しいネット **{gb[n]}**: {' '.join(sorted(n))}")
            continue
        add, rem = sorted(n - o), sorted(o - n)
        txt = f"- **{gb[n]}**" + (f"(前は {ga[o]})" if ga[o] != gb[n] else "") + ": "
        txt += "、".join(([f"つながった {' '.join(add)}"] if add else []) + ([f"外れた {' '.join(rem)}"] if rem else []))
        rows.append(txt)
    for o in old:
        if o not in used:
            rows.append(f"- 無くなったネット **{ga[o]}**: {' '.join(sorted(o))}")
    return rows


# ---------------------------------------------------------------- ERC

def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def loc(v):
    p = v.get("pos") or (v.get("items") or [{}])[0].get("pos")
    return f"({p['x']:.2f}, {p['y']:.2f})" if p else ""


def check_list(title, arr):
    """違反の一覧 → (件数のまとめ, 詳細の行)"""
    main = [v for v in arr if v["type"] not in NOISE]
    err = sum(1 for v in main if v.get("severity") == "error")
    summary = f"{len(main)} 件" + (f"(エラー {err})" if err else "") + (f"、参考 {len(arr) - len(main)} 件" if len(arr) != len(main) else "")
    lines = []
    for t, n in collections.Counter(v["type"] for v in arr).most_common():
        lines.append(f"- {'**' + kinds.heading(t) + '**' if t not in NOISE else kinds.heading(t)}: {n}" + ("(参考)" if t in NOISE else ""))
        if t not in NOISE:
            for v in [x for x in arr if x["type"] == t][:10]:
                items = " ⇔ ".join(kitrans.japanese(i.get("description", ""))[:70] for i in v.get("items", [])[:2])
                lines.append(f"  - {loc(v)} {v.get('layer', '')} {items}")
    return (summary if arr else "なし"), lines, len(main)


def erc(sch, t):
    out = t / "erc.json"
    run([kwork.cli(), "sch", "erc", "--format", "json", "-o", str(out), str(sch)])
    if not out.exists():
        return "実行できない", [], 1
    d = json.loads(out.read_text())
    arr = [v for s in d.get("sheets", []) for v in s.get("violations", [])]
    import kerc  # 古いビルドの JSON は位置が 100 分の 1（kerc が回路図と比べて直す）
    kerc.fix_scale(arr, kerc.schematic_index(sch)[0])
    return check_list("ERC", arr)
