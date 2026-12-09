# 機構との受け渡し（kicad-plus mech）

基板と箱（FreeCAD など）のあいだで、外形・取付穴・背の高い部品・コネクタの位置を
1 つの JSON で受け渡す。手で `pcb_positions.json` のような物を作らなくてよいようにするのが目的。

```sh
# 基板 → 機構: 外形・穴・背の高い部品・コネクタを JSON に。--step で同じ原点の STEP も
kicad-plus mech export board.kicad_pcb --step --placeholder-boxes
#   → board.mech.json と board.step

# 機構 → 基板: 箱の側で決めた外形と穴の位置・径から、基板の外形と取付穴を作る
kicad-plus mech import holes.json -o board.kicad_pcb          # 新しい基板
kicad-plus mech import holes.json --board board.kicad_pcb     # 今の基板に（上書き。前の版は .kicad-plus/backup/）
```

形の機械向けの定義（JSON Schema）は [mech-bridge.schema.json](mech-bridge.schema.json)。
`mech import` が読むのは、この形のうち `units`・`origin`・`outline`・`holes` だけ
（`mech export` の出力をそのまま `mech import` に渡すこともできる）。

## 座標の決まり

- 単位は mm。**y は上向き**（機構の CAD と同じ。KiCad の画面の y 下向きとは逆）。
- 原点（`origin`）:
  - `kind: "aux"` … 基板の補助原点（ドリル・配置の原点）。`mech import` は作った基板に補助原点を置くので、
    書き出すと同じ座標に戻る。
  - `kind: "bbox"` … 外形の左下（補助原点が無い基板の既定）。
  - `origin.kicad` は、その原点の KiCad の座標（mm、y 下向き）。機構の (x, y) は KiCad の
    `(origin.kicad[0] + x, origin.kicad[1] - y)`。
- z は基板の裏面が 0、表面が `board.thickness`。表の部品は `[thickness, thickness + height]`、
  裏の部品は `[-height, 0]`。
- `--step` の STEP も同じ原点（`kicad-cli pcb export step --user-origin`）。基板の本体は z = 0 から上。

## mech export の出力

```json
{
 "schema": "kicad-plus/mech-bridge/1",
 "units": "mm",
 "source": "board.kicad_pcb",
 "origin": {"kind": "bbox", "kicad": [100.0, 150.0]},
 "board": {"thickness": 1.6, "bbox": [0.0, 0.0, 80.0, 50.0]},
 "outline": {
  "polygons": [{"outer": [[0.0, 3.0], [0.0, 47.0], "..."], "holes": []}],
  "edges": [
   {"type": "line", "start": [0.0, 3.0], "end": [0.0, 47.0]},
   {"type": "arc", "start": [0.0, 47.0], "mid": [0.8787, 49.1213], "end": [3.0, 50.0]},
   {"type": "circle", "center": [40.0, 25.0], "radius": 5.0}
  ]
 },
 "holes": [
  {"ref": "H1", "pad": "", "x": 4.0, "y": 4.0, "diameter": 3.2, "plated": false, "kind": "mounting"},
  {"ref": "H3", "pad": "1", "x": 76.0, "y": 46.0, "diameter": 3.2, "plated": true, "kind": "mounting", "pad_diameter": 6.0}
 ],
 "tall_components": [
  {"ref": "C1", "value": "470uF", "footprint": "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm", "side": "top",
   "rotation": 0.0, "x": 30.0, "y": 20.0, "bbox": [24.8, 14.8, 35.2, 25.2],
   "height": 16.5, "height_source": "3D model CP_Radial_D10.0mm_P5.00mm.step（CP_Radial_D10.0mm_P5.00mm.wrl の代わり）",
   "height_from": "model", "z": [1.6, 18.1]}
 ],
 "min_height": 3.0,
 "connectors": [
  {"ref": "J1", "value": "USB_C", "footprint": "...", "side": "top", "rotation": 90.0,
   "x": 0.5, "y": 25.0, "bbox": [-1.2, 20.5, 7.3, 29.5], "height": 3.3, "height_source": "...", "height_from": "model",
   "z": [1.6, 4.9],
   "mating_space": {"family": "USB-C", "direction": "-x", "length": 30.0, "bend": 10, "bbox": [-41.2, 20.5, -1.2, 29.5],
                    "z": [1.6, 4.9], "source": "table", "reference": "見積もり（…）", "confirmed": false, "approximate": true}}
 ],
 "mating_space_note": "approximate: …",
 "unknown_height": ["U3"],
 "no_body": [{"ref": "H1", "kind": "mounting_hole"}, {"ref": "FID1", "kind": "fiducial"}],
 "step": {"file": "board.step", "origin": "same", "z0": "board bottom"}
}
```

