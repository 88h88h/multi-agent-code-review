"""
Shared LLM client — one instance, reused everywhere structured output is
needed, so the model choice lives in exactly one place.

Calls load_dotenv() itself rather than relying on some OTHER module to
have called it first. Real bug this fixed: `from agents.llm import llm`
runs at import time, BEFORE the importing module's own load_dotenv() call
gets a chance to run — so GOOGLE_API_KEY wasn't loaded yet when this tried
to instantiate the client. Each module that needs env vars should ensure
they're loaded itself, not depend on import order elsewhere.
"""

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()

llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite")
# Switched from gemini-3.5-flash after hitting its free-tier quota mid-
# development: 20 requests/DAY, not per-minute — retry-with-backoff can't
# fix a daily cap. The lite tier has independent, more generous quota and
# verified structured-output parsing works identically. Still a specific
# numbered version, not a "-latest" alias — the eval-gate reasoning still
# applies.
