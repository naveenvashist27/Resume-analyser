"""FastAPI service.  Run:  uvicorn resume_matcher.api:app --reload   (docs at /docs)"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from .matcher import analyze
from .normalize import InputValidationError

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


def _errors(errors: list[dict]) -> JSONResponse:
    return JSONResponse(status_code=422, content={"errors": errors})


@app.exception_handler(InputValidationError)
async def _input_error(_: Request, exc: InputValidationError):
    return _errors(exc.errors)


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


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/docs")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
