# うちで見つけた、本家の不具合かもしれないもの（本家の issue は無い）

現場の基板の報告から調べて、本家 KiCad の振る舞いが原因だったもの・原因ではなかったものの記録。
本家の issue は探していない・本家には書き込んでいない（本家へ返すかどうかと、その文面は本人が決める）。

| 日付 | 何が起きたか | 原因 | 本家の不具合か | うちの直し |
|---|---|---|---|---|
| 2026-12-09 | `kicad-cli pcb export gerbers --board-plot-params` で、基板の出力設定のドリルマークが「小さい印」（`drillshape 1`。PDF を出したときの設定が残る）だと、ガーバーの銅箔・レジストの全層に穴の印が入る | pcbnew/pcbnew_jobs_handler.cpp の JobExportGerbers が、--board-plot-params のとき基板の出力設定をそのまま使う。画面のプロットの窓はガーバーを選ぶとドリルマークを「なし」に固定し、--board-plot-params なしの書き出しも「Always disable plot pad holes」で「なし」にするので、同じ基板・同じ設定で画面と kicad-cli の出力が違う | **たぶん本家の不具合**（10.0.6 で再現。本家 master は確かめていない） | パッチ 0109（--board-plot-params でもガーバーはドリルマークなし）。試験 test/regress.sh の「ドリルマーク」 |
| 2026-12-09 | 回路図との照合（DRC の --schematic-parity）が、名前に「/」がある端子（D1/TX など）の未接続のネットだけ net_conflict を出す | kicad-plus の pcbsync が、ネットを見た目の名前（`unconnected-(A1-D1/TX-Pad1)`）で作っていた。KiCad の中の書き方は `unconnected-(A1-D1{slash}TX-Pad1)` で、画面の「回路図から基板を更新」（F8）はこちらで作る | 本家の不具合ではない（KiCad の照合は正しい） | pcbsync を KiCad の書き方に。前の書き方の基板は名前だけそろえる。drc・review は書き方だけの違いを参考（net_name_spelling）に |
