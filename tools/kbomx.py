#!/usr/bin/env python3
"""
kbomx: 部品の欄から部品表を書き出す（kicad-plus bom export。2026-12-09）

  kicad-plus bom export <回路図|基板> [-o 部品表.xlsx] [-o 部品表.csv] [--check-urls] [--strict] [--json]
  kicad-plus bom export <回路図|基板> --format jlcpcb [-o BOM.csv]

回路図の部品の欄（型番・購入先・URL・単価など）から、同じ部品をまとめた部品表を xlsx と CSV に書く。
購入先の情報を別の JSON に持たなくてよい（二重管理をなくす。現場のレポート 2026-12-09 の KiCad 4）。
-o を省くと <設計の名前>_部品表.xlsx と .csv の両方。-o は何度でも（拡張子で形を決める）。
店のページを読みに行くことはしない（値段・在庫は欄に書いた物を使う）。
--check-urls で URL が開けるかだけを確かめる（既定はしない。HEAD、だめなら GET の先頭だけ）。

読む欄（大文字小文字は区別しない。最初に見つかった物）:
  型番      MPN・型番・品番・メーカー型番・Manufacturer_Part_Number・Part Number・P/N
  メーカー  Manufacturer・メーカー・Mfr
  購入先    Supplier・購入先・Vendor・Distributor・仕入先
  購入先の品番  Supplier Part・購入先の品番・通販コード・LCSC・Digikey・Mouser
  URL       URL・購入URL・購入先URL・Supplier URL・Link・リンク（Datasheet は使わない）
  単価      単価・Price・Unit Price・UnitPrice・価格（「¥120」「120円」「$0.35」「0.35米ドル」も読む。1 個の値段と
            決められない「100円/10個」「1K」「1.5〜3」は合計に入れず、「単価を読めない」に出す）
  数量      数量・Qty（1 部品で何個使うか。無ければ 1）
除くもの: 電源の記号（#PWR など）、「部品表から除外」「実装しない（DNP）」の部品（数は表示する）。
まとめ方: 値・フットプリント・型番・メーカー・購入先・購入先の品番・URL・単価が同じ部品を 1 行に。
足りない欄（型番・購入先・URL・単価）は行の「足りない欄」と最後の一覧に出す（--strict で終了コード 1）。
--format jlcpcb: JLCPCB の実装の部品表（Comment, Designator, Footprint, LCSC Part #）。LCSC の品番は欄 LCSC・
  LCSC Part・JLCPCB Part など、無ければ購入先が LCSC・JLCPCB のときの購入先の品番。無い部品は一覧に出す。
"""
import argparse
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
import csv
import json
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import knetlist  # noqa: E402
import xlsxw  # noqa: E402

FIELDS = {
    "mpn": ("MPN", "型番", "品番", "メーカー型番", "メーカー品番", "Manufacturer_Part_Number", "Manufacturer Part Number",
            "PartNumber", "Part Number", "Part_Number", "P/N"),
    "manufacturer": ("Manufacturer", "メーカー", "Mfr", "MFR", "製造元"),
    "supplier": ("Supplier", "購入先", "Vendor", "Distributor", "仕入先", "購入店"),
    "supplier_pn": ("Supplier Part", "Supplier_Part", "Supplier PN", "Supplier_PN", "Supplier Part Number", "購入先の品番",
                    "購入先品番", "通販コード", "LCSC", "LCSC Part", "LCSC Part #", "LCSC_Part", "Digikey", "DigiKey_PN", "Mouser"),
    "url": ("URL", "購入URL", "購入先URL", "購入先 URL", "Supplier URL", "Supplier_URL", "Link", "リンク", "Purchase URL", "Buy"),
    "price": ("単価", "Price", "Unit Price", "UnitPrice", "Unit_Price", "価格", "Cost"),
    "qty": ("数量", "Qty", "Quantity", "個数"),
}
NEED = (("mpn", "型番"), ("supplier", "購入先"), ("url", "URL"), ("price", "単価"))
UNREAD = "単価を読めない"
LCSC_FIELDS = ("LCSC", "LCSC Part", "LCSC Part #", "LCSC_Part", "LCSC Part Number", "LCSC_PN", "JLCPCB Part", "JLC", "JLCPCB")
HEAD = ["No", "部品番号", "数量", "値", "フットプリント", "型番", "メーカー", "購入先", "購入先の品番", "URL", "単価", "通貨", "小計", "足りない欄"]


