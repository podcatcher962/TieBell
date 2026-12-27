# -*- coding: utf-8 -*-
"""系铃（TieBell）· Windows 11 / 10 蓝牙设备一键连接 / 断开。

入口：pywebview（WebView2）负责界面，bt_core 负责蓝牙，本文件负责窗口 / 托盘 / 全局热键 /
单实例 / 工作线程。
"""
from __future__ import annotations

# 在导入 pywebview 之前清掉 Electron 系终端注入的环境变量，避免 WebView2 子进程被带偏
import os as _os
for _k in ("ELECTRON_RUN_AS_NODE", "NODE_OPTIONS", "NODE_EXTRA_CA_CERTS"):
    _os.environ.pop(_k, None)
# 某些环境（受限桌面 / 远程 / 沙箱）下 WebView2 不带参数会初始化失败：默认关闭沙箱与 GPU 加速。
# 外部已显式设置时保留（比如调试时追加 --remote-debugging-port）。
_os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--no-sandbox --disable-gpu")

import argparse
import ctypes
from ctypes import wintypes as wt
import json
import logging
import queue
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
import winreg

from version import (
    APP_NAME, APP_ID, VERSION, RELEASE_DATE, REPO_URL, HUB_URL, HUB_TOOL_ID,
    VERSIONS_URLS, EXT_ALLOW, CHANGELOG, CHANGELOG_EN, COPYRIGHT, LICENSE, APP_EN, AUTHOR,
)

WIDTH = 420
HEIGHT_INIT = 520
HEIGHT_MIN = 300
HEIGHT_MAX = 880

IS_FROZEN = bool(getattr(sys, "frozen", False))
BASE_DIR = getattr(sys, "_MEIPASS", _os.path.dirname(_os.path.abspath(__file__)))
DATA_DIR = _os.path.join(_os.environ.get("APPDATA", _os.path.expanduser("~")), APP_ID + ("Dev" if "--dev" in sys.argv else ""))
SETTINGS_FILE = _os.path.join(DATA_DIR, "settings.json")
MEMO_FILE = _os.path.join(DATA_DIR, "services.json")
LOG_FILE = _os.path.join(DATA_DIR, "app.log")
ICON_FILE = _os.path.join(BASE_DIR, "assets", "app.ico")

_os.makedirs(DATA_DIR, exist_ok=True)
try:
    if _os.path.exists(LOG_FILE) and _os.path.getsize(LOG_FILE) > 400_000:
        try:
            _os.replace(LOG_FILE, LOG_FILE + ".old")
        except Exception:
            pass
except Exception:
    pass
logging.basicConfig(
    filename=LOG_FILE, filemode="a", encoding="utf-8", level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("tiebell")
_START_TS = time.time()
_last_ping = 0.0

# 开发模式：每 20 秒把各线程栈打到 stderr（排查卡死用，正式运行不启用）
if "--dev" in sys.argv:
    try:
        import faulthandler
        if sys.stderr is not None:
            faulthandler.dump_traceback_later(20, repeat=True, file=sys.stderr)
    except Exception:
        pass

sys.path.insert(0, BASE_DIR)
import bt_core  # noqa: E402
import audio_core  # noqa: E402
import bt_aep  # noqa: E402
import bt_pair  # noqa: E402

bt_core.configure(MEMO_FILE)

# --------------------------------------------------------------------------- Win32
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_u32 = ctypes.WinDLL("user32", use_last_error=True)
_shell = ctypes.WinDLL("shell32", use_last_error=True)
_dwm = ctypes.WinDLL("dwmapi")

_HANDLE = ctypes.c_void_p
_WNDPROC_T = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, _HANDLE, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)

_k32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
_k32.GetModuleHandleW.restype = _HANDLE
_k32.GetCurrentThreadId.restype = wt.DWORD
_k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
_k32.CreateMutexW.restype = _HANDLE

