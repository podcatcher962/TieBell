# 系铃 · TieBell

> 解铃还须系铃人 —— 蓝牙设备什么时候连（系铃）、什么时候断（解铃），都由你说了算。

Windows 蓝牙小工具（Windows 11 已测试，Windows 10 2004+ 需装 WebView2 Runtime）：把已配对的蓝牙耳机、音箱、键盘、鼠标、手柄、打印机等设备列成一张卡片列表，**点一下就连上，点一下断开**；新设备也能在软件里搜索、配对；连着的音频设备还能直接调音量、静音、设为默认输出。

- 作者：永远的兰兰（Lanlan Eternal）
- 许可：[MIT](LICENSE)
- 当前版本：v1.2.1（2026-12-26）
- 作者主页 / 作品集：[podcatcher962.github.io](https://podcatcher962.github.io/)

![系铃 TieBell 界面（示意，设备名为虚构）](docs/screenshot.png)

## 功能

| 功能 | 说明 |
| --- | --- |
| 一键连接 / 断开 | 列出本机已配对的蓝牙设备，点「连接」即连上，点「断开」把设备释放给手机等其他主机 |
| 配对键盘 / 鼠标 / 手柄 | 按设备类别识别图标（耳机 / 音箱 / 键盘 / 鼠标 / 手柄 / 打印机 / 手机…）并尝试对应服务（HID、SPP、成像等） |
| 全部断开 | 顶部一键断开所有已连接设备 |
| 新设备配对 | 「＋ 新设备」搜索附近未配对的经典蓝牙设备（带信号强度），点「配对」即调用系统配对接口；也保留 Windows「添加设备」向导作为 PIN 等复杂情况的兜底 |
| 音量 · 静音 · 默认输出 | 已连接且在系统中有音频输出的设备，卡片下方直接拖音量条、静音、切换默认播放设备；正在发声时喇叭会亮起 |
| 信号强度 | 卡片显示 Windows 上次发现设备时记录的 RSSI（dBm）与信号格 |
| 托盘 · 热键 · 自启 | 关闭只隐藏到托盘；`Ctrl+Alt+B` 全局呼出 / 隐藏；可设置窗口置顶、开机自启 |
| 在线升级 | 内置「检查更新」，读取版本清单并可跳到 GitHub 下载；全程不联网除手动检查 |
| 隐私 | 不收集、不上传任何设备信息，不需要管理员权限，不修改蓝牙驱动 |

## 支持哪些蓝牙设备

已配对的 **经典蓝牙设备** 都可以列出并尝试连接：

- 耳机、音箱、麦克风等音频设备（带音量 / 静音 / 默认输出控制）
- 蓝牙键盘、鼠标、触摸板、游戏手柄、遥控器（HID 服务）
- 打印机 / 成像设备、串口模块（SPP）、蓝牙网络共享（PAN）等

部分设备（个别纯 BLE 低功耗设备、手机等）可能不接受电脑主动发起连接，以系统与设备固件为准。第一次配对时用「＋ 新设备」或 Windows 设置都可以，配对之后在系铃里点「连接」。

## 使用

1. 打开系铃，已配对的设备都会列出来（已连接的排最前，其余按上次使用时间）。
2. 想连哪台就点它右边的「连接」，几秒后卡片变绿；点「断开」释放设备。
3. 连上音频设备后，卡片下方拖滑块调音量、点小喇叭静音、点「设为默认」切换系统默认播放设备。
4. 新设备：点右上角「＋ 新设备」→ 让设备进入配对模式 → 在列表里点「配对」；需要 PIN 或配对失败时，点页面底部「用 Windows「添加设备」向导」完成后再回来。
5. 关闭窗口只是隐藏，程序留在托盘；右键托盘可退出。

系统要求：Windows 11（已测试；系统自带 WebView2 Runtime）或 Windows 10 2004（20H1）及以上（未在 Win10 真机实测；需先安装 Microsoft Edge WebView2 Runtime，装过新版 Edge 的机器一般已有）。仅支持 x64。

## 下载

去 [Releases](https://github.com/podcatcher962/TieBell/releases) 下载 `TieBell.exe` 双击即可，单文件免安装。

其他作品：[兰兰软件集](https://podcatcher962.github.io/)

## 从源码运行 / 打包

```
pip install -r requirements.txt
python app.py            # 直接运行（需要系统 Python 3.12，打包时需要 vendor/winrt 的 3.12 原生库）
python -m PyInstaller --noconfirm --clean --onefile --windowed --name TieBell ^
  --icon assets/app.ico --add-data "web;web" --add-data "assets;assets" --add-data "vendor;vendor" app.py
```

目录结构：

```
app.py          入口：窗口 / 托盘 / 热键 / 单实例 / API 与页面桥接
bt_core.py      蓝牙设备枚举、连接、断开（ctypes + bthprops.cpl）
bt_aep.py       信号强度（WinRT AEP 上次发现 RSSI）
bt_pair.py      配对新设备（WinRT DeviceWatcher + CustomPairing）
audio_core.py   音频端点音量 / 静音 / 默认输出（Core Audio）
web/index.html  界面（HTML/CSS/JS，pywebview 承载）
vendor/         内置 WinRT 运行库（pywinrt）与 typing_extensions
assets/         图标
version.py      版本号 / 链接 / 更新记录（唯一出处）
```

## 更新记录

- **v1.2.1**（2026-12-26）兼容性说明：Windows 10 2004（20H1）及以上可运行（需安装 WebView2 Runtime）；关于页平台标注改为 Windows 11 / 10
- **v1.2.0**（2026-12-26）配对新设备：搜索附近未配对的蓝牙设备并一键配对；支持键盘 / 鼠标 / 手柄 / 打印机等所有蓝牙设备的连接与断开；可调起 Windows「添加设备」向导；自动适配 WebView2 启动参数
- **v1.1.0**（2026-12-26）设备音量 / 静音 / 设为默认输出；正在发声指示；信号强度（上次发现）；使用说明 · 免责声明 · 关于与检查更新 · 兰兰软件集 · GitHub 仓库
- **v1.0.0**（2026-12-26）首版：一键连接 / 断开已配对蓝牙设备，托盘 + 全局热键 + 开机自启

## 许可与声明

- 本项目以 [MIT License](LICENSE) 开源，署名：**© 永远的兰兰 · Lanlan Eternal**。
- 第三方组件与许可：[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。
- 本软件按「原样」提供，不对因使用或无法使用造成的任何损失承担责任；蓝牙连接、断开、音量同步受设备固件、驱动与周围无线环境影响，不保证每次成功。界面中的信号强度为 Windows 记录的历史值，不代表实时链路质量。详见软件内「免责声明」页。
