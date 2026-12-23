# tools（kicad-plus の道具）

修正版 KiCad 8.0.9 と組み合わせて使う Python の道具。入口は `kicad-plus`(`kicad-plus help`)。
全体の手引きは `docs/guide.md`。

| ファイル | 命令 | 役目 |
|---|---|---|
| review.py | `kicad-plus review 新 [前] --sim 手順.toml ...` | ERC・DRC・点検・3D・部品表/接続/製造データの差分・シミュを 1 枚の報告に |
| klint.py | `kicad-plus lint 回路図` | 定石からの外れの点検(外部の線の保護・ベース抵抗・向き・電源のコンデンサ・つなぎ忘れ) |
| ksch.py | `kicad-plus sch 入力 出力 手順`、`kicad-plus sch noconnect|set|tidy|info 回路図 …` | 回路図の編集(値・欄・属性・記号・削除・移動・直列挿入・追加・ラベル・未接続の印)。保存後に接続の差と ERC |
| pcbsync.py | `kicad-plus pcbsync 回路図 基板 出力 [--swap] [--dry-run] [--json]`、別名 `kicad-plus pcb update-from-schematic` | 回路図の変更を基板へ(値・欄・部品追加・ネット更新・フットプリント差し替え・古い配線の削除)。部品表から除く・DNP も記号に合わせる。ネット名は KiCad の書き方（{slash}）。足す欄は KiCad の F8 と同じく隠して F.Fab に。書いたあと照合と DRC の --schematic-parity |
| k3d.py / krender.py | `kicad-plus models 基板 [--all] [--assign]` / `step 基板 [--placeholder-boxes]` / `render 基板 視点` | 3D モデルの部品ごとの有無、割り当て表(3dmodels.toml)でメーカーの STEP、無いモデルを F.Fab/F.CrtYd の外形の箱(高さは欄 Height)で代用した STEP・3D 画像。STEP では VRML を同じ名前の STEP に差し替えるか箱に。取付穴などの胴体の無い部品は箱にしない |
| kwork.py | `kicad-plus history / undo / clean` | 段ごとの上書きの控え(`.kicad-plus/backup/`)と作業用フォルダ。finish・autoroute・route・silkfix・pcbsync・models --assign・mech import が使う |
| kmech.py | `kicad-plus mech export / import / check-models` | 機構との受け渡し(外形・穴・背の高い部品とその高さの出どころ・コネクタと差し込み空間の JSON と STEP。形は `docs/mech-bridge.md`)、3D モデルの置き方の確かめ |
| kbomx.py / xlsxw.py | `kicad-plus bom export [--format jlcpcb]` | 部品の欄から部品表(xlsx・CSV。JLCPCB の BOM も)。xlsx は openpyxl なしで書く |
| knew.py | `kicad-plus new 名前 [--width 60 --height 45]` | 新しい設計（プロジェクト・回路図・基板）を作る |
| kfab.py | `kicad-plus fab 基板 [入稿.zip] [--assembly] [--jlcpcb]` | 発注前の確認と入稿の zip。実装用の部品表・実装位置、JLCPCB の BOM・CPL |
| knetlist.py | `kicad-plus netlist 回路図|基板 [--json]` | ネットリストを JSON に(回路図は kicadxml から、基板はパッドのネットから) |
| silkfix.py | `kicad-plus silkfix 入力 出力 部品番号 ...` | 部品番号の文字を重ならない所へ(広く探す) |
| ksim/ | `kicad-plus sim run 手順.toml` | 回路図から自動で組む ngspice シミュレーション(`ksim/README.md`) |
| stepgeo.py | — | STEP の外形の点（稜線の直線・円弧・B スプラインと組立品の置き方）。mech check-models・mech export の高さが使う |
| sx.py / geo.py | — | KiCad の S 式の読み書き、記号の端子座標 |
| ngs.py | — | libngspice を ctypes で使う最小限の部品 |

回帰試験: `kicad-plus test`(`test/regress.sh`)。
