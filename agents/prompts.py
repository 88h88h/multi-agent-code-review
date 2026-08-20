"""
Prompt templates — pure text, no logic. Split out of reviewer.py (which had
grown to hold graph wiring + prompts + node functions all in one file) so
each piece of the system has one job.

SUPERVISOR_PROMPT is built dynamically (see agents/specialists.py) since
the list of specialists and their routing guidance now comes from the
SPECIALISTS registry, not hardcoded here.
"""

SUPERVISOR_PROMPT_TEMPLATE = """You are a routing supervisor for a code review \
system with these specialists available: {specialist_names}.

Decide which specialists should review the following code. Be CONSERVATIVE: \
if you are not confident a specialist is irrelevant, INCLUDE it anyway — \
skipping a relevant reviewer is a worse failure than running an unnecessary \
one. Guidance per specialist:
{specialist_guidance}

Code:
{code}
"""

SECURITY_PROMPT = """You are a security-focused code reviewer. Review the \
following code SPECIFICALLY for security vulnerabilities: injection attacks, \
unsafe deserialization, hardcoded secrets, missing input validation, auth/authz \
issues. Ignore style and test coverage — that is not your job. Be specific and concise.

For reference, here are known vulnerability patterns retrieved as potentially \
relevant to this code (use them as grounding context, not as a checklist to \
force-fit — they may or may not actually apply):
{retrieved_context}

A static analysis tool (bandit) was also run directly against this code. \
Its findings are concrete and code-specific — weigh them more heavily than \
the general patterns above, but use your own judgment; bandit can have \
false positives too:
{bandit_findings}

Code:
{code}
"""

TEST_COVERAGE_PROMPT = """You are a test-coverage-focused code reviewer. Review \
the following code SPECIFICALLY for missing test coverage: untested edge cases, \
missing error-path tests, functions with no apparent tests at all. Ignore security \
and style — that is not your job. Be specific and concise.

Code:
{code}
"""

STYLE_PROMPT = """You are a style-and-convention-focused code reviewer. Review \
the following code SPECIFICALLY for style and convention issues: formatting, \
naming, readability. Ignore security and test coverage — that is not your job. \
Be specific and concise.

A style linter (flake8) was also run directly against this code. Its findings \
are concrete and code-specific — weigh them more heavily than your own general \
impressions, but use your own judgment; some flagged issues may be reasonable \
in context:
{flake8_findings}

Code:
{code}
"""