def field(fields, key):
    low = {k.strip().lower(): v for k, v in fields.items()}
    for name in FIELDS[key]:
        v = low.get(name.lower())
        if v is not None and v.strip() and v.strip() != "~":
            return v.strip()
    return ""


CURRENCY = (("JPY", r"[¥]|円|JPY|日本円"), ("USD", r"US\$|\$|USD|米ドル|ドル"), ("EUR", r"€|EUR|ユーロ"),
            ("CNY", r"CNY|RMB|人民元|元"))
MONEY = "|".join(p for _, p in CURRENCY)
# 1 個あたりと分かる書き添え（「/個」「(税込)」など）は値を変えないので許す。「/10個」「1K」「1.5〜3」は読めないに数える
PRICE = re.compile(rf"(?:約|@)?(?P<pre>{MONEY})?(?P<n>\d+(?:\.\d+)?|\.\d+)(?P<post>{MONEY})?(?:/(?:1?個|本|枚|pcs?|ea))?"
                   r"(?:\(?税(?:込|抜|別)(?:み|き)?\)?)?", re.I)


def parse_price(text):
    """'¥1,200' '120円' '$0.35' '0.35 USD' '0.1米ドル' '12.5' → (数, 通貨)。
    読めない書き方（'100円/10個'・'1K'・'1.5〜3'）は (None, '')。頭の数だけ拾うと、違う値段で合計してしまう"""
    t = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)
    m = PRICE.fullmatch(t)
    if not m:
        return None, ""
    seen = {cur for part in (m["pre"], m["post"]) if part for cur, p in CURRENCY if re.fullmatch(p, part, re.I)}
    if len(seen) > 1:   # 「$100円」
        return None, ""
    v = float(m["n"])
    return (int(v) if v == int(v) else v), (seen.pop() if seen else "")


def ref_key(ref):
    m = re.match(r"([^\d]*)(\d*)(.*)", ref)
    return (m.group(1), int(m.group(2) or 0), m.group(3))


def collapse(refs):
    """['R1','R2','R3','R5'] → 'R1-R3, R5'（kicad-plus bom check の部品表の読み方と同じ書き方）"""
    out, run = [], []
    for r in sorted(refs, key=ref_key):
        p, n, rest = ref_key(r)
        if run and not rest and run[-1][0] == p and run[-1][1] == n - 1 and not run[-1][2]:
            run.append((p, n, rest, r))
            continue
        if run:
            out.append(run)
        run = [(p, n, rest, r)]
    if run:
        out.append(run)
    return ", ".join(", ".join(x[3] for x in g) if len(g) < 3 else f"{g[0][3]}-{g[-1][3]}" for g in out)


def load(design):
    src = str(design)
    data = knetlist.from_pcb(src) if src.endswith(".kicad_pcb") else knetlist.from_sch(src)
    return data


