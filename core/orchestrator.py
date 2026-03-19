"""Orchestrator — manages the multi-agent pipeline with a state machine."""

from __future__ import annotations

import asyncio
import gc
import logging
from datetime import datetime
from pathlib import Path
from typing import Callable

import anthropic

from agents.debug_agent import run_debug_agent
from agents.fix_agent import run_fix_agent
from agents.test_agent import run_test_agent
from core.models import AgentLogEntry, AgentState, DebugSession, FixCandidate

logger = logging.getLogger(__name__)

MAX_RETRIES = 2
StateCallback = Callable[[AgentState, str], None]


class Orchestrator:
    """Manages the full debug → fix → test pipeline."""

    def __init__(
        self,
        on_state_change: StateCallback | None = None,
        on_log: Callable[[AgentLogEntry], None] | None = None,
    ) -> None:
        self.on_state_change = on_state_change
        self.on_log = on_log
        self._client = anthropic.AsyncAnthropic(max_retries=3)

    def _set_state(self, session: DebugSession, state: AgentState, msg: str = "") -> None:
        session.state = state
        if self.on_state_change:
            self.on_state_change(state, msg)
        logger.info("State → %s  %s", state.value, msg)

    def _log(self, session: DebugSession, agent: str, step: str, content: str) -> None:
        entry = AgentLogEntry(agent=agent, step=step, content=content)
        session.agent_log.append(entry)
        if self.on_log:
            self.on_log(entry)
        logger.debug("[%s] %s: %s", agent, step, content[:200])

    async def run(
        self,
        code: str,
        filename: str = "code.py",
        session: DebugSession | None = None,
    ) -> DebugSession:
        """Run the full multi-agent debug pipeline.

        State machine: IDLE → RUNNING_CODE → DEBUGGING → FIXING → TESTING → COMPLETE/FAILED
        """
        if session is None:
            session = DebugSession(original_code=code, filename=filename)

        self._set_state(session, AgentState.IDLE, f"Starting session {session.session_id[:8]}")

        try:
            await self._phase_run_code(session)
            gc.collect()
            await self._phase_debug(session)
            gc.collect()
            await self._phase_fix(session)
            gc.collect()
            await self._phase_test(session)
            gc.collect()

            # Mark complete
            self._set_state(session, AgentState.COMPLETE, "All phases complete")
            session.completed_at = datetime.utcnow().isoformat()

        except Exception as exc:
            logger.exception("Pipeline failed in state %s", session.state)
            self._set_state(session, AgentState.FAILED, str(exc))
            session.error = str(exc)
            session.completed_at = datetime.utcnow().isoformat()

        return session

    # ──────────────────────────────────────────────────────────────────────────
    # Pipeline phases
    # ──────────────────────────────────────────────────────────────────────────

    async def _phase_run_code(self, session: DebugSession) -> None:
        self._set_state(session, AgentState.RUNNING_CODE, "Executing buggy code in sandbox")
        self._log(session, "CodeRunner", "execute", f"Running {session.filename}")

        from core.code_runner import run_code

        run_result = await run_code(session.original_code, timeout=8)
        session.run_result = run_result

        status = f"rc={run_result.returncode}, timeout={run_result.timed_out}"
        self._log(session, "CodeRunner", "result", status)
        if run_result.stderr:
            self._log(session, "CodeRunner", "stderr", run_result.stderr[:500])

    async def _phase_debug(self, session: DebugSession) -> None:
        self._set_state(session, AgentState.DEBUGGING, "Running Debug Agent")
        self._log(session, "DebugAgent", "start", "Analyzing code for bugs")

        bug_report, _ = await run_debug_agent(
            code=session.original_code,
            filename=session.filename,
            client=self._client,
        )
        session.bug_report = bug_report

        self._log(
            session,
            "DebugAgent",
            "complete",
            f"Bug: {bug_report.bug_type.value} | Severity: {bug_report.severity.value} | "
            f"Confidence: {bug_report.confidence:.0%} | Lines: {bug_report.affected_lines}",
        )

    async def _phase_fix(self, session: DebugSession, retry_context: str = "") -> None:
        if session.bug_report is None:
            raise RuntimeError("Cannot fix: no bug report available")

        self._set_state(session, AgentState.FIXING, f"Running Fix Agent (attempt {session.retry_count + 1})")
        self._log(session, "FixAgent", "start", f"Generating fix candidates for {session.bug_report.bug_type.value}")

        prompt_extras = ""
        if retry_context:
            prompt_extras = f"\n\nPrevious fix attempt FAILED with these test results:\n{retry_context}"

        # Temporarily patch bug report explanation for retry context
        original_explanation = session.bug_report.explanation
        if retry_context:
            session.bug_report = session.bug_report.model_copy(
                update={"explanation": original_explanation + prompt_extras}
            )

        candidates = await run_fix_agent(
            original_code=session.original_code,
            bug_report=session.bug_report,
            client=self._client,
        )

        # Restore
        if retry_context:
            session.bug_report = session.bug_report.model_copy(
                update={"explanation": original_explanation}
            )

        session.fix_candidates = candidates
        self._log(
            session,
            "FixAgent",
            "complete",
            f"Generated {len(candidates)} fix candidates: "
            + ", ".join(f"{c.approach.value}({c.confidence_score:.0%})" for c in candidates),
        )

    async def _phase_test(self, session: DebugSession) -> None:
        if not session.fix_candidates:
            raise RuntimeError("Cannot test: no fix candidates available")
        if session.bug_report is None:
            raise RuntimeError("Cannot test: no bug report available")

        self._set_state(session, AgentState.TESTING, "Running Test Agent")
        self._log(
            session,
            "TestAgent",
            "start",
            f"Testing {len(session.fix_candidates)} fix candidates",
        )

        test_suite, test_results, best_fix = await run_test_agent(
            original_code=session.original_code,
            bug_report=session.bug_report,
            fix_candidates=session.fix_candidates,
            client=self._client,
        )

        session.test_suite = test_suite
        session.test_results = test_results
        session.best_fix = best_fix

        self._log(
            session,
            "TestAgent",
            "test_suite",
            f"Generated {test_suite.total_count} tests",
        )

        for result in test_results:
            fix = next(
                (c for c in session.fix_candidates if c.fix_id == result.fix_id),
                None,
            )
            approach = fix.approach.value if fix else "unknown"
            self._log(
                session,
                "TestAgent",
                f"result_{approach}",
                f"passed={result.passed}, failed={result.failed}, all_passed={result.all_passed}",
            )

        # Check if any fix passed all tests
        all_passed = any(r.all_passed for r in test_results)

        if not all_passed and session.retry_count < MAX_RETRIES:
            session.retry_count += 1
            self._log(
                session,
                "Orchestrator",
                "retry",
                f"No fix passed all tests. Retrying fix generation (attempt {session.retry_count})",
            )

            # Build retry context from test failures
            retry_context = self._build_retry_context(session)
            await self._phase_fix(session, retry_context=retry_context)
            # Re-test with new candidates
            await self._phase_test_inner(session)
        else:
            if all_passed:
                self._log(
                    session,
                    "TestAgent",
                    "complete",
                    f"Best fix: {best_fix.approach.value if best_fix else 'none'} — all tests PASSED",
                )
            else:
                self._log(
                    session,
                    "TestAgent",
                    "complete",
                    "Max retries reached. Using best available fix.",
                )

    async def _phase_test_inner(self, session: DebugSession) -> None:
        """Re-run tests after a fix retry (without generating new test suite)."""
        if not session.test_suite or not session.fix_candidates:
            return

        from core.code_runner import parse_pytest_output, run_tests
        from agents.test_agent import _inject_code_into_tests

        test_results: list = []
        for candidate in session.fix_candidates:
            test_content = _inject_code_into_tests(
                session.test_suite.test_file_content,
                candidate.fixed_code,
            )
            run_result = await run_tests(
                test_code=test_content,
                module_code=candidate.fixed_code,
                timeout=30,
            )
            passed, failed, errors = parse_pytest_output(
                run_result.stdout + run_result.stderr,
                candidate.fix_id,
            )
            from core.models import TestResult
            test_results.append(
                TestResult(
                    fix_id=candidate.fix_id,
                    passed=passed,
                    failed=failed,
                    errors=errors,
                    all_passed=(failed == 0 and run_result.returncode == 0),
                    execution_time_ms=run_result.execution_time_ms,
                    raw_output=(run_result.stdout + run_result.stderr)[:3000],
                )
            )

        session.test_results = test_results

        # Re-select best fix
        from agents.test_agent import _select_best_fix
        session.best_fix = _select_best_fix(test_results, session.fix_candidates, {})

    def _build_retry_context(self, session: DebugSession) -> str:
        """Build a context string for the fix retry prompt."""
        lines = []
        for result in session.test_results:
            fix = next(
                (c for c in session.fix_candidates if c.fix_id == result.fix_id),
                None,
            )
            approach = fix.approach.value if fix else "unknown"
            lines.append(
                f"- {approach}: {result.passed} passed, {result.failed} failed"
            )
            if result.errors:
                lines.append("  Errors: " + "; ".join(result.errors[:3]))
        return "\n".join(lines)


