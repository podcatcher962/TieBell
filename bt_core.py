# -*- coding: utf-8 -*-
"""系铃 · Windows 蓝牙设备枚举与一键连接/断开核心（ctypes + bthprops.cpl）。

不依赖管理员权限、不依赖第三方包；只调用 Windows 自带的蓝牙 API：
  BluetoothFindFirstDevice / BluetoothGetDeviceInfo / BluetoothEnumerateInstalledServices
  BluetoothSetServiceState

要点（2026-12-26 在 Realtek 蓝牙 5.3 适配器上实测）：
  * 使能某个服务（如 A2DP Sink 0x110B）会阻塞约 3 秒，返回 0 即表示链路已建立。
  * 断开时若把所有服务都禁用，Windows 会把该设备的服务从「已安装」里清空，
    之后再枚举服务得到空列表 —— 因此这里会记住学到的服务列表（内存 + JSON 备忘），
    重连时按备忘 / 设备类型推断候选服务。
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as _wt
import datetime
import json
import os
import threading
import time
import uuid
import winreg

_bth = ctypes.WinDLL("bthprops.cpl", use_last_error=True)
_adv = ctypes.WinDLL("advapi32", use_last_error=True)

_HANDLE = ctypes.c_void_p


# --------------------------------------------------------------------------- structs
class SYSTEMTIME(ctypes.Structure):
    _fields_ = [
        ("wYear", _wt.WORD), ("wMonth", _wt.WORD), ("wDayOfWeek", _wt.WORD),
        ("wDay", _wt.WORD), ("wHour", _wt.WORD), ("wMinute", _wt.WORD),
        ("wSecond", _wt.WORD), ("wMilliseconds", _wt.WORD),
    ]


class BLUETOOTH_ADDRESS(ctypes.Structure):
    _fields_ = [("ullLong", ctypes.c_ulonglong)]


class BLUETOOTH_DEVICE_INFO(ctypes.Structure):
    _fields_ = [
        ("dwSize", _wt.DWORD),
        ("Address", BLUETOOTH_ADDRESS),
        ("ulClassofDevice", _wt.ULONG),
        ("fConnected", _wt.BOOL),
        ("fRemembered", _wt.BOOL),
        ("fAuthenticated", _wt.BOOL),
        ("stLastSeen", SYSTEMTIME),
        ("stLastUsed", SYSTEMTIME),
        ("szName", _wt.WCHAR * 248),
    ]


class BLUETOOTH_DEVICE_SEARCH_PARAMS(ctypes.Structure):
    _fields_ = [
        ("dwSize", _wt.DWORD),
        ("fReturnAuthenticated", _wt.BOOL),
        ("fReturnRemembered", _wt.BOOL),
        ("fReturnUnknown", _wt.BOOL),
        ("fReturnConnected", _wt.BOOL),
        ("fIssueInquiry", _wt.BOOL),
        ("cTimeoutMultiplier", ctypes.c_ubyte),
        ("hRadio", _HANDLE),
    ]


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", _wt.DWORD), ("Data2", _wt.WORD), ("Data3", _wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class SERVICE_STATUS(ctypes.Structure):
    _fields_ = [
        ("dwServiceType", _wt.DWORD), ("dwCurrentState", _wt.DWORD),
        ("dwControlsAccepted", _wt.DWORD), ("dwWin32ExitCode", _wt.DWORD),
        ("dwServiceSpecificExitCode", _wt.DWORD), ("dwCheckPoint", _wt.DWORD),
        ("dwWaitHint", _wt.DWORD),
    ]


# --------------------------------------------------------------------------- prototypes
_bth.BluetoothFindFirstDevice.argtypes = [ctypes.POINTER(BLUETOOTH_DEVICE_SEARCH_PARAMS), ctypes.POINTER(BLUETOOTH_DEVICE_INFO)]
_bth.BluetoothFindFirstDevice.restype = _HANDLE
_bth.BluetoothFindNextDevice.argtypes = [_HANDLE, ctypes.POINTER(BLUETOOTH_DEVICE_INFO)]
_bth.BluetoothFindNextDevice.restype = _wt.BOOL
_bth.BluetoothFindDeviceClose.argtypes = [_HANDLE]
_bth.BluetoothFindDeviceClose.restype = _wt.BOOL
_bth.BluetoothGetDeviceInfo.argtypes = [_HANDLE, ctypes.POINTER(BLUETOOTH_DEVICE_INFO)]
_bth.BluetoothGetDeviceInfo.restype = _wt.DWORD
_bth.BluetoothEnumerateInstalledServices.argtypes = [
    _HANDLE, ctypes.POINTER(BLUETOOTH_DEVICE_INFO), ctypes.POINTER(_wt.DWORD), ctypes.POINTER(GUID),
]
_bth.BluetoothEnumerateInstalledServices.restype = _wt.DWORD
_bth.BluetoothSetServiceState.argtypes = [_HANDLE, ctypes.POINTER(BLUETOOTH_DEVICE_INFO), ctypes.POINTER(GUID), _wt.DWORD]
_bth.BluetoothSetServiceState.restype = _wt.DWORD
_bth.BluetoothRemoveDevice.argtypes = [ctypes.POINTER(BLUETOOTH_ADDRESS)]
_bth.BluetoothRemoveDevice.restype = _wt.DWORD

_adv.OpenSCManagerW.argtypes = [_wt.LPCWSTR, _wt.LPCWSTR, _wt.DWORD]
_adv.OpenSCManagerW.restype = _HANDLE
_adv.OpenServiceW.argtypes = [_HANDLE, _wt.LPCWSTR, _wt.DWORD]
_adv.OpenServiceW.restype = _HANDLE
_adv.QueryServiceStatus.argtypes = [_HANDLE, ctypes.POINTER(SERVICE_STATUS)]
_adv.QueryServiceStatus.restype = _wt.BOOL
_adv.CloseServiceHandle.argtypes = [_HANDLE]
_adv.CloseServiceHandle.restype = _wt.BOOL


# --------------------------------------------------------------------------- constants
BLUETOOTH_SERVICE_ENABLE = 0x00000001
BLUETOOTH_SERVICE_DISABLE = 0x00000000

ERROR_SUCCESS = 0
ERROR_ACCESS_DENIED = 5
ERROR_INVALID_PARAMETER = 87
ERROR_MORE_DATA = 234
ERROR_NO_MORE_ITEMS = 259
ERROR_SERVICE_DOES_NOT_EXIST = 1060
ERROR_NOT_FOUND = 1168
ERROR_TIMEOUT = 1460
ERROR_SEM_TIMEOUT = 121
ERROR_GEN_FAILURE = 31
ERROR_NOT_SUPPORTED = 50
ERROR_SERVICE_NOT_ACTIVE = 1062
ERROR_NOT_READY = 21

GUID_A2DP_SINK = "0000110b-0000-1000-8000-00805f9b34fb"    # 对端是音频接收端（音箱/耳机）
GUID_A2DP_SRC = "0000110a-0000-1000-8000-00805f9b34fb"     # 对端是音频源
GUID_HEADSET = "00001108-0000-1000-8000-00805f9b34fb"      # Headset
GUID_HANDSFREE = "0000111e-0000-1000-8000-00805f9b34fb"    # Hands-Free
GUID_HANDSFREE_AG = "0000111f-0000-1000-8000-00805f9b34fb"
GUID_AVRCP_TG = "0000110c-0000-1000-8000-00805f9b34fb"     # AVRCP Target
GUID_AVRCP_CT = "0000110e-0000-1000-8000-00805f9b34fb"     # AVRCP Controller
GUID_PNP = "00001115-0000-1000-8000-00805f9b34fb"
GUID_SPP = "00001101-0000-1000-8000-00805f9b34fb"
# --- 非音频设备用到的服务（键盘 / 鼠标 / 手柄 / 打印机 / 手机 / 网络共享等）
GUID_HID = "00001124-0000-1000-8000-00805f9b34fb"           # HID：键盘 / 鼠标 / 手柄 / 遥控器
GUID_IMAGING = "0000111a-0000-1000-8000-00805f9b34fb"       # 成像 / 打印
GUID_IMAGING_ARC = "0000111b-0000-1000-8000-00805f9b34fb"   # 成像自动存档
GUID_OBEX = "00001105-0000-1000-8000-00805f9b34fb"          # Object Push（文件 / 名片）
GUID_PANU = "00001115-0000-1000-8000-00805f9b34fb"          # PAN User（蓝牙网络共享）
GUID_MAP_MAS = "00001132-0000-1000-8000-00805f9b34fb"       # 消息访问（短信 / 通知）
GUID_PBAP_PSE = "0000112f-0000-1000-8000-00805f9b34fb"      # 通讯录访问

_PRIMARY_AUDIO = [
    GUID_A2DP_SINK, GUID_HEADSET, GUID_HANDSFREE, GUID_A2DP_SRC, GUID_HANDSFREE_AG,
]
_AUDIO_SET = {
    GUID_A2DP_SINK, GUID_A2DP_SRC, GUID_HEADSET, GUID_HANDSFREE, GUID_HANDSFREE_AG,
    "0000111a-0000-1000-8000-00805f9b34fb",
}
_CONTROL_SET = {GUID_AVRCP_TG, GUID_AVRCP_CT, GUID_PNP}
_EXTRA_ORDER = [GUID_HANDSFREE, GUID_HANDSFREE_AG, GUID_HEADSET, GUID_A2DP_SRC, GUID_AVRCP_TG, GUID_AVRCP_CT, GUID_PNP]
# 音频设备：先把 AVRCP 拉起来（A2DP 高音质通道要靠它带起来），再补免提
_AUDIO_EXTRA_ORDER = [GUID_AVRCP_TG, GUID_AVRCP_CT, GUID_A2DP_SINK, GUID_A2DP_SRC, GUID_HEADSET, GUID_HANDSFREE, GUID_HANDSFREE_AG, GUID_PNP]

_SVC_TTL = 30.0
_svc_cache: dict[int, tuple[float, list[str]]] = {}
_svc_lock = threading.Lock()

_memo_path: str | None = None
_memo: dict[str, list[str]] = {}
_memo_lock = threading.Lock()

# 连接成功后后台补连其余服务（HFP/AVRCP 等）用
_extra_guard = threading.Lock()
_extra_gen: dict[int, int] = {}
_extra_threads: dict[int, list[threading.Thread]] = {}


# --------------------------------------------------------------------------- helpers
def fmt_addr(addr: int) -> str:
    """蓝牙地址（与 Windows 设置/设备管理器显示一致）。"""
    h = f"{addr:012X}"
    return ":".join(h[i:i + 2] for i in range(10, -1, -2))


def addr_key(addr: int) -> str:
    return f"{addr:012X}"


def parse_addr(key: str) -> int:
    return int("".join(ch for ch in key if ch in "0123456789abcdefABCDEF"), 16)


def _guid(s: str) -> GUID:
    return GUID.from_buffer_copy(uuid.UUID(s).bytes_le)


def _guid_str(g: GUID) -> str:
    return str(uuid.UUID(bytes_le=bytes(g)))


def _copy_info(info: BLUETOOTH_DEVICE_INFO) -> BLUETOOTH_DEVICE_INFO:
    c = BLUETOOTH_DEVICE_INFO()
    ctypes.memmove(ctypes.byref(c), ctypes.byref(info), ctypes.sizeof(info))
    return c


def _new_info(addr: int | None = None) -> BLUETOOTH_DEVICE_INFO:
    info = BLUETOOTH_DEVICE_INFO()
    info.dwSize = ctypes.sizeof(BLUETOOTH_DEVICE_INFO)
    if addr is not None:
        info.Address.ullLong = addr
    return info


# --------------------------------------------------------------------------- memo
def configure(memo_path: str | None = None) -> None:
    """指定服务备忘文件（JSON）。App 启动时调用一次。"""
    global _memo_path
    _memo_path = memo_path
    if not memo_path:
        return
    try:
        with open(memo_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            with _memo_lock:
                for k, v in data.items():
                    if isinstance(v, list):
                        _memo[str(k).upper()] = [str(x).lower() for x in v]
    except Exception:
        pass


def _memo_save_locked() -> None:
    if not _memo_path:
        return
    try:
        os.makedirs(os.path.dirname(_memo_path), exist_ok=True)
        tmp = _memo_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_memo, f, ensure_ascii=False, indent=1)
        os.replace(tmp, _memo_path)
    except Exception:
        pass


def _memo_add(addr: int, services: list[str]) -> None:
    if not services:
        return
    k = addr_key(addr)
    with _memo_lock:
        cur = _memo.get(k, [])
        merged = list(cur)
        for s in services:
            if s not in merged:
                merged.append(s)
        if merged != cur:
            _memo[k] = merged
            _memo_save_locked()


def _memo_get(addr: int) -> list[str]:
    with _memo_lock:
        return list(_memo.get(addr_key(addr), []))


# --------------------------------------------------------------------------- adapter / service
def service_state() -> bool | None:
    """bthserv 是否在运行；无法判断时返回 None。"""
    SC_MANAGER_CONNECT = 0x0001
    SERVICE_QUERY_STATUS = 0x0004
    hscm = _adv.OpenSCManagerW(None, None, SC_MANAGER_CONNECT)
    if not hscm:
        return None
    try:
        hs = _adv.OpenServiceW(hscm, "bthserv", SERVICE_QUERY_STATUS)
        if not hs:
            return None
        try:
            st = SERVICE_STATUS()
            if not _adv.QueryServiceStatus(hs, ctypes.byref(st)):
                return None
            return st.dwCurrentState == 4
        finally:
            _adv.CloseServiceHandle(hs)
    finally:
        _adv.CloseServiceHandle(hscm)


def adapter_name() -> str:
    """从注册表读取蓝牙适配器友好名（如 Realtek Bluetooth 5.3 Adapter）。"""
    base = r"SYSTEM\CurrentControlSet\Control\Class\{e0cbf06c-cd8b-4647-bb8a-263b43f0f974}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as k:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                if not sub.isdigit():
                    continue
                try:
                    with winreg.OpenKey(k, sub) as sk:
                        desc, _ = winreg.QueryValueEx(sk, "DriverDesc")
                        if desc:
                            return str(desc)
                except OSError:
                    continue
    except OSError:
        pass
    return "蓝牙适配器"


# --------------------------------------------------------------------------- enumeration
def enum_devices() -> tuple[list[BLUETOOTH_DEVICE_INFO], int]:
    """枚举已配对/已认证/已连接的蓝牙设备；返回 (设备列表, 错误码)。"""
    sp = BLUETOOTH_DEVICE_SEARCH_PARAMS()
    sp.dwSize = ctypes.sizeof(sp)
    sp.fReturnAuthenticated = True
    sp.fReturnRemembered = True
    sp.fReturnUnknown = False
    sp.fReturnConnected = True
    sp.fIssueInquiry = False
    sp.cTimeoutMultiplier = 1
    sp.hRadio = None
    info = _new_info()
    ctypes.set_last_error(0)
    h = _bth.BluetoothFindFirstDevice(ctypes.byref(sp), ctypes.byref(info))
    err = ctypes.get_last_error()
    if not h:
        return [], err
    out: list[BLUETOOTH_DEVICE_INFO] = []
    try:
        while True:
            out.append(_copy_info(info))
            info = _new_info()
            if not _bth.BluetoothFindNextDevice(h, ctypes.byref(info)):
                break
    finally:
        _bth.BluetoothFindDeviceClose(h)
    return out, 0


def get_device(addr: int) -> BLUETOOTH_DEVICE_INFO | None:
    info = _new_info(addr)
    r = _bth.BluetoothGetDeviceInfo(None, ctypes.byref(info))
    return info if r == 0 else None


def _enumerate_services(info: BLUETOOTH_DEVICE_INFO) -> list[str]:
    count = _wt.DWORD(0)
    _bth.BluetoothEnumerateInstalledServices(None, ctypes.byref(info), ctypes.byref(count), None)
    if count.value == 0:
        return []
    arr = (GUID * count.value)()
    r = _bth.BluetoothEnumerateInstalledServices(None, ctypes.byref(info), ctypes.byref(count), arr)
    if r != 0:
        return []
    return [_guid_str(arr[i]) for i in range(min(count.value, len(arr)))]


def services_of(addr: int, info: BLUETOOTH_DEVICE_INFO | None = None, force: bool = False) -> list[str]:
    """设备当前「已安装/已使能」的服务；枚举为空时回退到备忘/缓存。"""
    now = time.time()
    with _svc_lock:
        hit = _svc_cache.get(addr)
        if hit and not force and now - hit[0] < _SVC_TTL:
            return list(hit[1])
    if info is None:
        info = get_device(addr)
    svcs = _enumerate_services(info) if info else []
    if svcs:
        with _svc_lock:
            _svc_cache[addr] = (now, svcs)
        _memo_add(addr, svcs)
        return svcs
    # 枚举为空：优先内存缓存，其次持久备忘
    if hit:
        return list(hit[1])
    return _memo_get(addr)


def _set_service(addr: int, guid_str: str, enable: bool) -> int:
    info = _new_info(addr)
    g = _guid(guid_str)
    flag = BLUETOOTH_SERVICE_ENABLE if enable else BLUETOOTH_SERVICE_DISABLE
    ctypes.set_last_error(0)
    r = _bth.BluetoothSetServiceState(None, ctypes.byref(info), ctypes.byref(g), flag)
    return int(r)


def _is_connected(addr: int) -> bool:
    info = get_device(addr)
    return bool(info and info.fConnected)


def _wait_connected(addr: int, timeout: float) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if _is_connected(addr):
            return True
        time.sleep(0.2)
    return _is_connected(addr)


def _wait_disconnected(addr: int, timeout: float) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not _is_connected(addr):
            return True
        time.sleep(0.2)
    return not _is_connected(addr)


# --------------------------------------------------------------------------- classification
_KIND_LABEL = {
    "headphones": "耳机", "speaker": "音箱", "audio": "音频设备", "mic": "麦克风",
    "keyboard": "键盘", "mouse": "鼠标", "gamepad": "手柄", "combo": "键鼠", "input": "外设",
    "printer": "打印/成像", "phone": "手机", "computer": "电脑",
    "wearable": "穿戴设备", "device": "蓝牙设备",
}
_AUDIO_KINDS = {"headphones", "speaker", "audio", "mic"}
_INPUT_KINDS = {"keyboard", "mouse", "gamepad", "combo", "input"}

# 连上手机 / 平板之后能做什么：从设备支持的服务推断
_CAP_SERVICES = {
    "file": ("00001105",),                               # OBEX Object Push：互传文件
    "pan": ("00001115", "00001116"),                     # PANU / NAP：蓝牙网络共享
    "contacts": ("0000112f",),                           # PBAP：通讯录
    "sms": ("00001132",),                                # MAP：短信 / 通知
    "audio_in": ("0000110a",),                           # A2DP Source：把手机声音送到电脑
    "call": ("0000111e", "0000111f"),                    # HFP：通话音频
}


def _caps_of(kind: str, svcs: list[str]) -> list[str]:
    if kind not in ("phone", "computer"):
        return []
    keys = {s[:8] for s in svcs}
    return [cap for cap, gs in _CAP_SERVICES.items() if any(g in keys for g in gs)]


def _kind_of(cod: int, svcs: list[str]) -> str:
    major = (cod >> 8) & 0x1F
    minor = (cod >> 2) & 0x3F
    keys = {s[:8] for s in svcs}
    if major == 4:  # Audio / Video
        if minor in (5, 9, 10, 12, 13, 15):
            return "speaker"
        if minor in (1, 2, 6, 7, 8):
            return "headphones"
        if minor == 4:
            return "mic"
        if "0000110b" in keys and "0000111e" not in keys:
            return "speaker"
        if "0000111e" in keys or "00001108" in keys:
            return "headphones"
        return "audio"
    if major == 5:  # Peripheral（键盘 / 鼠标 / 手柄 / 遥控器 / 外设）
        if minor == 0x10:
            return "keyboard"
        if minor == 0x20:
            return "mouse"
        if minor == 0x30:
            return "combo"
        if minor in (0x01, 0x02, 0x09):
            return "gamepad"
        return "input"
    if major == 6:
        return "printer"
    if major == 2:
        return "phone"
    if major == 1:
        return "computer"
    if major == 7:
        return "wearable"
    if "00001124" in keys:  # 类别位没写清，但带 HID 服务
        return "input"
    return "device"


def _fallback_services(kind: str) -> list[str]:
    """服务枚举为空时，按设备类型推断可能支持的服务。"""
    if kind == "headphones":
        return [GUID_A2DP_SINK, GUID_HANDSFREE, GUID_HEADSET, GUID_AVRCP_TG, GUID_AVRCP_CT]
    if kind == "speaker":
        return [GUID_A2DP_SINK, GUID_AVRCP_TG, GUID_AVRCP_CT]
    if kind in ("audio", "mic"):
        return [GUID_A2DP_SINK, GUID_HEADSET, GUID_A2DP_SRC, GUID_HANDSFREE, GUID_HANDSFREE_AG, GUID_AVRCP_TG, GUID_AVRCP_CT]
    if kind in _INPUT_KINDS:
        return [GUID_HID, GUID_SPP]
    if kind == "printer":
        return [GUID_IMAGING, GUID_IMAGING_ARC, GUID_OBEX, GUID_SPP]
    if kind == "phone":
        return [GUID_MAP_MAS, GUID_PBAP_PSE, GUID_OBEX, GUID_PANU, GUID_SPP]
    if kind == "computer":
        return [GUID_PANU, GUID_SPP, GUID_OBEX]
    if kind == "wearable":
        return [GUID_SPP, GUID_HID, GUID_OBEX]
    return [GUID_HID, GUID_SPP, GUID_OBEX, GUID_PANU]


def _primary_services(kind: str, candidates: list[str]) -> list[str]:
    """按设备类型排好「先试哪个服务」的顺序；用来连接、也用来判断能不能从电脑连。

    音频设备仍按 A2DP → HFP → ... 的老顺序；其它设备先试主服务（键鼠 HID 等），
    再把这个设备上枚举到的其它服务依次带上——只要能建链就算连接成功。
    """
    if kind in _AUDIO_KINDS:
        audio = [s for s in candidates if s in _AUDIO_SET]
        return sorted(audio, key=lambda s: _PRIMARY_AUDIO.index(s) if s in _PRIMARY_AUDIO else 99)
    if kind in _INPUT_KINDS:
        order = [GUID_HID, GUID_SPP]
    elif kind == "printer":
        order = [GUID_IMAGING, GUID_IMAGING_ARC, GUID_OBEX, GUID_SPP]
    elif kind == "phone":
        order = [GUID_MAP_MAS, GUID_PBAP_PSE, GUID_OBEX, GUID_PANU, GUID_SPP]
    elif kind == "computer":
        order = [GUID_PANU, GUID_SPP, GUID_OBEX]
    elif kind == "wearable":
        order = [GUID_SPP, GUID_HID, GUID_OBEX]
    else:
        order = [GUID_HID, GUID_SPP, GUID_OBEX, GUID_PANU]
    out = [s for s in order if s in candidates]
    for s in candidates:
        if s not in out:
            out.append(s)
    return out


def _candidate_services(addr: int, name: str, cod: int, info: BLUETOOTH_DEVICE_INFO | None = None, fresh: bool = False) -> tuple[list[str], str]:
    """汇总该设备可能支持的全部服务（枚举 ∪ 缓存 ∪ 备忘 ∪ 类型推断），并返回设备类型。"""
    enumerated = services_of(addr, info, force=fresh)
    kind = _kind_of(cod, enumerated)
    out: list[str] = []
    for s in enumerated + _memo_get(addr) + _fallback_services(kind):
        if s and s not in out:
            out.append(s)
    return out, kind


def _st_to_epoch(st: SYSTEMTIME) -> float:
    try:
        if st.wYear < 1990:
            return 0.0
        return datetime.datetime(st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond).timestamp()
    except Exception:
        return 0.0


# --------------------------------------------------------------------------- errors
_ERR_KEY = {
    ERROR_INVALID_PARAMETER: "unreachable",
    ERROR_GEN_FAILURE: "unreachable",
    ERROR_SEM_TIMEOUT: "unreachable",
    ERROR_TIMEOUT: "unreachable",
    ERROR_NOT_FOUND: "not_found",
    ERROR_ACCESS_DENIED: "denied",
    ERROR_SERVICE_NOT_ACTIVE: "service",
    ERROR_SERVICE_DOES_NOT_EXIST: "no_service",
    ERROR_NOT_SUPPORTED: "unsupported",
}


def err_key(code: int) -> str:
    return _ERR_KEY.get(code, "failed")


def _res(ok: bool, key: str, code: int = 0) -> dict:
    return {"ok": bool(ok), "key": key, "code": int(code)}


# --------------------------------------------------------------------------- extras (background)
def _bump_gen(addr: int) -> int:
    with _extra_guard:
        gen = _extra_gen.get(addr, 0) + 1
        _extra_gen[addr] = gen
        return gen


def _restore_extra_worker(addr: int, service: str, gen: int) -> None:
    with _extra_guard:
        if _extra_gen.get(addr) != gen:
            return
    if not _is_connected(addr):
        return
    r = _set_service(addr, service, True)
    if r == 0:
        _memo_add(addr, [service])


def _start_extras(addr: int, extras: list[str]) -> None:
    if not extras:
        return
    gen = _bump_gen(addr)
    threads = []
    for s in extras:
        t = threading.Thread(target=_restore_extra_worker, args=(addr, s, gen), daemon=True, name="bt-extras")
        threads.append(t)
    with _extra_guard:
        _extra_threads[addr] = threads
    for t in threads:
        t.start()


def _wait_extras(addr: int, timeout: float = 4.4) -> None:
    with _extra_guard:
        threads = _extra_threads.pop(addr, [])
    end = time.monotonic() + timeout
    for t in threads:
        remain = max(0.0, end - time.monotonic())
        if t.is_alive():
            t.join(timeout=remain)


# --------------------------------------------------------------------------- connect / disconnect
def connect_device(addr: int) -> dict:
    """连接已配对设备。阻塞约 3~6 秒，请放在工作线程里执行。"""
    info = get_device(addr)
    if not info:
        return _res(False, "not_found", ERROR_NOT_FOUND)
    if info.fConnected:
        return _res(True, "connected", 0)

    name = info.szName or "未命名设备"
    candidates, kind = _candidate_services(addr, name, int(info.ulClassofDevice), info, fresh=True)
    primaries = _primary_services(kind, candidates)
    if not primaries:
        return _res(False, "no_service", 0)

    connected = False
    used_primary = ""
    best_err = 0

    for attempt in range(2):
        if attempt:
            time.sleep(0.25)
        for s in primaries:
            r = _set_service(addr, s, True)
            if r == ERROR_INVALID_PARAMETER:
                # 87：服务状态残留（上次连接没清干净 / 已使能但链路不在）——
                # 先关掉再开一次，不能直接当失败
                _set_service(addr, s, False)
                time.sleep(0.18)
                r = _set_service(addr, s, True)
            if r == 0:
                _memo_add(addr, [s])
                connected = _wait_connected(addr, 3.4)
                if connected:
                    used_primary = s
                    break
                # 返回成功但链路没起来：下一轮重试同一主服务
                break
            if r != ERROR_SERVICE_DOES_NOT_EXIST:
                if best_err == 0:
                    best_err = r
            # 1060 = 该服务未安装，换下一个候选
        if connected:
            break

    if not connected:
        code = best_err if best_err else ERROR_INVALID_PARAMETER
        return _res(False, err_key(code), code)

    # 其余服务在后台并行补齐，不阻塞界面；音频设备先把 AVRCP 起来把 A2DP 立体声带出来
    extras = [s for s in candidates if s != used_primary and s in (_AUDIO_SET | _CONTROL_SET)]
    if kind in _AUDIO_KINDS:
        extras.sort(key=lambda s: _AUDIO_EXTRA_ORDER.index(s) if s in _AUDIO_EXTRA_ORDER else 99)
    else:
        extras.sort(key=lambda s: _EXTRA_ORDER.index(s) if s in _EXTRA_ORDER else 99)
    _start_extras(addr, extras)
    return _res(True, "connected", 0)


def kick_stereo(addr: int) -> dict:
    """「免提通道」声音小、单声道时的修复：把 A2DP 立体声链路拉起来。

    实测（TG659）：只连着免提（HFP）时，系统里只有「… Hands-Free」一个 16 kHz 单声道端点；
    把 AVRCP 使能一遍后，A2DP 立体声端点（44.1 kHz 双声道）出现、免提端点消失。
    """
    res = {"ok": False, "key": "failed", "code": 0, "services": {}}
    info = get_device(addr)
    if not info:
        res.update(key="not_found", code=ERROR_NOT_FOUND)
        return res
    for g, name in ((GUID_AVRCP_TG, "avrcp_tg"), (GUID_AVRCP_CT, "avrcp_ct"), (GUID_A2DP_SINK, "a2dp")):
        try:
            r = _set_service(addr, g, True)
        except Exception:
            r = -1
        if r == ERROR_INVALID_PARAMETER:
            r = 0  # 已使能，不算错
        res["services"][name] = int(r)
    res.update(ok=True, key="ok", code=0)
    return res


def unpair_device(addr: int) -> dict:
    """解除配对（从 Windows 里删掉这台设备）。返回 ok / key / code。"""
    a = BLUETOOTH_ADDRESS()
    a.ullLong = int(addr)
    ctypes.set_last_error(0)
    r = int(_bth.BluetoothRemoveDevice(ctypes.byref(a)))
    if r == 0:
        with _memo_lock:
            _memo.pop(addr_key(addr), None)
            _memo_save_locked()
        with _svc_lock:
            _svc_cache.pop(addr, None)
        return _res(True, "unpaired", 0)
    key = {ERROR_NOT_FOUND: "not_found", ERROR_ACCESS_DENIED: "denied",
           ERROR_NOT_READY: "busy"}.get(r, "failed")
    return _res(False, key, r)


def disconnect_device(addr: int) -> dict:
    """断开已连接设备（把设备释放给手机等其它主机）。约 3.5 秒。"""
    info = get_device(addr)
    if not info:
        return _res(False, "not_found", ERROR_NOT_FOUND)
    if not info.fConnected:
        return _res(True, "disconnected", 0)

    # 先叫停后台补连线程，等它们手里那一次调用结束，避免「刚断开又被连回去」
    _bump_gen(addr)
    _wait_extras(addr, timeout=4.4)

    info = get_device(addr) or info
    if not info.fConnected:
        return _res(True, "disconnected", 0)

    candidates, _kind = _candidate_services(addr, info.szName or "", int(info.ulClassofDevice), info, fresh=True)
    if not candidates:
        candidates = _fallback_services(_kind) or [GUID_A2DP_SINK, GUID_HANDSFREE, GUID_HEADSET, GUID_AVRCP_TG, GUID_AVRCP_CT]

    def disable_round(services: list[str], timeout: float) -> tuple[list[tuple[str, int]], float]:
        results: list[tuple[str, int]] = []
        lock = threading.Lock()
        threads = []

        def _one(svc: str) -> None:
            r = _set_service(addr, svc, False)
            with lock:
                results.append((svc, r))

        t0 = time.monotonic()
        for s in services:
            t = threading.Thread(target=_one, args=(s,), daemon=True, name="bt-dis")
            threads.append(t)
            t.start()
        for t in threads:
            remain = timeout - (time.monotonic() - t0)
            if remain > 0:
                t.join(timeout=remain)
            else:
                t.join(timeout=0.05)
        return results, time.monotonic() - t0

    res1, _ = disable_round(candidates, 5.0)
    if _wait_disconnected(addr, 1.0):
        return _res(True, "disconnected", 0)

    # 个别驱动需要再来一遍（只重试返回成功的，即确实执行了的）
    retry = [s for s, r in res1 if r in (0, ERROR_MORE_DATA)]
    if not retry:
        retry = candidates
    disable_round(retry, 3.0)
    if _wait_disconnected(addr, 1.4):
        return _res(True, "disconnected", 0)

    last_err = 0
    for _s, r in res1:
        if r not in (0, ERROR_INVALID_PARAMETER, ERROR_MORE_DATA, ERROR_SERVICE_DOES_NOT_EXIST):
            last_err = r
    return _res(False, err_key(last_err) if last_err else "disconnect_failed", last_err)


# --------------------------------------------------------------------------- snapshot
def snapshot() -> dict:
    """返回 UI 需要的完整设备快照。"""
    now = time.time()
    raw, err = enum_devices()
    adapter_ok = True
    adapter_reason = ""
    if not raw and err not in (0, ERROR_NO_MORE_ITEMS):
        if service_state() is False:
            adapter_reason = "service_stopped"
        else:
            adapter_reason = "no_adapter"
        adapter_ok = False

    devices = []
    for info in raw:
        addr = int(info.Address.ullLong)
        cod = int(info.ulClassofDevice)
        candidates, kind = _candidate_services(addr, info.szName or "", cod, info)
        real_svcs = services_of(addr, info)  # 只算系统真正装着的服务，不拿类型推断凑数
        devices.append({
            "id": addr_key(addr),
            "name": info.szName or "未命名设备",
            "addr": fmt_addr(addr),
            "kind": kind,
            "typeLabel": _KIND_LABEL.get(kind, "蓝牙设备"),
            "connected": bool(info.fConnected),
            "connectable": bool(_primary_services(kind, candidates)),
            "lastUsed": _st_to_epoch(info.stLastUsed),
            "caps": _caps_of(kind, real_svcs),
        })

    # 排序：已连接最前 → 可连接的音频设备（最近使用优先）→ 其它设备
    devices.sort(key=lambda d: (
        0 if d["connected"] else 1,
        0 if d["connectable"] else 1,
        -(d["lastUsed"] or 0),
        d["name"],
    ))

    connected = sum(1 for d in devices if d["connected"])
    return {
        "adapter": {
            "ok": adapter_ok,
            "reason": adapter_reason,
            "name": adapter_name() if adapter_ok else "蓝牙适配器",
            "total": len(devices),
            "connected": connected,
        },
        "devices": devices,
        "ts": now,
    }


if __name__ == "__main__":
    t0 = time.perf_counter()
    snap = snapshot()
    dt = (time.perf_counter() - t0) * 1000
    print(f"snapshot {dt:.1f} ms")
    print(json.dumps(snap, ensure_ascii=False, indent=2))
