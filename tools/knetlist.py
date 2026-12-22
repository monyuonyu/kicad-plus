#!/usr/bin/env python3
"""
knetlist: 回路図・基板のネットリストを JSON に(kicad-plus netlist。2026-10-20)

  kicad-plus netlist <回路図.kicad_sch | 基板.kicad_pcb> [--json] [-o 出力.json]

  回路図: kicad-cli sch export netlist --format kicadxml を読み直したもの
  基板:   パッドのネット(基板に入っているつながり。回路図との食い違いを見るときは両方を出して比べる)
  形: {"source": "schematic"|"board", "components": [{ref, value, footprint, fields{}, pins[{number, name, type, net}]}],
       "nets": [{name, code, nodes[{ref, pin, name, type}]}]}
  --json が無ければ要約(部品・ネットの数と、ネットごとの端子)を表示
"""
import argparse, json, os, subprocess, sys, tempfile
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
import xml.etree.ElementTree as ET
from pathlib import Path

import oserr


_ESC = {"{slash}": "/", "{backslash}": "\\", "{lt}": "<", "{gt}": ">", "{colon}": ":", "{dblquote}": '"',
        "{comma}": ",", "{tab}": "\t", "{return}": "\n", "{space}": " "}


def unescape(name):
    """基板の中のネット名({slash} など)を、回路図のネットリストと同じ見た目に"""
    if "{" not in name:
        return name
    for k, v in _ESC.items():
        name = name.replace(k, v)
    return name


def resolve_net(names, want):
    """--net に渡された名前 → 基板の実際のネット名。(名前, 説明) を返す。見つからなければ (None, 説明)。
    回路図の一番上の階層のネットは「/GND」の形（先頭の「/」は階層の印）なので、GND と /GND のどちらで渡しても当てる。
    名前の中の「/」の書き方（D1/TX と D1{slash}TX）の違いも当てる。そのまま当たれば説明は None"""
    names = [str(n) for n in names if str(n)]
    if want in names:
        return want, None
    alt = want[1:] if want.startswith("/") else "/" + want
    forms = {want, alt}
    hit = sorted({n for n in names if n in forms or unescape(n) in forms})
    if len(hit) == 1:
        how = "先頭の「/」を付けて" if not want.startswith("/") and unescape(hit[0]).startswith("/") else \
              "先頭の「/」を外して" if want.startswith("/") and not unescape(hit[0]).startswith("/") else "書き方をそろえて"
        return hit[0], (f"ネット {want} は無いので、{how} {unescape(hit[0])} を使った"
                        "（先頭の「/」は回路図の一番上の階層の印）")
    if len(hit) > 1:
        return None, f"ネット {want} に当たる名前が {len(hit)} 個ある: {', '.join(unescape(h) for h in hit)}。どれかを正確に"
    low = want.lstrip("/").lower()
    near = [unescape(n) for n in names if low and low in unescape(n).lower()][:8]
    return None, f"ネットが無い: {want}" + (f"（似た名前: {', '.join(near)}）" if near else "")


def net_match(name, pat):
    """ネットの名前が指定に当たるか。ワイルドカードは * と ? だけ（KiCad のネットクラスの割り当てと同じ）。
    [ ] は名前の文字としてそのまま比べる（fnmatch にそのまま渡すと DATA[0] が DATA0 の意味になり、自分に当たらない）"""
    import fnmatch
    p = str(pat).replace("[", "[[]")
    return fnmatch.fnmatchcase(name, p) or fnmatch.fnmatchcase(unescape(name), p)


def resolve_pattern(names, pat):
    """ワイルドカード（* ?）のネットの指定 → (使う形, 説明)。そのままで 1 つも当たらなければ、先頭の「/」を
    付け外しした形を試す（GND* → /GND*）。どちらも当たらなければ (pat, 説明)"""
    names = [str(n) for n in names if str(n)]
    if any(net_match(n, pat) for n in names):
        return pat, None
    alt = pat[1:] if pat.startswith("/") else "/" + pat
    if any(net_match(n, alt) for n in names):
        return alt, f"ネット {pat} に当たる物が無いので {alt} を使った（先頭の「/」は回路図の一番上の階層の印）"
    return pat, f"ネット {pat} に当たる物が無い"