_u32.DefWindowProcW.argtypes = [_HANDLE, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
_u32.DefWindowProcW.restype = ctypes.c_ssize_t
_u32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, _HANDLE, _HANDLE, _HANDLE, _HANDLE]
_u32.CreateWindowExW.restype = _HANDLE
_u32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
_u32.FindWindowW.restype = _HANDLE
_u32.PostMessageW.argtypes = [_HANDLE, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
_u32.PostMessageW.restype = wt.BOOL
_u32.SendMessageW.argtypes = [_HANDLE, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
_u32.SendMessageW.restype = ctypes.c_ssize_t
_u32.LoadImageW.argtypes = [_HANDLE, wt.LPCWSTR, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
_u32.LoadImageW.restype = _HANDLE
_u32.LoadIconW.argtypes = [_HANDLE, ctypes.c_void_p]
_u32.LoadIconW.restype = _HANDLE
_u32.LoadCursorW.argtypes = [_HANDLE, ctypes.c_void_p]
_u32.LoadCursorW.restype = _HANDLE
_u32.RegisterClassExW.argtypes = [ctypes.c_void_p]
_u32.RegisterClassExW.restype = wt.ATOM
_u32.UnregisterClassW.argtypes = [wt.LPCWSTR, _HANDLE]
_u32.UnregisterClassW.restype = wt.BOOL
_u32.RegisterWindowMessageW.argtypes = [wt.LPCWSTR]
_u32.RegisterWindowMessageW.restype = ctypes.c_uint
_u32.RegisterHotKey.argtypes = [_HANDLE, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
_u32.RegisterHotKey.restype = wt.BOOL
_u32.UnregisterHotKey.argtypes = [_HANDLE, ctypes.c_int]
_u32.UnregisterHotKey.restype = wt.BOOL
_u32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
_u32.GetCursorPos.restype = wt.BOOL
_u32.SetForegroundWindow.argtypes = [_HANDLE]
_u32.SetForegroundWindow.restype = wt.BOOL
_u32.GetForegroundWindow.restype = _HANDLE
_u32.BringWindowToTop.argtypes = [_HANDLE]
_u32.BringWindowToTop.restype = wt.BOOL
_u32.ShowWindow.argtypes = [_HANDLE, ctypes.c_int]
_u32.ShowWindow.restype = wt.BOOL
_u32.SetWindowPos.argtypes = [_HANDLE, _HANDLE, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
_u32.SetWindowPos.restype = wt.BOOL
_u32.GetWindowRect.argtypes = [_HANDLE, ctypes.POINTER(wt.RECT)]
_u32.GetWindowRect.restype = wt.BOOL
_u32.IsWindowVisible.argtypes = [_HANDLE]
_u32.IsWindowVisible.restype = wt.BOOL
_u32.IsIconic.argtypes = [_HANDLE]
_u32.IsIconic.restype = wt.BOOL
_u32.SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
_u32.SystemParametersInfoW.restype = wt.BOOL
_u32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
_u32.AttachThreadInput.restype = wt.BOOL
_u32.GetWindowThreadProcessId.argtypes = [_HANDLE, ctypes.POINTER(wt.DWORD)]
_u32.GetWindowThreadProcessId.restype = wt.DWORD
_u32.GetWindowTextW.argtypes = [_HANDLE, wt.LPWSTR, ctypes.c_int]
_u32.GetWindowTextW.restype = ctypes.c_int
_u32.GetClassNameW.argtypes = [_HANDLE, wt.LPWSTR, ctypes.c_int]
_u32.GetClassNameW.restype = ctypes.c_int
_u32.EnumWindows.argtypes = [ctypes.c_void_p, ctypes.c_ssize_t]
_u32.EnumWindows.restype = wt.BOOL
_u32.GetDpiForWindow.argtypes = [_HANDLE]
_u32.GetDpiForWindow.restype = ctypes.c_uint
_u32.GetMessageW.argtypes = [ctypes.c_void_p, _HANDLE, ctypes.c_uint, ctypes.c_uint]
_u32.GetMessageW.restype = wt.BOOL
_u32.TranslateMessage.argtypes = [ctypes.c_void_p]
_u32.TranslateMessage.restype = wt.BOOL
_u32.DispatchMessageW.argtypes = [ctypes.c_void_p]
_u32.DispatchMessageW.restype = ctypes.c_ssize_t
_u32.PostQuitMessage.argtypes = [ctypes.c_int]
_u32.PostQuitMessage.restype = None
_u32.DestroyWindow.argtypes = [_HANDLE]
_u32.DestroyWindow.restype = wt.BOOL
_u32.CreatePopupMenu.restype = _HANDLE
_u32.AppendMenuW.argtypes = [_HANDLE, ctypes.c_uint, ctypes.c_size_t, wt.LPCWSTR]
_u32.AppendMenuW.restype = wt.BOOL
_u32.TrackPopupMenu.argtypes = [_HANDLE, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_int, _HANDLE, ctypes.c_void_p]
_u32.TrackPopupMenu.restype = ctypes.c_int
_u32.DestroyMenu.argtypes = [_HANDLE]
_u32.DestroyMenu.restype = wt.BOOL
_u32.SetTimer.argtypes = [_HANDLE, ctypes.c_size_t, ctypes.c_uint, ctypes.c_void_p]
_u32.SetTimer.restype = ctypes.c_size_t
_u32.KillTimer.argtypes = [_HANDLE, ctypes.c_size_t]
_u32.KillTimer.restype = wt.BOOL

_shell.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.c_void_p]
_shell.Shell_NotifyIconW.restype = wt.BOOL
_shell.ExtractIconW.argtypes = [_HANDLE, wt.LPCWSTR, ctypes.c_uint]
_shell.ExtractIconW.restype = _HANDLE
_shell.ExtractIconExW.argtypes = [wt.LPCWSTR, ctypes.c_int, ctypes.POINTER(_HANDLE), ctypes.POINTER(_HANDLE), ctypes.c_uint]
_shell.ExtractIconExW.restype = ctypes.c_uint

_dwm.DwmSetWindowAttribute.argtypes = [_HANDLE, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
_dwm.DwmSetWindowAttribute.restype = ctypes.c_long


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", _WNDPROC_T),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", _HANDLE),
        ("hIcon", _HANDLE), ("hCursor", _HANDLE), ("hbrBackground", _HANDLE),
        ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR), ("hIconSm", _HANDLE),
    ]


class GUID_S(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD), ("hWnd", _HANDLE), ("uID", wt.UINT), ("uFlags", wt.UINT),
        ("uCallbackMessage", wt.UINT), ("hIcon", _HANDLE), ("szTip", wt.WCHAR * 128),
        ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
        ("uVersion", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
        ("guidItem", GUID_S), ("hBalloonIcon", _HANDLE),
    ]


class MSG_S(ctypes.Structure):
    _fields_ = [
        ("hwnd", _HANDLE), ("message", wt.UINT), ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t), ("time", wt.DWORD), ("pt", wt.POINT), ("lPrivate", wt.DWORD),
    ]


WM_APP = 0x8000
WM_TRAY = WM_APP + 1
WM_SECOND_INSTANCE = WM_APP + 2
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_HOTKEY = 0x0312

NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 0x1, 0x2, 0x4
MF_STRING, MF_SEPARATOR = 0x0, 0x800
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY = 0x2, 0x100, 0x80
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
IMAGE_ICON = 1
LR_LOADFROMFILE, LR_DEFAULTSIZE = 0x10, 0x40
SW_SHOWNORMAL, SW_RESTORE = 1, 9
SPI_GETWORKAREA = 0x0030
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 0x1, 0x2, 0x4, 0x10
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
WM_SETTINGCHANGE = 0x001A

HOTKEYS = [
    (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x42, "Ctrl+Alt+B"),
    (MOD_CONTROL | MOD_ALT | MOD_SHIFT | MOD_NOREPEAT, 0x42, "Ctrl+Alt+Shift+B"),
]

# --------------------------------------------------------------------------- settings
def load_settings() -> dict:
    data = {"pinned": False, "auto_default": True, "lang": "zh"}
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            data["pinned"] = bool(raw.get("pinned", False))
            data["auto_default"] = bool(raw.get("auto_default", True))
            if raw.get("lang") in ("zh", "en"):
                data["lang"] = raw.get("lang")
    except Exception:
        pass
    return data


def save_settings() -> None:
    try:
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(ctrl.settings, f, ensure_ascii=False)
        _os.replace(tmp, SETTINGS_FILE)
    except Exception:
        log.exception("save settings failed")


_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_NAME = "TieBell"


def _autostart_command() -> str:
    if IS_FROZEN:
        return f'"{sys.executable}" --minimized'
    pyw = _os.path.join(_os.path.dirname(sys.executable), "pythonw.exe")
    exe = pyw if _os.path.exists(pyw) else sys.executable
    return f'"{exe}" "{_os.path.abspath(__file__)}" --dev --minimized'


def autostart_get() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
            val, _ = winreg.QueryValueEx(k, _RUN_NAME)
            return bool(val)
    except OSError:
        return False


def autostart_set(enable: bool) -> bool:
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enable:
                winreg.SetValueEx(k, _RUN_NAME, 0, winreg.REG_SZ, _autostart_command())
            else:
                try:
                    winreg.DeleteValue(k, _RUN_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        log.exception("autostart_set failed")
        return False


# --------------------------------------------------------------------------- window helpers
_main_hwnd: int | None = None
_win = None  # pywebview window
_tray = None
_quitting = False


def find_main_hwnd(timeout: float = 6.0) -> int | None:
    pid = _k32.GetCurrentProcessId()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wt.BOOL, _HANDLE, ctypes.c_ssize_t)
        def _cb(h, _l):
            p = wt.DWORD()
            _u32.GetWindowThreadProcessId(h, ctypes.byref(p))
            if p.value == pid:
                tb = ctypes.create_unicode_buffer(128)
                _u32.GetWindowTextW(h, tb, 128)
                if tb.value == APP_NAME:
                    found.append(int(h))
            return True

        _u32.EnumWindows(ctypes.cast(_cb, ctypes.c_void_p), 0)
        if found:
            return found[0]
        time.sleep(0.1)
    return None


def style_window(hwnd: int) -> None:
    try:
        v = ctypes.c_int(2)  # DWMWCP_ROUND
        _dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(v), ctypes.sizeof(v))
        v = ctypes.c_int(1)  # DWMWA_USE_IMMERSIVE_DARK_MODE
        _dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:
        pass


def anchor_panel() -> None:
    """把面板贴到工作区右下角（托盘上方）。"""
    hwnd = _main_hwnd
    if not hwnd:
        return
    rc = wt.RECT()
    if not _u32.GetWindowRect(hwnd, ctypes.byref(rc)):
        return
    w, h = rc.right - rc.left, rc.bottom - rc.top
    work = wt.RECT()
    _u32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(work), 0)
    dpi = _u32.GetDpiForWindow(hwnd) or 96
    margin = int(round(14 * dpi / 96.0))
    x = work.right - w - margin
    y = work.bottom - h - margin
    _u32.SetWindowPos(hwnd, None, x, y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)


