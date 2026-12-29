"""Run this edition's offline desktop tests in separate application processes."""

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def exercise(name: str, headless: bool) -> bool:
    start = time.monotonic()
    env = os.environ.copy()
    if headless:
        env.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
    result = subprocess.run(
        [sys.executable, "-m", f"tests.{name}"],
        cwd=HERE.parent,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    passed = result.returncode == 0
    duration = time.monotonic() - start
    print(f"{'PASS' if passed else 'FAIL'} {name} ({duration:.1f}s)", flush=True)
    if not passed:
        print(result.stdout.decode("utf-8", errors="replace"), flush=True)
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offscreen", action="store_true", help="Use the Qt offscreen renderer")
    parser.add_argument(
        "--jobs", choices=(1, 2), type=int, default=1, help="Concurrent Qt desktops"
    )
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without Python optimization so assertions are enabled.")
    suites = sorted(file.stem for file in HERE.glob("*_smoke.py"))
    if not suites:
        parser.error("No desktop test modules were found.")
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(lambda name: exercise(name, args.offscreen), suites))
    print(f"{sum(results)} of {len(results)} desktop tests passed.")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
