"""Resume vs. job-description relevance (decision *support*, never a hiring decision).

Relevance = 70% required-skill coverage + 30% TF-IDF cosine similarity of the two texts.
See APPROACH.md for why TF-IDF was chosen over sentence embeddings, and its limits.
"""
from __future__ import annotations

import re
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .normalize import InputValidationError, validate_inputs, validate_job

DISCLAIMER = (
    "This score measures how closely the resume text matches the job description. It is NOT a "
    "hiring probability or a prediction of job performance, and must not be the sole basis for "
    "advancing or rejecting a candidate. A recruiter makes the final decision."
)

# canonical -> accepted spellings. Separator variants (node.js / nodejs / node js / node-js)
# are generated automatically, so most skills need no entry here.
ALIASES: dict[str, list[str]] = {
    "python": ["python", "python3"],
    "node.js": ["node.js", "nodejs"],
    "next.js": ["next.js", "nextjs"],
    "react": ["react", "react.js", "reactjs"],
    "vue.js": ["vue.js", "vuejs", "vue"],
    "express": ["express", "express.js", "expressjs"],
    "javascript": ["javascript", "ecmascript"],
    "typescript": ["typescript"],
    "fastapi": ["fastapi"],
    "rest api": ["rest api", "rest apis", "restful api", "restful apis", "restful", "rest services"],
    "sql": ["sql"],
    "postgresql": ["postgresql", "postgres"],
    "mongodb": ["mongodb", "mongo db", "mongo"],
    "docker": ["docker", "containerization", "containerisation"],
    "kubernetes": ["kubernetes", "k8s"],
    "git": ["git", "github", "gitlab"],
    "pytest": ["pytest", "py.test"],
    "aws": ["aws", "amazon web services"],
    "ci/cd": ["ci/cd", "ci-cd", "cicd", "continuous integration"],
    "c#": ["c#", "csharp"],
    ".net": [".net", "dotnet"],
}
def _key(s: str) -> str:
    """Separator-insensitive lookup key: 'Next JS' / 'next.js' / 'next-js' -> 'nextjs'."""
    return s if s.startswith(".") else re.sub(r"[\s.\-]", "", s)


_CANON = {_key(a): c for c, names in ALIASES.items() for a in [c, *names]}

SKILL_WEIGHT, SIM_WEIGHT = 0.7, 0.3
CREDIT_CONTEXT, CREDIT_LIST_ONLY = 1.0, 0.4
SIM_FULL_AT = 0.5       # raw cosine treated as "full overlap" (calibration, see APPROACH.md)
STUFFING_CAP = 30

# no letter/digit/+/#/& directly before or after, and no ".word" suffix (so "node" != "node.js")
_BEFORE, _AFTER = r"(?<![\w+#&.])", r"(?![\w+#&]|\.\w)"


def _variants(skill: str) -> set[str]:
    s = skill.lower()
    names = {s, *ALIASES.get(_CANON.get(_key(s), s), [])}
    for n in list(names):                            # node.js -> nodejs / node js
        if not n.startswith(".") and "." in n:
            names |= {n.replace(".", ""), n.replace(".", " ")}
    for n in list(names):                            # node js -> node-js / nodejs
        names |= {n.replace("-", " "), n.replace(" ", "-"), n.replace(" ", "")}
    return {n for n in names if n}


def _pattern(skill: str) -> re.Pattern:
    # very short skills ("Go", "R", "C") are matched case-sensitively to avoid "go to", "r" etc.
    if len(skill) <= 2 and skill.isalpha():
        return re.compile(_BEFORE + re.escape(skill) + _AFTER)
    alt = "|".join(re.escape(n) for n in sorted(_variants(skill), key=len, reverse=True))
    return re.compile(_BEFORE + "(?:" + alt + ")" + _AFTER, re.IGNORECASE)


def _is_list_line(line: str) -> bool:
    """Bare keyword list, e.g. 'Skills: Python, Git, Docker, SQL, AWS'."""
    parts = [p.strip() for p in re.split(r"[,|•;]", line) if p.strip()]
    return len(parts) >= 5 and sum(len(p.split()) for p in parts) / len(parts) <= 3


def tfidf_similarity(jd: str, resume: str) -> float:
    """Raw TF-IDF cosine similarity in [0, 1] (unigrams + bigrams, sublinear tf)."""
    vec = TfidfVectorizer(
        lowercase=True, stop_words="english", ngram_range=(1, 2), sublinear_tf=True,
        token_pattern=r"[a-z][a-z0-9+#]*(?:\.[a-z0-9]+)*",
    )
    try:
        m = vec.fit_transform([jd, resume])
    except ValueError:      # nothing left after stop-word removal
        return 0.0
    return float(cosine_similarity(m[0], m[1])[0, 0])


