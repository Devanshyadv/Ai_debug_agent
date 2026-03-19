"""Pytest suite for the AI Debug Agent system components."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.code_runner import parse_pytest_output, run_code, run_tests
from core.models import (
    AgentState,
    BugReport,
    BugType,
    DebugSession,
    FixApproach,
    FixCandidate,
    Severity,
    TestResult,
    TestSuite,
)


# ─────────────────────────────────────────────────────────────────────────────
# Code Runner Tests
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_run_code_simple_success():
    """run_code should return rc=0 for valid code."""
    result = await run_code('print("hello")')
    assert result.returncode == 0
    assert "hello" in result.stdout
    assert result.timed_out is False


@pytest.mark.asyncio
async def test_run_code_captures_stderr():
    """run_code should capture stderr from exceptions."""
    result = await run_code("raise ValueError('test error')")
    assert result.returncode != 0
    assert "ValueError" in result.stderr
    assert "test error" in result.stderr


@pytest.mark.asyncio
async def test_run_code_timeout():
    """run_code should terminate and set timed_out=True on timeout."""
    result = await run_code("while True: pass", timeout=2)
    assert result.timed_out is True
    assert result.returncode == -1


@pytest.mark.asyncio
async def test_run_code_captures_stdout():
    """run_code should capture stdout output."""
    result = await run_code("for i in range(5): print(i)")
    assert result.returncode == 0
    assert "0" in result.stdout
    assert "4" in result.stdout


@pytest.mark.asyncio
async def test_run_code_syntax_error():
    """run_code should capture syntax errors in stderr."""
    result = await run_code("def foo(:\n    pass")
    assert result.returncode != 0
    assert "SyntaxError" in result.stderr or result.returncode != 0


@pytest.mark.asyncio
async def test_run_code_empty_code():
    """run_code on empty code should succeed (no-op)."""
    result = await run_code("")
    assert result.returncode == 0


@pytest.mark.asyncio
async def test_run_code_timing():
    """run_code should report execution time."""
    result = await run_code('import time; time.sleep(0.1); print("done")')
    assert result.execution_time_ms >= 100
    assert result.execution_time_ms < 5000


# ─────────────────────────────────────────────────────────────────────────────
# Parse Pytest Output Tests
# ─────────────────────────────────────────────────────────────────────────────


def test_parse_pytest_output_all_passed():
    output = "3 passed in 0.12s"
    passed, failed, errors = parse_pytest_output(output, "fix_1")
    assert passed == 3
    assert failed == 0
    assert errors == []


def test_parse_pytest_output_mixed():
    output = "2 passed, 1 failed in 0.5s\nFAILED test_foo.py::test_bar"
    passed, failed, errors = parse_pytest_output(output, "fix_1")
    assert passed == 2
    assert failed == 1


def test_parse_pytest_output_all_failed():
    output = "0 passed, 5 failed in 1.0s"
    passed, failed, errors = parse_pytest_output(output, "fix_1")
    assert passed == 0
    assert failed == 5


def test_parse_pytest_output_empty():
    passed, failed, errors = parse_pytest_output("", "fix_1")
    assert passed == 0
    assert failed == 0


# ─────────────────────────────────────────────────────────────────────────────
# Model Tests
# ─────────────────────────────────────────────────────────────────────────────


def test_debug_session_defaults():
    """DebugSession should have correct defaults."""
    session = DebugSession(original_code="x = 1")
    assert session.state == AgentState.IDLE
    assert session.fix_candidates == []
    assert session.test_results == []
    assert session.session_id != ""
    assert session.bug_report is None


def test_bug_report_creation():
    """BugReport should validate fields correctly."""
    br = BugReport(
        bug_type=BugType.OFF_BY_ONE,
        severity=Severity.HIGH,
        confidence=0.85,
        affected_lines=[10, 11],
        root_cause="Loop condition uses < instead of <=",
        error_trace="IndexError at line 10",
        variables_at_fault=["left", "right"],
        explanation="The binary search misses the last element",
    )
    assert br.bug_type == BugType.OFF_BY_ONE
    assert br.severity == Severity.HIGH
    assert br.confidence == 0.85
    assert 10 in br.affected_lines


def test_fix_candidate_defaults():
    """FixCandidate should generate a unique fix_id by default."""
    c1 = FixCandidate(
        approach=FixApproach.MINIMAL_PATCH,
        fixed_code="x = 1",
        explanation="Fixed",
        confidence_score=0.9,
        invasiveness_score=0.1,
    )
    c2 = FixCandidate(
        approach=FixApproach.MINIMAL_PATCH,
        fixed_code="x = 1",
        explanation="Fixed",
        confidence_score=0.9,
        invasiveness_score=0.1,
    )
    assert c1.fix_id != c2.fix_id


def test_confidence_bounds():
    """Confidence score must be between 0 and 1."""
    with pytest.raises(Exception):
        BugReport(
            bug_type=BugType.LOGIC_ERROR,
            severity=Severity.LOW,
            confidence=1.5,  # Invalid
            root_cause="x",
            explanation="y",
        )


def test_test_result_model():
    """TestResult should be correctly serializable."""
    result = TestResult(
        fix_id="abc-123",
        passed=5,
        failed=2,
        errors=["test_foo failed"],
        coverage_pct=75.0,
        all_passed=False,
        execution_time_ms=1200,
    )
    data = result.model_dump()
    assert data["fix_id"] == "abc-123"
    assert data["passed"] == 5
    assert data["all_passed"] is False


def test_debug_session_serialization():
    """DebugSession should round-trip through JSON."""
    import json

    session = DebugSession(
        original_code="print('hello')",
        filename="test.py",
    )
    json_str = session.model_dump_json()
    data = json.loads(json_str)
    restored = DebugSession(**data)
    assert restored.session_id == session.session_id
    assert restored.original_code == session.original_code


# ─────────────────────────────────────────────────────────────────────────────
# Run Tests Tests (integration)
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_run_tests_simple_pass():
    """run_tests should execute a simple passing test suite."""
    module_code = "def add(a, b): return a + b"
    test_code = """
import pytest

def add(a, b): return a + b

def test_add_basic():
    assert add(1, 2) == 3

def test_add_zeros():
    assert add(0, 0) == 0
"""
    result = await run_tests(test_code, module_code, timeout=15)
    assert result.returncode == 0 or "passed" in result.stdout.lower()


@pytest.mark.asyncio
async def test_run_tests_failing():
    """run_tests should report failures."""
    module_code = "def add(a, b): return a - b  # Bug!"
    test_code = """
def add(a, b): return a - b  # Bug!

def test_add():
    assert add(1, 2) == 3  # Will fail
"""
    result = await run_tests(test_code, module_code, timeout=15)
    # Should have non-zero exit code
    assert result.returncode != 0 or "failed" in result.stdout.lower()
