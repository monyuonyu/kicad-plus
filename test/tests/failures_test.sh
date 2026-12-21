#!/bin/bash
# 失敗を失敗と言うか・元の物を壊さないかの試験（regress.sh から 1 件ずつ呼ぶ。test/ で走らせる）
#   bash tests/failures_test.sh <試験の名前>     通れば終了コード 0
# 作業の場所は now/失敗/<試験の名前> 1（日本語と空白を含む道筋で確かめる）
set -u
name=$1
top=$PWD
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

declare -F "t_$name" > /dev/null || die "その試験は無い: $name"
"t_$name"
echo ok
