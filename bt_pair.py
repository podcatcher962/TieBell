# -*- coding: utf-8 -*-
"""系铃 · 配对新设备（WinRT DeviceWatcher 搜索附近未配对的经典蓝牙设备 + PairAsync 配对）。

与 bt_aep 共用内置的 winrt 运行库（vendor/）；缺运行库时静默降级，界面只显示系统向导入口。
"""
from __future__ import annotations

import asyncio
import logging
import os
import queue
import sys
import threading
import time

log = logging.getLogger("tiebell.pair")

AVAILABLE = False
IMPORT_ERR = ""

for _cand in (os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"),
              os.path.join(getattr(sys, "_MEIPASS", ""), "vendor")):
    if _cand and os.path.isdir(_cand) and _cand not in sys.path:
        sys.path.insert(0, _cand)

try:
    import winrt.windows.devices.bluetooth as _bt
    import winrt.windows.devices.enumeration as _en
    import winrt.windows.foundation as _wf
    AVAILABLE = True
except Exception as _e:  # pragma: no cover - 环境缺运行库时降级
    IMPORT_ERR = repr(_e)

_PROPS = [
    "System.Devices.Aep.SignalStrength",
    "System.Devices.Aep.DeviceAddress",
    "System.Devices.Aep.CanPair",
    "System.Devices.Aep.IsPaired",
    "System.Devices.Aep.Category",
]

# DevicePairingResultStatus（按 WinRT 实际枚举值；值 19 是 FAILED 而不是"需要靠近"）
_STATUS_TEXT = {
    0: (True, "已配对"),
    1: (False, "设备还没准备好，请让它进入配对模式后再试"),
    2: (False, "没有配上，请靠近设备再试一次"),
    3: (True, "之前已经配对过，可直接连接"),
    4: (False, "设备拒绝了这次配对（可能已连手机，先断开手机蓝牙再试）"),
    5: (False, "设备连接数已满，先在别的设备上断开它"),
    6: (False, "蓝牙适配器报错，稍后再试"),
    7: (False, "认证超时，请靠近设备重试"),
    8: (False, "设备不允许这种配对方式，请用 Windows 添加设备向导"),
    9: (False, "认证失败（PIN 或确认未通过），请用 Windows 添加设备向导"),
    10: (False, "设备没有可用的蓝牙服务配置"),
    11: (False, "设备不支持所需的安全级别，请用 Windows 添加设备向导"),
    12: (False, "系统拒绝了这次配对（可在「设置 → 蓝牙和其他设备」里手动添加）"),
    13: (False, "配对数据无效，请重试"),
    14: (False, "已取消配对"),
    15: (False, "另一个配对正在进行，稍后再试"),
    16: (False, "该设备需要输入 PIN，请用下方 Windows 添加设备向导配对"),
    17: (False, "配对确认被拒绝"),
    18: (False, "设备已经和别的设备绑定，请先在原设备上解除"),
    19: (False, "配对失败，请让设备保持配对模式再试，或用下方 Windows 向导"),
}


def _unbox(v):
    if v is None:
        return None
    try:
        pv = v.as_(_wf.IPropertyValue)
        t = int(pv.type)
        if t == 4:
            return int(pv.get_int32())
        if t == 3:
            return int(pv.get_uint8())
        if t == 5:
            return int(pv.get_int64())
        if t == 11:
            return bool(pv.get_boolean())
        if t == 12:
            return str(pv.get_string())
        if t == 10:
            return int(pv.get_uint32())
    except Exception:
        return None
    return None


def _norm_addr(raw) -> str:
    s = str(raw or "").replace(":", "").replace("-", "").replace(" ", "").upper()
    return s if len(s) == 12 and all(ch in "0123456789ABCDEF" for ch in s) else ""


