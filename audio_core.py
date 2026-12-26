# -*- coding: utf-8 -*-
"""系铃 · 音频核心（Windows Core Audio / WASAPI 音量层）。

只用 ctypes 调 COM，不依赖第三方库：
  - 枚举当前可用的「播放」端点（IMMDeviceEnumerator / IMMDeviceCollection）
  - 读取端点名称、格式（采样率 / 声道 / 位深，IAudioClient::GetMixFormat）
  - 读取与设置音量（IAudioEndpointVolume::Get/SetMasterVolumeLevelScalar）、静音
  - 读取峰值电平（IAudioMeterInformation::GetPeakValue），用来显示「正在出声」
  - 切换系统默认输出设备（IPolicyConfig，未公开但长期稳定）

所有 COM 调用都只发生在 AudioService 自己的线程里（该线程自己 CoInitializeEx）。
上层拿到的是普通的 dict 快照；改音量 / 静音 / 默认设备都通过命令队列投递。
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt, POINTER, byref, c_void_p, c_int, c_uint, c_float, c_ushort, c_ubyte
import logging
import queue
import threading
import time
import uuid

log = logging.getLogger("tiebell.audio")

HRESULT = ctypes.c_long
S_OK = 0
CLSCTX_ALL = 0x17
STGM_READ = 0
VT_LPWSTR = 31
VT_EMPTY = 0

_ole32 = ctypes.WinDLL("ole32", use_last_error=True)
_ole32.CoInitializeEx.argtypes = [c_void_p, wt.DWORD]
_ole32.CoInitializeEx.restype = HRESULT
_ole32.CoUninitialize.argtypes = []
_ole32.CoUninitialize.restype = None
_ole32.CoCreateInstance.argtypes = [c_void_p, c_void_p, wt.DWORD, c_void_p, POINTER(c_void_p)]
_ole32.CoCreateInstance.restype = HRESULT
_ole32.CoTaskMemFree.argtypes = [c_void_p]
_ole32.CoTaskMemFree.restype = None
_ole32.PropVariantClear.argtypes = [c_void_p]
_ole32.PropVariantClear.restype = HRESULT


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid(s: str) -> GUID:
    g = GUID()
    u = uuid.UUID(s)
    g.Data1, g.Data2, g.Data3 = u.fields[0], u.fields[1], u.fields[2]
    for i, b in enumerate(u.bytes[8:]):
        g.Data4[i] = b
    return g


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wt.DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
        ("val", c_void_p), ("val2", c_void_p),
    ]


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wt.WORD), ("nChannels", wt.WORD), ("nSamplesPerSec", wt.DWORD),
        ("nAvgBytesPerSec", wt.DWORD), ("nBlockAlign", wt.WORD), ("wBitsPerSample", wt.WORD),
        ("cbSize", wt.WORD),
    ]


CLSID_MMDeviceEnumerator = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
IID_IMMDeviceEnumerator = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
IID_IAudioEndpointVolume = _guid("5CDF2C82-841E-4546-9722-0CF74078229A")
IID_IAudioMeterInformation = _guid("C02216F6-8C67-4B5B-9D00-D008E73E0064")
IID_IAudioClient = _guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")
CLSID_PolicyConfig = _guid("870AF99C-171D-4F9E-AF0D-E63DF40C2BC9")
IID_IPolicyConfigVista = _guid("F8679F50-850A-41CF-9C72-430F290290C8")
IID_IPolicyConfig = _guid("E9C39D3A-1F5E-4E0B-8A5A-4F0B4B1C9A3D")  # 不保证存在，仅备用

PKEY_Device_FriendlyName = ("A45C254E-DF1C-4EFD-8020-67D146A850E0", 14)

E_RENDER = 0
DEVICE_STATE_ACTIVE = 1
ROLE_CONSOLE = 0
ROLE_COMMUNICATIONS = 1


def _vt(ptr, idx, restype, *argtypes):
    vtbl = ctypes.cast(ptr, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)(vtbl[idx])


def _release(ptr) -> None:
    if ptr:
        try:
            _vt(ptr, 2, wt.ULONG)(ptr)
        except Exception:
            pass


def _friendly_name(dev) -> str:
    store = c_void_p()
    hr = _vt(dev, 4, HRESULT, wt.DWORD, POINTER(c_void_p))(dev, STGM_READ, byref(store))
    if hr != S_OK or not store.value:
        return ""
    pv = PROPVARIANT()
    try:
        pk = PROPERTYKEY()
        pk.fmtid = _guid(PKEY_Device_FriendlyName[0])
        pk.pid = PKEY_Device_FriendlyName[1]
        hr = _vt(store, 5, HRESULT, POINTER(PROPERTYKEY), POINTER(PROPVARIANT))(store, byref(pk), byref(pv))
        if hr == S_OK and pv.vt == VT_LPWSTR and pv.val:
            return ctypes.wstring_at(pv.val)
        return ""
    finally:
        _ole32.PropVariantClear(byref(pv))
        _release(store)


def _mix_format(dev) -> dict:
    """采样率 / 位深 / 声道：失败返回空 dict。"""
    unk = c_void_p()
    hr = _vt(dev, 3, HRESULT, POINTER(GUID), wt.DWORD, c_void_p, POINTER(c_void_p))(
        dev, byref(IID_IAudioClient), CLSCTX_ALL, None, byref(unk))
    if hr != S_OK or not unk.value:
        return {}
    try:
        fmt_ptr = c_void_p()
        hr = _vt(unk, 8, HRESULT, POINTER(c_void_p))(unk, byref(fmt_ptr))
        if hr != S_OK or not fmt_ptr.value:
            return {}
        try:
            wf = ctypes.cast(fmt_ptr, POINTER(WAVEFORMATEX)).contents
            return {
                "rate": int(wf.nSamplesPerSec),
                "bits": int(wf.wBitsPerSample),
                "channels": int(wf.nChannels),
            }
        finally:
            _ole32.CoTaskMemFree(fmt_ptr)
    finally:
        _release(unk)


class _Endpoint:
    __slots__ = ("id", "name", "rate", "bits", "channels")

    def __init__(self, dev_id: str, name: str, fmt: dict):
        self.id = dev_id
        self.name = name
        self.rate = fmt.get("rate", 0)
        self.bits = fmt.get("bits", 0)
        self.channels = fmt.get("channels", 0)


class AudioService(threading.Thread):
    """后台音频线程：轮询端点状态 + 执行改音量等命令。"""

    def __init__(self, poll_interval: float = 0.18):
        super().__init__(daemon=True, name="audio-service")
        self.poll_interval = poll_interval
        self.cmd: "queue.Queue[tuple]" = queue.Queue()
        self._lock = threading.Lock()
        self._items: dict[str, dict] = {}
        self._order: list[str] = []
        self._static: dict[str, _Endpoint] = {}
        self._stop_flag = False
        self.ok = False
        self.error = ""
        self.ready = threading.Event()
        self._enum = None

    # ------------------------------------------------------------ public
    def snapshot(self) -> list[dict]:
        with self._lock:
            return [dict(self._items[i]) for i in self._order if i in self._items]

    def stop(self) -> None:
        self._stop_flag = True
        self.cmd.put(("quit",))

    # ------------------------------------------------------------ COM helpers (this thread only)
    def _create_enum(self):
        p = c_void_p()
        hr = _ole32.CoCreateInstance(byref(CLSID_MMDeviceEnumerator), None, CLSCTX_ALL,
                                     byref(IID_IMMDeviceEnumerator), byref(p))
        if hr != S_OK or not p.value:
            raise OSError("CoCreateInstance(MMDeviceEnumerator) hr=0x%08X" % (hr & 0xFFFFFFFF))
        return p

    def _get_device(self, dev_id: str):
        p = c_void_p()
        hr = _vt(self._enum, 5, HRESULT, wt.LPCWSTR, POINTER(c_void_p))(self._enum, dev_id, byref(p))
        if hr != S_OK or not p.value:
            return None
        return p

    @staticmethod
    def _activate(dev, iid: GUID):
        p = c_void_p()
        hr = _vt(dev, 3, HRESULT, POINTER(GUID), wt.DWORD, c_void_p, POINTER(c_void_p))(
            dev, byref(iid), CLSCTX_ALL, None, byref(p))
        if hr != S_OK or not p.value:
            return None
        return p

    def _poll(self) -> None:
        coll = c_void_p()
        hr = _vt(self._enum, 3, HRESULT, c_int, wt.DWORD, POINTER(c_void_p))(self._enum, E_RENDER, DEVICE_STATE_ACTIVE, byref(coll))
        if hr != S_OK or not coll.value:
            return
        try:
            # 默认输出 id
            default_id = ""
            ddev = c_void_p()
            if _vt(self._enum, 4, HRESULT, c_int, c_int, POINTER(c_void_p))(self._enum, E_RENDER, ROLE_CONSOLE, byref(ddev)) == S_OK and ddev.value:
                try:
                    pid = ctypes.c_wchar_p()
                    hr2 = _vt(ddev, 5, HRESULT, POINTER(ctypes.c_wchar_p))(ddev, byref(pid))
                    if hr2 == S_OK and pid.value:
                        default_id = pid.value
                    if pid:
                        _ole32.CoTaskMemFree(pid)
                finally:
                    _release(ddev)

            count = c_uint(0)
            _vt(coll, 3, HRESULT, POINTER(c_uint))(coll, byref(count))
            items = {}
            order = []
            for i in range(count.value):
                dev = c_void_p()
                if _vt(coll, 4, HRESULT, c_uint, POINTER(c_void_p))(coll, i, byref(dev)) != S_OK or not dev.value:
                    continue
                try:
                    pid = ctypes.c_wchar_p()
                    if _vt(dev, 5, HRESULT, POINTER(ctypes.c_wchar_p))(dev, byref(pid)) != S_OK or not pid.value:
                        continue
                    dev_id = pid.value
                    _ole32.CoTaskMemFree(pid)
                    st = self._static.get(dev_id)
                    if st is None:
                        name = _friendly_name(dev)
                        fmt = _mix_format(dev)
                        st = _Endpoint(dev_id, name, fmt)
                        self._static[dev_id] = st
                    # 音量 / 静音
                    volume, mute = 0.0, False
                    ev = self._activate(dev, IID_IAudioEndpointVolume)
                    if ev:
                        try:
                            f = ctypes.c_float(0.0)
                            if _vt(ev, 9, HRESULT, POINTER(ctypes.c_float))(ev, byref(f)) == S_OK:
                                volume = float(f.value)
                            b = wt.BOOL(0)
                            if _vt(ev, 15, HRESULT, POINTER(wt.BOOL))(ev, byref(b)) == S_OK:
                                mute = bool(b.value)
                        finally:
                            _release(ev)
                    # 峰值
                    peak = 0.0
                    mi = self._activate(dev, IID_IAudioMeterInformation)
                    if mi:
                        try:
                            f = ctypes.c_float(0.0)
                            if _vt(mi, 3, HRESULT, POINTER(ctypes.c_float))(mi, byref(f)) == S_OK:
                                peak = float(f.value)
                        finally:
                            _release(mi)
                    items[dev_id] = {
                        "id": dev_id, "name": st.name,
                        "volume": int(round(max(0.0, min(1.0, volume)) * 100)),
                        "mute": mute, "peak": round(max(0.0, min(1.0, peak)), 3),
                        "default": dev_id == default_id,
                        "rate": st.rate, "bits": st.bits, "channels": st.channels,
                    }
                    order.append(dev_id)
                finally:
                    _release(dev)
            with self._lock:
                self._items = items
                self._order = order
                # 清掉已经拔掉的静态缓存
                for k in list(self._static.keys()):
                    if k not in items:
                        self._static.pop(k, None)
        finally:
            _release(coll)

    def _cmd_set_volume(self, dev_id: str, value: float) -> None:
        dev = self._get_device(dev_id)
        if not dev:
            return
        try:
            ev = self._activate(dev, IID_IAudioEndpointVolume)
            if not ev:
                return
            try:
                v = max(0.0, min(1.0, float(value)))
                _vt(ev, 7, HRESULT, ctypes.c_float, c_void_p)(ev, ctypes.c_float(v), None)
            finally:
                _release(ev)
        finally:
            _release(dev)

    def _cmd_toggle_mute(self, dev_id: str) -> None:
        dev = self._get_device(dev_id)
        if not dev:
            return
        try:
            ev = self._activate(dev, IID_IAudioEndpointVolume)
            if not ev:
                return
            try:
                b = wt.BOOL(0)
                if _vt(ev, 15, HRESULT, POINTER(wt.BOOL))(ev, byref(b)) == S_OK:
                    _vt(ev, 14, HRESULT, wt.BOOL, c_void_p)(ev, wt.BOOL(not b.value), None)
            finally:
                _release(ev)
        finally:
            _release(dev)

    def _cmd_set_default(self, dev_id: str) -> bool:
        unk = c_void_p()
        hr = _ole32.CoCreateInstance(byref(CLSID_PolicyConfig), None, CLSCTX_ALL,
                                     byref(IID_IPolicyConfigVista), byref(unk))
        if hr != S_OK or not unk.value:
            log.warning("IPolicyConfig unavailable hr=0x%08X", hr & 0xFFFFFFFF)
            return False
        try:
            ok = False
            for role in (ROLE_CONSOLE, ROLE_COMMUNICATIONS):
                r = _vt(unk, 13, HRESULT, wt.LPCWSTR, c_int)(unk, dev_id, role)
                ok = ok or (r == S_OK)
            return ok
        finally:
            _release(unk)

    # ------------------------------------------------------------ thread
    def _run(self) -> None:
        try:
            hr = _ole32.CoInitializeEx(None, 0x0)  # COINIT_MULTITHREADED
            if hr not in (S_OK, 1):
                log.warning("CoInitializeEx hr=0x%08X", hr & 0xFFFFFFFF)
            self._enum = self._create_enum()
            self.ok = True
            self.error = ""
        except Exception as e:
            self.error = str(e)
            log.exception("audio init failed")
            self.ok = False
            self.ready.set()
            return
        self.ready.set()
        try:
            while not self._stop_flag:
                changed_cmd = False
                try:
                    while True:
                        c = self.cmd.get_nowait()
                        if c[0] == "quit":
                            return
                        try:
                            if c[0] == "vol":
                                self._cmd_set_volume(c[1], c[2])
                            elif c[0] == "mute":
                                self._cmd_toggle_mute(c[1])
                            elif c[0] == "default":
                                self._cmd_set_default(c[1])
                            changed_cmd = True
                        except Exception:
                            log.exception("audio cmd failed: %s", c[0])
                except queue.Empty:
                    pass
                if changed_cmd:
                    # 给驱动一点反应时间再读，避免读到旧值
                    time.sleep(0.02)
                try:
                    self._poll()
                except Exception:
                    log.exception("audio poll failed")
                # 等下一轮或命令
                try:
                    c = self.cmd.get(timeout=self.poll_interval)
                    self.cmd.put(c)
                except queue.Empty:
                    pass
        finally:
            try:
                _release(self._enum)
            except Exception:
                pass
            try:
                _ole32.CoUninitialize()
            except Exception:
                pass
            self._enum = None

    def run(self) -> None:
        self._run()