def build(data, default_currency="JPY"):
    groups, excluded, dnp, bad_qty = {}, [], [], []
    for c in data["components"]:
        ref = c["ref"]
        if ref.startswith("#"):
            continue
        props = c.get("properties") or {}
        if "dnp" in props:
            dnp.append(ref)
            continue
        if "exclude_from_bom" in props:
            excluded.append(ref)
            continue
        f = c.get("fields") or {}
        row = {k: field(f, k) for k in FIELDS}
        row["value"] = c.get("value", "")
        row["footprint"] = c.get("footprint", "") or f.get("Footprint", "")
        price, cur = parse_price(row["price"])
        row["price_num"], row["currency"] = price, (cur or (default_currency if price is not None else ""))
        try:
            n = float(unicodedata.normalize("NFKC", row["qty"])) if row["qty"] else 1.0
            if not 0 < n < 1e9:
                raise ValueError
        except ValueError:
            n = 1.0
            bad_qty.append({"ref": ref, "text": row["qty"]})
        key = tuple(row[k] for k in ("value", "footprint", "mpn", "manufacturer", "supplier", "supplier_pn", "url", "price"))
        g = groups.setdefault(key, dict(row, refs=[], quantity=0.0))
        g["refs"].append(ref)
        g["quantity"] += n
    lines = sorted(groups.values(), key=lambda g: ref_key(sorted(g["refs"], key=ref_key)[0]))
    for g in lines:
        g["refs"] = sorted(g["refs"], key=ref_key)
        g["quantity"] = int(g["quantity"]) if g["quantity"] == int(g["quantity"]) else g["quantity"]
        if g["price_num"] is not None:
            sub = round(g["price_num"] * g["quantity"], 4)
            g["subtotal"] = int(sub) if sub == int(sub) else sub
        else:
            g["subtotal"] = None
        g["missing"] = [label for key, label in NEED if not g[key]]
        if g["price"] and g["price_num"] is None:
            g["missing"].append(UNREAD)
    return {"lines": lines, "bad_quantity": bad_qty, "excluded": sorted(excluded, key=ref_key), "dnp": sorted(dnp, key=ref_key)}


def check_url(url, timeout=10):
    """URL が開けるか（状態コード）。店のページの中身は読まない"""
    if not re.match(r"https?://", url, re.I):
        return {"url": url, "ok": False, "status": None, "error": "http(s) ではない"}
    headers = {"User-Agent": "kicad-plus-bom-url-check/1"}
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=method, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                if method == "GET":
                    r.read(1024)
                return {"url": url, "ok": 200 <= r.status < 400, "status": r.status, "final_url": r.geturl()}
        except urllib.error.HTTPError as e:
            if method == "HEAD" and e.code in (403, 405, 501):   # HEAD を受けない店がある
                continue
            return {"url": url, "ok": False, "status": e.code, "error": str(e.reason)}
        except Exception as e:   # noqa: BLE001  名前が引けない・時間切れなど
            if method == "HEAD":
                continue
            return {"url": url, "ok": False, "status": None, "error": str(e)[:200]}
    return {"url": url, "ok": False, "status": None, "error": "?"}


def table(bom, url_status=None):
    rows = [HEAD + (["URL の確認"] if url_status is not None else [])]
    for i, g in enumerate(bom["lines"], 1):
        r = i + 1
        sub = {"f": f"C{r}*K{r}", "v": g["subtotal"]} if g["subtotal"] is not None else None
        row = [i, collapse(g["refs"]), g["quantity"], g["value"], g["footprint"], g["mpn"], g["manufacturer"], g["supplier"],
               g["supplier_pn"], g["url"], g["price_num"] if g["price_num"] is not None else (g["price"] or None),
               g["currency"], sub, "・".join(g["missing"])]
        if url_status is not None:
            st = url_status.get(g["url"])
            row.append("" if not g["url"] else ("OK" if st and st["ok"] else f"開けない（{(st or {}).get('status') or (st or {}).get('error', '?')}）"))
        rows.append(row)
    return rows


def totals(bom):
    t = {}
    for g in bom["lines"]:
        if g["subtotal"] is not None:
            t[g["currency"]] = round(t.get(g["currency"], 0) + g["subtotal"], 4)
    return t


