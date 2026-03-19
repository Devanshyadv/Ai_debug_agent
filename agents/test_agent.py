"""Test Agent — writes pytest suites, executes them, and ranks fix candidates."""

from __future__ import annotations

import logging
from typing import Any

import anthropic

from core.code_runner import parse_pytest_output, run_tests
from core.models import BugReport, FixCandidate, TestCase, TestResult, TestSuite
from core.tool_definitions import TEST_AGENT_TOOLS

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are a senior QA engineer and testing expert with deep Python expertise.
Your job is to write thorough, adversarial pytest test suites that expose bugs \
and validate fixes.

Think like an adversarial tester — try to break the code. Always test:
- The exact bug scenario (regression test)
- Normal expected usage (happy path)
- Edge cases: empty inputs, None values, boundary conditions, very large inputs
- Type errors and invalid inputs
- Performance-sensitive scenarios

Think step by step:
1. Call generate_test_suite to create a comprehensive pytest file.
2. For each fix candidate, call execute_tests to assess how it performs.
3. Call rank_fixes to select the best fix based on all evidence.

The test file will be run via pytest with the module available as `module_under_test`.
Start the test file with: from module_under_test import *
Then write test functions that call the imported functions directly.
Do NOT use exec() or define the module code inline.
Use creative, descriptive test names and include docstrings.
"""


def _execute_test_tool(
    tool_name: str,
    tool_input: dict[str, Any],
    tool_results: dict[str, Any],
) -> str:
    """Process a test agent tool call and return a response string."""
    logger.debug("Test tool called: %s", tool_name)

    if tool_name == "generate_test_suite":
        tool_results["test_suite"] = {
            "test_file_content": tool_input.get("test_file_content", ""),
            "test_cases": tool_input.get("test_cases", []),
        }
        count = len(tool_input.get("test_cases", []))
        return (
            f"Test suite generated with {count} test cases. "
            "Proceed to execute against each fix candidate."
        )

    elif tool_name == "execute_tests":
        fix_id = tool_input.get("fix_id", "unknown")
        if not tool_results.get("execution_plans"):
            tool_results["execution_plans"] = {}
        tool_results["execution_plans"][fix_id] = {
            "observations": tool_input.get("test_observations", ""),
            "predicted_pass_rate": tool_input.get("predicted_pass_rate", 0.5),
        }
        return f"Test execution plan recorded for fix {fix_id[:8]}."

    elif tool_name == "rank_fixes":
        tool_results["ranking"] = {
            "ranking": tool_input.get("ranking", []),
            "best_fix_id": tool_input.get("best_fix_id", ""),
            "selection_reasoning": tool_input.get("selection_reasoning", ""),
        }
        best = tool_input.get("best_fix_id", "")[:8]
        return f"Fixes ranked. Best fix: {best}..."

    else:
        return "Tool executed successfully."


async def run_test_agent(
    original_code: str,
    bug_report: BugReport,
    fix_candidates: list[FixCandidate],
    client: anthropic.AsyncAnthropic | None = None,
) -> tuple[TestSuite, list[TestResult], FixCandidate | None]:
    """Run the test agent to generate tests, execute them, and rank fixes.

    Args:
        original_code: The original buggy source code.
        bug_report: Bug report from the debug agent.
        fix_candidates: List of fix candidates from the fix agent.
        client: Optional Anthropic async client.

    Returns:
        Tuple of (TestSuite, list[TestResult], best_fix_candidate).
    """
    if client is None:
        client = anthropic.AsyncAnthropic()

    # Build fix candidates summary for prompt
    candidates_summary = "\n".join(
        f"- Fix #{i+1} (id={c.fix_id[:8]}...): {c.approach.value} — {c.explanation[:100]}"
        for i, c in enumerate(fix_candidates)
    )

    user_message = f"""Generate tests and rank fixes for the following bug.

**Bug Report:**
- Type: {bug_report.bug_type.value}
- Severity: {bug_report.severity.value}
- Root Cause: {bug_report.root_cause}
- Affected Lines: {bug_report.affected_lines}
- Explanation: {bug_report.explanation}