| 項目 | 中身 |
|---|---|
| `schema` | 形の版。変わるときは末尾の数を上げる |
| `origin` | 上の「座標の決まり」 |
| `board.thickness` | 基板の厚さ（設計の設定。mm） |
| `board.bbox` | 外形の箱 `[x0, y0, x1, y1]` |
| `outline.polygons` | 外形を多角形にしたもの（円弧は細かい線分）。`outer` は外周、`holes` は外形の中の切り抜き。いちばん簡単に読める形 |
| `outline.edges` | Edge.Cuts の線そのもの（`line`・`arc`（始点・途中・終点）・`circle`・`rect`。ほかの形は `other`）。円弧を円弧のまま作り直すとき用 |
| `holes[]` | 穴。`x`・`y`・`diameter`（径。長穴は短いほう）・`plated`（めっき）。`kind` は `mounting`（取付穴の部品。ライブラリ MountingHole か部品番号 H・MH）、`npth`（部品のめっき無しの穴。コネクタの位置決めの穴は除く）、`edge_cuts`（外形の線で描いた丸）、`pin`（`--all-holes` のときの部品の足）。長穴は `slot: [幅, 高さ]`、めっきは `pad_diameter`（ランドの径） |
| `tall_components[]` | 高さが `min_height`（`--min-height`、既定 3 mm）以上の部品（コネクタは `connectors` に入れる）。`bbox` はクーテッドと 3D モデルの外形を合わせた箱、`height` は基板の面からの高さ |
| `connectors[]` | コネクタ（部品番号 J・P・CN・CON・X か、フットプリントに Connector を含む）。形は `tall_components` と同じ。`x`・`y` は部品の原点、`rotation` は KiCad の角度（反時計回り、度） |
| `connectors[].mating_space` | 相手のプラグ・ハウジングを差す空間と電線の曲げの余裕（おおよそ。下の「コネクタの差し込み空間」）。系列が分からなければ `null` |
| `unknown_height` | 高さの分からない部品（3D モデルも欄 Height も無い）。3D モデルは `kicad-plus models` と `3dmodels.toml` で。`--placeholder-boxes` なら既定の高さ（`--height`、既定 5 mm）を入れ、ここには出ない |
| `no_body` | 胴体の無い部品（`mounting_hole`・`fiducial`・`test_point`・`net_tie`・`logo`）。箱も高さも作らない |
| `step` | `--step` のとき、STEP のファイル（JSON からの相対） |

高さの出どころは、部品の欄 `Height`（mm）→ 3D モデル（`3dmodels.toml` の割り当てを先に。STEP、VRML（.wrl）なら
同じ名前の STEP（同じフォルダ → 3D モデルのフォルダ）、それも無ければ VRML の座標）→ `--placeholder-boxes` のときだけ
既定の高さ、の順。`height_from` は機械向けに `field`・`model`・`vrml`・`default`、`height_source` は人向けの説明
（`field Height`・`3D model ファイル名`・`default 5 mm (...)`）。3D モデルの高さは置き方（offset・rotate・scale）のあとの
最も高い点で、STEP の点（曲面の制御点も入る）・VRML の点の範囲から出すので、少し大きめになることがある。

## コネクタの差し込み空間（mating_space）

コネクタごとに、相手のプラグ・ハウジングを差した空間と電線の曲げの余裕を、箱（`bbox`・`z`）で出す。箱の設計で
ふたや壁がプラグ・ケーブルにぶつからないかを見るための**おおよその**目安で、実物とデータシートで確かめること。

