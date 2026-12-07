# 試用レポート（2026-12、評価者 Muse、対象 v10.0.6-plus.13）への対応

評価者の報告の項目ごとに、まず手元で再現を確かめてから、直したもの・直さなかったものとその理由を残す。
「コミット」はこのリポジトリのコミット（KiCad のソースの変更は patches/10.0.6 のパッチとして入る）。

## 回帰試験（test/regress.sh）の件数

| いつ・どこで | 配線の比較 | 道具の確認 | 飛ばした |
|---|---|---|---|
| 直す前・この機械（本家の KiCad 10.0.8 と部品ライブラリあり、`~/src/build-10.0.6`） | OK | OK 39・NG 0 | — |
| 直す前・何も入れていない Ubuntu 24.04 のコンテナ（plus.13 の配布物の build/ ＋ 直す前の bin・tools・test。Python と numpy・matplotlib・PIL・unzip だけ入れた） | **NG**（DRC の報告が出ない） | OK 28・**NG 11** | — |
| 直したあと・同じコンテナ（build/ は plus.13 の配布物のまま＝kicad_route は直す前の物。試験の配線の手順が入口 kicad-route を通す前の版で回した） | OK | OK 43・NG 1（ロックの残り。直す前の kicad_route を直に呼んだため。入口を通す今の試験と直した kicad_route では残らない） | 7（部品ライブラリ 6・pdftotext 1） |
| 直したあと・この機械 | OK | OK 48・NG 0（足した試験 9 件を含む） | 0 |

コンテナの NG 11 件の内訳と原因（「ライブラリに関係なさそうな NG」の調べ）:

- 試験の側がシステムの `kicad-cli`（本家）を呼んでいた: 配線の比較の DRC、ガーバーの差分（評価者が「単独では OK」と見たのは、
  単独では `kicad-cli-plus` で試したため。作業フォルダや前の状態には依存していない）。→ 試験を `kicad-cli-plus` に。
- 道具の側がシステムの `kicad-cli` を呼んでいた（本物の不具合）: `kicad-plus lint`・Zener の lint（ksim のネットリストの書き出し）。
  `sim` と `drc --strict` の回路図との照合も同じ理由で、本家の KiCad が無いと動いていなかった。→ ksim を `kicad-cli-plus` に。
- 本当に部品ライブラリが要る: `sch` の直列挿入（Device:R を /usr/share/kicad/symbols から読む）、`models`・`step --placeholder-boxes`
  （3D モデル）、`ingest`・Zener の ingest と --place（power:PWR_FLAG とフットプリント）。→ 無ければ理由つきで飛ばす（`--` の行）。
- 外の道具が要る: `bom check` の未確認の候補（pdftotext＝poppler-utils）。→ 無ければ理由つきで飛ばす。

## 項目ごと

