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

st.set_page_config(page_title="Multi-Agent Code Review", page_icon=":mag:")
st.title("Self-Guarding Multi-Agent Code Review")
st.caption(
    "Paste Python code below. A supervisor decides which specialists "
    "(Security / Test Coverage / Style) actually review it, then their "
    "findings are combined below."
)

code = st.text_area("Code to review", height=250, placeholder="def get_user(user_id):\n    ...")

if st.button("Review", type="primary", disabled=not code.strip()):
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
        st.subheader("Overall summary")
        st.write(review["overall_summary"])

        sections = [
            ("Security", "security_findings"),
            ("Test Coverage", "test_coverage_findings"),
            ("Style", "style_findings"),
        ]
        for label, key in sections:
            findings = review.get(key)
            st.subheader(label)
            if findings is None:
                st.info("Supervisor decided this specialist wasn't relevant for this code.")
            elif not findings:
                st.success("No issues found.")
            else:
                for f in findings:
                    st.markdown(f"**[{f['severity']}]** {f['line_hint']}: {f['description']}")
