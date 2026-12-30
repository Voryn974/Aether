"""Live memory, processor and graphics readings for the sidebar.

Every source here ships with the operating system or the graphics driver and
works without administrator rights. A value nobody reports stays None. Nothing
is estimated, stored or sent anywhere.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import platform
import plistlib
import re
import threading
import time
from ctypes import wintypes
from pathlib import Path

import psutil

from .models import _memory, _number, _probe, _read

_MIB = 1 << 20
# Integrated graphics reserve a token amount of dedicated memory and use RAM
# for the rest, so a VRAM bar for that reserve would mislead.
_RESERVE = 512 * _MIB
_PRIME = 0.25


def _gpu(name, **values) -> dict:
    return {
        "name": name,
        "unified": False,
        "asleep": False,
        **dict.fromkeys(
            (
                "total",
                "used",
                "usage",
                "temperature",
                "watts",
                "powerPercent",
                "fanRpm",
                "fanPercent",
                "coreMhz",
                "memoryMhz",
            )
        ),
        **values,
    }


def _memory_values(total, used, shared) -> dict:
    """Describe dedicated memory, or RAM in use by graphics that share it."""
    if total and total > _RESERVE:
        return {"total": total, "used": used if used is not None and used <= total else None}
    if total is None:
        return {"used": used}
    known = [value for value in (used, shared) if value is not None]
    return {"unified": True, "used": sum(known) if known else None}


# Linux. The kernel publishes AMD and Intel readings as files. NVIDIA's driver
# includes a library, loaded only for the length of one reading.


class _Nvml:
    class Memory(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in ("total", "free", "used")]

    class Rates(ctypes.Structure):
        _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

    def __init__(self):
        self.lib = ctypes.CDLL("libnvidia-ml.so.1")

    def __enter__(self):
        if self.lib.nvmlInit_v2():
            raise OSError("The NVIDIA driver is not running.")
        return self

    def __exit__(self, *_):
        self.lib.nvmlShutdown()

    def _value(self, name, device, *args, kind=ctypes.c_uint):
        result = kind()
        try:
            status = getattr(self.lib, name)(device, *args, ctypes.byref(result))
        except AttributeError:  # An older driver
            return None
        if status:
            return None
        return result if issubclass(kind, ctypes.Structure) else result.value

    def devices(self):
        count = ctypes.c_uint()
        if self.lib.nvmlDeviceGetCount_v2(ctypes.byref(count)):
            return
        for index in range(min(count.value, 16)):
            device = ctypes.c_void_p()
            if not self.lib.nvmlDeviceGetHandleByIndex_v2(index, ctypes.byref(device)):
                yield device

    def at(self, address):
        device = ctypes.c_void_p()
        failed = self.lib.nvmlDeviceGetHandleByPciBusId_v2(address.encode(), ctypes.byref(device))
        return None if failed else device

    def read(self, device, detail) -> dict:
        name = ctypes.create_string_buffer(96)
        known = not self.lib.nvmlDeviceGetName(device, name, 96)
        label = name.value.decode("utf-8", "replace") if known else ""
        memory = self._value("nvmlDeviceGetMemoryInfo", device, kind=self.Memory)
        result = _gpu(label or "NVIDIA graphics")
        if memory and memory.total:
            result.update(total=memory.total, used=memory.used)
        if detail:
            rates = self._value("nvmlDeviceGetUtilizationRates", device, kind=self.Rates)
            power = self._value("nvmlDeviceGetPowerUsage", device)
            result.update(
                usage=rates and rates.gpu,
                temperature=self._value("nvmlDeviceGetTemperature", device, 0),
                watts=None if power is None else power / 1000,
                fanPercent=self._value("nvmlDeviceGetFanSpeed", device),
                coreMhz=self._value("nvmlDeviceGetClockInfo", device, 0),
                memoryMhz=self._value("nvmlDeviceGetClockInfo", device, 2),
            )
        return result


def _kernel_gpu(device: Path, vendor: str, detail: bool, asleep=False) -> dict:
    label = {"0x1002": "AMD", "0x8086": "Intel", "0x10de": "NVIDIA"}.get(vendor)
    result = _gpu(
        _read(device / "product_name") or (f"{label} graphics" if label else "Graphics adapter")
    )
    # Intel graphics on the root bus are part of the processor.
    if vendor == "0x8086" and device.name.startswith("0000:00:"):
        result["unified"] = True
    if asleep:
        return {**result, "asleep": True}
    result.update(
        _memory_values(
            _number(_read(device / "mem_info_vram_total")),
            _number(_read(device / "mem_info_vram_used")),
            _number(_read(device / "mem_info_gtt_used")),
        )
    )
    if not detail:
        return result
    result["usage"] = _number(_read(device / "gpu_busy_percent"))

    def sensor(*names, scale=1):
        for folder in sorted((device / "hwmon").glob("hwmon*")):
            for name in names:
                value = _number(_read(folder / name))
                if value is not None:
                    return value / scale
        return None

    result.update(
        temperature=sensor("temp1_input", "temp2_input", scale=1000),
        watts=sensor("power1_average", "power1_input", scale=1_000_000),
        fanRpm=sensor("fan1_input"),
        coreMhz=sensor("freq1_input", scale=1_000_000),
    )
    return result


def _linux(detail: bool, root=Path("/sys/bus/pci/devices"), nvml=_Nvml) -> list:
    found, nvidia, present = [], [], False
    for device in sorted(root.glob("*")):
        if not _read(device / "class").startswith("0x03"):
            continue
        present = True
        vendor = _read(device / "vendor")
        # Reading a suspended laptop GPU would wake it and drain the battery.
        if _read(device / "power" / "runtime_status") == "suspended":
            found.append(_kernel_gpu(device, vendor, False, asleep=True))
        elif vendor == "0x10de":
            nvidia.append(device)
        else:
            found.append(_kernel_gpu(device, vendor, detail))
    if nvidia or not present:
        found.extend(_nvidia(nvidia, detail, nvml))
    return found


def _nvidia(devices: list, detail: bool, nvml) -> list:
    """Read each listed card, or every card where no PCI devices are visible."""
    found = {}
    # A failure can come from opening the driver, one card or closing it. Keep
    # every reading that arrived, and name the other cards without one.
    with contextlib.suppress(OSError, AttributeError), nvml() as driver:
        for device in devices:
            with contextlib.suppress(OSError, AttributeError):
                handle = driver.at(device.name)
                if handle:
                    found[device.name] = driver.read(handle, detail)
        if not devices:  # Such as WSL
            for index, handle in enumerate(driver.devices()):
                with contextlib.suppress(OSError, AttributeError):
                    found[index] = driver.read(handle, detail)
    if not devices:
        return list(found.values())
    return [found.get(device.name) or _kernel_gpu(device, "0x10de", detail) for device in devices]


# macOS. The graphics driver publishes statistics in the I/O registry.


def _mac(detail: bool, probe=_probe) -> list:
    text = probe("/usr/sbin/ioreg", "-r", "-d", "1", "-c", "IOAccelerator", "-a")
    try:
        rows = plistlib.loads(text.encode()) if text else []
    except (ValueError, plistlib.InvalidFileException, OverflowError, SyntaxError):
        rows = []
    found = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        stats = row.get("PerformanceStatistics")
        stats = stats if isinstance(stats, dict) else {}

        def number(*names, stats=stats):
            for name in names:
                value = stats.get(name)
                if type(value) in (int, float) and 0 <= value < 1 << 63:
                    return value
            return None

        name = row.get("model")
        if isinstance(name, bytes):
            name = name.split(b"\0")[0].decode("utf-8", "replace")
        free, used = number("vramFreeBytes"), number("vramUsedBytes", "inUseVidMemoryBytes")
        result = _gpu(name if isinstance(name, str) and name.strip() else "Graphics processor")
        if free is not None and used is not None:
            result.update(total=free + used, used=used)
        else:
            shared = number("In use system memory", "inUseSysMemoryBytes")
            apple = platform.machine().lower() in ("arm64", "aarch64")
            result.update(unified=apple or shared is not None, used=shared)
        if detail:
            result.update(
                usage=number("Device Utilization %", "GPU Activity(%)"),
                temperature=number("Temperature(C)"),
                watts=number("Total Power(W)"),
                fanRpm=number("Fan Speed(RPM)"),
                coreMhz=number("Core Clock(MHz)"),
                memoryMhz=number("Memory Clock(MHz)"),
            )
        found.append(result)
    return found


# Windows. Task Manager reads the same performance counters and adapter data,
# so this covers every vendor. Layouts follow d3dkmthk.h and pdh.h.


class _Luid(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_int32)]


class _Adapter(ctypes.Structure):
    _fields_ = [
        ("handle", ctypes.c_uint32),
        ("luid", _Luid),
        ("sources", ctypes.c_uint32),
        ("precise", ctypes.c_int32),
    ]


class _Adapters(ctypes.Structure):
    _fields_ = [("count", ctypes.c_uint32), ("items", ctypes.POINTER(_Adapter))]


class _Query(ctypes.Structure):
    _fields_ = [
        ("handle", ctypes.c_uint32),
        ("type", ctypes.c_int32),
        ("data", ctypes.c_void_p),
        ("size", ctypes.c_uint32),
    ]


class _Segments(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in ("dedicated", "system", "shared")]


class _Registry(ctypes.Structure):
    # Windows characters are 16 bits. Avoid c_wchar, whose size varies.
    _fields_ = [(name, ctypes.c_uint16 * 260) for name in ("adapter", "bios", "dac", "chip")]


class _Performance(ctypes.Structure):
    _fields_ = [
        ("index", ctypes.c_uint32),
        ("memoryHz", ctypes.c_uint64),
        ("maxMemoryHz", ctypes.c_uint64),
        ("maxMemoryHzOc", ctypes.c_uint64),
        ("memoryBandwidth", ctypes.c_uint64),
        ("pcieBandwidth", ctypes.c_uint64),
        ("fanRpm", ctypes.c_uint32),
        ("power", ctypes.c_uint32),  # Tenths of a percent
        ("temperature", ctypes.c_uint32),  # Tenths of a degree Celsius
        ("powerState", ctypes.c_uint8),
    ]


class _Limits(ctypes.Structure):
    _fields_ = [
        ("index", ctypes.c_uint32),
        ("memoryBandwidth", ctypes.c_uint64),
        ("pcieBandwidth", ctypes.c_uint64),
        ("fanRpm", ctypes.c_uint32),
        ("temperatureMax", ctypes.c_uint32),
        ("temperatureWarning", ctypes.c_uint32),
    ]


class _Value(ctypes.Structure):
    class Number(ctypes.Union):
        _fields_ = [("double", ctypes.c_double), ("large", ctypes.c_int64)]

    _fields_ = [("name", ctypes.c_wchar_p), ("status", ctypes.c_uint32), ("number", Number)]


_SEGMENTS, _REGISTRY, _TYPE, _PERFORMANCE, _LIMITS, _DESCRIPTION = 3, 8, 15, 62, 63, 65
_RENDER, _SOFTWARE, _INDIRECT, _COMPUTE_ONLY = 1 << 0, 1 << 2, 1 << 6, 1 << 11
_INSTANCE = re.compile(r"luid_0x([0-9a-f]+)_0x([0-9a-f]+)_phys_(\d+)(?:_eng_(\d+))?", re.I)


class _Counters:
    """One open performance query, with wildcard counters."""

    def __init__(self, pdh, paths):
        self.pdh, self.counters = pdh, {}
        self.query = ctypes.c_void_p()
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.query)):
            raise OSError("Performance counters are unavailable.")
        for name, path in paths.items():
            counter = ctypes.c_void_p()
            if not pdh.PdhAddEnglishCounterW(self.query, path, 0, ctypes.byref(counter)):
                self.counters[name] = counter

    def collect(self):
        return bool(self.counters) and not self.pdh.PdhCollectQueryData(self.query)

    def values(self, name) -> dict:
        """Sum a counter by adapter and engine. Each process has its own row."""
        counter = self.counters.get(name)
        if counter is None:
            return {}
        size, count = wintypes.DWORD(), wintypes.DWORD()
        form = 0x200 | 0x8000  # PDH_FMT_DOUBLE | PDH_FMT_NOCAP100
        read = self.pdh.PdhGetFormattedCounterArrayW
        status = read(counter, form, ctypes.byref(size), ctypes.byref(count), None)
        if status & 0xFFFFFFFF != 0x800007D2 or not 0 < size.value < 64 * _MIB:
            return {}
        buffer = ctypes.create_string_buffer(size.value)
        if read(counter, form, ctypes.byref(size), ctypes.byref(count), buffer):
            return {}
        rows = ctypes.cast(buffer, ctypes.POINTER(_Value))
        return _totals(
            (rows[i].name, rows[i].number.double)
            for i in range(count.value)
            if rows[i].status in (0, 1)  # Valid or new data
        )

    def close(self):
        self.pdh.PdhCloseQuery(self.query)


def _totals(rows) -> dict:
    result = {}
    for name, value in rows:
        match = _INSTANCE.search(name or "")
        if match:
            high, low, physical, engine = match.groups()
            key = (int(high, 16), int(low, 16)), int(physical), engine and int(engine)
            result[key] = result.get(key, 0) + value
    return result


def _text(characters) -> str:
    raw = bytes(characters) if characters else b""
    return raw.decode("utf-16-le", "replace").split("\0")[0].strip()


class _Windows:
    def __init__(self):
        system32 = 0x800  # Search only the Windows system folder
        self.gdi = ctypes.WinDLL("gdi32", winmode=system32)
        self.pdh = ctypes.WinDLL("pdh", winmode=system32)
        pointer, dword = ctypes.c_void_p, wintypes.DWORD
        for call, *arguments in (
            (self.pdh.PdhOpenQueryW, wintypes.LPCWSTR, ctypes.c_size_t, pointer),
            (self.pdh.PdhAddEnglishCounterW, pointer, wintypes.LPCWSTR, ctypes.c_size_t, pointer),
            (self.pdh.PdhCollectQueryData, pointer),
            (self.pdh.PdhCloseQuery, pointer),
            (self.pdh.PdhGetFormattedCounterArrayW, pointer, dword, pointer, pointer, pointer),
            (self.gdi.D3DKMTEnumAdapters2, pointer),
            (self.gdi.D3DKMTQueryAdapterInfo, pointer),
            (self.gdi.D3DKMTCloseAdapter, pointer),
        ):
            call.argtypes, call.restype = arguments, ctypes.c_int32
        self.adapters = None
        self.engines = None
        self.memory = _Counters(
            self.pdh,
            {
                "dedicated": r"\GPU Adapter Memory(*)\Dedicated Usage",
                "shared": r"\GPU Adapter Memory(*)\Shared Usage",
            },
        )

    def _query(self, handle, kind, result):
        query = _Query(handle, kind, ctypes.addressof(result), ctypes.sizeof(result))
        return None if self.gdi.D3DKMTQueryAdapterInfo(ctypes.byref(query)) else result

    def _survey(self, detail) -> dict:
        """List real adapters by their identifier, with sensors when asked."""
        request = _Adapters(0, None)
        if self.gdi.D3DKMTEnumAdapters2(ctypes.byref(request)) or not request.count:
            return {}
        items = (_Adapter * request.count)()
        request.items = items
        if self.gdi.D3DKMTEnumAdapters2(ctypes.byref(request)):
            return {}
        found = {}
        for item in items[: request.count]:
            try:
                key = item.luid.high & 0xFFFFFFFF, item.luid.low
                found[key] = self._describe(item.handle, detail)
            finally:
                self.gdi.D3DKMTCloseAdapter(ctypes.byref(ctypes.c_uint32(item.handle)))
        return found

    def _describe(self, handle, detail):
        flags = self._query(handle, _TYPE, ctypes.c_uint32())
        if flags is not None and (
            not flags.value & _RENDER or flags.value & (_SOFTWARE | _INDIRECT | _COMPUTE_ONLY)
        ):
            return None
        registry = self._query(handle, _REGISTRY, _Registry())
        name = registry and _text(registry.adapter)
        if not name:
            name = _text(self._query(handle, _DESCRIPTION, (ctypes.c_uint16 * 4096)()))
        segments = self._query(handle, _SEGMENTS, _Segments())
        sensors = {}
        if detail:
            reading = self._query(handle, _PERFORMANCE, _Performance())
            limits = self._query(handle, _LIMITS, _Limits())
            sensors = _sensors(reading, limits)
        return name or "Graphics adapter", segments and segments.dedicated, sensors

    def read(self, detail) -> list:
        dedicated, shared = {}, {}
        if self.memory.collect():
            dedicated = _by_adapter(self.memory.values("dedicated"))
            shared = _by_adapter(self.memory.values("shared"))
        # Names and sizes change only when an adapter appears, so the collapsed
        # widget reads two counters and never opens the adapters again.
        if detail or self.adapters is None or set(dedicated) - set(self.adapters):
            self.adapters = self._survey(detail)
        busy = self._busy(detail)
        found = []
        for key, adapter in self.adapters.items():
            if adapter is None:
                continue
            name, total, sensors = adapter
            result = _gpu(name, **(sensors if detail else {}))
            result.update(_memory_values(total, dedicated.get(key), shared.get(key)))
            result["usage"] = busy.get(key)
            found.append(result)
        return found

    def _busy(self, detail) -> dict:
        if not detail:
            if self.engines:
                self.engines.close()
                self.engines = None
            return {}
        if self.engines is None:
            # A rate needs two samples.
            self.engines = _Counters(self.pdh, {"usage": r"\GPU Engine(*)\Utilization Percentage"})
            self.engines.collect()
            time.sleep(_PRIME)
        if not self.engines.collect():
            return {}
        return _busiest(self.engines.values("usage"))

    def close(self):
        self.memory.close()
        self._busy(False)


def _by_adapter(values) -> dict:
    result = {}
    for (adapter, _, _), value in values.items():
        result[adapter] = result.get(adapter, 0) + int(value)
    return result


def _busiest(values) -> dict:
    """Follow Task Manager, which shows the busiest engine of each adapter."""
    result = {}
    for (adapter, _, _), value in values.items():
        result[adapter] = min(100.0, max(result.get(adapter, 0.0), value))
    return result


def _sensors(reading, limits) -> dict:
    # Drivers without a sensor leave its field at zero.
    if not reading:
        return {}
    fan = reading.fanRpm or (0 if limits and limits.fanRpm else None)
    return {
        "temperature": reading.temperature / 10 if reading.temperature else None,
        "powerPercent": reading.power / 10 if reading.power else None,
        "fanRpm": fan,
        "memoryMhz": reading.memoryHz / 1e6 if reading.memoryHz else None,
    }


class DeviceMonitor:
    def __init__(self):
        self._lock = threading.Lock()
        self._cpu = self._windows = self._last = None
        self._closed = False

    def _processor(self):
        """Share of processor time in use since the previous reading."""
        times = psutil.cpu_times()
        # Linux counts virtual machine time twice, once as user time.
        total = sum(times) - getattr(times, "guest", 0) - getattr(times, "guest_nice", 0)
        now = total, times.idle + getattr(times, "iowait", 0)
        before, self._cpu = self._cpu, now
        if before is None or now[0] <= before[0]:
            return None
        idle = (now[1] - before[1]) / (now[0] - before[0])
        return min(100.0, max(0.0, 100 * (1 - idle)))

    def _graphics(self, detail) -> list:
        system = platform.system()
        if system == "Linux":
            return _linux(detail)
        if system == "Darwin":
            return _mac(detail)
        if os.name == "nt":
            if self._windows is None:
                self._windows = _Windows()
            return self._windows.read(detail)
        return []

    def read(self, detail: bool) -> dict:
        # A slow driver must not pile up requests. Repeat the last reading.
        if not self._lock.acquire(blocking=self._last is None):
            return self._last
        try:
            if self._closed:
                raise ValueError("Session ended.")
            if detail and self._cpu is None:
                self._processor()
                time.sleep(_PRIME)
            total, available = _memory()
            gpus = []
            with contextlib.suppress(OSError, AttributeError):
                gpus = self._graphics(detail)
            self._last = {
                "ram": {"total": total, "used": max(0, total - available)},
                "cpu": self._processor(),
                "gpus": gpus,
            }
            return self._last
        finally:
            self._lock.release()
            if self._closed:
                self._free()

    def close(self):
        # Never wait for a stalled driver here. A reading in progress sees the
        # flag once it lets go of the lock, and frees the handles itself.
        self._closed = True
        self._free()

    def _free(self):
        if not self._lock.acquire(blocking=False):
            return
        try:
            if self._windows:
                self._windows.close()
                self._windows = None
        finally:
            self._lock.release()