async def run_pipeline(
    code: str,
    filename: str = "code.py",
    on_state_change: StateCallback | None = None,
    on_log: Callable[[AgentLogEntry], None] | None = None,
) -> DebugSession:
    """Convenience function to run the full pipeline."""
    orchestrator = Orchestrator(
        on_state_change=on_state_change,
        on_log=on_log,
    )
    return await orchestrator.run(code=code, filename=filename)


async def save_report(session: DebugSession, reports_dir: Path = Path("reports")) -> tuple[Path, Path]:
    """Save the debug session as JSON and Markdown reports."""
    import json

    reports_dir.mkdir(parents=True, exist_ok=True)

    json_path = reports_dir / f"{session.session_id}.json"
    md_path = reports_dir / f"{session.session_id}.md"

    # JSON report
    json_path.write_text(
        session.model_dump_json(indent=2),
        encoding="utf-8",
    )

    # Markdown report
    md_path.write_text(
        _build_markdown_report(session),
        encoding="utf-8",
    )

    return json_path, md_path


def _build_markdown_report(session: DebugSession) -> str:
    """Build a human-readable Markdown report from the session."""
    lines = [
        f"# Bug Debug Report — {session.filename}",
        f"\n**Session ID:** `{session.session_id}`  ",
        f"**Date:** {session.created_at}  ",
        f"**Status:** {session.state.value}  ",
        "",
    ]

    if session.bug_report:
        br = session.bug_report
        lines += [
            "## Bug Summary",
            "",
            f"| Field | Value |",
            f"|-------|-------|",
            f"| Bug Type | `{br.bug_type.value}` |",
            f"| Severity | **{br.severity.value}** |",
            f"| Confidence | {br.confidence:.0%} |",
            f"| Affected Lines | {br.affected_lines} |",
            f"| Variables at Fault | {br.variables_at_fault} |",
            "",
            "### Explanation",
            "",
            br.explanation,
            "",
        ]

        if br.error_trace:
            lines += [
                "## Root Cause Analysis",
                "",
                br.root_cause,
                "",
                "### Error Trace",
                "",
                "```",
                br.error_trace[:1000],
                "```",
                "",
            ]

    if session.best_fix:
        fix = session.best_fix
        lines += [
            "## Fix Applied",
            "",
            f"**Approach:** `{fix.approach.value}`  ",
            f"**Confidence:** {fix.confidence_score:.0%}  ",
            f"**Invasiveness:** {fix.invasiveness_score:.0%}  ",
            "",
            fix.explanation,
            "",
        ]

        if fix.diff:
            lines += [
                "### Diff",
                "",
                "```diff",
                fix.diff[:3000],
                "```",
                "",
            ]

    if session.test_results:
        lines += ["## Test Results", "", "| Fix Approach | Passed | Failed | All Passed |", "|-------------|--------|--------|------------|"]
        for result in session.test_results:
            fix = next(
                (c for c in session.fix_candidates if c.fix_id == result.fix_id),
                None,
            )
            approach = fix.approach.value if fix else result.fix_id[:8]
            passed_icon = "✅" if result.all_passed else "❌"
            lines.append(
                f"| {approach} | {result.passed} | {result.failed} | {passed_icon} |"
            )
        lines.append("")

    if session.agent_log:
        lines += ["## Agent Reasoning Log", ""]
        for entry in session.agent_log:
            lines.append(f"**[{entry.agent}]** {entry.step}: {entry.content}")
        lines.append("")

    if session.error:
        lines += ["## Error", "", f"```\n{session.error}\n```", ""]

    return "\n".join(lines)
