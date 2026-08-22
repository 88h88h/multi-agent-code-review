"""
Demo module -- deliberately small, with a real untested error branch.
Exists to give the GitHub PR-review pipeline (agents/github_tools.py +
agents/tools.py's pytest-coverage integration) genuine data to work with:
a real repo, real tests, and a real coverage gap, not a synthetic example.
Not part of the actual multi-agent-code-review application logic.
"""


def divide(a, b):
    if b == 0:
        raise ValueError("cannot divide by zero")
    return a / b


def add(a, b):
    return a + b
