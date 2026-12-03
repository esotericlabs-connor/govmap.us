import argparse
import signal
import subprocess
import sys
from unittest.mock import ANY, Mock, call

import pytest

from app import deploy_refresh, startup


def test_api_migrates_before_replacing_the_startup_process(monkeypatch: pytest.MonkeyPatch) -> None:
    operations = Mock()
    monkeypatch.setattr(startup.command, "upgrade", operations.upgrade)
    monkeypatch.setattr(startup.os, "execv", operations.execv)

    startup.main()

    assert operations.mock_calls == [
        call.upgrade(ANY, "head"),
        call.execv(
            sys.executable,
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "0.0.0.0",
                "--port",
                "8000",
                "--no-proxy-headers",
            ],
        ),
    ]
    assert operations.upgrade.call_args.args[0].config_file_name == "alembic.ini"


def test_failed_migration_never_starts_the_api(monkeypatch: pytest.MonkeyPatch) -> None:
    upgrade = Mock(side_effect=RuntimeError("migration failed"))
    execute = Mock()
    monkeypatch.setattr(startup.command, "upgrade", upgrade)
    monkeypatch.setattr(startup.os, "execv", execute)

    with pytest.raises(RuntimeError, match="migration failed"):
        startup.main()
    execute.assert_not_called()


@pytest.mark.parametrize(
    ("duration", "seconds"), [("15m", 900), ("1.5h", 5400), (".5", 0.5), ("0", 0)]
)
def test_deploy_refresh_accepts_timeout_durations(duration: str, seconds: float) -> None:
    assert deploy_refresh.parse_duration(duration) == seconds


@pytest.mark.parametrize("duration", ["-1m", "30ms", "inf", "1e9999", ""])
def test_deploy_refresh_rejects_invalid_durations(duration: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError):
        deploy_refresh.parse_duration(duration)


@pytest.mark.parametrize(
    ("status", "expected"), [(0, 0), (7, 7), (-signal.SIGTERM, 128 + signal.SIGTERM)]
)
def test_deploy_refresh_preserves_the_child_exit_status(
    monkeypatch: pytest.MonkeyPatch, status: int, expected: int
) -> None:
    process = Mock()
    process.wait.return_value = status
    popen = Mock(return_value=process)
    monkeypatch.setattr(deploy_refresh.subprocess, "Popen", popen)

    assert deploy_refresh.run_refresh(0) == expected
    popen.assert_called_once_with([sys.executable, "-m", "app.pipelines.refresh"])
    process.wait.assert_called_once_with(timeout=None)


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_deploy_refresh_forwards_signals_and_restores_handlers(
    monkeypatch: pytest.MonkeyPatch, signum: signal.Signals
) -> None:
    process = Mock()
    register = Mock(return_value=signal.SIG_DFL)
    monkeypatch.setattr(deploy_refresh.subprocess, "Popen", Mock(return_value=process))
    monkeypatch.setattr(deploy_refresh.signal, "signal", register)

    def finish(*, timeout: float | None) -> int:
        assert timeout == 5
        handler = next(entry.args[1] for entry in register.call_args_list if entry.args[0] == signum)
        handler(signum, None)
        return -signum

    process.wait.side_effect = finish

    assert deploy_refresh.run_refresh(5) == 128 + signum
    process.send_signal.assert_called_once_with(signum)
    assert register.call_args_list[-2:] == [
        call(signal.SIGINT, signal.SIG_DFL),
        call(signal.SIGTERM, signal.SIG_DFL),
    ]


def test_deploy_refresh_enforces_a_real_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    real_popen = subprocess.Popen
    children: list[subprocess.Popen[bytes]] = []

    def start_child(_args: list[str]) -> subprocess.Popen[bytes]:
        child = real_popen([sys.executable, "-c", "import time; time.sleep(10)"])
        children.append(child)
        return child

    monkeypatch.setattr(deploy_refresh.subprocess, "Popen", start_child)

    assert deploy_refresh.run_refresh(0.1) == 124
    assert len(children) == 1
    assert children[0].poll() is not None


@pytest.mark.parametrize("needs_kill", [False, True])
def test_deploy_refresh_stops_a_timed_out_child(
    monkeypatch: pytest.MonkeyPatch, needs_kill: bool
) -> None:
    process = Mock()
    timeout = subprocess.TimeoutExpired("refresh", 1)
    process.wait.side_effect = [timeout, timeout, -signal.SIGKILL] if needs_kill else [timeout, 0]
    monkeypatch.setattr(deploy_refresh.subprocess, "Popen", Mock(return_value=process))

    assert deploy_refresh.run_refresh(1) == 124
    process.terminate.assert_called_once_with()
    if needs_kill:
        process.kill.assert_called_once_with()
        assert process.wait.call_args_list == [call(timeout=1), call(timeout=30), call()]
    else:
        process.kill.assert_not_called()
        assert process.wait.call_args_list == [call(timeout=1), call(timeout=30)]
