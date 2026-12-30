"""Drive the sidebar's device widget with simulated hardware readings."""

from __future__ import annotations

import argparse
from pathlib import Path
from unittest.mock import patch

from aether.device_monitor import _gpu
from tests.desktop_case import desktop_case

GIB = 1 << 30
DETAILS = 'document.querySelector("#device-details")'
LAYOUT = """JSON.stringify(["#sidebar", "#device", "#device-hardware", "#guide"].map((id) => {
  const item = document.querySelector(id), box = item.getBoundingClientRect();
  return [id, box.top, box.bottom, item.scrollWidth, item.clientWidth];
}))"""
VRAM = 'document.querySelector("#vram-text").textContent'


def main():
    from PySide6.QtTest import QTest

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    calls = []
    state = {
        "ram": {"total": 32 * GIB, "used": int(12.4 * GIB)},
        "cpu": 18.4,
        "gpus": [
            _gpu(
                "NVIDIA GeForce RTX 4070",
                total=12 * GIB,
                used=int(7.5 * GIB),
                usage=64.0,
                temperature=61.5,
                powerPercent=72.0,
                fanRpm=1450,
                memoryMhz=10501,
            ),
            _gpu("AMD Radeon Graphics", unified=True, used=GIB // 2, usage=3),
        ],
    }
    broken = []

    def read(_monitor, detail):
        calls.append(detail)
        if broken:
            raise RuntimeError("Simulated driver failure")
        return state

    with (
        patch("aether.device_monitor.DeviceMonitor.read", read),
        desktop_case(capture_dir=args.capture) as ui,
    ):
        if ui.js('!!document.getElementById("rail")'):
            ui.click('#rail [data-screen="chat"]')
        ui.wait(VRAM + '==="7.5 of 12 GiB"')
        assert ui.js('document.querySelector("#memory").textContent') == "12.4 of 32 GiB"
        assert ui.js('document.querySelector("#vram").value') == 0.625
        assert not any(calls), "The collapsed widget asked for sensors"
        assert not ui.js(DETAILS + ".offsetWidth")
        ui.capture("device-collapsed")

        # Collapsed polling stays slow.
        before = len(calls)
        QTest.qWait(2600)
        assert len(calls) <= before + 1, calls

        ui.click("#device-toggle")
        ui.wait(DETAILS + '.innerText.includes("62 °C")')
        text = ui.js(DETAILS + ".innerText")
        for value in ("18%", "64%", "72% of limit", "1450 RPM", "10501 MHz", "512 MiB"):
            assert value in text, (value, text)
        assert text.count("Not reported") == 3, text
        assert ui.js('document.querySelector("#device-toggle").ariaExpanded') == "true"
        ui.capture("device-expanded")

        # Expanded readings follow the hardware and keep the reader's place.
        ui.js('document.querySelector("#sidebar").scrollTop=40')
        ui.js(f"getSelection().selectAllChildren({DETAILS}.querySelector('dt'))")
        state["gpus"][0]["temperature"] = 70
        ui.wait(DETAILS + '.innerText.includes("70 °C")')
        assert ui.js('document.querySelector("#sidebar").scrollTop') == 40
        assert ui.js("getSelection().toString()") == "CPU usage", "A poll cleared the selection"

        # Everything stays reachable by scrolling, in a small window.
        for width, height in ((1030, 750), (750, 585)):
            ui.window.resize(width, height)
            QTest.qWait(200)
            ui.check_size()
            ui.capture(f"device-expanded-{height}")
            assert ui.js("""{
              const side = document.querySelector("#sidebar");
              side.scrollWidth <= side.clientWidth + 1 && ["#device-hardware", "#guide"].every((id) => {
                const item = document.querySelector(id);
                item.scrollIntoView({block: "nearest"});
                const box = item.getBoundingClientRect();
                const area = side.getBoundingClientRect();
                return box.height > 20 && box.top >= area.top - 1 && box.bottom <= area.bottom + 1;
              });
            }"""), (width, height, ui.js(LAYOUT))
        ui.window.resize(1380, 900)

        # Out of sight means no polling. Coming back catches up at once.
        ui.click("#collapse")
        QTest.qWait(300)
        before = len(calls)
        QTest.qWait(2600)
        assert len(calls) == before, "Polled while hidden"
        ui.click("#expand")
        ui.wait(DETAILS + '.innerText.includes("70 °C")')
        QTest.qWait(300)
        assert len(calls) > before

        broken.append(True)
        ui.wait(VRAM + '==="Unavailable"', seconds=12)
        assert "Simulated" not in ui.js("document.body.innerText")
        assert not ui.js('document.querySelector("#vram").offsetWidth')
        broken.clear()
        state["gpus"] = [_gpu("Apple M4", unified=True, used=2 * GIB, usage=31)]
        ui.wait(VRAM + '==="Shared with RAM"')
        state["gpus"] = []
        ui.wait(VRAM + '==="Not reported"')
        assert "Graphics card" in ui.js(DETAILS + ".innerText")

        ui.click("#device-hardware")
        ui.wait('document.body.dataset.page==="library"')
        ui.wait('document.querySelector("#library .chosen")?.textContent.includes("Hardware")')
        ui.click("#device-toggle")
        ui.wait("!" + DETAILS + ".offsetWidth")
        QTest.qWait(300)
        assert calls[-1] is False
    print("Device widget checks passed.")


if __name__ == "__main__":
    main()
