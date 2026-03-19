"""Fix Agent — generates and ranks fix candidates for identified bugs."""

from __future__ import annotations

import difflib
import logging
import uuid
from typing import Any

import anthropic

from core.models import BugReport, FixApproach, FixCandidate
from core.tool_definitions import FIX_AGENT_TOOLS

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are an expert software engineer specializing in bug fixing and code repair.
Your job is to generate minimal, clean, correct fixes for identified bugs.

Principles:
- Never change logic unnecessarily. Prefer the simplest valid fix.
- The minimal_patch approach should change as few lines as possible.
- The refactor approach may improve code structure while fixing the bug.
- The defensive_coding approach adds guards, validation, and error handling.
- Always provide COMPLETE source code for each fix (not just diffs).
- Rank by confidence_score descending, invasiveness_score ascending.

Think step by step:
1. Call generate_fix_candidates with exactly 3 candidates (minimal_patch, refactor, defensive_coding).
2. For each candidate, call apply_fix to confirm the complete fixed code.
3. Call generate_diff to show changes for the highest-confidence fix.
4. Call validate_syntax on each fixed code to confirm syntactic correctness.
"""


def _execute_fix_tool(
    tool_name: str,
    tool_input: dict[str, Any],
    tool_results: dict[str, Any],
    original_code: str,
) -> str:
    """Process a fix agent tool call and return a response string."""
    logger.debug("Fix tool called: %s", tool_name)

    if tool_name == "generate_fix_candidates":
        tool_results["candidates"] = tool_input.get("candidates", [])
        count = len(tool_results["candidates"])
        return f"Generated {count} fix candidates. Proceed to apply and validate each fix."

    elif tool_name == "apply_fix":
        approach = tool_input.get("fix_approach", "unknown")
        fixed_code = tool_input.get("fixed_code", "")
        if not tool_results.get("applied_fixes"):
            tool_results["applied_fixes"] = {}
        tool_results["applied_fixes"][approach] = fixed_code
        return f"Fix applied for approach '{approach}'. Code is {len(fixed_code)} characters."

    elif tool_name == "generate_diff":
        original = tool_input.get("original", original_code)
        fixed = tool_input.get("fixed", "")
        diff_content = tool_input.get("diff_content", "")
        if not diff_content:
            # Generate diff ourselves if Claude didn't
            diff_content = "\n".join(
                difflib.unified_diff(
                    original.splitlines(keepends=True),
                    fixed.splitlines(keepends=True),
                    fromfile="original.py",
                    tofile="fixed.py",
                )
            )
        tool_results["diff"] = diff_content
        lines_changed = diff_content.count("\n+") + diff_content.count("\n-")
        return f"Diff generated: {lines_changed} lines changed."

    elif tool_name == "validate_syntax":
        fixed_code = tool_input.get("fixed_code", "")
        is_valid = tool_input.get("is_valid", True)

        # Actually validate syntax with Python's compile()
        try:
            compile(fixed_code, "<string>", "exec")
            actual_valid = True
            validation_errors: list[str] = []
        except SyntaxError as e:
            actual_valid = False
            validation_errors = [str(e)]

        if not tool_results.get("validations"):
            tool_results["validations"] = []
        tool_results["validations"].append(
            {"fixed_code": fixed_code[:100], "is_valid": actual_valid}
        )

        return (
            f"Syntax {'valid' if actual_valid else 'INVALID'}. "
            f"{'No errors found.' if actual_valid else f'Errors: {validation_errors}'}"
        )

    else:
        return "Tool executed successfully."


async def run_fix_agent(
    original_code: str,
    bug_report: BugReport,
    client: anthropic.AsyncAnthropic | None = None,
) -> list[FixCandidate]:
    """Run the fix agent to generate 3 fix candidates.

    Args:
        original_code: The original buggy Python source code.
        bug_report: The BugReport from the debug agent.
        client: Optional Anthropic async client.

    Returns:
        List of 3 FixCandidate objects, sorted by confidence_score descending.
    """
    if client is None:
        client = anthropic.AsyncAnthropic()

    user_message = f"""Fix the following buggy Python code based on the bug report.

**Bug Report:**
- Type: {bug_report.bug_type.value}
- Severity: {bug_report.severity.value}
- Confidence: {bug_report.confidence:.0%}
- Affected Lines: {bug_report.affected_lines}
- Root Cause: {bug_report.root_cause}
- Variables at Fault: {bug_report.variables_at_fault}
- Explanation: {bug_report.explanation}

**Error Trace:**
```
{bug_report.error_trace[:1000]}
```

**Original Buggy Code:**
```python
{original_code}
```

