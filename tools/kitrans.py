"""KiCad の英語の説明文を、KiCad 自身の日本語の翻訳(kicad.mo)で日本語にする

DRC・ERC の JSON の description は、kicad-cli を英語の環境で動かすと英語になる(日本語の環境なら
KiCad が最初から日本語で出す)。機械が読む英語は残し、人が読む「説明」を横に足すために使う
(試用レポート 2026-12 の K11)。自前の訳語は作らない: 訳は KiCad の翻訳そのもの。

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


def _one(text):
    """1 つの文を訳す。訳せなければ None"""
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
    if not text or not catalog() or not text.isascii():
        return None
    whole = _one(text)
    if whole:
        return whole
    # 「題 (細目; 細目)」: KiCad の DRC は題のあとに括弧で細目を足す
    m = re.match(r"^(.*?) \((.*)\)$", text, re.S)
    if m:
        head = _one(m.group(1))
        parts = [p.strip() for p in m.group(2).split(";")]
        tparts = [_one(p) or p for p in parts]
        if head or any(t != p for t, p in zip(tparts, parts)):
            return f"{head or m.group(1)}({'; '.join(tparts)})"
    return None


def _ja(text):
    """日本語の環境では KiCad が最初から日本語で出すので、それをそのまま「説明」に"""
    if text and not text.isascii():
        return text
    return translate(text)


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
