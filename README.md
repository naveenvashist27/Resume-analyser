# Resume Matcher

[![CI](https://github.com/naveenvashist27/Resume-analyser/actions/workflows/ci.yml/badge.svg)](https://github.com/naveenvashist27/Resume-analyser/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue)

**Explainable resume-to-job matching for recruiters.** Upload a job description, the skills it needs
and a stack of resumes (PDF, DOCX or text), and get a ranked shortlist. Each resume gets a 0-100
relevance score, the skills it covers and misses, the resume line that proves each skill, and a
plain-English explanation.

It runs fully offline with no model downloads, gives the same answer every time, and every number
traces back to words in the documents. The score measures text relevance: it is decision support for
a human reviewer, **not** a hiring probability.

## The problem

Recruiters often skim dozens of resumes for one role, and keyword filters in hiring tools reject people
without saying why. This tool ranks resumes against a job description and shows its working: which
required skills each resume covers, the line that proves each one, and what is missing. A reviewer can
check every score instead of trusting a black box.

## Features

- **Ranks many resumes at once** against one job, via API, CLI or web UI.
- **Reads PDF, DOCX and TXT**, including skills laid out in Word tables.
- **Alias-aware skill matching**: `Node.js` = `nodejs` = `node js`, `Postgres` = `PostgreSQL`,
  `k8s` = `Kubernetes`, without look-alike false positives (`Java` is not `JavaScript`, `SQL` is not
  `MySQL`, `Git` is not `digital`).
- **Evidence for every matched skill**: the resume line where it was found.
- **Keyword-stuffing defence**: skills that appear only in bare keyword lists get partial credit, and
  resumes made mostly of lists are capped and flagged.
- **Clear errors**: empty, unreadable, oversized or wrong-type input returns a structured error list,
  never a misleading score.
- **Production basics**: pinned dependencies, Docker image, CI on Python 3.10 to 3.12, ruff-clean.

## Screenshots

Screenshots live in [docs/screenshots/](docs/screenshots/) (to be added): the Streamlit ranking view
and the interactive API docs.

## How scoring works

```
score = 70% × skill coverage + 30% × text similarity        (0-100)
```

1. **Clean and validate**: normalise Unicode, strip invisible characters and bullets, collapse
   whitespace, and reject empty, symbol-only or wrongly typed input.
2. **Skill coverage**: each required skill is searched for with whole-word, case-insensitive matching
   plus separator variants and an alias table. A skill used in a sentence earns full credit; a skill
   that appears only in a keyword list ("Skills: Python, Git, Docker...") earns 40%.
3. **Text similarity**: TF-IDF (unigrams and bigrams) cosine similarity between the JD and the resume,
   rescaled so a raw cosine of 0.5 counts as full overlap.
4. **Stuffing cap**: if at least 4 skills matched and 60% or more of them appear only in lists, the score
   is capped at 30 and a warning is added.
5. **Explanation**: score band (strong ≥ 70, moderate ≥ 40, low), matched/missing skills, partial-credit
   skills and warnings, written as one paragraph.

Why TF-IDF rather than sentence embeddings: it is offline, fast, deterministic and auditable, which
matters when a recruiter needs to question a score. Trade-offs are in [APPROACH.md](APPROACH.md).

## Quick start

Requires Python 3.10+.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

| Run | Command | Then open |
|---|---|---|
| API | `uvicorn resume_matcher.api:app --port 8000` | http://localhost:8000/docs |
| Web UI | `streamlit run app.py` | http://localhost:8501 |
| CLI | `python -m resume_matcher.cli --samples` | terminal |

## API

| Method | Path | Body | Purpose |
|---|---|---|---|
| `POST` | `/match` | JSON: `job_description`, `resume_text`, `required_skills` (list) | Score one resume given as text |
| `POST` | `/match/file` | multipart: `resume` file, `required_skills`, and `job_description` text or `job_description_file` | Score one uploaded resume |
| `POST` | `/rank` | multipart: `resumes` files (repeat) and/or `resume_texts` (repeat), `required_skills`, JD as text or file | Rank several resumes, best first |
| `GET` | `/health` | | Liveness check |

In multipart requests `required_skills` may be a JSON array (`["Python", "SQL"]`) or a comma-separated
list (`Python, SQL`).

**Score one resume (JSON):**

```bash
curl -X POST http://localhost:8000/match -H "Content-Type: application/json" \
  -d @sample_data/sample_request.json
```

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

**Rank several resume files:**

```bash
curl -X POST http://localhost:8000/rank \
  -F "job_description=<sample_data/job_description.txt" \
  -F "required_skills=Python, FastAPI, SQL, Docker" \
  -F "resumes=@alice.pdf" -F "resumes=@bob.docx" -F "resumes=@carol.txt"
```

The response has `ranked` (each item is a `/match` result plus `name` and `rank`) and `rejected`
(resumes that could not be read or were empty, with the reason), so one bad file never sinks the batch.

### Limits and errors

| Limit | Value | Error |
|---|---|---|
| File types | `.pdf`, `.docx`, `.txt` | `415 unsupported_type` |
| File size | 5 MB per file | `413 file_too_large` |
| Resumes per `/rank` call | 20 | `413 too_many_files` |
| Text length | 100,000 characters | `422 too_long` |
| Required skills | 1 to 100 | `422 empty` / `too_many` |

Other errors return HTTP 422 with every problem listed at once:

```json
{"errors": [{"field": "resume_text", "code": "empty", "message": "Resume text is only whitespace. Provide the resume text as text."}]}
```

Codes: `empty`, `missing`, `invalid_type`, `invalid_json`, `invalid_skill`, `too_long`, `too_many`,
`no_readable_text` (only symbols, or a scanned PDF with no text layer), `unreadable_file` (corrupt,
encrypted or mislabelled file), `unsupported_type`, `file_too_large`, `too_many_files`.

## CLI

```bash
# Score the five bundled sample resumes
python -m resume_matcher.cli --samples

# Score your own files (.txt, .pdf or .docx); skills as a comma list or a .json array file
python -m resume_matcher.cli --jd jd.docx --resume cv.pdf --skills "Python,FastAPI,Node.js"
python -m resume_matcher.cli --jd jd.txt --resume cv.txt --skills skills.json
```

## Web UI

```bash
streamlit run app.py
```

Paste or upload the job description, enter the required skills, upload resumes (or tick
"Include the bundled sample resumes"), and press **Rank resumes**. You get a ranked table with score,
skill coverage, text similarity, matched and missing skills, and an expandable explanation per resume
with its warnings and evidence lines. The UI calls the same `resume_matcher` package as the API.

## Docker

```bash
docker build -t resume-matcher .

# API on http://localhost:8000
docker run --rm -p 8000:8000 resume-matcher

# Web UI on http://localhost:8501 (same image)
docker run --rm -p 8501:8501 resume-matcher streamlit run app.py --server.address 0.0.0.0
```

## Evaluation

The repo ships one fictional Python Developer JD, 9 required skills and 5 fictional resumes in
[sample_data/](sample_data/). The expected ranking was written down before any scores were seen.
`python evaluate_samples.py` reproduces this table; full JSON output for each case is in
[sample_outputs/](sample_outputs/) (regenerate with `python generate_sample_outputs.py`).

| Case | Skills matched | Skill coverage | Text similarity | Score | Expected rank | Actual rank |
|---|---|---|---|---|---|---|
| [Strong match](sample_outputs/1_strong_match.json) | 9/9 | 100 | 29 | **79** | 1 | 1 |
| [Partial match](sample_outputs/2_partial_match.json) | 4/9 | 44 | 18 | **37** | 2 | 2 |
| [Keyword-heavy, weak](sample_outputs/4_keyword_heavy_weak.json) | 9/9 (lists only) | 40 | 35 | **30** (38 uncapped) | 3 | 3 |
| [Unrelated profile](sample_outputs/3_unrelated_profile.json) | 0/9 | 0 | 3 | **1** | 4 | 4 |
| [Empty input](sample_outputs/5_empty_input.json) | | | | rejected (`empty`) | rejected | rejected |

What this shows: the ordering is right, the keyword-stuffed resume is flagged and held below the
genuine partial match, and empty input is refused rather than scored. What it does not show: accuracy
on real resumes. Four cases is a smoke test, not a benchmark (see Limitations).

## Tests and linting

```bash
pip install -r requirements-dev.txt
pytest -q          # matcher, validation, parsing, API and UI tests
ruff check .
```

Tests cover the sample ranking, alias and false-match rules, validation errors, PDF/DOCX extraction
(fixtures are generated in memory, no binaries in the repo), the `/match`, `/match/file` and `/rank`
endpoints, and a headless run of the Streamlit app. CI runs ruff and pytest on Python 3.10, 3.11 and 3.12.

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
- **Document parsing is text-layer only:** scanned PDFs need OCR first (they are rejected with
  `no_readable_text`), and multi-column or heavily designed layouts can extract in a jumbled order.
  English only; small alias table.
- Scores can reflect bias in how resumes are written (e.g. keyword-rich styles). Use for triage
  support only, with human review.

## Project layout

```
resume_matcher/
  matcher.py     scoring, explanation and ranking
  normalize.py   input validation and text cleaning
  parsing.py     PDF / DOCX / TXT text extraction with size and type limits
  api.py         FastAPI app: /match, /match/file, /rank, /health
  cli.py         command-line interface
app.py           Streamlit UI
sample_data/     fictional JD, required skills, 5 resumes, sample API request
sample_outputs/  JSON result for each sample resume
tests/           matcher, parsing, API and UI tests
docs/            screenshots
evaluate_samples.py, generate_sample_outputs.py, APPROACH.md
Dockerfile, pyproject.toml, requirements.txt, requirements-dev.txt, .github/workflows/ci.yml
```

All sample data is fictional. No real candidate data is used.

## Future improvements

- **Semantic matching** with sentence embeddings, so related skills and paraphrases (Flask vs FastAPI) count.
- **Negation handling**, so "no Docker experience" is not credited as Docker.
- **Learned weights**, fitted on labelled shortlists instead of the current hand-chosen 70/30 split.
- **A real evaluation set** with recruiter judgements, to measure precision, recall and agreement.
- **OCR** for scanned PDFs, and layout-aware parsing for multi-column resumes.
