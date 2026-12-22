import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from resume_matcher import FileParseError, extract_text, rank
from resume_matcher.api import app
from resume_matcher.normalize import InputValidationError
from resume_matcher.parsing import MAX_FILE_BYTES, MAX_FILES
from tests.fixtures import make_docx, make_pdf

D = Path(__file__).resolve().parent.parent / "sample_data"
JD = (D / "job_description.txt").read_text(encoding="utf-8")
SK = json.loads((D / "required_skills.json").read_text(encoding="utf-8"))
STRONG = (D / "resumes" / "1_strong_match.txt").read_text(encoding="utf-8")
PARTIAL = (D / "resumes" / "2_partial_match.txt").read_text(encoding="utf-8")
UNRELATED = (D / "resumes" / "3_unrelated_profile.txt").read_text(encoding="utf-8")
client = TestClient(app)

PDF_LINES = ["Jane Doe - Backend Engineer",
             "Built REST APIs in Python with FastAPI backed by PostgreSQL.",
             "Containerised services with Docker and deployed them on AWS."]


def ascii_lines(text: str) -> list[str]:
    return [ln.encode("ascii", "ignore").decode() for ln in text.splitlines() if ln.strip()]


def codes(fn, *a):
    try:
        fn(*a)
    except FileParseError as e:
        return e.error["code"]
    raise AssertionError("expected FileParseError")


# ---- parsing ----------------------------------------------------------------------
def test_extract_pdf():
    text = extract_text("cv.pdf", make_pdf(PDF_LINES))
    assert "FastAPI" in text and "PostgreSQL" in text and "Docker" in text


def test_extract_docx_including_tables():
    data = make_docx(["Jane Doe", "Built REST APIs in Python."], table=[["Skills", "Docker, AWS"]])
    text = extract_text("CV.DOCX", data)
    assert "Built REST APIs in Python." in text and "Docker, AWS" in text


def test_extract_txt_utf8_and_cp1252():
    assert extract_text("cv.txt", "Café Python".encode()) == "Café Python"
    assert extract_text("cv.txt", "Café Python".encode("cp1252")) == "Café Python"


def test_parse_errors():
    assert codes(extract_text, "cv.png", b"\x89PNG") == "unsupported_type"
    assert codes(extract_text, "cv", b"text") == "unsupported_type"
    assert codes(extract_text, "cv.pdf", b"") == "empty"
    assert codes(extract_text, "cv.pdf", b"not a pdf at all") == "unreadable_file"
    assert codes(extract_text, "cv.docx", b"not a zip") == "unreadable_file"
    assert codes(extract_text, "cv.txt", b"x" * (MAX_FILE_BYTES + 1)) == "file_too_large"
    assert codes(extract_text, "blank.pdf", make_pdf([])) == "no_readable_text"


def test_pdf_resume_scores_like_its_text():
    from resume_matcher import analyze

    lines = ascii_lines(STRONG)
    from_pdf = analyze(JD, extract_text("cv.pdf", make_pdf(lines)), SK)
    from_text = analyze(JD, "\n".join(lines), SK)
    assert from_pdf["matched_skills"] == from_text["matched_skills"]
    assert abs(from_pdf["similarity_score"] - from_text["similarity_score"]) <= 2


# ---- ranking ----------------------------------------------------------------------
def test_rank_orders_and_reports_rejections():
    out = rank(JD, [("unrelated", UNRELATED), ("strong", STRONG), ("empty", "  "), ("partial", PARTIAL)], SK)
    assert [r["name"] for r in out["ranked"]] == ["strong", "partial", "unrelated"]
    assert [r["rank"] for r in out["ranked"]] == [1, 2, 3]
    assert [r["name"] for r in out["rejected"]] == ["empty"]
    assert out["rejected"][0]["errors"][0]["code"] == "empty"


def test_rank_rejects_bad_job_for_whole_batch():
    with pytest.raises(InputValidationError) as e:
        rank("", [("a", STRONG)], [])
    assert {x["field"] for x in e.value.errors} == {"job_description", "required_skills"}


# ---- API: /match/file -------------------------------------------------------------
def test_api_match_file_pdf_and_docx():
    for name, data in [("cv.pdf", make_pdf(ascii_lines(STRONG))), ("cv.docx", make_docx(STRONG.splitlines()))]:
        r = client.post("/match/file", files={"resume": (name, data)},
                        data={"job_description": JD, "required_skills": json.dumps(SK)})
        assert r.status_code == 200, r.json()
        assert r.json()["missing_skills"] == [] and r.json()["similarity_score"] >= 70


def test_api_match_file_jd_as_file_and_comma_skills():
    r = client.post("/match/file",
                    files={"resume": ("cv.txt", PARTIAL.encode()),
                           "job_description_file": ("jd.docx", make_docx(JD.splitlines()))},
                    data={"required_skills": "Python, FastAPI, Docker"})
    assert r.status_code == 200 and r.json()["matched_skills"] == ["Python"]


def test_api_match_file_errors():
    form = {"job_description": JD, "required_skills": "Python"}
    r = client.post("/match/file", files={"resume": ("cv.exe", b"MZ")}, data=form)
    assert r.status_code == 415 and r.json()["errors"][0]["code"] == "unsupported_type"
    r = client.post("/match/file", files={"resume": ("cv.txt", b"a" * (MAX_FILE_BYTES + 10))}, data=form)
    assert r.status_code == 413 and r.json()["errors"][0]["code"] == "file_too_large"
    r = client.post("/match/file", files={"resume": ("cv.pdf", b"garbage")}, data=form)
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "unreadable_file"
    r = client.post("/match/file", files={"resume": ("cv.txt", b"Python developer")},
                    data={"required_skills": "Python"})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "job_description"
    r = client.post("/match/file", files={"resume": ("cv.txt", b"Python developer")},
                    data={"job_description": JD, "required_skills": "[broken"})
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "invalid_json"
    r = client.post("/match/file", data=form)
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "missing"


# ---- API: /rank -------------------------------------------------------------------
def test_api_rank_mixed_files_and_text():
    files = [("resumes", ("strong.pdf", make_pdf(ascii_lines(STRONG)))),
             ("resumes", ("unrelated.docx", make_docx(UNRELATED.splitlines()))),
             ("resumes", ("broken.pdf", b"garbage"))]
    r = client.post("/rank", files=files,
                    data={"job_description": JD, "required_skills": json.dumps(SK), "resume_texts": [PARTIAL]})
    assert r.status_code == 200, r.json()
    body = r.json()
    assert [x["name"] for x in body["ranked"]] == ["strong.pdf", "text_1", "unrelated.docx"]
    assert body["rejected"][0]["name"] == "broken.pdf"
    assert body["rejected"][0]["errors"][0]["code"] == "unreadable_file"
    assert "NOT a hiring probability" in body["disclaimer"]


def test_api_rank_errors():
    r = client.post("/rank", data={"job_description": JD, "required_skills": "Python"})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "resumes"
    r = client.post("/rank", data={"job_description": JD, "required_skills": "Python",
                                   "resume_texts": ["Python dev"] * (MAX_FILES + 1)})
    assert r.status_code == 413 and r.json()["errors"][0]["code"] == "too_many_files"
    r = client.post("/rank", data={"job_description": " ", "required_skills": "Python", "resume_texts": ["x"]})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "job_description"