| # | 内容 | 対応 | 理由・どう直したか | コミット |
|---|---|---|---|---|
| K1 | 本家の KiCad の無い Ubuntu で配布物が起動しない（共通のライブラリが足りない） | 直した（plus.13） | plus.13 で `build/syslib` に ldd でたどれるライブラリを同梱済み。CI で何も入っていないコンテナで確かめている | dba9c0c |
| K2 | 3D モデルの無い部品の警告が大量に出る | 直した（plus.13） | plus.13 で、3D モデルの見つからない部品をまとめて 1 回だけ出すようにした | dba9c0c |
| K3 | （評価者の環境によるもの） | 直さない | 依頼者の確認で、評価者の環境の事情と分かっている。kicad-plus の側に直す所が無い | — |
| K4 | `fab` の終了コード 1 が「確認で止めた（zip なし）」と「--force で作った（zip あり）」の両方 | 直した | 「zip ができたか」で分けた: 0 = 作った（引っかかりなし）、1 = 作った（引っかかりを残して --force）、2 = 使い方の誤り、3 = 確認で止めた（zip なし。--check-only で引っかかりがあったときも）、4 = 書き出しに失敗（zip なし）。zip があるのは 0 と 1 だけ。JSON に `exit_code`・`error`。help（`kicad-plus fab --help` と `kicad-plus help`）と README に書いた。1 を「作った・警告あり」のままにしたのは、前の版で --force の 1 を見ていたスクリプトがそのまま動くように | de76674（help は 331a1c9、README と試験は 195add7） |
| K5 | `-o` が zip なのに help は `-o OUTPUT`、最後の表示がフォルダの一覧に見える | 直した | help は `-o 入稿.zip`（「zip ファイル。フォルダではない」）。.zip で終わらなければ足して注記を出す（既にあるフォルダならその中に `<基板名>_入稿.zip`）。最後に `→ 入稿の zip: <場所>` | de76674 |
| K6 | 道具と回帰試験が `~*.kicad_pro.lck` をプロジェクトに残す | 直した | 残していたのは kicad_route（`kicad-plus route` と、それを使う ingest --place・Zener の --place、回帰試験の配線）。入力のプロジェクトを開くときにロックを作り、終わるときに `std::_Exit` でデストラクタを飛ばすので外していなかった。kicad_route 自身が終わる前に自分のロックを外す（`LOCKFILE::UnlockFile` は自分が作ったロックだけ消す）。8.0.9 と古いビルド向けに、入口 `bin/kicad-route` も「走らせる前に無かったロックだけ」を走らせたあと消す。リポジトリに紛れていた `test/~in.kicad_pro.lck`（plus.13 の tar.gz にも入っていた）を消し、`.gitignore` と配布物の tar から外した。回帰試験に「ロックが残っていない」を足した。kicad-cli・pcbnew の Python（LoadBoard）はロックを残さないことを確かめた | 66df544（試験は 195add7、tar から外すのは 331a1c9） |
| K7 | 本家の KiCad が無いと kicad-gerber が起動のたびに `Error: schema file ... not found` | 直した（kicad-gerber）／一部（kicad-cli 単体） | KiCad 10 の kicad_gerber は IPC API の型の説明 `api.v1.schema.json` をインストール先（ビルドの既定 /usr/local/share/kicad、CI の配布物は /usr/share/kicad）に探す。この機械でも本家の場所と違うので再現した。入口 `bin/kicad-gerber` で `KICAD_RUN_FROM_BUILD_DIR` を立て、ビルドの場所の `schemas/`（配布版は `build/schemas`。package/linux.sh が入れている）から読ませる（目印の schemas/ があるときだけ。8.0.9 には無く、この Error も出ない）。kicad-cli の方は、入口 `kicad-cli-plus` は前から同じ変数を立てていて出ない。`/usr/local/share/kicad/...` と出たのは、入口を通さず `build/kicad/kicad-cli` を直に起動したときの本家の動き（ビルドの既定の場所を探す）と見ている。直に起動する使い方は勧めていないので、そちらは変えない。回帰試験に「kicad-gerber が schema の Error を出さない」を足した | aa97c75 |
| K8 | 道具の引数の誤りが英語（argparse） | 直した | `tools/jaargs.py`: import するだけで argparse の文言（`usage:`・`error:`・`unrecognized arguments`・`the following arguments are required` など）が日本語になり、使い方の行の名前も `kdrc.py` ではなく `kicad-plus drc`。argparse を使う 18 の道具と adapters/zener.py に入れた。終了コードは 2 のまま。訳の無い文言は英語のまま | 20ac068 |
| K9 | BUILD_INFO の「版: 10.0.6」と「使った本家の KiCad（PPA）: 10.0.8」が紛らわしい | 直した | 「kicad-plus の版: v10.0.6-plus.13」「改良の土台: KiCad 10.0.6（このソースの版に改良を当ててビルドした。保存の形式もこの版）」「ビルドの機械にあった本家の KiCad（部品ライブラリと、試験で比べる相手。PPA。同梱しない）: 10.0.8」と書き分けた | 331a1c9 |
| K10 | 無い部品 `R999.2` で route が「ネットが見つからない」と言う | 直した | kicad_route（C++）に「部品.端子」の何が無いかを言う関数を足した: 「部品 R999 が基板に無い」「R10 に端子 9 が無い(ある端子: 1, 2)」、端子はあるがネットが無いときは「端子 R10.1 はどのネットにもつながっていない」。unroute・optimize・route・autoroute で使う。8.0.9 の kicad_route は直していない（8.0.9 のビルドが要る。同じ直しは当てられる） | 66df544 |
| K11 | `drc --json` の description が本家の英語 | 直した（訳のある部分だけ） | 訳の表は既にある: KiCad 自身の日本語の翻訳（配布版の `build/translation/ja/kicad.mo`、無ければ本家の KiCad の `/usr/share/kicad/internat/ja/kicad.mo`、約 1 万 1 千件）。自前の訳語は作らず、これを引いて英語の description の横に「説明」を足す（違反・未配線・回路図との不一致・ライブラリ由来と、その items）。文全体 → 書式つきの原文（%s・%d）に当てはめて値を差し込む → 「題 (細目; 細目)」を部分ごと。KiCad の翻訳に無い細目（例 `layer bottom_layer; 1 spokes connected to isolated island`）は英語のまま残る。日本語の環境では KiCad が最初から日本語で出すので、それをそのまま「説明」に。翻訳が無い環境では付けない | f3c45f2 |
| K12 | `sim run` で TOML の誤りが Python の Traceback | 直した | `手順.toml:3:10: 手順ファイルの TOML の書き方の誤り: Expected ']' at the end of a table declaration` の 1 行と終了コード 2。ファイルが無い・読めないときも 1 行と 2。同じ作りの `bom` の案件の記録（kbom_確認済み.toml）も Traceback を出さないように | e5d034e |
| 追加 1 | `kicad-plus --version` が無い | 直した | `kicad-plus --version`（`version`・`-V` も）: kicad-plus の版（配布物は package/linux.sh が書く `VERSION`、ソースからは `git describe`）と、改良版の KiCad（土台）・本家の KiCad の版と場所。CI の checkout にタグも取るようにした（タグの無い浅い clone では `10.0.6-plus (git <短い名前>)`）。**配布物を作る前にタグを打つと `v10.0.6-plus.14` のように入る**（`KJP_VERSION` で指定もできる） | 331a1c9 |
| 追加 2 | sim の例題（手順.toml）が配布物に無い | 直した | help と README は `tools/ksim/examples/` と言っていたが、無かった（README には「同梱していない」とも書いてあった）。`tools/ksim/examples/rc/`（RC のローパスの回路図 `rc.kicad_sch` と `手順.toml`）を足した。回路図は記号を中に持つので部品ライブラリが無くても回る（コンテナで確かめた）。tools/ は tar.gz に入る。`kicad-plus help` と ksim の README に回し方。回帰試験に「例題が回り 1ms の出力が 3.16V」を足した | e5d034e |
| 追加 3 | 回帰試験の NG がライブラリと関係なさそう（gerber diff・sch の直列挿入）。作業フォルダや前の状態に依存？ | 直した | 調べた結果は上の「内訳と原因」。作業フォルダ・前の状態への依存は無かった。試験がシステムの `kicad-cli` を呼んでいた所を `kicad-cli-plus` に、道具（ksim）の同じ不具合も直した。本当にライブラリが要る試験（6 件）と pdftotext が要る試験（1 件）は、無ければ理由つきで飛ばし（`--` の行、NG に数えない）、最後に飛ばした件数を出す。README にも書いた | 195add7、e5d034e |
| 追加 4 | README の「GTK はホストのもの」という読み違い | 直した（README の書き方） | 実際は package/linux.sh が ldd でたどれるライブラリを、glibc の一式・libstdc++・libgcc_s と描画のドライバの部品（libglapi・libvulkan）以外すべて同梱している（GTK 3 も wxWidgets も。GL・EGL は glvnd の窓口だけ同梱）。README（日・英・中）を「何を同梱し、何を OS から使うか」の形に書き直し、ldd に出ないもの（GTK のテーマ・アイコン・フォント・gdk-pixbuf の読み込み部・GSettings のスキーマ）は OS のものだと書いた。DEPENDS-apt.txt は同梱した物と OS から使う物の両方の出どころ | 195add7 |
| 追加 5 | kicad_route の help が 10.0.6 版でも「KiCad 8 の押しのけ配線ルーター…(KiCad 8 形式で保存)」 | 直した（新しいパッチで） | 0027 のパッチそのものは書き換えず、ソースの木（~/src/kicad-10.0.6、パッチ 1 つ = コミット 1 つ）にコミットを足して `git format-patch` で 0071 として出した。0027 を書き換えると、同じファイルを触る 0029・0070 の文脈がずれて当たらなくなるおそれがあり、当てた結果は同じなので。help と先頭の注記を「KiCad の押しのけ配線ルーター…(KiCad 10 の形式で保存。本家の KiCad 10 で開ける)」に。8.0.9 の版は「KiCad 8」で正しいので変えない | 66df544 |
| 追加 6 | （調べる途中で見つけた）sim の値の「5,1K」を 5Ω と読む | 直した | 小数点のコンマ（欧州の書き方。KiCad のデモ pic_programmer の R10）を 5.1kΩ と読む。「1,000」のような 3 桁は前のまま | e5d034e |
| 追加 7 | （調べる途中で見つけた）sim のグラフの日本語が豆腐・警告が大量 | 直した | 字体を IPAex だけ探していた。無ければ Noto Sans CJK を使う | e5d034e |
| 追加 8 | （調べる途中で見つけた）何も入っていないコンテナで kicad-python の道具が `Debug: Adding duplicate image handler` を出す | 直さない | wxWidgets の画像の読み込み部の二重登録の知らせ（本家の pcbnew の Python モジュールでも出る）。出力の JSON には混ざらず（標準エラー）、動作に影響しない。直すには KiCad の C++ を触ることになり、得るものが小さい | — |

## 公開の前に

- 配布物（tar.gz）は作り直していない。K7 の `build/schemas`・K6 の kicad_route・VERSION は、次に package/linux.sh で作る配布物から入る。
  タグ（例 `v10.0.6-plus.14`）を打ってから CI の build を回すと、`kicad-plus --version` と BUILD_INFO に版が入る。
- kicad_route の直し（0071）は 10.0.6 だけ。8.0.9 の kicad_route は入口でロックを片付ける。
