"""
pgvector-backed knowledge base of known vulnerability patterns — the
retrieval half of RAG for the Security Reviewer.

Sync Postgres access (psycopg), not async — same reasoning as the rest of
this project's DB code: nothing else is competing for a shared event loop
here, this is a straight-line script, so async adds complexity with no
benefit. Async earns its keep only when something ELSE needs the thread
free while waiting (see 02_async_await.py and notes_api/db.py for the
case where it does matter).
"""

import os

import psycopg
from dotenv import load_dotenv
from google import genai
from pgvector.psycopg import register_vector

load_dotenv()

EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIM = 3072  # verified empirically via embed_content(), not documented anywhere obvious

_client = genai.Client()


def embed(text: str) -> list[float]:
    result = _client.models.embed_content(model=EMBEDDING_MODEL, contents=text)
    return result.embeddings[0].values


def get_connection() -> psycopg.Connection:
    conn = psycopg.connect(os.environ["DATABASE_URL"])
    register_vector(conn)  # teaches psycopg how to send/receive Python lists as `vector` columns
    return conn


def init_schema() -> None:
    # Deliberately NOT using get_connection() here: register_vector() needs
    # the `vector` type to already exist in the database, but that type is
    # exactly what CREATE EXTENSION below is about to create — a chicken-
    # and-egg problem. Schema DDL doesn't touch vector data directly, so a
    # plain connection (no adapter registered) is fine for this part.
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS security_patterns (
                id SERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                embedding VECTOR({EMBEDDING_DIM}) NOT NULL
            )
        """)


# A small, curated set of well-known vulnerability patterns. This is the
# "knowledge" the Security Reviewer retrieves from — grounding its judgment
# in reference examples instead of reasoning from the model's parametric
# knowledge alone.
KNOWN_PATTERNS = [
    {
        "title": "SQL Injection via string concatenation",
        "description": "Building a SQL query by concatenating untrusted input directly into the query string allows an attacker to alter the query's structure. Always use parameterized queries or prepared statements instead.",
    },
    {
        "title": "Hardcoded credentials or API keys",
        "description": "Secrets embedded directly in source code get committed to version control and are visible to anyone with repo access. Load secrets from environment variables or a secrets manager instead.",
    },
    {
        "title": "Missing input validation on user-supplied data",
        "description": "Accepting user input without validating type, length, or format can lead to crashes, injection attacks, or unexpected downstream behavior. Validate at the boundary before the data is used.",
    },
    {
        "title": "Insecure deserialization of untrusted data",
        "description": "Deserializing data from an untrusted source (e.g. pickle.loads on user-controlled bytes) can allow arbitrary code execution. Prefer safe formats like JSON and validate/schema-check the result.",
    },
    {
        "title": "Broken access control / missing authorization check",
        "description": "An endpoint or function that performs a sensitive action without verifying the caller is authorized to act on that specific resource (e.g. fetching another user's record by ID with no ownership check).",
    },
    {
        "title": "Sensitive data written to logs",
        "description": "Logging passwords, tokens, or personal data in plaintext exposes them to anyone with log access and can violate compliance requirements. Redact or omit sensitive fields before logging.",
    },
]


def seed_if_empty() -> None:
    with get_connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM security_patterns").fetchone()[0]
        if count > 0:
            print(f"Knowledge base already has {count} patterns, skipping seed.")
            return
        for pattern in KNOWN_PATTERNS:
            embedding = embed(pattern["description"])
            conn.execute(
                "INSERT INTO security_patterns (title, description, embedding) VALUES (%s, %s, %s)",
                (pattern["title"], pattern["description"], embedding),
            )
        print(f"Seeded {len(KNOWN_PATTERNS)} patterns.")


def retrieve_similar_patterns(code: str, top_k: int = 3) -> list[dict]:
    """
    Embed the given code and return the top_k most similar known
    vulnerability patterns, ordered by similarity (most similar first).

    `<=>` is pgvector's cosine-distance operator — smaller distance means
    more similar, so ORDER BY it ascending gives nearest neighbors first.

    The explicit `%s::vector` cast matters: unlike the INSERT in
    seed_if_empty() (where the target column's type tells Postgres how to
    interpret the parameter), this parameter appears in a bare ORDER BY
    with no column context — Postgres defaults to treating a Python list
    as a plain float array, which has no <=> operator defined against
    `vector`. The cast removes the ambiguity.
    """
    query_embedding = embed(code)
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT title, description
            FROM security_patterns
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (query_embedding, top_k),
        ).fetchall()
    return [{"title": row[0], "description": row[1]} for row in rows]


if __name__ == "__main__":
    init_schema()
    seed_if_empty()