def raw_net_names(sch, cli):
    """端子の組 → KiCad の中の書き方のネット名（「/」を {slash} にしたまま）。
    kicadxml（10.0.6）は {slash} を「/」に戻して書くので、階層の区切りの「/」と名前の中の「/」の区別が消える。
    基板にネットを作るときはこちらの名前を使う（KiCad の F8 と同じ。違うと DRC の照合が net_conflict を出す）"""
    import re as _re
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "n.net"
        subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(out), sch],
                       capture_output=True, text=True)
        if not out.exists():
            return {}
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import sx
        tree = sx.parse(out.read_text(encoding="utf-8"))
    names = {}   # 端子の組 → 名前（番号は kicadxml と kicadsexpr で違うことがあるので、端子の組で引き当てる）
    for nets in sx.find(tree, "nets"):
        for n in sx.find(nets, "net"):
            name = sx.one(n, "name")
            nodes = frozenset((str(sx.one(d, "ref")[1]), str(sx.one(d, "pin")[1])) for d in sx.find(n, "node")
                              if sx.one(d, "ref") and sx.one(d, "pin"))
            if name and nodes:
                names[nodes] = str(name[1])
    return names


def from_sch(sch, raw=False):
    """回路図のネットリスト。raw=True なら端子に net_raw（KiCad の中の書き方のネット名）も付ける"""
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "n.xml"
        cli = "kicad-cli-plus" if any((Path(p) / "kicad-cli-plus").exists() for p in os.environ.get("PATH", "").split(os.pathsep)) else "kicad-cli"
        r = subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", str(out), sch],
                           capture_output=True, text=True)
        if not out.exists():
            print(f"ネットリストを書き出せなかった: {oserr.cli(r.stdout + r.stderr)[-500:]}", file=sys.stderr)
            sys.exit(2)
        root = ET.parse(out).getroot()
    rawnames = raw_net_names(sch, cli) if raw else {}
    libpins = {}
    for lp in root.iter("libpart"):
        libpins[(lp.get("lib"), lp.get("part"))] = [
            {"number": p.get("num"), "name": p.get("name"), "type": p.get("type")} for p in lp.iter("pin")]
    comps = {}
    for c in root.find("components").iter("comp"):
        ref = c.get("ref")
        fields = {f.get("name"): (f.text or "") for f in c.iter("field")}
        props = {p.get("name"): p.get("value") for p in c.findall("property")}
        ls = c.find("libsource")
        sp = c.find("sheetpath")
        comps[ref] = {"ref": ref, "value": (c.findtext("value") or ""), "footprint": (c.findtext("footprint") or ""),
                      "datasheet": (c.findtext("datasheet") or ""), "description": (c.findtext("description") or ""),
                      "lib": f"{ls.get('lib')}:{ls.get('part')}" if ls is not None else "",
                      "sheet": sp.get("names") if sp is not None else "",
                      "fields": fields, "properties": props,
                      "pins": [dict(p, net=None) for p in libpins.get((ls.get("lib"), ls.get("part")) if ls is not None else None, [])]}
    nets = []
    for n in root.find("nets").iter("net"):
        rawname = rawnames.get(frozenset((d.get("ref"), d.get("pin")) for d in n.iter("node")), n.get("name") or "")
        n.set("name", unescape(n.get("name") or ""))   # 8.0.9 の kicadxml は {slash} のまま、10.0.6 は戻してある
        if unescape(rawname) != n.get("name"):   # 引き当てが外れたら使わない（見た目の名前のまま）
            rawname = n.get("name")
        nodes = [{"ref": d.get("ref"), "pin": d.get("pin"), "name": d.get("pinfunction") or "", "type": d.get("pintype") or ""}
                 for d in n.iter("node")]
        nets.append({"name": n.get("name"), "code": int(n.get("code")), "nodes": nodes})
        for d in nodes:
            c = comps.get(d["ref"])
            if not c:
                continue
            pin = next((p for p in c["pins"] if p["number"] == d["pin"]), None)
            if pin is None:
                pin = {"number": d["pin"], "name": d["name"], "type": d["type"], "net": None}
                c["pins"].append(pin)
            pin["net"] = n.get("name")
            if raw:
                pin["net_raw"] = rawname
    return {"source": "schematic", "file": sch, "components": list(comps.values()), "nets": nets}