- 向き `direction`: 縦形（名前に Vertical など）は表なら `+z`（基板の面から上へ `length + bend`）、裏なら `-z`。
  横形（名前に Horizontal・Right-Angle など。USB・DC ジャック・端子台は Vertical と書いていなければ横形）は、
  パッドの中心から中庭の外形のいちばん遠い辺の向き（本体はパッドより前へ出ている）。`+y` は機構の上（KiCad の画面の上）。
  横形の箱は中庭の外形のその辺から外へ `length + bend`、高さは部品の高さ（分からなければ系列の値）。
- 数（mm。`length` は縦なら差した高さ、横なら本体の前へ出る長さ）:

| 系列（フットプリントの名前） | 縦: 差した高さ | 横: 前へ | 曲げ | 出典 |
|---|---|---|---|---|
| JST XH（`JST_XH`） | 9.8 | 2.8 | 10 | JST eXH.pdf（確かめた） |
| JST PH（`JST_PH`） | 8.0 | 2.0 | 8 | JST ePH.pdf（確かめた） |
| JST EH（`JST_EH`） | 8.1 | 3.6 | 10 | JST eEH.pdf（確かめた） |
| JST VH（`JST_VH`） | 16.5 | 7.0 | 15 | JST eVH.pdf（縦は参考値。横は見積もり） |
| ピンヘッダ 2.54 mm＋圧着ハウジング（`PinHeader`） | 16.5 | 14 | 10 | 見積もり |
| USB-C（`USB_C`） | 30 | 30 | 10 | 見積もり（プラグのモールド 15〜25 mm） |
| USB Micro/Mini-B | 25 | 25 | 10 | 見積もり |
| USB-A | 35 | 35 | 10 | 見積もり |
| DC ジャック 2.1/5.5（`Barrel`・`DC_Jack`） | 35 | 35 | 15 | 見積もり（ストレートのプラグ。L 字なら約 20） |
| 端子台（`TerminalBlock`・`MKDS`） | 20 | 15 | 5 | 見積もり（ねじ回しの空間は上に別に要る） |

  曲げの余裕は電線の太さの 5〜10 倍からの見積もり。出典の確かさは `confirmed`（`true` = データシートの図で確かめた、
  `false` = 見積もり、`null` = 人の指定）。
- 部品ごとに変える: 部品の欄 `MatingSpace = "14+8"`（長さ＋曲げ、mm。`"14"` なら曲げ 0、`"none"` で無し）か、
  基板の隣の `mech.toml`:

```toml
[mating.ref]
J1 = "14+8"
J5 = "none"
[mating.footprint]          # * ? が使える
"Connector_JST:JST_XH_*" = { length = 14, bend = 8 }
"*USB_C*" = { length = 30, bend = 10, direction = "-y" }
```

  優先は 欄 → `mech.toml` の ref → footprint → 表。`source` にどれを使ったかが入る。

## mech import が読む形

`outline` は `mech export` と同じ `polygons` か、長方形の簡単な形のどちらか。`holes` は `x`・`y`・`diameter` が要る。

```json
{
 "units": "mm",
 "origin": {"kicad": [100.0, 150.0]},
 "outline": {"rect": {"x": 0, "y": 0, "width": 80, "height": 50, "corner_radius": 3}},
 "holes": [
  {"x": 4, "y": 4, "diameter": 3.2},
  {"x": 76, "y": 46, "diameter": 3.2, "plated": true, "pad_diameter": 6, "ref": "H3"}
 ]
}
```

- `origin` は省いてよい。省くと、基板の補助原点 → 今の外形の左下 → 新しい外形の左下がページの (100, 100) 付近、の順に決める。
  決めた原点は基板の補助原点に置く（次の `mech export` が同じ座標で書き出す）。
- 穴は取付穴の部品（`kicad-plus:MountingHole_<径>mm`、めっきは `_Pad`）として置く。部品番号は `ref` か H1・H2…。
  部品表・実装位置のファイルからは外す設定にする。同じ位置（0.01 mm 以内）に穴があれば足さない。
- `outline` があると今の外形を消して置き換える（`--keep-outline` で残す。穴だけ足すときは `outline` を書かない）。
