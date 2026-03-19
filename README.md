# AI Code Debugging & Fixing Agent

A production-grade multi-agent system that automatically detects, analyzes, fixes, and validates bugs in Python code — powered by Claude claude-opus-4-6.

```
  █████╗ ██╗    ██████╗ ███████╗██████╗ ██╗   ██╗ ██████╗
 ██╔══██╗██║    ██╔══██╗██╔════╝██╔══██╗██║   ██║██╔════╝
 ███████║██║    ██║  ██║█████╗  ██████╔╝██║   ██║██║  ███╗
 ██╔══██║██║    ██║  ██║██╔══╝  ██╔══██╗██║   ██║██║   ██║
 ██║  ██║██║    ██████╔╝███████╗██████╔╝╚██████╔╝╚██████╔╝
 ╚═╝  ╚═╝╚═╝    ╚═════╝ ╚══════╝╚═════╝  ╚═════╝  ╚═════╝
```

## Architecture

```
                      ┌──────────────────────┐
                      │    CLI / REST API     │
                      │   cli.py / api.py     │
                      └──────────┬───────────┘
                                 │
                      ┌──────────▼───────────┐
                      │     Orchestrator      │
                      │  State Machine FSM    │
                      │  IDLE→CODE→DEBUG→     │
                      │  FIX→TEST→COMPLETE    │
                      └──────────┬───────────┘
           ┌────────────┬────────┴──────┬────────────┐
           │            │               │             │
  ┌────────▼──────┐ ┌───▼────────┐ ┌───▼──────────┐ │
  │  Code Runner  │ │Debug Agent │ │  Fix Agent   │ │
  │  subprocess   │ │(claude-opus│ │(claude-opus  │ │
  │  + timeout    │ │ -4-6)      │ │ -4-6)        │ │
  └───────────────┘ └───┬────────┘ └──────┬───────┘ │
                        │  BugReport       │ 3 Fixes  │
                        └──────────┬───────┘         │
                                   │                  │
                          ┌────────▼──────────────┐   │
                          │     Test Agent        │   │
                          │  (claude-opus-4-6)    │   │
                          │  Generate + Run Tests │   │
                          │  Rank Fix Candidates  │   │
                          └────────────────────────┘   │
                                                        │
                          ┌────────────────────────┐   │
                          │    Report Generator    │◄──┘
                          │   JSON + Markdown      │
                          └────────────────────────┘
```

## Multi-Agent Pipeline

| Phase | Agent | Tools Used | Output |
|-------|-------|------------|--------|
| 1 | Code Runner | subprocess | `CodeRunResult` (stdout/stderr/rc) |
| 2 | Debug Agent | `analyze_syntax`, `classify_bug`, `identify_root_cause`, `estimate_severity` | `BugReport` |
| 3 | Fix Agent | `generate_fix_candidates`, `apply_fix`, `generate_diff`, `validate_syntax` | `list[FixCandidate]` (×3) |
| 4 | Test Agent | `generate_test_suite`, `execute_tests`, `rank_fixes` | `TestSuite`, `list[TestResult]`, best `FixCandidate` |

## Setup

### Prerequisites

