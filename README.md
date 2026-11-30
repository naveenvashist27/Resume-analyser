# Resume ↔ Job Description Relevance Matcher

A Python service that compares resume text with a job description (JD) and a list of required skills,
and returns a **relevance score (0-100)**, **matched skills**, **missing skills** and a short
explanation. It is **decision support for a recruiter**: the score measures how closely the text
matches the JD. It is **not** a hiring probability and never makes a pass/fail decision.

All sample data is fictional. No real candidate data is used.

## Setup

Requires Python 3.10+.

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate        macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
# 1. API server (interactive docs at http://localhost:8000/docs)
uvicorn resume_matcher.api:app --port 8000

# 2. CLI on the bundled sample resumes
python -m resume_matcher.cli --samples

# 3. CLI on your own files
python -m resume_matcher.cli --jd jd.txt --resume cv.txt --skills "Python,FastAPI,Node.js"

# 4. Expected-vs-actual ranking of the five sample cases
python evaluate_samples.py

# 5. Tests
pytest -q
```

## API

`POST /match` (also `GET /health`)

Request body:

| Field | Type | Notes |
|---|---|---|
| `job_description` | string | non-empty, must contain readable words |
| `resume_text` | string | same rules |
| `required_skills` | list of strings | at least one non-blank skill, max 100 |

Sample request (uses the partial-match sample; body in [sample_data/sample_request.json](sample_data/sample_request.json)):

```bash
curl -X POST http://localhost:8000/match \
  -H "Content-Type: application/json" \
  -d @sample_data/sample_request.json
```

Or inline:

```bash
curl -X POST http://localhost:8000/match -H "Content-Type: application/json" \
  -d '{"job_description": "Python backend developer building REST APIs with FastAPI, Node.js and Next.js.",
       "resume_text": "Built REST APIs in Python with FastAPI. Frontend work in NextJS.",
       "required_skills": ["Python", "FastAPI", "Node.js", "Next.js"]}'
```

Response to the first request (abridged; real outputs for every sample are in [sample_outputs/](sample_outputs/)):

```json
{
  "similarity_score": 37,
  "matched_skills": ["Python", "REST API", "SQL", "Git"],
  "missing_skills": ["FastAPI", "PostgreSQL", "Docker", "pytest", "AWS"],
  "explanation": "Relevance score 37/100 indicates low overlap with the job description: 4 of 9 required skills found (missing: ...); text similarity to the JD is 18/100. This reflects relevance of the text, not hiring probability.",
  "components": {"skill_coverage_score": 44, "tfidf_similarity_score": 18},
  "evidence": {"Python": "- Developed web applications in Python with Flask for policy management."},
  "warnings": [],
  "disclaimer": "This score measures how closely the resume text matches the job description. It is NOT a hiring probability ..."
}
```

Invalid input returns HTTP 422 with a clear error list, e.g. whitespace-only resume:

```json
{"errors": [{"field": "resume_text", "code": "empty", "message": "Resume text is only whitespace. Provide the resume text as text."}]}
```

Error codes: `empty`, `no_readable_text` (only digits/symbols/invisible characters), `invalid_type`,
`missing`, `too_long`, `too_many`, `invalid_skill`, `invalid_json`.

## Sample inputs and outputs

| Path | Content |
|---|---|
| [sample_data/job_description.txt](sample_data/job_description.txt) | One fictional Python Developer JD |
| [sample_data/required_skills.json](sample_data/required_skills.json) | 9 required skills |
| [sample_data/resumes/](sample_data/resumes/) | 5 fictional cases: strong match, partial match, unrelated profile, keyword-heavy weak profile, empty input |
| [sample_outputs/](sample_outputs/) | JSON result for each case (regenerate with `python generate_sample_outputs.py`) |

Results on the sample set (ranking expected in advance: strong > partial > keyword-heavy > unrelated):

| Case | Score | Expected rank | Actual rank |
|---|---|---|---|
| 1 Strong match | 79 | 1 | 1 |
| 2 Partial match | 37 | 2 | 2 |
| 4 Keyword-heavy, weak | 30 (would be 38 without the stuffing cap) | 3 | 3 |
| 3 Unrelated profile | 1 | 4 | 4 |
| 5 Empty input | rejected (HTTP 422) | rejected | rejected |

## Approach (in plain words)

1. **Clean and validate** the text: normalise Unicode, strip invisible characters, collapse whitespace,
   and reject empty, whitespace-only, symbol-only or wrongly-typed input with clear errors.
2. **Skills:** look for each required skill in the resume using whole-word matching, ignoring case,
   with automatic separator variants (`Node.js` = `nodejs` = `node js`) and a small alias table
   (`Postgres`, `k8s`). This avoids false matches such as `Java` in `JavaScript` or `SQL` in `MySQL`.
   Skills found only in a bare keyword list get partial credit.
3. **Text similarity:** TF-IDF vectors of the JD and resume, compared with cosine similarity.
4. **Score** = 70% skill coverage + 30% text similarity, plus an explanation. If most skills appear
   only in keyword lists, the score is capped at 30 and flagged.

Why TF-IDF and not sentence embeddings: it is offline, fast, deterministic and explainable, which
suits a tool whose output a recruiter must be able to question. Embeddings would handle paraphrases
better, at the cost of a model download and less transparency. Details in [APPROACH.md](APPROACH.md).

## Limitations

- **Keyword stuffing is only partly caught.** It is detected when skills sit in bare lists. Keywords
  wrapped in sentences ("Worked with Docker on projects.") are not flagged and get full credit (a test
  documents this). On the sample set the stuffed resume would score 38 without the cap versus 37 for
  the genuine partial match, so the ranking depends on that hand-picked cap.
- **No semantic understanding:** related skills (Flask vs FastAPI) or paraphrases are not recognised
  unless listed as aliases. Negation ("no Docker experience") is not understood.
- **Weights are hand-chosen, not learned:** 70/30 split, 0.4 list-only credit, the 0.5 similarity
  calibration, and the 70/40 "strong/low" bands. TF-IDF is fitted on just two documents.
- **Not validated:** only four fictional resumes were checked, for ordering. No accuracy,
  precision/recall or agreement with recruiters has been measured.
- Plain text only (no PDF/DOCX parsing or OCR); English only; small alias table.
- Scores can reflect bias in how resumes are written (e.g. keyword-rich styles). Use for triage
  support only, with human review.

## Time spent

Approximately **30-40 minutes** (planning, implementation, tests, documentation).

## AI disclosure

This project was built with the help of **Claude** (Anthropic's AI assistant, via Claude Code). Claude
assisted with the code, tests, sample data and documentation. I reviewed the output, ran the tests and
evaluation script myself, and can explain the code and design choices.

## Project layout

```
resume_matcher/   matcher.py (scoring), normalize.py (validation/cleaning), api.py (FastAPI), cli.py
sample_data/      JD, required skills, 5 fictional resumes, sample API request
sample_outputs/   JSON output per sample resume
tests/            ranking, validation, alias, false-match and API tests
evaluate_samples.py, generate_sample_outputs.py, APPROACH.md, requirements.txt
```
