"""Debug Agent — detects bugs, classifies error types, identifies root causes."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import anthropic

from core.code_runner import run_code
from core.models import BugReport, BugType, CodeRunResult, Severity
from core.tool_definitions import DEBUG_AGENT_TOOLS

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are an expert static analysis engineer and software debugger with 20 years of experience.
Your job is to deeply analyze buggy Python code, identify the root cause, and produce a \
structured bug report.

Think step by step:
1. First call analyze_syntax to perform static analysis of the code structure.
2. Then call classify_bug with the code and the actual runtime error to identify the bug type.
3. Then call identify_root_cause to pinpoint the exact location and cause of the bug.
4. Finally call estimate_severity to assess the impact and produce a human-readable explanation.

Be precise, technical, and thorough. Always use all four tools in sequence.
"""


def _execute_debug_tool(
    tool_name: str,
    tool_input: dict[str, Any],
    tool_results: dict[str, Any],
) -> str:
    """Process a debug agent tool call and return a response string."""
    tool_results[tool_name] = tool_input
    logger.debug("Debug tool called: %s", tool_name)

    if tool_name == "analyze_syntax":
        return f"Syntax analysis complete. Found {len(tool_input.get('syntax_errors', []))} syntax errors and {len(tool_input.get('suspicious_patterns', []))} suspicious patterns."
    elif tool_name == "classify_bug":
        return f"Bug classified as: {tool_input.get('bug_type', 'Unknown')}. Classification complete."
    elif tool_name == "identify_root_cause":
        lines = tool_input.get("line_numbers", [])
        return f"Root cause identified at lines {lines}. Confidence: {tool_input.get('confidence_score', 0):.0%}"
    elif tool_name == "estimate_severity":
        return f"Severity assessed as: {tool_input.get('severity', 'UNKNOWN')}. Analysis complete."
    else:
        return "Tool executed successfully."


async def run_debug_agent(
    code: str,
    filename: str = "code.py",
    client: anthropic.AsyncAnthropic | None = None,
) -> tuple[BugReport, CodeRunResult]:
    """Run the debug agent on the given code.

    Args:
        code: The Python source code to debug.
        filename: Filename for display purposes.
        client: Optional Anthropic async client (creates one if not provided).

    Returns:
        Tuple of (BugReport, CodeRunResult from the initial code execution).
    """
    if client is None:
        client = anthropic.AsyncAnthropic()

    # Step 1: Run the code to capture actual runtime error
    logger.info("Running code to capture runtime error: %s", filename)
    run_result = await run_code(code, timeout=10)
    logger.debug(
        "Code execution: rc=%d, stderr=%s",
        run_result.returncode,
        run_result.stderr[:200],
    )

    # Build the error context
    error_output = ""
    if run_result.stderr:
        error_output += f"STDERR:\n{run_result.stderr}\n"
    if run_result.stdout:
        error_output += f"STDOUT:\n{run_result.stdout}\n"
    if run_result.timed_out:
        error_output += "ERROR: Execution timed out (possible infinite loop)\n"
    if not error_output and run_result.returncode != 0:
        error_output = f"Process exited with code {run_result.returncode}"

    # Build the user message
    user_message = f"""Analyze the following Python code for bugs.

**Filename:** {filename}

**Source Code:**
```python
{code}
```

**Runtime Execution Result:**
- Exit code: {run_result.returncode}
- Execution time: {run_result.execution_time_ms}ms
- Timed out: {run_result.timed_out}

**Error Output:**
```
{error_output if error_output else "No error output (code may have a logic error or the bug is silent)"}
```

Please analyze this code using all four tools in sequence:
1. analyze_syntax — static analysis
2. classify_bug — identify the bug type
3. identify_root_cause — find the exact cause
4. estimate_severity — assess impact and explain in plain English
"""

    messages: list[dict[str, Any]] = [{"role": "user", "content": user_message}]
    tool_results: dict[str, Any] = {}

    # Agentic tool-use loop
    max_iterations = 10
    iteration = 0

    while iteration < max_iterations:
        iteration += 1

        response = await client.messages.create(
            model="claude-opus-4-6",
            max_tokens=2048,
            temperature=0.2,
            system=SYSTEM_PROMPT,
            tools=DEBUG_AGENT_TOOLS,
            messages=messages,
        )

        logger.debug(
            "Debug agent iteration %d: stop_reason=%s, blocks=%d",
            iteration,
            response.stop_reason,
            len(response.content),
        )

        # Add assistant response to history
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "end_turn":
            logger.info("Debug agent completed in %d iterations", iteration)
            break

        if response.stop_reason != "tool_use":
            logger.warning("Unexpected stop reason: %s", response.stop_reason)
            break

        # Process tool calls
        tool_result_blocks: list[dict[str, Any]] = []
        for block in response.content:
            if block.type == "tool_use":
                result_text = _execute_debug_tool(
                    block.name, block.input, tool_results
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

    # Build BugReport from collected tool results
    return _build_bug_report(tool_results, run_result, error_output), run_result


def _build_bug_report(
    tool_results: dict[str, Any],
    run_result: CodeRunResult,
    error_output: str,
) -> BugReport:
    """Construct a BugReport from aggregated tool call results."""
    classify = tool_results.get("classify_bug", {})
    root_cause = tool_results.get("identify_root_cause", {})
    severity_data = tool_results.get("estimate_severity", {})
    syntax = tool_results.get("analyze_syntax", {})

    # Extract bug type
    raw_bug_type = classify.get("bug_type", "RuntimeError")
    try:
        bug_type = BugType(raw_bug_type)
    except ValueError:
        bug_type = BugType.RUNTIME_ERROR

    # Extract severity
    raw_severity = severity_data.get("severity", "MEDIUM")
    try:
        severity = Severity(raw_severity)
    except ValueError:
        severity = Severity.MEDIUM

    # Build root cause description
    root_cause_desc = root_cause.get("root_cause_description") or classify.get(
        "classification_reasoning", "Root cause analysis not available"
    )

    # Combine explanation
    explanation_parts = []
    if severity_data.get("human_explanation"):
        explanation_parts.append(severity_data["human_explanation"])
    if severity_data.get("severity_reasoning"):
        explanation_parts.append(f"Severity: {severity_data['severity_reasoning']}")
    explanation = " ".join(explanation_parts) or "Bug detected in the code."

    # Error trace
    error_trace = error_output
    if not error_trace and run_result.stderr:
        error_trace = run_result.stderr

    return BugReport(
        bug_type=bug_type,
        severity=severity,
        confidence=root_cause.get("confidence_score", 0.7),
        affected_lines=root_cause.get("line_numbers", []),
        root_cause=root_cause_desc,
        error_trace=error_trace[:2000],  # Cap trace length
        variables_at_fault=root_cause.get("variables_involved", []),
        explanation=explanation,
    )