def panel_visible() -> bool:
    hwnd = _main_hwnd
    if not hwnd:
        return False
    return bool(_u32.IsWindowVisible(hwnd)) and not bool(_u32.IsIconic(hwnd))


def bring_to_front(hwnd: int) -> None:
    # 不用 AttachThreadInput：把任意工作线程挂到前台窗口线程的输入队列上，
    # 在窗口正被点击 / 切换时可能整条输入队列卡死，反而把界面拖成「未响应」。
    try:
        _u32.ShowWindow(hwnd, SW_SHOWNORMAL)
        _u32.BringWindowToTop(hwnd)
        _u32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def show_panel() -> None:
    if _win is None:
        return
    try:
        _win.show()
        _win.restore()
    except Exception:
        log.exception("show_panel")
    try:
        _win.on_top = bool(ctrl.settings.get("pinned", False))
    except Exception:
        pass
    anchor_panel()
    if _main_hwnd:
        bring_to_front(_main_hwnd)


def hide_panel() -> None:
    if _win is None:
        return
    try:
        _win.hide()
    except Exception:
        log.exception("hide_panel")


def toggle_panel() -> None:
    if panel_visible():
        hide_panel()
    else:
        show_panel()


# --------------------------------------------------------------------------- tray + hotkey thread
class TrayHost(threading.Thread):
    def __init__(self, cls_name: str, tooltip: str):
        super().__init__(daemon=True, name="tray-host")
        self.cls_name = cls_name
        self.tooltip = tooltip
        self.hwnd = None
        self.hotkey_label = HOTKEYS[0][2]
        self.hotkey_ok = False
        self.ready = threading.Event()
        self._proc = _WNDPROC_T(self._wndproc)
        self._icon = None
        self._taskbar_msg = _u32.RegisterWindowMessageW("TaskbarCreated")

    # -- icon
    def _load_icon(self):
        ic = None
        if _os.path.exists(ICON_FILE):
            ic = _u32.LoadImageW(None, ICON_FILE, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if not ic:
            try:
                small = _HANDLE()
                large = _HANDLE()
                if _shell.ExtractIconExW(sys.executable, 0, ctypes.byref(large), ctypes.byref(small), 1) > 0:
                    ic = large.value or small.value
            except Exception:
                ic = None
        if not ic:
            ic = _u32.LoadIconW(None, ctypes.c_void_p(32512))
        return ic

    def _nid(self, flags: int) -> NOTIFYICONDATAW:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = flags
        if flags & NIF_MESSAGE:
            nid.uCallbackMessage = WM_TRAY
        if flags & NIF_ICON:
            nid.hIcon = self._icon
        if flags & NIF_TIP:
            nid.szTip = self.tooltip
        return nid

    def _add_icon(self):
        nid = self._nid(NIF_MESSAGE | NIF_ICON | NIF_TIP)
        return bool(_shell.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))

    def _show_menu(self):
        en = False
        try:
            en = (ctrl.settings.get("lang") == "en")
        except Exception:
            en = False
        menu = _u32.CreatePopupMenu()
        if en:
            label = "Hide panel" if panel_visible() else "Show panel"
            _u32.AppendMenuW(menu, MF_STRING, 1, label)
            _u32.AppendMenuW(menu, MF_STRING, 3, "Refresh devices")
            _u32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            _u32.AppendMenuW(menu, MF_STRING, 2, "Quit TieBell")
        else:
            label = "隐藏面板" if panel_visible() else "显示面板"
            _u32.AppendMenuW(menu, MF_STRING, 1, label)
            _u32.AppendMenuW(menu, MF_STRING, 3, "刷新设备列表")
            _u32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            _u32.AppendMenuW(menu, MF_STRING, 2, "退出系铃")
        pt = wt.POINT()
        _u32.GetCursorPos(ctypes.byref(pt))
        _u32.SetForegroundWindow(self.hwnd)
        cmd = _u32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY, pt.x, pt.y, 0, self.hwnd, None)
        _u32.PostMessageW(self.hwnd, 0, 0, 0)
        _u32.DestroyMenu(menu)
        if cmd == 1:
            toggle_panel()
        elif cmd == 2:
            request_quit()
        elif cmd == 3:
            ctrl.wake()

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAY:
                ev = int(lparam) & 0xFFFF
                if ev in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    toggle_panel()
                elif ev == WM_RBUTTONUP:
                    self._show_menu()
                return 0
            if msg == WM_HOTKEY:
                toggle_panel()
                return 0
            if msg == WM_SECOND_INSTANCE:
                show_panel()
                return 0
            if msg == WM_CLOSE:
                _u32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                try:
                    nid = self._nid(0)
                    _shell.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
                except Exception:
                    pass
                _u32.PostQuitMessage(0)
                return 0
            if self._taskbar_msg and msg == self._taskbar_msg:
                self._add_icon()
                return 0
        except Exception:
            log.exception("wndproc")
        return _u32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def run(self):
        try:
            hinst = _k32.GetModuleHandleW(None)
            self._icon = self._load_icon()
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._proc
            wc.hInstance = hinst
            wc.hIcon = self._icon
            wc.hCursor = _u32.LoadCursorW(None, ctypes.c_void_p(32512))
            wc.lpszClassName = self.cls_name
            _u32.RegisterClassExW(ctypes.byref(wc))
            self.hwnd = _u32.CreateWindowExW(0, self.cls_name, "TieBell Tray", 0, 0, 0, 0, 0, None, None, hinst, None)
            if not self.hwnd:
                log.error("CreateWindowExW failed: %s", ctypes.get_last_error())
                self.ready.set()
                return
            self._add_icon()
            for mods, vk, label in HOTKEYS:
                if _u32.RegisterHotKey(self.hwnd, 1, mods, vk):
                    self.hotkey_label, self.hotkey_ok = label, True
                    break
            if not self.hotkey_ok:
                log.warning("no hotkey could be registered")
            ctrl.hotkey = self.hotkey_label
            ctrl.hotkey_ok = self.hotkey_ok
            self.ready.set()
            msg = MSG_S()
            while True:
                r = _u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if r <= 0:
                    break
                _u32.TranslateMessage(ctypes.byref(msg))
                _u32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            log.exception("tray thread crashed")
            self.ready.set()

    def stop(self):
        if self.hwnd:
            try:
                _u32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
            except Exception:
                pass


def request_quit() -> None:
    global _quitting
    _quitting = True
    log.info("quit requested")
    try:
        if _win is not None:
            _win.destroy()
    except Exception:
        log.exception("destroy failed")
    try:
        if _tray is not None:
            _tray.stop()
    except Exception:
        pass


# --------------------------------------------------------------------------- audio / signal helpers
_AUDIO_PREFER = ("立体声", "stereo", "headphones", "扬声器", "speakers")
_AUDIO_AVOID = ("hands-free", "handsfree", "ag audio", "headset", "免提")


def _match_audio(dev_name: str, endpoints: list) -> dict | None:
    """把蓝牙设备名对应到它的播放端点：优先 A2DP 立体声，避开免提（Hands-Free AG）。"""
    key = str(dev_name or "").strip().lower()
    if not key or not endpoints:
        return None
    cands = [e for e in endpoints if key in str(e.get("name", "")).lower()]
    if not cands:
        return None

    def _score(e: dict) -> int:
        nm = str(e.get("name", "")).lower()
        s = 0
        if any(x in nm for x in _AUDIO_PREFER):
            s += 2
        if any(x in nm for x in _AUDIO_AVOID):
            s -= 3
        if e.get("default"):
            s += 1
        return s

    cands.sort(key=_score, reverse=True)
    return cands[0]


