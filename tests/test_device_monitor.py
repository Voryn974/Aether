"""Check device readings against simulated drivers, and the real system where present."""

import ctypes
import os
import plistlib
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from aether import device_monitor as d

GIB = 1 << 30


@unittest.skipIf(os.name == "nt", "Windows folder names cannot hold PCI addresses")
class LinuxTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def card(self, address, vendor, **files):
        device = self.root / address
        for name, text in {"class": "0x030000", "vendor": vendor, **files}.items():
            path = device / name.replace("__", "/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{text}\n")

    def read(self, detail=True, nvml=None):
        def missing():
            raise OSError("No driver")

        return d._linux(detail, self.root, nvml or missing)

    def test_amd(self):
        self.card(
            "0000:03:00.0",
            "0x1002",
            mem_info_vram_total=16 * GIB,
            mem_info_vram_used=5 * GIB,
            mem_info_gtt_used=GIB,
            gpu_busy_percent=73,
            hwmon__hwmon4__temp1_input=61000,
            hwmon__hwmon4__power1_average=182_000_000,
            hwmon__hwmon4__fan1_input=0,
            hwmon__hwmon4__freq1_input=2_400_000_000,
        )
        (card,) = self.read()
        self.assertEqual((card["total"], card["used"]), (16 * GIB, 5 * GIB))
        self.assertEqual((card["usage"], card["temperature"], card["watts"]), (73, 61, 182))
        self.assertEqual((card["fanRpm"], card["coreMhz"]), (0, 2400))
        (card,) = self.read(detail=False)
        self.assertEqual(card["used"], 5 * GIB)
        self.assertIsNone(card["temperature"])

    def test_shared_and_silent_graphics(self):
        self.card(
            "0000:05:00.0",
            "0x1002",
            mem_info_vram_total=GIB // 2,
            mem_info_vram_used=GIB // 4,
            mem_info_gtt_used=GIB,
        )
        self.card("0000:00:02.0", "0x8086")
        self.card("0000:07:00.0", "0x1234")
        self.card("0000:01:00.0", "0x1002", **{"class": "0x020000"})
        intel, amd, other = self.read()
        self.assertTrue(intel["unified"] and amd["unified"])
        self.assertIsNone(amd["total"])
        self.assertEqual(amd["used"], GIB + GIB // 4)
        self.assertFalse(other["unified"])
        self.assertIsNone(other["used"])

    def test_sleeping_card_is_left_alone(self):
        self.card(
            "0000:01:00.0",
            "0x10de",
            power__runtime_status="suspended",
            mem_info_vram_total=8 * GIB,
        )

        def forbidden():
            raise AssertionError("The driver was opened")

        (card,) = self.read(nvml=forbidden)
        self.assertTrue(card["asleep"])
        self.assertIsNone(card["total"])

    def test_nvidia(self):
        class Library:
            closed = 0

            def nvmlInit_v2(self):
                return 0

            def nvmlShutdown(self):
                self.closed += 1

            def nvmlDeviceGetHandleByPciBusId_v2(self, address, device):
                assert address == b"0000:01:00.0"
                device._obj.value = 1
                return 0

            def nvmlDeviceGetName(self, device, buffer, size):
                buffer.value = b"Example RTX"
                return 0

            def nvmlDeviceGetMemoryInfo(self, device, result):
                result._obj.total, result._obj.used = 12 * GIB, 3 * GIB
                return 0

            def nvmlDeviceGetUtilizationRates(self, device, result):
                result._obj.gpu = 44
                return 0

            def nvmlDeviceGetTemperature(self, device, sensor, result):
                result._obj.value = 58
                return 0

            def nvmlDeviceGetPowerUsage(self, device, result):
                result._obj.value = 95500
                return 0

            def nvmlDeviceGetFanSpeed(self, device, result):
                return 3  # Not supported, as on laptops

        library = Library()
        self.card("0000:01:00.0", "0x10de")
        with patch.object(d.ctypes, "CDLL", return_value=library):
            (card,) = self.read(nvml=d._Nvml)
        self.assertEqual(card["name"], "Example RTX")
        self.assertEqual((card["total"], card["used"]), (12 * GIB, 3 * GIB))
        self.assertEqual((card["usage"], card["temperature"], card["watts"]), (44, 58, 95.5))
        self.assertIsNone(card["fanPercent"])
        self.assertIsNone(card["coreMhz"])  # Missing from this driver
        self.assertEqual(library.closed, 1)
        (card,) = self.read()
        self.assertEqual((card["name"], card["total"]), ("NVIDIA graphics", None))

    def test_one_failing_nvidia_card(self):
        class Driver:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def at(self, address):
                return address

            def read(self, handle, detail):
                if handle == "0000:02:00.0":
                    raise OSError("Lost")
                return d._gpu("RTX " + handle[5:7])

        for bus in ("01", "02", "03"):
            self.card(f"0000:{bus}:00.0", "0x10de")
        names = [card["name"] for card in self.read(nvml=Driver)]
        self.assertEqual(names, ["RTX 01", "NVIDIA graphics", "RTX 03"])


class MacTests(unittest.TestCase):
    def read(self, *rows, machine="arm64"):
        text = plistlib.dumps(list(rows)).decode()
        with patch.object(d.platform, "machine", return_value=machine):
            return d._mac(True, lambda *_: text)

    def test_apple_silicon(self):
        stats = {"Device Utilization %": 31, "In use system memory": 2 * GIB}
        (card,) = self.read({"model": "Apple M4", "PerformanceStatistics": stats})
        self.assertTrue(card["unified"])
        self.assertEqual((card["name"], card["usage"], card["used"]), ("Apple M4", 31, 2 * GIB))
        self.assertIsNone(card["temperature"])
        self.assertIsNone(card["total"])

    def test_dedicated_card(self):
        stats = {
            "vramUsedBytes": GIB,
            "vramFreeBytes": 7 * GIB,
            "Temperature(C)": 64,
            "Total Power(W)": 80,
        }
        (card,) = self.read({"PerformanceStatistics": stats, "model": b"AMD\0"}, machine="x86_64")
        self.assertEqual((card["name"], card["total"], card["used"]), ("AMD", 8 * GIB, GIB))
        self.assertEqual((card["temperature"], card["watts"]), (64, 80))

    def test_unexpected_output(self):
        self.assertEqual(d._mac(True, lambda *_: ""), [])
        self.assertEqual(d._mac(True, lambda *_: "not a list"), [])
        self.assertEqual(self.read("text"), [])


class WindowsTests(unittest.TestCase):
    def test_layouts(self):
        # From d3dkmthk.h and pdh.h on 64-bit Windows.
        for layout, size in (
            (d._Adapter, 20),
            (d._Adapters, 16),
            (d._Query, 24),
            (d._Segments, 24),
            (d._Registry, 2080),
            (d._Performance, 64),
            (d._Limits, 40),
            (d._Value, 24),
        ):
            self.assertEqual(ctypes.sizeof(layout), size, layout.__name__)

    def test_counters(self):
        row = "pid_{}_luid_0x00000000_0x0000C3D4_phys_0_eng_{}_engtype_{}"
        engines = d._totals(
            [
                (row.format(10, 0, "3D"), 20.5),
                (row.format(11, 0, "3D"), 30.0),
                (row.format(11, 4, "Copy"), 41.0),
                ("luid_0x00000000_0x0000AAAA_phys_0_eng_1", 130.0),
                ("unknown", 99.0),
            ]
        )
        self.assertEqual(d._busiest(engines), {(0, 0xC3D4): 50.5, (0, 0xAAAA): 100.0})
        memory = d._totals([("luid_0x00000001_0x0000C3D4_phys_0", 5.0), (None, 1.0)])
        self.assertEqual(d._by_adapter(memory), {(1, 0xC3D4): 5})

    def test_sensors(self):
        reading = d._Performance(temperature=615, power=423, fanRpm=0, memoryHz=10_000_000)
        values = d._sensors(reading, d._Limits(fanRpm=3000))
        self.assertEqual(values["temperature"], 61.5)
        self.assertEqual((values["powerPercent"], values["fanRpm"]), (42.3, 0))
        self.assertEqual(values["memoryMhz"], 10)
        self.assertTrue(all(v is None for v in d._sensors(d._Performance(), None).values()))
        self.assertEqual(d._sensors(None, None), {})


@unittest.skipUnless(os.name == "nt", "Requires the Windows graphics interfaces")
class NativeWindowsTests(unittest.TestCase):
    def test_adapter_calls(self):
        # Hosted runners have no graphics card. Windows still lists its software
        # adapters there, which proves the calls and layouts without a driver.
        source = d._Windows()
        self.addCleanup(source.close)
        with patch.multiple(d, _RENDER=0xFFFFFFFF, _SOFTWARE=0, _INDIRECT=0, _COMPUTE_ONLY=0):
            found = source._survey(True)
        print("\nAdapters:", found, file=sys.stderr)
        print("Counters:", source.memory.collect(), len(source.memory.counters), file=sys.stderr)
        for name in ("dedicated", "shared"):
            print(name, source.memory.values(name), file=sys.stderr)
        source._busy(True)
        print("Engines:", len(source.engines.values("usage")), file=sys.stderr)
        self.assertTrue(found)
        for name, _, _ in found.values():
            self.assertNotEqual(name, "Graphics adapter")


class MonitorTests(unittest.TestCase):
    def test_this_system(self):
        # Runs against the real operating system interfaces, whatever they offer.
        monitor = d.DeviceMonitor()
        self.addCleanup(monitor.close)
        for detail in (False, True, True, False):
            monitor._graphics(detail)  # Raises what read() would tolerate
            reading = monitor.read(detail)
            self.assertGreater(reading["ram"]["total"], 0)
            self.assertLessEqual(reading["ram"]["used"], reading["ram"]["total"])
            for card in reading["gpus"]:
                self.assertTrue(card["name"])
                if card["total"] and card["used"] is not None:
                    self.assertLessEqual(card["used"], card["total"])
                if card["usage"] is not None:
                    self.assertTrue(0 <= card["usage"] <= 100)
        print(f"\n{sys.platform}: {reading}", file=sys.stderr)

    def test_broken_driver_keeps_memory(self):
        monitor = d.DeviceMonitor()
        with patch.object(monitor, "_graphics", side_effect=OSError("Broken")):
            reading = monitor.read(True)
        self.assertEqual(reading["gpus"], [])
        self.assertIsNotNone(reading["cpu"])

    def test_stalled_driver_does_not_block_closing(self):
        monitor, entered, release = d.DeviceMonitor(), threading.Event(), threading.Event()
        monitor._windows = handles = Mock()

        def stalled(_):
            entered.set()
            release.wait(10)
            return []

        with patch.object(monitor, "_graphics", stalled):
            worker = threading.Thread(target=monitor.read, args=(False,))
            worker.start()
            self.assertTrue(entered.wait(5))
            start = time.monotonic()
            monitor.close()
            self.assertLess(time.monotonic() - start, 1)
            handles.close.assert_not_called()  # Still in use
            release.set()
            worker.join()
        handles.close.assert_called_once()

    def test_slow_driver_does_not_queue(self):
        monitor, entered, release = d.DeviceMonitor(), threading.Event(), threading.Event()
        first = monitor.read(False)

        def slow(_):
            entered.set()
            release.wait(10)
            return []

        with patch.object(monitor, "_graphics", slow):
            worker = threading.Thread(target=monitor.read, args=(False,))
            worker.start()
            self.assertTrue(entered.wait(5))
            self.assertIs(monitor.read(False), first)
            release.set()
            worker.join()
        monitor.close()
        with self.assertRaises(ValueError):
            monitor.read(False)


if __name__ == "__main__":
    unittest.main()