**Original Buggy Code:**
```python
{original_code}
```

**Fix Candidates to Evaluate:**
{candidates_summary}

**Fix Candidate Details:**
{_format_candidates_detail(fix_candidates)}

Instructions:
1. Call generate_test_suite — create a comprehensive test file with 8+ tests:
   - 1 regression test reproducing the exact bug
   - 3+ happy path tests
   - 3+ edge case tests
   - 1 performance test if applicable
   IMPORTANT: The test file imports the module as: from module_under_test import *
   The module_under_test.py file is provided automatically in the test environment.
   Start the test file with: from module_under_test import *
   Then write test functions that call the imported functions directly.
   Do NOT use exec() or define module code inline.

2. Call execute_tests — for EACH fix candidate (using its fix_id), assess how it performs

3. Call rank_fixes — select the best fix using the fix_ids provided

Fix IDs to use:
{chr(10).join(f"  - {c.fix_id} ({c.approach.value})" for c in fix_candidates)}
"""

    messages: list[dict[str, Any]] = [{"role": "user", "content": user_message}]
    tool_results: dict[str, Any] = {}

    max_iterations = 15
    iteration = 0

    while iteration < max_iterations:
        iteration += 1

        response = await client.messages.create(
            model="claude-opus-4-6",
            max_tokens=2048,
            temperature=0.4,  # More creative for test generation
            system=SYSTEM_PROMPT,
            tools=TEST_AGENT_TOOLS,
            messages=messages,
        )

        logger.debug(
            "Test agent iteration %d: stop_reason=%s",
            iteration,
            response.stop_reason,
        )

        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "end_turn":
            logger.info("Test agent completed in %d iterations", iteration)
            break

        if response.stop_reason != "tool_use":
            logger.warning("Unexpected stop reason: %s", response.stop_reason)
            break

        tool_result_blocks: list[dict[str, Any]] = []
        for block in response.content:
            if block.type == "tool_use":
                result_text = _execute_test_tool(block.name, block.input, tool_results)
                tool_result_blocks.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result_text,
                    }
                )

        if tool_result_blocks:
            messages.append({"role": "user", "content": tool_result_blocks})

    # Build test suite from tool results
    test_suite = _build_test_suite(tool_results)

    # Actually execute tests for each fix candidate
    test_results = await _execute_all_tests(test_suite, fix_candidates, original_code)

    # Determine best fix
    best_fix = _select_best_fix(test_results, fix_candidates, tool_results)

    return test_suite, test_results, best_fix


def _format_candidates_detail(candidates: list[FixCandidate]) -> str:
    """Format candidate details for the prompt."""
    parts = []
    for i, c in enumerate(candidates):
        parts.append(
            f"**Candidate {i+1}** (id={c.fix_id}, approach={c.approach.value}):\n"
            f"  Confidence: {c.confidence_score:.0%}, Invasiveness: {c.invasiveness_score:.0%}\n"
            f"  Explanation: {c.explanation}\n"
        )
    return "\n".join(parts)


def _build_test_suite(tool_results: dict[str, Any]) -> TestSuite:
    """Construct a TestSuite from tool results."""
    suite_data = tool_results.get("test_suite", {})
    test_file = suite_data.get("test_file_content", "")
    raw_cases = suite_data.get("test_cases", [])

    test_cases = [
        TestCase(
            name=tc.get("name", f"test_{i}"),
            description=tc.get("description", ""),
            test_type=tc.get("test_type", "happy_path"),
            code=tc.get("code", ""),
        )
        for i, tc in enumerate(raw_cases)
    ]

    return TestSuite(
        test_file_content=test_file,
        test_cases=test_cases,
        total_count=len(test_cases),
    )


async def _execute_all_tests(
    test_suite: TestSuite,
    fix_candidates: list[FixCandidate],
    original_code: str,
) -> list[TestResult]:
    """Actually run the test suite against each fix candidate in the sandbox."""
    results: list[TestResult] = []

    if not test_suite.test_file_content:
        logger.warning("No test suite generated, skipping actual test execution")
        return results

    for candidate in fix_candidates:
        logger.info(
            "Running tests for fix %s (%s)",
            candidate.fix_id[:8],
            candidate.approach.value,
        )

        # Inject the fixed code into the test file
        test_content = _inject_code_into_tests(
            test_suite.test_file_content,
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

        # If we couldn't parse counts but pytest returned 0, assume all passed
        total_tests = max(passed + failed, test_suite.total_count, 1)
        if run_result.returncode == 0 and passed == 0 and failed == 0:
            passed = total_tests

        test_result = TestResult(
            fix_id=candidate.fix_id,
            passed=passed,
            failed=failed,
            errors=errors,
            coverage_pct=0.0,
            all_passed=(failed == 0 and run_result.returncode == 0 and not run_result.timed_out),
            execution_time_ms=run_result.execution_time_ms,
            raw_output=(run_result.stdout + run_result.stderr)[:3000],
        )
        results.append(test_result)

        logger.info(
            "Test result for %s: %d passed, %d failed, all_passed=%s",
            candidate.approach.value,
            passed,
            failed,
            test_result.all_passed,
        )

    return results


def _inject_code_into_tests(test_content: str, fixed_code: str) -> str:
    """Normalize the test file to import from module_under_test.

    The fixed_code is already written as module_under_test.py in the temp dir
    by run_tests(). We strip any exec()-based injection and ensure the file
    imports from module_under_test instead, which is the correct pytest pattern.
    """
    import re

    # Remove any _MODULE_CODE = """...""" / exec(...) blocks that the LLM may have added
    cleaned = re.sub(
        r'(?:import\s+sys\s*\n)?_MODULE_CODE\s*=\s*""".*?"""\s*\nexec\(_MODULE_CODE[^\n]*\)\n',
        "",
        test_content,
        flags=re.DOTALL,
    )
    # Also strip any standalone exec(_MODULE_CODE...) lines
    cleaned = re.sub(r'^exec\(_MODULE_CODE[^\n]*\)\n', "", cleaned, flags=re.MULTILINE)

    cleaned = cleaned.lstrip("\n")

    # Ensure the file starts with the module import
    import_line = "from module_under_test import *\n"
    if "from module_under_test import" not in cleaned and "import module_under_test" not in cleaned:
        cleaned = import_line + "\n" + cleaned

    return cleaned


def _select_best_fix(
    test_results: list[TestResult],
    fix_candidates: list[FixCandidate],
    tool_results: dict[str, Any],
) -> FixCandidate | None:
    """Select the best fix based on test results."""
    if not fix_candidates:
        return None

    if not test_results:
        # Fall back to highest confidence
        return max(fix_candidates, key=lambda c: c.confidence_score)

    # Check if LLM provided a ranking
    ranking_data = tool_results.get("ranking", {})
    best_fix_id = ranking_data.get("best_fix_id", "")

    # Find by LLM recommendation first (if it passes all tests)
    if best_fix_id:
        llm_pick = next((c for c in fix_candidates if c.fix_id == best_fix_id), None)
        if llm_pick:
            llm_result = next(
                (r for r in test_results if r.fix_id == best_fix_id), None
            )
            if llm_result and llm_result.all_passed:
                return llm_pick

    # Score each candidate: pass_rate * 0.6 + (1 - invasiveness) * 0.3 + confidence * 0.1
    best: FixCandidate | None = None
    best_score = -1.0

    for candidate in fix_candidates:
        result = next(
            (r for r in test_results if r.fix_id == candidate.fix_id), None
        )
        total = max((result.passed + result.failed) if result else 0, 1)
        pass_rate = (result.passed / total) if result else 0.0

        score = (
            pass_rate * 0.6
            + (1.0 - candidate.invasiveness_score) * 0.3
            + candidate.confidence_score * 0.1
        )

        if score > best_score:
            best_score = score
            best = candidate

    return best
