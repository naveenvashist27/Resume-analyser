"""Streamlit UI: rank several resumes against one job description.

Run:  streamlit run app.py
All scoring and parsing lives in the resume_matcher package; this file is only presentation.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from resume_matcher import FileParseError, extract_text, rank
from resume_matcher.normalize import InputValidationError, parse_skill_list
from resume_matcher.parsing import MAX_FILE_BYTES, MAX_FILES, SUPPORTED_EXTENSIONS

SAMPLE_DIR = Path(__file__).resolve().parent / "sample_data"
FILE_TYPES = [e.lstrip(".") for e in SUPPORTED_EXTENSIONS]


def load_samples() -> None:
    st.session_state["jd"] = (SAMPLE_DIR / "job_description.txt").read_text(encoding="utf-8")
    st.session_state["skills"] = ", ".join(
        json.loads((SAMPLE_DIR / "required_skills.json").read_text(encoding="utf-8")))
    st.session_state["use_samples"] = True


def results_table(ranked: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([{
        "Rank": r["rank"],
        "Resume": r["name"],
        "Score": r["similarity_score"],
        "Skill coverage": r["components"]["skill_coverage_score"],
        "Text similarity": r["components"]["tfidf_similarity_score"],
        "Matched": ", ".join(r["matched_skills"]) or "-",
        "Missing": ", ".join(r["missing_skills"]) or "-",
    } for r in ranked])


def main() -> None:
    st.set_page_config(page_title="Resume Matcher", layout="wide")
    st.title("Resume Matcher")
    st.caption("Rank resumes by relevance to a job description. Decision support only: the score "
               "is not a hiring probability.")

    left, right = st.columns(2)
    with left:
        st.subheader("Job")
        jd_file = st.file_uploader("Upload JD (optional)", type=FILE_TYPES, key="jd_file")
        jd_text = st.text_area("...or paste the job description", key="jd", height=220)
        skills_raw = st.text_input("Required skills (comma-separated)", key="skills",
                                   placeholder="Python, FastAPI, SQL, Docker")
        st.button("Load sample job and resumes", on_click=load_samples)
    with right:
        st.subheader("Resumes")
        uploads = st.file_uploader(f"Upload up to {MAX_FILES} resumes "
                                   f"({', '.join(FILE_TYPES)}, max {MAX_FILE_BYTES // 1_048_576} MB each)",
                                   type=FILE_TYPES, accept_multiple_files=True)
        use_samples = st.checkbox("Include the bundled sample resumes", key="use_samples")

    if not st.button("Rank resumes", type="primary"):
        return

    entries, rejected = [], []
    if jd_file is not None:
        try:
            jd_text = extract_text(jd_file.name, jd_file.getvalue(), "job_description_file")
        except FileParseError as e:
            st.error(e.error["message"])
            return
    for f in uploads or []:
        try:
            entries.append((f.name, extract_text(f.name, f.getvalue(), "resume")))
        except FileParseError as e:
            rejected.append({"name": f.name, "errors": [e.error]})
    if use_samples:
        entries += [(p.name, p.read_text(encoding="utf-8")) for p in sorted((SAMPLE_DIR / "resumes").glob("*.txt"))]
    if not entries and not rejected:
        st.warning("Upload at least one resume or include the sample resumes.")
        return
    if len(entries) + len(rejected) > MAX_FILES:
        st.warning(f"Only the first {MAX_FILES} resumes are ranked.")
        entries = entries[:MAX_FILES]

    try:
        result = rank(jd_text, entries, parse_skill_list(skills_raw))
    except InputValidationError as e:
        for err in e.errors:
            st.error(err["message"])
        return

    ranked = result["ranked"]
    if ranked:
        st.subheader("Ranking")
        st.dataframe(results_table(ranked), hide_index=True,
                     column_config={"Score": st.column_config.ProgressColumn(
                         "Score", min_value=0, max_value=100, format="%d")})
        st.subheader("Explanations")
        for r in ranked:
            with st.expander(f"#{r['rank']}  {r['name']}  -  {r['similarity_score']}/100"):
                st.write(r["explanation"])
                for w in r["warnings"]:
                    st.warning(w)
                if r["evidence"]:
                    st.markdown("**Evidence**")
                    st.table(pd.DataFrame(
                        [{"Skill": k, "Resume line": v} for k, v in r["evidence"].items()]))
    for item in rejected + result["rejected"]:
        st.error(f"{item['name']}: " + "; ".join(e["message"] for e in item["errors"]))
    st.info(result["disclaimer"])


main()
