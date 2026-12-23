#!/bin/bash
# 失敗を失敗と言うか・元の物を壊さないかの試験（regress.sh から 1 件ずつ呼ぶ。test/ で走らせる）
#   bash tests/failures_test.sh <試験の名前>     通れば終了コード 0
# 作業の場所は now/失敗/<試験の名前> 1（日本語と空白を含む道筋で確かめる）
set -u
name=$1
top=$PWD
export KICAD_LOCAL_HOME=${KICAD_LOCAL_HOME:-$(cd .. && pwd)} PATH="${KICAD_LOCAL_HOME:-$(cd .. && pwd)}/bin:$PATH"
W="$top/now/失敗/$name 1"
rm -rf "$W"; mkdir -p "$W"
die() { echo "NG: $*" >&2; exit 1; }
rc_is() {  # 期待する終了コード 命令...（出力は $W/log に）
  local want=$1 rc; shift
  timeout 300 "$@" > "$W/log" 2>&1 < /dev/null; rc=$?
  ! grep -q Traceback "$W/log" || { cat "$W/log" >&2; die "Traceback: $*"; }
  [ "$rc" -eq "$want" ] || { tail -20 "$W/log" >&2; die "終了コード $rc（$want のはず）: $*"; }
}
said() { grep -q -- "$1" "$W/log" || { tail -20 "$W/log" >&2; die "「$1」と言わない"; }; }
board() { cp in.kicad_pcb "$W/$1.kicad_pcb"; cp in.kicad_pro "$W/$1.kicad_pro"; }

t_route_schema() {   # 起動のたびに schema の Error を出さない（外部の評価の O3）
  board 基板
  printf 'check\n' | kicad-route "$W/基板.kicad_pcb" "$W/出力.kicad_pcb" - > "$W/log" 2>&1
  ! grep -q 'schema file' "$W/log" || die "schema の Error が出る"
}

t_silkfix_help() {   # --help はファイルの名前でなく使い方（外部の評価の O7）。値の無い --r・知らない引数も使い方の誤り
  rc_is 0 kicad-plus silkfix --help; said '^使い方: kicad-plus silkfix'; said '出力を省くか'
  board 基板
  rc_is 2 kicad-plus silkfix "$W/基板.kicad_pcb" R1 --r
  rc_is 2 kicad-plus silkfix "$W/基板.kicad_pcb" R1 --no-such-option
  rc_is 0 kicad-plus silkfix "$W/基板.kicad_pcb" --r 5 R1; said 'R1:'
}

t_broken_board() {   # pcbnew.LoadBoard は読めないとき None を返すだけ。どの命令も理由と終了コード 2
  local f
  head -c 60000 in.kicad_pcb > "$W/途中.kicad_pcb"
  : > "$W/空.kicad_pcb"
  echo 'これは基板ではない' > "$W/文.kicad_pcb"
  printf '{"outline":{"rect":{"width":30,"height":20}}}' > "$W/箱.json"
  for f in 途中 空 文; do
    f="$W/$f.kicad_pcb"
    rc_is 2 kicad-plus view "$f" -o "$W/v.png"; said '基板を読めない'
    rc_is 2 kicad-plus models "$f"; said '基板を読めない'
    rc_is 2 kicad-plus netlist "$f"; said '基板を読めない'
    rc_is 2 kicad-plus finish fill "$f" "$W/o.kicad_pcb"; said '基板を読めない'
    rc_is 2 kicad-plus autoroute "$f" "$W/o.kicad_pcb"; said '基板を読めない'
    rc_is 2 kicad-plus mech export "$f" -o "$W/m.json"; said '基板を読めない'
    rc_is 2 kicad-plus mech check-models "$f"; said '基板を読めない'
    rc_is 2 kicad-plus mech import "$W/箱.json" --board "$f" -o "$W/o.kicad_pcb"; said '基板を読めない'
    rc_is 2 kicad-plus bom check "$f"; said '基板を読めない'
    rc_is 2 kicad-python "$KICAD_LOCAL_HOME/tools/ksim/pcbpar.py" "$f" GND R1.1; said '基板を読めない'
    rc_is 2 kicad-plus why "$f"
    rc_is 2 kicad-plus step "$f" "$W/s.step"; said '基板を読めない'
    rc_is 2 kicad-plus bom export "$f" -o "$W/b.xlsx"; said '基板を読めない'
    rc_is 2 kicad-plus pcbsync sch/interf_u.kicad_sch "$f" "$W/o.kicad_pcb" --dry-run; said '基板を読めない'
    [ ! -e "$W/o.kicad_pcb" ] || die "読めないのに出力がある: $f"
  done
}

t_unwritable() {   # pcbnew.SaveBoard は書けなくても False を返すだけ。「書いた」と言わず終了コード 4
  [ "$(id -u)" -ne 0 ] || return 0   # root は権限の試験にならない
  board 基板; mkdir "$W/読むだけ"; cp "$W"/基板.* "$W/読むだけ/"; chmod 555 "$W/読むだけ"; trap 'chmod 755 "$W/読むだけ"' EXIT
  local ro="$W/読むだけ" f="$W/基板.kicad_pcb"
  printf '{"outline":{"rect":{"width":30,"height":20}}}' > "$W/箱.json"
  rc_is 4 kicad-plus silkfix "$f" "$ro/o.kicad_pcb" R1; said '書けなかった'
  rc_is 4 kicad-plus finish fill "$f" "$ro/o.kicad_pcb"; said '書けなかった'
  rc_is 4 kicad-plus mech import "$W/箱.json" -o "$ro/o.kicad_pcb"; said '書けなかった'
  rc_is 4 kicad-plus step "$f" "$ro/o.step"; said '書けなかった'
  rc_is 4 kicad-plus fab "$f" "$ro/o.zip" --force; said '書'
  echo 前の zip > "$W/前.zip"
  rc_is 3 kicad-plus fab "$f" "$W/前.zip"; said '前に作った物'
  # 上書き: 控えを作れない所では書かない（元の基板はそのまま）
  rc_is 4 kicad-plus finish fill "$ro/基板.kicad_pcb"; said '控えられない'
  cmp -s in.kicad_pcb "$ro/基板.kicad_pcb" || die "元の基板が変わった"
  [ -z "$(ls "$ro" | grep '^o')" ] || die "書けないはずの物がある"
  # 無いフォルダは作る
  rc_is 0 kicad-plus silkfix "$f" "$W/新しい 場所/o.kicad_pcb" R1; [ -s "$W/新しい 場所/o.kicad_pcb" ] || die "書いていない"
}

t_clean_typo() {   # 前は clean 打ち間違い が、いまのフォルダの .kicad-plus（控え全部）を消した
  board 基板
  rc_is 0 kicad-plus silkfix "$W/基板.kicad_pcb" R1
  rc_is 2 kicad-plus clean "$W/基盤.kicad_pcb"; said '何も消していない'
  rc_is 2 kicad-plus clean "$W/基板.kicad_pcb" "$W/無い"; [ -d "$W/.kicad-plus/backup" ] || die "控えが消えた"
  rc_is 2 kicad-plus history "$W/基盤.kicad_pcb"
  rc_is 0 kicad-plus clean "$W/基板.kicad_pcb"; [ ! -e "$W/.kicad-plus" ] || die "消えていない"
}

