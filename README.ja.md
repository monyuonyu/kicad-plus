[English](README.md) | **日本語** | [简体中文](README.zh-CN.md)

# kicad-plus

[KiCad](https://www.kicad.org/) に、画面を開かずに基板と回路図を扱う道具と、編集しながら頼める AI を足した改良版です。

![基板エディタの中で AI に聞いているところ](docs/images/ai-bar.png)

- 検査・3D 画像・配線・編集を、コマンドだけで。サーバーや CI でも動く
- 基板や回路図を AI に見てもらう、直してもらう
- 製造データや検査の不具合を、本家の修正から先に取り込んでいる
- 保存するファイルは、ふつうの KiCad のまま

## 使う

[ダウンロード](https://github.com/monyuonyu/kicad-plus/releases/latest)（Windows・Ubuntu 24.04）。土台は KiCad 10.0.6 で、KiCad 8 のファイル用の版もあります。

```
kicad-plus drc 基板.kicad_pcb           # 設計の検査
kicad-plus render 基板.kicad_pcb iso    # 3D 画像
kicad-plus help                         # ほかの命令
```

[くわしい説明](docs/about.ja.md)（全部の命令・AI・入れ方・作り方）

KiCad プロジェクトとは関係のない、非公式の改良版です。GPL v3 以降。