def _cmp_ver(a: str, b: str) -> int:
    """按数字段比较版本号：1.10.0 > 1.9.9。"""
    def _parts(s):
        out = []
        for p in str(s or "0").lstrip("vV").split("."):
            try:
                out.append(int("".join(ch for ch in p if ch.isdigit()) or "0"))
            except Exception:
                out.append(0)
        return out
    pa, pb = _parts(a), _parts(b)
    for i in range(max(len(pa), len(pb))):
        x = pa[i] if i < len(pa) else 0
        y = pb[i] if i < len(pb) else 0
        if x != y:
            return 1 if x > y else -1
    return 0


def _fetch_text(url: str, timeout: float = 6.0) -> str:
    """读版本清单：先用系统自带 curl（--max-time 硬上限），失败再用 Python 直连兜底。"""
    last: Exception | None = None
    try:
        import subprocess
        flags = 0x08000000 if _os.name == "nt" else 0  # CREATE_NO_WINDOW
        p = subprocess.run(
            ["curl", "-sL", "--max-time", str(int(timeout)), "-A", f"TieBell/{VERSION}", url],
            capture_output=True, timeout=timeout + 1.5, creationflags=flags,
        )
        if p.returncode == 0 and p.stdout:
            return p.stdout.decode("utf-8", "replace")
        last = OSError(f"curl rc={p.returncode}")
    except Exception as e:
        last = e
    try:
        req = urllib.request.Request(url, headers={"User-Agent": f"TieBell/{VERSION}", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=min(4.0, timeout)) as r:
            return r.read(2_500_000).decode("utf-8", "replace")
    except Exception as e:
        last = e
    raise last if last is not None else OSError("fetch failed")


def _fetch_versions(timeout_each: float = 6.0, overall: float = 10.0):
    """并行抓主站与备用地址，谁先成功用谁；总耗时封顶 overall 秒。"""
    q: "queue.Queue[dict]" = queue.Queue()

    def worker(u: str) -> None:
        try:
            doc = json.loads(_fetch_text(u, timeout_each))
            if isinstance(doc, dict):
                q.put(doc)
        except Exception as e:
            log.warning("check_update fetch failed: %s (%r)", u, e)

    for u in VERSIONS_URLS:
        threading.Thread(target=worker, args=(u,), daemon=True, name="upd-fetch").start()
    end = time.time() + overall
    while True:
        left = end - time.time()
        if left <= 0:
            return None
        try:
            return q.get(timeout=left)
        except queue.Empty:
            return None


def check_update() -> dict:
    """检查更新：只读一次版本清单（podcatcher962.github.io/versions.json），不带任何本机信息。"""
    doc = _fetch_versions()
    if not isinstance(doc, dict):
        return {"ok": False, "error": "network", "current": VERSION}
    tools = doc.get("tools") if isinstance(doc.get("tools"), list) else []
    tool = None
    for t in tools:
        if isinstance(t, dict) and str(t.get("id", "")).lower() == HUB_TOOL_ID:
            tool = t
            break
    checked_at = time.strftime("%Y-%m-%d %H:%M")
    if tool is None:
        return {"ok": True, "state": "unlisted", "current": VERSION, "checked_at": checked_at}
    builds = []
    for b in (tool.get("builds") or []):
        if not isinstance(b, dict):
            continue
        urls = []
        for x in (b.get("urls") or []):
            if isinstance(x, dict) and x.get("u"):
                urls.append({"m": str(x.get("m", "")), "u": str(x.get("u"))})
        builds.append({
            "file": str(b.get("file", "")),
            "size": int(b.get("size") or 0),
            "sha256": str(b.get("sha256", "")),
            "urls": urls,
        })
    latest = str(tool.get("version") or "")
    state = "newer" if _cmp_ver(latest, VERSION) > 0 else "latest"
    return {
        "ok": True, "state": state, "current": VERSION, "latest": latest,
        "released": str(tool.get("released") or ""), "builds": builds,
        "checked_at": checked_at,
    }


# --------------------------------------------------------------------------- controller (worker + state)
class Controller:
    def __init__(self, start_minimized: bool):
        self.lock = threading.RLock()
        self.jobs: "queue.Queue[tuple]" = queue.Queue()
        self.ready = threading.Event()
        self.stop = False
        self.start_minimized = start_minimized
        self.shown_once = False
        self.settings = load_settings()
        self.devices: list[dict] = []
        self.adapter: dict = {"ok": True, "reason": "", "name": "蓝牙适配器", "total": 0, "connected": 0}
        self.pending: dict | None = None
        self.events: list[dict] = []
        self._seq = 0
        self.hotkey = HOTKEYS[0][2]
        self.hotkey_ok = True
        # 音量 / 信号（后台服务，可为 None）
        self.audio_svc = None
        self.signal_svc = None
        self.audio: list[dict] = []
        self.signals: dict[str, dict] = {}
        self.pair_svc = None

    # -- events
    def add_event(self, **kw) -> None:
        with self.lock:
            self._seq += 1
            kw["seq"] = self._seq
            self.events.append(kw)

    def settings_info(self) -> dict:
        return {
            "pinned": bool(self.settings.get("pinned", False)),
            "auto_default": bool(self.settings.get("auto_default", True)),
            "lang": self.settings.get("lang", "zh") if self.settings.get("lang") in ("zh", "en") else "zh",
            "autostart": autostart_get(),
            "hotkey": self.hotkey,
            "hotkey_ok": bool(self.hotkey_ok),
            "version": VERSION,
            "release": RELEASE_DATE,
            "copyright": COPYRIGHT,
            "license": LICENSE,
            "author": AUTHOR,
            "repo": REPO_URL,
            "hub": HUB_URL,
            "changelog": [list(x) for x in CHANGELOG],
            "changelog_en": [list(x) for x in CHANGELOG_EN],
            "audio_ok": bool(self.audio_svc is not None and getattr(self.audio_svc, "ok", False)),
            "signal_ok": bool(bt_aep.AVAILABLE and self.signal_svc is not None and bool(self.signals)),
        }

    # -- audio / signal extras
    def poll_extras(self) -> None:
        if self.audio_svc is not None:
            try:
                self.audio = self.audio_svc.snapshot()
            except Exception:
                log.exception("audio snapshot failed")
        if self.signal_svc is not None:
            try:
                self.signals = self.signal_svc.snapshot()
            except Exception:
                log.exception("signal snapshot failed")

    def _build_devices(self) -> list[dict]:
        eps = self.audio or []
        sig = self.signals or {}
        out = []
        for d in self.devices:
            dd = dict(d)
            ep = _match_audio(d.get("name", ""), eps)
            if ep is not None:
                _en = str(ep.get("name", "")).lower()
                dd["audio"] = {
                    "id": ep["id"], "volume": ep["volume"], "mute": bool(ep["mute"]),
                    "default": bool(ep["default"]), "peak": ep["peak"],
                    "rate": ep["rate"], "bits": ep["bits"], "channels": ep["channels"],
                    "name": ep["name"],
                    # 免提通道（HFP）：16kHz 单声道，声音又轻又闷 —— 提示并提供一键切回立体声
                    "hfp": bool(any(x in _en for x in ("hands-free", "handsfree", "hands free", "免提", "hfp"))),
                }
            else:
                dd["audio"] = None
            s = sig.get(str(d.get("id", "")).upper())
            dd["signal"] = int(s.get("rssi", 0)) if s else 0
            out.append(dd)
        return out

    def payload(self, include_events: bool = True) -> tuple[dict, int]:
        with self.lock:
            events = list(self.events) if include_events else []
            max_seq = max((e["seq"] for e in events), default=0)
            data = {
                "devices": self._build_devices(),
                "adapter": dict(self.adapter),
                "pending": dict(self.pending) if self.pending else None,
                "events": events,
                "settings": self.settings_info(),
                "version": VERSION,
            }
        return data, max_seq

    def ack_events(self, max_seq: int) -> None:
        if max_seq <= 0:
            return
        with self.lock:
            self.events = [e for e in self.events if e["seq"] > max_seq]

    def wake(self) -> None:
        # 放一个空任务进去，让工作线程立刻醒来刷新并推送
        self.jobs.put(("refresh", "", ""))
        if self.signal_svc is not None:
            try:
                self.signal_svc.wake()
            except Exception:
                pass

    # -- actions (called from API / worker)
    def finish_action(self, op: str, dev_id: str, name: str, res: dict) -> None:
        with self.lock:
            self.pending = None
        extra = dict(res.get("extra") or {})
        self.add_event(type="result", op=op, id=dev_id, name=name, ok=bool(res.get("ok")),
                       key=res.get("key", ""), code=int(res.get("code", 0)), **extra)
        log.info("action %s %s -> ok=%s key=%s code=%s %s", op, name, res.get("ok"), res.get("key"), res.get("code"), extra or "")

    def do_disconnect_all(self) -> None:
        snap = bt_core.snapshot()
        with self.lock:
            self.devices, self.adapter = snap["devices"], snap["adapter"]
        targets = [d for d in snap["devices"] if d["connected"]]
        failed = []
        for d in targets:
            try:
                res = bt_core.disconnect_device(bt_core.parse_addr(d["id"]))
            except Exception:
                log.exception("disconnect_all item")
                res = {"ok": False, "key": "failed", "code": 0}
            if not res.get("ok"):
                failed.append(d["name"])
        with self.lock:
            self.pending = None
        self.add_event(type="result", op="disconnect_all", id="", name="", ok=not failed, key="disconnected" if not failed else "disconnect_failed", code=0, count=len(targets), failed=failed)
        log.info("disconnect_all count=%s failed=%s", len(targets), failed)

    # -- audio helpers (worker / API)
    def _stereo_endpoint(self, dev_name: str) -> dict | None:
        """在活跃端点里找这台设备的立体声端点（避开 Hands-Free 免提）。"""
        try:
            eps = self.audio_svc.snapshot() if self.audio_svc is not None else []
        except Exception:
            eps = []
        key = str(dev_name or "").strip().lower()
        if not key:
            return None
        cands = []
        for e in eps:
            nm = str(e.get("name", "")).lower()
            if key not in nm:
                continue
            if any(x in nm for x in ("hands-free", "handsfree", "hands free", "免提", "hfp")):
                continue
            cands.append(e)
        if not cands:
            return None
        cands.sort(key=lambda e: (0 if e.get("default") else 1, -(int(e.get("channels") or 0))))
        return cands[0]

    def _wait_stereo_endpoint(self, dev_name: str, timeout: float = 5.0) -> dict | None:
        end = time.monotonic() + timeout
        while True:
            ep = self._stereo_endpoint(dev_name)
            if ep is not None:
                return ep
            if time.monotonic() >= end:
                return None
            time.sleep(0.22)

    def _auto_default_audio(self, dev_name: str) -> str:
        """连上音频设备后，把系统默认输出切到它的立体声端点；返回端点名（没切返回空）。"""
        if not self.settings.get("auto_default", True) or self.audio_svc is None:
            return ""
        ep = self._wait_stereo_endpoint(dev_name, 5.2)
        if ep is None:
            return ""
        try:
            self.audio_svc.cmd.put(("default", ep["id"]))
            log.info("auto default audio -> %s (%s)", ep.get("name"), ep["id"])
            return str(ep.get("name", ""))
        except Exception:
            log.exception("auto default audio failed")
            return ""

    # -- worker thread
    def worker_loop(self) -> None:
        if not self.ready.wait(25):
            log.warning("ui never became ready; worker continues anyway")
        last_fp = None
        force = True
        while not self.stop:
            job = None
            try:
                job = self.jobs.get(timeout=0.7)
            except queue.Empty:
                pass
            if job is not None:
                op, dev_id, name = job
                log.info("job start %s %s", op, name)
                try:
                    if op == "refresh":
                        force = True
                    elif op == "disconnect_all":
                        self.push_now(include_events=True)  # 先把「正在断开」推给界面
                        self.do_disconnect_all()
                    elif op in ("connect", "disconnect"):
                        self.push_now(include_events=True)  # 先把「连接中/断开中」推给界面
                        addr = bt_core.parse_addr(dev_id)
                        if op == "connect":
                            res = bt_core.connect_device(addr)
                            if res.get("ok") and res.get("key") == "connected":
                                dev = next((d for d in self.devices if d["id"] == dev_id), None)
                                kind = (dev or {}).get("kind", "")
                                if kind in ("headphones", "speaker", "audio", "mic"):
                                    # 立体声端点可能晚 1~3 秒才出来；等它出来顺手设成默认输出
                                    self.poll_extras()
                                    epname = self._auto_default_audio(name)
                                    if epname:
                                        res = dict(res, extra={"auto_default": True})
                            else:
                                res = dict(res)
                        else:
                            res = bt_core.disconnect_device(addr)
                        self.finish_action(op, dev_id, name, res)
                    elif op == "unpair":
                        self.push_now(include_events=True)
                        addr = bt_core.parse_addr(dev_id)
                        res = bt_core.unpair_device(addr)
                        self.finish_action("unpair", dev_id, name, res)
                    elif op == "repair":
                        self.push_now(include_events=True)
                        addr = bt_core.parse_addr(dev_id)
                        res = bt_core.unpair_device(addr)
                        self.finish_action("repair", dev_id, name, res)
                    elif op == "stereo":
                        addr = bt_core.parse_addr(dev_id)
                        r = bt_core.kick_stereo(addr)
                        epname = ""
                        if r.get("ok"):
                            epname = self._auto_default_audio(name) or ""
                        if r.get("ok"):
                            res = {"ok": True, "key": "stereo", "code": 0, "extra": {"ep": epname}}
                        else:
                            res = {"ok": False, "key": r.get("key", "failed"), "code": int(r.get("code", 0))}
                        self.finish_action("stereo", dev_id, name, res)
                except Exception:
                    log.exception("job failed: %s %s", op, dev_id)
                    with self.lock:
                        if self.pending:
                            self.pending = None
                    self.add_event(type="result", op=op, id=dev_id, name=name, ok=False, key="failed", code=0)
                force = True

            # 轮询设备状态
            try:
                snap = bt_core.snapshot()
                with self.lock:
                    self.devices = snap["devices"]
                    self.adapter = snap["adapter"]
            except Exception:
                log.exception("snapshot failed")
            try:
                self.poll_extras()
            except Exception:
                log.exception("poll extras failed")

            self.push_now(include_events=True, only_if_changed=not force, last_fp=last_fp)
            if self._last_push_ok:
                last_fp = self._last_fp
                force = False
            time.sleep(0.25)

    def push_now(self, include_events: bool = True, only_if_changed: bool = False, last_fp: str | None = None) -> None:
        data, max_seq = self.payload(include_events=include_events)
        core = json.dumps({
            "devices": data["devices"], "adapter": data["adapter"], "pending": data["pending"],
            "settings": data["settings"],
        }, sort_keys=True, ensure_ascii=False)
        self._last_push_ok = False
        self._last_fp = core
        if only_if_changed and not data["events"] and core == last_fp:
            self._last_push_ok = True
            return
        if _win is None:
            return
        script = "window.__btPush && window.__btPush(" + json.dumps(data, ensure_ascii=False) + ");"
        try:
            _win.evaluate_js(script)
            self._last_push_ok = True
            if data["events"] or data["pending"]:
                log.info("push ok pending=%s events=%s", data["pending"], [e.get("seq") for e in data["events"]])
            self.ack_events(max_seq)
        except Exception:
            log.exception("push failed")


ctrl: Controller = None  # type: ignore


# --------------------------------------------------------------------------- JS API
def _ui_ping():
    global _last_ping
    _last_ping = time.time()
    return {"ok": True}


class Api:
    def ping(self):
        return _ui_ping()

    def boot(self):
        _ui_ping()
        ctrl.ready.set()
        snap = bt_core.snapshot()
        with ctrl.lock:
            ctrl.devices, ctrl.adapter = snap["devices"], snap["adapter"]
        ctrl.poll_extras()
        data, _ = ctrl.payload(include_events=True)
        # boot 返回值里也带上事件；这些事件随后由 worker 再推一次时 JS 按 seq 去重
        return data

    def ui_ready(self, height=None):
        if height:
            self.resize(height)
        if not ctrl.start_minimized and not ctrl.shown_once:
            ctrl.shown_once = True
            show_panel()
        return {"ok": True}

    def resize(self, height):
        try:
            h = int(height)
        except Exception:
            return {"ok": False}
        h = max(HEIGHT_MIN, min(HEIGHT_MAX, h))
        if _win is not None:
            try:
                _win.resize(WIDTH, h)
            except Exception:
                log.exception("resize")
            threading.Timer(0.08, anchor_panel).start()
        return {"ok": True}

    def minimize(self):
        try:
            _win.minimize()
        except Exception:
            log.exception("minimize")
        return {"ok": True}

    def hide(self):
        hide_panel()
        return {"ok": True}

    def refresh(self):
        ctrl.wake()
        return {"ok": True}

    def toggle_pin(self):
        with ctrl.lock:
            ctrl.settings["pinned"] = not bool(ctrl.settings.get("pinned", False))
            pinned = ctrl.settings["pinned"]
        save_settings()
        if _win is not None:
            try:
                _win.on_top = pinned
            except Exception:
                log.exception("on_top")
        ctrl.wake()
        return {"ok": True, "settings": ctrl.settings_info()}

    def toggle_auto_default(self):
        with ctrl.lock:
            ctrl.settings["auto_default"] = not bool(ctrl.settings.get("auto_default", True))
        save_settings()
        ctrl.wake()
        return {"ok": True, "settings": ctrl.settings_info()}

    def set_lang(self, lang):
        lang = "en" if str(lang).lower().startswith("en") else "zh"
        with ctrl.lock:
            ctrl.settings["lang"] = lang
        save_settings()
        ctrl.wake()
        return {"ok": True, "settings": ctrl.settings_info()}

    def set_autostart(self, enable):
        ok = autostart_set(bool(enable))
        ctrl.wake()
        info = ctrl.settings_info()
        info["autostart_ok"] = ok
        return {"ok": ok, "settings": info}

    def connect(self, dev_id):
        log.info("api.connect %s", dev_id)
        with ctrl.lock:
            if ctrl.pending:
                return {"ok": False, "busy": True}
            dev = next((d for d in ctrl.devices if d["id"] == dev_id), None)
            if not dev:
                return {"ok": False, "error": "not_found"}
            if not dev.get("connectable"):
                return {"ok": False, "error": "no_service"}
            ctrl.pending = {"id": dev_id, "op": "connect", "name": dev["name"]}
            ctrl.jobs.put(("connect", dev_id, dev["name"]))
            return {"ok": True}

    def disconnect(self, dev_id):
        log.info("api.disconnect %s", dev_id)
        with ctrl.lock:
            if ctrl.pending:
                return {"ok": False, "busy": True}
            dev = next((d for d in ctrl.devices if d["id"] == dev_id), None)
            if not dev:
                return {"ok": False, "error": "not_found"}
            ctrl.pending = {"id": dev_id, "op": "disconnect", "name": dev["name"]}
            ctrl.jobs.put(("disconnect", dev_id, dev["name"]))
            return {"ok": True}

    def disconnect_all(self):
        log.info("api.disconnect_all")
        with ctrl.lock:
            if ctrl.pending:
                return {"ok": False, "busy": True}
            if not any(d["connected"] for d in ctrl.devices):
                return {"ok": False, "error": "none"}
            ctrl.pending = {"id": "*", "op": "disconnect_all", "name": ""}
            ctrl.jobs.put(("disconnect_all", "", ""))
            return {"ok": True}

    def unpair(self, dev_id):
        """解除配对（把设备从 Windows 删除）。"""
        log.info("api.unpair %s", dev_id)
        with ctrl.lock:
            if ctrl.pending:
                return {"ok": False, "busy": True}
            dev = next((d for d in ctrl.devices if d["id"] == dev_id), None)
            if not dev:
                return {"ok": False, "error": "not_found"}
            ctrl.pending = {"id": dev_id, "op": "unpair", "name": dev["name"]}
            ctrl.jobs.put(("unpair", dev_id, dev["name"]))
            return {"ok": True}

    def repair(self, dev_id):
        """重新配对：先解除配对，界面随后跳到「新设备」页自动重新搜索。"""
        log.info("api.repair %s", dev_id)
        with ctrl.lock:
            if ctrl.pending:
                return {"ok": False, "busy": True}
            dev = next((d for d in ctrl.devices if d["id"] == dev_id), None)
            if not dev:
                return {"ok": False, "error": "not_found"}
            ctrl.pending = {"id": dev_id, "op": "repair", "name": dev["name"]}
            ctrl.jobs.put(("repair", dev_id, dev["name"]))
            return {"ok": True}

    def switch_stereo(self, dev_id):
        """声音很轻 / 显示免提通道时：把 A2DP 立体声拉起来并设为默认输出。"""
        log.info("api.switch_stereo %s", dev_id)
        with ctrl.lock:
            if ctrl.pending:
                return {"ok": False, "busy": True}
            dev = next((d for d in ctrl.devices if d["id"] == dev_id), None)
            if not dev:
                return {"ok": False, "error": "not_found"}
            ctrl.pending = {"id": dev_id, "op": "stereo", "name": dev["name"]}
            ctrl.jobs.put(("stereo", dev_id, dev["name"]))
            return {"ok": True}

    # -- 手机 / 平板连接后能做的事
    def open_file_send(self):
        """调起 Windows 蓝牙文件传送（发送文件到设备）。"""
        try:
            import subprocess
            exe = _os.path.join(_os.environ.get("SystemRoot", r"C:\\Windows"), "System32", "fsquirt.exe")
            if _os.path.isfile(exe):
                subprocess.Popen([exe, "-send"], close_fds=True)
                return {"ok": True}
            _os.startfile("ms-settings:bluetooth")
            return {"ok": True, "fallback": True}
        except Exception:
            log.exception("open_file_send failed")
            return {"ok": False, "error": "open_failed"}

    def open_file_recv(self):
        """调起 Windows 蓝牙文件接收。"""
        try:
            import subprocess
            exe = _os.path.join(_os.environ.get("SystemRoot", r"C:\\Windows"), "System32", "fsquirt.exe")
            if _os.path.isfile(exe):
                subprocess.Popen([exe, "-receive"], close_fds=True)
                return {"ok": True}
            _os.startfile("ms-settings:bluetooth")
            return {"ok": True, "fallback": True}
        except Exception:
            log.exception("open_file_recv failed")
            return {"ok": False, "error": "open_failed"}

    def open_network_center(self):
        """打开「网络连接」，配合手机开启蓝牙网络共享后使用「蓝牙网络连接」上网。"""
        try:
            import subprocess
            subprocess.Popen(["control.exe", "ncpa.cpl"], close_fds=True)
            return {"ok": True}
        except Exception:
            log.exception("open_network_center failed")
            try:
                _os.startfile("ms-settings:network-status")
                return {"ok": True}
            except Exception:
                return {"ok": False, "error": "open_failed"}

    def open_bluetooth_settings(self):
        try:
            _os.startfile("ms-settings:bluetooth")
        except Exception:
            log.exception("open settings")
        return {"ok": True}

    def open_devices_printers(self):
        """打开「设备和打印机」（Windows 里也可在这里移除设备）。"""
        try:
            import subprocess
            subprocess.Popen(["control.exe", "printers"], close_fds=True)
            return {"ok": True}
        except Exception:
            log.exception("open devices printers failed")
            return {"ok": False, "error": "open_failed"}

    # -- 音量（Core Audio）
    def set_volume(self, ep_id, value):
        svc = ctrl.audio_svc
        if svc is None:
            return {"ok": False, "error": "no_audio"}
        try:
            v = float(value)
        except Exception:
            return {"ok": False, "error": "bad_value"}
        svc.cmd.put(("vol", str(ep_id), max(0.0, min(1.0, v))))
        return {"ok": True}

    def toggle_mute(self, ep_id):
        svc = ctrl.audio_svc
        if svc is None:
            return {"ok": False, "error": "no_audio"}
        svc.cmd.put(("mute", str(ep_id)))
        return {"ok": True}

    def set_default_audio(self, ep_id):
        svc = ctrl.audio_svc
        if svc is None:
            return {"ok": False, "error": "no_audio"}
        log.info("api.set_default_audio %s", ep_id)
        svc.cmd.put(("default", str(ep_id)))
        return {"ok": True}

    # -- 配对新设备
    def pair_list(self):
        svc = ctrl.pair_svc
        if svc is None:
            return {"ok": False, "error": "no-winrt", "scanning": False, "seconds_left": 0,
                    "scan_seconds": 0, "devices": [], "pairing": None, "pair_result": None}
        return svc.snapshot()

    def pair_scan(self, seconds=None):
        svc = ctrl.pair_svc
        if svc is None:
            return {"ok": False, "error": "no-winrt"}
        try:
            sec = float(seconds) if seconds else 20.0
        except Exception:
            sec = 20.0
        svc.start_scan(max(5.0, min(40.0, sec)))
        return {"ok": True}

    def pair_stop(self):
        svc = ctrl.pair_svc
        if svc is not None:
            svc.stop_scan()
        return {"ok": True}

    def pair_device(self, dev_id):
        svc = ctrl.pair_svc
        if svc is None:
            return {"ok": False, "error": "no-winrt"}
        did = str(dev_id or "").strip().upper()
        if len(did) != 12 or any(ch not in "0123456789ABCDEF" for ch in did):
            return {"ok": False, "error": "bad_id"}
        if not svc.pair(did):
            return {"ok": False, "error": "not_found"}
        log.info("api.pair_device %s", did)
        return {"ok": True}

    def open_pair_wizard(self):
        """调起 Windows 自带的「添加设备」向导（需要输入 PIN 码等复杂配对时用）。"""
        try:
            import subprocess
            exe = _os.path.join(_os.environ.get("SystemRoot", r"C://Windows"), "System32", "devicepairingwizard.exe")
            if _os.path.isfile(exe):
                subprocess.Popen([exe], close_fds=True)
                return {"ok": True}
            _os.startfile("ms-settings:bluetooth")
            return {"ok": True}
        except Exception:
            log.exception("open_pair_wizard failed")
            return {"ok": False, "error": "open_failed"}

    # -- 外部链接 / 在线升级
    def open_url(self, url):
        u = str(url or "").strip()
        if not u or any(ch in u for ch in " \t\r\n") or not any(u.startswith(p) for p in EXT_ALLOW):
            log.warning("open_url blocked: %r", u[:120])
            return {"ok": False, "error": "blocked"}
        try:
            webbrowser.open(u)
            return {"ok": True}
        except Exception:
            log.exception("open_url failed")
            return {"ok": False, "error": "open_failed"}

    def open_hub(self):
        return self.open_url(HUB_URL)

    def open_repo(self):
        return self.open_url(REPO_URL)

    def check_update(self):
        try:
            res = check_update()
        except Exception:
            log.exception("check_update failed")
            res = {"ok": False, "error": "network", "current": VERSION}
        log.info("check_update -> %s", {k: res.get(k) for k in ("ok", "state", "latest", "error")})
        return res


# --------------------------------------------------------------------------- HTML
def load_html() -> str:
    path = _os.path.join(BASE_DIR, "web", "index.html")
    with open(path, "r", encoding="utf-8") as f:
        return f.read().replace("{{VERSION}}", VERSION)


# --------------------------------------------------------------------------- main
def main() -> int:
    global _win, _tray, ctrl, _main_hwnd

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--minimized", action="store_true")
    parser.add_argument("--dev", action="store_true")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--after-hang", action="store_true")  # 看门狗重启：等旧实例退出后再启动
    args, _ = parser.parse_known_args()
    if args.version:
        try:
            ctypes.windll.user32.MessageBoxW(None, f"系铃 v{VERSION}", "系铃", 0x40)
        except Exception:
            pass
        return 0

    dev_mode = args.dev or not IS_FROZEN
    suffix = "Dev" if dev_mode else ""
    cls_name = f"TieBellTrayHost{suffix}"
    mutex_name = f"Local\\TieBell_SingleInstance{suffix}"

    ctypes.set_last_error(0)
    _k32.CreateMutexW(None, False, mutex_name)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        if not args.after_hang:
            for _ in range(20):
                h = _u32.FindWindowW(cls_name, None)
                if h:
                    _u32.PostMessageW(h, WM_SECOND_INSTANCE, 0, 0)
                    break
                time.sleep(0.1)
            return 0
        # 看门狗重启：旧实例即将被强行结束，等它释放单实例锁，再多等 2.5 秒让它的
        # WebView2 子进程退干净（否则新实例初始化 WebView2 会报 0x80080005）
        _t_wait = time.time()
        deadline = _t_wait + 15.0
        acquired = False
        while time.time() < deadline:
            time.sleep(0.4)
            ctypes.set_last_error(0)  # CreateMutexW 成功时不会清 last error，必须手动清
            _k32.CreateMutexW(None, False, mutex_name)
            if ctypes.get_last_error() != 183:
                acquired = True
                break
        if not acquired:
            log.error("after-hang: old instance still holds the single-instance lock; giving up")
            return 0
        log.info("after-hang: lock acquired after %.1fs, waiting 2.5s for old WebView2 to exit", time.time() - _t_wait)
        time.sleep(2.5)

    ctrl = Controller(start_minimized=bool(args.minimized))
    try:
        ctrl.audio_svc = audio_core.AudioService()
        ctrl.audio_svc.start()
    except Exception:
        log.exception("audio service start failed")
        ctrl.audio_svc = None
    try:
        ctrl.signal_svc = bt_aep.SignalService()
        ctrl.signal_svc.start()
    except Exception:
        log.exception("signal service start failed")
        ctrl.signal_svc = None
    try:
        ctrl.pair_svc = bt_pair.PairService(20.0)
        ctrl.pair_svc.on_paired = ctrl.wake
        ctrl.pair_svc.start()
    except Exception:
        log.exception("pair service start failed")
        ctrl.pair_svc = None
    _tray = TrayHost(cls_name, f"{APP_NAME} · {HOTKEYS[0][2]}")
    _tray.start()

    import webview  # 延迟到环境变量清理之后再加载

    html = load_html()
    _win = webview.create_window(
        APP_NAME, html=html, js_api=Api(), width=WIDTH, height=HEIGHT_INIT,
        frameless=True, easy_drag=False, resizable=False, hidden=True,
        background_color="#0C0E13", on_top=bool(ctrl.settings.get("pinned", False)),
        text_select=False, zoomable=False, shadow=True,
    )

    def on_closing():
        if _quitting:
            return True
        hide_panel()
        return False

    _win.events.closing += on_closing

    def on_start():
        global _main_hwnd
        hwnd = find_main_hwnd()
        if hwnd:
            _main_hwnd = hwnd
            style_window(hwnd)
            log.info("main hwnd=0x%X", hwnd)
        else:
            log.warning("main hwnd not found")
        threading.Thread(target=ctrl.worker_loop, daemon=True, name="bt-worker").start()
        threading.Thread(target=_watchdog, daemon=True, name="watchdog").start()
        threading.Thread(target=_ui_watchdog, daemon=True, name="ui-watchdog").start()

    webview.start(on_start, gui="edgechromium")
    log.info("main loop ended")
    ctrl.stop = True
    if ctrl.audio_svc is not None:
        try:
            ctrl.audio_svc.stop()
        except Exception:
            pass
    if ctrl.signal_svc is not None:
        try:
            ctrl.signal_svc.stop()
        except Exception:
            pass
    if ctrl.pair_svc is not None:
        try:
            ctrl.pair_svc.stop()
        except Exception:
            pass
    if _tray is not None:
        _tray.stop()
    return 0


def _dump_all_threads(tag: str) -> None:
    try:
        frames = sys._current_frames()
        names = {t.ident: t.name for t in threading.enumerate()}
        parts = ["==== thread stacks (%s) ====" % tag]
        for tid, fr in frames.items():
            try:
                stack = "".join(traceback.format_stack(fr))
            except Exception:
                stack = "<unavailable>"
            parts.append("--- thread %s [%s] ---\n%s" % (tid, names.get(tid, "?"), stack))
        log.error("\n".join(parts))
    except Exception:
        log.exception("dump stacks failed")


def _restart_self() -> None:
    """界面线程卡死无法自行恢复时：另起一个新实例（延时等本进程退出释放单实例锁）。"""
    if not IS_FROZEN:
        return
    try:
        exe = sys.executable
        # PyInstaller 单文件版的子进程环境里带着 _PYI_* / _MEIPASS2（指向旧的临时解包目录），
        # 不清掉的话新实例会跳过解包、找不到 WebView2 的 DLL 而起不来。
        env = {}
        for k, v in _os.environ.items():
            ku = k.upper()
            if ku.startswith("_PYI") or ku in ("_MEIPASS2", "MEIPASS"):
                continue
            env[k] = v
        # 用 cmd 的 start 拉起（脱离当前进程的作业对象 / 控制台）；新实例自己会等旧实例释放单实例锁
        cmdline = 'cmd.exe /d /s /c "start "" "%s" --after-hang"' % exe
        subprocess.Popen(cmdline, env=env, creationflags=0x08000000, close_fds=True)
        log.warning("spawned replacement instance: %s --after-hang (env kept: %s)", exe,
                    sorted(k for k in env if any(t in k.upper() for t in ("PYI", "PYINST", "WEBVIEW", "MEIPASS"))))
    except Exception:
        log.exception("restart failed")
    _os._exit(1)


def _ui_probe(hwnd: int, timeout_ms: int = 1200) -> bool:
    """向主窗口发 WM_NULL 并等它被界面线程处理：界面线程卡住时返回 False。"""
    try:
        _u32.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t)]
        _u32.SendMessageTimeoutW.restype = ctypes.c_size_t
        res = ctypes.c_size_t(0)
        # SMTO_ABORTIFHUNG=0x0002 | SMTO_NORMAL=0
        return bool(_u32.SendMessageTimeoutW(wt.HWND(hwnd), 0, 0, 0, 0x0002, timeout_ms, ctypes.byref(res)))
    except Exception:
        return True