Generate EXACTLY 3 fix candidates using the tools:
1. generate_fix_candidates — produce minimal_patch, refactor, and defensive_coding approaches
2. apply_fix — confirm the complete fixed code for each approach
3. generate_diff — generate unified diff for the best candidate
4. validate_syntax — verify each fixed code has valid Python syntax

Each candidate MUST include the COMPLETE fixed source code.
"""

    messages: list[dict[str, Any]] = [{"role": "user", "content": user_message}]
    tool_results: dict[str, Any] = {}

    max_iterations = 12
    iteration = 0

    while iteration < max_iterations:
        iteration += 1

        response = await client.messages.create(
            model="claude-opus-4-6",
            max_tokens=3000,
            temperature=0.2,
            system=SYSTEM_PROMPT,
            tools=FIX_AGENT_TOOLS,
            messages=messages,
        )

        logger.debug(
            "Fix agent iteration %d: stop_reason=%s",
            iteration,
            response.stop_reason,
        )

        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "end_turn":
            logger.info("Fix agent completed in %d iterations", iteration)
            break

        if response.stop_reason != "tool_use":
            logger.warning("Unexpected stop reason: %s", response.stop_reason)
            break

        tool_result_blocks: list[dict[str, Any]] = []
        for block in response.content:
            if block.type == "tool_use":
                result_text = _execute_fix_tool(
                    block.name, block.input, tool_results, original_code
                )
                tool_result_blocks.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result_text,
                    }
                )

        if tool_result_blocks:
            messages.append({"role": "user", "content": tool_result_blocks})

    return _build_fix_candidates(tool_results, original_code, bug_report)


def _build_fix_candidates(
    tool_results: dict[str, Any],
    original_code: str,
    bug_report: BugReport,
) -> list[FixCandidate]:
    """Construct FixCandidate objects from tool results."""
    raw_candidates = tool_results.get("candidates", [])
    diff = tool_results.get("diff", "")

    if not raw_candidates:
        logger.warning("No fix candidates returned by LLM, creating fallback")
        return _create_fallback_candidates(original_code, bug_report)

    candidates: list[FixCandidate] = []
    for i, raw in enumerate(raw_candidates[:3]):
        approach_str = raw.get("approach", "minimal_patch")
        try:
            approach = FixApproach(approach_str)
        except ValueError:
            approach = FixApproach.MINIMAL_PATCH

        fixed_code = raw.get("fixed_code", original_code)

        # Validate syntax
        syntax_valid = True
        try:
            compile(fixed_code, "<string>", "exec")
        except SyntaxError:
            syntax_valid = False

        # Generate diff
        candidate_diff = diff if i == 0 else ""
        if not candidate_diff:
            candidate_diff = "\n".join(
                difflib.unified_diff(
                    original_code.splitlines(keepends=True),
                    fixed_code.splitlines(keepends=True),
                    fromfile="original.py",
                    tofile=f"fixed_{approach_str}.py",
                )
            )

        candidate = FixCandidate(
            fix_id=str(uuid.uuid4()),
            approach=approach,
            fixed_code=fixed_code,
            changed_lines=raw.get("changed_lines", []),
            explanation=raw.get("explanation", "Fix applied."),
            confidence_score=float(raw.get("confidence_score", 0.7 - i * 0.1)),
            invasiveness_score=float(raw.get("invasiveness_score", i * 0.3)),
            diff=candidate_diff,
            syntax_valid=syntax_valid,
        )
        candidates.append(candidate)

    # Ensure we have exactly 3
    while len(candidates) < 3:
        candidates.extend(_create_fallback_candidates(original_code, bug_report))
        candidates = candidates[:3]

    # Sort by confidence descending
    candidates.sort(key=lambda c: c.confidence_score, reverse=True)
    return candidates


def _create_fallback_candidates(
    original_code: str, bug_report: BugReport
) -> list[FixCandidate]:
    """Create minimal fallback candidates if LLM fails."""
    return [
        FixCandidate(
            approach=FixApproach.MINIMAL_PATCH,
            fixed_code=original_code,
            explanation=f"Manual fix needed for {bug_report.bug_type.value} at lines {bug_report.affected_lines}",
            confidence_score=0.3,
            invasiveness_score=0.1,
        ),
        FixCandidate(
            approach=FixApproach.REFACTOR,
            fixed_code=original_code,
            explanation="Refactoring approach - manual review required",
            confidence_score=0.2,
            invasiveness_score=0.5,
        ),
        FixCandidate(
            approach=FixApproach.DEFENSIVE_CODING,
            fixed_code=original_code,
            explanation="Defensive coding approach - manual review required",
            confidence_score=0.1,
            invasiveness_score=0.7,
        ),
    ]
