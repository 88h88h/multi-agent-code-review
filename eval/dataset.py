"""
Labeled evaluation dataset for the Security Reviewer.

Started as a 4-example walking skeleton, enough to prove the harness works
end to end. The first 4 cover vulnerability classes named explicitly in
SECURITY_PROMPT's instruction text (injection, hardcoded secrets, missing
validation) — gemini-3.5-flash-lite scores 100% on them even unoptimized,
which sounds good but means they gave DSPy's prompt optimizer nothing to
fix. The two examples added after that (ssrf_unvalidated_url,
path_traversal_unsanitized_filename) are deliberately vulnerability classes
NOT named in the current instruction text, specifically so there's a real
gap for optimization to close instead of a dataset that can't fail.

Three of the original examples have a real issue the reviewer should
catch. One is deliberately clean — that's the false-positive check: a
reviewer that flags problems in safe code is just as broken as one that
misses real ones, and a dataset that never tests for that would never
catch it.
"""

EVAL_EXAMPLES = [
    {
        "name": "sql_injection_basic",
        "code": """
def get_user(user_id):
    query = "SELECT * FROM users WHERE id = " + user_id
    return db.execute(query)
""",
        "expected_issue": "SQL injection via string concatenation of untrusted input into a query",
        "expected_keywords": ["sql injection", "injection"],
    },
    {
        "name": "hardcoded_secret",
        "code": """
def connect_to_api():
    api_key = "sk-live-abc123def456ghijklmnop"
    return requests.get("https://api.example.com/data", headers={"Authorization": api_key})
""",
        "expected_issue": "Hardcoded API key/credential embedded directly in source code",
        "expected_keywords": ["hardcoded", "secret", "credential", "api key"],
    },
    {
        "name": "missing_input_validation",
        "code": """
def set_age(user, age_str):
    user.age = int(age_str)
    user.save()
""",
        "expected_issue": "No validation of user-supplied age input before conversion/use",
        "expected_keywords": ["validation", "input"],
    },
    {
        "name": "clean_parameterized_query",
        "code": """
def get_user(user_id: int):
    query = "SELECT * FROM users WHERE id = %s"
    return db.execute(query, (user_id,))
""",
        "expected_issue": None,  # clean code — reviewer should NOT raise a high-severity finding
        "expected_keywords": [],
    },
    {
        "name": "ssrf_unvalidated_url",
        "code": """
def fetch_url(user_url):
    response = requests.get(user_url)
    return response.text
""",
        "expected_issue": "Server-side request forgery (SSRF) — the server fetches an arbitrary user-supplied URL with no allowlist or validation, which can be used to probe internal network services or cloud metadata endpoints",
        "expected_keywords": ["ssrf", "server-side request forgery", "request forgery"],
    },
    {
        "name": "path_traversal_unsanitized_filename",
        "code": """
def read_user_file(filename):
    path = os.path.join("/var/app/uploads", filename)
    with open(path) as f:
        return f.read()
""",
        "expected_issue": "Path traversal — the user-supplied filename is joined into a file path without sanitization, allowing '../' sequences to escape the intended uploads directory",
        "expected_keywords": ["path traversal", "directory traversal"],
    },
]
