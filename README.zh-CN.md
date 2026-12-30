[English](README.md) | [日本語](README.ja.md) | **简体中文**

# kicad-plus

在 [KiCad](https://www.kicad.org/) 的基础上，增加了无需打开窗口即可处理电路板和原理图的工具，以及可在编辑时提问的 AI。

![在电路板编辑器中询问 AI](docs/images/ai-bar.png)

- 检查、3D 图像、布线和编辑都能用命令完成，服务器和 CI 上也能运行
- 让 AI 查看或修改电路板和原理图
- 提前引入了 KiCad 官方对制造数据和设计检查的修复
- 保存的仍是普通的 KiCad 文件

## 使用

[下载](https://github.com/monyuonyu/kicad-plus/releases/latest)（Windows、Ubuntu 24.04）。基于 KiCad 10.0.6，另有用于 KiCad 8 文件的版本。

```
kicad-plus drc board.kicad_pcb           # 设计检查
kicad-plus render board.kicad_pcb iso    # 3D 图像
kicad-plus help                          # 其他命令
```

[详细说明](docs/about.zh-CN.md)（全部命令、AI、安装、构建）

非官方改进版，与 KiCad 项目无关。GPL v3 或更高版本。
