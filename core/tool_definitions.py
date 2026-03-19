"""Anthropic tool_use definitions for all three agents."""

from __future__ import annotations

# ─────────────────────────────────────────────────────────────────────────────
# DEBUG AGENT TOOLS
# ─────────────────────────────────────────────────────────────────────────────

ANALYZE_SYNTAX_TOOL = {
    "name": "analyze_syntax",
    "description": (
        "Perform deep static analysis of the provided code. "
        "Identify syntax issues, code smells, anti-patterns, and structural problems. "
        "Return a comprehensive syntax analysis report."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "The source code being analyzed"},
            "has_syntax_errors": {
                "type": "boolean",
                "description": "Whether the code has syntax errors detectable by a parser",
            },
            "syntax_errors": {
                "type": "array",
                "items": {"type": "string"},
                "description": "List of syntax errors found (empty if none)",
            },
            "complexity_issues": {
                "type": "array",
                "items": {"type": "string"},
                "description": "List of complexity or structural issues identified",
            },
            "suspicious_patterns": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Suspicious code patterns that may indicate bugs",
            },
            "analysis_summary": {
                "type": "string",
                "description": "Brief summary of the syntax analysis findings",
            },
        },
        "required": [
            "code",
            "has_syntax_errors",
            "syntax_errors",
            "complexity_issues",
            "suspicious_patterns",
            "analysis_summary",
        ],
    },
}

CLASSIFY_BUG_TOOL = {
    "name": "classify_bug",
    "description": (
        "Classify the type of bug present in the code based on the source code "
        "and the actual runtime error output. Map the bug to one of the known bug categories. "
        "Be precise and explain your classification reasoning."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "The buggy source code"},
            "error_output": {
                "type": "string",
                "description": "The actual runtime error output (stderr + stdout)",
            },
            "bug_type": {
                "type": "string",
                "enum": [
                    "SyntaxError",
                    "LogicError",
                    "RuntimeError",
                    "TypeMismatch",
                    "OffByOne",
                    "NullDereference",
                    "InfiniteLoop",
                    "RaceCondition",
                    "MemoryLeak",
                    "AsyncError",
                    "SecurityVuln",
                ],
                "description": "The classified bug type",
            },
            "classification_reasoning": {
                "type": "string",
                "description": "Explanation of why this bug type was chosen",
            },
            "secondary_issues": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Any secondary bugs or issues also present",
            },
        },
        "required": [
            "code",
            "error_output",
            "bug_type",
            "classification_reasoning",
        ],
    },
}

IDENTIFY_ROOT_CAUSE_TOOL = {
    "name": "identify_root_cause",
    "description": (
        "Perform deep root cause analysis for the identified bug. "
        "Trace the exact execution path that leads to the bug, identify all variables "
        "involved, and determine the precise line(s) where the bug originates."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "The buggy source code"},
            "bug_type": {
                "type": "string",
                "description": "The classified bug type from classify_bug",
            },
            "line_numbers": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Line numbers where the bug originates or manifests",
            },
            "variables_involved": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Variable names involved in the bug",
            },
            "call_chain": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Function call chain leading to the bug",
            },
            "root_cause_description": {
                "type": "string",
                "description": "Detailed description of the root cause",
            },
            "confidence_score": {
                "type": "number",
                "minimum": 0.0,
                "maximum": 1.0,
                "description": "Confidence in the root cause analysis (0.0-1.0)",
            },
        },
        "required": [
            "code",
            "bug_type",
            "line_numbers",
            "variables_involved",
            "root_cause_description",
            "confidence_score",
        ],
    },
}

ESTIMATE_SEVERITY_TOOL = {
    "name": "estimate_severity",
    "description": (
        "Estimate the severity of the identified bug. Consider factors like: "
        "data loss potential, security impact, crash frequency, scope of impact, "
        "and user-facing consequences. Return CRITICAL, HIGH, MEDIUM, or LOW."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "bug_type": {
                "type": "string",
                "description": "The classified bug type",
            },
            "severity": {
                "type": "string",
                "enum": ["CRITICAL", "HIGH", "MEDIUM", "LOW"],
                "description": "The estimated severity level",
            },
            "severity_reasoning": {
                "type": "string",
                "description": "Detailed explanation of why this severity was assigned",
            },
            "impact_areas": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Areas of the system impacted by this bug",
            },
            "human_explanation": {
                "type": "string",
                "description": (
                    "Plain English explanation of the bug suitable for non-technical stakeholders. "
                    "Explain what the code was SUPPOSED to do vs what it actually does."
                ),
            },
        },
        "required": [
            "bug_type",
            "severity",
            "severity_reasoning",
            "impact_areas",
            "human_explanation",
        ],
    },
}

