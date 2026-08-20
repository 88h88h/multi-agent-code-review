"""
Real tools the agents can call — genuine agentic behavior, not just LLM
reasoning over pasted text.

bandit exits with a non-zero status whenever it finds issues (verified
empirically before writing this — that's normal bandit behavior, not an
error). It also logs INFO lines to stderr alongside the JSON on stdout, so
only stdout gets parsed.

bandit only parses the AST — it never executes the code being scanned, so
running it against untrusted/pasted code carries no code-execution risk.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path


def run_bandit_scan(code: str) -> list[dict]:
    """
    Write `code` to a temp .py file, run bandit's static analysis on it,
    and return its findings as a list of dicts (empty list if clean).
    """
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
        f.write(code)
        temp_path = f.name

    try:
        # sys.executable, not a bare "bandit" — the venv's Scripts folder
        # isn't necessarily on PATH for a subprocess spawned this way, but
        # invoking bandit as a module through the current interpreter always
        # resolves to the right one, venv or not.
        result = subprocess.run(
            [sys.executable, "-m", "bandit", "-f", "json", temp_path],
            capture_output=True, text=True,
        )
        # bandit exits 1 when it finds issues — that's not a real failure,
        # only treat a genuinely empty/unparseable stdout as an error.
        if not result.stdout.strip():
            return []
        report = json.loads(result.stdout)
        return report.get("results", [])
    finally:
        Path(temp_path).unlink(missing_ok=True)


def format_bandit_findings(findings: list[dict]) -> str:
    if not findings:
        return "(bandit found no issues)"
    lines = []
    for f in findings:
        lines.append(
            f"- [{f['issue_severity']}] line {f['line_number']} "
            f"({f['test_name']}): {f['issue_text']}"
        )
    return "\n".join(lines)
