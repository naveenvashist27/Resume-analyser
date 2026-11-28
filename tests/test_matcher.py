import json
from pathlib import Path

from fastapi.testclient import TestClient

from resume_matcher import analyze
from resume_matcher.api import app
from resume_matcher.normalize import InputValidationError

D = Path(__file__).resolve().parent.parent / "sample_data"
JD = (D / "job_description.txt").read_text(encoding="utf-8")
SK = json.loads((D / "required_skills.json").read_text(encoding="utf-8"))
client = TestClient(app)
FILLER_JD = "We are hiring an engineer to build and maintain backend web services for our platform team."


def sample(name):
    return analyze(JD, (D / "resumes" / f"{name}.txt").read_text(encoding="utf-8"), SK)


def codes(fn, *a):
    try:
        fn(*a)
    except InputValidationError as e:
        return {x["code"] for x in e.errors}
    raise AssertionError("expected InputValidationError")


def found(skill, text):
    r = analyze(FILLER_JD, text + " Also general backend development work.", [skill])
    return bool(r["matched_skills"])


# ---- ranking of the sample cases -------------------------------------------------
def test_expected_ranking():
    s = {n: sample(n)["similarity_score"] for n in
         ["1_strong_match", "2_partial_match", "4_keyword_heavy_weak", "3_unrelated_profile"]}
    assert s["1_strong_match"] > s["2_partial_match"] > s["4_keyword_heavy_weak"] > s["3_unrelated_profile"]


def test_strong_has_no_missing_and_partial_lists_gaps():
    assert sample("1_strong_match")["missing_skills"] == []
    assert {"FastAPI", "PostgreSQL", "Docker", "pytest", "AWS"} <= set(sample("2_partial_match")["missing_skills"])


def test_keyword_stuffing_flagged_and_capped():
    r = sample("4_keyword_heavy_weak")
    assert any("stuffing" in w for w in r["warnings"]) and r["similarity_score"] <= 30


# ---- empty / invalid input is rejected --------------------------------------------
def test_empty_resume_rejected():
    assert "empty" in codes(analyze, JD, "", SK)


def test_whitespace_only_rejected():
    assert "empty" in codes(analyze, JD, " \n\t    ", SK)


def test_symbols_digits_zero_width_only_rejected():
    assert "no_readable_text" in codes(analyze, JD, "12345 ---- !!! ###", SK)
    assert "no_readable_text" in codes(analyze, JD, "​​﻿", SK)


def test_bad_types_and_skills_rejected():
    assert "invalid_type" in codes(analyze, JD, 123, SK)
    assert "invalid_type" in codes(analyze, None, "text here", SK)
    assert "empty" in codes(analyze, JD, "python dev", [])
    assert "empty" in codes(analyze, JD, "python dev", ["", "  "])
    assert "invalid_type" in codes(analyze, JD, "python dev", "Python")


def test_all_errors_reported_together():
    try:
        analyze("", "  ", [])
    except InputValidationError as e:
        assert {x["field"] for x in e.errors} == {"job_description", "resume_text", "required_skills"}


# ---- aliases / case variations -----------------------------------------------------
def test_aliases_and_case():
    assert found("Node.js", "Built services in NodeJS and deployed them.")
    assert found("Node.js", "Experience with node js and express.")
    assert found("Node.js", "Wrote APIs using NODE.JS daily.")
    assert found("Node.js", "Used node-js for tooling.")
    assert found("Next.js", "Created storefronts with NextJS.")
    assert found("next js", "Created storefronts with Next.js.")
    assert found("PostgreSQL", "Tuned Postgres queries.")
    assert found("Kubernetes", "Operated clusters on k8s.")
    assert found("python", "Wrote PYTHON scripts.")
    assert found("C#", "Built services in C# and csharp.")
    assert found(".NET", "Maintained a .NET application.")
    assert found("C++", "Wrote C++ drivers.")


# ---- false matches (substring / look-alike) ----------------------------------------
def test_no_false_substring_matches():
    assert not found("Java", "Wrote JavaScript front ends.")
    assert not found("SQL", "Administered MySQL and NoSQL stores.")
    assert not found("Git", "Handled digital records and digits.")
    assert not found("React", "Built reactive pipelines.")
    assert not found("Express", "She expressed interest in the project.")
    assert not found(".NET", "Managed internet and network setup.")
    assert not found("Node.js", "Walked the node graph of a tree.")     # bare "node" is not Node.js
    assert not found("node", "Used Node.js for tooling.")               # and "node" skill != Node.js
    assert not found("C", "Wrote C++ and C# code.")
    assert not found("R", "Worked in R&D on prototypes.")
    assert not found("Go", "Plans to go to market; used Google Cloud.")
    assert found("Go", "Wrote microservices in Go.")                    # but real Go still matches


# ---- documented limitation: stuffing disguised as sentences is NOT detected --------
def test_known_limitation_sentence_style_stuffing_evades_detection():
    fake = "\n".join(f"- Worked with {s} on projects." for s in SK) + "\nNo other history."
    r = analyze(JD, fake, SK)
    assert r["matched_skills"] == SK                       # all skills "found"
    assert not any("stuffing" in w for w in r["warnings"])  # ...and nothing flagged
    assert r["components"]["skill_coverage_score"] == 100   # full coverage credit: a false positive


# ---- API --------------------------------------------------------------------------
def test_api_valid():
    r = client.post("/match", json={"job_description": JD, "required_skills": SK,
                                    "resume_text": (D / "resumes/1_strong_match.txt").read_text(encoding="utf-8")})
    b = r.status_code, r.json()
    assert b[0] == 200 and 0 <= b[1]["similarity_score"] <= 100
    assert set(b[1]) >= {"similarity_score", "matched_skills", "missing_skills", "explanation"}
    assert "not hiring probability" in b[1]["explanation"]


def test_api_rejections():
    base = {"job_description": JD, "required_skills": SK, "resume_text": "x"}
    for resume, code in [("", "empty"), ("   \n ", "empty"), ("### 123", "no_readable_text"), (42, "invalid_type")]:
        r = client.post("/match", json={**base, "resume_text": resume})
        assert r.status_code == 422 and r.json()["errors"][0]["code"] == code, (resume, r.json())
    r = client.post("/match", json={"job_description": JD})
    assert r.status_code == 422 and {e["code"] for e in r.json()["errors"]} == {"missing"}
    assert client.post("/match", content="not json").status_code == 422