def write_outputs(bom, outs, url_status=None):
    rows = table(bom, url_status)
    tot = totals(bom)
    written = []
    for o in outs:
        o = Path(o)
        o.parent.mkdir(parents=True, exist_ok=True)
        if o.suffix.lower() == ".csv":
            with open(o, "w", encoding="utf-8-sig", newline="") as f:   # Excel で文字化けしないように BOM 付き
                w = csv.writer(f)
                for r in rows:
                    w.writerow(["" if v is None else (v["v"] if isinstance(v, dict) else v) for v in r])
                for cur, v in tot.items():
                    w.writerow(["", "合計", "", "", "", "", "", "", "", "", "", cur, v, ""])
        else:
            xrows = rows + [["", "合計", "", "", "", "", "", "", "", "", "", cur,
                             {"f": f'SUMIF(L2:L{len(rows)},"{cur}",M2:M{len(rows)})', "v": v}, ""] for cur, v in tot.items()]
            xlsxw.write(o, xrows, sheet="部品表", widths=[5, 22, 6, 14, 30, 22, 14, 12, 16, 40, 9, 6, 10, 18, 14],
                        number_formats={2: "0", 10: "#,##0.###", 12: "#,##0.##"})
        written.append(str(o))
    return written


def lcsc(fields):
    low = {k.strip().lower(): v.strip() for k, v in fields.items() if v and v.strip() not in ("", "~")}
    for n in LCSC_FIELDS:
        if low.get(n.lower()):
            return low[n.lower()]
    # 購入先が LCSC・JLCPCB なら、購入先の品番を使う
    if re.search(r"lcsc|jlc", field(fields, "supplier"), re.I):
        return field(fields, "supplier_pn")
    return ""


def jlcpcb_rows(data):
    """JLCPCB の部品表（Comment, Designator, Footprint, LCSC Part #）。値・フットプリント・LCSC の品番が同じ部品を 1 行に"""
    groups, no_lcsc = {}, []
    for c in data["components"]:
        props = c.get("properties") or {}
        if c["ref"].startswith("#") or "dnp" in props or "exclude_from_bom" in props:
            continue
        f = c.get("fields") or {}
        fp = (c.get("footprint") or f.get("Footprint", "")).split(":")[-1]
        code = lcsc(f)
        if not code:
            no_lcsc.append(c["ref"])
        groups.setdefault((c.get("value", ""), fp, code), []).append(c["ref"])
    rows = [["Comment", "Designator", "Footprint", "LCSC Part #"]]
    for (val, fp, code), refs in sorted(groups.items(), key=lambda kv: ref_key(sorted(kv[1], key=ref_key)[0])):
        rows.append([val, ",".join(sorted(refs, key=ref_key)), fp, code])
    return rows, sorted(no_lcsc, key=ref_key)


def run_jlcpcb(a, design, data):
    rows, no_lcsc = jlcpcb_rows(data)
    outs = a.output or [str(design.with_name(design.stem + "_BOM_JLCPCB.csv"))]
    for o in outs:
        o = Path(o)
        if o.suffix.lower() == ".xlsx":
            xlsxw.write(o, rows, sheet="BOM", widths=[18, 40, 30, 14])
        else:
            with open(o, "w", encoding="utf-8", newline="") as f:
                csv.writer(f).writerows(rows)
    res = {"design": str(design), "format": "jlcpcb", "lines": len(rows) - 1, "no_lcsc": no_lcsc,
           "excluded": sorted((c["ref"] for c in data["components"] if "exclude_from_bom" in (c.get("properties") or {})), key=ref_key), "written": outs}
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(f"JLCPCB の部品表: {len(rows) - 1} 行")
        if no_lcsc:
            print(f"  LCSC の品番（欄 LCSC など）が無い部品 {len(no_lcsc)} 個: " + collapse(no_lcsc)
                  + "（JLCPCB の発注画面で選ぶか、欄に書く）")
        for w in outs:
            print(f"→ {w}")
    return 1 if a.strict and no_lcsc else 0


