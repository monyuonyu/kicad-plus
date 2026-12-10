#!/bin/bash
# ksim の手順ファイルの書き方（試用のレポート）: 例題 examples/rc の回路図（R1・C1）で
#   1. dc の電源の名前は大文字でも（VIN）[[sources]] の名前だけでも（In）通る
#   2. dc 掃引で電源の電流 i(IN)
#   3. [extra] の素子の電流 i(RLOAD)（@rload[i] に読み替える）、部品番号は小文字でも i(r1)
#   4. [extra] の素子の名前が回路図から作る素子（R1 → RR1）とぶつかると、計算の前にどれとどれかを言って止める
#   5. ngspice が回路を読めない・dc の電源が無いときは ngspice の言葉を出す（「no such vector」だけにしない）
#   6. 手順の [ratings]（file と ref）で定格を足す・上書きする
# 使い方: bash ksim_runfile_test.sh <tools/ksim> <作業フォルダ>   成功なら最後に ok
set -u
K=$1; d=$2
rm -rf "$d" && mkdir -p "$d" && cp "$K/examples/rc/rc.kicad_sch" "$d/" || exit 1
cd "$d" || exit 1
base() {  # $1 = dc の行
  cat <<EOF
title = "ksim の書き方の試験"
schematic = "rc.kicad_sch"
[analysis]
dc = "$1"
[[sources]]
name = "IN"
plus = "/VIN"
minus = "GND"
value = "DC 0"
[extra]
spice = """
RLOAD {net:/VOUT} 0 1k
"""
[[measure]]
name = "out"
signal = "v(/VOUT)"
kind = "final"
[[measure]]
name = "iin"
signal = "i(IN)"
kind = "final"
[[measure]]
name = "iload"
signal = "i(RLOAD)"
kind = "final"
[[measure]]
name = "ir1"
signal = "i(r1)"
kind = "final"
EOF
}
fail() { echo "NG: $*"; exit 1; }
base "VIN 0 5 0.5" > up.toml
kicad-plus sim run up.toml --out o_up > up.log 2>&1 || fail "大文字の dc（$(tail -3 up.log)）"
grep -q 'out: 2.5 *$' up.log && grep -q 'iin: -2.5 m' up.log && grep -q 'iload: 2.5 m' up.log && grep -q 'ir1: 2.5 m' up.log \
  || fail "dc の値（$(grep -E 'out|iin|iload|ir1' up.log)）"
base "In 0 5 0.5" > name.toml
kicad-plus sim run name.toml --out o_name > name.log 2>&1 && grep -q 'iin: -2.5 m' name.log || fail "[[sources]] の名前だけの dc"
base "VIN 0 5 0.5" | sed 's/^RLOAD /RR1 /; s/i(RLOAD)/i(IN)/' > dup.toml
kicad-plus sim run dup.toml --out o_dup > dup.log 2>&1; [ $? -ne 0 ] || fail "名前の重なりで止まらない"
grep -q 'rr1: 回路図 「RR1 ' dup.log && grep -q '\[extra\] 「RR1 ' dup.log && ! grep -q 'no such vector' dup.log || fail "名前の重なりの説明（$(cat dup.log)）"
base "VXX 0 5 0.5" > nosrc.toml
kicad-plus sim run nosrc.toml --out o_nosrc > nosrc.log 2>&1; [ $? -ne 0 ] && grep -q 'vxx.* is not in the circuit' nosrc.log || fail "dc の電源が無い（$(cat nosrc.log)）"
base "VIN 0 5 0.5" | sed 's/^RLOAD {net:\/VOUT} 0 1k/&\nQBAD a b/' > parse.toml
kicad-plus sim run parse.toml --out o_parse > parse.log 2>&1; [ $? -ne 0 ] && grep -q '回路を読めなかった' parse.log && grep -q 'could not find a valid modelname' parse.log \
  || fail "回路を読めない（$(cat parse.log)）"
printf '[rating."1k"]\nv = 40\nsrc = "my の表"\n' > my.toml
{ base "VIN 0 5 0.5"; printf '[ratings]\nfile = "my.toml"\n[ratings.ref.C1]\nv = 3\nsrc = "試しの定格"\n'; } > rt.toml
kicad-plus sim run rt.toml --out o_rt > rt.log 2>&1; grep -q '| R1 | 1k | 電圧 | 2.5 V | 40 V ' o_rt/結果.md && grep -q '| C1 | .* | 3 V | ' o_rt/結果.md \
  && grep -q '未判定 0 部品' rt.log && grep -q '試しの定格' o_rt/結果.md || fail "[ratings]（$(grep -E 'R1|C1' o_rt/結果.md)）"
{ base "VIN 0 5 0.5"; printf '[ratings]\nfile = "nope.toml"\n'; } > rt_bad.toml
kicad-plus sim run rt_bad.toml --out o_rtbad > rtbad.log 2>&1; [ $? -ne 0 ] && grep -q 'nope.toml' rtbad.log && ! grep -q Traceback rtbad.log || fail "[ratings] の無いファイル"
echo ok
