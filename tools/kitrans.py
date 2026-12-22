"""KiCad の英語の説明文を、KiCad 自身の日本語の翻訳(kicad.mo)で日本語にする

DRC・ERC の JSON の description は、kicad-cli を英語の環境で動かすと英語になる(日本語の環境なら
KiCad が最初から日本語で出す)。機械が読む英語は残し、人が読む「説明」を横に足すために使う
(試用レポート 2026-12 の K11)。訳は KiCad の翻訳を先に使い、そこに無い文だけ OWN で補う。

- 翻訳のありか: <改良版のビルド>/translation/ja/kicad.mo(配布版に同梱)→ 本家の KiCad の
  /usr/share/kicad/internat/ja/kicad.mo。どちらも無ければ訳さない(None を返す)
- 訳し方: 文全体 → 書式つきの原文(%s・%d・%.4f など)に当てはめて値を差し込む →
  「題 (細目; 細目)」に分けて部分ごと。訳の無い部分は英語のまま残す
"""
import gettext
import os
import re
from pathlib import Path

_CAT = None
_FMT = None
# KiCad の翻訳に無い文(10.0.6 で確かめた)。値は \1 の形で差し込む
OWN = [(re.compile("^" + a + "$", re.S), b) for a, b in (
    (r"Zone (\[.*\]) on (.+), priority (\d+)", r"ベタ \1（\2、優先度 \3）"),
    (r"Zone (\[.*\]) on (.+)", r"ベタ \1（\2）"),
    (r"PTH pad (\S*) (\[.*\]) of (.+)", r"\3 のめっき穴のパッド \1 \2"),
    (r"NPTH pad of (.+)", r"\1 のめっき無しの穴"),
    (r"Pad (\S*) (\[.*\]) of (\S+) on (.+)", r"\3 のパッド \1 \2（\4）"),
    (r"Via (\[.*\]) on (.+)", r"ビア \1（\2）"),
    (r"Track (\[.*\]) on (.+), length (.+)", r"配線 \1（\2、長さ \3）"),
    (r"Track \(arc\) (\[.*\]) on (.+), length (.+)", r"円弧の配線 \1（\2、長さ \3）"),
    (r"Footprint (\S+)", r"部品 \1"),
    (r"Segment on (.+)", r"線（\1）"),
    (r"Line on (.+)", r"線（\1）"),
    (r"(?:Rectangle|Rect) on (.+)", r"四角（\1）"),
    (r"Circle on (.+)", r"円（\1）"),
    (r"Arc on (.+)", r"円弧（\1）"),
    (r"Polygon on (.+)", r"多角形（\1）"),
    (r"Text '(.*)' on (.+)", r"文字「\1」（\2）"),
    (r"PCB Text '(.*)' on (.+)", r"文字「\1」（\2）"),
    (r"Reference '(.*)'", r"部品番号「\1」"),
    (r"Value '(.*)'", r"値「\1」"),
    (r"Items shorting two nets \(nets (.+) and (.+)\)", r"\1 と \2 が 1 つになった（短絡）"),
    (r"Missing footprint (.+)", r"基板に無い部品 \1"),
    (r"Extra footprint", r"回路図に無い部品"),
    (r"Symbol (\S+) Pin (\S+) \[(.*)\]", r"\1 の端子 \2（\3）"),
    (r"(?:Global |Hierarchical )?Label '(.*)'", r"ラベル「\1」"),
    (r"(Horizontal|Vertical) Wire, length (.+)", r"線（長さ \2）"),
    (r"layer (.+)", r"\1"),
    (r"not a closed shape", r"線が閉じていない"),
    (r"([\d.]+ ?\w*) gap", r"すき間 \1"),
    (r"actual (.+)", r"いまは \1"),
    (r"(.*?) ?min spoke count (\d+)", r"橋は \2 本以上（\1）"),
    (r"(.*?) ?custom spoke count (\d+)", r"橋は \2 本（\1）"),
    (r"(\d+) spokes connected to isolated island", r"橋 \1 本は、どこにもつながらない島につながっている"),
    (r"nets (.+) and (.+)", r"\1 と \2"),
    (r"(.*?) ?clearance (-?[\d.]+ ?\w*)", r"決まりは \2 以上（\1）"),
    (r"(.*?) ?min(?:imum)? (?:\w+ )*?(-?[\d.]+ ?\w*)", r"決まりは \2 以上（\1）"),
    (r"(.*?) ?max(?:imum)? (?:\w+ )*?(-?[\d.]+ ?\w*)", r"決まりは \2 以下（\1）"),
    (r"\(?no edges found on Edge\.Cuts layer\)?", r"Edge.Cuts の層に線が無い"),
)]
SPEC = re.compile(r"%(?:\d+\$)?[-+ #0]*\d*(?:\.\d+)?(?:l|ll|h|z)?[sdifgu]")


