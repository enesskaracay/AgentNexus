"""Run a repository's configured test executable and capture its actual result."""

from datetime import UTC, datetime
import os
from pathlib import Path
import shutil
import signal
import subprocess
from tempfile import TemporaryFile

from agentnexus.domain.models import TestRun


def execute_tests(root: Path, attempt: TestRun, timeout_seconds: float) -> TestRun:
    exit_code = None
    timed_out = False
    error = None
    with TemporaryFile() as output, TemporaryFile() as errors:
        try:
            executable = attempt.command[0]
            if os.name == "nt":
                # Windows can invoke batch files through a shell even with shell=False.
                if os.path.dirname(executable):
                    executable = str(root / executable)
                executable = shutil.which(executable) or executable
                if Path(executable).suffix.lower() in {".bat", ".cmd"}:
                    raise ValueError("Configure a native executable instead of a Windows batch file.")

            with subprocess.Popen(
                [executable, *attempt.command[1:]],
                cwd=root,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=errors,
                start_new_session=os.name != "nt",
            ) as process:
                try:
                    exit_code = process.wait(timeout=timeout_seconds)
                except subprocess.TimeoutExpired:
                    timed_out = True
                    error = "Test command exceeded the wall-clock budget."
                    _stop_process(process)
                except KeyboardInterrupt:
                    _stop_process(process)
                    raise
        except (OSError, ValueError) as exc:
            error = str(exc)

        output.seek(0)
        errors.seek(0)
        return attempt.model_copy(update={
            "finished_at": datetime.now(UTC),
            "exit_code": exit_code,
            "stdout": output.read().decode("utf-8", errors="replace"),
            "stderr": errors.read().decode("utf-8", errors="replace"),
            "timed_out": timed_out,
            "error": error,
        })


def _stop_process(process: subprocess.Popen[bytes]) -> None:
    if os.name == "nt":
        if process.poll() is None:
            taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
            try:
                subprocess.run(
                    [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
            if process.poll() is None:
                process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()
