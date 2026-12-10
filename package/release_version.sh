#!/bin/bash
# 配布物（Linux の tar.gz）の VERSION を、リリースのタグにそろえる（publish.yml から）
#   package/release_version.sh <フォルダ> <名前（kicad-plus-10.0.6-linux-x86_64）> <タグ> [<owner/repo> <既定の commit>]
#
# なぜ: リリースのタグは publish.yml が公開のときに打つ。build.yml がその前に作った配布物の VERSION は
# git describe で「v10.0.6-plus.16-3-gd829dd6」（前のタグからの距離）になり、kicad-plus --version もそう出た（plus.17）。
# いちばん素直なのは build.yml の入力 tags に出すタグを渡して作ること。渡し忘れたときはここで直す:
#   - VERSION がもうタグと同じ → 何もしない
#   - VERSION の commit（-g<sha>、「(git <sha>)」、または別のタグ）がタグの commit と同じ → VERSION と BUILD_INFO.txt の
#     版の行を書き換え、tar.gz と .sha256 を作り直す
#   - 違う commit・手元の変更つき（-dirty）→ 止める（別の中身にその版の名前を付けない）
# タグの commit: タグがもうあればその commit、無ければ <既定の commit>（publish.yml がリリースを作る commit）
set -euo pipefail
dir=$1; name=$2; tag=$3; repo=${4:-}; default_sha=${5:-}
tgz="$dir/$name.tar.gz"
[ -f "$tgz" ] || { echo "配布物が無い: $tgz" >&2; exit 1; }
v=$(tar -xzOf "$tgz" "$name/VERSION" | head -1)
if [ "$v" = "$tag" ]; then echo "VERSION はタグと同じ: $v"; exit 0; fi
commit_of() {  # タグ（か commit の頭）→ commit
  git rev-parse -q --verify "$1^{commit}" 2>/dev/null && return 0
  [ -n "$repo" ] && command -v gh >/dev/null && gh api "repos/$repo/commits/$1" --jq .sha 2>/dev/null && return 0
  return 1
}
case "$v" in
  *-dirty*) echo "止めた: 配布物は手元の変更つきで作られている（VERSION $v）。タグ $tag の名前は付けない" >&2; exit 1 ;;
esac
if [[ "$v" =~ -g([0-9a-f]{7,40})$ ]] || [[ "$v" =~ \(git\ ([0-9a-f]{7,40})\)$ ]]; then
  built=${BASH_REMATCH[1]}
else
  built=$(commit_of "$v") || { echo "止めた: VERSION「$v」から作った commit が分からない" >&2; exit 1; }
fi
want=$(commit_of "$tag") || want=$default_sha
[ -n "$want" ] || { echo "止めた: タグ $tag の commit が分からない" >&2; exit 1; }
case "$want" in
  "$built"*) ;;
  *) echo "止めた: 配布物は $built から作ったが、タグ $tag は $want。作り直す（build.yml に tags=$tag）" >&2; exit 1 ;;
esac
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
tar -C "$work" -xpzf "$tgz"
echo "$tag" > "$work/$name/VERSION"
if [ -f "$work/$name/BUILD_INFO.txt" ]; then
  sed -i "s|^kicad-plus の版: .*|kicad-plus の版: $tag（作ったときの git describe は $v。公開のときにタグにそろえた）|" "$work/$name/BUILD_INFO.txt"
fi
tar -C "$work" -czf "$tgz" "$name"
(cd "$dir" && sha256sum "$name.tar.gz" > "$name.tar.gz.sha256")
echo "VERSION を $v → $tag に書き換えた（同じ commit ${built}）"