- Python 3.11+
- Anthropic API key ([get one here](https://console.anthropic.com/settings/keys))

### Installation

```bash
# Clone or navigate to the project
cd ai-debug-agent

# Create virtual environment
python -m venv venv
source venv/bin/activate    # Linux/Mac
venv\Scripts\activate       # Windows

# Install dependencies
pip install -r requirements.txt

# Configure API key
cp .env.example .env
# Edit .env and set ANTHROPIC_API_KEY=your_key_here
```

### Quick Start

```bash
# Debug a single file
python cli.py debug examples/off_by_one.py

# Debug and auto-apply the best fix
python cli.py debug examples/logic_error.py --auto-fix

# Interactive mode — choose your fix
python cli.py debug examples/type_error.py --interactive

# Run all 8 example files as a demo
python cli.py demo

# Start the REST API server
python api.py
```

## CLI Commands

```
python cli.py debug <file.py>              # Analyze a buggy file
python cli.py debug <file.py> --auto-fix   # Auto-apply best fix
python cli.py debug <file.py> --interactive # Pick fix interactively
python cli.py demo                          # Demo all 8 examples
python cli.py report <session_id>           # View saved report
```

## REST API

Start the server: `python api.py` (runs on `http://localhost:8000`)

### Endpoints

```
POST   /debug                    — Submit code for debugging
GET    /debug/{session_id}       — Retrieve session by ID
POST   /debug/{session_id}/apply-fix  — Apply a specific fix
GET    /sessions                 — List all sessions
DELETE /sessions/{session_id}    — Delete a session
GET    /health                   — Health check
GET    /docs                     — Swagger UI (auto-generated)
```

### Example API Usage

```bash
# Debug code via API
curl -X POST http://localhost:8000/debug \
  -H "Content-Type: application/json" \
  -d '{
    "code": "def search(arr, x):\n    left, right = 0, len(arr)-1\n    while left < right:\n        mid = (left+right)//2\n        if arr[mid] == x: return mid\n        elif arr[mid] < x: left = mid+1\n        else: right = mid-1\n    return -1",
    "filename": "search.py",
    "auto_fix": true
  }'

# Apply a specific fix
curl -X POST http://localhost:8000/debug/{session_id}/apply-fix \
  -H "Content-Type: application/json" \
  -d '{"fix_id": "uuid-of-fix"}'
```

## Example Bug Files

| File | Bug Type | Description |
|------|----------|-------------|
| `off_by_one.py` | OffByOne | Binary search uses `<` instead of `<=`, missing last element |
| `type_error.py` | TypeMismatch | No type validation, strings used in arithmetic |
| `infinite_loop.py` | InfiniteLoop | Collatz step discards result without updating variable |
| `logic_error.py` | LogicError | Fibonacci update order wrong, diverges after F(4) |
| `null_pointer.py` | NullDereference | Dict access without `.get()` causes KeyError |
| `race_condition.py` | RaceCondition | Shared state accessed without threading.Lock |
| `memory_leak.py` | MemoryLeak | Event history list grows unbounded, no eviction |
| `async_bug.py` | AsyncError | `asyncio.create_task()` called without `await` |

## Example Output

```
  Bug Analysis
  ┌─────────────────────────────────────────┐
  │ Bug Type      │ OffByOne                │
  │ Severity      │  HIGH                   │
  │ Confidence    │ 95%                     │
  │ Affected Lines│ [17]                    │
  └─────────────────────────────────────────┘

  Root Cause
  ┌─────────────────────────────────────────────────────┐
  │ The while loop condition uses `left < right` instead│
  │ of `left <= right`, causing the last element to be  │
  │ skipped when target == arr[right].                  │
  └─────────────────────────────────────────────────────┘

  Test Results
  ┌──────────────────┬────────┬────────┬────────────┐
  │ Fix Approach     │ Passed │ Failed │   Status   │
  ├──────────────────┼────────┼────────┼────────────┤
  │ minimal_patch    │   8    │   0    │ ALL PASSED │
  │ refactor         │   8    │   0    │ ALL PASSED │
  │ defensive_coding │   7    │   1    │  FAILED    │
  └──────────────────┴────────┴────────┴────────────┘
```

## Project Structure

```
ai-debug-agent/
├── agents/
│   ├── debug_agent.py       # Bug detection via tool_use
│   ├── fix_agent.py         # Fix generation via tool_use
│   └── test_agent.py        # Test suite generation + execution
├── core/
│   ├── orchestrator.py      # State machine pipeline manager
│   ├── code_runner.py       # Sandboxed subprocess execution
│   ├── tool_definitions.py  # Anthropic tool_use JSON schemas
│   └── models.py            # Pydantic v2 data models
├── cli.py                   # Click + Rich CLI interface
├── api.py                   # FastAPI REST API
├── examples/                # 8 buggy Python demo files
├── reports/                 # Auto-saved JSON + MD reports
├── tests/                   # Pytest test suite
├── .env.example
├── requirements.txt
└── README.md
```

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `ANTHROPIC_API_KEY` | — | **Required.** Your Anthropic API key |
| `LOG_LEVEL` | `WARNING` | Log verbosity (DEBUG/INFO/WARNING/ERROR) |

## Running Tests

```bash
# Run the built-in test suite
pytest tests/ -v

# Run with coverage
pytest tests/ --cov=core --cov=agents -v
```

## Technical Details

- **Model**: `claude-opus-4-6` (latest Claude model)
- **Tool Use**: All structured outputs via Anthropic `tool_use` / function calling
- **Temperature**: 0.2 for debug/fix agents (deterministic), 0.4 for test agent (creative)
- **Max Tokens**: 4096 per API call
- **Retries**: 3 automatic retries with exponential backoff (SDK default)
- **Fix Retries**: Up to 2 fix regeneration attempts if tests fail
- **Sandbox**: `subprocess` with 10s timeout, temp files auto-cleaned
- **Async**: Full `asyncio` pipeline (`AsyncAnthropic` client)
- **Reports**: Auto-saved to `reports/` as JSON + Markdown after each session

## License

MIT