class PairService(threading.Thread):
    """后台配对服务：搜索未配对设备（带信号强度），点配对时调用系统配对接口。"""

    def __init__(self, scan_seconds: float = 12.0):
        super().__init__(daemon=True, name="pair-service")
        self.scan_seconds = float(scan_seconds)
        self.cmd: "queue.Queue[tuple]" = queue.Queue()
        self.ready = threading.Event()
        self.ok = False
        self.error = ""
        self.on_paired = None  # 配对成功后的回调（由 app 设为 ctrl.wake）
        self._loop = None
        self._stop_flag = False
        self._lock = threading.Lock()
        self._devices: dict[str, dict] = {}
        self._infos: dict[str, object] = {}
        self._scanning = False
        self._scan_until = 0.0
        self._scan_total = 0.0
        self._watcher = None
        self._pairing = None
        self._pair_result = None
        self._session = 0
        self._scan_t0 = 0.0

    # ------------------------------------------------------------ 供界面读取
    def snapshot(self) -> dict:
        now = time.time()
        with self._lock:
            t0 = self._scan_t0

            def _key(k: str):
                d = self._devices[k]
                fs = float(d.get("first_seen") or 0.0) or t0
                # 搜索开始后才冒出来的设备（刚开机 / 刚进配对模式）置顶，其余按信号从强到弱
                late = 1 if (t0 and fs - t0 >= 1.2) else 0
                return (0 if late else 1, -int(d.get("rssi") or 0), fs)

            devs = []
            for did in sorted(self._devices.keys(), key=_key):
                d = dict(self._devices[did])
                fs = float(d.pop("first_seen", 0.0) or 0.0)
                d["fresh"] = bool(t0 and fs - t0 >= 1.2)
                d["age"] = round(max(0.0, now - fs), 1) if fs else 0
                devs.append(d)
            left = max(0.0, self._scan_until - now) if self._scanning else 0.0
            return {
                "ok": self.ok,
                "scanning": self._scanning,
                "seconds_left": round(left, 1),
                "scan_seconds": self.scan_seconds,
                "devices": devs,
                "pairing": self._pairing,
                "pair_result": dict(self._pair_result) if self._pair_result else None,
            }

    # ------------------------------------------------------------ 命令入口
    def start_scan(self, seconds: float | None = None) -> None:
        self.cmd.put(("scan", float(seconds) if seconds else self.scan_seconds))

    def stop_scan(self) -> None:
        self.cmd.put(("scan_stop",))

    def pair(self, device_id: str) -> bool:
        with self._lock:
            if device_id not in self._infos and device_id not in self._devices:
                return False
        self.cmd.put(("pair", str(device_id)))
        return True

    def stop(self) -> None:
        self._stop_flag = True
        self.cmd.put(("quit",))

    # ------------------------------------------------------------ watcher 回调
    def _on_added(self, sender, info) -> None:
        try:
            props = info.properties
            addr = _norm_addr(_unbox(props["System.Devices.Aep.DeviceAddress"]))
            did = addr or _norm_addr(str(getattr(info, "id", "")).split("-")[-1])
            if not did:
                return
            name = str(getattr(info, "name", "") or "").strip()
            rssi = _unbox(props["System.Devices.Aep.SignalStrength"])
            can_pair = _unbox(props["System.Devices.Aep.CanPair"])
            with self._lock:
                self._infos[did] = info
                cur = self._devices.get(did) or {}
                self._devices[did] = {
                    "id": did,
                    "name": name or cur.get("name") or "",
                    "address": addr,
                    "rssi": int(rssi) if isinstance(rssi, int) else int(cur.get("rssi") or 0),
                    "can_pair": bool(can_pair) if can_pair is not None else bool(cur.get("can_pair", True)),
                    "first_seen": cur.get("first_seen") or time.time(),
                    "via": cur.get("via") or "aep",
                }
        except Exception:
            log.exception("pair watcher added")

    def _on_updated(self, sender, upd) -> None:
        try:
            props = upd.properties
            addr = _norm_addr(_unbox(props["System.Devices.Aep.DeviceAddress"]))
            with self._lock:
                did = addr
                if not did:
                    for k, v in self._devices.items():
                        if v.get("address") and str(getattr(upd, "id", "")).endswith(v["address"].upper()):
                            did = k
                            break
                if not did or did not in self._devices:
                    return
                cur = self._devices[did]
                try:
                    rssi = _unbox(props["System.Devices.Aep.SignalStrength"])
                    if isinstance(rssi, int):
                        cur["rssi"] = int(rssi)
                except Exception:
                    pass
                try:
                    cp = _unbox(props["System.Devices.Aep.CanPair"])
                    if cp is not None:
                        cur["can_pair"] = bool(cp)
                except Exception:
                    pass
        except Exception:
            pass

    def _on_removed(self, sender, upd) -> None:
        try:
            uid = str(getattr(upd, "id", ""))
            with self._lock:
                for k in list(self._devices.keys()):
                    if uid.endswith(k) or uid.endswith(self._devices[k].get("address", "~")):
                        pass
        except Exception:
            pass

    def _on_done(self, sender, *a) -> None:
        log.info("pair watcher enumeration completed")

    # ------------------------------------------------------------ 实际逻辑
    def _stop_watcher(self) -> None:
        w = self._watcher
        self._watcher = None
        self._session += 1  # 让还在跑的主动查询线程收手
        if w is not None:
            try:
                w.remove_added(self._on_added)
                w.remove_updated(self._on_updated)
                w.remove_removed(self._on_removed)
                w.remove_enumeration_completed(self._on_done)
            except Exception:
                pass
            try:
                if int(w.status) in (1, 3):  # STARTED / STOPPING
                    w.stop()
            except Exception:
                log.exception("watcher stop")
        self._scanning = False

    def _begin_scan(self, seconds: float) -> None:
        self._stop_watcher()
        with self._lock:
            self._devices.clear()
            self._infos.clear()
            self._pair_result = None
        try:
            sel = _bt.BluetoothDevice.get_device_selector_from_pairing_state(False)
            w = _en.DeviceInformation.create_watcher_with_kind_aqs_filter_and_additional_properties(
                sel, _PROPS, _en.DeviceInformationKind.ASSOCIATION_ENDPOINT)
            w.add_added(self._on_added)
            w.add_updated(self._on_updated)
            w.add_removed(self._on_removed)
            w.add_enumeration_completed(self._on_done)
            w.start()
            self._watcher = w
            self._scan_total = seconds
            self._scan_t0 = time.time()
            self._scan_until = self._scan_t0 + seconds
            self._scanning = True
            token = self._session
            threading.Thread(target=self._inquiry_loop, args=(token,), daemon=True, name="pair-inquiry").start()
            log.info("pair scan started (%.0fs)", seconds)
        except Exception as e:
            log.exception("pair scan start failed")
            self._pair_result = {"id": "", "ok": False, "status": -1, "text": "无法搜索附近设备：%s" % e}

    def _inquiry_loop(self, token: int) -> None:
        """额外跑一轮 Win32 蓝牙主动查询（约 10 秒一次），补上 watcher 没冒出来的设备。

        只收「完全没配对过」的设备；已经配对的设备不在这里出现（它们在主界面）。
        """
        try:
            import ctypes
            import bt_core as bc
        except Exception:
            return
        try:
            sp = bc.BLUETOOTH_DEVICE_SEARCH_PARAMS()
            sp.dwSize = ctypes.sizeof(sp)
            sp.fReturnAuthenticated = False
            sp.fReturnRemembered = False
            sp.fReturnUnknown = True
            sp.fReturnConnected = False
            sp.fIssueInquiry = True
            sp.cTimeoutMultiplier = 8
            sp.hRadio = None
            info = bc._new_info()
            ctypes.set_last_error(0)
            h = bc._bth.BluetoothFindFirstDevice(ctypes.byref(sp), ctypes.byref(info))
            if not h:
                return
            try:
                while True:
                    if self._session != token or not self._scanning:
                        break
                    try:
                        addr = int(info.Address.ullLong)
                        if not info.fAuthenticated and not info.fRemembered:
                            did = bc.addr_key(addr)
                            name = (info.szName or "").strip()
                            now = time.time()
                            with self._lock:
                                cur = self._devices.get(did)
                                if cur is None:
                                    self._devices[did] = {
                                        "id": did, "name": name, "address": bc.fmt_addr(addr),
                                        "rssi": 0, "can_pair": True, "first_seen": now,
                                        "via": "inquiry", "cod": int(info.ulClassofDevice),
                                    }
                                else:
                                    if not cur.get("name") and name:
                                        cur["name"] = name
                                    cur["cod"] = int(info.ulClassofDevice)
                    except Exception:
                        pass
                    info = bc._new_info()
                    if not bc._bth.BluetoothFindNextDevice(h, ctypes.byref(info)):
                        break
            finally:
                bc._bth.BluetoothFindDeviceClose(h)
        except Exception:
            log.exception("inquiry loop")

    def _on_pairing_requested(self, sender, args) -> None:
        """设备要求确认 / 要 PIN 时的回调：能自动确认的直接确认。"""
        try:
            kind = int(args.pairing_kind)
        except Exception:
            kind = -1
        try:
            if kind == 4:  # PROVIDE_PIN：先试常见默认 PIN 0000
                args.accept_with_pin("0000")
                log.info("pairing requested kind=4 -> accept_with_pin(0000)")
            else:          # CONFIRM_ONLY(1) / DISPLAY_PIN(2) / CONFIRM_PIN_MATCH(8)
                args.accept()
                log.info("pairing requested kind=%s -> accepted", kind)
        except Exception:
            log.exception("pairing requested handler")

    async def _pair_async(self, info) -> int:
        """走 CustomPairing（CONFIRM_ONLY + 保护级别 NONE）。

        实测：对经典蓝牙耳机直接调用 pairing.pair_async() 会在 0.0s 立刻返回
        FAILED(19)；改用 CustomPairing 并注册 pairing_requested 回调后，
        回调 accept() 约 1.7s 返回 PAIRED(0)。
        """
        try:
            cu = info.pairing.custom
            kinds = _en.DevicePairingKinds.CONFIRM_ONLY
            level = _en.DevicePairingProtectionLevel.NONE
            token = cu.add_pairing_requested(self._on_pairing_requested)
            try:
                res = await cu.pair_with_protection_level_async(kinds, level)
                return int(res.status)
            finally:
                try:
                    cu.remove_pairing_requested(token)
                except Exception:
                    pass
        except Exception as e:
            log.warning("pair_async error: %r", e)
            return 19

    async def _resolve_info(self, did: str):
        """给主动查询先发现、watcher 还没送来的设备补一个 DeviceInformation。"""
        try:
            sel = _bt.BluetoothDevice.get_device_selector_from_pairing_state(False)
            items = await _en.DeviceInformation.find_all_async(
                sel, _PROPS, _en.DeviceInformationKind.ASSOCIATION_ENDPOINT)
            for it in items:
                try:
                    props = it.properties
                    addr = _norm_addr(_unbox(props["System.Devices.Aep.DeviceAddress"]))
                    if addr == did:
                        with self._lock:
                            self._infos[did] = it
                        return it
                    if _norm_addr(str(getattr(it, "id", "")).split("-")[-1]) == did:
                        with self._lock:
                            self._infos[did] = it
                        return it
                except Exception:
                    continue
        except Exception as e:
            log.warning("resolve_info failed: %r", e)
        return None

    def _do_pair(self, device_id: str) -> None:
        self._stop_watcher()
        with self._lock:
            info = self._infos.get(device_id)
            self._pairing = device_id
            self._pair_result = None
        status = 19
        if info is None:
            try:
                info = self._loop.run_until_complete(asyncio.wait_for(self._resolve_info(device_id), 8.0))
            except Exception:
                log.exception("resolve device for pair failed")
                info = None
        if info is None:
            status = 19
        else:
            try:
                status = self._loop.run_until_complete(asyncio.wait_for(self._pair_async(info), 45.0))
            except Exception:
                log.exception("pair failed")
                status = 19
        ok, text = _STATUS_TEXT.get(status, (False, "配对未完成（状态 %s）" % status))
        with self._lock:
            self._pairing = None
            self._pair_result = {"id": device_id, "ok": bool(ok), "status": int(status), "text": text}
        log.info("pair %s -> status=%s ok=%s text=%s", device_id, status, ok, text)
        if ok and callable(self.on_paired):
            try:
                self.on_paired()
            except Exception:
                log.exception("on_paired callback")

    def run(self) -> None:
        if not AVAILABLE:
            self.error = IMPORT_ERR
            self.ready.set()
            log.info("pair service unavailable: %s", IMPORT_ERR)
            return
        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
        except Exception:
            log.exception("pair loop")
            self.ready.set()
            return
        self.ok = True
        self.ready.set()
        try:
            while not self._stop_flag:
                try:
                    c = self.cmd.get(timeout=0.15)
                except queue.Empty:
                    c = None
                try:
                    if c is not None:
                        if c[0] == "quit":
                            break
                        if c[0] == "scan":
                            self._begin_scan(float(c[1]))
                        elif c[0] == "scan_stop":
                            self._stop_watcher()
                        elif c[0] == "pair":
                            self._do_pair(str(c[1]))
                    elif self._scanning and time.time() >= self._scan_until:
                        self._stop_watcher()
                        log.info("pair scan finished (%d devices)", len(self._devices))
                except Exception:
                    log.exception("pair loop cmd")
        finally:
            self._stop_watcher()
            try:
                self._loop.close()
            except Exception:
                pass


if __name__ == "__main__":
    # 自检：扫描 10 秒并打印发现的未配对设备
    svc = PairService(10.0)
    svc.start()
    svc.ready.wait(3)
    svc.start_scan(10.0)
    t0 = time.time()
    last = 0
    while time.time() - t0 < 12.5:
        s = svc.snapshot()
        if len(s["devices"]) != last or (time.time() - t0) > 11.5:
            last = len(s["devices"])
            print("%.1fs scanning=%s left=%.1f ->" % (time.time() - t0, s["scanning"], s["seconds_left"]),
                  [(d["name"] or "?", d["rssi"], d["can_pair"], d["id"][-4:]) for d in s["devices"]], flush=True)
            if time.time() - t0 > 11.5:
                break
        time.sleep(0.4)
    svc.stop()
