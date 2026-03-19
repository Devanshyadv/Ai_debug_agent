"""Rich CLI interface for the AI Debug Agent."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

import io

import click
from dotenv import load_dotenv

load_dotenv()  # Load .env file if present

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.rule import Rule
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from core.models import AgentLogEntry, AgentState, DebugSession, Severity

# Ensure UTF-8 output on Windows
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

console = Console(highlight=False, stderr=False)

SEVERITY_COLORS = {
    Severity.CRITICAL: "bold red",
    Severity.HIGH: "red",
    Severity.MEDIUM: "yellow",
    Severity.LOW: "green",
}

ASCII_HEADER = r"""
   _   ___ ___  ___ ___ _   _  ___    _   ___ ___ _  _ _____
  /_\ |_ _|   \| __| _ ) | | |/ __|  /_\ / __| __| \| |_   _|
 / _ \ | || |) | _|| _ \ |_| | (_ | / _ \ (_ | _|| .` | | |
/_/ \_\___|___/|___|___/\___/ \___| /_/ \_\___|___|_|\_| |_|
"""


def _print_header() -> None:
    console.print(ASCII_HEADER, style="bold cyan")
    console.print(
        Panel.fit(
            "[bold white]AI Code Debugging & Fixing Agent[/]\n"
            "[dim]Powered by Claude claude-opus-4-6 • Multi-Agent Architecture[/]",
            border_style="cyan",
        )
    )
    console.print()


def _severity_badge(severity: str) -> Text:
    sev_map = {
        "CRITICAL": ("bold red", "CRITICAL"),
        "HIGH": ("red", "HIGH"),
        "MEDIUM": ("yellow", "MEDIUM"),
        "LOW": ("green", "LOW"),
    }
    style, label = sev_map.get(severity, ("white", severity))
    t = Text()
    t.append(f" {label} ", style=f"reverse {style}")
    return t


def _display_session_result(session: DebugSession, show_all_fixes: bool = False) -> None:
    """Display the full debug session result with Rich formatting."""
    console.print()
    console.print(Rule("[bold cyan]Debug Results[/]"))
    console.print()

    if session.bug_report:
        br = session.bug_report

        # Bug summary panel
        table = Table(show_header=False, box=None, padding=(0, 1))
        table.add_column("Key", style="bold dim")
        table.add_column("Value")

        table.add_row("Bug Type", f"[bold yellow]{br.bug_type.value}[/]")
        table.add_row("Severity", _severity_badge(br.severity.value))
        table.add_row("Confidence", f"[cyan]{br.confidence:.0%}[/]")
        table.add_row("Affected Lines", f"[yellow]{br.affected_lines}[/]")
        table.add_row("Variables at Fault", f"[magenta]{br.variables_at_fault}[/]")

        console.print(Panel(table, title="[bold]Bug Analysis[/]", border_style="red"))
        console.print()

        # Root cause
        console.print(Panel(
            f"[yellow]{escape(br.root_cause)}[/]",
            title="[bold]Root Cause[/]",
            border_style="yellow",
        ))
        console.print()

        # Human explanation
        console.print(Panel(
            escape(br.explanation),
            title="[bold]Plain English Explanation[/]",
            border_style="blue",
        ))
        console.print()

    # Error trace
    if session.run_result and session.run_result.stderr:
        console.print(Panel(
            Syntax(session.run_result.stderr[:800], "text", theme="monokai"),
            title="[bold red]Runtime Error Output[/]",
            border_style="red",
        ))
        console.print()

    # Show fixes
    if session.fix_candidates:
        if show_all_fixes:
            _display_all_fixes(session)
        elif session.best_fix:
            _display_best_fix(session.best_fix)

    # Test results
    if session.test_results:
        _display_test_results(session)

    # Summary box
    _display_summary(session)


def _display_best_fix(fix: FixCandidate) -> None:  # type: ignore[name-defined]
    from core.models import FixCandidate

    console.print(Panel(
        f"[bold]Approach:[/] [cyan]{fix.approach.value}[/]  "
        f"[bold]Confidence:[/] [green]{fix.confidence_score:.0%}[/]  "
        f"[bold]Invasiveness:[/] [yellow]{fix.invasiveness_score:.0%}[/]\n\n"
        f"{escape(fix.explanation)}",
        title="[bold green]Recommended Fix[/]",
        border_style="green",
    ))
    console.print()

    if fix.diff:
        console.print(Panel(
            Syntax(fix.diff[:2000], "diff", theme="monokai"),
            title="[bold]Unified Diff[/]",
            border_style="cyan",
        ))
        console.print()


def _display_all_fixes(session: DebugSession) -> None:
    console.print(Rule("[bold]All Fix Candidates[/]"))
    console.print()

    for i, fix in enumerate(session.fix_candidates):
        is_best = session.best_fix and fix.fix_id == session.best_fix.fix_id
        border = "green" if is_best else "blue"
        title = f"Fix #{i+1}: {fix.approach.value}" + (" [bold green](RECOMMENDED)[/]" if is_best else "")

        content_parts = [
            f"[bold]Confidence:[/] {fix.confidence_score:.0%}  "
            f"[bold]Invasiveness:[/] {fix.invasiveness_score:.0%}",
            f"\n{escape(fix.explanation)}\n",
        ]

        if fix.diff:
            content_parts.append("\n[bold]Diff:[/]")
            content_parts.append(fix.diff[:800])

        console.print(Panel("\n".join(content_parts), title=title, border_style=border))
        console.print()


def _display_test_results(session: DebugSession) -> None:
    table = Table(title="Test Results", header_style="bold cyan")
    table.add_column("Fix Approach", style="cyan")
    table.add_column("Passed", justify="center", style="green")
    table.add_column("Failed", justify="center", style="red")
    table.add_column("Status", justify="center")
    table.add_column("Time (ms)", justify="right")

    for result in session.test_results:
        fix = next((c for c in session.fix_candidates if c.fix_id == result.fix_id), None)
        approach = fix.approach.value if fix else result.fix_id[:8]
        status = "[bold green]ALL PASSED[/]" if result.all_passed else "[bold red]FAILED[/]"
        table.add_row(
            approach,
            str(result.passed),
            str(result.failed),
            status,
            str(result.execution_time_ms),
        )

    console.print(table)
    console.print()


def _display_summary(session: DebugSession) -> None:
    """Display the final summary box."""
    bug_type = session.bug_report.bug_type.value if session.bug_report else "Unknown"
    severity = session.bug_report.severity.value if session.bug_report else "Unknown"
    fix_approach = session.best_fix.approach.value if session.best_fix else "None"
    passed = sum(r.passed for r in session.test_results)
    failed = sum(r.failed for r in session.test_results)
    all_passed = any(r.all_passed for r in session.test_results)

    status_icon = "[bold green]FIXED[/]" if all_passed else "[bold yellow]PARTIAL FIX[/]"

    summary = Table(show_header=False, box=None, padding=(0, 2))
    summary.add_column("Key", style="bold dim")
    summary.add_column("Value")

    summary.add_row("Status", status_icon)
    summary.add_row("Bug Type", f"[yellow]{bug_type}[/]")
    summary.add_row("Severity", _severity_badge(severity))
    summary.add_row("Fix Applied", f"[cyan]{fix_approach}[/]")
    summary.add_row("Tests", f"[green]{passed} passed[/] / [red]{failed} failed[/]")
    summary.add_row("Session ID", f"[dim]{session.session_id}[/]")

    console.print(Panel(
        summary,
        title="[bold white]Summary[/]",
        border_style="white",
        padding=(1, 2),
    ))


# ─────────────────────────────────────────────────────────────────────────────
# CLI Commands
# ─────────────────────────────────────────────────────────────────────────────

@click.group()
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose logging")
def cli(verbose: bool) -> None:
    """AI Code Debugging & Fixing Agent — powered by Claude claude-opus-4-6."""
    if verbose:
        logging.basicConfig(level=logging.DEBUG)
    else:
        logging.basicConfig(level=logging.WARNING)


@cli.command()
@click.argument("file", type=click.Path(exists=True, readable=True))
@click.option("--auto-fix", is_flag=True, help="Automatically apply the best fix")
@click.option("--interactive", is_flag=True, help="Show all fixes and let user choose")
@click.option("--save-report", "save", is_flag=True, default=True, help="Save JSON+MD report")
def debug(file: str, auto_fix: bool, interactive: bool, save: bool) -> None:
    """Debug a Python file and optionally apply a fix."""
    _print_header()

    file_path = Path(file)
    code = file_path.read_text(encoding="utf-8")

    console.print(f"[bold]File:[/] [cyan]{file_path}[/]")
    console.print(f"[dim]Lines: {len(code.splitlines())} | Size: {len(code)} bytes[/]")
    console.print()

    session = asyncio.run(_run_debug(code, file_path.name))

    _display_session_result(session, show_all_fixes=interactive)

    # Handle interactive fix selection
    if interactive and session.fix_candidates:
        fix_idx = click.prompt(
            "\nSelect fix to apply (1-3)",
            type=click.IntRange(1, len(session.fix_candidates)),
            default=1,
        )
        session.best_fix = session.fix_candidates[fix_idx - 1]
        console.print(f"[green]Selected fix #{fix_idx}: {session.best_fix.approach.value}[/]")

    # Apply fix
    if (auto_fix or interactive) and session.best_fix:
        fixed_path = file_path.with_suffix(".fixed.py")
        fixed_path.write_text(session.best_fix.fixed_code, encoding="utf-8")
        console.print(f"\n[bold green]Fixed code written to:[/] [cyan]{fixed_path}[/]")

    # Save report
    if save and session.state != AgentState.IDLE:
        _save_session_report(session)


@cli.command()
@click.option("--files", "-f", multiple=True, help="Specific example files to run")
def demo(files: tuple[str, ...]) -> None:
    """Run the debug agent on all example buggy files."""
    _print_header()

    examples_dir = Path(__file__).parent / "examples"
    if files:
        example_files = [examples_dir / f for f in files]
    else:
        example_files = sorted(examples_dir.glob("*.py"))

    console.print(f"[bold]Running demo on {len(example_files)} example files[/]\n")

    for i, path in enumerate(example_files, 1):
        console.print(Rule(f"[bold cyan]Example {i}/{len(example_files)}: {path.name}[/]"))

        code = path.read_text(encoding="utf-8")
        session = asyncio.run(_run_debug(code, path.name))
        _display_session_result(session, show_all_fixes=False)
        _save_session_report(session)

        if i < len(example_files):
            click.pause("\nPress Enter to continue to next example...")


@cli.command()
@click.argument("session_id")
def report(session_id: str) -> None:
    """Show a saved debug report by session ID."""
    _print_header()

    reports_dir = Path("reports")
    json_path = reports_dir / f"{session_id}.json"

    if not json_path.exists():
        console.print(f"[red]Report not found: {json_path}[/]")
        raise SystemExit(1)

    import json
    data = json.loads(json_path.read_text(encoding="utf-8"))
    session = DebugSession(**data)
    _display_session_result(session)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

async def _run_debug(code: str, filename: str) -> DebugSession:
    """Run the orchestrator with a live progress display."""
    from core.models import DebugSession
    session = DebugSession(original_code=code, filename=filename)

    state_messages = {
        AgentState.RUNNING_CODE: "Running code in sandbox...",
        AgentState.DEBUGGING: "Debug Agent analyzing bug...",
        AgentState.FIXING: "Fix Agent generating candidates...",
        AgentState.TESTING: "Test Agent running validation...",
        AgentState.COMPLETE: "Complete!",
        AgentState.FAILED: "Failed!",
    }

    current_status = ["Initializing..."]

    def on_state(state: AgentState, msg: str) -> None:
        current_status[0] = state_messages.get(state, state.value)

    def on_log(entry: AgentLogEntry) -> None:
        pass  # Suppress in non-verbose mode

    with Progress(
        SpinnerColumn(),
        TextColumn("[bold blue]{task.description}"),
        TimeElapsedColumn(),
        console=console,
        transient=False,
    ) as progress:
        task = progress.add_task("Initializing...", total=None)

        async def update_progress() -> None:
            while True:
                progress.update(task, description=current_status[0])
                await asyncio.sleep(0.2)

        from core.orchestrator import Orchestrator
        orchestrator = Orchestrator(on_state_change=on_state, on_log=on_log)

        update_task = asyncio.create_task(update_progress())
        try:
            result = await orchestrator.run(code=code, filename=filename, session=session)
        finally:
            update_task.cancel()
            try:
                await update_task
            except asyncio.CancelledError:
                pass

        progress.update(task, description="[bold green]Done![/]", completed=1, total=1)

    return result


def _save_session_report(session: DebugSession) -> None:
    """Save JSON and MD reports and print paths."""
    json_path, md_path = asyncio.run(_async_save(session))
    console.print(f"\n[dim]Reports saved:[/]")
    console.print(f"  [cyan]{json_path}[/]")
    console.print(f"  [cyan]{md_path}[/]")


async def _async_save(session: DebugSession):
    from core.orchestrator import save_report
    return await save_report(session)


if __name__ == "__main__":
    cli()
