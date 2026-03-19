"""Sandboxed code execution via subprocess with timeout and cleanup."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

from core.models import CodeRunResult

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 8  # seconds (Railway free tier limit)


async def run_code(
    code: str,
    timeout: int = DEFAULT_TIMEOUT,
    stdin_data: str | None = None,
    extra_env: dict[str, str] | None = None,
) -> CodeRunResult:
    """Execute Python code in a sandboxed subprocess with timeout.

    Args:
        code: Python source code to execute.
        timeout: Maximum execution time in seconds (default 10).
        stdin_data: Optional string to pass as stdin.
        extra_env: Optional extra environment variables.

    Returns:
        CodeRunResult with stdout, stderr, returncode, and timing info.
    """
    tmp_file: Path | None = None
    start_ms = int(time.time() * 1000)

    try:
        # Write code to a temp file
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".py",
            delete=False,
            encoding="utf-8",
        ) as f:
            f.write(code)
            tmp_file = Path(f.name)

        logger.debug("Running code in sandbox: %s", tmp_file)

        # Build environment
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        if extra_env:
            env.update(extra_env)

        # On Unix, apply a memory limit to sandboxed subprocesses
        preexec = None
        if sys.platform != "win32":
            import resource as _resource
            def _set_memory_limit():
                limit = 256 * 1024 * 1024  # 256 MB
                _resource.setrlimit(_resource.RLIMIT_AS, (limit, limit))
            preexec = _set_memory_limit

        # Run in subprocess using the same Python interpreter
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            str(tmp_file),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            stdin=asyncio.subprocess.PIPE if stdin_data else None,
            env=env,
            preexec_fn=preexec,
        )

        stdin_bytes = stdin_data.encode() if stdin_data else None

        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(input=stdin_bytes),
                timeout=timeout,
            )
            timed_out = False
            returncode = proc.returncode if proc.returncode is not None else -1
        except asyncio.TimeoutError:
            # Kill the process on timeout
            timed_out = True
            returncode = -1
            try:
                proc.kill()
                await proc.wait()
            except Exception:
                pass
            stdout_bytes = b""
            stderr_bytes = f"TimeoutError: Code execution exceeded {timeout}s limit".encode()

        end_ms = int(time.time() * 1000)

        stdout = stdout_bytes.decode("utf-8", errors="replace")
        stderr = stderr_bytes.decode("utf-8", errors="replace")

        result = CodeRunResult(
            stdout=stdout,
            stderr=stderr,
            returncode=returncode,
            timed_out=timed_out,
            execution_time_ms=end_ms - start_ms,
        )
        logger.debug(
            "Code run complete: rc=%d, timed_out=%s, time=%dms",
            returncode,
            timed_out,
            result.execution_time_ms,
        )
        return result

    except Exception as exc:
        end_ms = int(time.time() * 1000)
        logger.exception("Error running code in sandbox")
        return CodeRunResult(
            stdout="",
            stderr=str(exc),
            returncode=-1,
            timed_out=False,
            execution_time_ms=end_ms - start_ms,
        )
    finally:
        # Always clean up temp file
        if tmp_file and tmp_file.exists():
            try:
                tmp_file.unlink()
            except Exception:
                pass


async def run_tests(
    test_code: str,
    module_code: str,
    timeout: int = 30,
) -> CodeRunResult:
    """Run a pytest test suite against the given module code.

    Writes both files to a temp directory and runs pytest.

    Args:
        test_code: Complete pytest test file content.
        module_code: The module code to test (written as module_under_test.py).
        timeout: Maximum execution time in seconds (default 30).

    Returns:
        CodeRunResult from pytest execution.
    """
    tmp_dir: str | None = None
    start_ms = int(time.time() * 1000)

    try:
        tmp_dir = tempfile.mkdtemp(prefix="ai_debug_")
        tmp_path = Path(tmp_dir)

        # Write the module under test
        module_file = tmp_path / "module_under_test.py"
        module_file.write_text(module_code, encoding="utf-8")

        # Write the test file
        test_file = tmp_path / "test_generated.py"
        test_file.write_text(test_code, encoding="utf-8")

        # Write conftest.py to add tmp_dir to sys.path
        conftest = tmp_path / "conftest.py"
        conftest.write_text(
            f'import sys\nsys.path.insert(0, r"{tmp_dir}")\n',
            encoding="utf-8",
        )

        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUNBUFFERED"] = "1"

        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "pytest",
            str(test_file),
            "-v",
            "--tb=short",
            "--no-header",
            "--timeout=10",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=tmp_dir,
            env=env,
        )

        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(),
                timeout=timeout,
            )
            timed_out = False
            returncode = proc.returncode if proc.returncode is not None else -1
        except asyncio.TimeoutError:
            timed_out = True
            returncode = -1
            try:
                proc.kill()
                await proc.wait()
            except Exception:
                pass
            stdout_bytes = b""
            stderr_bytes = f"TimeoutError: Test execution exceeded {timeout}s".encode()

        end_ms = int(time.time() * 1000)

        return CodeRunResult(
            stdout=stdout_bytes.decode("utf-8", errors="replace"),
            stderr=stderr_bytes.decode("utf-8", errors="replace"),
            returncode=returncode,
            timed_out=timed_out,
            execution_time_ms=end_ms - start_ms,
        )

    except Exception as exc:
        end_ms = int(time.time() * 1000)
        logger.exception("Error running tests in sandbox")
        return CodeRunResult(
            stdout="",
            stderr=str(exc),
            returncode=-1,
            timed_out=False,
            execution_time_ms=end_ms - start_ms,
        )
    finally:
        # Clean up temp directory
        if tmp_dir:
            import shutil

            try:
                shutil.rmtree(tmp_dir, ignore_errors=True)
            except Exception:
                pass


def parse_pytest_output(output: str, fix_id: str) -> tuple[int, int, list[str]]:
    """Parse pytest stdout to extract pass/fail counts and errors.

    Returns:
        Tuple of (passed_count, failed_count, error_messages).
    """
    import re

    passed = 0
    failed = 0
    errors: list[str] = []

    lines = output.splitlines()

    # Look for the pytest summary line: "N passed, M failed in Xs"
    # Scan all lines, pick the one that looks like a summary (has " in " and digits)
    summary_pattern = re.compile(
        r"(\d+)\s+passed|(\d+)\s+failed|(\d+)\s+error",
        re.IGNORECASE,
    )
    for line in reversed(lines):
        # The summary line typically contains " in " (timing info) or ends with "==="
        if re.search(r"\d+\s+(passed|failed|error)", line, re.IGNORECASE):
            for m in summary_pattern.finditer(line):
                full = m.group(0).lower()
                count = int(re.search(r"\d+", full).group())
                if "passed" in full:
                    passed = count
                elif "failed" in full or "error" in full:
                    failed += count
            if passed > 0 or failed > 0:
                break

    # Extract FAILED lines for error details
    for line in lines:
        if line.startswith("FAILED") or "AssertionError" in line:
            errors.append(line.strip())

    return passed, failed, errors[:10]  # Cap at 10 error messages