def _ui_watchdog() -> None:
    """双信号看门狗：
    1) 向界面线程发 WM_NULL，连续 8 秒无人应答 → 界面线程卡死；
    2) JS 每 2 秒心跳一次 ping，超过 12 秒没心跳 → 渲染进程 / 桥接卡死。
    任一成立：把各线程栈写进 app.log，然后另起新实例重启。"""
    dead_since = 0.0
    dumped = False
    fail_since = 0.0
    while not ctrl.stop:
        time.sleep(1.5)
        try:
            now = time.time()
            hwnd = _main_hwnd
            ui_ok = True
            if hwnd:
                ui_ok = _ui_probe(hwnd)
            if ui_ok:
                fail_since = 0.0
            elif not fail_since:
                fail_since = now
                log.warning("UI thread is not answering messages")
            ui_dead = bool(fail_since) and (now - fail_since) >= 8.0

            if _last_ping <= 0:
                hb_age = None
                hb_dead = (now - _START_TS) > 25.0
            else:
                hb_age = now - _last_ping
                hb_dead = hb_age > 12.0

            if ui_dead or hb_dead:
                if not dead_since:
                    dead_since = now
                    log.warning("UI unresponsive (ui_thread=%s, heartbeat=%s)", "dead" if ui_dead else "ok",
                                ("%.1fs" % hb_age) if hb_age is not None else "none")
                if not dumped and (now - dead_since) >= 1.0:
                    dumped = True
                    log.error("UI hung — dumping threads%s", "" if IS_FROZEN else " (dev mode: no restart)")
                    _dump_all_threads("ui-hung")
                    if IS_FROZEN:
                        _restart_self()
                    else:
                        dead_since = now
            else:
                if dead_since:
                    log.info("UI recovered")
                dead_since = 0.0
                dumped = False
        except Exception:
            log.exception("ui-watchdog error")


def _watchdog() -> None:
    if ctrl.ready.wait(12):
        return
    log.error("UI did not become ready in 12s; exiting")
    try:
        _u32.MessageBoxW(None, "系铃界面初始化超时。\n请确认系统已安装 Microsoft Edge WebView2 运行库后重试。", APP_NAME, 0x10)
    except Exception:
        pass
    request_quit()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        log.exception("fatal")
        raise