def _fp_props(f):
    """部品の属性（回路図の kicadxml の property と同じ名前で。値は空）"""
    props = {}
    for name, meth in (("exclude_from_bom", "IsExcludedFromBOM"), ("dnp", "IsDNP")):
        try:
            if getattr(f, meth)():
                props[name] = ""
        except AttributeError:
            pass
    return props


def from_pcb(pcb, board=None, raw=False):
    import pcbnew
    import kwork
    b = board or kwork.open_board(pcb)
    comps, nets = [], {}
    for f in b.GetFootprints():
        fields = {fl.GetName(): fl.GetText() for fl in f.GetFields()}
        pins = []
        for p in f.Pads():
            num = p.GetNumber()
            net = unescape(p.GetNetname()) or None
            pin = {"number": num, "name": p.GetPinFunction(), "type": p.GetPinType(), "net": net}
            if raw:
                pin["net_raw"] = p.GetNetname() or None
            pins.append(pin)
            if net and num:
                nets.setdefault(net, []).append({"ref": f.GetReference(), "pin": num, "name": pin["name"], "type": pin["type"]})
        pos = f.GetPosition()
        comps.append({"ref": f.GetReference(), "value": f.GetValue(), "footprint": f.GetFPIDAsString(),
                      "side": "bottom" if f.IsFlipped() else "top",
                      "position": [round(pcbnew.ToMM(pos.x), 4), round(pcbnew.ToMM(pos.y), 4)],
                      "rotation": round(f.GetOrientationDegrees(), 3),
                      "fields": fields, "pins": pins, "properties": _fp_props(f)})
    codes = {}
    for name, ni in b.GetNetsByName().items():
        codes[unescape(str(name))] = ni.GetNetCode()
    out = [{"name": n, "code": codes.get(n), "nodes": sorted(v, key=lambda d: (d["ref"], d["pin"]))} for n, v in nets.items()]
    out.sort(key=lambda n: (n["code"] is None, n["code"] or 0, n["name"]))
    return {"source": "board", "file": pcb, "components": comps, "nets": out}


def main():
    ap = argparse.ArgumentParser(prog="kicad-plus netlist", description="回路図・基板のネットリストを JSON に")
    ap.add_argument("file", help=".kicad_sch か .kicad_pcb(.kicad_pro なら同じ名前の回路図)")
    ap.add_argument("--json", action="store_true", help="JSON で出す")
    ap.add_argument("-o", "--output", help="JSON を書くファイル(--json の代わりに)")
    a = ap.parse_args()
    f = a.file
    if f.endswith(".kicad_pro"):
        f = f[:-len(".kicad_pro")] + ".kicad_sch"
    if not Path(f).is_file():
        print(f"ファイルがない: {f}", file=sys.stderr)
        sys.exit(2)   # 読めない基板と同じ番号（kwork.open_board）
    d = from_pcb(f) if f.endswith(".kicad_pcb") else from_sch(f)
    if a.output:
        Path(a.output).write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return 0
    print(f"{'回路図' if d['source'] == 'schematic' else '基板'}: 部品 {len(d['components'])}、ネット {len(d['nets'])}")
    for n in d["nets"]:
        print(f"  {n['name']}: " + " ".join(f"{x['ref']}.{x['pin']}" for x in n["nodes"]))
    if a.output:
        print(f"→ {a.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