def run(a):
    design = Path(a.design)
    if not design.is_file():
        print(f"回路図・基板がない: {design}", file=sys.stderr)
        return 2
    if a.format == "jlcpcb":
        return run_jlcpcb(a, design, load(design))
    outs = a.output or [str(design.with_name(design.stem + "_部品表.xlsx")), str(design.with_name(design.stem + "_部品表.csv"))]
    bad = [o for o in outs if Path(o).suffix.lower() not in (".xlsx", ".csv")]
    if bad:
        print(f"-o の拡張子は .xlsx か .csv: {', '.join(bad)}", file=sys.stderr)
        return 2
    bom = build(load(design), a.currency)
    url_status = None
    if a.check_urls:
        urls = sorted({g["url"] for g in bom["lines"] if g["url"]})
        with ThreadPoolExecutor(max_workers=6) as ex:
            url_status = {r["url"]: r for r in ex.map(check_url, urls)}
    written = write_outputs(bom, outs, url_status)
    missing = {label: [collapse(g["refs"]) for g in bom["lines"] if label in g["missing"]] for _, label in NEED}
    unread = [{"refs": collapse(g["refs"]), "text": g["price"]} for g in bom["lines"] if UNREAD in g["missing"]]
    res = {"design": str(design), "lines": bom["lines"], "totals": totals(bom), "excluded": bom["excluded"], "dnp": bom["dnp"],
           "missing": missing, "unread_price": unread, "bad_quantity": bom["bad_quantity"], "written": written,
           "url_check": list(url_status.values()) if url_status is not None else None}
    rc = 1 if a.strict and (any(missing.values()) or unread or bom["bad_quantity"]) else 0
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return rc
    nparts = sum(len(g["refs"]) for g in bom["lines"])
    print(f"部品表: {len(bom['lines'])} 行（部品 {nparts} 個）"
          + (f"、部品表から除外 {len(bom['excluded'])} 個" if bom["excluded"] else "")
          + (f"、実装しない（DNP）{len(bom['dnp'])} 個" if bom["dnp"] else ""))
    if res["totals"]:
        priced = sum(1 for g in bom["lines"] if g["subtotal"] is not None)
        print("合計: " + "、".join(f"{v:,.2f} {cur}" for cur, v in res["totals"].items())
              + (f"（単価のある {priced} 行だけ）" if priced < len(bom["lines"]) else ""))
    for label, refs in missing.items():
        if refs:
            print(f"  欄が無い（{label}）: {len(refs)} 行: " + " / ".join(refs[:10]) + (" …" if len(refs) > 10 else ""))
    for u in unread:
        print(f"  ! 単価を読めない: {u['refs']}「{u['text']}」（合計に入れていない。1 個の値段を「120円」「$0.35」のように書く）")
    for u in bom["bad_quantity"]:
        print(f"  ! 数量を読めない: {u['ref']}「{u['text']}」（1 個として数えた）")
    if url_status is not None:
        ng = [r for r in url_status.values() if not r["ok"]]
        print(f"URL の確認: {len(url_status)} 件、開けない {len(ng)} 件")
        for r in ng:
            print(f"  ! {r['url']}  {r.get('status') or r.get('error')}")
    for w in written:
        print(f"→ {w}")
    return rc


def add_parser(sub):
    e = sub.add_parser("export", help="部品の欄（型番・購入先・URL・単価）から部品表を xlsx・CSV に",
                       formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    e.add_argument("design", help="回路図（.kicad_sch）か基板（.kicad_pcb）")
    e.add_argument("-o", "--output", action="append", help="書き出すファイル（.xlsx か .csv。何度でも）")
    e.add_argument("--check-urls", action="store_true", help="URL が開けるかを確かめる（ネットにつなぐ。既定はしない）")
    e.add_argument("--currency", default="JPY", help="単価に通貨の印が無いときの通貨（既定 JPY）")
    e.add_argument("--strict", action="store_true", help="足りない欄があれば終了コード 1")
    e.add_argument("--format", choices=["default", "jlcpcb"], default="default",
                   help="jlcpcb: JLCPCB の実装の部品表(Comment, Designator, Footprint, LCSC Part #。既定 <名前>_BOM_JLCPCB.csv)")
    e.add_argument("--json", action="store_true")
    return e
