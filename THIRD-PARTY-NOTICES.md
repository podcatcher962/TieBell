# Third-Party Notices

系铃（TieBell）以 MIT License 发布（见 `LICENSE`）。运行时打包/使用了以下第三方组件，其版权与许可归各自作者所有：

| 组件 | 用途 | 许可 |
| --- | --- | --- |
| [Python](https://www.python.org/) | 运行时 | PSF License |
| [pywebview](https://pywebview.flowrl.com/) | 桌面窗口与页面桥接 | BSD 3-Clause |
| [pythonnet](https://pythonnet.github.io/) | pywebview 的 WinForms/WebView2 后端依赖 | MIT |
| [pywinrt / winrt](https://github.com/pywinrt/pywinrt) | `vendor/winrt`：WinRT 投影，用于信号强度与设备配对 | MIT |
| [typing_extensions](https://github.com/python/typing_extensions) | `vendor/typing_extensions.py`：类型注解兼容 | PSF License |
| [PyInstaller](https://pyinstaller.org/) | 打包为单文件 EXE（bootloader 随包） | GPLv2 with bootloader exception |
| Microsoft Edge WebView2 Runtime | 界面渲染（调用系统已安装的运行库，不随本程序分发） | Microsoft Software License Terms |

以上组件均按其各自许可使用；本程序不修改其源代码。