DEBUG_AGENT_TOOLS = [
    ANALYZE_SYNTAX_TOOL,
    CLASSIFY_BUG_TOOL,
    IDENTIFY_ROOT_CAUSE_TOOL,
    ESTIMATE_SEVERITY_TOOL,
]

# ─────────────────────────────────────────────────────────────────────────────
# FIX AGENT TOOLS
# ─────────────────────────────────────────────────────────────────────────────

GENERATE_FIX_CANDIDATES_TOOL = {
    "name": "generate_fix_candidates",
    "description": (
        "Generate EXACTLY 3 fix candidates for the identified bug. "
        "Each fix must use a different approach: minimal_patch, refactor, or defensive_coding. "
        "Rank candidates by confidence score (highest first). "
        "IMPORTANT: Provide the COMPLETE fixed code for each candidate, not just diffs."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "The original buggy source code"},
            "candidates": {
                "type": "array",
                "minItems": 3,
                "maxItems": 3,
                "items": {
                    "type": "object",
                    "properties": {
                        "approach": {
                            "type": "string",
                            "enum": ["minimal_patch", "refactor", "defensive_coding"],
                            "description": "The fix strategy approach",
                        },
                        "fixed_code": {
                            "type": "string",
                            "description": "The COMPLETE fixed source code (not a diff)",
                        },
                        "changed_lines": {
                            "type": "array",
                            "items": {"type": "integer"},
                            "description": "Line numbers changed by this fix",
                        },
                        "explanation": {
                            "type": "string",
                            "description": "Clear explanation of what was changed and why",
                        },
                        "confidence_score": {
                            "type": "number",
                            "minimum": 0.0,
                            "maximum": 1.0,
                            "description": "Confidence that this fix correctly resolves the bug",
                        },
                        "invasiveness_score": {
                            "type": "number",
                            "minimum": 0.0,
                            "maximum": 1.0,
                            "description": (
                                "How invasive the fix is (0.0 = minimal change, "
                                "1.0 = complete rewrite). Lower is generally better."
                            ),
                        },
                    },
                    "required": [
                        "approach",
                        "fixed_code",
                        "changed_lines",
                        "explanation",
                        "confidence_score",
                        "invasiveness_score",
                    ],
                },
                "description": "Exactly 3 fix candidates, ranked by confidence_score descending",
            },
        },
        "required": ["code", "candidates"],
    },
}

APPLY_FIX_TOOL = {
    "name": "apply_fix",
    "description": (
        "Apply a specific fix to the original code. "
        "Return the complete fixed source code ready for execution."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "original_code": {
                "type": "string",
                "description": "The original buggy source code",
            },
            "fix_approach": {
                "type": "string",
                "description": "The fix approach being applied",
            },
            "fixed_code": {
                "type": "string",
                "description": "The complete resulting fixed source code",
            },
            "changes_summary": {
                "type": "string",
                "description": "Brief summary of changes made",
            },
        },
        "required": ["original_code", "fix_approach", "fixed_code", "changes_summary"],
    },
}

GENERATE_DIFF_TOOL = {
    "name": "generate_diff",
    "description": (
        "Generate a human-readable unified diff showing the changes between "
        "the original buggy code and the fixed code."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "original": {
                "type": "string",
                "description": "The original buggy source code",
            },
            "fixed": {
                "type": "string",
                "description": "The fixed source code",
            },
            "diff_content": {
                "type": "string",
                "description": "The unified diff in standard format",
            },
        },
        "required": ["original", "fixed", "diff_content"],
    },
}