t_undo_keeps() {
  local i n; echo 0 > "$W/基板 v1.kicad_pcb"
  for i in 1 2 3 4; do rc_is 0 python3 ../tools/kwork.py backup "$W/基板 v1.kicad_pcb" "段$i"; echo $i > "$W/基板 v1.kicad_pcb"; done
  for i in 1 2 3; do rc_is 0 kicad-plus undo "$W/基板 v1.kicad_pcb"; done
  n=$(cat "$W"/.kicad-plus/backup/undone/* | sort | tr -d '\n'); [ "$n" = 234 ] || die "undone/ に残った版が $n（234 のはず）"
  [ "$(cat "$W/基板 v1.kicad_pcb")" = 1 ] || die "戻した中身が違う"
  cp "$W/基板 v1.kicad_pcb" "$W/.kicad-plus/backup/基板 v1.999-x.kicad_pcb"
  for i in 1 2; do rc_is 0 python3 ../tools/kwork.py backup "$W/基板 v1.kicad_pcb" y; done
  rc_is 0 kicad-plus history "$W/基板 v1.kicad_pcb"; said ' 1001 '
}

t_route_no_value() {
  board 基板; echo check > "$W/手順.txt"
  ( ulimit -v 4000000; timeout 20 kicad-route "$W/基板.kicad_pcb" "$W/o.kicad_pcb" "$W/手順.txt" --instructions > "$W/log" 2>&1 )
  [ $? -eq 2 ] || die "終了コード 2 で終わらない"
  rc_is 0 kicad-route "$W/基板.kicad_pcb" "$W/o.kicad_pcb" "$W/手順.txt" --instructions "$W/指示 書.md"; [ -s "$W/指示 書.md" ] || die "指示書が無い"
}

t_diff_fails() {   # 前は製造データも 3D 画像も出せないまま「差のあったファイル: 0」「→ x.png」と言って終了コード 0
  board 基板; head -c 60000 in.kicad_pcb > "$W/途中.kicad_pcb"
  rc_is 2 kicad-plus fabdiff "$W/途中.kicad_pcb" "$W/途中.kicad_pcb" "$W/f"; ! grep -q '差のあった' "$W/log" || die "差を数えた"
  rc_is 2 kicad-plus fabdiff "$W/基板.kicad_pcb" "$W/無い.kicad_pcb" "$W/f"; said '基板がない'
  rc_is 0 kicad-plus fabdiff "$W/基板.kicad_pcb" "$W/基板.kicad_pcb" "$W/比較"; said '差のあったファイル: 0'
  [ "$(kicad-cli-plus version 2>/dev/null | tail -1 | cut -d. -f1)" -ge 10 ] || return 0   # KiCad 8 の kicad-cli に pcb render は無い
  rc_is 2 kicad-plus renderdiff "$W/基板.kicad_pcb"
  rc_is 2 kicad-plus renderdiff "$W/途中.kicad_pcb" "$W/基板.kicad_pcb" top "$W/r.png"; said '基板を読めない'
  rc_is 2 kicad-plus renderdiff "$W/基板.kicad_pcb" "$W/基板.kicad_pcb" 上 "$W/r.png"; said '視点'
  rc_is 4 kicad-plus renderdiff "$W/基板.kicad_pcb" "$W/基板.kicad_pcb" top "$W/r.知らない"; ! grep -q '^→' "$W/log" || die "書けたと言った"
  rc_is 0 kicad-plus renderdiff --help; said 'renderdiff'
  rc_is 0 kicad-plus renderdiff "$W/基板.kicad_pcb" "$W/基板.kicad_pcb" bottom "$W/画像/下.png"; said '差なし'; [ -s "$W/画像/下.png" ] || die "画像が無い"
}

t_review_honest() {   # 前は DRC の行が無いまま終了コード 0、シルク（.gto）だけの違いは「0/3 ファイル」
  board 基板; head -c 60000 in.kicad_pcb > "$W/途中.kicad_pcb"; mkdir "$W/新"; cp in.kicad_pro "$W/新/基板.kicad_pro"
  rc_is 2 kicad-plus review "$W/途中.kicad_pcb" --out "$W/報告1"; said '基板を読めない'; [ ! -e "$W/報告1" ] || die "読めない基板の報告を作った"
  mkdir "$W/偽"; printf '#!/bin/sh\nexit 1\n' > "$W/偽/kicad-cli-plus"; cp "$W/偽/kicad-cli-plus" "$W/偽/kicad-plus"; chmod +x "$W/偽/"*   # 基板は読めるが、KiCad の命令が動かない
  rc_is 1 env PATH="$W/偽:$PATH" python3 "$KICAD_LOCAL_HOME/tools/review.py" "$W/基板.kicad_pcb" --out "$W/報告1"; said '要確認  DRC: 実行できない'; said '要確認  3D 画像'
  rc_is 2 kicad-plus review "$W/無い.kicad_pcb" --out "$W/報告2"; said '設計'
  rc_is 0 kicad-plus silkfix "$W/基板.kicad_pcb" "$W/新/基板.kicad_pcb" R1 --r 20
  rc_is 1 kicad-plus review "$W/新/基板.kicad_pcb" "$W/基板.kicad_pcb" --out "$W/報告3"; said '製造データの差: 1/5 ファイル(F_Silkscreen)'
}

t_dotted_names() {
  board '基板 v1.2'; echo 別の物 > "$W/基板 v1.kicad_pcb"
  rc_is 1 kicad-plus review "$W/基板 v1.2.kicad_pcb" --out "$W/報告"; grep -q '新しい版: .*基板 v1.2.kicad_pcb' "$W/報告/報告.md" || die "別の基板を見た"
  printf '{"outline":{"rect":{"width":30,"height":20}}}' > "$W/箱 v2.1.json"; cp "$W/箱 v2.1.json" "$W/台 v3.4.mech.json"
  rc_is 0 kicad-plus mech import "$W/箱 v2.1.json"; [ -s "$W/箱 v2.1.kicad_pcb" ] || die "名前が違う: $(ls "$W")"
  rc_is 0 kicad-plus mech import "$W/台 v3.4.mech.json"; [ -s "$W/台 v3.4.kicad_pcb" ] || die "名前が違う: $(ls "$W")"
}

t_step_o() {
  board 基板
  rc_is 0 kicad-plus step "$W/基板.kicad_pcb" -o "$W/別 名.step" --user-origin 10x10mm; [ -s "$W/別 名.step" ] || die "無い"
  rc_is 2 kicad-plus step "$W/基板.kicad_pcb" "$W/a.step" -o "$W/b.step"
}

t_patches_list() { rc_is 0 kicad-plus patches; [ "$(wc -l < "$W/log")" -gt 20 ] || die "短すぎる"; }

t_view_args() {
  board 基板; local f="$W/基板.kicad_pcb"
  rc_is 2 kicad-plus view "$f" --region 1,2 -o "$W/a.png"; said 'region'
  rc_is 2 kicad-plus view "$f" --region 5,5,5,9 -o "$W/a.png"
  rc_is 2 kicad-plus view "$f" --layers 無い.Cu -o "$W/a.png"; said 'top_layer'
  rc_is 4 kicad-plus view "$f" -o "$W/a.知らない"; [ ! -e "$W/a.png" ] || die "画像を書いた"
  rc_is 1 kicad-plus view "$f" --net 無いネット -o "$W/b.png"; said '当たる物が無い'
  rc_is 0 kicad-plus view "$f" --layers F.Cu --region 200,120,150,80 -o "$W/絵/a.png" --json; [ -s "$W/絵/a.png" ] || die "無い"
}

t_view_arc() {
  kicad-python - in.kicad_pcb "$W/弧.kicad_pcb" > "$W/log" 2>&1 <<'PY' || die "$(cat "$W/log")"
import pcbnew, sys
b = pcbnew.LoadBoard(sys.argv[1])
V = lambda x, y: pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
a = pcbnew.PCB_ARC(b)
a.SetStart(V(10, 40)); a.SetMid(V(30, 20)); a.SetEnd(V(50, 40)); a.SetWidth(pcbnew.FromMM(1)); a.SetLayer(pcbnew.F_Cu)
b.Add(a); pcbnew.SaveBoard(sys.argv[2], b)
PY
  rc_is 0 kicad-plus view "$W/弧.kicad_pcb" --region 0,0,60,60 --size 600 -o "$W/弧.png"
  python3 -c "
import sys; from PIL import Image
im = Image.open(sys.argv[1]).convert('RGB'); red = lambda x, y: im.getpixel((x, y))[0] > im.getpixel((x, y))[2] + 80
assert red(300, 200) and not red(300, 400), (im.getpixel((300, 200)), im.getpixel((300, 400)))" "$W/弧.png" || die "円弧でない"
}

t_net_brackets() {   # 前は fnmatch の文字の組とみて、DATA[0] という指定が DATA[0] に当たらなかった
  sed 's/VCC_PIC/PIC[0]/g' in.kicad_pcb > "$W/基板.kicad_pcb"; local f="$W/基板.kicad_pcb"
  python3 -c "
import json, sys
p = json.load(open('in.kicad_pro')); ns = p.setdefault('net_settings', {}); base = dict(ns['classes'][0], name='太い', track_width=9.0)
ns['classes'].append(base); ns['netclass_patterns'] = [{'netclass': '太い', 'pattern': '/pic_sockets/PIC[0]'}]
json.dump(p, open(sys.argv[1], 'w'))" "$W/基板.kicad_pro"
  rc_is 0 kicad-plus view "$f" --net '/pic_sockets/PIC[0]' -o "$W/a.png" --json; said '"net_notes": \[\]'
  rc_is 1 kicad-plus drc "$f" --strict --json; said '太い'
  rc_is 1 kicad-plus finish widen "$f" "$W/o.kicad_pcb" --net '/pic_sockets/PIC[0]' --current 3 --json; ! grep -q '"widened": 0' "$W/log" || die "太くしていない"
}

t_netclass_priority() {
  board 基板
  python3 -c "
import json, sys
p = json.load(open('in.kicad_pro')); ns = p['net_settings']; d = ns['classes'][0]
d['priority'] = 2147483647
ns['classes'] = [d, dict(d, name='弱い', track_width=0.01, priority=1), dict(d, name='強い', track_width=9.0, priority=0)]
ns['netclass_assignments'] = None
ns['netclass_patterns'] = [{'netclass': '弱い', 'pattern': '*VCC_PIC'}, {'netclass': '強い', 'pattern': '/pic_sockets/*'}]
json.dump(p, open(sys.argv[1], 'w'))" "$W/基板.kicad_pro"
  rc_is 1 kicad-plus drc "$W/基板.kicad_pcb" --strict --json
  grep '"net": "/pic_sockets/VCC_PIC"' -A1 "$W/log" | grep -q 強い || die "弱い方のクラスで見た"
}

t_models_order() {
  local fp; board 基板; board 出力; : > "$W/部品.step"; cp in.kicad_pcb "$W/元"
  printf '[ref]\nR1 = "部品.step"\n' > "$W/3dmodels.toml"
  rc_is 2 kicad-plus models "$W/基板.kicad_pcb" --assign -o
  rc_is 0 kicad-plus models --json "$W/基板.kicad_pcb" --assign -o "$W/出力.kicad_pcb"
  cmp -s "$W/元" "$W/基板.kicad_pcb" || die "元の基板が変わった"
  grep -q '部品.step' "$W/出力.kicad_pcb" || die "割り当てが入っていない"
}

t_rebuild_rc() {   # 本物のビルドはしない（偽の ninja）
  mkdir "$W/bin"; printf '#!/bin/sh\necho だめ; exit 7\n' > "$W/bin/ninja"; chmod +x "$W/bin/ninja"
  PATH="$W/bin:$PATH" rc_is 7 kicad-plus rebuild; said 'だめ'
}

t_sch_units() {   # 複数単位の部品（単位ごとに記号がある）は全部の単位を変える。前は 1 つ目だけ変わり、番号の割れた部品が残った
  cp sch/* "$W/"; python3 - "$W/interf_u.kicad_sch" "$W/単位.kicad_sch" <<'PY'
import copy, sys; sys.path.insert(0, '../tools'); import sx
r = sx.parse(open(sys.argv[1], encoding='utf-8').read())
s = next(s for s in sx.find(r, 'symbol') if sx.prop(s, 'Reference')[2] == 'R1')
for n in (2, 3):   # R1 の 2・3 番目の単位の代わり
    c = copy.deepcopy(s); sx.one(c, 'unit')[1] = str(n); sx.one(c, 'uuid')[1] = sx.Q(f'00000000-0000-0000-0000-00000000000{n}')
    sx.one(c, 'at')[1] = str(300 + 20 * n); r.append(c)
open(sys.argv[2], 'w', encoding='utf-8').write(sx.dump(r) + '\n')
PY
  local f="$W/単位.kicad_sch"
  rc_is 0 kicad-plus sch set "$f" R1 Value 47k --no-check
  [ "$(grep -c '"Value" "47k"' "$f")" -eq 3 ] || die "値: $(grep -c '"Value" "47k"' "$f") 単位だけ"
  rc_is 0 kicad-plus sch set "$f" R1 Reference R99 --no-check
  [ "$(grep -c '(reference "R99")' "$f")" -eq 3 ] && [ "$(grep -c '"Reference" "R99"' "$f")" -eq 3 ] || die "番号が割れた"
  ! grep -qi 'reference"\? "R1"' "$f" || die "R1 が残った"
  printf 'delete R99 1=A 2=B\n' > "$W/手順.txt"; rc_is 0 kicad-plus sch "$f" "$f" "$W/手順.txt" --no-check
  ! grep -q '"R99"' "$f" || die "単位が残った"; said 'undo'   # 手順での上書きも控える
}

t_sch_reads() {
  cp sch/* "$W/"; local f="$W/interf_u.kicad_sch"
  printf '# 注釈\nset R1 Value "abs #3 4.7k"   # 後ろの注釈\n' > "$W/手順.txt"
  rc_is 0 kicad-plus sch "$f" "$W/o.kicad_sch" "$W/手順.txt" --no-check; grep -q '"Value" "abs #3 4.7k"' "$W/o.kicad_sch" || die "値が違う"
  printf 'set R1 Value "abc\n' > "$W/手順.txt"; rc_is 1 kicad-plus sch "$f" "$W/p.kicad_sch" "$W/手順.txt"; said '1 行目'
  rc_is 2 kicad-plus sch "$f" "$W/p.kicad_sch" "$W/無い.txt"; said '手順ファイルが無い'
  head -c 30000 "$f" > "$W/途中.kicad_sch"; : > "$W/空.kicad_sch"; echo あ > "$W/文.kicad_sch"
  for x in 途中 空 文; do rc_is 2 kicad-plus sch set "$W/$x.kicad_sch" R1 Value 1k; said '回路図を読めない'; done
  printf 'add R2 1k %s at 20,20\n' "$(grep -m1 -o 'interf_u_schlib:R[^"]*\|interf_u:R[^"]*' "$f")" > "$W/手順.txt"
  rc_is 1 kicad-plus sch "$f" "$W/p.kicad_sch" "$W/手順.txt"; said 'もうある'
  [ ! -e "$W/p.kicad_sch" ] || die "失敗したのに書いた"
}

t_no_leftovers() {
  [ "$(kicad-cli-plus version 2>/dev/null | tail -1 | cut -d. -f1)" -ge 10 ] || return 0   # 材料の回路図は KiCad 10 の形式
  board 基板; cp sch/* "$W/"; mkdir "$W/tmp"; export TMPDIR="$W/tmp"; local f="$W/基板.kicad_pcb"
  rc_is 1 kicad-plus drc "$f"; rc_is 0 kicad-plus stats "$f"; rc_is 0 kicad-plus why "$f"; rc_is 0 kicad-plus view "$f" --drc -o "$W/a.png"
  rc_is 1 kicad-plus erc "$W/interf_u.kicad_sch"; rc_is 0 kicad-plus lint "$W/interf_u.kicad_sch" --no-3d
  rc_is 0 kicad-plus sch set "$W/interf_u.kicad_sch" R1 Value 1k; rc_is 1 kicad-plus review "$f" --out "$W/報告"
  # KiCad 自身が作る物（org.kicad.kicad など）は数えない
  ls "$W/tmp" | grep -v -i '^org\.kicad\|^kicad$' > "$W/残り"; [ ! -s "$W/残り" ] || die "残った: $(cat "$W/残り")"
}

t_sim_values() {
  python3 - ../tools/ksim "$W" <<'PY' || die "値の読み方"
import sys, re; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import ksim
for s, v in (('4k7', 4700), ('4R7', 4.7), ('1meg', 1e6), ('2.2MEG', 2.2e6), ('10M', 1e7), ('10m', .01), ('0.1u50V', 1e-7),
             ('10u50V', 1e-5), ('100n16V', 1e-7), ('10k1%', 1e4), ('5,1K', 5100), ('22µF/50V', 22e-6), ('DNP', None)):
    got = ksim.parse_value(s); assert got == v or got and v and abs(got / v - 1) < 1e-9, (s, got, v)
text = '''(export (components %s) (nets (net (code "1") (name "/A") %s) (net (code "2") (name "GND") %s)))'''
parts = [('R1', 'R_Small', '1k'), ('R2', 'R_US', '2k'), ('R3', 'R_Small_US', '3k'), ('C1', 'C_Small', '1u'), ('C2', 'C_Polarized_Small', '10u/16V'),
         ('L1', 'L_Iron', '10u'), ('C3', 'C', 'DNP'), ('L2', 'L', 'TBD')]
comp = ' '.join('(comp (ref "%s") (value "%s") (libsource (lib "Device") (part "%s")))' % (r, v, k) for r, k, v in parts)
node = lambda p: ' '.join('(node (ref "%s") (pin "%d") (pintype "passive"))' % (r, p) for r, _, _ in parts)
comps, nets = ksim.parse_netlist(text % (comp, node(1), node(2)))
b = ksim.Builder(comps, nets, {'_dir': Path('.')}); lines, skipped = b.build()
assert sorted(skipped) == ['C3', 'L2'] and all('読めない' in w for w in skipped.values()), skipped
assert len(lines) == 6 and lines[0].startswith('C'), lines
PY
}

t_sim_nan() {   # 前は届かない回の NaN を min・max が飛ばし、届いた回だけで「判定: OK」
  [ "$(kicad-cli-plus version 2>/dev/null | tail -1 | cut -d. -f1)" -ge 10 ] || return 0   # 例題の回路図は KiCad 10 の形式
  cp ../tools/ksim/examples/rc/rc.kicad_sch "$W/"
  cat > "$W/手 順.toml" <<'T'
schematic = "rc.kicad_sch"
[analysis]
tran = "10u 2m"
[[sources]]
name = "IN"
plus = "/VIN"
minus = "GND"
value = "PULSE(0 {p:vin} 0 1u 1u 1 2)"
[params]
vin = { nominal = 5, tol = 0 }
[[measure]]
name = "立ち上がり"
signal = "v(/VOUT)"
kind = "cross"
at = 4.3
unit = "s"
max = 0.003
[corners]
vin = [5, 4, 5.5]
[stress]
enable = false
T
  rc_is 1 kicad-plus sim run "$W/手 順.toml" --runs 20 --out "$W/結果"; said '判定: NG'; said '測れない条件 1'; said '測れない回'
  sed 's/^at = 4.3/at = 2/' "$W/手 順.toml" > "$W/届く.toml"; rc_is 0 kicad-plus sim run "$W/届く.toml" --runs 5 --out "$W/結果2"; said '判定: OK'
}

t_bom_values() {
  cp sch/* "$W/"; local s="$W/interf_u.kicad_sch"
  rc_is 0 kicad-plus sch set "$s" R1 Value 10M --no-check; rc_is 0 kicad-plus sch set "$s" R2,R3 Value 4.7k --no-check
  printf '部品番号,値\r\nR1,10m\r\n"R2\nR3",4.7K\r\n' > "$W/部品 表.csv"
  rc_is 1 kicad-plus bom check "$s" --bom "$W/部品 表.csv" --json
  python3 -c "
import json, sys; t = open(sys.argv[1]).read(); d = json.loads(t[t.index('{'):t.rindex('}') + 1])
assert [v['ref'] for v in d['values']] == ['R1'], d['values']
assert not {'R1', 'R2', 'R3'} & set(d['bom_missing']) and not d['bom_extra'], d" "$W/log" || die "食い違いの数え方"
  echo 偽物 > "$W/偽.xlsx"; printf '\201\001\n' > "$W/化.csv"
  for x in 偽.xlsx 化.csv 無い.xlsx; do rc_is 2 kicad-plus bom check "$s" --bom "$W/$x"; said '部品表を読めない'; done
  rc_is 2 kicad-plus bom update "$s" "$W/部品 表.csv"; said 'xlsx だけ'
}

t_sync_inputs() {
  cp sch/* "$W/"; local s="$W/interf_u.kicad_sch" b="$W/基板.kicad_pcb"
  printf '(kicad_pcb (version %s) (generator "pcbnew") (generator_version "9.0") (general (thickness 1.6)) (paper "A4") (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user)) (setup (pad_to_mask_clearance 0)) (net 0 ""))\n' "${BOARD_VER:-20240108}" > "$b"
  rc_is 0 kicad-plus sch set "$s" R1 Footprint R_0603 --no-check; rc_is 0 kicad-plus sch set "$s" R2 Footprint 'x y:R_0603' --no-check
  rc_is 0 kicad-plus pcbsync "$s" "$b" "$W/o.kicad_pcb" --dry-run; said 'R1: フットプリント R_0603 がライブラリに無い'; said 'R2: .*無い'
  rc_is 2 kicad-plus pcbsync "$s" "$b" "$W/o.kicad_pcb" --dry-run --at 1; said '--at は x,y'
  echo '[1]' > "$W/a.json"; echo '{"holes":3}' > "$W/b.json"; echo '{"holes":[{"x":1,"y":1,"diameter":-3}]}' > "$W/c.json"
  for x in a b c; do rc_is 1 kicad-plus mech import "$W/$x.json"; [ ! -e "$W/$x.kicad_pcb" ] || die "書いた: $x"; done
}

t_finish_numbers() {
  board 基板; local f="$W/基板.kicad_pcb" o="$W/o.kicad_pcb"
  rc_is 2 timeout 60 kicad-plus finish stitch "$f" "$o" --net GND --pitch 0; said 'pitch'
  rc_is 2 kicad-plus finish widen "$f" "$o" --net GND --current=-1; said 'current'
  rc_is 1 kicad-plus finish outline "$f" "$o" --replace --round 90; said '大きすぎる'
  [ ! -e "$o" ] || die "書いた"
}

# 部品 1 個を基板の外へ、もう 1 回は外形を二重に: DRC（KiCad）は 0 件のまま通した
t_outside_board() {
  rc_is 0 kicad-plus new "$W/新 規" --width 60 --height 45
  [ -s "$W/新 規.kicad_sch" ] && [ -s "$W/新 規.kicad_pro" ] || die "ファイルが足りない"
  rc_is 2 kicad-plus new "$W/新 規"; said 'もうある'
  kicad-python - "$W/新 規.kicad_pcb" "$W" <<'PY' > /dev/null 2>&1 || die "基板を作れない"
import pcbnew, sys
def part(b, ref, x, y):
    f = pcbnew.FOOTPRINT(b); f.SetReference(ref); p = pcbnew.PAD(f); p.SetNumber("1")
    p.SetAttribute(pcbnew.PAD_ATTRIB_NPTH); p.SetShape(pcbnew.PAD_SHAPE_CIRCLE); p.SetLayerSet(pcbnew.PAD.UnplatedHoleMask())
    p.SetSize(pcbnew.VECTOR2I(pcbnew.FromMM(3), pcbnew.FromMM(3))); p.SetDrillSize(p.GetSize()); f.Add(p)
    f.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))); f.SetAttributes(pcbnew.FP_BOARD_ONLY); b.Add(f)
b = pcbnew.LoadBoard(sys.argv[1])
part(b, "H1", 120, 120); b.Save(sys.argv[2] + "/中.kicad_pcb")
part(b, "H2", 190, 120); b.Save(sys.argv[2] + "/外.kicad_pcb")
PY
  kicad-plus fab "$W/中.kicad_pcb" --check-only > "$W/log" 2>&1; ! grep -q '外形の外' "$W/log" || die "基板の上の部品を数えた"
  rc_is 3 kicad-plus fab "$W/外.kicad_pcb"; said '外形の外に残った部品 1 個: H2'
  rc_is 1 kicad-plus drc "$W/外.kicad_pcb"; said 'outside_board'
  rc_is 1 kicad-plus finish outline "$W/中.kicad_pcb" "$W/二.kicad_pcb"; said '外形がもうある'
  kicad-python - "$W/中.kicad_pcb" "$W/二.kicad_pcb" <<'PY' > /dev/null 2>&1 || die "外形を足せない"
import pcbnew, sys
b = pcbnew.LoadBoard(sys.argv[1]); s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_RECTANGLE)
s.SetStart(pcbnew.VECTOR2I(*map(pcbnew.FromMM, (110, 110)))); s.SetEnd(pcbnew.VECTOR2I(*map(pcbnew.FromMM, (130, 130))))
s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(pcbnew.FromMM(0.1)); b.Add(s); b.Save(sys.argv[2])
PY
  rc_is 3 kicad-plus fab "$W/二.kicad_pcb"; said '切り抜き'; said '二重'
}

# ビアが基板の縁に乗らない（刻みによって縁ちょうどに来た）・同じベタを重ねない・太くした配線がほかの銅に当たらない
t_finish_room() {
  board 基板; local f="$W/基板.kicad_pcb"
  kicad-python -c "import pcbnew, sys; b=pcbnew.LoadBoard(sys.argv[1]); [b.Remove(z) for z in list(b.Zones())]; b.Save(sys.argv[1])" "$f" > /dev/null 2>&1
  rc_is 0 kicad-plus finish zone "$f" "$W/z.kicad_pcb" --net GND
  rc_is 1 kicad-plus finish zone "$W/z.kicad_pcb" "$W/zz.kicad_pcb" --net GND; said 'もうある'
  local p; for p in 7 8 9; do
    rc_is 0 kicad-plus finish stitch "$W/z.kicad_pcb" "$W/s$p.kicad_pcb" --net GND --pitch $p
    kicad-plus drc "$W/s$p.kicad_pcb" --json > "$W/s.json"
    python3 -c "import json, sys; d = json.load(open(sys.argv[1])); bad = [v['type'] for v in d['violations'] if v['type'] in ('copper_edge_clearance', 'clearance', 'hole_clearance', 'shorting_items')]; assert not bad and not d['unconnected_items'], bad" "$W/s.json" || die "刻み $p"
  done
  rc_is 1 kicad-plus finish widen "$W/z.kicad_pcb" "$W/w.kicad_pcb" --net VCC --current 4; said '太くできない'
  kicad-plus drc "$W/w.kicad_pcb" --json > "$W/s.json"
  python3 -c "import json, sys; d = json.load(open(sys.argv[1])); bad = [v['type'] for v in d['violations'] if v['type'] in ('clearance', 'shorting_items')]; assert not bad, bad" "$W/s.json" || die "太くして当たった"
}

t_sch_typos() {
  rc_is 0 kicad-plus new "$W/回"
  printf 'add R1 10k Device:R at 101.6,81.28 1=VCC 2=OUT\n' > "$W/手.txt"
  rc_is 1 kicad-plus sch "$W/回.kicad_sch" "$W/手.txt"   # 1 = ERC に注意（ラベルが片方だけ）。出力を省くと上書き
  said '上書き'
  printf 'add R2 10k Device:R at 121.92,81.28 1=OUT 3=GND\n' > "$W/手.txt"
  rc_is 1 kicad-plus sch "$W/回.kicad_sch" "$W/手.txt"; said '1 行目'; said '端子 3 が無い'
  printf 'add R2 10k Device:R at 121.92,81.28 footprnt=X\n' > "$W/手.txt"
  rc_is 1 kicad-plus sch "$W/回.kicad_sch" "$W/手.txt"; said '打ち間違い'
  rc_is 2 kicad-plus sch "$W/回.kicad_sch" "$W/手.txt" "$W/回.kicad_sch"; said '順が違う'
  printf 'insert R9 1k Device:R at R1.2\n' > "$W/手.txt"   # 短い線はラベルごと延びる
  kicad-plus sch "$W/回.kicad_sch" "$W/手.txt" > "$W/log" 2>&1; said '/OUT\*\*: R9.2'
}

t_route_values() {
  board 基板; local f="$W/基板.kicad_pcb" o="$W/o.kicad_pcb" l
  for l in 'width abc' 'width -1'; do echo "$l" > "$W/手.txt"; rc_is 2 timeout 60 kicad-plus route "$f" "$o" "$W/手.txt"; [ ! -e "$o" ] || die "書いた: $l"; done
  for l in 'mode foo' 'findspace R10 0' 'findspace R10 abc' 'place R10 100,100 33x' 'autoroute R10.1 R10.2 shvo' 'route X.Cu R10.1 R10.2' \
           'route F.Cu R10.1 R10.2' 'route F.Cu R10.1 1900,1900'; do
    echo "$l" > "$W/手.txt"; rc_is 1 timeout 60 kicad-plus route "$f" - "$W/手.txt"; said 'NG\|できなかった'
  done
  rc_is 2 kicad-plus route "$f" "$W/無い.txt"; [ ! -e "$W/.kicad-plus" ] || die "控えだけ増えた"
}

t_sch_info_json() {
  rc_is 0 kicad-plus sch info sch/interf_u.kicad_sch R1,C1 --json
  python3 -c "import json, sys; d = json.load(open(sys.argv[1])); assert [x['ref'] for x in d] == ['C1', 'R1'] and d[1]['pins'][0]['net'], d" "$W/log" || die "JSON でない"
}

t_dirdiff_missing() {
  mkdir "$W/空" "$W/旧"; cp now/g/in-top_layer.gtl "$W/旧/" 2>/dev/null || kicad-cli-plus pcb export gerbers --layers F.Cu -o "$W/旧/" in.kicad_pcb > /dev/null 2>&1
  echo x > "$W/壊.zip"
  for x in 空 無い 壊.zip; do rc_is 2 kicad-gerber dirdiff "$W/旧" "$W/$x" --out "$W/比較"; ! grep -q '差のあった' "$W/log" || die "差を数えた"; done
  rc_is 0 kicad-gerber dirdiff "$W/旧" "$W/旧" --out "$W/比較"; said '差のあったファイル: 0'
}

t_bad_args() {
  board 基板
  rc_is 2 kicad-plus autoroute "$W/基板.kicad_pcb" "$W/o.kicad_pcb" --jar "$W/無い.jar"; said 'jar が無い'
  [ ! -e "$W/o.kicad_pcb" ] || die "別の jar で配線した"
  rc_is 4 kicad-plus lint sch/interf_u.kicad_sch --no-3d --md "$W/無い/a.md"; said '書けなかった'
  rc_is 4 kicad-plus bom record X1 2.54 --src 実測 --dir "$W/無い"; said '記録できなかった'
  rc_is 2 kicad-plus sim parts; said '\-\-sch'
  local x; for x in "netlist $W/無い.kicad_pcb" "netlist $W/無い.kicad_sch" "lint $W/無い.kicad_sch"; do rc_is 2 kicad-plus $x; done
  echo 'title = "x"' > "$W/無.toml"; rc_is 2 kicad-plus sim run "$W/無.toml"; said 'schematic'
}

t_bom_prices() {   # 値段の頭の数だけ拾うと、違う値段で合計する（「100円/10個」を 100 円、「1K」を 1 円と数えた）
  kicad-python - "$KICAD_LOCAL_HOME/tools" <<'PY' > "$W/log" 2>&1 || { cat "$W/log"; die "値段の読み方"; }
import sys; sys.path.insert(0, sys.argv[1]); import kbomx
for text, want in {"¥1,200": (1200, "JPY"), "１２０円": (120, "JPY"), "$0.35": (0.35, "USD"), "0.35米ドル": (0.35, "USD"),
                   "12.5": (12.5, ""), "120円(税込)": (120, "JPY"), "10円/個": (10, "JPY"), "100円/10個": (None, ""),
                   "1K": (None, ""), "1.5〜3": (None, ""), "$100円": (None, ""), "-5": (None, ""), "": (None, "")}.items():
    assert kbomx.parse_price(text) == want, (text, kbomx.parse_price(text))
PY
  cp sch/* "$W/"; local s="$W/interf_u.kicad_sch"
  rc_is 0 kicad-plus sch set "$s" R1 単価 '100円/10個' --no-check
  rc_is 1 kicad-plus bom export "$s" -o "$W/b.csv" --strict; said '単価を読めない'
}

t_bom_own_export() {   # 自分で書き出した部品表を照合して「部品表に無い」と言わない（実装しない・除外の部品、合計の行）
  cp sch/* "$W/"; local s="$W/interf_u.kicad_sch"
  rc_is 0 kicad-plus sch set "$s" R1 --dnp --no-check
  rc_is 0 kicad-plus bom export "$s" -o "$W/b.xlsx"
  kicad-plus bom check "$s" --bom "$W/b.xlsx" --json > "$W/log" 2>&1
  python3 -c "
import json, sys; t = open(sys.argv[1]).read(); d = json.loads(t[t.index('{'):t.rindex('}') + 1])
assert not d['bom_missing'] and not d['bom_extra'] and d['bom_left_out'] == ['R1'], d" "$W/log" || die "自分の部品表と合わない"
}

t_sync_empty_fp() {   # フットプリントの欄が空の部品を黙って飛ばさない。「基板に載せない」部品は言わない
  rc_is 0 kicad-plus new "$W/回" --width 40 --height 30
  printf 'add R1 10k Device:R at 101.6,81.28 1=VCC 2=OUT\n' > "$W/手.txt"
  kicad-plus sch "$W/回.kicad_sch" "$W/手.txt" > "$W/log" 2>&1; said 'フットプリント'
  kicad-plus pcbsync "$W/回.kicad_sch" "$W/回.kicad_pcb" "$W/o.kicad_pcb" > "$W/log" 2>&1; said 'R1: フットプリントの欄が空'
}

t_finish_checks() {   # 穴より小さいビア・無い層・桁違いの銅の厚さは、作る前に断る
  board 基板; local f="$W/基板.kicad_pcb" o="$W/o.kicad_pcb"
  rc_is 2 kicad-plus finish stitch "$f" "$o" --net GND --drill 0.6 --size 0.6
  rc_is 2 kicad-plus finish zone "$f" "$o" --net GND --layers In1.Cu; said 'In1.Cu'
  rc_is 2 kicad-plus finish widen "$f" "$o" --net VCC --current 1 --copper 0.035
  [ ! -e "$o" ] || die "書いた"
}

t_file_errors() {   # 読めない・書けないファイルを、英語の errno や Traceback でなく日本語の理由で
  [ "$(id -u)" -ne 0 ] || return 0
  board 基板; cp sch/* "$W/"; cp "$W/基板.kicad_pcb" "$W/錠.kicad_pcb"; cp "$W/interf_u.kicad_sch" "$W/錠.kicad_sch"; chmod 000 "$W"/錠.*
  mkdir "$W/読むだけ"; chmod 555 "$W/読むだけ"; trap 'chmod 755 "$W/読むだけ"; chmod 644 "$W"/錠.*' EXIT
  local c ro="$W/読むだけ"
  while read -r c; do
    eval "set -- $c"; timeout 120 "$@" > "$W/log" 2>&1 < /dev/null; local rc=$?
    [ $rc -eq 2 ] || { cat "$W/log"; die "終了コード $rc（2 のはず）: $c"; }
    ! grep -q 'Traceback\|Permission denied\|Errno' "$W/log" || { cat "$W/log"; die "英語の理由: $c"; }
  done <<'LIST'
kicad-plus view "$W/錠.kicad_pcb" -o "$W/v.png"
kicad-plus stats "$W/錠.kicad_pcb"
kicad-plus drc "$W/錠.kicad_pcb"
kicad-plus erc "$W/錠.kicad_sch"
kicad-plus sch info "$W/錠.kicad_sch"
kicad-plus lint "$W/錠.kicad_sch" --no-3d
kicad-plus netlist "$W/錠.kicad_sch"
kicad-plus bom export "$W/錠.kicad_sch" -o "$W/b.csv"
LIST
  while read -r c; do
    eval "set -- $c"; timeout 120 "$@" > "$W/log" 2>&1 < /dev/null; local rc=$?
    [ $rc -eq 4 ] || { cat "$W/log"; die "終了コード $rc（4 のはず）: $c"; }
    ! grep -q 'Traceback\|Permission denied\|Errno' "$W/log" || { cat "$W/log"; die "英語の理由: $c"; }
  done <<'LIST'
kicad-plus view "$W/基板.kicad_pcb" -o "$ro/v.png"
kicad-plus new "$ro/新"
kicad-plus bom export "$W/interf_u.kicad_sch" -o "$ro/b.csv"
kicad-plus finish fill "$W/基板.kicad_pcb" "$ro/o.kicad_pcb"
LIST
}

t_route_reasons() {   # 何もできなければ書かない。何も無い所で終わる配線・無い層・基板の外は、理由を言う
  board 基板; local f="$W/基板.kicad_pcb" o="$W/o.kicad_pcb"
  rc_is 2 kicad-gerber info "$W/基板.kicad_pcb"; said 'ガーバーでもドリル'
  chmod 000 "$W/基板.kicad_pro"; [ "$(id -u)" -eq 0 ] || { rc_is 2 kicad-gerber info "$W/基板.kicad_pro"; said '読む権限が無い'; }; chmod 644 "$W/基板.kicad_pro"
  printf 'route F.Cu R1.1 80,45\nroute In3.Cu R1.1 R1.2\nplace R1 900,900\n' > "$W/手.txt"
  rc_is 1 kicad-route "$f" "$o" "$W/手.txt"
  said 'つなぐ相手'; said 'In3.Cu'; said '基板の外(基板は'; said '基板は書いていない'
  [ ! -e "$o" ] || die "何もできていないのに書いた"
  [ "$(id -u)" -eq 0 ] || {
    mkdir "$W/読むだけ"; chmod 555 "$W/読むだけ"; trap 'chmod 755 "$W/読むだけ"' EXIT
    echo 'unroute VCC' > "$W/手.txt"; rc_is 4 kicad-route "$f" "$W/読むだけ/o.kicad_pcb" "$W/手.txt"; said '基板を書けなかった'; }
}

t_sch_names() {   # 欄の名前の打ち間違いは断る。部品を置く前に端子の番号・名前を見られる
  cp sch/* "$W/"; local s="$W/interf_u.kicad_sch"
  rc_is 1 kicad-plus sch set "$s" R1 Valeu 10k --no-check; said 'Value'
  cmp -s sch/interf_u.kicad_sch "$s" || die "断ったのに書いた"
  rc_is 0 kicad-plus sch info "$s" Device:R; said 'Device:R'; ! grep -q ' -0\b\|,-0\b' "$W/log" || die "位置が -0"
}

t_view_region_out() {   # 基板から外れた範囲で、真っ白な画像を「描けた」と言わない
  board 基板; rc_is 2 kicad-plus view "$W/基板.kicad_pcb" -o "$W/v.png" --region 900,900,950,950; said '何も無い'
  [ ! -e "$W/v.png" ] || die "描いた"
}

t_fab_narrow() {   # ネットクラスより細い配線は、止めずに知らせる（止める確認には数えない）
  board 基板
  python3 - "$W/基板.kicad_pro" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["net_settings"]["classes"][0]["track_width"] = 2.0; json.dump(d, open(p, "w"))
PY
  kicad-plus fab "$W/基板.kicad_pcb" --check-only > "$W/log" 2>&1; said '参考: ネットクラスの幅より細い配線'
}

t_fab_empty() {   # 部品も配線も無い基板で入稿の zip を作らない
  rc_is 0 kicad-plus new "$W/空板" --width 40 --height 30
  rc_is 3 kicad-plus fab "$W/空板.kicad_pcb"; said '部品も配線もベタも無い'
  ! ls "$W"/*.zip > /dev/null 2>&1 || die "zip を作った"
}

t_broken_board_fab() {   # 途中で切れた・空・別の形式の基板は、Traceback でなく一言と終了コード 2 で。何も書かない
  cp sch/interf_u.kicad_sch "$W/図.kicad_sch"; mkdir "$W/先"
  printf '(kicad_pcb (version 2024' > "$W/切れた.kicad_pcb"; : > "$W/空.kicad_pcb"; head -c 900 /dev/urandom > "$W/乱数.kicad_pcb"
  local b
  for b in 切れた 空 乱数; do
    rc_is 2 kicad-plus fab "$W/$b.kicad_pcb"; said "読めない: .*$b"
    rc_is 2 kicad-plus ingest "$W/図.kicad_sch" "$W/$b.kicad_pcb" --out "$W/先/o.kicad_pcb"; said "読めない: .*$b"
  done
  [ -z "$(ls "$W/先")" ] || die "途中まで写した"
}

usbled() { cp usbled/usbled.kicad_* "$W/"; b="$W/usbled.kicad_pcb"; s="$W/usbled.kicad_sch"; }

t_sync_delete() {   # 部品を消しても、残る部品の配線は消えない（前は端子の減ったネットの配線を全部消した）。要らない切れ端だけ消す
  usbled; echo 'delete C3' > "$W/手.txt"
  rc_is 0 kicad-plus sch "$s" "$W/手.txt" --no-check
  kicad-plus pcbsync "$b" --schematic "$s" --delete -o "$W/o.kicad_pcb" --json > "$W/o.json" 2> "$W/log"
  python3 - "$b" "$W/o.kicad_pcb" "$W/o.json" <<'PY' || die "C3 だけを消したのに配線が減りすぎる"
import json, re, sys
n = [len(re.findall(r"\n\t\((?:segment|via)\b", open(p, encoding="utf-8").read())) for p in sys.argv[1:3]]
r = json.load(open(sys.argv[3])); gone = r["tracks_removed"] + r.get("vias_removed", 0)
print(n, gone); sys.exit(0 if n[0] - n[1] <= 6 and gone == n[0] - n[1] else 1)
PY
  kicad-plus drc "$W/o.kicad_pcb" > "$W/log" 2>&1; said '未配線: 0 件'
}

t_bom_dnp() {   # 実装しない・部品表から除くの変更も、sch の部品表の差に出る
  usbled; rc_is 0 kicad-plus sch set "$s" C4 --dnp; said '実装しない'
  rc_is 0 kicad-plus sch set "$s" C2 --exclude-from-bom; said '部品表から除く'
}

t_zone_connect() {   # 橋の足りないパッドを、端子を選んで直結にする
  usbled
  rc_is 0 kicad-plus finish zone "$b" --net GND --connect thermal --pads J1.A1,J1.B12
  kicad-plus drc "$b" > "$W/log" 2>&1; said 'starved_thermal'; said 'connect solid'
  rc_is 1 kicad-plus finish zone "$b" --net GND --pads J1.A5,Q9.1; said 'J1.A5（ネットは'; said 'Q9.1（部品が無い）'
  rc_is 0 kicad-plus finish zone "$b" --net GND --pads J1.A1,J1.B12; said '直結'
  rc_is 0 kicad-plus drc "$b"
}

t_silk_body() {   # 部品番号を、部品の胴体の下に置かない
  usbled; rc_is 0 kicad-plus silkfix "$b" C3 C4 U1 J1 R1
  kicad-python - "$b" 2>/dev/null <<'PY' || die "胴体の下に文字がある"
import sys, pcbnew
b = pcbnew.LoadBoard(sys.argv[1])
bodies = [f.GetCourtyard(pcbnew.F_CrtYd) for f in b.GetFootprints()]
sys.exit(any(c.Contains(b.FindFootprintByReference(r).Reference().GetBoundingBox().GetCenter()) for r in ("C3", "C4", "U1", "J1", "R1") for c in bodies))
PY
}

t_route_near() {   # 同じ番号の端子は近い方へ。何度動かしても番号の文字は部品のそば。外に残る部品へは引き寄せられない
  usbled; printf 'unroute /GND\nplace C3 auto\nplace C3 130,107.5 90\nautoroute J1.B1 J1.SH\n' > "$W/手.txt"
  rc_is 0 kicad-route "$b" "$W/o.kicad_pcb" "$W/手.txt"
  python3 - "$W/log" <<'PY' || die "J1.B1 から近い SH（1.2 mm）へ引いていない"
import re, sys
m = re.search(r"経路 \S+ ([\d.]+)mm", open(sys.argv[1], encoding="utf-8").read()); sys.exit(0 if m and float(m.group(1)) < 3 else 1)
PY
  kicad-python - "$W/o.kicad_pcb" 2>/dev/null <<'PY' || die "C3 の文字が離れている"
import sys, pcbnew
f = pcbnew.LoadBoard(sys.argv[1]).FindFootprintByReference("C3"); sys.exit((f.Reference().GetPosition() - f.GetPosition()).EuclideanNorm() > 3.5e6)
PY
  cp usbled/usbled.kicad_pro "$W/置く前.kicad_pro"; echo 'place U1 auto' > "$W/手.txt"
  timeout 200 kicad-route usbled/置く前.kicad_pcb "$W/p.kicad_pcb" "$W/手.txt" > "$W/log" 2>&1; said 'OK place U1 auto'
}

t_sch_tidy() {   # 部品を消したあとに残る、どこにもつながらないラベルと線を消す。つながっている物は残す
  usbled; echo 'delete C2' > "$W/手.txt"; rc_is 0 kicad-plus sch "$s" "$W/手.txt" --no-check; said 'tidy で消せる'
  rc_is 0 kicad-plus sch tidy "$s"; said '2 か所消した'; grep -A1 '接続の差' "$W/log" | grep -q 'なし' || die "つながりが変わった"
  cp "$s" "$W/前.kicad_sch"; rc_is 0 kicad-plus sch tidy "$s"; said '消すものは無い'; cmp -s "$s" "$W/前.kicad_sch" || die "変わらないのに書いた"
}

t_sch_hierarchy() {   # 階層の中のシートを、設計全体を見て直す。空き番号・下の階層を消さない確かめ・重なりと接触の知らせ
  mkdir -p "$W/階層"; cp pic/*.kicad_sch "$W/階層/"; local r="$W/階層/in.kicad_sch" c="$W/階層/pic_sockets.kicad_sch"
  sx='import json,sys; d=json.load(open(sys.argv[1]))'
  printf 'set U1 Value X\nset C6 Value 1uF\n' > "$W/手.txt"
  cp "$c" "$W/前"; kicad-plus sch "$c" - "$W/手.txt" --root "$r" --json > "$W/o.json" 2> "$W/log"
  python3 -c "$sx; assert len(d['bom_diff'])==2 and d['net_diff']==[], d" "$W/o.json" || die "下の階層の値の変更"
  cmp -s "$c" "$W/前" || die "確かめるだけなのに書いた"
  printf 'text "x" at 20,20\n' | kicad-plus sch "$r" - - --json > "$W/o.json" 2> "$W/log"
  python3 -c "$sx; assert d['bom_diff']==[] and d['net_diff']==[], d" "$W/o.json" || die "一番上だけを写して、下の階層の部品が消えたと言った"
  printf 'rename C6 R1\n' > "$W/手.txt"; rc_is 1 kicad-plus sch "$c" - "$W/手.txt" --root "$r"; said 'R1 はもうある'
}

t_sch_place() {   # 新しい部品がほかの線に触れてつながるときは知らせ、空いている所を言う。そこに置けば知らせは無い
  mkdir -p "$W/場所"; cp pic/*.kicad_sch "$W/場所/"; local r="$W/場所/in.kicad_sch" at
  place() { printf 'add C? 100nF Device:C at %s 1=VCC 2=GND footprint=a:b\nadd #PWR? GND power:GND at 20.32,20.32\n' "$1" | kicad-plus sch "$r" - - --json > "$W/o.json" 2> "$W/log"; }
  place 200.66,60.96
  at=$(python3 -c 'import json,re,sys; d=json.load(open(sys.argv[1])); assert d["clashes"]==["C8"], d; print(re.search(r"空いている所は ([\d.]+,[\d.]+)", d["notes"][0])[1])' "$W/o.json") || die "触れたのに知らせない"
  place "$at"; python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["clashes"]==[] and len(d["net_diff"])==2, d' "$W/o.json" || die "教えた所でも重なる: $at"
}

t_sch_move() {   # 動かしても接続は変わらない。付いていた電源記号も一緒に動く。重なる所は知らせ、空いている所を言う
  mkdir -p "$W/動かす"; cp pic/*.kicad_sch "$W/動かす/"; local r="$W/動かす/in.kicad_sch" at
  move() { echo "move $1" | kicad-plus sch "$r" - - --json > "$W/o.json" 2> "$W/log"; }
  ok() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["clashes"]==[] and d["net_diff"]==[] and len(d["steps"])==1 and sys.argv[2] in d["steps"][0], d' "$W/o.json" "$2" || die "$1"; }
  move "R1 to 76.2,40.64"; ok "動かすと接続が変わる" '付いてくる'
  move "R14,D9 by 10.16,0"; ok "まとめて動かすと接続が変わる" '付いてくる'
  move "R14 by 5.08,0"; said '自動の名前'; at=$(sed -nE 's/.*線を切らずに置ける所は (by [-0-9.,]+[0-9]).*/\1/p' "$W/log" | tail -1)
  move "R14 ${at:-by 0,0}"; ok "教えた所に置けない: $at" '付いてくる'
  move "Q1 by 5.08,5.08 1=Q1_B 2=Q1_C 3=GND"; ok "線を切ってラベルにすると接続が変わる" 'ラベル'
  printf 'title rev=9\ntitle rev=9\n' | kicad-plus sch "$r" - - > "$W/log" 2>&1; said 'もう「9」'
  printf 'title version=9\n' | kicad-plus sch "$r" - - > "$W/log" 2>&1; said '表題欄に version は無い'
  move "U2 to 100.33,100.33"; said '分かれている部品'
}

t_review_library() {   # 部品のライブラリ由来の違反は、drc・fab と同じく要確認にしない
  usbled; rc_is 0 kicad-plus review "$b" --out "$W/確認"; said 'DRC: 部品のライブラリ由来'
}

t_json_error() {   # --json を付けた命令は、失敗しても標準出力が JSON
  local c
  for c in "fab" "drc" "erc" "why" "models" "autoroute" "finish fill" "bom check" "sch info"; do
    kicad-plus $c "$W/無い" --json > "$W/o.json" 2> "$W/log"; [ $? -eq 2 ] || die "$c: 終了コードが 2 でない"
    python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["ok"] is False and d["exit_code"]==2 and d["error"], d' "$W/o.json" || die "$c: JSON でない"
  done
  rc_is 2 kicad-plus render usbled/usbled.kicad_pcb 斜め; said '視点 斜め は無い'
  rc_is 2 kicad-plus new "$W/n" --width 0 --height 20; said '0 より大きく'
}

declare -F "t_$name" > /dev/null || die "その試験は無い: $name"
"t_$name"
echo ok
