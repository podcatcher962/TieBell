# 系铃 · TieBell

**简体中文** | [English](#english)

> 解铃还须系铃人 —— 蓝牙设备什么时候连（系铃）、什么时候断（解铃），都由你说了算。

Windows 蓝牙小工具（Windows 11 已测试，Windows 10 2004+ 需装 WebView2 Runtime）：把已配对的蓝牙耳机、音箱、键盘、鼠标、手柄、打印机等设备列成一张卡片列表，**点一下就连上，点一下断开**；新设备也能在软件里搜索、配对；连着的音频设备还能直接调音量、静音、设为默认输出。**界面支持中文 / English**，窗口顶部「中文 / EN」一点即换，选择会记住。

- 作者：永远的兰兰（Lanlan Eternal）
- 许可：[MIT](LICENSE)
- 当前版本：v1.4.1（2026-12-27）
- 作者主页 / 作品集：[podcatcher962.github.io](https://podcatcher962.github.io/)

![系铃 TieBell 界面（示意，设备名为虚构）](docs/screenshot.png)

## 功能

| 功能 | 说明 |
| --- | --- |
| 双语界面 | 窗口顶部「中文 / EN」分段开关，一键切换整个界面（主界面、配对页、设置、使用说明、免责声明、关于与更新、托盘菜单）；语言选择写入设置并记住 |
| 一键连接 / 断开 | 列出本机已配对的蓝牙设备，点「连接」即连上，点「断开」把设备释放给手机等其他主机 |
| 配对键盘 / 鼠标 / 手柄 | 按设备类别识别图标（耳机 / 音箱 / 键盘 / 鼠标 / 手柄 / 打印机 / 手机…）并尝试对应服务（HID、SPP、成像等） |
| 全部断开 | 顶部一键断开所有已连接设备 |
| 新设备配对 | 「＋ 新设备」搜索附近未配对的蓝牙设备：WinRT 监听 + 经典蓝牙扫描双管齐下，**刚开机的设备置顶并标「刚出现」**，信号标强 / 中 / 弱，点「配对」即调用系统配对接口；也保留 Windows「添加设备」向导作为 PIN 等复杂情况的兜底 |
| 删除 / 重新配对 | 卡片右侧「⋯」→「解除配对（删除设备）」或「重新配对（删除后自动跳到搜索页）」 |
| 声音不轻 | 连上音频设备后自动拉起 A2DP 立体声并切为系统默认输出；若系统只挂上免提（Hands-Free）通道，卡片会黄条提示并给「切回立体声」按钮 |
| 手机 / 平板能做什么 | 连接后按系统真实枚举到的服务显示：互传文件（Windows 蓝牙文件传送）、蓝牙网络共享（网络连接）、媒体音频；短信 / 通讯录 / 通话 Windows 11 无内置界面，如实标注 |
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
6. 需要英文界面：点窗口顶部的「EN」；切回中文点「中文」。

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
web/index.html  界面（HTML/CSS/JS，pywebview 承载，内置中英双语）
vendor/         内置 WinRT 运行库（pywinrt）与 typing_extensions
assets/         图标
version.py      版本号 / 链接 / 更新记录（唯一出处，含英文更新记录）
```

## 更新记录

- **v1.4.1**（2026-12-27）稳定性修复：点「中文 / EN」偶发无响应——去掉窗口置前时挂接前台线程输入队列的写法，加界面看门狗（每 2 秒心跳，连续 9 秒无响应写线程栈到 app.log 并自动重启）；窗口高度同步不再抖动
- **v1.4.0**（2026-12-27）双语版：窗口顶部新增「中文 / EN」分段开关，整个界面可切换英文——主界面、配对页、设置、使用说明、免责声明、关于与更新、托盘菜单；语言选择会记住；README 双语
- **v1.3.0**（2026-12-27）声音变响：连上音频设备自动切到 A2DP 立体声并设为默认输出，只走免提通道时卡片提示并可一键「切回立体声」；搜新设备更快更全，刚开机的置顶标「刚出现」并标信号强中弱；卡片「⋯」可解除配对 / 重新配对；手机、平板连上后按真实支持的服务显示能做什么（文件传送、网络共享、媒体音频等）；修复个别设备连接报参数错误
- **v1.2.1**（2026-12-26）兼容性说明：Windows 10 2004（20H1）及以上可运行（需安装 WebView2 Runtime）；关于页平台标注改为 Windows 11 / 10
- **v1.2.0**（2026-12-26）配对新设备：搜索附近未配对的蓝牙设备并一键配对；支持键盘 / 鼠标 / 手柄 / 打印机等所有蓝牙设备的连接与断开；可调起 Windows「添加设备」向导；自动适配 WebView2 启动参数
- **v1.1.0**（2026-12-26）设备音量 / 静音 / 设为默认输出；正在发声指示；信号强度（上次发现）；使用说明 · 免责声明 · 关于与检查更新 · 兰兰软件集 · GitHub 仓库
- **v1.0.0**（2026-12-26）首版：一键连接 / 断开已配对蓝牙设备，托盘 + 全局热键 + 开机自启

## 许可与声明

- 本项目以 [MIT License](LICENSE) 开源，署名：**© 永远的兰兰 · Lanlan Eternal**。
- 第三方组件与许可：[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。
- 本软件按「原样」提供，不对因使用或无法使用造成的任何损失承担责任；蓝牙连接、断开、音量同步受设备固件、驱动与周围无线环境影响，不保证每次成功。界面中的信号强度为 Windows 记录的历史值，不代表实时链路质量。详见软件内「免责声明」页。

---

<div id="english"></div>

# TieBell

[简体中文](#系铃--tiebell) | **English**

> From the Chinese proverb *解铃还须系铃人* — "the one who tied the bell must untie it": the device is a bell you tied on, and you decide when to connect (tie the bell) and when to disconnect (untie it).

A small Bluetooth utility for Windows (tested on Windows 11; Windows 10 2004+ needs the WebView2 Runtime): it lists your paired Bluetooth headphones, speakers, keyboards, mice, gamepads and printers as cards — **one click to connect, one click to disconnect**. It can also scan for and pair new devices, and lets you adjust volume, mute and set the default output for connected audio devices. **The UI is bilingual: click "EN" at the top of the window for English, "中文" to switch back; your choice is remembered.**

- Author: 永远的兰兰 (Lanlan Eternal)
- License: [MIT](LICENSE)
- Current version: v1.4.1 (2026-12-27)
- Homepage / other tools: [podcatcher962.github.io](https://podcatcher962.github.io/)

![TieBell UI (illustration; device names are fictional)](docs/screenshot.png)

## Features

| Feature | What it does |
| --- | --- |
| Bilingual UI | A "中文 / EN" segmented toggle at the top switches the whole interface in one click — main view, pairing page, settings, help, disclaimer, about & updates and the tray menu; the choice is saved and remembered |
| One-click connect / disconnect | Lists paired Bluetooth devices; click "Connect" to connect, "Disconnect" to release the device for your phone or another host |
| Keyboards / mice / gamepads | Device icons by type (headphones, speaker, keyboard, mouse, gamepad, printer, phone…) and the matching services are attempted (HID, SPP, imaging, …) |
| Disconnect all | One click at the top disconnects every connected device |
| Pair new devices | "+ New device" scans for nearby unpaired Bluetooth devices: a WinRT watcher plus a classic Bluetooth inquiry, **devices that just powered on are pinned at the top tagged "Just appeared"** with strong / medium / weak signal tags; click "Pair" to call the system pairing API. The Windows "Add a device" wizard is kept as a fallback for PIN codes and similar cases |
| Remove / re-pair | The "⋯" button on each card → "Unpair (remove device)" or "Re-pair (removes, then jumps to the scan page)" |
| Fix quiet audio | After connecting an audio device, TieBell brings up A2DP stereo and makes it the system default output; if only the Hands-Free channel got attached, the card shows an amber notice with a "Switch to stereo" button |
| What a phone / tablet can do | Shown from the Bluetooth services the device really exposes: file transfer (Windows Bluetooth File Transfer), Bluetooth tethering (Network Connections), media audio; SMS / contacts / calls have no built-in Windows 11 UI and are labelled honestly |
| Volume · mute · default output | For connected devices with an audio output, drag the volume bar, mute and switch the default playback device right under the card; the icon lights up while sound is playing |
| Signal strength | Shows the RSSI (dBm) Windows recorded when it last discovered the device, with signal bars |
| Tray · hotkey · startup | Closing hides to the tray; `Ctrl+Alt+B` shows / hides the panel globally; always-on-top and start-with-Windows options |
| Updates | Built-in "Check for updates" reads a public version list and links to GitHub for downloads; no network use except when you click it |
| Privacy | No device information is collected or uploaded; no administrator rights needed; Bluetooth drivers are not modified |

## Supported Bluetooth devices

Paired **classic Bluetooth devices** are listed and can be connected:

- Headphones, speakers, microphones and other audio devices (with volume / mute / default output control)
- Bluetooth keyboards, mice, touchpads, gamepads, remotes (HID services)
- Printers / imaging devices, serial modules (SPP), Bluetooth network sharing (PAN) and more

Some devices (certain BLE-only devices, phones, etc.) may not accept a connection initiated by the PC — it depends on the system and the device firmware. Pair them once with "+ New device" or Windows Settings, then click "Connect" in TieBell.

## Usage

1. Open TieBell; all paired devices are listed (connected ones first, the rest by last used).
2. Click "Connect" next to the device you want — the card turns green within seconds; "Disconnect" releases it.
3. For connected audio devices, drag the slider under the card for volume, click the speaker icon to mute, click "Set default" to make it the system playback device.
4. New device: click "+ New device" at the top → put the device in pairing mode → click "Pair" in the list; for PIN codes or failed pairings, use "Use the Windows "Add a device" wizard" at the bottom of the page and come back afterwards.
5. Closing the window only hides it; the app stays in the tray. Right-click the tray icon to quit.
6. For English, click "EN" at the top of the window; for Chinese, click "中文".

Requirements: Windows 11 (tested; WebView2 Runtime included with Windows) or Windows 10 2004 (20H1) or later (not tested on a real Windows 10 machine; the Microsoft Edge WebView2 Runtime must be installed — machines with a recent Edge usually have it). x64 only.

## Download

Get `TieBell.exe` from [Releases](https://github.com/podcatcher962/TieBell/releases) and double-click it — single file, no installation.

More tools: [Lanlan Software Collection](https://podcatcher962.github.io/)

## Run from source / Build

```
pip install -r requirements.txt
python app.py            # run directly (needs system Python 3.12; building needs the 3.12 native libs in vendor/winrt)
python -m PyInstaller --noconfirm --clean --onefile --windowed --name TieBell ^
  --icon assets/app.ico --add-data "web;web" --add-data "assets;assets" --add-data "vendor;vendor" app.py
```

Layout:

```
app.py          entry: window / tray / hotkey / single instance / API bridge
bt_core.py      Bluetooth enumeration, connect, disconnect (ctypes + bthprops.cpl)
bt_aep.py       signal strength (WinRT AEP last-discovery RSSI)
bt_pair.py      pairing new devices (WinRT DeviceWatcher + CustomPairing)
audio_core.py   audio endpoint volume / mute / default output (Core Audio)
web/index.html  UI (HTML/CSS/JS in pywebview, bilingual Chinese / English)
vendor/         bundled WinRT runtime (pywinrt) and typing_extensions
assets/         icons
version.py      version / links / changelogs (single source of truth, incl. English changelog)
```

## Changelog

- **v1.4.1** (2026-12-27) Stability: rare freeze when clicking 中文 / EN — removed the AttachThreadInput call when bringing the window to front, added a UI watchdog (2-second heartbeat; after 9 unresponsive seconds it dumps thread stacks to app.log and restarts itself); steadier height syncing
- **v1.4.0** (2026-12-27) Bilingual UI: a "中文 / EN" segmented toggle at the top switches the whole interface to English — main view, pairing page, settings, help, disclaimer, about & updates and the tray menu; the choice is remembered; bilingual README
- **v1.3.0** (2026-12-27) Better sound: connecting audio devices now brings up A2DP stereo and sets it as the default output; when only the Hands-Free channel is active the card shows an amber notice with a one-click "Switch to stereo"; faster, fuller device scan with just-powered-on devices pinned as "Just appeared" and strong / medium / weak signal tags; "⋯" menu on each card to unpair / re-pair; phones and tablets list what their real services allow (file transfer, tethering, media audio…); fixes error 87 when connecting some devices
- **v1.2.1** (2026-12-26) Compatibility notes: runs on Windows 10 2004 (20H1) or later with the WebView2 Runtime; about page lists Windows 11 / 10
- **v1.2.0** (2026-12-26) Pair new devices: scan for nearby unpaired Bluetooth devices and pair in one click; connect / disconnect all Bluetooth devices including keyboards, mice, gamepads and printers; open the Windows "Add a device" wizard; auto-tuned WebView2 launch flags
- **v1.1.0** (2026-12-26) Per-device volume / mute / set default output; playing indicator; signal strength (last discovery); Help · Disclaimer · About & updates · Lanlan Software Collection · GitHub repository
- **v1.0.0** (2026-12-26) First release: one-click connect / disconnect for paired Bluetooth devices, tray, global hotkey and start with Windows

## License & notices

- Open source under the [MIT License](LICENSE); credit: **© 永远的兰兰 · Lanlan Eternal**.
- Third-party components and licenses: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
- This software is provided "as is" without liability for any loss caused by its use or inability to use it. Bluetooth connect / disconnect and volume sync depend on device firmware, drivers and the radio environment and are not guaranteed to succeed every time. Signal strength shown is a historical value recorded by Windows, not a live link measurement. See the in-app "Disclaimer" page for details.
