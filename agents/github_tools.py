"""
Direct GitHub REST API calls -- no wrapper library (PyGithub, etc). Three
thin operations (create a PR, fetch its changed files, post a comment)
don't earn an extra dependency layer, same reasoning as calling
google-genai directly elsewhere in this project instead of hiding behind
another SDK.

Auth: a fine-grained personal access token in GITHUB_TOKEN (.env), scoped
to just this repo, with Pull requests (read/write) and Contents
(read/write) permissions -- same "you create it, paste it, I never see
it" pattern as the Gemini API key.
"""

import os

import requests
from dotenv import load_dotenv

load_dotenv()

API_BASE = "https://api.github.com"


def _headers() -> dict:
    token = os.environ["GITHUB_TOKEN"]
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def create_pr(owner: str, repo: str, title: str, body: str, head: str, base: str = "master") -> dict:
    url = f"{API_BASE}/repos/{owner}/{repo}/pulls"
    resp = requests.post(url, headers=_headers(), json={
        "title": title, "body": body, "head": head, "base": base,
    })
    resp.raise_for_status()
    return resp.json()


def fetch_pr_files(owner: str, repo: str, pr_number: int) -> list[dict]:
    """Each entry has, among other fields: filename, status, patch (the unified diff text)."""
    url = f"{API_BASE}/repos/{owner}/{repo}/pulls/{pr_number}/files"
    resp = requests.get(url, headers=_headers())
    resp.raise_for_status()
    return resp.json()


def post_pr_comment(owner: str, repo: str, pr_number: int, body: str) -> dict:
    # A general (non-inline) PR comment is technically an issue comment --
    # GitHub models every PR as an issue under the hood. Inline comments
    # anchored to a specific diff line are a different endpoint requiring
    # a commit SHA + position; deliberately out of scope for v1, which
    # posts one summary comment covering the whole PR.
    url = f"{API_BASE}/repos/{owner}/{repo}/issues/{pr_number}/comments"
    resp = requests.post(url, headers=_headers(), json={"body": body})
    resp.raise_for_status()
    return resp.json()


def extract_added_lines(patch: str) -> str:
    """
    A unified diff patch -> just the newly added lines, '+' stripped.
    Known v1 simplification: this reviews added lines in isolation, not
    the full file with surrounding context -- stated plainly, not hidden.
    """
    lines = []
    for line in patch.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            lines.append(line[1:])
    return "\n".join(lines)
