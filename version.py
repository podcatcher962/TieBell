# -*- coding: utf-8 -*-
"""系铃 · 版本与对外链接（唯一出处）。

改版本号只改这里；app.py / 界面 / 打包脚本都从这里读。
版本号规则（与兰兰软件集其它工具一致）：
  主版本.次版本.修订号 —— 新增功能升次版本，修问题升修订号，大改升主版本。
历史：
  1.0.0  2026-12-26  首版：一键连接 / 断开已配对蓝牙设备，托盘 + 全局热键 + 开机自启
  1.1.0  2026-12-26  设备音量 / 静音 / 默认输出 / 正在发声指示；信号强度（上次发现）；
                     使用说明 · 免责声明 · 关于与检查更新 · 兰兰软件集 · GitHub 仓库
  1.2.0  2026-12-26  配对新设备：搜索附近未配对的蓝牙设备（带信号强度）并一键配对，
                     可调起 Windows「添加设备」向导；通用设备连接（键盘 / 鼠标 / 手柄 /
                     打印机等非音频设备也能连接、断开）；自动适配 WebView2 启动参数
  1.2.1  2026-12-26  兼容性说明：Windows 10 2004（20H1）及以上可运行（需安装 WebView2
                     Runtime）；关于页平台标注改为 Windows 11 / 10
  1.3.0  2026-12-27  声音修复：连上音频设备自动拉起 A2DP 立体声并切为默认输出（解决只走
                     免提通道声音很轻）；卡片显示免提提示与「切回立体声」；
                     新设备搜索：经典蓝牙扫描补全 + 刚开机的设备置顶标「刚出现」+ 信号强中弱；
                     卡片「⋯」菜单：解除配对（删除设备）/ 重新配对；手机平板连上后按真实服务
                     显示能做什么（文件传送 / 网络共享 / 媒体音频…）；修复连接返回 87 参数错误
  1.4.0  2026-12-27  双语版：顶部新增「中文 / EN」分段开关，整个界面（主界面、配对页、
                     设置、使用说明、免责声明、关于与更新、托盘菜单）可切换英文；
                     语言选择写入设置并记住；仓库 README 双语
  1.4.1  2026-12-27  稳定性：切语言偶发「未响应」——去掉窗口置前时挂接前台线程输入队列的
                     危险写法；新增界面看门狗（心跳 2 秒一次，连续 9 秒无响应自动写线程栈
                     到 app.log 并重启自身）
"""
APP_NAME = "系铃"
APP_ID = "TieBell"
APP_EN = "TieBell"
VERSION = "1.4.1"
RELEASE_DATE = "2026-12-27"
AUTHOR = "永远的兰兰"
COPYRIGHT = "© 永远的兰兰 · Lanlan Eternal"
LICENSE = "MIT"

REPO_URL = "https://github.com/podcatcher962/TieBell"
HUB_URL = "https://podcatcher962.github.io/"
HUB_TOOL_ID = "tiebell"

# 版本清单：主站 Pages（官方，最稳）→ GitHub raw（备）
VERSIONS_URLS = (
    "https://podcatcher962.github.io/versions.json",
    "https://raw.githubusercontent.com/podcatcher962/podcatcher962.github.io/main/versions.json",
)

# 允许用系统浏览器打开的地址前缀（检查更新里出现的下载链也必须是这些官方地址）
EXT_ALLOW = (
    "https://podcatcher962.github.io/",
    "https://github.com/podcatcher962/",
    "https://raw.githubusercontent.com/podcatcher962/",
    "https://gh-proxy.com/https://github.com/podcatcher962/",
    "https://ghproxy.net/https://github.com/podcatcher962/",
)

CHANGELOG = [
    ("1.4.1", "2026-12-27", "稳定性修复：点「中文 / EN」偶发无响应——去掉窗口置前时挂接前台线程输入队列的写法，并加入界面看门狗（每 2 秒心跳，连续 9 秒无响应会把各线程栈写进 app.log 并自动重启）；窗口高度同步不再抖动"),
    ("1.4.0", "2026-12-27", "双语版：顶部新增「中文 / EN」分段开关（点一下 EN、再点一下中文，冷启动也认识），整个界面可切换英文——主界面、配对页、设置、使用说明、免责声明、关于与更新、托盘菜单；语言选择会记住；README 双语"),
    ("1.3.0", "2026-12-27", "声音变响：连上音频设备自动切到 A2DP 立体声并设为默认输出，只走免提通道时卡片提示并可一键「切回立体声」；搜新设备更快更全，刚开机的置顶标「刚出现」并标信号强中弱；卡片「⋯」可解除配对 / 重新配对；手机、平板连上后按真实支持的服务显示能做什么（文件传送、网络共享、媒体音频等）；修复个别设备连接报参数错误"),
    ("1.2.1", "2026-12-26", "兼容性说明：Windows 10 2004（20H1）及以上可运行（需安装 WebView2 Runtime）；关于页平台标注改为 Windows 11 / 10"),
    ("1.2.0", "2026-12-26", "配对新设备：搜索附近未配对的蓝牙设备并一键配对；支持键盘 / 鼠标 / 手柄 / 打印机等所有蓝牙设备的连接与断开；可调起 Windows「添加设备」向导；自动适配 WebView2 启动参数"),
    ("1.1.0", "2026-12-26", "设备音量 / 静音 / 设为默认输出；正在发声指示；信号强度（上次发现）；使用说明 · 免责声明 · 关于与检查更新 · 兰兰软件集 · GitHub 仓库"),
    ("1.0.0", "2026-12-26", "首版：一键连接 / 断开已配对蓝牙设备，托盘 + 全局热键 + 开机自启"),
]

# English changelog (shown on the About page when the UI language is English)
CHANGELOG_EN = [
    ("1.4.1", "2026-12-27", "Stability fix: the rare freeze when clicking 中文 / EN — removed the risky AttachThreadInput call when bringing the window to front, and added a UI watchdog (2-second heartbeat; after 9 unresponsive seconds it logs all thread stacks to app.log and restarts itself); steadier window-height syncing"),
    ("1.4.0", "2026-12-27", "Bilingual UI: a 中文 / EN segmented toggle at the top switches the whole interface to English — main view, pairing page, settings, help, disclaimer, about & updates and the tray menu; the choice is remembered; bilingual README"),
    ("1.3.0", "2026-12-27", "Better sound: connecting audio devices now brings up A2DP stereo and sets it as the default output; amber Hands-Free notice with one-click “Switch to stereo”; faster, fuller device scan with just-powered-on devices pinned as “Just appeared” and strong / medium / weak signal tags; card “⋯” menu to unpair / re-pair; phones & tablets list what their real services allow (file transfer, tethering, media audio…); fixes error 87 when connecting some devices"),
    ("1.2.1", "2026-12-26", "Compatibility notes: runs on Windows 10 2004 (20H1) or later with WebView2 Runtime; About page lists Windows 11 / 10"),
    ("1.2.0", "2026-12-26", "Pair new devices: scan for unpaired Bluetooth devices nearby and pair in one click; connect / disconnect keyboards, mice, gamepads, printers and more; open the Windows “Add a device” wizard; auto-tuned WebView2 launch flags"),
    ("1.1.0", "2026-12-26", "Per-device volume / mute / set default output; playing indicator; signal strength (last discovery); Help, Disclaimer, About & updates, Lanlan Software Collection, GitHub repository"),
    ("1.0.0", "2026-12-26", "First release: one-click connect / disconnect for paired Bluetooth devices, tray icon, global hotkey and start with Windows"),
]
