"""FastAPI service.  Run:  uvicorn resume_matcher.api:app --reload   (docs at /docs)"""
from __future__ import annotations

from typing import Annotated

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from .matcher import analyze, rank
from .normalize import InputValidationError, parse_skill_list
from .parsing import MAX_FILE_BYTES, MAX_FILES, FileParseError, extract_text

app = FastAPI(
    title="Resume-JD Relevance API",
    version="1.0.0",
    description="Scores how relevant resume text is to a job description. Decision support only: "
                "the score is not a hiring probability.",
)


class MatchRequest(BaseModel):
    job_description: str = Field(..., examples=["We need a Python developer with FastAPI and SQL..."])
    resume_text: str = Field(..., examples=["Built REST APIs in Python with FastAPI on PostgreSQL..."])
    required_skills: list[str] = Field(..., examples=[["Python", "FastAPI", "Node.js", "Next.js"]])


class Components(BaseModel):
    skill_coverage_score: int
    tfidf_similarity_score: int


class MatchResponse(BaseModel):
    similarity_score: int = Field(
        ..., ge=0, le=100, description="Relevance of resume to JD, 0-100. Not a hiring probability."
    )
    matched_skills: list[str]
    missing_skills: list[str]
    explanation: str
    components: Components
    evidence: dict[str, str]
    warnings: list[str]
    disclaimer: str


class RankedResume(MatchResponse):
    name: str
    rank: int
    disclaimer: str | None = None


class RejectedResume(BaseModel):
    name: str
    errors: list[dict[str, str]]


class RankResponse(BaseModel):
    ranked: list[RankedResume]
    rejected: list[RejectedResume]
    disclaimer: str


_STATUS_BY_CODE = {"file_too_large": 413, "too_many_files": 413, "unsupported_type": 415}


def _errors(errors: list[dict]) -> JSONResponse:
    status = next((_STATUS_BY_CODE[e["code"]] for e in errors if e["code"] in _STATUS_BY_CODE), 422)
    return JSONResponse(status_code=status, content={"errors": errors})


@app.exception_handler(InputValidationError)
async def _input_error(_: Request, exc: InputValidationError):
    return _errors(exc.errors)


@app.exception_handler(FileParseError)
async def _file_error(_: Request, exc: FileParseError):
    return _errors([exc.error])


@app.exception_handler(RequestValidationError)
async def _schema_error(_: Request, exc: RequestValidationError):
    out = []
    for e in exc.errors():
        loc = [str(p) for p in e["loc"] if p != "body"]
        field = ".".join(loc) or "body"
        if e["type"] == "missing":
            out.append({"field": field, "code": "missing", "message": f"{field} is required."})
        elif e["type"] in ("json_invalid", "model_attributes_type"):
            out.append({"field": "body", "code": "invalid_json",
                        "message": "Request body must be a valid JSON object."})
        else:
            out.append({"field": field, "code": "invalid_type", "message": f"{field}: {e['msg']}."})
    return _errors(out)


@app.post("/match", response_model=MatchResponse, responses={422: {"description": "Invalid input"}})
def match(req: MatchRequest) -> dict:
    return analyze(req.job_description, req.resume_text, req.required_skills)


async def _read_upload(upload: UploadFile, field: str) -> str:
    data = await upload.read(MAX_FILE_BYTES + 1)     # never buffer more than the limit + 1 byte
    return extract_text(upload.filename or "", data, field)


async def _job_text(text: str | None, upload: UploadFile | None) -> str:
    if upload is not None and upload.filename:
        return await _read_upload(upload, "job_description_file")
    return text or ""


SkillsForm = Annotated[str, Form(description='JSON array or comma-separated list, e.g. "Python, FastAPI, SQL"')]
JDForm = Annotated[str | None, Form(description="Job description text (or upload job_description_file)")]
JDFile = Annotated[UploadFile | None, File(description="Job description as PDF, DOCX or TXT")]


@app.post("/match/file", response_model=MatchResponse,
          responses={413: {"description": "File too large"}, 415: {"description": "Unsupported file type"},
                     422: {"description": "Invalid input or unreadable file"}})
async def match_file(
    resume: Annotated[UploadFile, File(description="Resume as PDF, DOCX or TXT (max 5 MB)")],
    required_skills: SkillsForm,
    job_description: JDForm = None,
    job_description_file: JDFile = None,
) -> dict:
    """Score one uploaded resume file against a JD given as text or as a file."""
    jd = await _job_text(job_description, job_description_file)
    return analyze(jd, await _read_upload(resume, "resume"), parse_skill_list(required_skills))


@app.post("/rank", response_model=RankResponse,
          responses={413: {"description": "Too many files"}, 422: {"description": "Invalid JD or skills"}})
async def rank_resumes(
    required_skills: SkillsForm,
    job_description: JDForm = None,
    job_description_file: JDFile = None,
    resumes: Annotated[list[UploadFile] | None, File(description="Resume files (PDF, DOCX, TXT)")] = None,
    resume_texts: Annotated[list[str] | None, Form(description="Resumes pasted as text; repeat the field")] = None,
) -> dict:
    """Rank several resumes (files and/or pasted text) against one JD, best first.

    Unreadable or invalid resumes are listed under `rejected` without failing the whole batch.
    """
    files = [f for f in resumes or [] if f.filename]
    texts = resume_texts or []
    if not files and not texts:
        raise InputValidationError([{"field": "resumes", "code": "missing",
                                     "message": "Provide at least one resume file or resume_texts entry."}])
    if len(files) + len(texts) > MAX_FILES:
        raise InputValidationError([{"field": "resumes", "code": "too_many_files",
                                     "message": f"At most {MAX_FILES} resumes per request."}])
    jd = await _job_text(job_description, job_description_file)
    entries, rejected = [], []
    for f in files:
        try:
            entries.append((f.filename, await _read_upload(f, "resume")))
        except FileParseError as e:
            rejected.append({"name": f.filename, "errors": [e.error]})
    entries += [(f"text_{i}", t) for i, t in enumerate(texts, 1)]
    result = rank(jd, entries, parse_skill_list(required_skills))
    result["rejected"] = rejected + result["rejected"]
    return result


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/docs")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