def _snippet(line: str, limit: int = 160) -> str:
    return line if len(line) <= limit else line[: limit - 1] + "…"


def _explain(score, matched, missing, skills, list_only, sim_score, stuffing) -> str:
    band = "strong" if score >= 70 else "moderate" if score >= 40 else "low"
    parts = [f"Relevance score {score}/100 indicates {band} overlap with the job description: "
             f"{len(matched)} of {len(skills)} required skills found"]
    if missing:
        parts[0] += f" (missing: {', '.join(missing)})"
    parts.append(f"text similarity to the JD is {sim_score}/100.")
    if stuffing:
        parts.append("Most skills appear only in keyword lists without supporting experience, so the "
                     f"score is capped at {STUFFING_CAP}; review the resume manually.")
    elif list_only:
        parts.append(f"Skills listed without described experience got partial credit: {', '.join(list_only)}.")
    parts.append("This reflects relevance of the text, not hiring probability.")
    return " ".join([parts[0] + ";"] + parts[1:])


def analyze(job_description: Any, resume_text: Any, required_skills: Any) -> dict:
    """Validate + normalise inputs, then score. Raises InputValidationError on bad input."""
    jd, resume, skills = validate_inputs(job_description, resume_text, required_skills)
    lines = [ln for ln in resume.splitlines() if ln]

    matched, missing, evidence, list_only, credit = [], [], {}, [], 0.0
    repeated = []
    for skill in skills:
        pat = _pattern(skill)
        hits = [(ln, _is_list_line(ln)) for ln in lines if pat.search(ln)]
        if not hits:
            missing.append(skill)
            continue
        matched.append(skill)
        context = [ln for ln, is_list in hits if not is_list]
        if context:
            credit += CREDIT_CONTEXT
            evidence[skill] = _snippet(context[0])
        else:
            credit += CREDIT_LIST_ONLY
            list_only.append(skill)
            evidence[skill] = _snippet(hits[0][0]) + "  [keyword list only]"
        if len(pat.findall(resume)) >= 5:
            repeated.append(skill)

    warnings = []
    if len(resume.split()) < 30:
        warnings.append("Resume is very short; the score may be unreliable.")
    if len(jd.split()) < 15:
        warnings.append("Job description is very short; similarity may be unreliable.")
    if list_only:
        warnings.append("Listed without supporting experience (partial credit): " + ", ".join(list_only))
    if repeated:
        warnings.append("Unusually repeated keywords: " + ", ".join(repeated))
    stuffing = len(matched) >= 4 and len(list_only) / len(matched) >= 0.6
    if stuffing:
        warnings.append("Possible keyword stuffing: most matched skills appear only in lists.")

    coverage = credit / len(skills)
    sim_score = round(100 * min(1.0, tfidf_similarity(jd, resume) / SIM_FULL_AT))
    score = round(100 * SKILL_WEIGHT * coverage + SIM_WEIGHT * sim_score)
    if stuffing:
        score = min(score, STUFFING_CAP)

    return {
        "similarity_score": score,
        "matched_skills": matched,
        "missing_skills": missing,
        "explanation": _explain(score, matched, missing, skills, list_only, sim_score, stuffing),
        "components": {"skill_coverage_score": round(100 * coverage), "tfidf_similarity_score": sim_score},
        "evidence": evidence,
        "warnings": warnings,
        "disclaimer": DISCLAIMER,
    }


def rank(job_description: Any, resumes: list[tuple[str, Any]], required_skills: Any) -> dict:
    """Score several resumes against one JD and order them best-first.

    `resumes` is a list of (name, text) pairs. Invalid JD/skills raise InputValidationError for the
    whole batch; an individual unusable resume is reported under "rejected" instead of failing the rest.
    Ties are broken by skill coverage, then by input order.
    """
    validate_job(job_description, required_skills)
    ranked, rejected = [], []
    for name, text in resumes:
        try:
            result = analyze(job_description, text, required_skills)
        except InputValidationError as e:
            rejected.append({"name": name, "errors": e.errors})
            continue
        ranked.append({"name": name, **result})
    ranked.sort(key=lambda r: (-r["similarity_score"], -r["components"]["skill_coverage_score"]))
    for i, r in enumerate(ranked, 1):
        r["rank"] = i
    return {"ranked": ranked, "rejected": rejected, "disclaimer": DISCLAIMER}
