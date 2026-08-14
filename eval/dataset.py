"""
Labeled evaluation dataset for the Security Reviewer.

Deliberately small (4 examples) — this is the walking-skeleton eval set,
enough to prove the harness works end to end. Expanding it is cheap once
the mechanism is proven: add another dict to the list below.

Three examples have a real issue the reviewer should catch. One is
deliberately clean — that's the false-positive check: a reviewer that
flags problems in safe code is just as broken as one that misses real
ones, and a dataset that never tests for that would never catch it.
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
]
