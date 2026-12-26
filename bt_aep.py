# -*- coding: utf-8 -*-
"""系铃 · 信号强度（Windows 设备关联端点 AEP 里记录的 RSSI）。

现状（实测 Windows 11 24H2 / 经典蓝牙音频设备）：
  - 系统不向普通程序提供「已连接经典蓝牙」的实时信号强度；
  - 但设备关联端点（Association Endpoint）里保存了系统上次发现设备时测得的
    RSSI（dBm，负数，越接近 0 越强；0 表示系统没有记录）。
本模块只读这一份记录，通过 WinRT（随程序内置的 winrt-python 运行库）读取；
取不到时静默降级，不影响其它功能。
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import threading

log = logging.getLogger("tiebell.aep")

AVAILABLE = False
IMPORT_ERR = ""

# 内置的 winrt 运行库放在项目的 vendor/ 目录（打包后在 _MEIPASS/vendor）
for _cand in (os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"),
              os.path.join(getattr(sys, "_MEIPASS", ""), "vendor")):
    if _cand and os.path.isdir(_cand) and _cand not in sys.path:
        sys.path.insert(0, _cand)

try:
    from winrt.windows.devices.enumeration import DeviceInformation
    from winrt.windows.devices.bluetooth import BluetoothDevice
    import winrt.windows.foundation as _wf  # noqa: F401
    AVAILABLE = True
except Exception as _e:  # pragma: no cover - 环境缺运行库时降级
    IMPORT_ERR = repr(_e)

_PROPS = [
    "System.Devices.Aep.SignalStrength",
    "System.Devices.Aep.IsConnected",
    "System.Devices.Aep.DeviceAddress",
]


def _unbox(v):
    if v is None:
        return None
    try:
        pv = v.as_(_wf.IPropertyValue)
        t = int(pv.type)
        if t == 4:  # Int32
            return int(pv.get_int32())
        if t == 3:  # UInt8
            return int(pv.get_uint8())
        if t == 5:  # Int64
            return int(pv.get_int64())
        if t == 11:  # Boolean
            return bool(pv.get_boolean())
        if t == 12:  # String
            return str(pv.get_string())
        if t == 10:  # UInt32
            return int(pv.get_uint32())
    except Exception:
        return None
    return None


async def _collect() -> dict:
    infos = await DeviceInformation.find_all_async_aqs_filter_and_additional_properties(
        BluetoothDevice.get_device_selector(), _PROPS)
    out = {}
    for info in infos:
        props = info.properties
        addr = _unbox(props["System.Devices.Aep.DeviceAddress"]) or ""
        addr = str(addr).replace(":", "").upper()
        if len(addr) != 12:
            continue
        try:
            rssi = int(_unbox(props["System.Devices.Aep.SignalStrength"]) or 0)
        except Exception:
            rssi = 0
        try:
            conn = bool(_unbox(props["System.Devices.Aep.IsConnected"]))
        except Exception:
            conn = False
        out[addr] = {"rssi": rssi, "connected": conn}
    return out


class SignalService(threading.Thread):
    """后台每 interval 秒刷新一次「上次发现信号」。"""

    def __init__(self, interval: float = 4.5):
        super().__init__(daemon=True, name="signal-service")
        self.interval = interval
        self._lock = threading.Lock()
        self._signals: dict[str, dict] = {}
        self._stop_flag = False
        self._wake = threading.Event()
        self.ready = threading.Event()

    def snapshot(self) -> dict[str, dict]:
        with self._lock:
            return {k: dict(v) for k, v in self._signals.items()}

    def stop(self) -> None:
        self._stop_flag = True
        self._wake.set()

    def wake(self) -> None:
        self._wake.set()

    def run(self) -> None:
        if not AVAILABLE:
            log.info("bt_aep unavailable: %s", IMPORT_ERR)
            return
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        except Exception:
            log.exception("aep loop")
            return
        fails = 0
        while not self._stop_flag:
            try:
                data = loop.run_until_complete(asyncio.wait_for(_collect(), 3.0))
                with self._lock:
                    self._signals = data
                fails = 0
                self.ready.set()
            except Exception as e:
                fails += 1
                log.warning("aep read failed (%s): %r", fails, e)
                if fails >= 4:
                    log.warning("aep disabled after %s failures", fails)
                    return
            self._wake.wait(self.interval)
            self._wake.clear()
        try:
            loop.close()
        except Exception:
            pass


if __name__ == "__main__":
    # 独立自检：python bt_aep.py
    print("available:", AVAILABLE, IMPORT_ERR)
    if AVAILABLE:
        print(asyncio.run(_collect()))
