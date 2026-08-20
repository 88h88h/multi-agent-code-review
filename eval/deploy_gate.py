"""
The eval-gated deploy mechanism — the actual centerpiece of this project.

Bring CI/CD regression discipline to agent behavior: a new version can't
become the deployed baseline unless it scores at least as well as the
version it would replace. Same idea as a test suite blocking a bad PR
merge, just with a score instead of a binary pass/fail, because LLM
behavior is probabilistic rather than deterministic.

Version = the current git commit hash, not a manually-typed label — ties
every eval score to an exact, reproducible snapshot of the code rather
than a name someone could forget to update.
"""

import subprocess
import sys
from datetime import datetime, timezone

from agents.tracing import get_connection
from eval.harness import run_eval


def init_deployments_schema() -> None:
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS deployments (
                id SERIAL PRIMARY KEY,
                version_label TEXT NOT NULL,
                score REAL NOT NULL,
                deployed_at TIMESTAMPTZ NOT NULL
            )
        """)


def get_current_version_label() -> str:
    result = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        capture_output=True, text=True, check=True,
    )
    return result.stdout.strip()


def get_current_baseline() -> dict | None:
    with get_connection() as conn:
        row = conn.execute("""
            SELECT version_label, score, deployed_at
            FROM deployments
            ORDER BY deployed_at DESC
            LIMIT 1
        """).fetchone()
    if row is None:
        return None
    return {"version_label": row[0], "score": row[1], "deployed_at": row[2]}


def approve_deployment(version_label: str, score: float) -> None:
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO deployments (version_label, score, deployed_at) VALUES (%s, %s, %s)",
            (version_label, score, datetime.now(timezone.utc)),
        )


def run_deploy_gate() -> bool:
    init_deployments_schema()

    candidate_label = get_current_version_label()
    print(f"Candidate version: {candidate_label}")
    print("Running eval harness against candidate...\n")
    candidate_score = run_eval(version_label=candidate_label)

    baseline = get_current_baseline()

    if baseline is None:
        print(f"\nNo existing baseline - this is the first deployment.")
        print(f"APPROVED: {candidate_label} becomes the new baseline at {candidate_score:.0%}.")
        approve_deployment(candidate_label, candidate_score)
        return True

    print(f"\nCurrent baseline: {baseline['version_label']} scored {baseline['score']:.0%}")
    print(f"Candidate:        {candidate_label} scored {candidate_score:.0%}")

    if candidate_score >= baseline["score"]:
        print(f"\nAPPROVED: candidate meets or beats the baseline. Deploying.")
        approve_deployment(candidate_label, candidate_score)
        return True

    print(f"\nBLOCKED: candidate regresses vs. baseline "
          f"({candidate_score:.0%} < {baseline['score']:.0%}). Not deploying.")
    return False


if __name__ == "__main__":
    approved = run_deploy_gate()
    sys.exit(0 if approved else 1)
