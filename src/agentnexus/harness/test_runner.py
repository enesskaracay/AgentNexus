"""Run a repository's configured test executable and capture its actual result."""

from datetime import UTC, datetime
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryFile

from agentnexus.domain.models import TestRun
from agentnexus.harness.process import platform_environment, stop_process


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
                stdout=subprocess.DEVNULL if attempt.private_output else output,
                stderr=subprocess.DEVNULL if attempt.private_output else errors,
                env=platform_environment() if attempt.private_output else None,
                start_new_session=os.name != "nt",
            ) as process:
                try:
                    exit_code = process.wait(timeout=timeout_seconds)
                except subprocess.TimeoutExpired:
                    timed_out = True
                    error = "Test command exceeded the wall-clock budget."
                    stop_process(process)
                except KeyboardInterrupt:
                    stop_process(process)
                    raise
        except (OSError, ValueError) as exc:
            error = "Could not start the configured test command." if attempt.private_output else str(exc)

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
