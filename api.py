"""
FastAPI wrapper around run_review() -- the review logic itself doesn't
change at all here, this just exposes it over HTTP so API Gateway/Lambda
(via lambda_handler.py's Mangum adapter) can call it, and so the Streamlit
dashboard has something to call.

Auth: a single shared-secret header check (X-API-Key against the API_KEY
env var), not full OAuth/JWT -- deliberately scoped for a low-traffic
single-tenant portfolio demo, not multi-tenant production auth. If
API_KEY isn't set at all, auth is skipped -- convenient for local dev
(matches try_reviewer.py's no-auth local usage); the deployed Lambda
always has API_KEY set via Terraform, so auth is genuinely enforced there.
"""

import os

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from agents.graph import run_review
from agents.schemas import AggregatedReview

load_dotenv()

app = FastAPI(title="Multi-Agent Code Review API")


class ReviewRequest(BaseModel):
    code: str


def _check_api_key(x_api_key: str | None) -> None:
    expected = os.environ.get("API_KEY")
    if expected and x_api_key != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/review", response_model=AggregatedReview)
def review(request: ReviewRequest, x_api_key: str | None = Header(default=None)) -> AggregatedReview:
    _check_api_key(x_api_key)
    return run_review(request.code)