def catalog():
    """{英語: 日本語}。翻訳が無ければ {}"""
    global _CAT
    if _CAT is not None:
        return _CAT
    _CAT = {}
    build = os.environ.get("KICAD_LOCAL_BUILD", "")
    for mo in (Path(build) / "translation" / "ja" / "kicad.mo" if build else None,
               Path("/usr/share/kicad/internat/ja/kicad.mo")):
        if mo and mo.is_file():
            try:
                with open(mo, "rb") as f:
                    cat = gettext.GNUTranslations(f)._catalog
            except (OSError, gettext.error):
                continue
            _CAT = {k: v for k, v in cat.items() if isinstance(k, str) and k and isinstance(v, str) and v}
            break
    return _CAT


def _formats():
    """書式つきの原文 → (正規表現, 訳)。短い一般的な原文(「%s」だけなど)は誤訳のもとなので除く"""
    global _FMT
    if _FMT is not None:
        return _FMT
    _FMT = []
    for en, ja in catalog().items():
        if "%" not in en or "\n" in en:
            continue
        specs = SPEC.findall(en)
        if not specs or len(SPEC.sub("", en).strip()) < 6:
            continue
        if any("$" in s for s in SPEC.findall(ja)) or len(SPEC.findall(ja)) != len(specs):
            continue   # 並べ替えた訳は扱わない(値の順がずれる)
        pat = ""
        pos = 0
        for m in SPEC.finditer(en):
            pat += re.escape(en[pos:m.start()]) + "(.+?)"
            pos = m.end()
        pat += re.escape(en[pos:])
        _FMT.append((re.compile("^" + pat + "$", re.S), ja))
    _FMT.sort(key=lambda x: -len(x[0].pattern))   # 長い(具体的な)原文を先に
    return _FMT


def _fill(ja, values):
    out, i = "", 0
    pos = 0
    for m in SPEC.finditer(ja):
        out += ja[pos:m.start()] + (values[i] if i < len(values) else m.group(0))
        i += 1
        pos = m.end()
    return out + ja[pos:]


def _source(m):
    """決まりの出どころ（KiCad の GetName。訳されない）を日本語に"""
    t = m.group(1).strip()
    r = re.match(r"(netclass|rule) '(.*)'$", t)
    if r:
        return f"（{'ネットクラス' if r.group(1) == 'netclass' else 'ルール'} {r.group(2)}）"
    if t.startswith("board setup constraints"):
        return "（基板の設定）"
    return {"": "", "zone": "（ベタの設定）", "pad": "（パッドの設定）", "footprint": "（部品の設定）", "local": "（その場の設定）"}.get(t, f"（{t}）")


def _own(text):
    for rx, ja in OWN:
        m = rx.match(text)
        if m:
            out = m.expand(ja)
            return re.sub(r"（([^（）]*)）$", _source, out) if out.startswith(("決まり", "橋は")) else out
    return None


def _one(text):
    """1 つの文を訳す。訳せなければ None"""
    own = _own(text)
    if own:
        return own
    cat = catalog()
    if text in cat:
        return cat[text]
    for rx, ja in _formats():
        m = rx.match(text)
        if m:
            return _fill(ja, list(m.groups()))
    return None


def translate(text):
    """英語の説明文 → 日本語。翻訳が無い・訳せる部分が無いときは None(英語のまま使う)"""
    if not text:
        return None
    whole = _one(text)
    if whole:
        return whole
    # 「題 (細目; 細目)」: KiCad の DRC は題のあとに括弧で細目を足す（「題 (細目) (細目)」もある）
    text = text.replace(") (", "; ")
    m = re.match(r"^(.*?) \((.*)\)$", text, re.S)
    if m:
        head = _one(m.group(1))
        parts = [p.strip() for p in m.group(2).split(";")]
        tparts = [_one(p) or p for p in parts]
        if head or any(t != p for t, p in zip(tparts, parts)):
            return f"{head or m.group(1)}（{'、'.join(tparts)}）"
    return None


def _ja(text):
    """日本語の環境では KiCad が最初から日本語で出すので、それをそのまま「説明」に"""
    t = translate(text)
    return t or (text if text and not text.isascii() else None)


def japanese(text):
    """人に見せる文: 訳があれば訳、無ければ元の文のまま"""
    return _ja(text) or text or ""


def add_japanese(items, key="description", out="説明"):
    """JSON の項目(と items の中)に「説明」を足す。足した数を返す"""
    n = 0
    for v in items:
        t = _ja(v.get(key, ""))
        if t:
            v[out] = t
            n += 1
        for it in v.get("items", []) or []:
            t = _ja(it.get(key, ""))
            if t:
                it[out] = t
                n += 1
    return n
