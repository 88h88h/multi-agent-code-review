"""
Streamlit dashboard -- a thin client for api.py's /review endpoint, not a
reimplementation of anything. Talks to whatever REVIEW_API_URL points at:
the local FastAPI dev server for now, the deployed Lambda's API Gateway
URL once that exists (a one-line env var swap, no code change). Its own
minimal dependency set (dashboard/requirements.txt: streamlit + requests
only) since Render only needs to run this thin client, not the full
multi-agent backend.
"""

import os

import requests
import streamlit as st

API_URL = os.environ.get("REVIEW_API_URL", "http://127.0.0.1:8000")
API_KEY = os.environ.get("REVIEW_API_KEY", "")

SEVERITY_COLOR = {"high": "red", "medium": "orange", "low": "gray"}
SPECIALIST_SECTIONS = [
    ("Security", "security_findings", "blue"),
    ("Test Coverage", "test_coverage_findings", "violet"),
    ("Style", "style_findings", "green"),
]

st.set_page_config(page_title="Multi-Agent Code Review", page_icon=":mag:", layout="centered")

st.title("Self-Guarding Multi-Agent Code Review")
st.caption(
    "Paste Python code below. A supervisor decides which specialists "
    "actually review it, then their findings are combined below."
)

badge_cols = st.columns(3)
for col, (label, _, color) in zip(badge_cols, SPECIALIST_SECTIONS):
    with col:
        st.badge(label, color=color, width="stretch")

st.divider()

code = st.text_area("Code to review", height=250, placeholder="def get_user(user_id):\n    ...")

if st.button("Review", type="primary", width="stretch", disabled=not code.strip()):
    headers = {"X-API-Key": API_KEY} if API_KEY else {}
    with st.spinner("Running the multi-agent review..."):
        try:
            resp = requests.post(f"{API_URL}/review", json={"code": code}, headers=headers, timeout=60)
            resp.raise_for_status()
            review = resp.json()
        except requests.RequestException as e:
            st.error(f"Request failed: {e}")
            review = None

    if review:
        st.divider()

        if review.get("blocked"):
            st.error(f"Review blocked by guardrail: {review.get('block_reason')}")
        else:
            with st.container(border=True):
                st.subheader("Overall summary")
                st.write(review["overall_summary"])

            for label, key, accent in SPECIALIST_SECTIONS:
                findings = review.get(key)
                with st.container(border=True):
                    st.subheader(label)
                    if findings is None:
                        st.badge("Skipped by supervisor", color="gray")
                    elif not findings:
                        st.badge("No issues found", color="green")
                    else:
                        for f in findings:
                            badge_color = SEVERITY_COLOR.get(f["severity"], "gray")
                            cols = st.columns([1, 5])
                            with cols[0]:
                                st.badge(f["severity"].upper(), color=badge_color)
                            with cols[1]:
                                st.markdown(f"**{f['line_hint']}**")
                                st.caption(f["description"])

            pii_findings = review.get("pii_findings")
            if pii_findings:
                with st.container(border=True):
                    st.subheader("Possible PII")
                    for f in pii_findings:
                        cols = st.columns([1, 5])
                        with cols[0]:
                            st.badge(f["severity"].upper(), color=SEVERITY_COLOR.get(f["severity"], "gray"))
                        with cols[1]:
                            st.markdown(f"**{f['line_hint']}**")
                            st.caption(f["description"])
