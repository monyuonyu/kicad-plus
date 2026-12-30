**English** | [日本語](README.ja.md) | [简体中文](README.zh-CN.md)

# kicad-plus

[KiCad](https://www.kicad.org/) with more: tools that work on boards and schematics without opening a window, and AI you can ask inside the editor.

![Asking about a board in the editor](docs/images/ai-bar.png)

- Check, render, route and edit from the command line, on servers and CI as well
- Ask the AI to look over a board or schematic, or to change it
- Fixes for fabrication output and design checks, taken from KiCad's own merge requests
- Files stay ordinary KiCad files

## Use it

[Download](https://github.com/monyuonyu/kicad-plus/releases/latest) (Windows, Ubuntu 24.04). It's based on KiCad 10.0.6; there's an edition for KiCad 8 files, too.

```
kicad-plus drc board.kicad_pcb           # design check
kicad-plus render board.kicad_pcb iso    # 3D picture
kicad-plus help                          # everything else
```

[More about it](docs/about.md): all commands, the AI, installing and building

Unofficial, not affiliated with the KiCad project. GPL v3 or later.