VALIDATE_SYNTAX_TOOL = {
    "name": "validate_syntax",
    "description": (
        "Perform a quick syntax validation check on the fixed code. "
        "Verify there are no obvious syntax errors before passing to the test agent."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "fixed_code": {
                "type": "string",
                "description": "The fixed source code to validate",
            },
            "is_valid": {
                "type": "boolean",
                "description": "Whether the code passed syntax validation",
            },
            "validation_errors": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Any syntax errors found (empty if valid)",
            },
        },
        "required": ["fixed_code", "is_valid", "validation_errors"],
    },
}

FIX_AGENT_TOOLS = [
    GENERATE_FIX_CANDIDATES_TOOL,
    APPLY_FIX_TOOL,
    GENERATE_DIFF_TOOL,
    VALIDATE_SYNTAX_TOOL,
]

# ─────────────────────────────────────────────────────────────────────────────
# TEST AGENT TOOLS
# ─────────────────────────────────────────────────────────────────────────────

GENERATE_TEST_SUITE_TOOL = {
    "name": "generate_test_suite",
    "description": (
        "Generate a comprehensive pytest test suite for the code. "
        "The suite MUST include: "
        "1 regression test reproducing the exact bug, "
        "at least 3 happy path tests, "
        "at least 3 edge case tests (empty input, None, boundary values, large inputs), "
        "and 1 performance test if relevant. "
        "The test file must be completely self-contained and runnable with pytest."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "code": {
                "type": "string",
                "description": "The original source code being tested",
            },
            "bug_description": {
                "type": "string",
                "description": "Description of the bug from the BugReport",
            },
            "test_file_content": {
                "type": "string",
                "description": (
                    "Complete, self-contained pytest file content. "
                    "Must be directly runnable with `pytest <file>`. "
                    "Include all imports. The code under test must be inlined or imported."
                ),
            },
            "test_cases": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Test function name (must start with test_)",
                        },
                        "description": {
                            "type": "string",
                            "description": "What this test verifies",
                        },
                        "test_type": {
                            "type": "string",
                            "enum": [
                                "regression",
                                "happy_path",
                                "edge_case",
                                "performance",
                            ],
                            "description": "Category of test",
                        },
                        "code": {
                            "type": "string",
                            "description": "The test function code",
                        },
                    },
                    "required": ["name", "description", "test_type", "code"],
                },
                "description": "List of test cases (minimum 8: 1 regression + 3 happy + 3 edge + 1 performance)",
            },
        },
        "required": ["code", "bug_description", "test_file_content", "test_cases"],
    },
}

EXECUTE_TESTS_TOOL = {
    "name": "execute_tests",
    "description": (
        "Execute the test suite against a specific fix candidate and report results. "
        "This is called once per fix candidate."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "fix_id": {
                "type": "string",
                "description": "The UUID of the fix candidate being tested",
            },
            "test_observations": {
                "type": "string",
                "description": "Observations about how the fix should perform against tests",
            },
            "predicted_pass_rate": {
                "type": "number",
                "minimum": 0.0,
                "maximum": 1.0,
                "description": "Predicted test pass rate for this fix",
            },
        },
        "required": ["fix_id", "test_observations", "predicted_pass_rate"],
    },
}

RANK_FIXES_TOOL = {
    "name": "rank_fixes",
    "description": (
        "Rank all fix candidates based on test results and quality metrics. "
        "Select the best fix considering: test pass rate, invasiveness, and confidence."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "ranking": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "fix_id": {
                            "type": "string",
                            "description": "The fix candidate UUID",
                        },
                        "rank": {
                            "type": "integer",
                            "description": "Rank (1 = best)",
                        },
                        "reasoning": {
                            "type": "string",
                            "description": "Why this fix was ranked this way",
                        },
                    },
                    "required": ["fix_id", "rank", "reasoning"],
                },
                "description": "Ordered ranking of all fix candidates",
            },
            "best_fix_id": {
                "type": "string",
                "description": "UUID of the recommended best fix",
            },
            "selection_reasoning": {
                "type": "string",
                "description": "Overall reasoning for the final selection",
            },
        },
        "required": ["ranking", "best_fix_id", "selection_reasoning"],
    },
}

TEST_AGENT_TOOLS = [
    GENERATE_TEST_SUITE_TOOL,
    EXECUTE_TESTS_TOOL,
    RANK_FIXES_TOOL,
]
