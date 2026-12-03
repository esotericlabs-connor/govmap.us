"""Run the legacy deploy refresh with an in-container deadline."""

from __future__ import annotations

import argparse
import math
import re
import signal
import subprocess
import sys
from types import FrameType

_DURATION = re.compile(
    r"(?P<number>(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)(?P<unit>[smhd]?)"
)
_SECONDS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_duration(value: str) -> float:
    match = _DURATION.fullmatch(value)
    if match is None:
        raise argparse.ArgumentTypeError("expected a duration such as 30s, 15m, 1h or 1d")
    seconds = float(match.group("number")) * _SECONDS[match.group("unit")]
    if not math.isfinite(seconds):
        raise argparse.ArgumentTypeError("duration must be finite")
    return seconds


def run_refresh(seconds: float) -> int:
    process = subprocess.Popen([sys.executable, "-m", "app.pipelines.refresh"])

    def forward_signal(signum: int, _frame: FrameType | None) -> None:
        process.send_signal(signum)

    previous = {sig: signal.signal(sig, forward_signal) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        try:
            status = process.wait(timeout=seconds or None)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            return 124
        return 128 - status if status < 0 else status
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timeout", type=parse_duration)
    return run_refresh(parser.parse_args().timeout)


if __name__ == "__main__":
    raise SystemExit(main())
